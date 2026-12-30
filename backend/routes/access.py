"""Rotas de acesso: verificação facial, PIN, visitante, registro de bloqueio e entrada."""

import logging
import asyncio
import re
import base64
import time
from typing import Any, Optional
from fastapi import HTTPException, Request
from pydantic import BaseModel
from config import settings
from modules import face, prefs, spotify, sports_provider, water
from modules import access, espera_rosto, lock_log, lock_pin, profiles
from modules import tts as tts_module
from fastapi import APIRouter
from core import runtime, session, speech

log = logging.getLogger("jarvis.access")
router = APIRouter()


class VerifyRequest(BaseModel):
    mode: str = "login"  # "login" | "recheck" (reverificação por palma, já logado)
    trigger: str = "button"  # "button" | "clap" | "wake" | "key" (só para o registro de tentativas)
    key: str = ""  # V9.4: com a tecla de acesso ligada, o código da tecla apertada (KeyboardEvent.code)


def _thumbnail(jpeg: bytes, width: int = 200) -> bytes:
    """Miniatura pequena para o registro opcional de tentativas (lock_save_failed_photo)."""
    try:
        import cv2
        import numpy as np

        img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return b""
        h, w = img.shape[:2]
        if w > width:
            img = cv2.resize(img, (width, int(h * width / w)))
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
        return buf.tobytes() if ok else b""
    except Exception:  # noqa: BLE001
        return b""


