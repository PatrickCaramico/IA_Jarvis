"""V9.6.2: detector da palavra "Jarvis" no ouvido offline (texto e áudio falsos, sem microfone nem Vosk)."""
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import voice_listener as vl  # noqa: E402


def w(word, start, end, conf=1.0):
    return {"word": word, "start": start, "end": end, "conf": conf}


def test_wake_hit_needs_confidence():
    assert vl.wake_hit([w("jarvis", 0.1, 0.6, 0.95)], 0.7) == 0.6
    assert vl.wake_hit([w("jarvis", 0.1, 0.6, 0.4)], 0.7) is None  # a TV dizendo algo parecido
    assert vl.wake_hit([w("ei", 0.0, 0.1), w("jarbas", 0.1, 0.5, 0.8)], 0.7) == 0.5
    assert vl.wake_hit([w("[unk]", 0.1, 0.6)], 0.1) is None
    assert vl.wake_hit([], 0.5) is None


def test_phrase_with_and_without_request():
    full = [w("jarvis", 0.1, 0.6), w("que", 0.7, 0.8), w("horas", 0.8, 1.0), w("são", 1.0, 1.2)]
    assert vl.split_request(full, 0.6) == "que horas são"  # já executa direto
    assert vl.split_request([w("jarvis", 0.1, 0.6)], 0.6) == ""  # só chamou
    for words in (["tá", "aí"], ["você", "está", "aí"], ["você", "tá", "aí"], ["tá", "me", "ouvindo"]):
        full = [w("jarvis", 0.1, 0.6)] + [w(x, 0.7 + i * 0.2, 0.8 + i * 0.2) for i, x in enumerate(words)]
        assert vl.split_request(full, 0.6) == "", words  # "Jarvis, tá aí?" = só chamou: responde e abre o microfone
    assert vl.strip_presence("tá aí?") == ""
    # o modelo completo ouviu "tá aí" como "cai": vale o que a gramática ouviu
    assert vl.grammar_presence([w("jarbas", 0.1, 0.5), w("ta", 0.6, 0.7), w("ai", 0.7, 0.8)])
    assert not vl.grammar_presence([w("jarbas", 0.1, 0.5), w("[unk]", 0.6, 0.9)])  # disse mais coisa: é pedido
    assert not vl.grammar_presence([w("jarbas", 0.1, 0.5)])
    assert vl.strip_presence("tá chovendo aí fora") == "tá chovendo aí fora"


def test_mic_mode_from_backend_or_old_pref():
    assert vl.mic_mode({"mode": "palavra"}, None) == "palavra"
    assert vl.mic_mode(None, {"prefs": {"mic_push_to_talk": False}}) == "sempre"  # backend antigo
    assert vl.mic_mode(None, {"prefs": {"mic_push_to_talk": True}}) == "botao"
    assert vl.mic_mode(None, None, last="palavra") == "palavra"  # JARVIS fora do ar: o último
    assert vl.mic_mode(None, None) == "botao"  # nunca soube: microfone fechado


def test_should_listen_wake():
    ok = {"status": "ok", "speaking": False}
    assert vl.should_listen_wake(ok, True, {"mode": "palavra", "paused": False})
    assert not vl.should_listen_wake({"status": "ok", "speaking": True}, True, None)  # não ouve a própria voz
    assert not vl.should_listen_wake(ok, True, {"paused": True})  # reunião, jogo ou gravação
    assert not vl.should_listen_wake(ok, False, None)
    assert not vl.should_listen_wake(None, True, None)


def test_silence_deadline_waits_for_the_greeting():
    win = vl.WakeWindow(100.0, silence=8.0)
    assert not win.expired(107.9)
    assert win.expired(108.0)  # 8 s de silêncio: fecha sozinho
    win = vl.WakeWindow(100.0, silence=8.0)
    win.hold(103.0)  # o JARVIS ainda dizendo "Às ordens, senhor."
    assert not win.expired(110.0)
    win.voice(110.0)  # o senhor começou a falar
    assert not win.expired(117.0) and win.expired(118.0)


def test_utterance_buffer_caps_long_audio():
    buf = vl.Utterance(max_seconds=1.0, rate=100)  # 200 bytes
    assert buf.add(b"x" * 150)
    assert not buf.add(b"x" * 100)  # música sem fim: descarta e recomeça
    buf.clear()
    assert buf.data() == b"" and buf.add(b"ab") and buf.data() == b"ab"


