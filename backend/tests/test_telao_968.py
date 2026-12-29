"""V9.6.8: os cartões do briefing e da novidade importante na segunda tela (modules/telao.py)."""
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest

from core import runtime, session, voice_route
from core.skills import SkillContext, executor, registry
from modules import access, atencao, ilha_telas, palavra_jarvis, prefs, telao
from skills.tela_jarvis import tela
from skills.workspace.layouts import Monitor


def _mon(i, left, principal):
    return Monitor(index=i, left=left, top=0, right=left + 1920, bottom=1032, primary=principal, id=f"M{i}", real=(1920, 1080))


class Mesa:
    def __init__(self):
        self.mons = [_mon(1, 0, True), _mon(2, -1920, False)]
        self.janelas = []

    def monitors(self):
        return self.mons

    def windows(self):
        return self.janelas


def _janela(titulo, monitor=1, processo="x.exe", rect=(0, 0, 800, 600), maximized=False, minimized=False):
    return SimpleNamespace(title=titulo, process=processo, monitor=monitor, minimized=minimized, maximized=maximized, rect=rect)


@pytest.fixture
def mesa(monkeypatch):
    m = Mesa()
    import skills.workspace.desktop as wd

    monkeypatch.setattr(tela, "get_desktop", lambda: m)
    monkeypatch.setattr(wd, "get_desktop", lambda: m)
    monkeypatch.setattr(ilha_telas, "aberta", lambda: True)
    monkeypatch.setattr(palavra_jarvis, "_recording", lambda: False)
    monkeypatch.setattr(palavra_jarvis, "_in_meeting", lambda: False)
    monkeypatch.setattr(palavra_jarvis, "_notification_state", lambda: 5)
    monkeypatch.setattr(telao, "PASSO_S", 0.01)
    monkeypatch.setattr(telao, "CONFERE_S", 0.02)
    monkeypatch.setattr(telao, "DESPEDIDA_S", 0.05)
    access.reset_for_tests(access.UNLOCKED)
    yield m
    access.reset_for_tests(access.LOCKED)


@pytest.fixture
def avisos(monkeypatch):
    saiu = []

    async def broadcast(msg, *_a, **_k):
        saiu.append(msg)

    monkeypatch.setattr(runtime.manager, "broadcast", broadcast)
    return saiu


def _telao(avisos):
    return [(a["na_tela"], a["motivo"]) for a in avisos if a.get("type") == "telao"]


INICIO = {"type": "briefing_start", "mode": "morning", "title": "Bom dia", "tabs": [], "greeting": "Bom dia", "opening": "PANORAMA", "opening_sub": "",
          "text": "Bom dia, senhor.", "total": 1, "plan": []}
CARTAO = {"kind": "weather", "label": "CLIMA"}
PASSO = {"type": "briefing_step", "index": 0, "total": 1, "tab": "clima", "progress": "Clima", "card": CARTAO, "text": "Sol."}


# ------------------------------------------------------------------ quando pode
def test_padrao_joga_para_o_monitor_que_nao_e_o_principal(mesa):
    assert telao.escolha() == "tudo" and telao.animado() and telao.impede() == "" and telao.impede("novidade") == ""
    assert telao.situacao() == {"pode": True, "motivo": "", "monitor": 2, "lado": "esquerda", "forma": "cheia"}


@pytest.mark.parametrize("ctx,briefing,novidade", [("gamer", "gamer", "gamer"), ("estudio", "gravacao", "gravacao"), ("jogo", "jogo", "jogo"),
                                                   ("partida", "jogo", "jogo"), ("noite", "", "calado"), ("foco", "", "calado"), ("silencio", "", "calado")])
def test_contexto_segura(mesa, monkeypatch, ctx, briefing, novidade):
    monkeypatch.setattr(atencao, "contexto", lambda: ctx)
    assert (telao.impede(), telao.impede("novidade")) == (briefing, novidade)


