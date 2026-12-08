"""V9.6.2: palavra de ativação — o microfone só "acorda" quando o senhor chama "Jarvis".

Quem escuta é o ouvido offline (`scripts/voice_listener.py`), 100% local com o Vosk: no modo "palavra" ele roda só
uma gramática minúscula ("jarvis", "ei jarvis", "jarvis tá aí"...), que gasta pouca CPU, não manda áudio para lugar
nenhum e não grava nada. Este módulo é o lado do backend:

- `mode()`: o modo do microfone — "botao" (só no 🎙), "palavra" (só quando chamar "Jarvis") ou "sempre";
- `state()`: o que o ouvido consulta a cada 2 s (modo, sensibilidade, pausa em reunião/jogo/gravação, som tocando);
- `on_wake()`: ouviu só "Jarvis" (ou "Jarvis, tá aí?"): responde curto e mostra no orbe/ilha que está ouvindo;
- a oferta do rosto: com a central bloqueada, pedido pessoal vindo da voz ouve "Preciso que o senhor desbloqueie
  primeiro. Quer que eu confira seu rosto?" e, no "sim", a verificação facial roda e o pedido é executado.

Por que "palavra" é o novo padrão: é o que o senhor pediu ("ligar o microfone só quando eu falar Jarvis"), responde
antes de desbloquear e não abre a escuta completa (o reconhecimento pesado só roda depois da palavra). O "sempre" do
navegador e das palmas continua desligado nesse modo (eles seguem `mic_push_to_talk`).
"""
from __future__ import annotations

import asyncio
import contextvars
import logging
import os
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Optional

from modules import prefs

log = logging.getLogger("jarvis.palavra")

MODES = ("botao", "palavra", "sempre")
DEFAULT_MODE = "palavra"
SENSITIVITY = {"baixa": 0.85, "media": 0.7, "alta": 0.55}  # confiança mínima do Vosk na palavra "Jarvis"
MEDIA_EXTRA_CONF = 0.1  # com música ou vídeo tocando, exige mais certeza (a voz da caixa não aciona à toa)
SILENCE_S = 8.0  # sem ninguém falar depois do "Jarvis", o microfone fecha sozinho
GREETINGS = ("Às ordens, senhor.", "Estou aqui, senhor.", "Pois não, senhor?", "Sim, senhor?")
TEST_SECONDS = 12.0
FACE_OFFER_TTL_S = 60.0

LOCKED_PERSONAL_REPLY = "Preciso que o senhor desbloqueie primeiro. Quer que eu confira seu rosto?"
FACE_LOOK_REPLY = "Olhe para a câmera, senhor."
FACE_DECLINED_REPLY = "Tudo bem, senhor. Fico aguardando."

# Quem fez o pedido: "ouvido" = a voz do ouvido offline (sem tela de bloqueio para escanear sozinha).
ORIGIN: contextvars.ContextVar[str] = contextvars.ContextVar("palavra_origin", default="")

_last_greeting = ""
_test: dict[str, Any] = {"until": 0.0, "heard": False, "conf": None, "text": ""}
_face_offer: dict[str, Any] = {"message": None, "expires": 0.0}
_pause_cache: dict[str, Any] = {"at": 0.0, "value": (None, False)}
PAUSE_CACHE_S = 4.0


# ------------------------------------------------------------------ modo e preferências
def mode(data: Optional[dict] = None) -> str:
    """O modo do microfone. Sem escolha salva, segue o antigo `mic_push_to_talk`: quem tinha "sempre" continua com
    "sempre" (o navegador já ouvia; dois ouvidos juntos responderiam duas vezes) e o resto ganha a palavra "Jarvis"."""
    data = data if data is not None else prefs.get_all()
    chosen = data.get("mic_mode")
    if chosen in MODES:
        return chosen
    return "sempre" if data.get("mic_push_to_talk") is False else DEFAULT_MODE


def sync_patch(patch: dict) -> dict:
    """Mantém `mic_mode` e o antigo `mic_push_to_talk` (lido pela central, palmas e ouvido) combinando."""
    if patch.get("mic_mode") in MODES:
        patch["mic_push_to_talk"] = patch["mic_mode"] != "sempre"
    elif "mic_mode" not in patch and isinstance(patch.get("mic_push_to_talk"), bool):
        patch["mic_mode"] = "botao" if patch["mic_push_to_talk"] else "sempre"
    return patch


def validate(patch: dict) -> Optional[str]:
    if "mic_mode" in patch and patch["mic_mode"] not in (*MODES, ""):  # "" = nunca escolheu (vem no exportado)
        return "mic_mode inválido. Use 'botao', 'palavra' ou 'sempre'."
    if "wake_sensitivity" in patch and patch["wake_sensitivity"] not in SENSITIVITY:
        return "wake_sensitivity inválido. Use 'baixa', 'media' ou 'alta'."
    for key in ("wake_pause_meeting", "wake_pause_game", "wake_pause_recording"):
        if key in patch and not isinstance(patch[key], bool):
            return f"{key} deve ser um booleano."
    return None


