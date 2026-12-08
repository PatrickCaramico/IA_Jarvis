"""V9.6.2: palavra de ativação "Jarvis" — modo do microfone, resposta na hora, bloqueio e oferta do rosto."""
import asyncio
import sys
from pathlib import Path

import pytest

from core import runtime, session, speech, turns
from core.skills import registry, router
from modules import access, palavra_jarvis, prefs

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import voice_listener as vl  # noqa: E402


@pytest.fixture
def quiet(monkeypatch):
    """Sem voz nem rede: guarda o que seria falado e transmitido; tarefas de fundo rodam na hora."""
    said, sent, tracked = [], [], []

    async def fake_speak(text, release_busy=True, idle_after=True):
        said.append(text)
        if release_busy:
            session.busy = False
        return True

    async def fake_broadcast(event):
        sent.append(event)

    monkeypatch.setattr(speech, "speak", fake_speak)
    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    monkeypatch.setattr(runtime, "track", lambda coro: tracked.append(coro))
    palavra_jarvis.clear_face_offer()
    session.busy = False
    yield {"said": said, "sent": sent, "tracked": tracked}
    palavra_jarvis.clear_face_offer()
    for coro in tracked:
        coro.close() if hasattr(coro, "close") else None


async def _drain(tracked):
    while tracked:
        await tracked.pop(0)


def _locked_turn(text, origin="ouvido"):
    async def go():
        token = palavra_jarvis.ORIGIN.set(origin)
        try:
            return await turns.handle_restricted_turn(text)
        finally:
            palavra_jarvis.ORIGIN.reset(token)
    return go()


# ------------------------------------------------------------------ modo do microfone
def test_mode_default_is_wake_word_and_keeps_old_always():
    assert palavra_jarvis.mode({}) == "palavra"  # o novo padrão
    assert palavra_jarvis.mode({"mic_push_to_talk": True}) == "palavra"
    assert palavra_jarvis.mode({"mic_push_to_talk": False}) == "sempre"  # quem já tinha "sempre" continua
    assert palavra_jarvis.mode({"mic_mode": "botao", "mic_push_to_talk": False}) == "botao"
    assert palavra_jarvis.mode(prefs.get_all()) == "palavra"


def test_prefs_are_public_validated_and_synced():
    public = prefs.public_view(prefs.get_all())
    for key in ("mic_mode", "wake_sensitivity", "wake_pause_meeting", "wake_pause_game", "wake_pause_recording"):
        assert key in public  # o ouvido lê com a central bloqueada (nada pessoal)
    assert prefs.validate_patch({"mic_mode": "talvez"})
    assert prefs.validate_patch({"wake_sensitivity": "maxima"})
    assert prefs.validate_patch({"wake_pause_game": "sim"})
    assert prefs.validate_patch({"mic_mode": "palavra", "wake_sensitivity": "alta"}) is None
    assert palavra_jarvis.sync_patch({"mic_mode": "sempre"}) == {"mic_mode": "sempre", "mic_push_to_talk": False}
    assert palavra_jarvis.sync_patch({"mic_mode": "palavra"})["mic_push_to_talk"] is True
    assert palavra_jarvis.sync_patch({"mic_push_to_talk": True})["mic_mode"] == "botao"
    # arquivo exportado de quem nunca escolheu: continua sem escolha (o padrão decide)
    assert prefs.validate_patch({"mic_mode": ""}) is None
    assert palavra_jarvis.sync_patch({"mic_mode": "", "mic_push_to_talk": True}) == {"mic_mode": "", "mic_push_to_talk": True}


def test_sensitivity_and_media_raise_the_bar():
    assert palavra_jarvis.min_conf("alta") < palavra_jarvis.min_conf("media") < palavra_jarvis.min_conf("baixa")
    assert palavra_jarvis.min_conf("media", media=True) > palavra_jarvis.min_conf("media")
    assert palavra_jarvis.min_conf("baixa", media=True) <= 0.95