@pytest.mark.parametrize("estado", [access.GUEST, access.LOCKED])
def test_visita_ou_bloqueada_nunca(mesa, monkeypatch, estado):
    monkeypatch.setattr(access, "enforcement_active", lambda: True)
    access.reset_for_tests(estado)
    assert telao.impede() == "acesso"


def test_modo_familia_com_o_rosto_pausando_tambem_segura(mesa, monkeypatch):
    monkeypatch.setattr(access, "_familia_pausada", True)
    assert telao.impede() == "acesso"


def test_gravacao_e_tela_compartilhada(mesa, monkeypatch):
    for titulo, processo in [("Você está compartilhando sua tela", "chrome.exe"), ("Meet – abc-defg-hij - Google Chrome", "chrome.exe"),
                             ("Reunião semanal", "ms-teams.exe"), ("meet.google.com is sharing your screen.", "chrome.exe")]:
        mesa.janelas = [_janela(titulo, processo=processo)]
        assert telao.impede() == "compartilhando", titulo
    mesa.janelas = [_janela("Receitas de carne (meat) - Google Chrome", processo="chrome.exe")]
    assert telao.impede() == ""
    monkeypatch.setattr(palavra_jarvis, "_notification_state", lambda: 4)
    assert telao.impede() == "compartilhando"
    monkeypatch.setattr(palavra_jarvis, "_recording", lambda: True)
    assert telao.impede() == "gravacao"


def test_um_monitor_so_ou_a_central_ja_la(mesa, monkeypatch):
    mesa.janelas = [_janela("J.A.R.V.I.S. - Pessoal - Edge", monitor=2)]
    assert telao.impede(abrindo=True) == "central" and telao.impede() == ""  # abrir a central lá no meio não derruba os cartões
    mesa.mons = mesa.mons[:1]
    assert telao.impede() == "monitor"
    monkeypatch.setattr(ilha_telas, "aberta", lambda: False)
    assert telao.impede() == "app"


def test_a_tela_principal_fica_livre_mesmo_se_for_a_tela_do_jarvis(mesa):
    from skills.tela_jarvis import save_prefs

    save_prefs(monitor=1)
    assert telao.impede() == "monitor"


def test_escolha_do_senhor(mesa):
    prefs.update(telao="briefing")
    assert (telao.impede(), telao.impede("novidade")) == ("", "so_briefing")
    prefs.update(telao="nunca")
    assert telao.impede() == "nunca"


CHEIA = (-1920, 0, 0, 1080)


# ------------------------------------------------------------------ canto ou tela cheia
@pytest.mark.parametrize("janela,forma", [
    (_janela("Planilha", 2, maximized=True, rect=(-1928, -8, 8, 1040)), "canto"),
    (_janela("Um filme - YouTube", 2, "chrome.exe", CHEIA), "canto"),
    (_janela("Filme - VLC", 2, "vlc.exe", CHEIA), "canto"),
    (_janela("Bloco de notas", 2), "cheia"),
    (_janela("Planilha", 1, maximized=True), "cheia"),  # na principal não atrapalha
    (_janela("Planilha", 2, maximized=True, minimized=True), "cheia")])
def test_tela_ocupada_vai_para_o_canto(mesa, janela, forma):
    mesa.janelas = [janela]
    assert telao.situacao()["forma"] == forma and telao.situacao()["pode"]


def test_o_senhor_escolhe_o_tamanho(mesa):
    prefs.update(telao_lugar="canto")
    assert telao.situacao()["forma"] == "canto"
    prefs.update(telao_lugar="cheia")
    mesa.janelas = [_janela("Planilha", 2, maximized=True)]
    assert telao.situacao()["forma"] == "cheia"


def test_jogo_em_tela_cheia_na_segunda_tela_segura_tudo(mesa):
    """O contexto só olha o monitor principal: um jogo na segunda tela passava despercebido."""
    mesa.janelas = [_janela("Meu jogo", 2, "jogo.exe", CHEIA)]
    assert (telao.impede(), telao.impede("novidade")) == ("jogo", "jogo")