@router.post("/api/auth/verify")
async def auth_verify(req: Optional[VerifyRequest] = None) -> dict:
    """Olha pela webcam, compara com a foto de perfil e fala a saudação.

    Durante a verificação, envia a câmera ao vivo (face_frame) SOMENTE para conexões locais.
    mode="recheck": reverificação por palma com a central já aberta (fala só uma confirmação curta).
    O contrato de resposta continua: verified, name, message.
    """
    req = req or VerifyRequest()
    mode = req.mode if req.mode in {"login", "recheck"} else "login"
    trigger = req.trigger if req.trigger in {"auto", "button", "clap", "wake", "key"} else "button"
    if not face.has_profile():
        raise HTTPException(status_code=404, detail="Nenhuma foto de perfil cadastrada.")
    # V9.4: com a tecla de acesso ligada, a câmera só começa depois da tecla certa. Antes, espaço, clique, palmas ou
    # "abrir central" bastavam (qualquer um podia começar a verificação). A reverificação por palma não muda.
    from modules import lock_key

    if mode == "login" and lock_key.enabled():
        if lock_key.blocked():
            raise HTTPException(status_code=429, detail="Muitas teclas erradas. Espere 2 minutos ou entre com o PIN.")
        if not lock_key.matches(req.key):
            raise HTTPException(status_code=403, detail="Para entrar, aperte a tecla de acesso e olhe para a câmera.")
    if mode == "login":  # V9.6.3: sem sinal de intenção, ou logo depois de uma falha, a câmera nem liga
        recusa = await asyncio.to_thread(espera_rosto.recusa, trigger)
        if recusa is not None:
            return {"verified": False, "skipped": True, "name": "", "message": recusa, "mode": mode,
                    "retry_in": round(espera_rosto.restante(), 1),  # a tela volta a tentar quando alguém mexer depois disso
                    "failures_since_last": False, "access": access.snapshot(), "profile": profiles.active_id()}

    # V9.3: o vigia da câmera usa a câmera por ~0,5 s a cada olhada: espera um pouco antes de dizer "ocupado"
    for _ in range(12):
        if not session.auth_lock.locked():
            break
        await asyncio.sleep(0.25)
    if session.auth_lock.locked():
        raise HTTPException(
            status_code=409,
            detail="Verificação facial já em andamento. Aguarde um instante.",
        )
    if mode == "recheck" and session.busy:
        raise HTTPException(status_code=409, detail="O JARVIS está ocupado.")

    async with session.auth_lock:
        # Interrompe qualquer reprodução de voz anterior para liberar o processo de autenticação
        tts_module.stop_playback()
        session.busy = True
        await runtime.manager.broadcast({"type": "state", "state": "processing"})
        await runtime.manager.send_local({"type": "face_scan_start", "mode": mode, "trigger": trigger})

        loop = asyncio.get_running_loop()
        pending: dict[str, Any] = {"future": None, "last_jpeg": None}

        def on_frame(frame: dict) -> None:
            """Roda na thread da câmera: entrega o quadro ao loop sem acumular fila."""
            if frame.get("saw_face"):
                pending["last_jpeg"] = frame["jpeg"]
            fut = pending["future"]
            if fut is not None and not fut.done() and frame.get("phase") not in {"verified", "failed"}:
                return  # o quadro anterior ainda está sendo enviado: pula este
            event = {
                "type": "face_frame",
                "jpeg": base64.b64encode(frame["jpeg"]).decode("ascii"),
                "box": frame.get("box"),
                "score": frame.get("score", 0.0),
                "threshold": settings.FACE_THRESHOLD,
                "phase": frame.get("phase", "searching"),
                "mode": mode,
            }
            pending["future"] = asyncio.run_coroutine_threadsafe(runtime.manager.send_local(event), loop)

        def on_stage(stage: str) -> None:
            """V9.6.2: etapa real antes do primeiro quadro (preparando o reconhecimento / ligando a câmera)."""
            asyncio.run_coroutine_threadsafe(
                runtime.manager.send_local({"type": "face_scan_stage", "stage": stage, "mode": mode}), loop
            )

        # V4.5: no login, reconhece entre todas as pessoas do PC; na reverificação, só quem está dentro
        refs = profiles.face_refs() if mode == "login" and profiles.count() > 1 else None
        try:
            result = await asyncio.to_thread(face.verify_against_profile, None, on_frame, refs, on_stage)
        except Exception as exc:  # noqa: BLE001
            session.busy = False
            log.exception("Falha na verificação facial")
            await runtime.manager.send_local(
                {
                    "type": "face_scan_end",
                    "verified": False,
                    "mode": mode,
                    "error": True,
                }
            )
            await runtime.manager.broadcast({"type": "state", "state": "idle"})
            if mode == "login":
                espera_rosto.falhou(viu_rosto=False)  # V9.6.3: câmera que não abre também espera antes de tentar sozinha
            # V9.6.3: o motivo técnico fica no log (antes a mensagem crua da câmera ia para a tela bloqueada)
            raise HTTPException(status_code=500, detail="Não consegui usar a câmera agora.") from exc

        # Garante que o último quadro chegue antes do fim da verificação
        if pending["future"] is not None:
            try:
                await asyncio.wait_for(asyncio.wrap_future(pending["future"]), timeout=1.0)
            except Exception:  # noqa: BLE001
                pass
        if result["verified"] and mode == "login" and refs:
            profiles.activate(result.get("profile_id") or profiles.OWNER_ID)
        name = face.get_name()
        method = "clap" if trigger == "clap" else "wake" if trigger == "wake" else "face"
        lock_log.add(
            "face_auto" if method == "face" and trigger == "auto" else method,
            "ok" if result["verified"] else "fail",
            result.get("score"),
            mode=mode,
        )
        failures_note = ""
        if result["verified"]:
            session.face_ok_at = time.monotonic()  # V5.1: libera "Esqueci o PIN" por alguns minutos
            if mode == "login":
                access.unlock(method, sozinho=trigger == "auto")
                espera_rosto.reset()
                failures_note = await asyncio.to_thread(_resumo_da_volta)
                who = f", {name}" if name else ""
                from modules import entry_greeting

                from modules import phrases

                tg = speech.time_greeting()
                # V7.2: a saudação vem só de vez em quando
                message = entry_greeting.unlock_speech(
                    phrases.pick("unlock_hello", tg=tg.lower(), TG=tg, who=who),
                    phrases.pick("unlock_confirm", who=who), failures_note,
                )
            else:
                message = f"Identidade confirmada{', ' + name if name else ''}."
        else:
            photo = None
            if mode == "login":
                espera_rosto.falhou(viu_rosto=bool(result["saw_face"]))
            # V9.3: com o vigia da câmera ligado, a foto de quem falhou também vai para o relatório de segurança.
            # V9.4: guardar a foto agora vem ligado (lock_save_failed_photo); dá para desligar em Configurações.
            if photos_on() and result["saw_face"] and pending["last_jpeg"]:
                saved = lock_log.save_intruder(_thumbnail(pending["last_jpeg"]))
                photo = saved.name if saved else None
            if mode == "login" and result["saw_face"]:
                text = f"Tentativa de entrar pelo rosto não reconhecida às {time.strftime('%H:%M')}."
                # V9.6.3: na zona de dúvida fica no relatório, sem contar como tentativa de outra pessoa
                duvida = float(result.get("score") or 0) >= face.DOUBT_MIN
                await asyncio.to_thread(_security_event, "duvida" if duvida else "tentativa", text, photo)
                # V9.6.2: rosto bem longe do dono (fora da zona de dúvida) = outra pessoa: o celular recebe a foto.
                # Na zona de dúvida é quase sempre o próprio dono de lado ou com outra luz: não vira alarme no celular.
                if photo and not duvida:
                    await asyncio.to_thread(_avisar_celular, "🚨 Rosto não reconhecido", text + " Toque para ver a foto.", photo)
            if mode == "recheck":
                message = "Rosto não reconhecido."
                if prefs.get_all().get("clap_relock_on_fail") and access.enforcement_active():
                    access.lock("recheck_fail")
            elif not result["saw_face"]:
                message = "Não consegui ver o seu rosto. Chegue mais perto da câmera e tente de novo."
            else:
                message = "Não reconheci você. Quer tentar de novo?"

        await runtime.manager.send_local({"type": "face_scan_end", "verified": result["verified"], "mode": mode})
        # V9.6.2: o cartão "sobre você" ao lado do rosto, só quando quem a câmera viu é o DONO (comparado com a foto
        # dele; o login com várias pessoas diz qual perfil foi). Vai em paralelo para não atrasar a saudação.
        # V9.6.3: no modo família há mais gente vendo a tela: sem o cartão
        if result["verified"] and not access.familia():
            runtime.track(_send_face_card(mode, result.get("profile_id") if refs else None))
        await speech.broadcast_access()
        # Libera busy ao final da fala de feedback
        # V9.6.3: ninguém pediu ("auto"), ou a palma/a voz veio sem ninguém na câmera: só a tela diz que não deu
        if message and not result["verified"] and (trigger == "auto" or (trigger in {"clap", "wake"} and not result["saw_face"])):
            session.busy = False
            await runtime.manager.broadcast({"type": "state", "state": "idle"})
        elif message:
            runtime.track(_falar_entrada(message, bool(failures_note)))
        else:  # V7.2: desbloqueio sem saudação (já cumprimentou há pouco): entra em silêncio
            session.busy = False
            # V9.1.2: e devolve a tela para "em espera". Antes ninguém mandava: a central ficava no PROCESSANDO
            # que a câmera ligou ("Está demorando 51 s") depois de toda entrada sem saudação.
            await runtime.manager.broadcast({"type": "state", "state": "idle"})
            message = f"Acesso liberado{', ' + name if name else ''}."
        return {
            "verified": result["verified"],
            "name": name if result["verified"] else "",
            "message": message,
            "mode": mode,
            "saw_face": bool(result.get("saw_face")),  # V9.6.3: sem rosto, a tela oferece o PIN na hora
            "failures_since_last": failures_note != "",
            "retry_in": round(espera_rosto.restante(), 1),
            "access": access.snapshot(),
            "profile": profiles.active_id(),
        }


