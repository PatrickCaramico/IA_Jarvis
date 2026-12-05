"""V5.4: ao entrar na central, a decisão é do PC (vale para todos os aparelhos juntos).

V9.6.2: entrar não começa nem oferece mais o briefing (ver test_briefing_desbloqueio_962.py)."""
import random

import pytest
from datetime import datetime

from modules import entry_greeting, prefs

MORNING = datetime(2026, 11, 12, 8, 0)


@pytest.fixture(autouse=True)
def _one_screen_at_a_time(monkeypatch):
    """Nestes testes cada chamada é uma entrada nova (a janela de "mesma entrada" fica desligada)."""
    monkeypatch.setattr(entry_greeting, "SAME_ENTRY_SECONDS", 0)
    monkeypatch.setattr(entry_greeting, "_last_decision_at", 0.0)


def test_entry_stays_quiet_every_time():
    for _ in range(3):
        assert entry_greeting.decide(MORNING) == {"action": "none"}


def test_greeting_never_repeats_the_last_one(monkeypatch):
    monkeypatch.setattr(entry_greeting, "GREET_AFTER_UNLOCK", True)  # saudação extra (desligada por padrão)
    rng = random.Random(1)
    texts = [entry_greeting.decide(MORNING, rng)["text"] for _ in range(20)]
    assert all(a != b for a, b in zip(texts, texts[1:]))


def test_modes_never_start_briefing():
    for mode in ("first_login", "always", "off"):
        prefs.update(lock_daily_summary=mode)
        assert entry_greeting.decide(datetime(2026, 11, 12, 20, 0))["action"] == "none"


def test_two_screens_entering_together_speak_once(monkeypatch):
    """V5.6.2: aba antiga + aba nova (ou PC + celular) entrando juntas: a segunda fica em silêncio."""
    clock = [1000.0]
    monkeypatch.setattr(entry_greeting, "GREET_AFTER_UNLOCK", True)
    monkeypatch.setattr(entry_greeting, "SAME_ENTRY_SECONDS", 120)
    monkeypatch.setattr(entry_greeting.time, "monotonic", lambda: clock[0])
    assert entry_greeting.decide(MORNING)["action"] == "greet"
    clock[0] += 5
    assert entry_greeting.decide(MORNING) == {"action": "none"}
