"""V9.6.3: Modo Gamer: silêncio, aviso crítico só pelo Windows, pedido sem voz, preset de janelas e resumo da saída."""
import asyncio
import time

import pytest

from core import confirm, runtime, session, speech, watchers
from core.skills import registry
from modules import alarms, atencao, modo_gamer, prefs
from modules.quick_replies import _norm
from skills.modo_gamer import preset
from skills.workspace.layouts import Monitor, Window
from tests.test_skill_workspace import FakeDesk


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def cena(monkeypatch, real_skills):
    """Modo ligado, com a voz, as telas e o Windows trocados por listas."""
    c = {"voz": [], "telas": [], "windows": [], "visto": True, "celular": []}

    async def voz(text, **k):
        c["voz"].append(text)

    class Tela:
        client = type("C", (), {"host": "127.0.0.1"})()
        headers = {}

        async def send_json(self, ev):
            c["telas"].append(ev)

    monkeypatch.setattr(speech, "generate_and_play_speech", voz)
    monkeypatch.setattr(runtime.manager, "connections", {Tela()})
    monkeypatch.setattr(modo_gamer, "_toast", lambda t, corpo: c["windows"].append(f"{t} {corpo}"))
    monkeypatch.setattr("modules.palavra_jarvis._notification_state", lambda: 5 if c["visto"] else 3)
    monkeypatch.setattr(runtime, "notify", lambda *a, **k: c["celular"].append(a))
    monkeypatch.setattr(preset, "jogo_na_frente", lambda: False)
    monkeypatch.setattr(preset, "ler_guias", lambda hwnds: {})
    monkeypatch.setattr(preset, "get_desktop", lambda: FakeDesk([], [Monitor(1, 0, 0, 1920, 1040, True)]))
    modo_gamer.pegar_falhas()
    modo_gamer._falado.update(turno=None, ate=0)
    modo_gamer.definir(True)
    return c


def tipos(c):
    return [e["type"] for e in c["telas"]]


async def avisar(kind, text, **k):
    acao = await watchers.deliver_alert(kind, text, **k)
    await asyncio.sleep(0.05)
    return acao


# ------------------------------------------------------------------ frases
@pytest.mark.parametrize("frase,nome", [
    ("Jarvis, modo gamer", "modo_gamer"), ("liga o modo gamer", "modo_gamer"), ("vou jogar", "modo_gamer"),
    ("Jarvis, sai do modo gamer", "modo_gamer_sair"), ("desliga o modo gamer", "modo_gamer_sair")])
def test_frases(real_skills, frase, nome):
    assert registry.match(_norm(frase), frase)[0].name == nome


@pytest.mark.parametrize("frase", ["vou jogar o lixo fora", "tô jogando Elden Ring", "modo cinema", "o que é modo gamer"])
def test_nao_captura(real_skills, frase):
    m = registry.match(_norm(frase), frase)
    assert not m or not m[0].name.startswith("modo_gamer")


# ------------------------------------------------------------------ silêncio
@pytest.mark.parametrize("cat", ["agua", "mundo", "cpu_high", "email", "sugestao", "conta"])
def test_aviso_comum_nao_fala_nem_aparece_e_espera(cena, cat):
    assert run(avisar(cat, "texto pessoal")) == "resumo"
    assert not cena["voz"] and not cena["telas"] and not cena["windows"] and not cena["celular"]
    assert [r["ctx"] for r in atencao.retidos()] == ["gamer"]


def test_critico_so_pelo_windows_e_sem_o_texto(cena):
    assert run(avisar("remedio", "Tomar losartana")) == "windows"
    assert len(cena["windows"]) == 1 and "Remédios" in cena["windows"][0] and "losartana" not in cena["windows"][0]
    assert not cena["voz"] and not cena["telas"] and not cena["celular"]


def test_lembrete_e_timer_do_senhor(cena):
    async def main():
        await speech.announce("Senhor, ligar para o banco.")
        await speech.announce_timer("O timer da pizza acabou.")
        await speech.reminder_due({"id": 1, "hora": "20:00", "texto": "ligar para o banco"})
        await asyncio.sleep(0.05)
    run(main())
    assert len(cena["windows"]) == 2 and not any("banco" in w or "pizza" in w for w in cena["windows"])
    assert not cena["voz"] and "alert" not in tipos(cena) and "reminder_due" not in tipos(cena)


def test_regra_sempre_interrompe_vira_notificacao(cena):
    atencao.definir_regra("email", "sempre")
    assert run(avisar("email", "Fulano: contrato")) == "windows"
    assert not cena["voz"] and "contrato" not in cena["windows"][0]