def test_abriram_um_video_no_meio_e_os_cartoes_saem_da_frente(mesa, avisos):
    async def roda():
        n = await _no_telao()
        assert telao.pedido()["forma"] == "cheia"
        mesa.janelas = [_janela("Filme", 2, "vlc.exe", CHEIA)]
        await _ate(lambda: telao.pedido()["forma"] == "canto")
        mesa.janelas = []
        await asyncio.sleep(0.1)
        assert telao.pedido()["forma"] == "canto" and telao.pedido()["id"] == n  # não fica crescendo e encolhendo; é a mesma janela
        assert telao.para_tela(n)["forma"] == "canto"
        await telao.fechar("fim")

    asyncio.run(roda())


def test_trocaram_a_tela_principal_no_meio_e_os_cartoes_mudam_de_monitor(mesa, avisos):
    async def roda():
        n = await _no_telao()
        await _ate(lambda: _telao(avisos) == [(True, "")])
        telao.acompanhar(INICIO)
        mesa.mons = [_mon(1, 0, True), _mon(2, 1920, False)]
        mesa.mons[0].id, mesa.mons[1].id = "M2", "M1"  # a que era a segunda virou a principal
        await _ate(lambda: telao.pedido()["monitor"] == "M1")
        novo = telao.pedido()["id"]
        assert novo != n and telao.para_tela(n) == {"aberto": False}
        assert telao.para_tela(novo)["briefing"]["title"] == "Bom dia" and telao.para_tela(novo)["lado"] == "direita"
        await _ate(lambda: _telao(avisos) == [(True, ""), (True, "")])
        await telao.fechar("fim")

    asyncio.run(roda())


# ------------------------------------------------------------------ o briefing
async def _ate(cond, prazo=4.0):
    fim = time.monotonic() + prazo  # pelo relógio: contar as voltas de 10 ms acabava antes da hora
    while time.monotonic() < fim:
        if cond():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("não aconteceu no prazo")


async def _no_telao():
    telao.preparar("morning")
    await _ate(lambda: telao.pedido())
    n = telao.pedido()["id"]
    telao.para_tela(n)
    return n


def test_briefing_inteiro_um_a_um_e_some_sozinho(mesa, avisos):
    async def roda():
        n = await _no_telao()
        assert telao.pedido() == {"id": n, "monitor": "M2", "tipo": "briefing", "forma": "cheia", "texto": 100} and telao.para_tela(n)["briefing"] is None
        await _ate(lambda: _telao(avisos) == [(True, "")])
        telao.acompanhar(INICIO)
        assert telao.para_tela(n)["briefing"]["cards"] == []
        telao.acompanhar(PASSO)
        b = telao.para_tela(n)["briefing"]
        assert b["cards"] == [CARTAO] and b["current"] == CARTAO and b["index"] == 0 and b["speech"] == "Sol."
        telao.acompanhar({"type": "briefing_end", "closing": "Bom trabalho."})
        await telao.terminou(False)
        assert telao.para_tela(n)["briefing"]["speech"] == "Bom trabalho."  # ainda à vista na despedida
        await _ate(lambda: telao.pedido() is None)

    asyncio.run(roda())
    assert _telao(avisos) == [(True, ""), (False, "fim")]
    assert all(a["so_pc"] for a in avisos if a["type"] == "telao")


@pytest.mark.parametrize("motivo", ["trazido", "fechado"])
def test_trazer_e_fechar_e_jogar_de_novo(mesa, avisos, motivo):
    async def roda():
        n = await _no_telao()
        await _ate(lambda: _telao(avisos))
        telao.acompanhar(INICIO)
        assert await telao.fechar(motivo) and not await telao.fechar(motivo)
        assert telao.para_tela(n) == {"aberto": False}
        assert await telao.jogar() == ""
        assert telao.para_tela(telao.pedido()["id"])["briefing"]["title"] == "Bom dia"  # volta de onde estava
        await telao.terminou(True)

    asyncio.run(roda())
    assert _telao(avisos)[:2] == [(True, ""), (False, motivo)]


