"""V9.6.8, revisão dos #282 a #286: a segunda tela não se fecha sozinha, não aparece a quem não devia e não perde aviso."""
import asyncio
import time

import pytest

from core import runtime
from modules import telao
from tests.test_telao_968 import _ate, _janela, avisos, mesa  # noqa: F401
from tests.test_telao_app_968 import app  # noqa: F401


# ---- 2: a própria janela
def test_a_janela_dos_cartoes_cobrindo_o_monitor_nao_parece_jogo(mesa):  # noqa: F811
    segundo = next(m for m in mesa.mons if not m.primary)
    inteira = (0, 0, *segundo.real)  # barra de tarefas se escondendo: a área livre é o monitor todo
    mesa.janelas = [_janela(telao.JANELA, monitor=segundo.index, processo="pythonw.exe", rect=inteira)]
    assert telao.impede() == "" and telao._forma("briefing", segundo, mesa.janelas) == "cheia"
    mesa.janelas = [_janela("Outra", monitor=segundo.index, processo="jogo.exe", rect=inteira)]
    assert telao.impede() == "jogo"


def test_o_nome_da_janela_e_o_do_app(app):  # noqa: F811
    assert telao.JANELA == app.TELAO_TITLE


# ---- 3: impedimento no meio da abertura
def test_o_que_comeca_durante_a_abertura_segura_os_cartoes(mesa, avisos, monkeypatch):  # noqa: F811
    destino, chegou = telao._destino, []

    def devagar():
        r = destino()
        chegou.append(1)  # o jogo abriu enquanto eu procurava o monitor
        return r

    monkeypatch.setattr(telao, "_destino", devagar)
    monkeypatch.setattr(telao, "impede", lambda tipo="briefing", abrindo=False: "jogo" if chegou else "")

    async def roda():
        telao.preparar("morning")
        await _ate(lambda: chegou and telao._abrindo is None)
        assert telao.pedido() is None

    asyncio.run(roda())


def test_a_primeira_conferida_e_imediata(mesa, avisos, monkeypatch):  # noqa: F811
    monkeypatch.setattr(telao, "CONFERE_S", 60)
    monkeypatch.setattr(telao, "impede", lambda tipo="briefing", abrindo=False: "" if abrindo else "gravacao")

    async def roda():
        t = time.monotonic()
        telao.preparar("morning")
        await _ate(lambda: telao._n and telao.pedido() is None and telao._abrindo is None)
        assert time.monotonic() - t < 2

    telao._n = 0
    asyncio.run(roda())


# ---- 4: visto é estar à vista
def test_a_janela_que_ainda_carrega_nao_conta_como_vista(mesa, avisos):  # noqa: F811
    async def roda():
        telao.preparar("morning")
        await _ate(telao.pedido)
        n = telao.pedido()["id"]
        jogar = asyncio.create_task(telao.jogar())
        for _ in range(5):
            assert telao.para_tela(n, na_tela=False)["aberto"]
            await asyncio.sleep(0.02)
        assert not jogar.done() and not [a for a in avisos if a.get("type") == "telao"]
        telao.para_tela(n, na_tela=True)
        assert await jogar == ""
        await telao.terminou(True)

    asyncio.run(roda())


@pytest.mark.parametrize("hwnd,visivel,monitor,vale", [(7, 1, 3, True), (7, 1, 0, False), (7, 0, 3, False), (0, 1, 3, False)])
def test_o_app_diz_se_ela_esta_dentro_de_um_monitor(app, monkeypatch, hwnd, visivel, monitor, vale):  # noqa: F811
    import types

    monkeypatch.setattr(app, "own_window", lambda _t: hwnd)
    monkeypatch.setattr(app, "_user32", lambda: types.SimpleNamespace(IsWindowVisible=lambda _h: visivel, MonitorFromWindow=lambda _h, _f: monitor))
    assert app.PonteDoTelao(None).telao_visivel() is vale


# ---- 6: um de cada vez
def test_duas_novidades_juntas_so_uma_abre(mesa, avisos):  # noqa: F811
    async def roda():
        antes = telao._n
        await asyncio.gather(telao.novidade("vigia", "um"), telao.novidade("vigia", "dois"))
        assert telao._n == antes + 1 and telao._s["texto"] == "um"
        await telao.fechar("fechado")

    asyncio.run(roda())


def test_o_briefing_toma_o_lugar_da_novidade(mesa, avisos):  # noqa: F811
    async def roda():
        await telao.novidade("vigia", "um")
        assert telao.pedido()["tipo"] == "novidade"
        telao.preparar("morning")
        await _ate(lambda: (telao.pedido() or {}).get("tipo") == "briefing")
        await telao.terminou(True)
        # ainda abrindo, a novidade também perde a vez
        junto = asyncio.create_task(telao.novidade("vigia", "dois"))
        await asyncio.sleep(0)
        telao.preparar("morning")
        await junto
        await _ate(lambda: (telao.pedido() or {}).get("tipo") == "briefing")
        await telao.terminou(True)

    asyncio.run(roda())


def test_pedir_de_novo_enquanto_abre_nao_abre_duas(mesa, avisos):  # noqa: F811
    async def roda():
        antes = telao._n
        dono = telao.preparar("morning")
        assert await telao._abrir("briefing", {"dono": dono}) and telao._n == antes + 1
        await telao.terminou(True)

    asyncio.run(roda())
    assert runtime.manager
