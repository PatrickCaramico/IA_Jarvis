"""V9.6.2: desbloquear a central não começa mais o briefing.

Em 04/12, às 20:40:45, o rosto liberou a central e às 20:41:13 o "boa noite" inteiro começou sozinho: a 1ª
entrada do dia devolvia "briefing" em /api/briefing/entry (V5.4) e a central rodava o comando. Agora o briefing
só começa quando o usuário pede ou numa rotina marcada; a 1ª entrada do dia ganha só uma frase curta.

Também: o Spotify levou 10 s para pausar; o prazo de 6 s registrava "Não consegui pausar a música", a música
pausava depois e não voltava no fim do briefing.
"""
import asyncio
import logging
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

import main
from core import briefing_flow, session, speech
from modules import access, briefing_music, entry_greeting, face, lock_pin, prefs
from modules import tts as tts_module

NIGHT = datetime(2026, 12, 4, 20, 40)


@pytest.fixture(autouse=True)
def _each_entry_is_new(monkeypatch):
    monkeypatch.setattr(entry_greeting, "SAME_ENTRY_SECONDS", 0)
    monkeypatch.setattr(entry_greeting, "_last_decision_at", 0.0)


@pytest.fixture
def unlock(isolated_data, monkeypatch):
    spoken, started = [], []

    async def fake_speak(text, release_busy=True, idle_after=True):
        spoken.append(text)
        session.busy = False

    async def fake_broadcast(event):
        return None

    async def fake_send_local(event):
        return 1

    async def fake_start(*args, **kwargs):
        started.append(args)
        return {}

    monkeypatch.setattr(speech, "speak", fake_speak)
    monkeypatch.setattr(tts_module, "stop_playback", lambda: None)
    monkeypatch.setattr(main.manager, "broadcast", fake_broadcast)
    monkeypatch.setattr(main.manager, "send_local", fake_send_local)
    monkeypatch.setattr(briefing_flow, "start", fake_start)
    monkeypatch.setattr(face, "has_profile", lambda: True)
    monkeypatch.setattr(face, "get_name", lambda: "Patrick")
    monkeypatch.setattr(face, "verify_against_profile",
                        lambda timeout=None, on_frame=None, refs=None, on_stage=None: {"verified": True, "saw_face": True, "score": 0.6})
    lock_pin.set_pin("4821")
    access.lock("test")
    session.busy = False
    return spoken, started


# --------------------------------------------------------------------------- desbloqueio sem briefing
def test_face_unlock_then_entry_never_starts_briefing(unlock):
    """O caso do log: rosto reconhecido e a central entrando no 1º acesso do dia."""
    spoken, started = unlock
    client = TestClient(main.app)
    assert client.post("/api/auth/verify", json={"mode": "login"}).json()["verified"] is True
    decision = client.post("/api/briefing/entry").json()
    assert decision == {"action": "none"}
    assert started == []
    # a saudação do desbloqueio leva só a lembrança curta (e não diz que o briefing vai começar)
    assert len(spoken) == 1 and "é só dizer" in spoken[0]
    assert len(spoken[0]) < 160


def test_entry_is_quiet_in_every_mode(isolated_data):
    for mode in ("first_login", "always", "off"):
        prefs.update(lock_daily_summary=mode)
        assert entry_greeting.decide(NIGHT)["action"] == "none"
        assert entry_greeting.briefing_pending(NIGHT) is False


def test_hint_once_per_day_and_not_after_briefing(isolated_data):
    assert entry_greeting.entry_hint(NIGHT) == "Quando quiser o fechamento do dia, é só dizer boa noite."
    assert entry_greeting.entry_hint(NIGHT) == ""  # 2ª entrada: nada
    tomorrow = datetime(2026, 12, 5, 8, 0)
    entry_greeting.mark_briefed(tomorrow)  # pediu "bom dia" antes de entrar
    assert entry_greeting.entry_hint(tomorrow) == ""


def test_hint_modes(isolated_data):
    prefs.update(lock_daily_summary="off")
    assert entry_greeting.entry_hint(NIGHT) == ""
    prefs.update(lock_daily_summary="always")
    assert entry_greeting.entry_hint(NIGHT) and entry_greeting.entry_hint(NIGHT)
    assert "bom dia" in entry_greeting.entry_hint(datetime(2026, 12, 5, 9, 0))


def test_unlock_speech_first_entry_greets_with_hint(isolated_data):
    out = entry_greeting.unlock_speech("Boa noite, Patrick.", "Identidade confirmada.", now=NIGHT)
    assert out == "Boa noite, Patrick. Quando quiser o fechamento do dia, é só dizer boa noite."
    # logo depois: a regra V7.2 de "só de vez em quando" continua valendo
    assert entry_greeting.unlock_speech("Boa noite.", "Ok.", now=NIGHT) == ""


def test_voice_request_still_opens_briefing():
    """Pedir "boa noite" continua abrindo o fechamento (o pedido do usuário é o gatilho)."""
    from modules import briefing

    assert briefing.request_mode("boa noite") == "evening"
    assert briefing.request_mode("bom dia") == "morning"


# --------------------------------------------------------------------------- música pausada com atraso
def test_slow_spotify_pause_is_kept_and_resumed(monkeypatch, caplog):
    import time as _time

    monkeypatch.setattr(briefing_music, "pause_if_playing", lambda: (_time.sleep(0.3), {"title": "Nunca Mais"})[1])
    monkeypatch.setattr(briefing_flow, "PAUSE_WAIT_S", 0.05)
    resumed = []
    monkeypatch.setattr(briefing_music, "resume", lambda paused: resumed.append(paused) or True)

    async def run():
        music = briefing_flow.Music("topic:x").start()
        await music.wait_pause(timeout=0.1)  # o briefing segue sem esperar a pausa atrasada
        await music.finish(canceled=False)
        return music

    with caplog.at_level(logging.WARNING):
        music = asyncio.run(run())
    assert music.paused == {"title": "Nunca Mais"}
    assert resumed == [{"title": "Nunca Mais"}]  # antes: a música pausada tarde nunca voltava
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert any("demorou para pausar" in r.getMessage() for r in caplog.records)


def test_fast_pause_unchanged(monkeypatch):
    monkeypatch.setattr(briefing_music, "pause_if_playing", lambda: None)
    assert asyncio.run(briefing_flow._pause_music()) is None
