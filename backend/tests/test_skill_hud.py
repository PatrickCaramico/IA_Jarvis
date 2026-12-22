"""V9.6.3: HUD do segundo monitor: privacidade, troca de contexto, noite, HUD apagado, comandos e marcadores de clipe."""
import asyncio
import json
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from core import runtime, speech
from core.skills import registry, router
from modules import access, atencao, focus, hud, prefs, sports_provider, tools
from skills import estudio
from skills import hud as sk

SEGREDO = "a senha do banco é 4821"


@pytest.fixture(autouse=True)
def pc(real_skills, monkeypatch):
    out = {"ctx": "livre", "noite": False}
    monkeypatch.setattr(atencao, "contexto", lambda: out["ctx"])
    monkeypatch.setattr(atencao, "_noite", lambda: out["noite"])
    monkeypatch.setattr(access, "effective_state", lambda: out.get("acesso", access.UNLOCKED))
    for nome, valor in {"compromisso": {"titulo": "Dentista", "em": time.time() + 1500},
                        "clima": {"temp": 24, "texto": "céu limpo", "max": 29, "min": 18},
                        "musica": {"titulo": "Back in Black", "artista": "AC/DC"},
                        "placar": {"status": "live", "casa": "Palmeiras", "fora": "Santos", "gols": [2, 1], "minuto": "63'",
                                   "em": time.time(), "hora_certa": True}}.items():
        hud._cache[nome] = {"ts": time.time(), "tentou": time.time(), "valor": valor}  # noqa: SLF001
    return out


@pytest.fixture
def em_foco(monkeypatch, pc):
    pc["ctx"] = "foco"
    for k, v in {"active": True, "phase": "work", "tarefa": "relatório", "end_time": time.monotonic() + 600}.items():
        monkeypatch.setattr(focus.session, k, v)


def tipos(d=None):
    return [b["tipo"] for b in (d or hud.montar())["blocos"]]


def bloco(tipo):
    return next((b for b in hud.montar()["blocos"] if b["tipo"] == tipo), None)


def pedir(frase):
    return asyncio.run(router.try_fast_path(frase))


# ------------------------------------------------------------------ contextos
def test_livre_mostra_o_dia():
    atencao.reter("entrega", "Chegou a encomenda do fone", "foco")
    atencao.reter("compromisso", "Reunião com a Ana às 15h", "foco")
    assert tipos() == ["compromisso", "clima", "musica", "avisos"]
    assert bloco("avisos") == {"tipo": "avisos", "n": 2, "titulo": "compromissos"}  # o mais importante, só a categoria


def test_troca_de_contexto_nao_perde_avisos(pc, em_foco):
    atencao.reter("entrega", "Chegou o fone", "foco")
    antes = json.dumps(atencao.retidos())
    d = hud.montar()
    assert tipos(d) == ["foco", "avisos"] and d["blocos"][0]["tarefa"] == "relatório" and 590 <= d["blocos"][0]["resta"] <= 600
    assert d["blocos"][1]["titulo"] == ""  # no foco, só a contagem
    pc["ctx"] = "estudio"
    assert tipos() == ["estudio", "avisos"] and hud.montar()["brilho"] == "baixo"
    pc["ctx"] = "livre"
    assert "avisos" in tipos() and json.dumps(atencao.retidos()) == antes


def test_noite_so_relogio_e_nao_acende_aviso_novo(pc, em_foco):
    atencao.reter("vigia", "Movimento na porta", "noite")
    pc.update(ctx="noite", noite=True)
    d = hud.montar()
    assert d["blocos"] == [] and d["brilho"] == "minimo"
    pc["ctx"] = "foco"  # focado de madrugada: a tarefa fica, o aviso não acende
    assert tipos() == ["foco"] and hud.montar()["brilho"] == "minimo"


