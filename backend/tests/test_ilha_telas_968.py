"""V9.6.8: a ilha em qualquer monitor, lembrando lugar e tamanho em cada um, e voltando sozinha se um deles sumir."""
import sys

import pytest

from core.skills import registry
from modules import desk, ilha_telas
from skills.workspace import desktop as ws
from skills.workspace.layouts import Monitor, order_monitors
from tests.test_desktop_80 import _client, _desktop
from tests.test_ilha_leve_963 import Janela

# os monitores do senhor: o do notebook (principal, 125%) e o da esquerda (100%)
P, E = "CMN1522#a&UID1", "GSM5A26#a&UID2"


def _telas(d):
    return (d.Tela(P, 0, 0, 1920, 1080, 0, 0, 1920, 1020, 120, True), d.Tela(E, -1920, 0, 1920, 1080, -1920, 0, 1920, 1032, 96))


class Falsa(Janela):
    def __init__(self):
        super().__init__()
        self.lugar = [0, 0, 0, 0]

    def resize(self, w, h):
        self.lugar[2:] = w, h

    def move(self, x, y):
        self.lugar[:2] = x, y


@pytest.fixture
def ilha(monkeypatch):
    d = _desktop()
    d.salvo, d.ligadas = [], list(_telas(d))
    monkeypatch.setattr(d.time, "sleep", lambda s: None)
    monkeypatch.setattr(d, "shape_window", lambda *a: True)
    monkeypatch.setattr(d, "ler_telas", lambda: list(d.ligadas))
    monkeypatch.setattr(d, "sinal_das_telas", lambda: (len(d.ligadas),))
    monkeypatch.setattr(d, "own_window", lambda t: 0)  # nunca a ilha de verdade deste PC
    monkeypatch.setattr(d, "mostrar_janela", lambda hwnd, mostra: d.salvo.append(("visivel", mostra)))
    monkeypatch.setattr(d, "patch_json", lambda url, corpo, **k: d.salvo.append(corpo))
    monkeypatch.setattr(d, "get_json", lambda *a, **k: None)
    b = d.Bridge()
    b._island, b._telas, b._mod = Falsa(), list(d.ligadas), d
    return b


# ------------------------------------------------------------------ contas
def test_mesmo_tamanho_aparente_e_dentro_da_area_de_cada_monitor():
    d = _desktop()
    p, e = _telas(d)
    assert d.lugar_na_tela(p, 120, "media", "mini", 0.5, "medio") == (750, 6, 420, 60)  # no meio de verdade
    x, y, w, h = d.lugar_na_tela(e, 120, "media", "mini", 0.5, "medio")
    assert (w, h) == (336, 48) and x + w / 2 == -960 and y >= 0
    for t in (p, e, d.Tela("alto", 0, 0, 800, 480, 0, 40, 800, 440, 144)):  # barra de tarefas no alto, tela pequena
        for modo in d.ISLAND_MODES:
            for pos in (0, 0.5, 1):
                x, y, w, h = d.lugar_na_tela(t, 120, "grande", modo, pos, "grande")
                assert t.ax <= x and x + w <= t.ax + t.aw and t.ay <= y and y + h <= t.ay + t.ah, (t.id, modo, pos)


def test_monitor_do_mouse_e_segurar_o_mesmo_ponto():
    d = _desktop()
    telas = list(_telas(d))
    assert d.tela_do_ponto(telas, -5, 10).id == E and d.tela_do_ponto(telas, 0, 10).id == P
    assert d.tela_do_ponto(telas, 5000, -300).id == P and d.tela_do_ponto([], 0, 0) is None
    assert d.lugar_arrastando(telas[1], -1000, 0.5, 336) == -1168
    assert d.lugar_arrastando(telas[1], -1919, 0.5, 336) == -1920 and d.lugar_arrastando(telas[1], -1, 0.5, 336) == -336


def test_ao_soltar_ja_nasce_do_tamanho_da_tela_de_destino():
    d = _desktop()
    p, e = _telas(d)
    x, y, w, h = d.lugar_solto(e, 120, "media", "mini", "medio", -1000, 0.5)
    assert (w, h) == d.lugar_na_tela(e, 120, "media", "mini", 0.5, "medio")[2:] == (336, 48) and x + w / 2 == -1000 and y >= e.ay
    assert d.lugar_solto(p, 120, "media", "mini", "medio", 3, 0.5)[0] == 0  # rente à borda, sem sair