# ---------------------------------------------------------------- acesso: PIN, bloqueio e visitante
async def _entrou_aqui(request: Request) -> None:
    from modules import device_access

    await asyncio.to_thread(device_access.entrou, _aparelho(request))


class PinRequest(BaseModel):
    pin: str


class PinSetRequest(BaseModel):
    new_pin: str
    current_pin: str | None = None


class PinDeleteRequest(BaseModel):
    current_pin: str


class PinResetRequest(BaseModel):
    new_pin: str


PIN_RESET_WINDOW_S = 180  # o rosto confirmado vale por 3 minutos para criar o PIN novo


@router.get("/api/access")
async def get_access() -> dict:
    return access.snapshot()


def _aparelho(request: Request) -> Optional[dict]:
    return getattr(request.state, "aparelho", None)


def _neste_pc(request: Request) -> bool:
    """Veio deste PC e de uma tela dele. Um celular ligado por cabo ou por uma porta repassada também chega como "localhost"."""
    return runtime.is_local_conn(request) and not re.search(r"Android|iPhone|iPad|iPod|Mobile", request.headers.get("user-agent", ""))


@router.post("/api/access/retomar")
async def retomar_acesso(request: Request) -> dict:
    """V9.6.8: F5 ou janela nova com o PC ainda liberado. Quem decide é o PC, e a volta fica no histórico. Em outro aparelho, só se
    alguém entrou NELE dentro do prazo: antes só a tela do celular conferia isso."""
    from modules import device_access

    aqui = _neste_pc(request)
    volta = access.retomar(float(prefs.get_all().get("lock_auto_relock_minutes") or 0), local=aqui,
                           entrou=aqui or device_access.entrou_ha_pouco(_aparelho(request), access.SESSAO_MAX_S))
    if not volta["pode"]:
        if volta["access"]["state"] == access.LOCKED:  # bloqueou agora: as outras telas ficam sabendo
            await speech.broadcast_access()
        return volta
    global _volta_anotada
    prova, em = _volta_anotada
    entrada = (volta["access"].get("abertura") or {}).get("em")
    if prova != entrada or time.monotonic() - em > VOLTA_DE_NOVO_S:
        _volta_anotada = (entrada or 0.0, time.monotonic())
        await asyncio.to_thread(lock_log.add, "session", "resume")
    return volta


VOLTA_DE_NOVO_S = 600  # V9.6.8: um F5 atrás do outro é uma volta só no histórico, que guarda um número limitado de linhas
_volta_anotada = (0.0, 0.0)


@router.get("/api/access/abertura")
async def por_que_abriu() -> dict:
    """V9.6.8: o jeito e a hora da entrada. Só com a central liberada (antes ia no /api/access, que responde bloqueado ou não)."""
    return {"abertura": access.abertura()}


@router.post("/api/access/lock")
async def lock_access() -> dict:
    """Volta para a tela de bloqueio (botão sair, bloqueio por ausência ou F5)."""
    if access.get_state() == access.UNLOCKED:
        lock_log.add("auto", "lock")
    snap = access.lock("manual")
    await speech.broadcast_access()
    return snap


@router.get("/api/auth/pin/status")
async def pin_status() -> dict:
    return lock_pin.status()


class DeviceEnrollRequest(BaseModel):
    name: str = "Celular"


class DeviceUnlockRequest(BaseModel):
    secret: str


@router.post("/api/auth/device/enroll")
async def device_enroll(req: DeviceEnrollRequest) -> dict:
    """V6.0: cria a chave do aparelho para entrar com a digital (só com a central liberada)."""
    from modules import device_keys

    return await asyncio.to_thread(device_keys.enroll, req.name)


@router.post("/api/auth/device/unlock")
async def device_unlock(req: DeviceUnlockRequest, request: Request) -> dict:
    """V6.0: o app manda a chave do aparelho depois que a digital confirma. Libera como o PIN."""
    from modules import device_keys

    key = await asyncio.to_thread(device_keys.verify, req.secret)
    if not key:
        lock_log.add("device", "fail")
        await asyncio.sleep(1.0)  # sem pressa para quem tenta adivinhar
        return {"verified": False, "message": "Esta digital não está mais ligada ao JARVIS. Entre com o PIN e ative de novo."}
    if profiles.count() > 1:
        profiles.activate_owner()
    lock_log.add("device", "ok")
    access.unlock("device")
    await _entrou_aqui(request)
    await speech.broadcast_access()
    name = face.get_name()
    from modules import entry_greeting

    from modules import phrases

    # V9.6.2: o briefing não vem mais depois da entrada; a saudação (com a lembrança curta do dia) vale sempre
    tg = speech.time_greeting()
    spoken = entry_greeting.unlock_speech(phrases.pick("unlock_hello", tg=tg.lower(), TG=tg, who=", " + name if name else ""), "")
    if spoken:  # V7.2: só de vez em quando
        runtime.track(speech.speak(spoken))
    return {"verified": True, "name": name, "message": f"Acesso liberado pela digital{', ' + name if name else ''}."}


@router.get("/api/auth/device")
async def device_list() -> dict:
    from modules import device_keys

    return {"items": device_keys.list_keys()}


@router.delete("/api/auth/device")
async def device_revoke(key_id: Optional[str] = None) -> dict:
    """Esquece a digital de um aparelho (ou de todos, sem key_id)."""
    from modules import device_keys

    return {"removed": device_keys.revoke(key_id)}