# ------------------------------------------------------------------ laço com Vosk e microfone falsos
class FakeRec:
    """Reconhecedor falso. A gramática fecha a frase no 3º pedaço e devolve script["wake"] (só na primeira frase). O modelo completo fecha a
    frase a cada 3 pedaços e devolve, em ordem, os resultados de script["full"] (listas de palavras)."""

    script: dict = {}

    def __init__(self, model, rate, grammar=None):
        self.grammar = grammar
        self.n = 0

    def SetWords(self, _):  # noqa: N802
        pass

    def AcceptWaveform(self, chunk):  # noqa: N802
        self.n += max(1, len(chunk) // 20)  # o áudio guardado chega de uma vez: conta como vários pedaços
        if self.n >= 3:
            self.n = 0
            return True
        return False

    def _words(self):
        import json

        if self.grammar:
            words = FakeRec.script.pop("wake", []) if self.grammar != "stop" else []  # o "Jarvis" só uma vez
        else:
            pending = FakeRec.script.setdefault("full", [])
            words = pending.pop(0) if pending else []
        return json.dumps({"result": words, "text": " ".join(x["word"] for x in words)})

    def Result(self):  # noqa: N802
        return self._words()

    def FinalResult(self):  # noqa: N802
        return self._words() if not self.grammar else '{"result": [], "text": ""}'

    def PartialResult(self):  # noqa: N802
        return '{"partial": ""}'


class Stop(Exception):
    pass


INTERROMPER = vl.interrupt_speech


def _run_wake(monkeypatch, script, chunks=6, gate_attrs=None):
    import queue

    FakeRec.script = script
    fake_vosk = types.SimpleNamespace(KaldiRecognizer=FakeRec)
    monkeypatch.setitem(sys.modules, "vosk", fake_vosk)

    class FakeStream:
        def __init__(self, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    sd = types.SimpleNamespace(RawInputStream=FakeStream, query_devices=lambda: [])
    audio = queue.Queue()
    for _ in range(chunks):
        audio.put(b"\x00\x01" * 10)

    real_get = audio.get

    def get():
        if audio.empty():
            raise Stop
        return real_get()

    audio.get = get
    gate = vl.Gate()
    gate.mode, gate.wake_open, gate.device = "palavra", True, ""
    for k, v in (gate_attrs or {}).items():
        setattr(gate, k, v)
    if vl.interrupt_speech is INTERROMPER:  # V9.6.3: o teste nunca fala com o JARVIS de verdade deste PC
        monkeypatch.setattr(vl, "interrupt_speech", lambda: {"cortou": False, "eco": False})
    sent, woke = [], []
    sender = types.SimpleNamespace(submit=sent.append)
    monkeypatch.setattr(vl, "notify_wake", lambda heard, conf=None, *cortou: woke.append((heard, conf, *cortou)))
    monkeypatch.setattr(vl, "_in_thread", lambda fn, *args: fn(*args))
    monkeypatch.setattr(vl, "beep", lambda: None)
    try:
        vl._listen_wake(False, sd, None, gate, sender, lambda: FakeRec(None, 16000, "stop"), audio)
    except Stop:
        pass
    return sent, woke


def test_loop_runs_request_said_with_jarvis(monkeypatch):
    script = {"wake": [w("jarvis", 0.1, 0.6, 0.95)],
              "full": [[w("jarvis", 0.1, 0.6), w("que", 0.7, 0.8), w("horas", 0.8, 1.0), w("são", 1.0, 1.2)]]}
    sent, woke = _run_wake(monkeypatch, script, chunks=3)
    assert sent == ["que horas são"] and woke == []  # direto, sem pedir de novo


def test_loop_jarvis_alone_greets_then_takes_the_request(monkeypatch):
    script = {"wake": [w("jarvis", 0.1, 0.6, 0.9)],
              "full": [[w("jarvis", 0.1, 0.6)],  # a frase do "Jarvis" acabou sem pedido
                       [w("que", 0.2, 0.4), w("horas", 0.4, 0.7), w("são", 0.7, 0.9)]]}
    sent, woke = _run_wake(monkeypatch, script)
    assert woke and woke[0][1] == 0.9  # o backend responde "Às ordens, senhor."
    assert sent == ["que horas são"]  # a próxima frase é o pedido


def test_loop_ignores_weak_jarvis(monkeypatch):
    script = {"wake": [w("jarvis", 0.1, 0.6, 0.3)], "full": [[w("que", 0.7, 0.8)]]}
    sent, woke = _run_wake(monkeypatch, script, gate_attrs={"min_conf": 0.7})
    assert sent == [] and woke == []


def test_loop_quiet_while_jarvis_speaks_or_paused(monkeypatch):
    script = {"wake": [w("jarvis", 0.1, 0.6, 0.95)], "full": [[w("jarvis", 0.1, 0.6), w("horas", 0.7, 0.9)]]}
    sent, woke = _run_wake(monkeypatch, script, gate_attrs={"wake_open": False})
    assert sent == [] and woke == []


def test_loop_presence_from_grammar_wins_over_mishearing(monkeypatch):
    script = {"wake": [w("jarbas", 0.1, 0.6, 0.97), w("ta", 0.7, 0.8), w("ai", 0.8, 0.9)],
              "full": [[w("árvores", 0.1, 0.6), w("cai", 0.7, 0.9)]]}  # áudio real: "Jarvis, tá aí?" -> "árvores cai"
    sent, woke = _run_wake(monkeypatch, script, chunks=3)
    assert sent == [] and woke  # não manda "cai" como pedido: responde e abre o microfone


# ------------------------------------------------------------------ V9.6.3: "Jarvis" no meio da fala
FALANDO = {"wake_open": False, "wake_barge_in": True}


def _w(word, start, conf=0.95):
    return {"word": word, "start": start, "end": start + 0.4, "conf": conf}


def test_jarvis_corta_a_fala_e_leva_o_pedido(monkeypatch):
    cortes = []
    monkeypatch.setattr(vl, "interrupt_speech", lambda: cortes.append(1) or {"cortou": True, "eco": False})
    sent, woke = _run_wake(monkeypatch, {"wake": [_w("jarbas", 0.0)],
                                         "full": [[_w("jarbas", 0.0), _w("que", 0.5), _w("horas", 0.9), _w("sao", 1.3)]]},
                           chunks=9, gate_attrs=FALANDO)
    assert cortes == [1] and sent == ["que horas sao"] and not woke
    assert sent[0].voz == {"nome": True, "conf": 0.95, "som": False}


def test_jarvis_sozinho_corta_e_abre_o_microfone_sem_cumprimentar(monkeypatch):
    monkeypatch.setattr(vl, "interrupt_speech", lambda: {"cortou": True, "eco": False})
    _, woke = _run_wake(monkeypatch, {"wake": [_w("jarbas", 0.0)], "full": [[_w("jarbas", 0.0)]]}, chunks=9, gate_attrs=FALANDO)
    assert woke == [("jarbas", 0.95, True)]  # o backend só escuta, sem "Às ordens"


def test_a_voz_dele_dizendo_jarvis_nao_vira_pedido(monkeypatch):
    for resposta in ({"cortou": False, "eco": True}, {}):  # eco, ou o backend não respondeu
        monkeypatch.setattr(vl, "interrupt_speech", lambda r=resposta: r)
        sent, woke = _run_wake(monkeypatch, {"wake": [_w("jarbas", 0.0)], "full": [[_w("jarbas", 0.0), _w("sim", 0.5)]]},
                               chunks=9, gate_attrs=FALANDO)
        assert not sent and not woke


def test_voz_sem_o_nome_nao_corta_nem_vira_pedido(monkeypatch):
    monkeypatch.setattr(vl, "interrupt_speech", lambda: 1 / 0)
    sent, woke = _run_wake(monkeypatch, {"wake": [_w("[unk]", 0.0)], "full": [[_w("sim", 0.0)]]}, chunks=9, gate_attrs=FALANDO)
    assert not sent and not woke


def test_jarvis_para_cancela_sem_entrar_na_fila(monkeypatch):
    cancelou = []
    monkeypatch.setattr(vl, "interrupt_speech", lambda: {"cortou": True, "eco": False})
    monkeypatch.setattr(vl, "cancel_current", lambda: cancelou.append(1))
    sent, _ = _run_wake(monkeypatch, {"wake": [_w("jarbas", 0.0)], "full": [[_w("jarbas", 0.0), _w("para", 0.5)]]},
                        chunks=9, gate_attrs=FALANDO)
    assert cancelou and not sent


def test_pedido_leva_a_menor_certeza():
    p = vl.pedido("sim", [_w("jarbas", 0.0, 0.9), _w("sim", 0.5, 0.42)], nome=False, som=True)
    assert p == "sim" and p.voz == {"nome": False, "conf": 0.42, "som": True}
    assert vl.pedido("sim", [], nome=True, som=False).voz["conf"] is None  # V9.6.3: não sei não é certeza
    assert vl.pedido("sim", [{"word": "sim"}], nome=True, som=False).voz["conf"] == 0.0