def min_conf(sensitivity: str, media: bool = False) -> float:
    base = SENSITIVITY.get(sensitivity, SENSITIVITY["media"])
    return round(min(0.95, base + (MEDIA_EXTRA_CONF if media else 0.0)), 2)


# ------------------------------------------------------------------ pausa: reunião, jogo e gravação
MEETING_EXES = {"teams.exe", "ms-teams.exe", "zoom.exe", "webex.exe", "ciscocollabhost.exe", "skype.exe",
                "slack.exe"}
RECORDING_EXES = {"obs64.exe", "obs32.exe", "obs.exe", "bdcam.exe", "streamlabs obs.exe", "camtasia.exe"}
NOT_GAMES = {"explorer.exe", "chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "brave.exe", "vlc.exe",
             "jarvis.exe", "python.exe", "pythonw.exe", "applicationframehost.exe", "powerpnt.exe"}


def _foreground_exe() -> str:
    try:
        from skills.tempo_de_tela import foreground_exe

        return (foreground_exe() or "").lower()
    except Exception:  # noqa: BLE001 - sem saber o programa da frente: não pausa
        log.debug("Programa em primeiro plano indisponível", exc_info=True)
        return ""


def _notification_state() -> int:
    """Estado do Windows para avisos (3 = jogo em tela cheia D3D; 2 = app em tela cheia). 0 fora do Windows."""
    if os.name != "nt":
        return 0
    try:
        import ctypes

        value = ctypes.c_int(0)
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(value)) == 0:
            return int(value.value)
    except Exception:  # noqa: BLE001
        log.debug("SHQueryUserNotificationState falhou", exc_info=True)
    return 0


def _running(names: set[str]) -> bool:
    try:
        import psutil

        return any((p.info.get("name") or "").lower() in names for p in psutil.process_iter(["name"]))
    except Exception:  # noqa: BLE001
        log.debug("Lista de processos indisponível", exc_info=True)
        return False


def _in_meeting() -> bool:
    try:
        from skills import context_autopilot

        if (context_autopilot.load_state().get("meeting") or {}).get("active"):
            return True
    except Exception:  # noqa: BLE001
        log.debug("Estado do modo reunião indisponível", exc_info=True)
    return _foreground_exe() in MEETING_EXES


def _in_game() -> bool:
    st = _notification_state()
    if st == 3:
        return True
    return st == 2 and _foreground_exe() not in NOT_GAMES


def _recording() -> bool:
    try:
        from skills import modo_gravar

        if modo_gravar.recording():
            return True
    except Exception:  # noqa: BLE001
        log.debug("Estado do modo gravar indisponível", exc_info=True)
    return _running(RECORDING_EXES)


# V9.6.2: o medidor de som (COM, via pycaw) roda numa thread SÓ DELE, com o COM iniciado nela, e o objeto do
# medidor nunca sai dela. Antes cada consulta do ouvido (a cada poucos segundos) criava os objetos COM numa thread
# qualquer do asyncio, sem CoInitialize, e eles eram soltos depois por outra thread: o backend caía com violação de
# acesso no _ctypes.pyd uns 1 a 2 minutos depois de ligar (08/12, guardião religou 3 vezes e desistiu).
_meter_pool: Optional[ThreadPoolExecutor] = None
_meter_lock = threading.Lock()
_meter: Any = None
METER_TIMEOUT_S = 2.0


def _meter_init() -> None:
    try:
        import comtypes

        comtypes.CoInitialize()
    except Exception:  # noqa: BLE001
        log.debug("COM indisponível para o medidor de som", exc_info=True)


def _peak() -> float:
    """Roda só na thread do medidor."""
    global _meter
    if _meter is None:
        from ctypes import POINTER, cast

        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioMeterInformation

        speakers = AudioUtilities.GetSpeakers()
        device = getattr(speakers, "_dev", speakers)
        raw = device.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None)
        _meter = cast(raw, POINTER(IAudioMeterInformation))
    try:
        return float(_meter.GetPeakValue())
    except Exception:
        _meter = None  # o aparelho de som mudou: pega o novo na próxima vez
        raise


def _media_playing() -> bool:
    """Sai som da caixa agora (música, vídeo)? Usa o medidor de pico do Windows (pycaw); fora dele, não."""
    global _meter_pool
    if os.name != "nt":
        return False
    with _meter_lock:
        if _meter_pool is None:
            _meter_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="medidor-som",
                                             initializer=_meter_init)
        pool = _meter_pool
    try:
        return pool.submit(_peak).result(timeout=METER_TIMEOUT_S) > 0.02
    except Exception:  # noqa: BLE001 - sem medidor, trata como silêncio
        log.debug("Medidor de som indisponível", exc_info=True)
        return False