@router.post("/api/auth/pin")
async def pin_verify(req: PinRequest, request: Request) -> dict:
    # V4.5: com várias pessoas, descobre de quem é o PIN sem gastar tentativas; as tentativas
    # erradas contam sempre no PIN do perfil principal (um único limite para o PC todo).
    if profiles.count() > 1 and access.get_state() != access.UNLOCKED:
        profiles.activate_owner()
        if lock_pin.status().get("locked_until"):
            return {"verified": False, "reason": "locked_out", "remaining_attempts": 0,
                    "locked_until": lock_pin.status()["locked_until"], "name": "",
                    "message": "PIN bloqueado temporariamente por excesso de tentativas."}
        owner = await asyncio.to_thread(profiles.match_pin, req.pin)
        if owner and owner != profiles.OWNER_ID:
            profiles.activate(owner)
        elif not owner and not lock_pin.has_pin():
            # Dono sem PIN e nenhum outro PIN bateu: não há contador para gastar, só recusa
            return {"verified": False, "reason": "wrong", "remaining_attempts": lock_pin.MAX_ATTEMPTS,
                    "locked_until": None, "name": "", "message": "PIN incorreto."}
    result = await asyncio.to_thread(lock_pin.verify, req.pin)
    if result["reason"] == "no_pin":
        raise HTTPException(status_code=404, detail="Nenhum PIN cadastrado.")
    if result["verified"]:
        lock_log.add("pin", "ok")
        access.unlock("pin")
        await _entrou_aqui(request)
        espera_rosto.reset()
        await speech.broadcast_access()
        name = face.get_name()
        note = await asyncio.to_thread(_resumo_da_volta)
        message = f"Acesso liberado por PIN{', ' + name if name else ''}.{note}"
        # V6.5.3: a fala varia (a mensagem na tela continua dizendo que foi pelo PIN)
        from modules import entry_greeting, phrases

        who = ", " + name if name else ""
        tg = speech.time_greeting()
        spoken = entry_greeting.unlock_speech(  # V7.2: a saudação vem só de vez em quando
            phrases.pick("unlock_hello", tg=tg.lower(), TG=tg, who=who), phrases.pick("unlock_confirm", who=who), note,
        )
        if spoken:
            runtime.track(_falar_entrada(spoken, bool(note)))
        return {**result, "name": name, "message": message}
    lock_log.add("pin", "locked_out" if result["reason"] == "locked_out" else "fail")
    if result["reason"] == "locked_out":
        message = "PIN bloqueado temporariamente por excesso de tentativas."
        from modules import device_access

        device_access.alert("O PIN errou muitas vezes e foi bloqueado.")  # V7.6: avisa (uma vez a cada 2 min)
    else:
        message = f"PIN incorreto. Restam {result['remaining_attempts']} tentativas."
    # V9.4: PIN errado digitado no próprio PC: a câmera olha uma vez e guarda o rosto de quem não é de casa
    if runtime.is_local_conn(request):
        runtime.track(snap_attempt(f"PIN errado digitado no PC às {time.strftime('%H:%M')}."))
    return {**result, "name": "", "message": message}


@router.post("/api/auth/pin/set")
async def pin_set(req: PinSetRequest) -> dict:
    try:
        st = await asyncio.to_thread(lock_pin.set_pin, req.new_pin, req.current_pin)
    except lock_pin.PinError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {**st, "weak": lock_pin.is_weak(req.new_pin)}


@router.post("/api/auth/pin/reset")
async def pin_reset(req: PinResetRequest, request: Request) -> dict:
    """V5.1 "Esqueci o PIN": cria um PIN novo sem o atual, logo depois de confirmar o rosto.

    Só no próprio PC (o rosto é lido pela webcam dele) e só até 3 min depois da confirmação.
    Vale para a pessoa ativa (o rosto escolheu o perfil).
    """
    if not runtime.is_local_conn(request):  # V6.3: nem pelo túnel
        raise HTTPException(status_code=403, detail="Redefinir o PIN só pode ser feito no próprio PC.")
    if not session.face_ok_at or time.monotonic() - session.face_ok_at > PIN_RESET_WINDOW_S:
        raise HTTPException(status_code=403, detail="Confirme o seu rosto primeiro (botão Esqueci o PIN).")
    try:
        st = await asyncio.to_thread(lock_pin.reset_pin, req.new_pin)
    except lock_pin.PinError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    session.face_ok_at = 0.0  # uma redefinição por confirmação
    lock_log.add("face", "pin_reset")
    return {**st, "weak": lock_pin.is_weak(req.new_pin)}


@router.delete("/api/auth/pin")
async def pin_delete(req: PinDeleteRequest) -> dict:
    try:
        return await asyncio.to_thread(lock_pin.clear_pin, req.current_pin)
    except lock_pin.PinError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/guest/enter")
async def guest_enter() -> dict:
    """Modo visitante: só relógio, clima e música. As rotas pessoais passam a responder 403."""
    if not prefs.get_all().get("lock_guest_enabled"):
        raise HTTPException(status_code=403, detail="O modo visitante está desligado nas configurações.")
    snap = access.enter_guest()
    lock_log.add("guest", "enter")
    await speech.broadcast_access()
    runtime.track(speech.speak("Modo visitante ativado. Relógio, clima e música disponíveis."))
    return snap


@router.post("/api/guest/exit")
async def guest_exit() -> dict:
    """Sai do modo visitante para a tela de bloqueio (liberar exige rosto ou PIN)."""
    snap = access.exit_guest()
    lock_log.add("guest", "exit")
    await speech.broadcast_access()
    return snap