def test_state_for_the_ear(monkeypatch):
    monkeypatch.setattr(palavra_jarvis, "pause_check", lambda data: ("reuniao", True))
    palavra_jarvis._pause_cache["at"] = 0.0  # noqa: SLF001
    st = asyncio.run(palavra_jarvis.state())
    assert st["mode"] == "palavra" and st["paused"] and st["reason"] == "reuniao" and st["media"]
    assert st["min_conf"] == palavra_jarvis.min_conf("media", True) and st["silence_s"] == 8.0
    palavra_jarvis._pause_cache["at"] = 0.0  # noqa: SLF001


def test_pause_only_when_the_user_turns_it_on(monkeypatch):
    monkeypatch.setattr(palavra_jarvis, "_in_meeting", lambda: True)
    monkeypatch.setattr(palavra_jarvis, "_in_game", lambda: True)
    monkeypatch.setattr(palavra_jarvis, "_recording", lambda: True)
    monkeypatch.setattr(palavra_jarvis, "_media_playing", lambda: False)
    assert palavra_jarvis.pause_check({}) == (None, False)
    assert palavra_jarvis.pause_check({"wake_pause_game": True})[0] == "jogo"
    assert palavra_jarvis.pause_check({"wake_pause_recording": True})[0] == "gravacao"
    assert palavra_jarvis.pause_check({"wake_pause_meeting": True, "wake_pause_game": True})[0] == "reuniao"


def test_routes_are_public_while_locked():
    for method, path in (("GET", "/api/voice/wake/state"), ("POST", "/api/voice/wake"), ("POST", "/api/voice/wake/end")):
        assert access.is_allowed(method, path, access.LOCKED)
    assert not access.is_allowed("POST", "/api/voice/wake/test", access.LOCKED)  # o teste é das Configurações


# ------------------------------------------------------------------ "Jarvis" ouvido: responde na hora
def test_wake_greets_short_and_varied_and_shows_listening(quiet):
    asyncio.run(palavra_jarvis.on_wake("jarvis ta ai", 0.92))
    asyncio.run(_drain(quiet["tracked"]))
    asyncio.run(palavra_jarvis.on_wake("jarvis", 0.9))
    asyncio.run(_drain(quiet["tracked"]))
    assert len(quiet["said"]) == 2 and quiet["said"][0] != quiet["said"][1]  # não repete a mesma frase
    assert all(s in palavra_jarvis.GREETINGS and len(s.split()) <= 4 for s in quiet["said"])
    assert {"type": "wake_word", "phase": "listening", "silence_s": 8.0, "ducked": False} in quiet["sent"]
    assert {"type": "state", "state": "listening"} in quiet["sent"]  # orbe e ilha: "Ouvindo…"
    asyncio.run(palavra_jarvis.on_end("silencio"))
    assert quiet["sent"][-1] == {"type": "state", "state": "idle"}


def test_wake_while_thinking_does_not_interrupt(quiet, monkeypatch):
    session.busy = True
    monkeypatch.setattr(speech, "only_speaking", lambda: False)
    out = asyncio.run(palavra_jarvis.on_wake("jarvis"))
    assert out["status"] == "busy" and not quiet["tracked"] and not quiet["said"]
    session.busy = False


def test_settings_test_say_jarvis(quiet):
    palavra_jarvis.start_test()
    assert palavra_jarvis.test_status()["active"] and not palavra_jarvis.test_status()["heard"]
    prefs.update(mic_mode="botao")
    palavra_jarvis._pause_cache["at"] = 0.0  # noqa: SLF001
    assert asyncio.run(palavra_jarvis.state())["mode"] == "palavra"  # o ouvido escuta só durante o teste
    out = asyncio.run(palavra_jarvis.on_wake("jarvis", 0.88))
    asyncio.run(_drain(quiet["tracked"]))
    assert out["test"] and quiet["said"] == ["Ouvi o senhor perfeitamente."]
    st = palavra_jarvis.test_status()
    assert st["heard"] and st["conf"] == 0.88 and not st["active"]
    assert asyncio.run(palavra_jarvis.state())["mode"] == "botao"