def test_id_do_monitor_igual_no_app_e_no_backend():
    d = _desktop()
    for caminho in (r"\\?\DISPLAY#GSM5A26#4&3b88f39d&0&UID4145#{e6f07b5f}", "", "torto"):
        assert d.id_do_monitor(caminho, r"\\.\DISPLAY2") == ws.id_do_monitor(caminho, r"\\.\DISPLAY2")
    assert d.id_do_monitor(r"\\?\DISPLAY#GSM5A26#4&3b88f39d&0&UID4145#{e6f07b5f}", "") == "GSM5A26#4&3b88f39d&0&UID4145"


@pytest.mark.skipif(sys.platform != "win32", reason="lê os monitores do Windows")
def test_app_e_backend_veem_os_mesmos_monitores():
    vistos = {(t.id, t.ax, t.ay, t.aw, t.ah, t.principal) for t in _desktop().ler_telas()}
    assert vistos == {(m.id, m.left, m.top, m.width, m.height, m.primary) for m in ws.get_desktop().monitors()}


# ------------------------------------------------------------------ o app
def test_soltar_em_outro_monitor_guarda_a_tela_e_o_lugar(ilha):
    ilha._soltou(ilha._telas[1], 0.25)
    assert ilha._tela().id == E and ilha._island.lugar[2:] == [336, 48] and ilha._island.lugar[0] == -1920 + 480 - 168
    import time

    assert ilha._mostrar_ate > time.time() + 2  # fica à vista onde pousou
    ilha._soltou(ilha._telas[1], 0.75)  # no mesmo monitor, só o lugar
    time.sleep(0.05)
    corpos = [c["ilha"] for c in ilha._mod.salvo if isinstance(c, dict)]
    assert {"telas": {E: {"posicao": 0.25}}, "tela": E} in corpos and {"telas": {E: {"posicao": 0.75}}} in corpos


def test_cada_monitor_lembra_posicao_e_tamanho(ilha):
    ilha.island_config({"tela": E, "telas": {E: {"posicao": 0.0, "tamanho": "grande"}, P: {"posicao": 1.0}}, "padrao": {"tamanho": "pequena"}})
    assert ilha._island.lugar == [-1920, 5, 400, 56]
    ilha.island_config({"tela": P, "telas": {E: {"posicao": 0.0, "tamanho": "grande"}, P: {"posicao": 1.0}}})
    assert ilha._island.lugar == [1580, 6, 340, 52]


def test_monitor_que_some_leva_a_ilha_ao_principal_e_ela_volta(ilha):
    ilha._soltou(ilha._telas[1], 0.25)
    ilha._hidden = True
    ilha._mod.ligadas.pop()
    ilha._conferir_telas()
    assert ilha._tela().id == P and ilha._island.lugar[0] >= 0 and ilha._island.lugar[1] == 6 and not ilha._hidden  # mostra onde ficou
    assert ilha._tela_id == E  # a escolha não se perde
    ilha._mod.ligadas = list(_telas(ilha._mod))
    ilha._conferir_telas()
    assert ilha._tela().id == E and ilha._island.lugar[0] == -1920 + 480 - 168


@pytest.mark.parametrize("escolhida,depois", [("", E), (P, P), (E, E)])
def test_principal_trocada_no_windows_a_ilha_segue_a_vista(ilha, escolhida, depois):
    """O Windows refaz todas as posições: a principal passa a ser o ponto 0,0. Aqui ela ainda tem a barra de tarefas no alto."""
    d = ilha._mod
    ilha.island_config({"tela": escolhida, "telas": {E: {"posicao": 0.0}, P: {"posicao": 1.0}}})
    p, e = _telas(d)
    d.ligadas = [e._replace(x=0, ax=0, ay=48, ah=1032, principal=True), p._replace(x=1920, ax=1920, principal=False)]
    d.sinal_das_telas = lambda: ("outro",)
    ilha._conferir_telas()
    t, (x, y, w, h) = ilha._tela(), ilha._island.lugar
    assert t.id == depois and t.ax <= x and x + w <= t.ax + t.aw and t.ay <= y and y + h <= t.ay + t.ah
    assert x == (0 if depois == E else 3840 - w)  # o lugar que ela tinha nesse monitor


