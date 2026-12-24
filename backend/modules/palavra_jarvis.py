"""V9.6.2: palavra de ativação — o microfone só "acorda" quando o senhor chama "Jarvis".

Quem escuta é o ouvido offline (`scripts/voice_listener.py`), 100% local com o Vosk: no modo "palavra" ele roda só
uma gramática minúscula ("jarvis", "ei jarvis", "jarvis tá aí"...), que gasta pouca CPU, não manda áudio para lugar
nenhum e não grava nada. Este módulo é o lado do backend:

- `mode()`: o modo do microfone: "botao" (fechado; abre só no 🎙) ou "palavra" (espera o nome). V9.6.3: saiu o "sempre", que
  transcrevia tudo antes do chamado e, pelo navegador, mandava o áudio para fora do PC;
- `state()`: o que o ouvido consulta a cada 2 s (modo, sensibilidade, pausa em reunião/jogo/gravação, som tocando);
- `on_wake()`: ouviu só "Jarvis" (ou "Jarvis, tá aí?"): responde curto e mostra no orbe/ilha que está ouvindo;
- a oferta do rosto: com a central bloqueada, pedido pessoal vindo da voz ouve "Preciso que o senhor desbloqueie
  primeiro. Quer que eu confira seu rosto?" e, no "sim", a verificação facial roda e o pedido é executado.

Por que "palavra" é o novo padrão: é o que o senhor pediu ("ligar o microfone só quando eu falar Jarvis"), responde
antes de desbloquear e não abre a escuta completa (o reconhecimento pesado só roda depois da palavra). O "sempre" do
navegador saiu na V9.6.3: no PC só o ouvido abre o microfone.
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

from config import settings
from modules import diario_saude, prefs

log = logging.getLogger("jarvis.palavra")

MODES = ("botao", "palavra")
DEFAULT_MODE = "botao"  # V9.6.3: começa fechado (o senhor escolheu); a espera liga por botão ou pedido
SENSITIVITY = {"baixa": 0.85, "media": 0.7, "alta": 0.55}  # confiança mínima do Vosk na palavra "Jarvis"
# Com música ou vídeo na CAIXA, exige mais certeza (a voz da caixa não aciona à toa). V9.6.2: 0,1 -> 0,2. O detector
# novo do ouvido acha mais "Jarvis" no meio do som; medido com fala contínua na caixa, 0,8 dava 23 alarmes falsos em
# 6 min (antes 17) e 0,9 volta a 19, com as mesmas chamadas reconhecidas de antes. Música no fone não conta.
MEDIA_EXTRA_CONF = 0.2
SILENCE_S = 8.0  # sem ninguém falar depois do "Jarvis", o microfone fecha sozinho
GREETINGS = ("Às ordens, senhor.", "Estou aqui, senhor.", "Pois não, senhor?", "Sim, senhor?")
FACE_OFFER_TTL_S = 60.0

FAMILY_PERSONAL_REPLY = "Isso é pessoal, e pela voz não sei quem fala. Quer que eu confira seu rosto?"  # V9.6.3
LOCKED_PERSONAL_REPLY = "Preciso que o senhor desbloqueie primeiro. Quer que eu confira seu rosto?"
FACE_LOOK_REPLY = "Olhe para a câmera, senhor."
FACE_DECLINED_REPLY = "Tudo bem, senhor. Fico aguardando."

# Quem fez o pedido: "ouvido" = a voz do ouvido offline (sem tela de bloqueio para escanear sozinha).
ORIGIN: contextvars.ContextVar[str] = contextvars.ContextVar("palavra_origin", default="")

# V9.6.3: como o pedido foi ouvido: {"nome": disse "Jarvis" na mesma frase, "conf": certeza, "som": saía som da caixa}.
VOZ: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar("palavra_voz", default=None)

_last_greeting = ""
_test: dict[str, Any] = {"pedido": 0.0, "desde": None, "resultados": []}
_face_offer: dict[str, Any] = {"message": None, "expires": 0.0}
_pause_cache: dict[str, Any] = {"at": 0.0, "value": (None, False)}
PAUSE_CACHE_S = 4.0


# ------------------------------------------------------------------ modo e preferências
def mode(data: Optional[dict] = None) -> str:
    """O modo do microfone. Sem escolha salva: fechado. Quem tinha "sempre" fica com a espera pelo nome (V9.6.3)."""
    data = data if data is not None else prefs.get_all()
    chosen = data.get("mic_mode")
    if chosen in MODES:
        return chosen
    return "palavra" if chosen == "sempre" else DEFAULT_MODE


def sync_patch(patch: dict) -> dict:
    """Uma escolha antiga ("sempre", ou `mic_push_to_talk` desligado) vira a espera pelo nome. O `mic_push_to_talk` fica
    sempre ligado: nada no navegador ouve sozinho."""
    if patch.get("mic_mode") == "sempre":
        patch["mic_mode"] = "palavra"
    if patch.get("mic_mode") in MODES:
        patch["mic_push_to_talk"] = True
        if patch["mic_mode"] == "palavra":
            patch["voice_listener_enabled"] = True  # o interruptor antigo saiu da tela: desligado, a espera nunca abriria
    elif "mic_mode" not in patch and isinstance(patch.get("mic_push_to_talk"), bool):
        patch["mic_mode"] = "botao" if patch["mic_push_to_talk"] else "palavra"
        patch["mic_push_to_talk"] = True
    return patch


def validate(patch: dict) -> Optional[str]:
    if "mic_mode" in patch and patch["mic_mode"] not in (*MODES, "", "sempre"):  # "" = nunca escolheu; "sempre" = arquivo antigo (vira "palavra")
        return "mic_mode inválido. Use 'botao' ou 'palavra'."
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
_WINDOWS = os.name == "nt"  # os testes trocam (fora do Windows não há medidor nem volume por programa)


def _meter_init() -> None:
    try:
        import comtypes

        comtypes.CoInitialize()
    except Exception:  # noqa: BLE001
        log.debug("COM indisponível para o medidor de som", exc_info=True)


_output_name = ""  # nome da saída de som do medidor ("Fones de ouvido (KA-8193 H)")

# V9.6.2 (música): saída que vai para o ouvido do senhor (fone com ou sem fio). A música no fone quase não chega ao
# microfone, então não é motivo para exigir mais certeza do "Jarvis". Em 08/12 o som saía pelo fone Bluetooth e o
# ouvido mesmo assim subia o mínimo de 0,7 para 0,8 ("tem música"): a chamada do senhor era recusada à toa.
_HEADPHONES = re.compile(r"fone|headphone|headset|earphone|earbud|auricular|airpods|\bbuds\b|hands-?free|bluetooth",
                         re.IGNORECASE)


def is_headphones(name: str) -> bool:
    return bool(_HEADPHONES.search(name or ""))


def _peak() -> float:
    """Roda só na thread do medidor."""
    global _meter, _output_name
    if _meter is None:
        from ctypes import POINTER, cast

        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioMeterInformation

        speakers = AudioUtilities.GetSpeakers()
        device = getattr(speakers, "_dev", speakers)
        raw = device.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None)
        _meter = cast(raw, POINTER(IAudioMeterInformation))
        _output_name = str(getattr(speakers, "FriendlyName", "") or "")
    try:
        return float(_meter.GetPeakValue())
    except Exception:
        _meter = None  # o aparelho de som mudou: pega o novo na próxima vez
        raise


def _read_output_name() -> str:
    """Roda só na thread do medidor (COM já iniciado)."""
    from pycaw.pycaw import AudioUtilities

    return str(getattr(AudioUtilities.GetSpeakers(), "FriendlyName", "") or "")


def current_output_name() -> str:
    """V9.6.2 (rotina por contexto): nome da saída de som padrão agora ("Fones de ouvido (KA-8193 H)"). "" fora do
    Windows ou se o Windows não responder no prazo."""
    if not _WINDOWS:
        return ""
    try:
        return _meter_thread().submit(_read_output_name).result(timeout=METER_TIMEOUT_S)
    except Exception:  # noqa: BLE001 - sem leitura, ninguém dispara nada
        log.debug("Não consegui ler a saída de som", exc_info=True)
        return ""


def _meter_thread() -> ThreadPoolExecutor:
    global _meter_pool
    with _meter_lock:
        if _meter_pool is None:
            _meter_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="medidor-som",
                                             initializer=_meter_init)
        return _meter_pool


def _media_playing() -> bool:
    """Sai som da CAIXA agora (música, vídeo), a ponto de o microfone ouvir? Usa o medidor de pico do Windows
    (pycaw); som no fone não conta. Fora do Windows, não."""
    if not _WINDOWS:
        return False
    try:
        playing = _meter_thread().submit(_peak).result(timeout=METER_TIMEOUT_S) > 0.02
    except Exception:  # noqa: BLE001 - sem medidor, trata como silêncio
        log.debug("Medidor de som indisponível", exc_info=True)
        return False
    return playing and not is_headphones(_output_name)


# ------------------------------------------------------------------ V9.6.2: abaixa a música enquanto ouve o pedido
# Como a Alexa: ouviu "Jarvis" com música tocando, a música baixa para DUCK_FACTOR do volume (só os programas que
# estão tocando; a voz do JARVIS, que sai deste processo, não) e volta quando o pedido termina. O volume de cada
# programa fica salvo no Windows, então o original vai para data/ antes de baixar: se o backend cair no meio, ele
# devolve ao voltar (restore_after_crash, chamado pela consulta do ouvido). Sem pycaw ou fora do Windows, nada muda.
DUCK_FACTOR = 0.2
DUCK_MAX_S = 90.0  # rede de segurança: nada fica baixo mais que isso
DUCK_REPLY_MAX_S = 60.0  # pedido feito: espera a resposta terminar (no máximo isso) para devolver o volume
_DUCK_PATH = settings.DATA_DIR / "volume_antes_do_jarvis.json"
_duck: dict[str, Any] = {"active": False, "since": 0.0, "checked": False, "saved": {}}


def _sessions() -> list:
    """Sessões de som do Windows (só na thread do medidor)."""
    from pycaw.pycaw import AudioUtilities

    return list(AudioUtilities.GetAllSessions())


def _session_key(sess) -> str:
    return str(getattr(sess, "InstanceIdentifier", "") or getattr(sess, "Identifier", "") or "")


def _duck_now(factor: float = DUCK_FACTOR) -> dict[str, float]:
    """Baixa os programas que estão tocando. Devolve {sessão: volume original}. Roda na thread do medidor."""
    own = os.getpid()
    saved: dict[str, float] = {}
    for sess in _sessions():
        try:
            if not sess.ProcessId or sess.ProcessId == own or sess.State != 1:  # 1 = tocando agora
                continue
            vol = sess.SimpleAudioVolume
            before = float(vol.GetMasterVolume())
            key = _session_key(sess)
            if not key or before <= 0.01:
                continue
            vol.SetMasterVolume(round(before * factor, 3), None)
            saved[key] = before
        except Exception:  # noqa: BLE001 - um programa que fechou no meio não impede os outros
            log.debug("Não consegui baixar o volume de uma sessão", exc_info=True)
    return saved


def _restore_now(saved: dict[str, float], factor: float = DUCK_FACTOR) -> int:
    """Devolve o volume de cada programa baixado (se o senhor não mexeu nele no meio). Thread do medidor."""
    back = 0
    for sess in _sessions():
        try:
            before = saved.get(_session_key(sess))
            if before is None:
                continue
            vol = sess.SimpleAudioVolume
            now = float(vol.GetMasterVolume())
            if abs(now - before * factor) <= 0.03:  # ainda do jeito que o JARVIS deixou
                vol.SetMasterVolume(before, None)
                back += 1
        except Exception:  # noqa: BLE001
            log.debug("Não consegui devolver o volume de uma sessão", exc_info=True)
    return back


def reset_for_tests() -> None:
    _duck.update(active=False, since=0.0, checked=False, saved={})
    _test.update(pedido=0.0, desde=None, resultados=[])


async def _on_meter(fn, *args):
    return await asyncio.wait_for(asyncio.wrap_future(_meter_thread().submit(fn, *args)), timeout=METER_TIMEOUT_S + 1)


async def duck() -> bool:
    """Baixa a música (se houver). Devolve se baixou algo."""
    from core import safe_io

    if not _WINDOWS or _duck["active"]:
        return False
    try:
        saved = await _on_meter(_duck_now)
    except Exception:  # noqa: BLE001 - sem baixar, o pedido ainda é ouvido (só com mais ruído)
        log.warning("Não consegui baixar a música para ouvir o pedido", exc_info=True)
        return False
    if not saved:
        return False
    _duck.update(active=True, since=time.monotonic(), saved=saved)
    await asyncio.to_thread(safe_io.write_json, _DUCK_PATH, {"factor": DUCK_FACTOR, "sessions": saved})
    log.info("Música baixada para ouvir o pedido (%d programa(s)).", len(saved))
    return True


async def unduck(reason: str = "") -> bool:
    """Devolve o volume da música baixada por `duck()`."""
    from core import safe_io

    if not _duck["active"]:
        return False
    saved = _duck.get("saved") or {}
    _duck.update(active=False, since=0.0, saved={})
    try:
        await _on_meter(_restore_now, saved)
    except Exception:  # noqa: BLE001
        log.warning("Não consegui devolver o volume da música", exc_info=True)
        return False
    await asyncio.to_thread(safe_io.write_json, _DUCK_PATH, {})
    log.info("Volume da música devolvido (%s).", reason or "fim")
    return True


async def restore_after_crash() -> None:
    """Uma vez por processo: se o backend caiu com a música baixa, devolve o volume salvo em data/."""
    from core import safe_io

    if _duck["checked"]:
        return
    _duck["checked"] = True
    try:
        data = await asyncio.to_thread(safe_io.read_json, _DUCK_PATH)
    except FileNotFoundError:
        return
    except Exception:  # noqa: BLE001 - arquivo estragado: o safe_io já guardou a cópia
        log.warning("Não consegui ler o volume salvo da música", exc_info=True)
        return
    saved = data.get("sessions") if isinstance(data, dict) else None
    if not saved or not _WINDOWS:
        return
    try:
        await _on_meter(_restore_now, saved, float(data.get("factor") or DUCK_FACTOR))
        await asyncio.to_thread(safe_io.write_json, _DUCK_PATH, {})
        log.info("Volume da música devolvido depois de o JARVIS religar.")
    except Exception:  # noqa: BLE001
        log.warning("Não consegui devolver o volume salvo", exc_info=True)


async def _unduck_after_reply() -> None:
    """Pedido feito: a música volta quando o JARVIS terminar de responder."""
    from core import session, speech

    deadline = time.monotonic() + DUCK_REPLY_MAX_S
    await asyncio.sleep(1.0)  # o pedido chega pelo /api/chat logo depois deste aviso
    while time.monotonic() < deadline and (session.busy or speech.only_speaking()):
        await asyncio.sleep(0.5)
    await unduck("pedido respondido")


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
    await restore_after_crash()
    if _duck["active"] and time.monotonic() - float(_duck["since"]) > DUCK_MAX_S:
        await unduck("prazo")  # rede de segurança: o aviso de fim não chegou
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
        "mode": "palavra" if testing else current,
        "saved_mode": current,
        "sensitivity": sensitivity,
        "min_conf": min_conf(sensitivity, media),
        "base_conf": min_conf(sensitivity),  # V9.6.2: sem música; vale para o "Jarvis" repetido em até 5 s
        "media": media,
        "paused": bool(reason) and not testing,
        "reason": reason or "",
        "silence_s": SILENCE_S,
        "test": testing,
        "discreto": _discreto(),  # V9.6.3: no Modo Gamer o sinal de "ouvi" é só na tela, sem bipe no jogo
    }


# ------------------------------------------------------------------ "Jarvis" ouvido
def pick_greeting() -> str:
    global _last_greeting
    options = [g for g in GREETINGS if g != _last_greeting] or list(GREETINGS)
    _last_greeting = random.choice(options)
    return _last_greeting


def _discreto() -> bool:
    from modules import modo_gamer

    return modo_gamer.ligado()


async def on_wake(presenca: bool = False, conf: Optional[float] = None, cortou: bool = False) -> dict:
    """Ouviu "Jarvis" sem pedido: mostra que está ouvindo (o bipe é do ouvido).

    V9.6.3: não responde mais "Às ordens": a TV dizendo "Jarvis" fazia ele falar para a sala vazia. Só "Jarvis, tá aí?"
    (`presenca`) tem resposta. O que foi dito antes do nome não chega aqui nem é transcrito."""
    from core import runtime, session, speech

    if test_active():
        ouviu_no_teste(conf)
        return {"status": "ok", "speech": "", "test": True}
    # V9.6.2: com música tocando, ela baixa já (o senhor ouve a resposta e o pedido chega limpo ao microfone)
    ducked = await duck() or bool(_duck["active"])  # o ouvido pode já ter baixado (/api/voice/wake/duck)
    await runtime.manager.broadcast({"type": "wake_word", "phase": "listening", "silence_s": SILENCE_S,
                                     "ducked": ducked})
    if cortou:  # V9.6.3: o "Jarvis" cortou a fala: ele só escuta (responder "Às ordens" falaria por cima do senhor)
        await runtime.manager.broadcast({"type": "state", "state": "listening"})
        return {"status": "ok", "speech": ""}
    if session.busy and not speech.only_speaking():
        # pensando em outro pedido: não corta nada, só mostra que ouviu
        return {"status": "busy", "speech": ""}

    if not presenca:
        await runtime.manager.broadcast({"type": "state", "state": "listening"})
        return {"status": "ok", "speech": ""}
    reply = pick_greeting()

    async def greet() -> None:
        await speech.speak(reply, release_busy=False, idle_after=False)
        await runtime.manager.broadcast({"type": "state", "state": "listening"})

    runtime.track(greet())
    return {"status": "ok", "speech": reply}


async def on_end(reason: str = "silencio") -> dict:
    """O microfone do pedido fechou (8 s de silêncio, troca de modo ou pedido entregue): a tela volta para "em
    espera" e a música volta ao volume de antes (com pedido, só depois da resposta)."""
    from core import runtime, session

    await runtime.manager.broadcast({"type": "wake_word", "phase": "end", "reason": reason[:20]})
    if reason == "pedido":  # o pedido está a caminho: a tela segue o turno, e a música volta depois da resposta
        runtime.track(_unduck_after_reply())
        return {"status": "ok"}
    await unduck(reason)
    if not session.busy:
        await runtime.manager.broadcast({"type": "state", "state": "idle"})
    return {"status": "ok"}