def pause_check(data: dict) -> tuple[Optional[str], bool]:
    """(motivo da pausa ou None, som tocando). Roda numa thread: lê processos e o Windows."""
    reason = None
    if data.get("wake_pause_meeting") and _in_meeting():
        reason = "reuniao"
    elif data.get("wake_pause_game") and _in_game():
        reason = "jogo"
    elif data.get("wake_pause_recording") and _recording():
        reason = "gravacao"
    # V9.6.2: o som só importa para a palavra "Jarvis"; nos outros modos o medidor nem é consultado.
    return reason, (mode(data) == "palavra" or test_active()) and _media_playing()


async def state() -> dict:
    """O que o ouvido offline consulta (nada pessoal: vale com a central bloqueada)."""
    data = prefs.get_all()
    now = time.monotonic()
    if now - _pause_cache["at"] >= PAUSE_CACHE_S:
        _pause_cache["at"] = now
        try:
            _pause_cache["value"] = await asyncio.wait_for(asyncio.to_thread(pause_check, data), timeout=3)
        except Exception:  # noqa: BLE001 - na dúvida, não pausa
            log.warning("Não consegui conferir reunião/jogo/gravação", exc_info=True)
            _pause_cache["value"] = (None, False)
    reason, media = _pause_cache["value"]
    testing = test_active()
    current = mode(data)
    sensitivity = data.get("wake_sensitivity") if data.get("wake_sensitivity") in SENSITIVITY else "media"
    return {
        "mode": "palavra" if testing and current == "botao" else current,
        "saved_mode": current,
        "sensitivity": sensitivity,
        "min_conf": min_conf(sensitivity, media),
        "media": media,
        "paused": bool(reason) and not testing,
        "reason": reason or "",
        "silence_s": SILENCE_S,
        "test": testing,
    }


# ------------------------------------------------------------------ "Jarvis" ouvido
def pick_greeting() -> str:
    global _last_greeting
    options = [g for g in GREETINGS if g != _last_greeting] or list(GREETINGS)
    _last_greeting = random.choice(options)
    return _last_greeting


async def on_wake(heard: str = "", conf: Optional[float] = None, test: bool = False) -> dict:
    """Ouviu "Jarvis" sem pedido: responde na hora e mostra que está ouvindo (orbe, ilha e bloqueio)."""
    from core import runtime, session, speech

    if test or test_active():
        _test.update(heard=True, conf=conf, text=(heard or "")[:80])
        _test["until"] = 0.0
        reply = "Ouvi o senhor perfeitamente."
        await runtime.manager.broadcast({"type": "wake_test", "ok": True, "conf": conf})
        runtime.track(speech.speak(reply, release_busy=False))
        return {"status": "ok", "speech": reply, "test": True}
    reply = pick_greeting()
    await runtime.manager.broadcast({"type": "wake_word", "phase": "listening", "silence_s": SILENCE_S})
    if session.busy and not speech.only_speaking():
        # pensando em outro pedido: não corta nada, só mostra que ouviu
        return {"status": "busy", "speech": ""}

    async def greet() -> None:
        await speech.speak(reply, release_busy=False, idle_after=False)
        await runtime.manager.broadcast({"type": "state", "state": "listening"})

    runtime.track(greet())
    return {"status": "ok", "speech": reply}


async def on_end(reason: str = "silencio") -> dict:
    """O microfone do pedido fechou (8 s de silêncio): a tela volta para "em espera"."""
    from core import runtime, session

    await runtime.manager.broadcast({"type": "wake_word", "phase": "end", "reason": reason[:20]})
    if not session.busy:
        await runtime.manager.broadcast({"type": "state", "state": "idle"})
    return {"status": "ok"}


def start_test(now: Optional[float] = None) -> dict:
    _test.update(until=(now or time.monotonic()) + TEST_SECONDS, heard=False, conf=None, text="")
    return test_status()


def test_active(now: Optional[float] = None) -> bool:
    return (now or time.monotonic()) < float(_test["until"])


def test_status() -> dict:
    return {"active": test_active(), "heard": bool(_test["heard"]), "conf": _test["conf"], "text": _test["text"]}


# ------------------------------------------------------------------ bloqueio: a oferta do rosto
def from_voice() -> bool:
    return ORIGIN.get() == "ouvido"


def offer_face(message: str, now: Optional[float] = None) -> None:
    _face_offer.update(message=message, expires=(now or time.monotonic()) + FACE_OFFER_TTL_S)