@router.get("/api/lock/log")
async def get_lock_log(limit: int = 50) -> dict:
    return {
        "entries": lock_log.list_entries(limit),
        "intruder_photos": len(list(lock_log.INTRUDERS_DIR.glob("*.jpg"))) if lock_log.INTRUDERS_DIR.exists() else 0,
    }


@router.delete("/api/lock/log")
async def clear_lock_log() -> dict:
    lock_log.clear()
    removed = lock_log.clear_intruders()
    return {"status": "ok", "intruder_photos_removed": removed}


# ------------------------------------------------------------------ V9.3: relatório de segurança
_PHOTO_RE = re.compile(r"^tentativa_\d{8}_\d{6}\.jpg$")
SNAP_COOLDOWN_S = 60
# V9.6.1: "nunca tirou" é -inf. Com 0.0, num PC (ou CI) ligado há menos de 60 s o time.monotonic() ainda era menor que
# o intervalo e a primeira tentativa de entrar não era registrada.
_last_snap = float("-inf")


def photos_on() -> bool:
    """V9.4: guardar o rosto de quem tenta entrar (padrão ligado; tudo fica no PC)."""
    p = prefs.get_all()
    return bool(p.get("lock_save_failed_photo") or p.get("camera_guard_enabled"))


async def snap_attempt(text: str) -> None:
    """V9.4: uma tentativa de entrar sem ser pelo rosto (PIN errado, teclas erradas): a câmera olha uma vez e, se
    houver alguém que não é de casa, a foto vai junto para o relatório de segurança.

    Antes, só a verificação do rosto guardava a foto; quem errava o PIN não deixava rastro nenhum. Se a câmera
    estiver ocupada (desbloqueio, vigia) ou sem foto cadastrada, registra a tentativa sem foto. O dono que erra o PIN
    não vira tentativa (a câmera o reconhece)."""
    global _last_snap
    now = time.monotonic()
    if now - _last_snap < SNAP_COOLDOWN_S:
        return
    _last_snap = now
    look: dict = {}
    if photos_on() and face.has_profile() and not session.auth_lock.locked():
        try:
            async with session.auth_lock:
                refs = profiles.face_refs() if profiles.count() > 1 else None
                look = await asyncio.to_thread(face.look_once, refs)
        except Exception:  # noqa: BLE001 - sem câmera: registra sem foto
            log.warning("Tentativa de entrar: a câmera não olhou", exc_info=True)
    if look.get("known") and not look.get("unknown"):
        return  # é o próprio dono errando o PIN
    if not look.get("unknown") and not look.get("doubtful"):
        # V9.6.3: ninguém na imagem, ou a câmera não olhou: não dá para dizer que foi outra pessoa. Fica no relatório,
        # sem contar como tentativa, sem foto e sem aviso (muitos erros seguidos ainda bloqueiam o PIN e avisam)
        await asyncio.to_thread(_security_event, "semrosto", text)
        return
    photo = None
    if look.get("jpeg"):
        saved = await asyncio.to_thread(lock_log.save_intruder, look["jpeg"])
        photo = saved.name if saved else None
    duvida = bool(look.get("doubtful")) and not look.get("unknown")  # V9.6.3: quase sempre é o próprio dono de lado
    await asyncio.to_thread(_security_event, "duvida" if duvida else "tentativa", text, photo)
    if photo and not duvida:
        await asyncio.to_thread(_avisar_celular, "🚨 Tentativa de entrar", text + " Toque para ver a foto.", photo)


def _avisar_celular(titulo: str, texto: str, foto: Optional[str]) -> None:
    try:
        from skills import seguranca

        seguranca.avisar_celular(titulo, texto, foto)
    except Exception:  # noqa: BLE001
        log.exception("Não consegui avisar o celular da tentativa de acesso")


async def _falar_entrada(texto: str, com_resumo: bool) -> None:
    """V9.6.3: a fala da entrada. O resumo de segurança dentro dela só conta como dito se a voz saiu (no silencioso, a
    tela da entrada já mostrou o texto)."""
    saiu = False
    try:
        saiu = await speech.speak(texto, release_busy=True) is not False
    finally:
        if com_resumo:
            from skills import seguranca

            seguranca.resumo_dito(saiu)


def _resumo_da_volta() -> str:
    """V9.6.3: o que houve na ausência, uma vez só (skills/seguranca). A entrada nunca depende dele."""
    try:
        from skills import seguranca

        return seguranca.resumo_da_volta()
    except Exception:  # noqa: BLE001
        log.exception("Não consegui montar o resumo de segurança da volta")
        return ""


def _security_event(kind: str, text: str, photo: Optional[str] = None) -> None:
    try:
        from skills import seguranca

        seguranca.add_event(kind, text, photo)
    except Exception:  # noqa: BLE001 - o relatório nunca atrapalha o desbloqueio
        log.exception("Não consegui registrar o evento de segurança")


def _photo_b64(name: Optional[str]) -> Optional[str]:
    if not name or not _PHOTO_RE.match(name):
        return None
    path = lock_log.INTRUDERS_DIR / name
    try:
        return base64.b64encode(path.read_bytes()).decode("ascii")
    except OSError:
        return None  # a foto foi apagada pelo limite de 20 / 30 dias


# ------------------------------------------------------------------ V9.4: tecla de acesso
class LockKeyRequest(BaseModel):
    code: str = ""


@router.get("/api/auth/lock-key")
async def lock_key_status() -> dict:
    """Bloqueada: só diz se a tecla está ligada (nunca qual é). Liberada: diz qual é, para as Configurações."""
    from modules import lock_key

    return lock_key.status(full=access.get_state() == access.UNLOCKED)