@pytest.mark.parametrize("ctx, fica", [("jogo", []), ("livre", []), ("silencio", []), ("foco", ["foco"]), ("estudio", ["estudio"])])
def test_noite_nao_mostra_placar_nem_fixado(pc, monkeypatch, ctx, fica):
    monkeypatch.setattr(sk, "abrir", lambda: "monitor")
    assert "À noite ele some" in pedir("fixa o placar no HUD").speech
    if ctx == "foco":
        for k, v in {"active": True, "phase": "work", "end_time": time.monotonic() + 600}.items():
            monkeypatch.setattr(focus.session, k, v)
    monkeypatch.setattr(tools, "get_active_timers_list", lambda: [{"seconds_left": 90, "label": "arroz", "paused": False}])
    pc.update(ctx=ctx, noite=True)
    d = hud.montar()
    assert tipos(d) == fica and d["brilho"] == "minimo" and d["fontes"] == []
    pc["noite"] = False
    assert "placar" in tipos()  # de dia volta sozinho


def test_silencio_pedido_nao_vira_dia_de_noite(pc):
    pc.update(ctx="silencio", noite=True)
    assert hud.montar()["contexto"] == "noite"
    pc["noite"] = False
    assert hud.montar()["contexto"] == "livre"


def test_fora_de_casa_so_relogio(pc):
    pc["ctx"] = "fora"
    assert tipos() == []


def test_jogo_placar_ao_vivo_ou_timer(pc, monkeypatch):
    pc["ctx"] = "jogo"
    monkeypatch.setattr(tools, "get_active_timers_list", lambda: [{"seconds_left": 90, "label": "arroz", "paused": False}])
    assert tipos() == ["placar"]
    hud._cache["placar"]["valor"]["status"] = "scheduled"  # noqa: SLF001
    assert tipos() == ["timer"]


# ------------------------------------------------------------------ privacidade
@pytest.mark.parametrize("ctx", ["livre", "foco", "estudio", "jogo", "noite", "fora", "silencio"])
@pytest.mark.parametrize("acesso", [access.UNLOCKED, access.GUEST, access.LOCKED])
def test_privado_nao_aparece_em_nenhum_contexto(pc, em_foco, monkeypatch, ctx, acesso):
    pc.update(ctx=ctx, acesso=acesso)
    atencao.reter("notificacao", "WhatsApp, Ana: me liga urgente", "foco")
    atencao.reter("remedio", "Hora da losartana", "foco")
    monkeypatch.setattr(focus.session, "tarefa", SEGREDO)
    hud._cache["compromisso"]["valor"]["titulo"] = SEGREDO  # noqa: SLF001
    monkeypatch.setattr(tools, "get_active_timers_list", lambda: [{"seconds_left": 9, "label": SEGREDO, "paused": False}])
    estudio._save({**estudio._load(), "ativo": True, "desde": time.time(), "marcas": [{"seg": 3, "nota": SEGREDO}]})  # noqa: SLF001
    hud.mudar(placar=True)
    tela = json.dumps(hud.montar(), ensure_ascii=False).lower()
    for proibido in ("senha do banco", "ana", "losartana", "remédio", "whatsapp"):
        assert proibido not in tela.replace("semana", "")


def test_visita_esconde_titulos(pc, em_foco):
    atencao.reter("entrega", "Chegou o fone", "foco")
    pc.update(ctx="livre", acesso=access.GUEST)
    tela = json.dumps(hud.montar(), ensure_ascii=False)
    assert "Dentista" not in tela and "relatório" not in tela and "avisos" not in tipos()
    assert bloco("compromisso")["titulo"] == "Compromisso"
    assert "Back in Black" not in tela and "AC/DC" not in tela and "musica" not in hud.montar()["fontes"]
    assert "Back in Black" not in pedir("o que tem no HUD?").speech
    pc["acesso"] = access.UNLOCKED
    assert bloco("musica")["titulo"] == "Back in Black"


def test_bloqueada_so_relogio_e_clima(pc, em_foco):
    pc["acesso"] = access.LOCKED
    assert tipos() == ["clima"]
    assert access.is_allowed("GET", "/api/hud", access.LOCKED) and not access.is_allowed("POST", "/api/hud", access.LOCKED)