def face_pending(now: Optional[float] = None) -> Optional[str]:
    if _face_offer["message"] is not None and (now or time.monotonic()) > _face_offer["expires"]:
        _face_offer.update(message=None, expires=0.0)
    return _face_offer["message"]


def clear_face_offer() -> None:
    _face_offer.update(message=None, expires=0.0)


_YES = re.compile(r"^(?:sim|pode|pode sim|claro|confere|confira|pode conferir|isso|ok|por favor|sim por favor|"
                  r"quero|com certeza|manda ver)$")
_NO = re.compile(r"^(?:nao|agora nao|deixa|deixa pra la|nao precisa|cancela|negativo|nao obrigado)$")


def face_answer(norm: str) -> Optional[str]:
    """"sim" / "não" para a oferta do rosto (None = a frase não responde a ela)."""
    if face_pending() is None:
        return None
    norm = re.sub(r"^(?:jarvis\s+)", "", (norm or "").strip())
    if _YES.match(norm):
        return "sim"
    if _NO.match(norm):
        return "nao"
    return None


async def _verify() -> dict:
    """A verificação facial de sempre (/api/auth/verify), chamada por dentro."""
    from routes.access import VerifyRequest, auth_verify

    return await auth_verify(VerifyRequest(trigger="wake"))


def _verify_error_reply(exc: Exception) -> str:
    code = getattr(exc, "status_code", 0)
    if code == 403:
        return "A tecla de acesso está ligada, senhor. Aperte a tecla na tela de bloqueio e olhe para a câmera."
    if code == 404:
        return "Ainda não tenho a foto do seu rosto, senhor. Desbloqueie pelo PIN na tela."
    if code in (409, 429):
        return "A câmera está ocupada agora, senhor. Tente de novo em instantes."
    return "Não consegui conferir seu rosto agora, senhor. Tente pela tela de bloqueio."


async def check_face_and_resume(message: Optional[str]) -> bool:
    """Confere o rosto e, liberando, executa o pedido que estava esperando. Devolve se liberou."""
    from core import runtime, session, speech, turns

    try:
        result = await _verify()
    except Exception as exc:  # noqa: BLE001
        if getattr(exc, "status_code", 0) in (0, 500):
            log.exception("Falha na verificação facial pedida por voz")
        else:
            log.info("Verificação facial por voz recusada: %s", getattr(exc, "detail", exc))
        reply = _verify_error_reply(exc)
        await runtime.manager.broadcast({"type": "sentinel_reply", "text": reply, "question": message or "",
                                         "card": None, "requires_unlock": False})
        await speech.speak(reply)
        return False
    if not result.get("verified") or not message:
        return bool(result.get("verified"))
    # a saudação do desbloqueio termina antes do pedido (sem ela ser cortada no meio)
    for _ in range(80):
        if not session.busy:
            break
        await asyncio.sleep(0.25)
    try:
        await turns.handle_turn(message, routine=False)
    except Exception:  # noqa: BLE001
        log.exception("Falha ao executar o pedido depois do rosto")
        await speech.speak("Liberei a central, senhor, mas não consegui concluir o pedido. Pode repetir?")
    return True


async def restricted_reply(message: str, norm: str) -> Optional[dict]:
    """Central bloqueada: a frase responde à oferta do rosto? Devolve a resposta do turno ou None."""
    from core import runtime, speech

    answer = face_answer(norm)
    if answer is None:
        return None
    pending = face_pending()
    clear_face_offer()
    if answer == "nao":
        reply = FACE_DECLINED_REPLY
        runtime.track(speech.speak(reply))
    else:
        reply = FACE_LOOK_REPLY

        async def look_then_verify() -> None:
            await speech.speak(reply)
            await check_face_and_resume(pending)

        runtime.track(look_then_verify())
    await runtime.manager.broadcast({"type": "sentinel_reply", "text": reply, "question": message, "card": None,
                                     "requires_unlock": False})
    return {"status": "ok", "response": reply, "cards": [], "source": "sentinel", "public": True,
            "requires_unlock": False, "action": "face_offer_" + answer, "card": None}


def adapt_locked_result(message: str, result: dict) -> dict:
    """Pedido da VOZ com a central bloqueada: em vez de "vou ativar a câmera" (a tela de bloqueio pode nem estar
    aberta), pergunta antes. "Jarvis, desbloqueia" já escaneia direto. Pedido público não muda."""
    if not from_voice() or not result.get("requires_unlock"):
        return result
    if result.get("action") == "unlock_only":
        return {**result, "requires_unlock": False, "action": "face_now"}
    offer_face(message)
    return {**result, "reply": LOCKED_PERSONAL_REPLY, "requires_unlock": False, "action": "face_offer"}