def test_categorias_configuraveis(cena):
    err, e = modo_gamer.validate({"avisar": ["mundo"]})
    assert err is None
    prefs.update({"modo_gamer": e})
    assert run(avisar("mundo", "Temporal")) == "windows"
    assert run(avisar("remedio", "x")) == "resumo"


def test_evento_de_gol_nao_chega_na_tela_do_pc_mas_chega_no_celular(cena):
    class Celular:
        client = type("C", (), {"host": "192.168.0.9"})()
        headers = {}
        got = []

        async def send_json(self, ev):
            self.got.append(ev["type"])
    fone = Celular()
    runtime.manager.connections.add(fone)
    run(runtime.manager.broadcast({"type": "fan_goal", "text": "gol"}))
    assert not cena["telas"] and fone.got == ["fan_goal"]


def test_ilha_recolhe_e_nao_mostra_resposta(cena):
    from routes import desk

    runtime.note_island({"type": "response", "text": "segredo"})
    st = run(desk.island())
    assert st["resposta"] == "" and st["gamer"] and st["ilha"]["ocultar"]


def test_hud_sem_avisos(cena, monkeypatch):
    from modules import hud

    run(avisar("agua", "beba"))
    monkeypatch.setattr(hud, "estado", lambda: {**hud._PADRAO, "ligado": True})
    assert "avisos" not in [b["tipo"] for b in hud.montar()["blocos"]]


# ------------------------------------------------------------------ pedidos
def test_pedido_roda_sem_voz(cena):
    from core import turns

    async def main():
        r = await turns.handle_turn("converte 10 km em metros", False)
        await asyncio.sleep(0.1)
        return r
    assert "10" in run(main())["response"]
    assert not cena["voz"] and "response" in tipos(cena)


def test_pedido_em_voz_alta_fala_so_aquele(cena):
    from core import turns

    async def main():
        await turns.handle_turn("converte 10 km em metros em voz alta", False)
        await asyncio.sleep(0.1)
    run(main())
    assert len(cena["voz"]) == 1
    assert modo_gamer.cala_resposta("outro turno")


def test_toque_minimo_so_quando_escolhido(cena, monkeypatch):
    tocou = []
    monkeypatch.setattr(modo_gamer, "toque", lambda: tocou.append(modo_gamer.estado()["resposta"]))
    run(speech.speak("feito"))
    assert not cena["voz"] and tocou == ["silencio"]


def test_pergunta_que_espera_sim_avisa_sem_dizer_qual(cena):
    confirm.offer("skill", {"name": "x", "args": {}})

    async def main():
        await speech.speak("Apago a pasta Contratos, senhor?")
        for _ in range(100):  # V9.6.4: com o PC ocupado, 50 ms não bastavam para a notificação sair
            await asyncio.sleep(0.05)
            if cena["windows"]:
                break
    try:
        run(main())
    finally:
        confirm.cancel(confirm.pending().get("data") if confirm.pending() else None)
    assert "Confirmação pendente" in cena["windows"][0] and "Contratos" not in cena["windows"][0]


@pytest.mark.parametrize("no_pc,toca", [(True, False), (False, True)])
def test_alarme_vira_notificacao_so_com_o_senhor_no_pc(cena, monkeypatch, no_pc, toca):
    from datetime import datetime

    tocou = []

    async def ring(a):
        tocou.append(a["hora"])
    monkeypatch.setattr(alarms, "ring", ring)
    monkeypatch.setattr(modo_gamer, "no_pc", lambda: no_pc)
    alarms.add_alarm(datetime.now(), None, "consulta médica")
    run(alarms.check_due())
    assert bool(tocou) is toca and bool(cena["windows"]) is not toca
    assert not any("consulta" in w for w in cena["windows"])


def test_esquecido_ligado_acaba_sozinho(cena):
    prefs.update({"modo_gamer": {**modo_gamer.estado(), "desde": time.time() - modo_gamer.MAX_S - 1}})
    assert not modo_gamer.ligado() and atencao.contexto() != "gamer"


# ------------------------------------------------------------------ entrada e saída
def pedir(frase):
    from core import turns

    async def main():
        r = await turns.handle_turn(frase, False)
        await asyncio.sleep(0.3)
        return r["response"]
    return run(main())


def test_ligar_confirma_uma_vez_e_cala(cena):
    modo_gamer.definir(False)
    assert "Só vi um monitor" in pedir("modo gamer")
    assert modo_gamer.ligado() and len(cena["voz"]) == 1
    run(avisar("agua", "beba"))
    assert len(cena["voz"]) == 1