# ------------------------------------------------------------------ apagado
def test_apagado_nao_afeta_voz_fila_nem_historico(monkeypatch):
    from core import watchers

    ditas = []

    async def say(text, forcar=False):
        ditas.append(text)
        return True

    async def bc(_m):
        return 1

    monkeypatch.setattr(speech, "say_quietly", say)
    monkeypatch.setattr(runtime.manager, "broadcast", bc)
    atencao.reter("entrega", "Chegou o fone", "foco")
    r = pedir("apaga o HUD")
    assert "continuam guardados" in r.speech and hud.montar()["blocos"] == [] and len(atencao.retidos()) == 1

    async def avisa():
        acao = await watchers.deliver_alert("lembrete", "Timer do arroz terminou.", celular=None)
        await asyncio.sleep(0.02)
        return acao

    assert asyncio.run(avisa()) == "falar" and any("arroz" in d for d in ditas)
    assert "apagado" in pedir("o que tem no HUD?").speech


# ------------------------------------------------------------------ comandos
@pytest.mark.parametrize("frase,acao", [
    ("mostra o HUD", "mostrar"), ("Jarvis, abre o HUD no segundo monitor", "mostrar"), ("apaga o HUD", "apagar"),
    ("HUD só com o relógio", "relogio"), ("HUD completo", "completo"), ("fixa o placar no HUD", "placar"),
    ("tira o placar do HUD", "sem_placar")])
def test_frases(frase, acao):
    s, args = registry.match(router._norm(frase), frase)  # noqa: SLF001
    assert s.name == "hud_controle" and args == {"acao": acao}


@pytest.mark.parametrize("frase", ["abre a segunda tela", "apaga a luz", "mostra o placar do jogo", "marca dentista quinta às 15h",
                                   "que horas são", "marca um momento com a Ana sexta às 10h"])
def test_frases_de_outros(frase):
    achou = registry.match(router._norm(frase), frase)  # noqa: SLF001
    assert not achou or achou[0].name not in {"hud_controle", "hud_o_que_tem", "estudio_marcar_clipe"}


def test_o_que_tem():
    fala = pedir("o que tem no HUD?").speech
    assert "Dentista" in fala and "24 graus" in fala and "Back in Black" in fala


def test_so_relogio_e_placar_fixo(monkeypatch):
    monkeypatch.setattr(sk, "abrir", lambda: "monitor")
    assert "HUD completo" in pedir("HUD só com o relógio").speech and tipos() == []
    assert "só com o relógio" in pedir("mostra o HUD").speech
    pedir("fixa o placar no HUD")
    assert "placar" in tipos()
    pedir("tira o placar do HUD")
    assert "placar" not in tipos()


def test_sem_janela_e_honesto():
    r = pedir("mostra o HUD")  # nos testes não há desktop
    assert not r.ok and "Não consegui abrir" in r.speech


class Desk:
    def __init__(self, titulos=()):
        self.wins = [SimpleNamespace(hwnd=i, title=t) for i, t in enumerate(titulos, 1)]
        self.log, self.frente = [], 99

    def windows(self):
        return self.wins

    def monitors(self):
        from skills.workspace.layouts import Monitor

        return [Monitor(1, 0, 0, 1920, 1040, True), Monitor(2, 1920, 0, 3840, 1040, False)]

    def foreground(self):
        return self.frente

    def __getattr__(self, nome):
        return lambda *a: self.log.append((nome, *a))


def test_abre_no_monitor_do_jarvis_e_devolve_o_teclado(monkeypatch):
    d = Desk()

    def abre():
        d.wins.append(SimpleNamespace(hwnd=7, title="JARVIS · HUD"))
        d.frente = 7
        return True

    monkeypatch.setattr(sk, "_desktop", lambda: d)
    monkeypatch.setattr(sk, "_abrir_navegador", abre)
    monkeypatch.setattr(sk.time, "sleep", lambda _s: None)
    assert sk.abrir() == "monitor"
    assert ("move", 7, (1920, 0, 1920, 1040)) in d.log and ("focus", 99) in d.log