def test_parada_nao_rele_os_monitores_a_cada_segundo(ilha, monkeypatch):
    lidas, d = [], ilha._mod
    monkeypatch.setattr(d, "ler_telas", lambda: lidas.append(1) or list(d.ligadas))
    for _ in range(8):
        ilha._conferir_telas()
    assert len(lidas) == 1
    ilha._reler_em = 0  # passou o tempo: a barra de tarefas mudou de lugar e nada mais avisa
    d.ligadas[0] = d.ligadas[0]._replace(ay=48)
    ilha._conferir_telas()
    assert ilha._island.lugar[1] == 54


def test_windows_mexeu_na_janela_depois_da_troca_e_ela_e_reposta(ilha):
    ilha._mod.ligadas.pop()
    ilha._conferir_telas()
    certo = list(ilha._island.lugar)
    ilha._island.lugar = [-1500, 6, 420, 60]
    ilha._conferir_telas()
    assert ilha._island.lugar == certo


def test_arrastando_nao_confere_e_sem_leitura_nao_perde_o_monitor(ilha):
    ilha._arrastando = True
    ilha._mod.ligadas.pop()
    ilha._conferir_telas()
    assert len(ilha._telas) == 2
    ilha._arrastando = False
    ilha._mod.ligadas.clear()  # a leitura do Windows falhou
    ilha._conferir_telas()
    assert len(ilha._telas) == 2


def test_no_modo_gamer_a_troca_nao_faz_a_ilha_aparecer(ilha):
    ilha.island_gamer(True)
    ilha.island_config({"tela": E, "telas": {}})
    assert ilha._tela().id == E and ilha._hidden and ilha._island.lugar[1] < 0


def test_com_monitor_em_cima_ela_some_em_vez_de_subir(ilha):
    d = ilha._mod
    ilha._telas.append(d.Tela("cima", 0, -1080, 1920, 1080, 0, -1080, 1920, 1080))
    ilha.island_conceal()
    assert ilha._hidden and d.salvo == [("visivel", False)] and ilha._island.lugar[1] >= 0  # nunca passou pelo monitor de cima
    ilha.island_reveal()
    assert d.salvo[-1] == ("visivel", True) and ilha._island.lugar[1] == 6
    ilha._telas.pop()
    ilha.island_conceal()
    assert ilha._island.lugar[1] <= -60 and d.salvo[-1] == ("visivel", True)


def test_config_repetida_nao_mexe_na_janela(ilha):
    cfg = {"tela": E, "telas": {E: {"posicao": 0.3}}}
    ilha.island_config(cfg)
    ilha._island.lugar = ["intocada"] * 4
    ilha.island_config(cfg)
    ilha.island_config("lixo")
    assert ilha._island.lugar == ["intocada"] * 4


# ------------------------------------------------------------------ o que fica guardado
@pytest.fixture
def monitores(monkeypatch):
    mons = order_monitors([Monitor(0, 0, 0, 1920, 1020, True, P, (1920, 1080)), Monitor(0, -1920, 0, 0, 1032, False, E, (1920, 1080))])
    from skills.tela_jarvis import tela

    ilha_telas.reset_for_tests()
    monkeypatch.setattr(tela, "monitors", lambda: list(mons))
    antes = desk.config()["ilha"]
    yield mons
    d = desk._load()
    d["ilha"] = antes
    desk._save(d)
    ilha_telas.reset_for_tests()


def test_preferencia_aceita_so_o_que_vale(monitores):
    desk.update_config({"ilha": {"telas": {E: {"posicao": 7, "tamanho": "gigante"}, "a b": {"posicao": 0.1}, P: "x"}}})
    ilha = desk.update_config({"ilha": {"tela": "ruim;rm", "telas": {E: {"tamanho": "grande"}}}})["ilha"]
    assert ilha["telas"] == {E: {"posicao": 1.0, "tamanho": "grande"}} and ilha["tela"] == ""
    for i in range(20):
        ilha = desk.update_config({"ilha": {"telas": {f"M{i}": {"posicao": 0.5}}}})["ilha"]
    assert len(ilha["telas"]) == desk.MAX_TELAS and "M19" in ilha["telas"]