def test_resumo_unico_na_saida(cena):
    run(avisar("agua", "Hora da água."))
    run(avisar("remedio", "Tomar o remédio."))
    modo_gamer.anotar_falha("netflix não abriu")
    fala = pedir("sai do modo gamer")
    assert "Hora da água." in fala and "Tomar o remédio" not in fala and "netflix não abriu" in fala
    assert not modo_gamer.ligado() and not atencao.retidos()
    assert "já está desligado" in pedir("sai do modo gamer")


def test_notificacao_que_o_jogo_escondeu_entra_no_resumo(cena):
    cena["visto"] = False
    run(avisar("remedio", "Tomar o remédio."))
    assert "Tomar o remédio." in pedir("sai do modo gamer")


def test_windows_recusou_a_notificacao(cena, monkeypatch):
    def falha(*a):
        raise OSError("negado")
    monkeypatch.setattr(modo_gamer, "_toast", falha)
    assert run(avisar("remedio", "Tomar o remédio.")) == "windows"
    assert "Tomar o remédio." in pedir("sai do modo gamer")


# ------------------------------------------------------------------ preset
class Desk(FakeDesk):
    def __init__(self, windows, monitors=None, fg=99):
        super().__init__(windows, monitors, fg)
        self.quiet = []

    def place_quiet(self, hwnd, rect):
        self.move(hwnd, rect)
        self.quiet.append(hwnd)

    def focus(self, hwnd):
        self.fg = hwnd
        self.focused.append(hwnd)


@pytest.fixture
def mesa(cena, monkeypatch):
    def fazer(janelas, guias, jogo=False):
        d = Desk(janelas)
        abertos = []

        def nova(hwnd, processo, titulo):
            d._windows.append(Window(hwnd, titulo, processo, monitor=1))
            d.fg = hwnd  # o Windows dá o foco à janela nova

        monkeypatch.setattr(preset, "get_desktop", lambda: d)
        monkeypatch.setattr(preset, "ler_guias", lambda hwnds: guias)
        monkeypatch.setattr(preset, "jogo_na_frente", lambda: jogo)
        monkeypatch.setattr(preset, "_navegador", lambda: "C:/x/chrome.exe")
        monkeypatch.setattr(preset, "_abrir_navegador", lambda exe, urls: (abertos.append(urls), nova(50, "chrome.exe", "YouTube")))
        monkeypatch.setattr("modules.spotify._launch_app", lambda: (abertos.append("spotify"), nova(60, "Spotify.exe", "Spotify"), True)[-1])
        monkeypatch.setattr(preset.time, "sleep", lambda s: None)
        return d, abertos
    return fazer


def test_preset_abre_no_segundo_monitor_e_devolve_o_foco(mesa):
    d, abertos = mesa([Window(99, "Editor", "code.exe", monitor=1)], {})
    assert preset.montar()
    assert abertos == [["https://www.youtube.com", "https://www.netflix.com"], "spotify"]
    assert all(w.monitor == 2 for w in d._windows if w.hwnd in (50, 60)) and d.fg == 99
    assert not d.mined and modo_gamer.pegar_falhas() == []


def test_preset_aproveita_o_que_ja_esta_aberto(mesa):
    jan = [Window(99, "Editor", "code.exe"), Window(5, "Lo-fi - YouTube", "chrome.exe", monitor=1), Window(6, "Spotify", "Spotify.exe", monitor=2)]
    d, abertos = mesa(jan, {5: ["Lo-fi - YouTube", "Netflix"]})
    preset.montar()
    preset.montar()
    assert abertos == [] and d.quiet == [5] and d.fg == 99  # o Spotify já estava no lugar


def test_preset_abre_so_a_guia_que_falta(mesa):
    d, abertos = mesa([Window(5, "YouTube", "chrome.exe", monitor=2), Window(6, "Spotify", "Spotify.exe", monitor=2)], {5: ["YouTube"]})
    preset.montar()
    assert abertos == [["https://www.netflix.com"]]


def test_com_jogo_na_frente_nada_novo_abre(mesa):
    d, abertos = mesa([Window(99, "Jogo", "jogo.exe"), Window(5, "YouTube", "chrome.exe", monitor=1)], {5: ["YouTube"]}, jogo=True)
    preset.montar()
    assert abertos == [] and d.quiet == [5] and not d.focused and d.fg == 99
    assert len(modo_gamer.pegar_falhas()) == 2


