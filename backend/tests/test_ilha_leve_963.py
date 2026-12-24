"""V9.6.3 (Mega Otimização): a ilha escondida ou a janela minimizada não desenham nada."""
import pytest

from tests.test_desktop_80 import _desktop


class Janela:
    def __init__(self):
        self.marcas, self.quando_mover = [], None

    def evaluate_js(self, js):
        self.marcas.append("add" if ".add('is-app-hidden')" in js else "remove")

    def resize(self, w, h):
        pass

    def move(self, x, y):
        if self.quando_mover:
            self.quando_mover()


@pytest.fixture
def ponte(monkeypatch):
    d = _desktop()
    monkeypatch.setattr(d.time, "sleep", lambda s: None)
    monkeypatch.setattr(d, "shape_window", lambda *a: True)
    b = d.Bridge()
    b._island = Janela()
    return b


def test_escondida_no_topo_congela_e_descendo_volta(ponte):
    ponte.island_conceal()
    ponte.island_conceal()  # já estava escondida
    assert ponte._island.marcas == ["add"]
    ponte.island_reveal()
    assert ponte._island.marcas == ["add", "remove"]


def test_resposta_com_a_ilha_escondida_volta_a_animar(ponte):
    ponte.island_conceal()
    ponte.island_mode("resposta")
    assert ponte._island.marcas == ["add", "remove"] and not ponte._hidden


def test_mouse_que_volta_no_meio_da_subida_nao_deixa_congelada(ponte):
    def volta():
        ponte._island.quando_mover = None
        ponte.island_reveal()

    ponte._island.quando_mover = volta
    ponte.island_conceal()
    assert ponte._island.marcas[-1] == "remove" and not ponte._hidden


def test_modo_gamer_tambem_congela(ponte):
    ponte.island_gamer(True)
    assert ponte._island.marcas == ["add"]


def test_falha_na_pagina_nao_derruba_o_app(ponte):
    ponte._island.evaluate_js = lambda js: 1 / 0
    ponte.island_conceal()
    assert ponte._hidden


# ------------------------------------------------------------------ reabrir depois da atualização
@pytest.fixture
def app(monkeypatch):
    d = _desktop()
    t = {"agora": 0.0, "sai_em": 0.0, "janela": False, "mostrou": 0}

    def dorme(s):
        t["agora"] += s

    def mostra():
        t["mostrou"] += 1
        return t["janela"]

    monkeypatch.setattr(d.time, "monotonic", lambda: t["agora"])
    monkeypatch.setattr(d.time, "sleep", dorme)
    monkeypatch.setattr(d, "single_instance", lambda: t["agora"] >= t["sai_em"])
    monkeypatch.setattr(d, "show_running_app", mostra)
    return d, t


@pytest.mark.parametrize("reabrindo,janela", [(True, True), (True, False), (False, False)])
def test_copia_nova_espera_a_antiga_sair(app, reabrindo, janela):
    d, t = app
    t.update(sai_em=3, janela=janela)
    assert d.pode_abrir(reabrindo) is True


def test_clique_no_atalho_com_o_app_aberto_mostra_a_janela_na_hora(app):
    d, t = app
    t.update(sai_em=1e9, janela=True)
    assert d.pode_abrir(False) is False and t["agora"] == 0 and t["mostrou"] == 1


def test_antigo_que_nao_sai_nao_ganha_uma_segunda_ilha(app):
    d, t = app
    t["sai_em"] = 1e9
    assert d.pode_abrir(True) is False and t["agora"] >= d.ESPERA_SAIR_S


def test_reabrir_avisa_a_copia_nova(monkeypatch):
    d, abriu = _desktop(), []
    monkeypatch.setattr(d.subprocess, "Popen", lambda args, **k: abriu.append(args))
    assert d.relaunch() and abriu[0][-1] == d.REABRINDO