@pytest.mark.parametrize("no_meio", ["visita", "gamer", "monitor"])
def test_impedimento_no_meio_devolve_para_a_central(mesa, avisos, monkeypatch, no_meio):
    monkeypatch.setattr(access, "enforcement_active", lambda: True)

    async def roda():
        await _no_telao()
        await _ate(lambda: _telao(avisos))
        if no_meio == "visita":
            access.reset_for_tests(access.GUEST)
        elif no_meio == "gamer":
            monkeypatch.setattr(atencao, "contexto", lambda: "gamer")
        else:
            mesa.mons = mesa.mons[:1]
        await _ate(lambda: telao.pedido() is None)

    asyncio.run(roda())
    assert _telao(avisos) == [(True, ""), (False, "impedido")]


def test_janela_que_nao_abre_ou_some_nao_prende_o_briefing(mesa, avisos, monkeypatch):
    monkeypatch.setattr(telao, "ABRIR_S", 0.05)
    monkeypatch.setattr(telao, "SUMIU_S", 0.05)

    async def nao_abre():
        telao.preparar("morning")
        await _ate(lambda: telao.pedido())
        await _ate(lambda: telao.pedido() is None)

    asyncio.run(nao_abre())
    assert _telao(avisos) == []  # a central nunca saiu do palco dela

    async def some():
        await _no_telao()
        await _ate(lambda: _telao(avisos)[-1:] == [(False, "impedido")])

    asyncio.run(some())


@pytest.mark.parametrize("modo,remoto", [("topic:saude", False), ("topic:agenda", False), ("morning", True)])
def test_tela_por_assunto_e_pedido_do_celular_ficam_onde_estao(mesa, avisos, modo, remoto):
    async def roda():
        marca = voice_route._remote.set(remoto)  # noqa: SLF001
        try:
            telao.preparar(modo)
            await asyncio.sleep(0.05)
        finally:
            voice_route._remote.reset(marca)  # noqa: SLF001
        assert telao.pedido() is None and await telao.jogar() == "sem_briefing"

    asyncio.run(roda())


def test_janela_de_um_pedido_antigo_ouve_que_acabou(mesa, avisos):
    async def roda():
        n = await _no_telao()
        assert telao.para_tela(n - 1) == {"aberto": False} and telao.para_tela()["aberto"]
        await telao.fechar("fim")

    asyncio.run(roda())


def test_o_fluxo_do_briefing_passa_pelo_telao(mesa, avisos, monkeypatch):
    """O briefing de verdade: os mesmos cartões que a central recebe, na mesma ordem."""
    from core import briefing_flow

    vistos = []
    monkeypatch.setattr(telao, "acompanhar", lambda ev: vistos.append(ev["type"]))
    prefs.update(silent_mode=True)
    monkeypatch.setattr(briefing_flow, "SILENT_STEP_SECONDS", 0.01)

    class Musica:
        async def wait_pause(self): ...
        async def wait_ready(self, say=None): ...
        async def finish(self, cancelado): ...

    dados = {"mode": "afternoon", "title": "t", "tabs": [], "greeting": "", "opening": "o", "opening_sub": "", "opening_speech": "", "readiness": None,
             "closing": "", "speech": "fala", "segments": [{"tab": "clima", "progress": "", "speech": "Sol.", "card": CARTAO}]}
    asyncio.run(briefing_flow.run_sequence("boa tarde", session.turn_id, dados, 10, Musica()))
    assert vistos == ["briefing_start", "briefing_step", "briefing_end"]


# ------------------------------------------------------------------ a novidade
def _novidade(kind, texto="Texto do aviso"):
    async def roda():
        await telao.novidade(kind, texto)
        return telao.para_tela()

    return asyncio.run(roda())