# ------------------------------------------------------------------ central bloqueada (Sentinela)
def test_locked_public_request_by_voice_runs(quiet, monkeypatch):
    monkeypatch.setattr(access, "effective_state", lambda: access.LOCKED)
    out = asyncio.run(_locked_turn("que horas são"))
    assert out["public"] and not out["requires_unlock"]
    assert palavra_jarvis.face_pending() is None


def test_locked_personal_request_offers_face_and_runs_after_yes(quiet, monkeypatch):
    monkeypatch.setattr(access, "effective_state", lambda: access.LOCKED)
    out = asyncio.run(_locked_turn("quais são minhas tarefas"))
    assert out["response"] == palavra_jarvis.LOCKED_PERSONAL_REPLY
    assert out["requires_unlock"] is False and out["action"] == "face_offer"  # a tela não liga a câmera sozinha
    assert "tarefa" not in out["response"].lower()  # nada pessoal antes do rosto
    assert palavra_jarvis.face_pending() == "quais são minhas tarefas"
    asyncio.run(_drain(quiet["tracked"]))

    ran = []

    async def fake_verify():
        return {"verified": True}

    async def fake_turn(message, routine=False):
        ran.append(message)
        return {"status": "ok"}

    monkeypatch.setattr(palavra_jarvis, "_verify", fake_verify)
    monkeypatch.setattr(turns, "handle_turn", fake_turn)
    out = asyncio.run(_locked_turn("sim"))
    assert out["action"] == "face_offer_sim" and out["response"] == palavra_jarvis.FACE_LOOK_REPLY
    asyncio.run(_drain(quiet["tracked"]))
    assert ran == ["quais são minhas tarefas"]  # liberou: executa o pedido que estava esperando
    assert palavra_jarvis.face_pending() is None


def test_face_not_recognized_never_runs_the_request(quiet, monkeypatch):
    monkeypatch.setattr(access, "effective_state", lambda: access.LOCKED)
    asyncio.run(_locked_turn("lê minha agenda"))
    asyncio.run(_drain(quiet["tracked"]))
    ran = []

    async def stranger():
        return {"verified": False}

    async def fake_turn(message, routine=False):
        ran.append(message)

    monkeypatch.setattr(palavra_jarvis, "_verify", stranger)
    monkeypatch.setattr(turns, "handle_turn", fake_turn)
    asyncio.run(_locked_turn("pode"))
    asyncio.run(_drain(quiet["tracked"]))
    assert ran == []


def test_face_offer_no_and_errors(quiet, monkeypatch):
    monkeypatch.setattr(access, "effective_state", lambda: access.LOCKED)
    asyncio.run(_locked_turn("minhas tarefas"))
    asyncio.run(_drain(quiet["tracked"]))
    out = asyncio.run(_locked_turn("não"))
    asyncio.run(_drain(quiet["tracked"]))
    assert out["response"] == palavra_jarvis.FACE_DECLINED_REPLY and palavra_jarvis.face_pending() is None

    from fastapi import HTTPException

    async def key_on():
        raise HTTPException(status_code=403, detail="tecla")

    monkeypatch.setattr(palavra_jarvis, "_verify", key_on)
    quiet["said"].clear()
    assert asyncio.run(palavra_jarvis.check_face_and_resume("minhas tarefas")) is False
    assert "tecla de acesso" in quiet["said"][-1]  # calma + próximo passo, sem detalhe técnico


def test_face_offer_expires(quiet):
    palavra_jarvis.offer_face("minhas tarefas", now=100.0)
    assert palavra_jarvis.face_pending(now=150.0) == "minhas tarefas"
    assert palavra_jarvis.face_pending(now=161.0) is None
    assert palavra_jarvis.face_answer("sim") is None  # sem oferta, "sim" segue o caminho normal