def test_rota_diz_em_que_monitor_esta_e_avisa_do_desligado(monitores):
    c = _client()
    c.patch("/api/desk", json={"ilha": {"tela": E, "telas": {E: {"tamanho": "grande"}}}})
    r = c.get("/api/desk/telas").json()
    assert r["atual"] == E and r["tamanho"] == "grande" and not r["desligada"]
    assert [(t["numero"], t["lado"], t["altura"], t["atual"]) for t in r["telas"]] == [(1, "direita", 1080, False), (2, "esquerda", 1080, True)]
    assert c.get("/api/desk/island").json()["ilha"]["tamanho"] == "grande"
    monitores.pop()
    ilha_telas._cache["ts"] = 0
    r = c.get("/api/desk/telas").json()
    assert r["atual"] == P and r["desligada"] and r["escolhida"] == E and r["tamanho"] == "media"


# ------------------------------------------------------------------ voz e texto
def _match(frase):
    return registry.match(desk._norm(frase), frase)


@pytest.mark.parametrize("frase,esperado", [
    ("joga a ilha para a outra tela", {"lado": "outra"}), ("Jarvis, leva a ilha pro monitor 2", {"monitor": 2}),
    ("ilha na tela da esquerda", {"lado": "esquerda"}), ("coloca a ilha no segundo monitor", {"monitor": 2}),
    ("volta a ilha para a tela principal", {"lado": "principal"}), ("manda a ilha para a tela principal", {"lado": "principal"}),
    ("traz a ilha de volta", {"lado": "principal"}), ("traz a ilha pra ca", {"lado": "principal"}), ("passa a ilha pra tela dois", {"monitor": 2}),
])
def test_frases(real_skills, frase, esperado):
    achou = _match(frase)
    assert achou and achou[0].name == "ilha_tela" and achou[1] == esperado


@pytest.mark.parametrize("frase", ["usa a tela da direita", "joga essa janela para o monitor 2", "mostra o hud na outra tela", "o que é uma ilha",
                                   "qual a maior ilha do Brasil", "quero viajar para a ilha", "coloca na lista ilha bela no monitor"])
def test_frases_que_nao_sao_dela(real_skills, frase):
    achou = _match(frase)
    assert not achou or achou[0].name != "ilha_tela"


def test_fala_so_o_que_fez(monitores, monkeypatch):
    from modules import modo_gamer
    from skills.ilha_tela import ilha_tela

    monkeypatch.setattr(modo_gamer, "ligado", lambda: False)
    assert "não está aberta" in ilha_tela(None, lado="outra").speech and desk.config()["ilha"]["tela"] == E
    ilha_telas.anotar_vista()
    assert ilha_tela(None, lado="outra").speech == "Levando a ilha para o monitor 1, da direita (o principal), senhor."
    assert not ilha_tela(None, monitor=5).ok and desk.config()["ilha"]["tela"] == P
    monkeypatch.setattr(modo_gamer, "ligado", lambda: True)
    assert "recolhida" in ilha_tela(None, monitor=2).speech
    monitores.pop()
    ilha_telas._cache["ts"] = 0
    assert "Só há um monitor" in ilha_tela(None, lado="outra").speech


# ------------------------------------------------------------------ V9.6.8 (ressalvas do #281)
def _espera(cond):
    import threading
    import time as relogio

    fim = relogio.monotonic() + 5
    while not cond() and relogio.monotonic() < fim:
        threading.Event().wait(0.005)
    assert cond()


def test_config_de_antes_do_arraste_nao_desfaz_ele(ilha, monkeypatch):
    d = ilha._mod
    ilha._autohide = False
    velha = {"tela": P, "telas": {P: {"posicao": 0.5}}, "padrao": {"posicao": 0.5, "tamanho": "media"}}
    ilha.island_config(velha)
    guardado = {"ilha": {"tela": E, "telas": {E: {"posicao": 0.8}}, "padrao": velha["padrao"]}}
    monkeypatch.setattr(d, "get_json", lambda *a, **k: guardado)
    ilha._soltou(d.ligadas[1], 0.8)
    _espera(lambda: not ilha._gravando)
    ilha.island_config(velha)  # a página perguntou antes de a gravação chegar
    _espera(lambda: ilha._por_tela == guardado["ilha"]["telas"])
    assert ilha._tela().id == E and ilha._pos == 0.8
    # e o pedido novo de verdade, feito logo depois do arraste, continua valendo
    guardado["ilha"] = {**velha, "telas": {P: {"posicao": 0.2}}}
    ilha.island_config(guardado["ilha"])
    _espera(lambda: ilha._tela().id == P and ilha._pos == 0.2 and not ilha._conferindo)
    ilha._duvida_ate = 0
    ilha.island_config({**velha, "tela": E})  # passou a dúvida: aplica na hora, sem perguntar
    assert ilha._tela().id == E