@router.post("/api/auth/lock-key")
async def lock_key_set(req: LockKeyRequest) -> dict:
    from modules import lock_key

    if not face.has_profile():
        raise HTTPException(status_code=400, detail="Cadastre a foto do rosto antes: a tecla só começa a verificação.")
    try:
        return await asyncio.to_thread(lock_key.set_key, req.code)
    except lock_key.LockKeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/api/auth/lock-key")
async def lock_key_clear() -> dict:
    from modules import lock_key

    return await asyncio.to_thread(lock_key.clear)


@router.post("/api/auth/lock-key/check")
async def lock_key_check(req: LockKeyRequest, request: Request) -> dict:
    """A tela bloqueada confere a tecla apertada ANTES de ligar a câmera (tecla errada não pisca "escaneando").

    Muitas teclas erradas seguidas = tentativa no relatório (com o rosto, se for no próprio PC) e 2 min sem valer."""
    from modules import lock_key

    if not lock_key.enabled() or access.get_state() == access.UNLOCKED:
        return {"ok": True, "attempt": False, "blocked": 0}
    result = lock_key.check(req.code)
    if result["attempt"]:
        lock_log.add("key", "fail")
        text = f"Alguém apertou várias teclas erradas na tela de bloqueio às {time.strftime('%H:%M')}."
        if runtime.is_local_conn(request):
            runtime.track(snap_attempt(text))
        else:
            _security_event("tentativa", text)
    return result


@router.get("/api/security/report")
async def security_report(limit: int = 30) -> dict:
    """Eventos de segurança (mais novos primeiro), quais são novidade e as fotos (miniaturas, em base64)."""
    from skills import seguranca

    def build() -> dict:
        data = seguranca._load()  # noqa: SLF001
        news = {e["id"] for e in seguranca.unseen(data)}
        events = []
        for e in data["events"][-max(1, min(100, limit)):][::-1]:
            item = {k: v for k, v in e.items() if k != "scan"}
            item["new"] = e["id"] in news
            item["label"] = seguranca.KIND_LABEL.get(e["kind"], e["kind"])
            if e.get("photo"):
                item["photo_b64"] = _photo_b64(e["photo"])
            if e.get("scan") and e["id"] in news:
                item["scan"] = e["scan"]
            events.append(item)
        p = prefs.get_all()
        return {"events": events, "unseen": len(news), "new_ids": sorted(news), "auto_open": seguranca.abrir_sozinho(data), "speech": seguranca.summary_speech(seguranca.unseen(data)),
                "guard": {"camera": bool(p.get("camera_guard_enabled")), "usb": bool(p.get("usb_alert_enabled", True)),
                          "optimize": bool(p.get("auto_optimize_enabled", True)), "has_face": face.has_profile()}}

    return await asyncio.to_thread(build)