def test_lock_screen_requests_keep_the_old_flow(quiet, monkeypatch):
    """Pedido feito NA tela de bloqueio (não pelo ouvido): a tela continua escaneando sozinha."""
    monkeypatch.setattr(access, "effective_state", lambda: access.LOCKED)
    out = asyncio.run(_locked_turn("quais são minhas tarefas", origin=""))
    assert out["requires_unlock"] is True and palavra_jarvis.face_pending() is None


def test_unlock_phrase_by_voice_scans_now(quiet, monkeypatch):
    monkeypatch.setattr(access, "effective_state", lambda: access.LOCKED)
    calls = []

    async def fake_check(message):
        calls.append(message)
        return True

    monkeypatch.setattr(palavra_jarvis, "check_face_and_resume", fake_check)
    out = asyncio.run(_locked_turn("desbloqueia"))
    asyncio.run(_drain(quiet["tracked"]))
    assert out["action"] == "face_now" and out["requires_unlock"] is False and calls == [None]


# ------------------------------------------------------------------ "Jarvis, para de ouvir" e o modo por voz
def test_voice_switches_mode(real_skills, monkeypatch):
    sent = []

    async def fake_broadcast(event):
        sent.append(event)

    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    sk, args = registry.match("so me ouca quando eu chamar jarvis", "só me ouça quando eu chamar jarvis")
    assert sk.name == "modo_microfone" and args == {"modo": "palavra"}
    sk, _ = registry.match("jarvis para de ouvir", "Jarvis, para de ouvir")
    assert sk.name == "parar_de_ouvir" and sk.public  # vale com a central bloqueada
    assert registry.match("para de ouvir musica", "para de ouvir música") is None or \
        registry.match("para de ouvir musica", "para de ouvir música")[0].name != "parar_de_ouvir"

    reply = asyncio.run(router.try_fast_path("só me ouça quando eu chamar Jarvis"))
    assert "só respondo quando o senhor chamar Jarvis" in reply.speech
    assert prefs.get_all()["mic_mode"] == "palavra" and prefs.get_all()["mic_push_to_talk"] is True
    reply = asyncio.run(router.try_fast_path("Jarvis, para de ouvir"))
    assert "botão" in reply.speech and palavra_jarvis.mode() == "botao"
    assert sent[-1] == {"type": "prefs_updated", "mic_push_to_talk": True, "mic_mode": "botao"}


def test_stop_listening_works_while_locked(real_skills, monkeypatch):
    async def fake_broadcast(event):
        return None

    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    access.reset_for_tests(access.LOCKED)
    result = asyncio.run(router.try_fast_path("jarvis para de ouvir", public_only=True))
    assert result is not None and palavra_jarvis.mode() == "botao"


# ------------------------------------------------------------------ o ouvido segue o backend
def test_ear_reads_the_wake_state(monkeypatch):
    answers = {"/api/health": {"status": "ok"}, "/api/lock/status": {"devices": 2, "phones": 0},
               "/api/prefs": {"prefs": {"mic_push_to_talk": True, "voice_listener_enabled": True}},
               "/api/voice/wake/state": {"mode": "palavra", "min_conf": 0.8, "silence_s": 8.0, "paused": False}}
    monkeypatch.setattr(vl, "_get", lambda path: answers.get(path))
    gate = vl.Gate()
    gate.poll()
    assert gate.mode == "palavra" and gate.min_conf == 0.8
    assert gate.wake_open is True  # a central aberta no PC não fecha a palavra "Jarvis"
    assert gate.open is False  # (o modo "sempre" antigo continua fechado com a central aberta)
    answers["/api/voice/wake/state"] = {"mode": "palavra", "paused": True}
    gate.at = 0
    gate.poll()
    assert gate.wake_open is False  # reunião/jogo/gravação
    answers["/api/voice/wake/state"] = {"mode": "botao"}
    gate.at = 0
    gate.poll()
    assert gate.mode == "botao" and gate.push_to_talk is True