def test_dois_arrastes_seguidos_sao_gravados_em_ordem(ilha, monkeypatch):
    import threading

    d, solta, gravou = ilha._mod, threading.Event(), []

    def patch(_url, corpo, **_k):
        if not gravou:
            solta.wait(5)  # a primeira gravação demora
        gravou.append(corpo["ilha"]["telas"][P]["posicao"])

    monkeypatch.setattr(d, "patch_json", patch)
    monkeypatch.setattr(d, "get_json", lambda *a, **k: {"ilha": {"tela": P, "telas": {P: {"posicao": gravou[-1]}}}})
    for pos in (0.1, 0.2, 0.3):
        ilha._set_pos(pos)
    ilha.island_config({"tela": P, "telas": {P: {"posicao": 0.1}}})  # chega no meio das gravações
    assert ilha._pos == 0.3
    solta.set()
    _espera(lambda: gravou == [0.1, 0.2, 0.3] and not ilha._gravando)
    assert ilha._pos == 0.3


@pytest.mark.parametrize("agora,mudou,arraste", [
    ((-1, 5), True, False),  # clique na borda que escorregou 1 ponto para o outro monitor
    ((7, 5), False, True), ((-7, 5), True, True), ((0, 40), False, False), ((0, 12), True, True)])
def test_clique_cruzando_a_fronteira_nao_e_arraste(agora, mudou, arraste):
    assert _desktop().virou_arraste((0, 5), agora, mudou) is arraste


def test_monitor_sem_identidade_nao_e_escolhido_nem_guardado(ilha):
    d = ilha._mod
    ilha._autohide = False
    sem = ilha._telas[1]._replace(id="")
    ilha._telas[1] = d.ligadas[1] = sem
    assert d.tela_escolhida(ilha._telas, "").id == P  # "" é "a principal", e não o monitor sem nome
    d.salvo.clear()
    ilha._soltou(sem, 0.8)
    assert ilha._tela().id == P and ilha._tela_id == "" and "" not in ilha._por_tela and not ilha._arrastando
    assert not [s for s in d.salvo if isinstance(s, dict)]
    gemeas = [ilha._telas[0], ilha._telas[0]._replace(x=1920)]
    assert not d.id_serve(gemeas, gemeas[1]) and d.id_serve(gemeas[:1], gemeas[0]) and not d.id_serve(gemeas, None)


def test_unico_monitor_sem_identidade_ainda_guarda_a_posicao(ilha):
    d = ilha._mod
    ilha._telas[:] = [ilha._telas[0]._replace(id="")]
    d.salvo.clear()
    ilha._soltou(ilha._telas[0], 0.7)
    _espera(lambda: {"ilha": {"posicao": 0.7}} in d.salvo)
    assert ilha._guardado(ilha._tela())[0] == 0.7


def test_painel_ja_aberto_nao_toma_o_teclado_ao_mudar_de_monitor(ilha, monkeypatch):
    focos = []
    monkeypatch.setattr(ilha._mod, "focus_window", lambda _h: focos.append(1))
    monkeypatch.setattr(ilha._mod, "island_hwnd", lambda _w: 7)
    ilha.island_mode("painel")
    assert focos == [1]
    ilha._tela_id = E
    ilha._ajustar(mostrar=True)
    ilha.island_layout("grande")
    assert focos == [1]
    ilha.island_mode("mini")
    ilha.island_mode("painel")
    assert focos == [1, 1]


def test_um_monitor_so_com_a_escolhida_desligada_avisa_e_deixa_voltar(monitores):
    c = _client()
    c.patch("/api/desk", json={"ilha": {"tela": E}})
    monitores.pop()
    ilha_telas._cache["ts"] = 0
    r = c.get("/api/desk/telas").json()
    assert r["desligada"] and len(r["telas"]) == 1
    c.patch("/api/desk", json={"ilha": {"tela": ""}})  # "Ficar na principal"
    r = c.get("/api/desk/telas").json()
    assert not r["desligada"] and r["atual"] == P