@router.post("/api/security/events/{event_id}/era-eu")
async def security_era_eu(event_id: str) -> dict:
    """V9.6.2: o dono diz que a pessoa da foto era ele: o JARVIS aprende o rosto e tira os avisos dele."""
    from modules import event_log
    from skills import seguranca

    if not re.fullmatch(r"[0-9a-f]{6,32}", event_id or ""):
        raise HTTPException(status_code=404, detail="Não achei esse aviso.")
    try:
        async with session.auth_lock:  # as redes do rosto e a câmera não trabalham em dois lugares ao mesmo tempo
            out = await asyncio.to_thread(seguranca.confirm_owner, event_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("ERA EU falhou")
        raise HTTPException(status_code=500, detail="Não consegui aprender com essa foto agora.") from exc
    event_log.add("command", f"Rosto do dono aprendido pelo relatório de segurança ({out['removed']} aviso(s) removido(s)).")
    n = out["removed"]
    text = ("Obrigado, senhor. Guardei essa foto para reconhecê-lo melhor"
            + (f" e tirei {n} avisos." if n > 1 else " e tirei o aviso."))
    return {"ok": True, **out, "text": text}


class SecurityIds(BaseModel):
    ids: Optional[list[str]] = None  # V9.6.3: o que a tela mostrou; o que chegou depois continua novo


@router.post("/api/security/opened")
async def security_opened(req: Optional[SecurityIds] = None) -> dict:
    """V9.6.3: o relatório abriu sozinho: a mesma novidade não o abre de novo na próxima entrada."""
    from skills import seguranca

    await asyncio.to_thread(seguranca.marcar_aberto, req.ids if req else None)
    return {"status": "ok"}


@router.post("/api/security/seen")
async def security_seen(req: Optional[SecurityIds] = None) -> dict:
    from skills import seguranca

    await asyncio.to_thread(seguranca.mark_seen, req.ids if req else None)
    return {"status": "ok"}


@router.get("/api/presence")
async def presence() -> dict:
    """Quantas páginas do JARVIS estão abertas. Sem dados sensíveis."""
    return {"clients": len(runtime.manager.connections)}


@router.get("/api/face/present")
async def face_present() -> dict:
    """Checagem rápida de presença (bloqueio por ausência): só detecta rosto, não compara nem salva."""
    if session.busy or session.auth_lock.locked():
        raise HTTPException(status_code=409, detail="Câmera ocupada agora.")
    try:
        seen = await asyncio.to_thread(face.detect_presence, 1.2)
    except Exception as exc:  # noqa: BLE001
        log.warning("Checagem de presença falhou: %s", exc)
        raise HTTPException(status_code=503, detail="Câmera indisponível para a checagem de presença.") from exc
    return {"face_seen": seen}


class EnterRequest(BaseModel):
    silent: bool = False  # o frontend fala a saudação/resumo do dia por conta própria


@router.post("/api/enter")
async def enter(req: Optional[EnterRequest] = None) -> dict:
    """Chamado quando o usuário entra na tela principal."""
    if not (req and req.silent):
        from modules import phrases

        runtime.track(speech.speak(phrases.pick("ready"), release_busy=True))
    return {"status": "ok"}


@router.get("/api/lock/avatar")
async def lock_avatar():
    """V9.4: o avatar holográfico (feito da foto do rosto) para o centro da tela de bloqueio.

    Só responde com o avatar ligado pelo senhor; senão 404 (o bloqueio volta para o reator)."""
    from fastapi.responses import FileResponse

    from modules import holo_avatar

    if not prefs.get_all().get("lock_avatar_enabled"):
        raise HTTPException(status_code=404, detail="Avatar desligado.")
    path = await asyncio.to_thread(holo_avatar.ensure)
    if path is None:
        raise HTTPException(status_code=404, detail="Sem foto do rosto cadastrada.")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/api/lock/background")
async def lock_background():
    """V9.6.2: a foto de fundo da tela de bloqueio. Só com o fundo "foto" escolhido; senão 404 (volta o fundo padrão)."""
    from fastapi.responses import FileResponse

    from modules import fundo_bloqueio

    path = fundo_bloqueio.path()
    if prefs.get_all().get("lock_background") != "foto" or path is None:
        raise HTTPException(status_code=404, detail="Sem foto de fundo.")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


class LockBackgroundRequest(BaseModel):
    image: str


@router.post("/api/lock/background")
async def lock_background_upload(req: LockBackgroundRequest) -> dict:
    """V9.6.2: grava a foto de fundo do bloqueio (só com a central liberada: a rota não é pública) e já a escolhe."""
    from modules import event_log, fundo_bloqueio

    try:
        raw = fundo_bloqueio.decode_data_url(req.image)
        await asyncio.to_thread(fundo_bloqueio.save, raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("Foto de fundo do bloqueio: não consegui gravar")
        raise HTTPException(status_code=500, detail="Não consegui guardar a foto.") from exc
    prefs.update(lock_background="foto", lock_background_v=int(time.time()))
    event_log.add("command", "Foto de fundo da tela de bloqueio trocada.")
    return {"ok": True, "version": int(time.time())}


@router.delete("/api/lock/background")
async def lock_background_remove() -> dict:
    """V9.6.2: apaga a foto de fundo e volta para o fundo da central."""
    from modules import fundo_bloqueio

    await asyncio.to_thread(fundo_bloqueio.remove)
    if prefs.get_all().get("lock_background") == "foto":
        prefs.update(lock_background="padrao")
    return {"ok": True}


@router.get("/api/lock/status")
async def lock_status() -> dict:
    """V5.6.1: cartão "SISTEMAS" do lado esquerdo do bloqueio. Nada pessoal: quantos aparelhos estão
    conectados (sem nomes) e a HORA do próximo alarme (sem o rótulo)."""
    from datetime import datetime

    from core import runtime
    from modules import alarms
    from modules.when import describe

    devices = runtime.manager.devices()
    # "phones" = conexões que NÃO são uma aba da central no PC (o ouvido offline do PC fica quieto só com aba aberta).
    # V8.0: o JARVIS.exe conta aqui: a janela dele não tem o reconhecimento de voz do navegador.
    phones = sum(1 for d in devices if d["kind"] in ("app", "browser", "desktop"))
    next_alarm = None
    try:
        items = alarms.list_alarms()
        if items:
            at = datetime.strptime(items[0]["proximo"], "%Y-%m-%d %H:%M")
            next_alarm = describe(at, None, datetime.now())
    except Exception:  # noqa: BLE001 - sem alarmes legíveis: o cartão só não mostra a linha
        next_alarm = None
    return {"devices": len(devices), "phones": phones, "next_alarm": next_alarm}


_PUBLIC_INFO: dict = {"at": 0.0, "data": None}


@router.get("/api/lock/public-info")
async def lock_public_info() -> dict:
    """V5.8: lado direito do bloqueio: cotações (dólar, euro, bitcoin) e a manchete do momento.
    Só informação pública; cache de 10 min. Fonte que falhar fica de fora (o cartão some)."""
    from modules import news_radar
    from services import quotes

    now = time.monotonic()
    if _PUBLIC_INFO["data"] is not None and now - _PUBLIC_INFO["at"] < 600:
        return _PUBLIC_INFO["data"]

    async def rates() -> list[dict]:
        try:
            return quotes.summarize(await asyncio.to_thread(quotes.fetch_rates))
        except Exception as exc:  # noqa: BLE001
            log.debug("Bloqueio: cotações indisponíveis: %s", exc)
            return []

    async def headline() -> Optional[dict]:
        for category in ("brasil", "mundo"):
            try:
                items = await asyncio.to_thread(news_radar.fetch_news_by_category, category, 3)
            except Exception as exc:  # noqa: BLE001
                log.debug("Bloqueio: manchete indisponível (%s): %s", category, exc)
                continue
            if items:
                top = items[0]
                return {"title": top.get("title", ""), "source": top.get("source", ""),
                        "published": top.get("published", ""), "category": category,
                        # V5.9: mais manchetes para a janela de detalhes
                        "more": [{"title": i.get("title", ""), "source": i.get("source", "")} for i in items[1:3]]}
        return None

    r, h = await asyncio.gather(rates(), headline())
    data = {"rates": r, "headline": h}
    if r or h:
        _PUBLIC_INFO.update(at=now, data=data)
    return data


@router.get("/api/lock/summary-data")
async def lock_summary_data() -> dict:
    """Dados extras do resumo do dia (seção 17.3): próximo jogo (Modo Torcedor) e água de ontem."""
    all_prefs = prefs.get_all()
    out: dict[str, Any] = {"fan_match": None, "water_yesterday": None}
    if all_prefs.get("fan_mode_enabled"):
        try:
            out["fan_match"] = await asyncio.to_thread(
                sports_provider.get_current_or_next_match,
                all_prefs.get("fan_team", "palmeiras"),
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("Resumo: jogo indisponível (%s)", exc)
    try:
        out["water_yesterday"] = water.get_day_total(1)
    except Exception as exc:  # noqa: BLE001
        log.warning("Resumo: água de ontem indisponível (%s)", exc)
    return out


class IntroMusicRequest(BaseModel):
    wait_speech: bool = True


async def _play_intro_music(uri: str, wait_speech: bool, song: str = "") -> None:
    """Espera a saudação terminar e inicia a playlist com o volume subindo aos poucos.

    V8.13: sem playlist, toca a música de entrada (song, ex.: "Back in Black AC/DC") buscando no Spotify."""
    if wait_speech:
        await asyncio.sleep(1.0)
        deadline = time.monotonic() + 40
        while (session.speaking or session.busy) and time.monotonic() < deadline:
            await asyncio.sleep(0.5)
    try:
        if uri:
            await asyncio.to_thread(spotify.play_playlist, uri, True)
        else:
            await asyncio.wait_for(asyncio.to_thread(spotify.search_and_play, song, False), timeout=20)
    except Exception as exc:  # noqa: BLE001 - sem Premium, sem dispositivo ativo etc.: ignora em silêncio
        log.info("Música de abertura não iniciada: %s", exc)
        await runtime.manager.broadcast({"type": "notice", "text": "Música de abertura indisponível (Spotify)."})


@router.post("/api/lock/intro-music")
async def lock_intro_music(req: Optional[IntroMusicRequest] = None) -> dict:
    """Som/música de abertura (seção 17.7): só depois do login, nunca no modo silencioso."""
    all_prefs = prefs.get_all()
    if all_prefs.get("silent_mode"):
        return {"status": "skipped", "reason": "silent_mode"}
    uri = (
        (all_prefs.get("fan_intro_playlist_uri") if all_prefs.get("fan_mode_enabled") else "")
        or all_prefs.get("lock_intro_playlist_uri")
        or ""
    )
    # V8.13: sem playlist, a música de entrada (padrão: Back in Black, a do Homem de Ferro)
    song = (all_prefs.get("intro_song") or "").strip() if all_prefs.get("intro_song_on_entry", True) else ""
    if not uri and not song:
        return {"status": "skipped", "reason": "no_playlist"}
    if not spotify.connected():
        return {"status": "skipped", "reason": "spotify_not_connected"}
    runtime.track_service(_play_intro_music(uri, (req or IntroMusicRequest()).wait_speech, song))
    return {"status": "scheduled", "song": "" if uri else song}


# ---------------------------------------------------------------- V9.6.2: cartão pessoal da webcam
async def _send_face_card(mode: str, profile_id: Optional[str]) -> None:
    """Manda o cartão "sobre você" para a tela do PC (send_local: nunca para o celular nem a nuvem)."""
    from modules import webcam_pessoal

    try:
        card = await webcam_pessoal.card_for(True, profile_id)
    except Exception:  # noqa: BLE001 - o cartão é extra: a entrada nunca depende dele
        log.exception("Cartão pessoal da verificação facial falhou")
        return
    if card:
        await runtime.manager.send_local({"type": "face_card", "mode": mode, "card": card})


class WebcamMeRequest(BaseModel):
    image: str  # JPEG em base64 (um quadro reduzido da câmera da central)
    with_card: bool = True


_ME_CARD: dict[str, Any] = {"at": 0.0, "card": None}
ME_CARD_TTL_S = 30.0  # a câmera pergunta a cada ~3 s; o cartão em si muda devagar


@router.post("/api/webcam/me")
async def webcam_me(req: WebcamMeRequest) -> dict:
    """V9.6.2: a câmera da central manda um quadro de vez em quando; se o rosto for o do DONO, volta o cartão.

    Não usa a webcam do PC (o quadro vem do navegador, que já está com a câmera), então não disputa o
    `session.auth_lock`. O quadro fica só na memória. Rosto de outra pessoa: só {"owner": false}."""
    from modules import webcam_pessoal

    if not webcam_pessoal.owner_session():
        return {"owner": False, "face": False, "card": None}
    try:
        jpeg = base64.b64decode(req.image.split(",", 1)[-1], validate=True)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail="Imagem da câmera inválida.") from exc
    try:
        found = await asyncio.wait_for(asyncio.to_thread(webcam_pessoal.match_owner, jpeg),
                                       timeout=webcam_pessoal.MATCH_TIMEOUT_S)
    except asyncio.TimeoutError:
        log.warning("Cartão pessoal: a comparação do rosto passou do prazo")
        return {"owner": False, "face": False, "card": None, "busy": True}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception:  # noqa: BLE001
        log.exception("Cartão pessoal: falha ao comparar o rosto")
        return {"owner": False, "face": False, "card": None, "error": True}
    if not found.get("owner"):
        return {"owner": False, "face": bool(found.get("face")), "card": None}
    card = None
    if req.with_card:
        now = time.monotonic()
        if _ME_CARD["card"] is not None and now - _ME_CARD["at"] < ME_CARD_TTL_S:
            card = _ME_CARD["card"]
        else:
            card = await webcam_pessoal.card_for(True, None)
            _ME_CARD.update(at=now, card=card)
    return {"owner": True, "face": True, "box": found.get("box"), "card": card}
