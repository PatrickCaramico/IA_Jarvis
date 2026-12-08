"""V9.6.2: palavra "Jarvis" com música — achar a palavra sem o fim da frase, fone não conta como caixa e a música
baixa enquanto o JARVIS ouve o pedido (e volta depois)."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

from core import runtime, safe_io, session, speech
from modules import palavra_jarvis

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import voice_listener as vl  # noqa: E402

RATE = 16000
WORD = 1000  # amostra "falando Jarvis" com confiança alta
WEAK = 500  # "Jarvis" de baixa confiança (parece, mas não é)


# ------------------------------------------------------------------ um reconhecedor falso, previsível
class FakeRec:
    """Imita o KaldiRecognizer da gramática: cada trecho contínuo de amostras WORD/WEAK é uma palavra "jarbas";
    o resto é música. Nunca fecha a frase sozinho (música sem pausa), como acontecia no PC do senhor."""

    def __init__(self, endpoint_every_s=None):
        self.samples = []
        self.endpoint_every_s = endpoint_every_s

    def SetPartialWords(self, on):  # noqa: N802
        self.partial_words = on

    def AcceptWaveform(self, data):  # noqa: N802
        self.samples += list(memoryview(data).cast("h"))
        return False

    def _words(self, only_ended):
        out, start, value = [], None, 0
        for i, s in enumerate(self.samples + [0]):
            if s in (WORD, WEAK) and start is None:
                start, value = i, s
            elif s not in (WORD, WEAK) and start is not None:
                ended = i < len(self.samples)
                conf = (0.95 if value == WORD else 0.5) if ended else 0.3  # palavra cortada no fim: incerta
                if ended or not only_ended:
                    out.append({"word": "jarbas", "start": start / RATE, "end": i / RATE, "conf": conf})
                start = None
        return out

    def PartialResult(self):  # noqa: N802
        return json.dumps({"partial": "", "partial_result": self._words(only_ended=True)})

    def FinalResult(self):  # noqa: N802
        return json.dumps({"text": "", "result": self._words(only_ended=False)})

    def Result(self):  # noqa: N802
        return self.FinalResult()


def _stream(seconds, words):
    """Áudio de `seconds` s de "música" (100) com palavras [(início, duração, valor)]."""
    samples = [100] * int(seconds * RATE)
    for start, dur, value in words:
        a = int(start * RATE)
        samples[a:a + int(dur * RATE)] = [value] * int(dur * RATE)
    return memoryview(bytearray(len(samples) * 2)).cast("h"), samples


def _run(samples, min_conf=0.7, **kw):
    spot = vl.WakeSpotter(FakeRec, **kw)
    hits = []
    data = b"".join(int(s).to_bytes(2, "little", signed=True) for s in samples)
    for i in range(0, len(data), 8000):  # 0,25 s por vez, como o ouvido
        hit = spot.feed(data[i:i + 8000], min_conf)
        if hit is not None:
            hits.append(((i + 8000) / 2 / RATE, hit))
    return spot, hits


def test_finds_jarvis_in_the_middle_of_endless_music():
    """Antes: com música a frase nunca fechava e, depois de 12 s, era jogada fora sem conferir. Agora acha."""
    _, samples = _stream(20, [(9.0, 0.6, WORD)])
    _, hits = _run(samples)
    assert len(hits) == 1
    when, hit = hits[0]
    assert 9.6 <= when <= 10.5  # decide logo depois da palavra (pelo parcial), sem esperar a frase acabar
    assert hit["conf"] >= 0.9 and hit["pcm"]  # o áudio da frase vai para o modelo completo (o pedido)


def test_word_cut_between_two_windows_is_heard_by_the_next_one():
    """O corte de 4 s cai no meio do "Jarvis": a sobreposição de 1 s entrega a palavra inteira ao reconhecedor novo."""
    _, samples = _stream(12, [(3.8, 0.6, WORD)])  # 3,8 a 4,4 s: atravessa o corte dos 4 s
    _, hits = _run(samples, settle_s=10.0)  # sem o atalho do parcial: só o corte decide
    assert len(hits) == 1


def test_weak_lookalike_is_refused_and_reported():
    _, samples = _stream(10, [(2.0, 0.6, WEAK)])
    spot, hits = _run(samples)
    assert hits == []
    assert spot.weak == [] or all(c < 0.7 for c in spot.weak)


def test_same_word_is_not_counted_twice_in_the_overlap():
    _, samples = _stream(10, [(3.5, 0.4, WORD)])
    _, hits = _run(samples, settle_s=10.0)  # o corte dos 4 s vê a palavra; a sobreposição a mostraria de novo
    assert len(hits) == 1


def test_two_calls_are_two_hits():
    _, samples = _stream(16, [(2.0, 0.6, WORD), (10.0, 0.6, WORD)])
    _, hits = _run(samples)
    assert len(hits) == 2


# ------------------------------------------------------------------ fone não conta como caixa
@pytest.mark.parametrize("name,fone", [
    ("Fones de ouvido (KA-8193 H)", True), ("Headset (KA-8193 H)", True), ("Fone de ouvido Bluetooth", True),
    ("Alto-falantes (USB PnP Audio Device)", False), ("Alto-falantes (Cirrus Logic High Definition Audio)", False),
    ("22MP55 (HD Audio Driver for Display Audio)", False),
])
def test_headphones_by_name(name, fone):
    assert palavra_jarvis.is_headphones(name) is fone


def test_music_in_headphones_does_not_raise_the_bar(monkeypatch):
    monkeypatch.setattr(palavra_jarvis, "_WINDOWS", True)
    monkeypatch.setattr(palavra_jarvis, "_peak", lambda: 0.4)
    monkeypatch.setattr(palavra_jarvis, "_output_name", "Fones de ouvido (KA-8193 H)")
    assert palavra_jarvis._media_playing() is False  # noqa: SLF001
    monkeypatch.setattr(palavra_jarvis, "_output_name", "Alto-falantes (USB PnP Audio Device)")
    assert palavra_jarvis._media_playing() is True  # noqa: SLF001
    monkeypatch.setattr(palavra_jarvis, "_peak", lambda: 0.0)
    assert palavra_jarvis._media_playing() is False  # noqa: SLF001


# ------------------------------------------------------------------ a música baixa e volta
class FakeVolume:
    def __init__(self, value):
        self.value = value

    def GetMasterVolume(self):  # noqa: N802
        return self.value

    def SetMasterVolume(self, value, ctx):  # noqa: N802, ARG002
        self.value = value


class FakeSession:
    def __init__(self, key, pid, state, volume):
        self.InstanceIdentifier = key
        self.ProcessId = pid
        self.State = state
        self.SimpleAudioVolume = FakeVolume(volume)


@pytest.fixture
def sound(monkeypatch):
    import os

    spotify = FakeSession("spotify", 4242, 1, 0.8)
    paused = FakeSession("chrome", 5151, 0, 1.0)  # aberto, mas sem tocar
    own = FakeSession("jarvis", os.getpid(), 1, 1.0)  # a voz do próprio JARVIS não baixa
    monkeypatch.setattr(palavra_jarvis, "_WINDOWS", True)
    monkeypatch.setattr(palavra_jarvis, "_sessions", lambda: [spotify, paused, own])
    palavra_jarvis.reset_for_tests()
    yield {"spotify": spotify, "paused": paused, "own": own}
    palavra_jarvis.reset_for_tests()


def test_duck_lowers_only_what_is_playing_and_restores(sound):
    assert asyncio.run(palavra_jarvis.duck()) is True
    assert sound["spotify"].SimpleAudioVolume.value == pytest.approx(0.16)
    assert sound["paused"].SimpleAudioVolume.value == 1.0 and sound["own"].SimpleAudioVolume.value == 1.0
    saved = safe_io.read_json(palavra_jarvis._DUCK_PATH)  # noqa: SLF001 - salvo antes, para voltar após uma queda
    assert saved["sessions"] == {"spotify": 0.8}
    assert asyncio.run(palavra_jarvis.duck()) is False  # já está baixa: não baixa de novo (nem perde o original)
    assert asyncio.run(palavra_jarvis.unduck("teste")) is True
    assert sound["spotify"].SimpleAudioVolume.value == 0.8
    assert safe_io.read_json(palavra_jarvis._DUCK_PATH) == {}  # noqa: SLF001


def test_restore_respects_a_volume_the_user_changed(sound):
    asyncio.run(palavra_jarvis.duck())
    sound["spotify"].SimpleAudioVolume.value = 0.5  # o senhor mexeu no volume no meio
    asyncio.run(palavra_jarvis.unduck("teste"))
    assert sound["spotify"].SimpleAudioVolume.value == 0.5


def test_volume_comes_back_after_a_crash(sound):
    sound["spotify"].SimpleAudioVolume.value = 0.16  # o backend caiu com a música baixa
    safe_io.write_json(palavra_jarvis._DUCK_PATH, {"factor": 0.2, "sessions": {"spotify": 0.8}})  # noqa: SLF001
    asyncio.run(palavra_jarvis.restore_after_crash())
    assert sound["spotify"].SimpleAudioVolume.value == 0.8
    sound["spotify"].SimpleAudioVolume.value = 0.3
    asyncio.run(palavra_jarvis.restore_after_crash())  # uma vez por processo
    assert sound["spotify"].SimpleAudioVolume.value == 0.3


@pytest.fixture
def quiet(monkeypatch):
    said, sent, tracked = [], [], []

    async def fake_speak(text, release_busy=True, idle_after=True):
        said.append(text)
        return True

    async def fake_broadcast(event):
        sent.append(event)

    monkeypatch.setattr(speech, "speak", fake_speak)
    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    monkeypatch.setattr(runtime, "track", lambda coro: tracked.append(coro))
    session.busy = False
    yield {"said": said, "sent": sent, "tracked": tracked}
    for coro in tracked:
        coro.close()


def test_wake_ducks_and_silence_brings_music_back(sound, quiet):
    asyncio.run(palavra_jarvis.on_wake("jarvis", 0.9))
    assert {"type": "wake_word", "phase": "listening", "silence_s": 8.0, "ducked": True} in quiet["sent"]
    assert sound["spotify"].SimpleAudioVolume.value == pytest.approx(0.16)
    asyncio.run(palavra_jarvis.on_end("silencio"))
    assert sound["spotify"].SimpleAudioVolume.value == 0.8


def test_after_a_request_music_waits_for_the_reply(sound, quiet, monkeypatch):
    monkeypatch.setattr(palavra_jarvis.asyncio, "sleep", _fast_sleep)
    asyncio.run(palavra_jarvis.on_wake("jarvis", 0.9))
    asyncio.run(palavra_jarvis.on_end("pedido"))
    assert sound["spotify"].SimpleAudioVolume.value == pytest.approx(0.16)  # ainda baixa: a resposta vem aí
    waiter = quiet["tracked"].pop()
    session.busy = True
    checks = {"n": 0}

    async def go():
        task = asyncio.ensure_future(waiter)
        while not task.done():
            checks["n"] += 1
            if checks["n"] > 5:
                session.busy = False  # o JARVIS terminou de responder
            await _real_sleep(0)
        return task.result()

    asyncio.run(go())
    assert checks["n"] > 5 and sound["spotify"].SimpleAudioVolume.value == 0.8
    session.busy = False


_real_sleep = asyncio.sleep


async def _fast_sleep(_s):
    await _real_sleep(0)


def test_safety_net_brings_music_back_even_without_the_end_notice(sound, monkeypatch):
    monkeypatch.setattr(palavra_jarvis, "pause_check", lambda data: (None, False))
    asyncio.run(palavra_jarvis.duck())
    palavra_jarvis._duck["since"] -= palavra_jarvis.DUCK_MAX_S + 1  # noqa: SLF001
    asyncio.run(palavra_jarvis.state())
    assert sound["spotify"].SimpleAudioVolume.value == 0.8