def test_sem_ler_as_guias_nao_arrisca_duplicar(mesa):
    d, abertos = mesa([Window(5, "Banco", "chrome.exe")], None)
    preset.montar()
    assert abertos == ["spotify"] and "guias" in modo_gamer.pegar_falhas()[0]


def test_um_monitor_so_nao_abre_nada(mesa):
    d, abertos = mesa([], {})
    d._monitors = d._monitors[:1]
    assert preset.montar() is False and abertos == []


def test_site_que_nao_abre_conta_uma_vez(mesa, monkeypatch):
    d, _ = mesa([], {})

    def quebra(exe, urls):
        raise OSError("x")
    monkeypatch.setattr(preset, "_abrir_navegador", quebra)
    preset.montar()
    preset.montar()
    assert modo_gamer.pegar_falhas() == ["não consegui abrir Youtube e Netflix"] and modo_gamer.pegar_falhas() == []


def test_sair_nao_fecha_janela(mesa, monkeypatch):
    d, _ = mesa([Window(5, "YouTube", "chrome.exe")], {5: ["YouTube"]})
    d.close = lambda h: pytest.fail("não podia fechar")
    pedir("sai do modo gamer")
    assert len(d._windows) == 1 and not d.mined


def test_partes_puras():
    assert preset.nome_do_site("https://www.globo.com.br/x") == "globo"
    assert preset.nome_do_site("https://music.youtube.com") == "youtube"
    dois = [Monitor(1, 0, 0, 100, 100, True), Monitor(2, 100, 0, 200, 100)]
    assert preset.escolher_monitor(dois, 1).index == 2  # nunca o principal
    assert preset.casar(["https://youtube.com", "https://music.youtube.com"], {1: ["YouTube"]})[1] == ["https://music.youtube.com"]


# ------------------------------------------------------------------ escolhas
@pytest.mark.parametrize("ruim", [
    {"guias": ["javascript:alert(1)"]}, {"guias": ["file:///c:/x"]}, {"apps": ["C:\\x.exe"]}, {"apps": ["a & b"]},
    {"avisar": ["nada"]}, {"monitor": 99}, {"spotify": "alto"}, {"guias": "youtube.com"}, []])
def test_valida(ruim):
    assert modo_gamer.validate(ruim)[0]


def test_a_tela_nao_liga_pelo_salvamento():
    err, e = modo_gamer.validate({"ativo": True, "guias": ["twitch.tv"]})
    assert err is None and e["ativo"] is False and e["guias"] == ["https://twitch.tv"]


def test_app_perigoso_ou_jogo_nao_entra(monkeypatch):
    for nome in ("powershell", "steam", "valorant"):
        monkeypatch.setattr("modules.tools._find_start_menu_app", lambda n: (n, f"C:/m/{n}.lnk"))
        assert preset._achar_app(nome) is None
    assert preset._achar_app("discord") == "C:/m/discord.lnk"


def test_voz_a_pedido():
    assert modo_gamer.separar_voz("que horas são em voz alta") == ("que horas são", True)
    assert modo_gamer.separar_voz("em voz alta") == ("em voz alta", False)
    assert session is not None


# ------------------------------------------------------------------ revisão: o "sim" sem pergunta e o alarme
PERGUNTA = "Apago a pasta Contratos, senhor?"


@pytest.fixture
def pergunta(cena, monkeypatch):
    """Uma ação crítica esperando o "sim", e o "sim" vindo da voz com boa confiança."""
    from core.skills import executor
    from modules import palavra_jarvis

    feitos = []

    async def rodar(data):
        feitos.append(data["name"])
        return "Feito, senhor."
    monkeypatch.setattr(executor, "run_confirmed", rodar)
    monkeypatch.setattr(palavra_jarvis, "from_voice", lambda: True)
    cena["frente"] = False
    monkeypatch.setattr(modo_gamer, "central_na_frente", lambda: cena["frente"])
    t = palavra_jarvis.VOZ.set({"conf": 0.95, "nome": True})
    session.pending_action = None
    confirm.offer("skill", {"name": "apagar", "args": {}})
    confirm.registrar(PERGUNTA)
    yield feitos
    session.pending_action = None
    palavra_jarvis.VOZ.reset(t)


def test_sim_por_voz_sem_ter_ouvido_nem_visto_nao_confirma(cena, pergunta):
    run(speech.speak(PERGUNTA))
    assert PERGUNTA in run(confirm.answer("sim"))
    assert PERGUNTA in run(confirm.answer("sim"))  # insistir também não vale
    assert not pergunta and confirm.pending()