def test_outro_aparelho_nao_ve_nem_muda_os_monitores(monitores, monkeypatch, real_skills):
    from core import voice_route
    from modules import so_no_pc

    c = _client()
    c.patch("/api/desk", json={"ilha": {"tela": E, "telas": {E: {"tamanho": "grande"}}}})
    monkeypatch.setattr(voice_route, "is_remote", lambda: True)
    for r in (c.get("/api/desk"), c.get("/api/desk/island"), c.patch("/api/desk", json={"ilha": {"tela": P, "telas": {P: {"posicao": 0.1}}, "zoom": 1.1}})):
        assert r.status_code == 200 and P not in r.text and E not in r.text
        assert not {"tela", "telas", "tela_atual", "padrao"} & set(r.json()["ilha"])
    ilha = desk.config()["ilha"]
    assert ilha["tela"] == E and P not in ilha["telas"] and ilha["zoom"] == 1.1
    assert so_no_pc.recusa_rota("GET", "/api/desk/telas") and so_no_pc.habilidade(registry.get("ilha_tela"))


def test_voz_diz_que_ja_esta_la_e_nao_finge_que_levou(monitores, monkeypatch):
    from skills.ilha_tela import ilha_tela

    ilha_telas.anotar_vista()
    r = ilha_tela(None, lado="principal")
    assert r.ok and r.speech == "A ilha já está no monitor 1, da direita (o principal), senhor."
    desk.update_config({"ilha": {"tela": "OUTRO#desligado"}})
    assert "já está" in ilha_tela(None, monitor=1).speech and desk.config()["ilha"]["tela"] == P  # a escolha passa a ser esta
    for ruim in ("", "id com espaço"):
        monitores[1] = Monitor(2, -1920, 0, 0, 1032, False, ruim, (1920, 1080))
        ilha_telas._cache["ts"] = 0
        r = ilha_tela(None, monitor=2)
        assert not r.ok and "Não consegui guardar" in r.speech and desk.config()["ilha"]["tela"] == P


# ------------------------------------------------------------------ revisão da V9.6.8 (itens 7 a 10)
def test_painel_aberto_que_estava_escondido_volta_com_o_teclado(ilha, monkeypatch):
    focos = []
    monkeypatch.setattr(ilha._mod, "focus_window", lambda _h: focos.append(1))
    monkeypatch.setattr(ilha._mod, "island_hwnd", lambda _w: 7)
    ilha._mode, ilha._hidden = "painel", True  # subiu no mesmo instante em que o painel abria
    ilha.island_mode("painel")
    assert focos == [1] and not ilha._hidden
    ilha.island_mode("painel")
    assert focos == [1]  # já à vista: não toma o teclado de novo
    ilha._hidden = True
    ilha._tela_id = E
    ilha._ajustar(mostrar=True)
    assert focos == [1] and not ilha._hidden  # trocar de monitor nunca toma


def test_painel_que_abre_enquanto_a_ilha_sobe_fica_a_vista(ilha, monkeypatch):
    ilha._autohide = True

    import threading

    passos, de_verdade = [], ilha._por

    def por(*lugar):
        de_verdade(*lugar)
        passos.append(lugar)
        if len(passos) == 3:  # no meio da subida, a página abre o painel por outra thread
            t = threading.Thread(target=ilha.island_mode, args=("painel",))
            t.start()
            t.join(5)

    monkeypatch.setattr(ilha, "_por", por)
    ilha.island_conceal()
    assert not ilha._hidden and ilha._mode == "painel"
    assert tuple(ilha._island.lugar) == tuple(ilha._lugar())  # aberto e no lugar, e não no meio do caminho


def test_arraste_longo_nao_e_desfeito_pela_config_que_a_pagina_traz(ilha, monkeypatch):
    d = ilha._mod
    ilha._autohide = False
    guardado = {"ilha": {"tela": E, "telas": {E: {"posicao": 0.7}}, "padrao": {"posicao": 0.5, "tamanho": "media"}}}
    ilha._duvida_ate, ilha._arrastando = 0, True  # faz tempo que nada foi gravado
    ilha.island_config({"tela": P, "telas": {P: {"posicao": 0.1}}})
    assert ilha._veio and not ilha._por_tela  # nada mudou aqui: fica para depois
    monkeypatch.setattr(d, "get_json", lambda *a, **k: guardado)
    ilha._soltou(d.ligadas[1], 0.7)
    _espera(lambda: not ilha._gravando and not ilha._conferindo and ilha._veio is None)
    assert ilha._tela().id == E and ilha._pos == 0.7


