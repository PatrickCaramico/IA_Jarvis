"""V9.6.3: Modo Foco — guardião da atenção (tarefa, avisos guardados, toque de distração e resumo)."""
import asyncio

import pytest

from core import watchers
from core.skills import router
from modules import atencao, focus
from skills import foco


def say(phrase):
    return asyncio.run(router.try_fast_path(phrase))


@pytest.fixture(autouse=True)
def limpa():
    focus.session.__init__()
    foco._guarda.reset()
    yield
    focus.session.__init__()


@pytest.mark.parametrize("frase,esperado", [
    ("foco em relatório por 50 minutos", {"tarefa": "relatório", "minutos": 50}),
    ("modo foco no TCC", {"tarefa": "TCC", "minutos": 25}),
    ("vou focar na edição do vídeo por 40 minutos", {"tarefa": "edição do vídeo", "minutos": 40}),
])
def test_parse_inicio(frase, esperado):
    assert foco.parse_inicio(router._norm(frase), frase) == esperado


@pytest.mark.parametrize("frase", ["modo foco em 30 minutos", "foco em relatório por 300 minutos", "liga o modo foco"])
def test_parse_inicio_nao_pega(frase):
    assert foco.parse_inicio(router._norm(frase), frase) is None


def test_inicia_com_tarefa(real_skills):
    async def run():
        r = await router.try_fast_path("foco em relatório por 50 minutos")
        st = focus.session.status()
        focus.stop_focus()
        return r, st

    r, st = asyncio.run(run())
    assert r.speech == "Foco em relatório por 50 minutos, senhor. Guardo os avisos que não forem urgentes até o fim."
    assert st["tarefa"] == "relatório" and st["focus_duration"] == 3000 and st["phase"] in ("work", "idle")


def test_distracao():
    assert foco.distracao("chrome.exe", "Vídeo legal - YouTube - Google Chrome", "relatório", []) == "youtube"
    assert foco.distracao("chrome.exe", "Vídeo legal - YouTube", "editar vídeo do YouTube", []) is None
    assert foco.distracao("chrome.exe", "Vídeo legal - YouTube", "relatório", ["youtube"]) is None
    assert foco.distracao("valorant.exe", "VALORANT", "relatório", []) == "jogos"
    assert foco.distracao("code.exe", "foco.py - Visual Studio Code", "relatório", []) is None


def test_guarda_um_toque_por_episodio():
    focus.session.active, focus.session.phase = True, "work"
    g = foco._Guarda()
    assert g.passo(0, "youtube") is False
    assert g.passo(30, "youtube") is False
    assert g.passo(61, "youtube") is True
    assert g.passo(120, "youtube") is False
    assert g.passo(130, None) is False
    assert g.passo(140, "youtube") is False and g.passo(201, "youtube") is True
    assert focus.session.distracoes == 2


def test_toque():
    focus.session.active, focus.session.phase, focus.session.tarefa = True, "work", "relatório"
    focus.session.end_time = __import__("time").monotonic() + 18 * 60 + 30
    assert foco.toque("youtube") == "Senhor, o foco agora é relatório. Faltam 18 minutos. Isso pode esperar."


def test_avisos_guardados_no_foco(monkeypatch):
    from core import runtime

    enviados = []

    async def broadcast(msg):
        enviados.append(msg)

    monkeypatch.setattr(runtime.manager, "broadcast", broadcast)
    monkeypatch.setattr(runtime, "notify", lambda *a, **k: None)
    monkeypatch.setattr(runtime, "track", lambda coro: coro.close())
    focus.session.active, focus.session.phase = True, "work"
    asyncio.run(watchers.deliver_alert("conta", "Senhor, a conta de luz vence amanhã."))
    assert enviados == [] and [(r["cat"], r["texto"]) for r in atencao.retidos()] == [
        ("conta", "Senhor, a conta de luz vence amanhã.")]
    asyncio.run(watchers.deliver_alert("remedio", "Senhor, hora do remédio: losartana."))
    assert enviados[-1]["text"] == "Senhor, hora do remédio: losartana."  # urgente passa


def test_resumo_fim():
    focus.session.tarefa, focus.session.distracoes = "relatório", 1
    atencao.reter("conta", "Senhor, a conta de luz vence amanhã.", "foco")
    assert focus.resumo_fim(50, atencao.retidos()) == ("Sessão de foco em relatório concluída, senhor: 50 minutos, 1 distração. "
                                    "Enquanto isso, guardei 1 aviso: Senhor, a conta de luz vence amanhã.")
    focus.session.tarefa, focus.session.distracoes = "", 0
    assert focus.resumo_fim(25) == "Sessão de foco concluída, senhor: 25 minutos, sem distrações."


def test_parar_devolve_os_guardados():
    async def run():
        focus.start_focus(minutes=25, tarefa="relatório")
        atencao.reter("conta", "Senhor, a conta de luz vence amanhã.", "foco")
        enviados = []

        async def bc(msg):
            enviados.append(msg)

        focus._ws_broadcaster, antigo = bc, focus._ws_broadcaster
        try:
            msg = focus.stop_focus()
            await asyncio.sleep(0.05)
        finally:
            focus._ws_broadcaster = antigo
        return msg, enviados

    msg, enviados = asyncio.run(run())
    assert msg == "Modo Foco cancelado e som desligado. Enquanto isso, guardei 1 aviso: Senhor, a conta de luz vence amanhã."
    assert any(e.get("type") == "response" and "conta de luz" in str(e["cards"]) for e in enviados)


def test_liberar(real_skills):
    assert say("libera o YouTube no foco").speech == "Combinado, senhor: youtube não conta mais como distração no foco."
    assert foco._load()["liberados"] == ["youtube"]
    assert say("volta a vigiar o YouTube no foco").speech.startswith("Combinado, senhor: volto a avisar")
    assert foco._load()["liberados"] == []


def test_servico_toca_uma_vez(monkeypatch):
    focus.session.active, focus.session.phase, focus.session.tarefa = True, "work", "relatório"
    focus.session.end_time = __import__("time").monotonic() + 600
    t = {"v": 0.0}
    monkeypatch.setattr(foco.time, "monotonic", lambda: t["v"])
    monkeypatch.setattr(foco, "janela_frente", lambda: ("chrome.exe", "Algo - YouTube"))
    falas = []

    async def deliver(kind, text):
        falas.append((kind, text))

    async def sleep(_s):
        raise asyncio.CancelledError

    monkeypatch.setattr(watchers, "deliver_alert", deliver)
    monkeypatch.setattr(foco.asyncio, "sleep", sleep)
    for v in (0, 30, 65, 90):
        t["v"] = v
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(foco.guardiao_foco())
    assert len(falas) == 1 and falas[0][0] == "foco"
