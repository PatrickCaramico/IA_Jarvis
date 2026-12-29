"""V9.6.8: a janela dos cartões no app do Windows (desktop/jarvis_desktop.py), sem abrir janela nenhuma."""
from __future__ import annotations

import importlib.util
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

    def abrir(n, lugar, _fim):
        j = Janela()
        b.abertas.append((n, lugar, j))
        return j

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
    ponte._por_telao(p)
    ponte._por_telao({**p, "forma": "canto"})
    ponte._por_telao({**p, "forma": "canto"})
    assert len(ponte.abertas) == 1 and len(moveu) == 1 and moveu[0][2] < 1920
    ponte._telas[1] = ponte._telas[1]._replace(x=1920, ax=1920)  # o Windows mudou o monitor de lugar
    ponte._por_telao({**p, "forma": "canto"})
    assert moveu[-1][0] > 1920 + 960
    ponte._telas[1] = ponte._telas[1]._replace(principal=True)  # virou a principal: a tela de trabalho fica livre
    ponte._por_telao({**p, "forma": "canto"})
    assert ponte.abertas[0][2].fechada and ponte._telao is None


def test_abre_uma_vez_troca_e_fecha(ponte):
    ponte._por_telao({"id": 1, "monitor": "S", "tipo": "briefing"})
    ponte._por_telao({"id": 1, "monitor": "S", "tipo": "briefing"})
    assert len(ponte.abertas) == 1 and ponte.abertas[0][1][0] < 0
    ponte._por_telao({"id": 2, "monitor": "S", "tipo": "novidade"})
    assert ponte.abertas[0][2].fechada and not ponte.abertas[1][2].fechada
    ponte._por_telao({})
    assert ponte.abertas[1][2].fechada and ponte._telao is None


@pytest.mark.parametrize("monitor", ["P", "sumiu"])
def test_nunca_no_principal_nem_em_monitor_que_nao_existe(ponte, monitor):
    ponte._por_telao({"id": 1, "monitor": monitor, "tipo": "briefing"})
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
    ponte._por_telao({"id": 1, "monitor": "S", "tipo": "briefing"})
    assert ponte._telao is None
