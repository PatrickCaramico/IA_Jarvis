"""V9.6.3: o ouvido só abre o microfone na espera ou num pedido pelo botão, e só transcreve a partir do "Jarvis"."""
import contextlib
import json
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import voice_listener as vl  # noqa: E402

ALTO, ZERO = b"\x00\x10" * 4000, b"\x00\x00" * 4000


def _w(word, start, end=None, conf=0.95):
    return {"word": word, "start": start, "end": end or start + 0.4, "conf": conf}


class Fim(BaseException):
    pass


# ------------------------------------------------------------------ o que é transcrito
def test_o_que_foi_dito_antes_do_nome_e_jogado_fora():
    palavras = [_w("[unk]", 0.0, 2.0), _w("jarbas", 2.0, 2.5)]
    pcm, at = vl.so_do_nome(b"x" * (3 * 32000), 2.5, palavras)
    assert len(pcm) == int(1.1 * 32000) and abs(at - 0.6) < 0.01


@pytest.mark.parametrize("ouvido, nome", [
    ([_w("já", 0.1, 0.3), _w("basta", 0.3)], False), ([_w("a", 0.0, 0.1), _w("jarra", 0.1)], False),
    ([_w("já", 0.1, 0.3), _w("passou", 0.35)], False), ([_w("jardim", 0.1)], False),
    ([_w("árvores", 0.1)], True), ([_w("já", 0.1, 0.3), _w("vi", 0.3)], True), ([], True),
    ([_w("árvores", 0.1, 0.5), _w("que", 0.7), _w("jardim", 1.0)], True),  # "Jarvis, que jardim...": é pedido
])
def test_frase_parecida_nao_e_o_nome(ouvido, nome):
    assert vl.parecida(ouvido, 0.6) is not nome


# ------------------------------------------------------------------ silêncio, mudo e erro
def test_porteiro_poupa_o_silencio_e_nao_corta_o_comeco():
    p = vl.Porteiro()
    quieto = b"\x05\x00" * 4000
    assert not any(p.passa(quieto)[0] for _ in range(20))
    prontos, pulado = p.passa(ALTO)
    assert len(prontos) == p.FOLGA + 1 and pulado == (20 - p.FOLGA) * 0.25
    assert p.passa(ALTO) == ([ALTO], 0.0)
    assert sum(bool(p.passa(quieto)[0]) for _ in range(20)) == 4  # ouve mais um pouco e descansa


def test_lugar_barulhento_passa_sempre():
    p = vl.Porteiro()
    assert all(p.passa(b"\x40\x01" * 4000)[0] for _ in range(200))


def test_mudo_so_com_zero_de_verdade():
    m = vl.Mudo(0.0)
    assert not m.ouviu(ZERO, 10) and m.ouviu(ZERO, 21)
    assert not m.ouviu(ALTO, 22) and not m.ouviu(ZERO, 60) and m.ouviu(ZERO, 330)


def test_erro_so_diz_o_que_sabe():
    mic = [{"max_input_channels": 1, "name": "Mic"}]
    assert vl.motivo_do_erro(Exception("x", -9985), mic) == "ocupado"
    assert vl.motivo_do_erro(Exception("x", -9999), mic) == "nao_sei"
    assert vl.motivo_do_erro(Exception("x"), [{"max_input_channels": 0}]) == "desconectado"


def test_microfone_escolhido_sumiu_nao_abre_outro():
    import queue

    sd = types.SimpleNamespace(query_devices=lambda: [{"max_input_channels": 1, "name": "Webcam", "hostapi": 0}])
    with pytest.raises(vl.MicErro) as e, vl.microfone_aberto(sd, "Headset", queue.Queue()):
        pass
    assert e.value.motivo == "escolhido"


def test_microfone_que_para_de_mandar_som(monkeypatch):
    import queue

    monkeypatch.setattr(vl, "SEM_SOM_S", 0.01)
    with pytest.raises(vl.MicErro) as e:
        vl._pedaco(queue.Queue())
    assert e.value.motivo == "sem_audio"


# ------------------------------------------------------------------ quando o microfone abre
def _laco(monkeypatch, gate, ordens=None, voltas=4, esperar=None, falar=None):
    aberto = []
    ordens = ordens or vl.Ordens(gate)
    n = {"v": 0}

    def volta(*_):
        n["v"] += 1
        if n["v"] > voltas:
            raise Fim

    monkeypatch.setattr(ordens, "espera", volta)
    est = vl.Estado()

    def espera():
        aberto.append("espera")
        volta()
        (esperar or (lambda: None))()

    def fala():
        aberto.append("fala")
        ordens.fala = ""
        (falar or (lambda: None))()

    with contextlib.suppress(Fim):
        vl.laco(gate, est, ordens, fala, espera)
    return aberto, est


def _gate(**k):
    g = vl.Gate()
    for a, b in k.items():
        setattr(g, a, b)
    return g


