"""V9.6.2: o medidor de som da palavra "Jarvis" não derruba mais o backend.

Em 08/12 o backend caía (violação de acesso no _ctypes.pyd) 1 a 2 minutos depois de ligar: o ouvido consulta
/api/voice/wake/state a cada poucos segundos e cada consulta criava objetos COM (pycaw) numa thread qualquer, sem
iniciar o COM. Agora o medidor roda sempre na MESMA thread, que inicia o COM, e só no modo palavra.
"""
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor

import os

import pytest

from modules import palavra_jarvis


@pytest.fixture
def meter(monkeypatch):
    """Medidor falso: anota em que thread rodou; COM falso; finge Windows só dentro do módulo."""
    calls = {"init": [], "peak": [], "value": 0.5}

    def fake_init():
        calls["init"].append(threading.get_ident())

    def fake_peak():
        calls["peak"].append(threading.get_ident())
        return calls["value"]

    monkeypatch.setattr(palavra_jarvis, "_meter_init", fake_init)
    monkeypatch.setattr(palavra_jarvis, "_peak", fake_peak)
    monkeypatch.setattr(palavra_jarvis, "os", types.SimpleNamespace(name="nt"))
    monkeypatch.setattr(palavra_jarvis, "_meter_pool", None)
    yield calls
    pool = palavra_jarvis._meter_pool  # noqa: SLF001
    if pool is not None:
        pool.shutdown(wait=True)


@pytest.mark.skipif(os.name != "nt", reason="V9.6.3: só no Windows (caminhos C:/ e o medidor de som do Windows)")
def test_meter_always_runs_on_one_thread_with_com_started(meter):
    with ThreadPoolExecutor(max_workers=8) as callers:
        results = list(callers.map(lambda _: palavra_jarvis._media_playing(), range(40)))  # noqa: SLF001
    assert all(results)
    assert len(meter["peak"]) == 40
    assert len(set(meter["peak"])) == 1  # sempre a mesma thread
    assert meter["init"] == [meter["peak"][0]]  # o COM foi iniciado uma vez, nessa thread
    assert threading.get_ident() not in meter["peak"]


def test_quiet_speaker_and_broken_meter_count_as_silence(meter, monkeypatch):
    meter["value"] = 0.0
    assert palavra_jarvis._media_playing() is False  # noqa: SLF001

    def broken():
        raise OSError("sem aparelho de som")

    monkeypatch.setattr(palavra_jarvis, "_peak", broken)
    assert palavra_jarvis._media_playing() is False  # noqa: SLF001


def test_stuck_meter_gives_up_in_time(meter, monkeypatch):
    monkeypatch.setattr(palavra_jarvis, "METER_TIMEOUT_S", 0.2)
    monkeypatch.setattr(palavra_jarvis, "_peak", lambda: time.sleep(1) or 1.0)
    start = time.monotonic()
    assert palavra_jarvis._media_playing() is False  # noqa: SLF001
    assert time.monotonic() - start < 0.9


def test_meter_is_only_read_in_wake_word_mode(monkeypatch):
    used = []
    monkeypatch.setattr(palavra_jarvis, "_media_playing", lambda: used.append(1) or True)
    monkeypatch.setattr(palavra_jarvis, "test_active", lambda now=None: False)
    assert palavra_jarvis.pause_check({"mic_mode": "botao"}) == (None, False)
    assert palavra_jarvis.pause_check({"mic_mode": "sempre"}) == (None, False)
    assert used == []
    assert palavra_jarvis.pause_check({"mic_mode": "palavra"}) == (None, True)
    assert used == [1]


def test_wake_test_reads_the_meter_even_in_button_mode(monkeypatch):
    monkeypatch.setattr(palavra_jarvis, "_media_playing", lambda: True)
    monkeypatch.setattr(palavra_jarvis, "test_active", lambda now=None: True)
    assert palavra_jarvis.pause_check({"mic_mode": "botao"}) == (None, True)
