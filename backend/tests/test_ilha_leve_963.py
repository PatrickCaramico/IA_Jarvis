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


class Grande(Janela):
    def show(self):
        pass

    restore = hide = show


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


@pytest.mark.parametrize("reabrindo,vezes", [(True, 1), (False, 2)])
def test_antigo_que_nao_sai_nao_ganha_uma_segunda_ilha(app, reabrindo, vezes):
    d, t = app
    t["sai_em"] = 1e9
    assert d.pode_abrir(reabrindo) is False and t["agora"] >= d.ESPERA_SAIR_S
    assert t["mostrou"] == vezes  # eram até 40, cada uma pegando o foco e escrevendo no log


def test_reabrir_avisa_a_copia_nova(monkeypatch):
    d, abriu = _desktop(), []
    monkeypatch.setattr(d.subprocess, "Popen", lambda args, **k: abriu.append(args))
    assert d.relaunch() and abriu[0][-1] == d.REABRINDO
    assert d.relaunch(bloqueio=True) and abriu[1][-2:] == [d.REABRINDO, "--bloqueio"]


@pytest.mark.parametrize("args,janela_aberta,minimizada,volta", [(["--bloqueio"], True, False, True), (["--bloqueio"], False, False, False),
                                                                 (["--bloqueio"], True, True, False), ([], True, False, False)])
def test_atualizacao_reabre_no_bloqueio_so_se_a_janela_ainda_estava_la(monkeypatch, args, janela_aberta, minimizada, volta):
    d, pediu = _desktop(), []
    b = d.Bridge()
    b._main_shown, b._main_min = janela_aberta, minimizada
    digitais = iter(["antes", "depois"])
    monkeypatch.setattr(d, "source_fingerprint", lambda: next(digitais))
    monkeypatch.setattr(d, "should_relaunch", lambda *a, **k: True)
    monkeypatch.setattr(d, "jarvis_up", lambda: True)
    monkeypatch.setattr(d, "relaunch", lambda bloqueio=False: bool(pediu.append(bloqueio)))
    monkeypatch.setattr(d.time, "sleep", lambda s: None)
    monkeypatch.setattr(d.sys, "argv", ["jarvis_desktop.py", *args])
    d.watch_self_update(b)
    assert pediu == [volta]


# ------------------------------------------------------------------ marca que falhou, minimizada e recarregada
def test_marca_que_falhou_e_refeita(ponte):
    certa = ponte._island.evaluate_js
    ponte._island.evaluate_js = lambda js: 1 / 0
    ponte.island_conceal()
    ponte._island.evaluate_js = certa
    ponte._reconciliar()
    ponte._reconciliar()  # a página já sabe: não fala com ela de novo
    assert ponte._island.marcas == ["add"]


def test_marca_que_muda_enquanto_a_pagina_responde_termina_na_ultima(ponte):
    certa = ponte._island.evaluate_js

    def lenta(js):
        ponte._island.evaluate_js = certa
        ponte._marcas["ilha"] = (False, False)  # o mouse chegou no meio
        certa(js)

    ponte._island.evaluate_js = lenta
    ponte._mark(ponte._island, True)
    assert ponte._island.marcas == ["add", "remove"] and ponte._marcas["ilha"] == (False, True)


def test_janela_grande_parada_escondida_ou_minimizada_mesmo_recarregando(ponte):
    ponte._main = Grande()
    ponte.show_main()
    ponte._main_mark(True)  # minimizou
    ponte._main_mark()  # recarregou minimizada: antes, voltava a desenhar
    ponte._main_mark(False)
    ponte.hide_main()
    ponte._main_mark(False)  # o Windows avisa "restaurada", mas ela está escondida
    ponte.show_main()
    assert ponte._main.marcas == ["remove", "add", "add", "remove", "add", "add", "remove"]


# ------------------------------------------------------------------ revisão do #243
def test_janela_mostrada_pelo_atalho_minimizada_e_restaurada(ponte):
    """O atalho mostra a janela por fora: o pywebview não avisa, e a página ficava parada à vista."""
    windows = {"v": (False, False)}
    ponte._main = Grande()
    ponte._main_mark()  # nasce escondida
    for visto, marca in [((True, False), "remove"), ((True, True), "add"), ((True, False), "remove"), ((False, False), "add")]:
        windows["v"] = visto
        ponte._conferir_janela(lambda: windows["v"])
        ponte._conferir_janela(lambda: windows["v"])  # já sabe: não fala com a página de novo
        assert ponte._main.marcas[-1] == marca and ponte._main_shown == visto[0]
        assert not visto[0] or ponte._main_min == visto[1]
    assert ponte._main.marcas == ["add", "remove", "add", "remove", "add"]


def test_leitura_no_meio_de_um_mostrar_daqui_nao_atrapalha(ponte):
    ponte._main = Grande()
    leituras = iter([(False, False), (True, False)])  # leu antes do show(), conferiu depois
    ponte._main_shown = True
    ponte._conferir_janela(lambda: next(leituras))
    ponte._conferir_janela(lambda: None)  # sem janela ou fora do Windows
    assert ponte._main_shown and ponte._main.marcas == []


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="só no Windows")
def test_sem_janela_neste_processo_nao_inventa(monkeypatch):
    d = _desktop()
    monkeypatch.setattr(d, "_sem_janela", False)  # sem isto, a marca ficava ligada para os testes seguintes
    assert d.estado_da_janela() is None


def test_falha_que_nao_passa_vai_uma_vez_para_o_log(ponte, caplog):
    caplog.set_level("INFO")
    certa = ponte._island.evaluate_js
    ponte._island.evaluate_js = lambda js: 1 / 0
    ponte.island_conceal()
    for _ in range(50):
        ponte._reconciliar()
    assert sum("não consegui marcar" in r.getMessage() for r in caplog.records) == 1
    ponte._island.evaluate_js = certa
    ponte._reconciliar()
    ponte._island.evaluate_js = lambda js: 1 / 0
    ponte._mark(ponte._island, False)  # outra falha, depois de ter dado certo: conta
    assert sum("não consegui marcar" in r.getMessage() for r in caplog.records) == 2


def test_saindo_ninguem_mais_fala_com_as_janelas(ponte, monkeypatch):
    d = _desktop()
    conferiu = []
    ponte._conferir_janela = lambda: conferiu.append(1)
    ponte._marcas["ilha"] = (True, False)
    monkeypatch.setattr(d.time, "sleep", lambda s: setattr(ponte, "_quitting", True))  # o ⏻ chega durante o sono
    d.vigiar_marcas(ponte)
    ponte._reconciliar()
    assert conferiu == [] and ponte._island.marcas == []


def test_conferencia_que_falha_sempre_nao_enche_o_log(ponte, monkeypatch, caplog):
    d, voltas = _desktop(), []
    caplog.set_level("INFO")

    def dorme(s):
        voltas.append(s)
        ponte._quitting = len(voltas) > 40

    ponte._conferir_janela = lambda: 1 / 0
    monkeypatch.setattr(d.time, "sleep", dorme)
    d.vigiar_marcas(ponte)
    assert sum("conferir as janelas falhou" in r.getMessage() for r in caplog.records) == 1