def test_arraste_que_comeca_entre_conferir_e_aplicar(ilha):
    ilha._autohide = False
    ilha._veio = {"x": 1}
    geracao = ilha._geracao
    ilha._arrastando = True
    assert not ilha._aplicar_config({"tela": E}, geracao) and ilha._tela_id == "" and ilha._veio
    ilha._arrastando = False
    ilha._geracao += 1  # ou gravou algo nesse instante
    assert not ilha._aplicar_config({"tela": E}, geracao) and ilha._tela_id == ""
    assert ilha._aplicar_config({"tela": E}, ilha._geracao) and ilha._tela_id == E and ilha._veio is None
    antes = list(ilha._island.lugar)
    ilha._arrastando = True
    ilha._ajustar()  # e o ajuste que já vinha não puxa a janela da mão
    assert ilha._island.lugar == antes and ilha._ajustar_ao_soltar


@pytest.mark.parametrize("respostas,avisa", [(["", ], None), (["falhou", "falhou", ""], None), (["falhou"] * 3, "NAO_GUARDOU"), (["recusada"], "SEM_IDENTIDADE")])
def test_lugar_que_nao_foi_guardado_e_avisado(ilha, monkeypatch, respostas, avisa):
    d, ditos, fila = ilha._mod, [], list(respostas)
    monkeypatch.setattr(d, "patch_json", lambda *a, **k: fila.pop(0))
    monkeypatch.setattr(ilha, "_avisar", ditos.append)
    ilha._set_pos(0.3)
    _espera(lambda: not ilha._gravando)
    assert not fila and ditos == ([getattr(d, avisa)] if avisa else [])


def test_no_jogo_o_aviso_fica_so_no_registro(ilha, monkeypatch):
    js = []
    monkeypatch.setattr(ilha._island, "evaluate_js", js.append, raising=False)
    ilha._gamer = True
    ilha._avisar("x")
    ilha._gamer = False
    ilha._avisar("não guardei")
    _espera(lambda: js)
    assert len(js) == 1 and "__jarvisIslandAviso" in js[0]


def test_tela_recusada_nao_leva_o_resto_do_pedido_junto(monitores):
    c = _client()
    antes = desk.config()["ilha"]["tela"]
    r = c.patch("/api/desk", json={"ilha": {"tela": "OUTRO#desligado", "zoom": 1.2, "telas": {"OUTRO#desligado": {"posicao": 0.1}, E: {"posicao": 0.33}}}})
    agora = desk.config()["ilha"]
    assert r.status_code == 409 and agora["tela"] == antes and agora["zoom"] == 1.2
    assert agora["telas"][E]["posicao"] == 0.33 and "OUTRO#desligado" not in agora["telas"]


def test_sem_resposta_a_config_velha_nao_vale_e_a_pergunta_se_repete(ilha, monkeypatch):
    d, respostas = ilha._mod, [None, None, {"ilha": {"tela": E, "telas": {E: {"posicao": 0.9}}}}]
    ilha._autohide = False
    ilha._duvida_ate = d.time.monotonic() + 60
    monkeypatch.setattr(d, "get_json", lambda *a, **k: respostas.pop(0))
    ilha.island_config({"tela": P, "telas": {P: {"posicao": 0.1}}})
    _espera(lambda: not ilha._conferindo)
    assert ilha._tela().id == E and ilha._pos == 0.9 and not respostas
    vezes = []
    monkeypatch.setattr(d, "get_json", lambda *a, **k: vezes.append(1))
    ilha.island_config({"tela": P, "telas": {P: {"posicao": 0.1}}})
    _espera(lambda: not ilha._conferindo)
    assert ilha._tela().id == E and len(vezes) == d.CONFERE_VEZES  # nunca respondeu: fica onde está, e não pergunta para sempre


def test_uma_conferencia_por_vez_e_o_arraste_do_meio_vence(ilha, monkeypatch):
    import threading

    d, solta, juntas, pico = ilha._mod, threading.Event(), [], []
    ilha._autohide = False
    guardado = {"ilha": {"tela": P, "telas": {P: {"posicao": 0.2}}}}

    def pergunta(*_a, **_k):
        juntas.append(1)
        pico.append(len(juntas))
        r = {"ilha": dict(guardado["ilha"])}  # a resposta é a de quando perguntou
        solta.wait(5)
        juntas.pop()
        return r

    def grava(_url, corpo, **_k):
        guardado["ilha"] = {"tela": E, "telas": {E: {"posicao": 0.7}}}

    monkeypatch.setattr(d, "get_json", pergunta)
    monkeypatch.setattr(d, "patch_json", grava)
    ilha._duvida_ate = d.time.monotonic() + 60
    for _ in range(5):
        ilha.island_config({"tela": P, "telas": {P: {"posicao": 0.1}}})
    _espera(lambda: pico)
    ilha._arrastando = True  # o senhor pega a ilha enquanto a resposta vem
    ilha._soltou(d.ligadas[1], 0.7)
    _espera(lambda: not ilha._gravando)
    solta.set()
    _espera(lambda: not ilha._conferindo and ilha._veio is None)
    assert max(pico) == 1 and ilha._tela().id == E and ilha._pos == 0.7


