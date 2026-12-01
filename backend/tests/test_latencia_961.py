"""V9.6.1: latência por etapa de cada turno, numa linha só do log."""
import asyncio
import logging

import pytest

from core import turn_timing as tt


@pytest.fixture(autouse=True)
def _clean():
    tt.reset_for_tests()
    yield
    tt.reset_for_tests()


def test_line_waits_for_the_voice(caplog):
    async def scenario():
        token = tt.start(12)
        tt.mark("skill")
        tt.mark("legado")
        tt.mark("ia_1o_token")
        tt.mark("ia")
        tt.mark("ia")  # só a primeira conta
        turn = tt.current()

        async def speak():
            tt.voice_started()

        voice = asyncio.ensure_future(speak())  # a fala roda numa tarefa (copia o contexto)
        tt.finish()
        tt.reset(token)
        await voice
        return turn

    with caplog.at_level(logging.INFO, logger="jarvis.latencia"):
        turn = asyncio.run(scenario())
    lines = [r.getMessage() for r in caplog.records if r.name == "jarvis.latencia"]
    assert len(lines) == 1 and lines[0].startswith("turno=12 caminho=ia skill=")
    assert all(k in lines[0] for k in ("legado=", "ia_1o_token=", "ia=", "voz="))
    assert turn.logged
    assert tt.summary()["turnos"] == 1 and "voz" in tt.summary()


def test_skill_path_and_no_voice_logs_after_wait(caplog, monkeypatch):
    monkeypatch.setattr(tt, "VOICE_WAIT_S", 0.01)

    async def scenario():
        token = tt.start(3)
        tt.mark("skill")
        tt.mark("skill_ok")
        tt.finish()
        tt.reset(token)
        await asyncio.sleep(0.05)

    with caplog.at_level(logging.INFO, logger="jarvis.latencia"):
        asyncio.run(scenario())
    lines = [r.getMessage() for r in caplog.records if r.name == "jarvis.latencia"]
    assert lines == [lines[0]] and lines[0].startswith("turno=3 caminho=skill skill=") and "voz" not in lines[0]


def test_marks_outside_a_turn_are_ignored():
    tt.mark("ia")
    tt.voice_started()
    tt.finish()
    assert tt.summary() == {"turnos": 0}


def test_handle_turn_measures_a_real_skill_turn(real_skills, monkeypatch, caplog):
    from core import speech, turns

    async def no_voice(*a, **k):
        return True

    monkeypatch.setattr(speech, "speak", no_voice)
    monkeypatch.setattr(tt, "VOICE_WAIT_S", 0.01)

    async def scenario():
        await turns.handle_turn("o que eu ja guardei", routine=False)
        await asyncio.sleep(0.05)

    with caplog.at_level(logging.INFO, logger="jarvis.latencia"):
        asyncio.run(scenario())
    lines = [r.getMessage() for r in caplog.records if r.name == "jarvis.latencia"]
    assert lines and "caminho=skill" in lines[0]