def test_sim_em_voz_alta_fala_a_pergunta_e_o_seguinte_confirma(cena, pergunta):
    from core import turns

    async def main():
        await speech.speak(PERGUNTA)
        await turns.handle_turn("sim em voz alta", False)
        await asyncio.sleep(0.1)
        assert not pergunta and any(PERGUNTA in v for v in cena["voz"])
        await turns.handle_turn("sim", False)
        await asyncio.sleep(0.1)
    run(main())
    assert pergunta == ["apagar"]
    assert "em voz alta" in cena["windows"][0] and "Contratos" not in cena["windows"][0]


def test_pergunta_lida_na_central_confirma(cena, pergunta):
    cena["frente"] = True
    run(speech.speak(PERGUNTA))
    assert not cena["windows"] and run(confirm.answer("sim")) == "Feito, senhor."


def test_silencioso_junto_do_modo_gamer_nao_abre_brecha(cena, pergunta, monkeypatch):
    monkeypatch.setattr(prefs, "is_silent_mode", lambda: True)
    run(speech.speak(PERGUNTA))
    assert PERGUNTA in run(confirm.answer("sim")) and not pergunta


def test_voz_que_falhou_nao_conta_como_ouvida(cena, pergunta, monkeypatch):
    async def quebra(text, **k):
        raise RuntimeError("sem voz")
    monkeypatch.setattr(speech, "generate_and_play_speech", quebra)
    modo_gamer.pedir_voz(session.turn_id)
    run(speech.speak(PERGUNTA))
    assert PERGUNTA in run(confirm.answer("sim")) and not pergunta


def test_pelo_botao_ou_teclado_continua_valendo(cena, pergunta, monkeypatch):
    monkeypatch.setattr("modules.palavra_jarvis.from_voice", lambda: False)
    assert run(confirm.answer("sim")) == "Feito, senhor."


@pytest.mark.parametrize("exe,titulo,sim", [
    ("jarvis.exe", "", True), ("chrome.exe", "J.A.R.V.I.S. - Google Chrome", True),
    ("chrome.exe", "Trailer do Jarvis - YouTube", False), ("eldenring.exe", "ELDEN RING", False)])
def test_central_na_frente(monkeypatch, exe, titulo, sim):
    monkeypatch.setattr("skills.foco.janela_frente", lambda: (exe, titulo))
    assert modo_gamer.central_na_frente() is sim


@pytest.mark.parametrize("avisar_lista", [[], ["remedio"], ["timer"]])
def test_alarme_nunca_apita_com_o_senhor_no_pc(cena, monkeypatch, avisar_lista):
    from datetime import datetime

    apitos = []
    monkeypatch.setattr(alarms, "player", lambda: apitos.append(1))
    monkeypatch.setattr(modo_gamer, "no_pc", lambda: True)
    prefs.update({"modo_gamer": {**modo_gamer.estado(), "avisar": avisar_lista}})
    alarms.add_alarm(datetime.now(), None, "treino")

    async def main():
        await alarms.check_due()
        await asyncio.sleep(0.1)
    run(main())
    assert not apitos and not alarms.is_ringing()
    assert [r["cat"] for r in atencao.retidos()] == ["timer"]  # nada se perde: sai no resumo


def test_alarme_tocando_para_quando_o_senhor_volta_ao_pc(cena, monkeypatch):
    apitos, volta = [], {"v": False}
    monkeypatch.setattr(alarms, "player", lambda: (apitos.append(1), volta.update(v=True)))
    monkeypatch.setattr(modo_gamer, "no_pc", lambda: volta["v"])

    async def main():
        await alarms.ring({"id": 9, "hora": "07:00", "rotulo": ""})
        await asyncio.wait_for(alarms._ring_task, 5)
    run(main())
    assert len(apitos) == 1 and not alarms.is_ringing()


def test_no_controle_o_jogo_na_frente_conta_como_presente(monkeypatch):
    monkeypatch.setattr("modules.partida.jogando", lambda: False)
    monkeypatch.setattr("skills.tempo_de_tela.idle_seconds", lambda: 3600)
    monkeypatch.setattr(preset, "jogo_na_frente", lambda: True)
    assert modo_gamer.no_pc()


def test_aviso_que_vem_junto_da_preferencia_nao_aparece(cena):
    run(runtime.manager.broadcast({"type": "prefs_updated", "fan_mode_enabled": True, "notice": "Modo Torcedor ativado."}))
    assert cena["telas"] == [{"type": "prefs_updated", "fan_mode_enabled": True}]