def test_fecha_so_a_janela_propria(monkeypatch):
    d = Desk(["JARVIS · HUD - Google Chrome", "JARVIS · HUD", "Bloco de notas"])
    monkeypatch.setattr(sk, "_desktop", lambda: d)
    pedir("apaga o HUD")
    assert d.log == [("close", 2)]


# ------------------------------------------------------------------ dados
def test_fonte_fora_some_em_vez_de_mostrar_dado_velho(monkeypatch):
    def cai():
        raise OSError("sem rede")

    monkeypatch.setitem(hud._LEITORES, "clima", cai)  # noqa: SLF001
    hud._cache["clima"]["ts"] = time.time() - 4000  # noqa: SLF001
    asyncio.run(hud._atualizar("clima"))  # noqa: SLF001
    assert "clima" not in tipos()


def test_placar_estimado_vai_sem_numeros(monkeypatch):
    m = {"status": "live", "home_away": "away", "opponent": "Santos", "score": {"home": 0, "away": 0}, "minute": "30'",
         "date": datetime.now().astimezone().isoformat(), "time_known": True, "estimated": True}
    monkeypatch.setattr(sports_provider, "refresh", lambda t: {})
    monkeypatch.setattr(sports_provider, "get_current_or_next_match", lambda t: m)
    p = hud._placar()  # noqa: SLF001
    assert p["gols"] is None and p["minuto"] == "" and (p["casa"], p["fora"]) == ("Santos", "Palmeiras")


def test_compromisso_ignora_dia_inteiro_e_passado(monkeypatch):
    from modules import calendar_hub

    def ev(titulo, dt):
        return {"title": titulo, "start": dt}

    agora = datetime.now()
    monkeypatch.setattr(calendar_hub, "upcoming_events", lambda days, limit: [
        ev("Feriado", agora.strftime("%Y-%m-%d")), ev("Passou", (agora - timedelta(hours=1)).isoformat()),
        ev("Dentista", (agora + timedelta(hours=1)).isoformat())])
    assert hud._compromisso()["titulo"] == "Dentista"  # noqa: SLF001


def test_rota():
    import main

    r = TestClient(main.app, client=("127.0.0.1", 5000)).get("/api/hud")
    assert r.status_code == 200 and "fontes" not in r.json() and r.json()["ligado"]


# ------------------------------------------------------------------ marcadores de clipe
def liga_estudio(minutos=5):
    estudio._save({**estudio._load(), "ativo": True, "desde": time.time() - minutos * 60, "marcas": [], "gravando_desde": None})  # noqa: SLF001


def test_marca_clipe_com_o_tempo_da_gravacao(pc):
    assert "não está ligado" in pedir("marca esse clipe").speech
    liga_estudio()
    assert "5:0" in pedir("marca esse clipe").speech and "comecei a gravar" in pedir("marca esse clipe").speech
    pedir("comecei a gravar")
    data = estudio._load()  # noqa: SLF001
    data["gravando_desde"] -= 192
    estudio._save(data)  # noqa: SLF001
    assert "3:12" in pedir("marca esse clipe: susto no corredor").speech
    pc["ctx"] = "estudio"
    b = bloco("estudio")
    assert b["etapa"] == "GRAVANDO" and b["clipes"] == 3 and b["marcas"][-1] == {"em": 192, "nota": "susto no corredor"}


def test_clipes_saem_no_fim_e_ficam_guardados(monkeypatch):
    liga_estudio()
    pedir("marca esse clipe")
    r = pedir("terminei de gravar")
    assert "1 clipe marcado" in r.speech and "5 minutos" in r.speech and r.cards[0]["data"]["tag"] == "MARCADORES DE CLIPE"
    assert len(pedir("quais são os marcadores de clipe?").cards[0]["data"]["rows"]) == 1


def test_preferencias_salvas_nao_mudam():
    antes = prefs.get_all()
    hud.mudar(so_relogio=True)
    assert prefs.get_all() == antes