def test_so_o_importante_vai(mesa, avisos):
    assert atencao.info("vigia").urgencia == "critica"
    d = _novidade("vigia")
    assert d["aberto"] and d["critica"] and d["texto"] == "Texto do aviso" and "briefing" not in d
    telao.reset_for_tests()
    comum = next(k for k, c in atencao.CATEGORIAS.items() if c.urgencia in {"normal", "baixa"})
    assert _novidade(comum) == {"aberto": False}


def test_novidade_vai_no_canto_e_voa_como_o_briefing(mesa, avisos):
    async def roda():
        await telao.novidade("vigia", "Porta aberta")
        assert telao.pedido()["forma"] == "canto"
        telao.para_tela(telao.pedido()["id"])
        await _ate(lambda: any(a.get("type") == "telao" for a in avisos))
        await telao.fechar("fim")

    asyncio.run(roda())
    saiu = [a for a in avisos if a.get("type") == "telao"]
    assert [(a["tipo"], a["na_tela"]) for a in saiu] == [("novidade", True)] and "Porta" not in str(saiu)


def test_novidade_pessoal_nao_diz_qual(mesa, avisos):
    d = _novidade("remedio", "Hora do remédio da pressão")
    assert d["titulo"] == "aviso pessoal" and "pressão" not in str(d)


def test_novidade_nunca_por_cima_do_briefing(mesa, avisos):
    async def roda():
        n = await _no_telao()
        await telao.novidade("vigia", "x")
        assert telao.pedido()["id"] == n
        await telao.fechar("fechado")
        await telao.novidade("vigia", "x")  # o briefing segue na central: a novidade também
        assert telao.pedido() is None

    asyncio.run(roda())


def test_aviso_de_verdade_chega_ao_telao_e_travada_nao(mesa, avisos, monkeypatch):
    from core import watchers

    chegou = []

    async def novidade(kind, texto):
        chegou.append((kind, texto))

    monkeypatch.setattr(telao, "novidade", novidade)

    async def roda(locked):
        await watchers._mostrar_e_falar("vigia", "Porta aberta", {"acao": "tela", "id": "1", "forcar": False}, locked, False, None, None, None, None, None)  # noqa: SLF001
        await asyncio.sleep(0)

    asyncio.run(roda(False))
    asyncio.run(roda(True))
    assert chegou == [("vigia", "Porta aberta")]


# ------------------------------------------------------------------ rota, preferência e habilidade
def test_rotas_so_neste_pc_e_com_a_central_liberada():
    from modules import so_no_pc

    assert so_no_pc.recusa_rota("GET", "/api/telao") and so_no_pc.recusa_rota("POST", "/api/telao/trazer")
    assert {"telao", "telao_animacao", "telao_lugar"} <= so_no_pc.PREFS_SO_PC


def test_preferencia_invalida():
    assert prefs.validate_patch({"telao": "sempre"}) and prefs.validate_patch({"telao_animacao": "sim"})
    assert prefs.validate_patch({"telao_lugar": "meio"})
    assert prefs.validate_patch({"telao": "nunca", "telao_animacao": False, "telao_lugar": "canto"}) is None


@pytest.mark.parametrize("frase,acao", [
    ("traz o briefing de volta", "trazer"), ("traz os cartoes de volta para a central", "trazer"), ("jarvis, volta os cartoes pra ca", "trazer"),
    ("fecha os cartoes da outra tela", "fechar"), ("some com os cartoes", "fechar"), ("limpa a segunda tela", "fechar"),
    ("joga o briefing para a segunda tela", "jogar"), ("manda os cartoes pra outra tela", "jogar"), ("mostra o briefing na tela do lado", "jogar")])
def test_frases(real_skills, frase, acao):
    achou = registry.match(frase, frase)
    assert achou and achou[0].name == "cartoes_segunda_tela" and achou[1] == {"acao": acao}