def test_desligado_ou_pausado_o_microfone_nem_abre(monkeypatch):
    assert _laco(monkeypatch, _gate(mode="botao"))[0] == []
    aberto, est = _laco(monkeypatch, _gate(mode="palavra", pausa="jogo"))
    assert aberto == [] and est.atual == ("pausado", "jogo")
    assert _laco(monkeypatch, _gate(mode="palavra", down_since=-1e9))[0] == []  # JARVIS fora do ar


def test_botao_abre_com_a_espera_desligada_e_volta_a_fechar(monkeypatch):
    g = _gate(mode="botao")
    o = vl.Ordens(g)
    o.recebe({"n": 1, "tipo": "falar", "id": "abc"})
    aberto, est = _laco(monkeypatch, g, o)
    assert aberto == ["fala"] and est.atual == ("fechado", "")


def test_erro_nao_vira_laco_nem_trava_o_botao(monkeypatch):
    def quebra():
        raise vl.MicErro("desconectado")

    aberto, est = _laco(monkeypatch, _gate(mode="palavra"), voltas=6, esperar=quebra)
    assert aberto == ["espera"] and est.atual == ("erro", "desconectado")


# ------------------------------------------------------------------ falar pelo botão
class Rec:
    def __init__(self, fim_em, texto):
        self.n, self.fim_em, self.texto = 0, fim_em, texto

    def AcceptWaveform(self, _):  # noqa: N802
        self.n += 1
        return self.n == self.fim_em

    def Result(self):  # noqa: N802
        return json.dumps({"text": self.texto, "result": [_w(p, i, conf=0.8) for i, p in enumerate(self.texto.split())]})

    FinalResult = Result

    def PartialResult(self):  # noqa: N802
        return json.dumps({"partial": "que horas"})


def _fala(monkeypatch, rec, antes=None, pedacos=50):
    g = _gate()
    o = vl.Ordens(g)
    o.fala = "f1"
    ev = []
    relogio = {"t": 0.0}
    monkeypatch.setattr(vl, "_evento", lambda *a: ev.append(a[1:]))
    monkeypatch.setattr(vl, "microfone_aberto", lambda *a: contextlib.nullcontext())
    monkeypatch.setattr(vl, "time", types.SimpleNamespace(monotonic=lambda: relogio["t"]))

    def pedaco(_):
        relogio["t"] += 0.25
        if antes:
            antes(o, relogio["t"])
        return ALTO

    monkeypatch.setattr(vl, "_pedaco", pedaco)
    vl._falar(None, lambda: rec, g, o, vl.Estado(), None)
    assert o.fala == ""
    return ev


def test_falar_devolve_o_texto_sem_o_nome(monkeypatch):
    ev = _fala(monkeypatch, Rec(4, "jarbas que horas são"))
    assert ev[0] == ("ouvindo",) and ("parcial", "que horas") in ev and ("texto", "que horas são", 0.8) in ev and ev[-1] == ("fim",)


def test_falar_cancelado_ou_calado_nao_entrega_nada(monkeypatch):
    ev = _fala(monkeypatch, Rec(400, "conversa da sala"), antes=lambda o, t: setattr(o, "parar", "descartar") if t > 1 else None)
    assert not [e for e in ev if e[0] == "texto"]
    mudo = Rec(400, "")
    mudo.PartialResult = lambda: '{"partial": ""}'
    assert _fala(monkeypatch, mudo) == [("ouvindo",), ("fim",)]


def test_ordens_ignora_parar_de_outra_fala():
    o = vl.Ordens(_gate())
    o.recebe({"n": 1, "tipo": "falar", "id": "a"})
    o.recebe({"n": 2, "tipo": "parar", "id": "b"})
    assert o.fala == "a" and o.parar == ""


def test_o_relato_nao_leva_texto(monkeypatch):
    """Nada do que foi ouvido sai no estado, no aviso do chamado nem no registro."""
    fonte = Path(vl.__file__).read_text(encoding="utf-8")
    assert "log.info(\"Interrupção por voz: %s\", heard_stop)" in fonte  # só frases da lista fechada
    enviados = []
    monkeypatch.setattr(vl, "_post", lambda path, corpo, t: enviados.append(corpo) or 200)
    vl.notify_wake(False, 0.9)
    assert enviados == [{"presenca": False, "conf": 0.9, "cortou": False}]


def test_bloqueada_o_microfone_escolhido_vem_da_resposta_do_relato(monkeypatch):
    g = _gate(device="Fone")
    monkeypatch.setattr(vl, "_get", lambda rota, timeout=3: {"status": "ok"} if rota == "/api/health" else {"voice_listener_enabled": True})
    g.at = -1000
    g.poll()
    assert g.device == "Fone"  # as preferências públicas não dizem: fica o que já sabia
    monkeypatch.setattr(vl, "_post_json", lambda *_a: (200, {"status": "ok", "aparelho": "Mesa"}))
    vl.Estado(g).relata("espera", "", None)
    assert g.device == "Mesa"
    monkeypatch.setattr(vl, "_post_json", lambda *_a: (0, {}))
    vl.Estado(g).relata("espera", "", None)
    assert g.device == "Mesa"  # sem resposta, não troca de microfone
