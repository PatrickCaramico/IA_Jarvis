"""V9.6.8: a janela dos cartões no app do Windows (desktop/jarvis_desktop.py), sem abrir janela nenhuma."""
from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import pytest


@pytest.fixture
def app():
    spec = importlib.util.spec_from_file_location("jarvis_desktop_telao", Path(__file__).resolve().parents[2] / "desktop" / "jarvis_desktop.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Janela:
    fechada = False

    def destroy(self):
        self.fechada = True


@pytest.fixture
def ponte(app, monkeypatch):
    b = app.Bridge()
    b._telas = [app.Tela("P", 0, 0, 1920, 1080, 0, 0, 1920, 1020, 120, True), app.Tela("S", -1920, 0, 1920, 1080, -1920, 0, 1920, 1032, 96)]
    b._dpi_app = 120
    b.abertas = []

    def abrir(n, lugar, _fim, _ainda):
        j = Janela()
        b.abertas.append((n, lugar, j))
        return j

    def pede(p):
        b._telao_quer = p
        b._por_telao()

    b.pede = pede
    monkeypatch.setattr(app, "abrir_telao", abrir)
    return b


@pytest.mark.parametrize("texto", [100, 130])
@pytest.mark.parametrize("tipo,forma", [("briefing", "cheia"), ("briefing", "canto"), ("novidade", "canto")])
def test_cabe_na_area_livre_de_qualquer_tela(app, tipo, forma, texto):
    for aw, ah in [(1920, 1032), (1280, 680), (400, 300)]:
        t = app.Tela("S", -aw, 0, aw, ah + 48, -aw, 0, aw, ah, 96)
        x, y, w, h = app.lugar_do_telao(t, tipo, 120, forma, texto)
        assert w > 0 and h > 0 and t.ax <= x and x + w <= t.ax + aw and t.ay <= y and y + h <= t.ay + ah


def test_no_canto_nao_cobre_o_meio_nem_os_botoes_da_janela(app):
    t = app.Tela("S", -1920, 0, 1920, 1080, -1920, 0, 1920, 1032, 96)
    assert app.lugar_do_telao(t, "briefing", 120, "cheia") == (-1920, 0, 1920, 1032)
    for texto in (100, 115, 130):
        x, y, w, h = app.lugar_do_telao(t, "briefing", 120, "canto", texto)
        assert x > -960 and y >= 48
    assert w > app.lugar_do_telao(t, "briefing", 120, "canto")[2]  # letra maior, janela maior


def test_mesma_janela_muda_de_lugar_sem_nascer_de_novo(app, ponte, monkeypatch):
    moveu = []
    monkeypatch.setattr(app, "mover_telao", moveu.append)
    p = {"id": 1, "monitor": "S", "tipo": "briefing", "forma": "cheia", "texto": 100}
    ponte.pede(p)
    ponte.pede({**p, "forma": "canto"})
    ponte.pede({**p, "forma": "canto"})
    assert len(ponte.abertas) == 1 and len(moveu) == 1 and moveu[0][2] < 1920
    ponte._telas[1] = ponte._telas[1]._replace(x=1920, ax=1920)  # o Windows mudou o monitor de lugar
    ponte.pede({**p, "forma": "canto"})
    assert moveu[-1][0] > 1920 + 960
    ponte._telas[1] = ponte._telas[1]._replace(principal=True)  # virou a principal: a tela de trabalho fica livre
    ponte.pede({**p, "forma": "canto"})
    assert ponte.abertas[0][2].fechada and ponte._telao is None


def test_abre_uma_vez_troca_e_fecha(ponte):
    ponte.pede({"id": 1, "monitor": "S", "tipo": "briefing"})
    ponte.pede({"id": 1, "monitor": "S", "tipo": "briefing"})
    assert len(ponte.abertas) == 1 and ponte.abertas[0][1][0] < 0
    ponte.pede({"id": 2, "monitor": "S", "tipo": "novidade"})
    assert ponte.abertas[0][2].fechada and not ponte.abertas[1][2].fechada
    ponte.pede({})
    assert ponte.abertas[1][2].fechada and ponte._telao is None


@pytest.mark.parametrize("monitor", ["P", "sumiu"])
def test_nunca_no_principal_nem_em_monitor_que_nao_existe(ponte, monitor):
    ponte.pede({"id": 1, "monitor": monitor, "tipo": "briefing"})
    assert ponte.abertas == []


def test_aviso_de_fim_de_uma_janela_antiga_nao_fecha_a_nova(ponte, monkeypatch):
    chamou = []
    monkeypatch.setattr(ponte, "telao", chamou.append)
    ponte._telao_id = 2
    ponte.telao_fim(1)
    assert chamou == []
    ponte.telao_fim(2)
    assert chamou == [None]


def test_falha_ao_abrir_nao_derruba_o_app(app, ponte, monkeypatch):
    def quebra(*_a):
        raise RuntimeError("a janela não nasceu")

    monkeypatch.setattr(app, "abrir_telao", quebra)
    ponte.pede({"id": 1, "monitor": "S", "tipo": "briefing"})
    assert ponte._telao is None


def test_o_mesmo_pedido_reabre_depois_de_a_ilha_recarregar_ou_de_uma_falha(app, ponte, monkeypatch):
    p = {"id": 1, "monitor": "S", "tipo": "briefing"}
    ponte.pede(p)
    ponte.pede({})  # a ilha ficou sem resposta
    ponte.pede(p)
    assert len(ponte.abertas) == 2 and ponte._telao is ponte.abertas[1][2]
    ponte.pede({})
    abrir, falhas = app.abrir_telao, [1]

    def uma_falha(*a):
        if falhas.pop() if falhas else 0:
            raise RuntimeError("a janela não nasceu")
        return abrir(*a)

    monkeypatch.setattr(app, "abrir_telao", uma_falha)
    ponte.pede(p)
    assert ponte._telao is None
    ponte.pede(p)
    assert ponte._telao is ponte.abertas[2][2]


@pytest.mark.parametrize("no_meio,aparece", [(None, True), ({}, False), ({"id": 2, "monitor": "S"}, False)])
def test_impedimento_enquanto_carrega_nao_deixa_os_cartoes_piscarem(app, monkeypatch, no_meio, aparece):
    """A janela leva segundos para carregar: chegou visita nesse meio tempo, ela morre sem sair de fora da tela."""
    b = app.Bridge()
    b._telas = [app.Tela("S", -1920, 0, 1920, 1080, -1920, 0, 1920, 1032, 96)]
    moveu, janelas = [], []

    class Carregou:
        def wait(self, _s):
            if no_meio is not None:
                b._telao_quer = no_meio

    class Win(Janela):
        def __init__(self):
            super().__init__()
            self.events = types.SimpleNamespace(loaded=Carregou())
            janelas.append(self)

    monkeypatch.setitem(sys.modules, "webview", types.SimpleNamespace(create_window=lambda *_a, **_k: Win()))
    monkeypatch.setattr(app, "own_window", lambda _t: 7)
    monkeypatch.setattr(app, "mostrar_janela", lambda *_a: None)
    monkeypatch.setattr(app, "_user32", lambda: types.SimpleNamespace(GetForegroundWindow=lambda: 0, GetWindowLongW=lambda *_a: 0, SetWindowLongW=lambda *_a: 0))
    monkeypatch.setattr(app, "mover_telao", moveu.append)
    b._telao_quer = {"id": 1, "monitor": "S", "tipo": "novidade"}
    b._por_telao()
    assert bool(moveu) is aparece and janelas[0].fechada is not aparece and (b._telao is not None) is aparece


@pytest.mark.parametrize("texto", ["grande", None, [], float("inf"), -5, 10**9])
def test_tamanho_de_letra_estranho_nao_impede_a_janela(ponte, texto):
    ponte.pede({"id": 1, "monitor": "S", "tipo": "novidade", "texto": texto})
    assert len(ponte.abertas) == 1 and 0 < ponte.abertas[0][1][2] <= 1920