def test_gravacao_que_quebra_nao_trava_as_proximas(ilha, monkeypatch):
    d, gravou = ilha._mod, []

    def patch(_url, corpo, **_k):
        gravou.append(corpo["ilha"]["telas"][P]["posicao"])
        if len(gravou) == 1:
            raise RuntimeError("quebrou")

    monkeypatch.setattr(d, "patch_json", patch)
    ilha._set_pos(0.1)
    _espera(lambda: not ilha._gravando)
    ilha._set_pos(0.2)
    _espera(lambda: gravou == [0.1, 0.2] and not ilha._gravando)


@pytest.mark.parametrize("ids,servem", [((P, E), [True, True]), ((P, ""), [True, False]), ((P, P), [False, False]), ((P, "id com espaço"), [True, False])])
def test_configuracoes_dizem_que_tela_da_para_escolher_e_a_rota_confere(monitores, ids, servem):
    c = _client()
    monitores[:] = [Monitor(m.index, m.left, m.top, m.right, m.bottom, m.primary, i, m.real) for m, i in zip(monitores, ids)]
    ilha_telas._cache["ts"] = 0
    assert [t["id_serve"] for t in c.get("/api/desk/telas").json()["telas"]] == servem
    for i, serve in zip(ids, servem):
        if i:
            r = c.patch("/api/desk", json={"ilha": {"tela": i}})
            assert r.status_code == (200 if serve else 409)
            assert (desk.config()["ilha"]["tela"] == i) is serve
    assert c.patch("/api/desk", json={"ilha": {"tela": "OUTRO#desligado"}}).status_code == 409
    assert c.patch("/api/desk", json={"ilha": {"tela": ""}}).status_code == 200  # "Ficar na principal" vale sempre


def test_ja_esta_la_so_com_a_ilha_ligada_e_aberta(monitores):
    from skills.ilha_tela import ilha_tela

    assert "não está aberta agora" in ilha_tela(None, lado="principal").speech
    ilha_telas.anotar_vista()
    desk.update_config({"ilha": {"ligada": False}})
    assert "desligada nas configurações" in ilha_tela(None, lado="principal").speech
    desk.update_config({"ilha": {"ligada": True}})
    assert "já está" in ilha_tela(None, lado="principal").speech


def test_area_livre_que_mudou_nao_faz_outro_monitor(monitores, monkeypatch):
    """A barra de tarefas apareceu entre as duas leituras: é o mesmo monitor."""
    from skills.ilha_tela import _achar, ilha_tela

    outra = monitores[0]._replace(bottom=1080) if hasattr(monitores[0], "_replace") else __import__("dataclasses").replace(monitores[0], bottom=1080)
    ilha_telas.anotar_vista()
    monkeypatch.setattr(ilha_telas, "atual", lambda _i: outra)
    assert _achar(monitores, outra, None, "outra").index == 2
    assert "já está" in ilha_tela(None, lado="principal").speech


@pytest.mark.parametrize("principal,lateral", [("", E), (E, E)])
def test_principal_sem_identidade_diz_que_nao_trouxe_a_ilha(monitores, principal, lateral):
    import asyncio

    from skills.cartoes_segunda_tela import tudo_de_volta

    desk.update_config({"ilha": {"tela": ""}})
    monitores[:] = [Monitor(1, 0, 0, 1920, 1020, True, principal, (1920, 1080)), Monitor(2, -1920, 0, 0, 1032, False, lateral, (1920, 1080))]
    ilha_telas._cache["ts"] = 0
    assert asyncio.run(tudo_de_volta(None)).speech == "Já está tudo na tela principal, senhor."  # nunca saiu de lá
    desk.update_config({"ilha": {"tela": E}})
    r = asyncio.run(tudo_de_volta(None))
    assert not r.ok and "consegui trazer a ilha" in r.speech