# V9.6.3: teste guiado. O nome três vezes e duas frases parecidas; o ouvido só diz "ouvi o nome" e a certeza. Nenhum áudio
# nem texto é guardado, nada é transcrito e nada vira pedido enquanto o teste roda.
ROTEIRO = (("Jarvis", True), ("Jarvis", True), ("Jarvis", True), ("já basta", False), ("jardins", False))
PASSO_S = 5.0
PREPARO_S = 12.0  # o microfone estava fechado: tempo para o ouvido abrir
NIVEIS = ("baixa", "media", "alta")


def start_test(now: Optional[float] = None) -> dict:
    from modules import microfone

    now = now or time.monotonic()
    _test.update(pedido=now, desde=None, resultados=[{"frase": f, "nome": n, "ouvi": False, "conf": None} for f, n in ROTEIRO])
    microfone.reconferir()
    return test_status(now)


def _andar(now: float) -> Optional[int]:
    """O passo de agora (None = preparando ou acabou). O relógio só anda depois de o microfone abrir de verdade."""
    from modules import microfone

    if not _test["pedido"]:
        return None
    if _test["desde"] is None:
        if microfone._vivo(now) and microfone._ouvido["estado"] == "espera":
            _test["desde"] = now
        else:
            return None
    passo = int((now - _test["desde"]) // PASSO_S)
    return passo if passo < len(ROTEIRO) else None


def test_active(now: Optional[float] = None) -> bool:
    now = now or time.monotonic()
    if not _test["pedido"]:
        return False
    if _andar(now) is not None:
        return True
    return _test["desde"] is None and now - _test["pedido"] < PREPARO_S


def ouviu_no_teste(conf: Optional[float], now: Optional[float] = None) -> None:
    passo = _andar(now or time.monotonic())
    if passo is not None:
        _test["resultados"][passo].update(ouvi=True, conf=conf)


def sugerir(resultados: list[dict], atual: str) -> tuple[str, str]:
    """(sensibilidade sugerida, frase curta)."""
    perdeu = sum(1 for r in resultados if r["nome"] and not r["ouvi"])
    enganou = sum(1 for r in resultados if not r["nome"] and r["ouvi"])
    i = NIVEIS.index(atual)
    if perdeu and enganou:
        return atual, "Perdi o nome e também me confundi. Aproxime o microfone e teste de novo."
    if perdeu:
        return (NIVEIS[i + 1], "Perdi o nome. Vale subir a sensibilidade.") if i < 2 else (atual, "Perdi o nome mesmo na sensibilidade alta. Aproxime o microfone.")
    if enganou:
        return (NIVEIS[i - 1], "Uma frase parecida me acionou. Vale baixar a sensibilidade.") if i else (atual, "Uma frase parecida me acionou mesmo na sensibilidade baixa.")
    return atual, "Reconheci o nome e ignorei as frases parecidas. Está bom assim."


def test_status(now: Optional[float] = None) -> dict:
    from modules import microfone

    now = now or time.monotonic()
    ativo, passo = test_active(now), _andar(now)
    base = {"ativo": ativo, "passo": passo, "resultados": [dict(r) for r in _test["resultados"]], "sugestao": "", "texto": "", "erro": ""}
    if ativo or not _test["pedido"]:
        return base
    if _test["desde"] is None:
        s = microfone.situacao("palavra", now)
        return {**base, "erro": f"Não consegui testar: {s['motivo'] or 'o microfone não abriu a tempo'}. {s['acao']}".strip()}
    atual = prefs.get_all().get("wake_sensitivity")
    sugestao, texto = sugerir(_test["resultados"], atual if atual in SENSITIVITY else "media")
    return {**base, "sugestao": sugestao, "texto": texto}


# ------------------------------------------------------------------ bloqueio: a oferta do rosto
def from_voice() -> bool:
    return ORIGIN.get() == "ouvido"


def offer_face(message: str, now: Optional[float] = None) -> None:
    from core import confirm

    confirm.esquecer_guardada()  # V9.6.3: pediu outra coisa: a pergunta anterior perdeu a vez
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


NAO_E_DE_QUEM_PEDIU = ("Não tenho certeza de quem fez esse pedido, então cancelei e não guardei nada. "
                       "Repita dizendo o nome da pessoa, e quem pediu mostra o rosto.")


async def check_face_and_resume(message: Optional[str], pergunta: Optional[dict] = None) -> bool:
    """Confere o rosto e, liberando, executa o pedido que estava esperando. Devolve se liberou.

    V9.6.3: no modo família a liberação vale só para este pedido (modules/access.pedido_com_rosto); com `pergunta`, o
    pedido é o "sim" a uma pergunta feita antes, e só vale para quem a ouviu."""
    from core import speech
    from modules import access

    if not message or access.familia() != "ligada":
        return await _conferir_e_fazer(message)
    try:
        with access.pedido_com_rosto():
            return await _conferir_e_fazer(message, True, pergunta)
    finally:
        await speech.broadcast_access()


async def _conferir_e_fazer(message: Optional[str], na_familia: bool = False, pergunta: Optional[dict] = None) -> bool:
    from core import confirm, runtime, session, speech, turns
    from modules import familia, profiles

    try:
        result = await _verify()
    except Exception as exc:  # noqa: BLE001
        if getattr(exc, "status_code", 0) in (0, 500):
            log.exception("Falha na verificação facial pedida por voz")
        else:
            log.info("Verificação facial por voz recusada: %s", getattr(exc, "detail", exc))
        reply = _verify_error_reply(exc)
        await runtime.manager.broadcast({"type": "sentinel_reply", "text": reply, "question": diario_saude.para_registro(message or ""),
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
    if na_familia:
        pid = profiles.active_id()
        if (pergunta and pergunta["pid"] != pid) or (not pergunta and familia.nao_e_de_quem_pediu(message, pid)):
            await runtime.manager.broadcast({"type": "sentinel_reply", "text": NAO_E_DE_QUEM_PEDIU, "question": "", "card": None,
                                             "requires_unlock": False})
            await speech.speak(NAO_E_DE_QUEM_PEDIU)
            return False
        if pergunta:
            confirm.retomar(pergunta)
    try:
        await turns.handle_turn(message, routine=False)
        if na_familia:
            confirm.guardar(pid)
    except Exception:  # noqa: BLE001
        log.exception("Falha ao executar o pedido depois do rosto")
        await speech.speak("Liberei a central, senhor, mas não consegui concluir o pedido. Pode repetir?")
    return True


async def restricted_reply(message: str, norm: str) -> Optional[dict]:
    """Central bloqueada: a frase responde à oferta do rosto? Devolve a resposta do turno ou None."""
    from core import confirm, runtime, speech
    from modules import access

    answer = face_answer(norm)
    pergunta = None
    if answer is None and access.familia() and (pergunta := confirm.guardada()):  # V9.6.3: "sim" à pergunta do último pedido
        dito = re.sub(r"^jarvis\s+", "", (norm or "").strip())
        answer = "sim" if dito in confirm.YES else "nao" if dito in confirm.NO else None
    if answer is None:
        return None
    pending = "sim" if pergunta else face_pending()
    clear_face_offer()
    confirm.esquecer_guardada()
    if answer == "nao":
        reply = "Certo, senhor. Não mexi em nada." if pergunta else FACE_DECLINED_REPLY
        runtime.track(speech.speak(reply))
    else:
        reply = FACE_LOOK_REPLY

        async def look_then_verify() -> None:
            await speech.speak(reply)
            await check_face_and_resume(pending, pergunta)

        runtime.track(look_then_verify())
    await runtime.manager.broadcast({"type": "sentinel_reply", "text": reply, "question": diario_saude.para_registro(message), "card": None,
                                     "requires_unlock": False})
    return {"status": "ok", "response": reply, "cards": [], "source": "sentinel", "public": True,
            "requires_unlock": False, "action": "face_offer_" + answer, "card": None}


def adapt_locked_result(message: str, result: dict) -> dict:
    """Pedido da VOZ com a central bloqueada: em vez de "vou ativar a câmera" (a tela de bloqueio pode nem estar
    aberta), pergunta antes. "Jarvis, desbloqueia" já escaneia direto. Pedido público não muda."""
    from modules import access

    familia = access.familia() == "ligada"  # V9.6.3: no modo família vale também o pedido escrito
    if not (from_voice() or familia) or not result.get("requires_unlock"):
        return result
    if result.get("action") == "unlock_only":
        return {**result, "requires_unlock": False, "action": "face_now"}
    offer_face(message)
    return {**result, "reply": FAMILY_PERSONAL_REPLY if familia else LOCKED_PERSONAL_REPLY, "requires_unlock": False, "action": "face_offer"}