@pytest.mark.parametrize("frase", ["briefing", "fecha o briefing do projeto", "pesquisa na segunda tela", "traz a ilha para a tela principal",
                                   "manda a ilha para a outra tela", "fecha a janela", "usa a tela da direita"])
def test_frases_dos_outros(real_skills, frase):
    achou = registry.match(frase, frase)
    assert not achou or achou[0].name != "cartoes_segunda_tela"


def test_habilidade_diz_a_verdade(real_skills, mesa, avisos):
    r = asyncio.run(executor.execute("cartoes_segunda_tela", {"acao": "jogar"}, SkillContext()))
    assert not r.ok and "Não há briefing" in r.speech
    r = asyncio.run(executor.execute("cartoes_segunda_tela", {"acao": "trazer"}, SkillContext()))
    assert not r.ok and "Não há cartões" in r.speech
    prefs.update(telao="nunca")

    async def roda():
        telao.preparar("morning")
        return await executor.execute("cartoes_segunda_tela", {"acao": "jogar"}, SkillContext())

    r = asyncio.run(roda())
    assert not r.ok and "desligado nas configurações" in r.speech


@pytest.mark.parametrize("frase", ["traz tudo de volta", "jarvis, traz tudo pra tela principal", "volta tudo para a central", "traga tudo de volta para ca",
                                   "traz tudo da outra tela"])
def test_frases_de_trazer_tudo(real_skills, frase):
    achou = registry.match(frase, frase)
    assert achou and achou[0].name == "tudo_de_volta"


@pytest.mark.parametrize("frase", ["traz tudo", "volta tudo", "me conta tudo de volta ao mundo", "quero tudo de volta", "traz tudo sobre o palmeiras"])
def test_frases_que_nao_sao_trazer_tudo(real_skills, frase):
    achou = registry.match(frase, frase)
    assert not achou or achou[0].name != "tudo_de_volta"


def test_trazer_tudo_diz_so_o_que_veio(real_skills, mesa, avisos, monkeypatch):
    from modules import desk

    monkeypatch.setattr(ilha_telas, "monitores", lambda: mesa.mons)

    async def roda():
        async def pede():
            return (await executor.execute("tudo_de_volta", {}, SkillContext())).speech

        assert await pede() == "Já está tudo na tela principal, senhor."
        desk.update_config({"ilha": {"tela": "M2"}})
        await _no_telao()
        assert await pede() == "De volta na tela principal, senhor: os cartões e a ilha."
        assert telao.pedido() is None and desk.config()["ilha"]["tela"] == "M1"
        desk.update_config({"ilha": {"tela": "M2"}})
        assert await pede() == "De volta na tela principal, senhor: a ilha."
        await telao.terminou(True)

    asyncio.run(roda())


def test_a_janela_recebe_o_tema_da_central_e_nada_alem_dele(mesa, avisos, monkeypatch):
    from modules import focus

    base = prefs.get_all()
    agora = {**base, "background_style": "space", "fan_mode_enabled": True, "fan_team": "palmeiras",
             "modo_fa": {"ativo": True, "assistido": False, "cinema": "CINEMA PRIVADO", "assento": "F7"}}
    monkeypatch.setattr(prefs, "get_all", lambda: agora)

    async def roda():
        n = await _no_telao()
        tema = telao.para_tela(n)["tema"]
        assert tema["background_style"] == "space" and tema["fan_team"] == "palmeiras" and tema["modo"] == ""
        assert tema["modo_fa"] == {"ativo": True, "assistido": False}  # do Modo Fã, só se está ligado
        assert set(tema) == {*telao._APARENCIA, "modo"} and "PRIVADO" not in str(tema)
        agora["background_style"] = "classic"  # trocou no meio do briefing
        monkeypatch.setattr(focus, "holding", lambda: True)
        assert telao.para_tela(n)["tema"]["background_style"] == "classic" and telao.para_tela(n)["tema"]["modo"] == "foco"
        assert "tema" not in telao.para_tela(n - 1)  # janela antiga não recebe nada

    asyncio.run(roda())
