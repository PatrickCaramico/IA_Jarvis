"""Estado de acesso do JARVIS: bloqueado, liberado ou modo visitante.

A tela de bloqueio deixa de ser só visual: enquanto o estado não for "unlocked",
as rotas pessoais respondem 403 (veja `is_allowed`). O estado vive na memória do
backend; ao reiniciar, o JARVIS volta bloqueado (como a própria tela de bloqueio).

Regras:
- Sem foto de perfil e sem PIN não há como liberar, então nada é bloqueado
  (exceto o modo visitante, que sempre restringe).
- A preferência `lock_backend_enforce` (padrão: ligada) permite voltar ao bloqueio
  só de interface. O modo visitante continua restrito mesmo com ela desligada.
"""
from __future__ import annotations

import contextvars
import logging
import threading
import time
from contextlib import contextmanager
from typing import Iterator, Optional

from config import settings

log = logging.getLogger("jarvis.access")

LOCKED, UNLOCKED, GUEST = "locked", "unlocked", "guest"

_lock = threading.Lock()
_state = LOCKED
_since = time.time()
_method: Optional[str] = None
_familia_pausada = False  # V9.6.3: o rosto liberou UM pedido; para qualquer outra voz ou tela, continua o modo família
# V9.6.3: só o que roda dentro do pedido que mostrou o rosto enxerga a central liberada. Antes a liberação valia para o PC
# inteiro por 8 segundos, e quem falasse nesse intervalo era atendido como a pessoa reconhecida.
_no_pedido: contextvars.ContextVar[bool] = contextvars.ContextVar("pedido_com_rosto", default=False)


def _has_credentials() -> bool:
    from modules import face, lock_pin
    try:
        return face.has_profile() or lock_pin.has_pin()
    except Exception:  # noqa: BLE001
        return face.has_profile()


def enforcement_active() -> bool:
    from modules import prefs
    try:
        enforce = bool(prefs._load().get("lock_backend_enforce", True))
    except Exception:  # noqa: BLE001
        enforce = True
    return enforce and _has_credentials()


def _de_fora() -> bool:
    """Há um pedido liberado pelo rosto em andamento, e quem pergunta não faz parte dele."""
    return _familia_pausada and not _no_pedido.get()


def get_state() -> str:
    return GUEST if _de_fora() else _state


def effective_state() -> str:
    """Estado que vale para as regras: sem credenciais (ou sem bloqueio real), conta como liberado."""
    if _state == GUEST or _de_fora():
        return GUEST
    if _state == LOCKED and not enforcement_active():
        return UNLOCKED
    return _state


def is_restricted() -> bool:
    return effective_state() != UNLOCKED


def snapshot() -> dict:
    """O que as telas recebem. Durante o pedido com rosto, elas continuam no modo família."""
    return {
        "state": GUEST if _familia_pausada else _state,
        "effective": GUEST if _familia_pausada else effective_state(),
        "since": _since,
        "method": "familia" if _familia_pausada else _method,
        "enforced": enforcement_active(),
        "familia": "ligada" if _familia_pausada else familia(),
    }


def _set(state: str, method: Optional[str] = None, so_o_pedido: bool = False) -> dict:
    global _state, _since, _method, _familia_pausada
    with _lock:
        _state = state
        _familia_pausada = so_o_pedido
        _since = time.time()
        _method = method
    log.info("Estado de acesso: %s (%s)", state, method or "-")
    if state != UNLOCKED:
        # V4.5: bloqueado (ou visitante), o PC volta para o perfil principal (o dono).
        try:
            from modules import profiles

            profiles.activate_owner()
        except Exception:  # noqa: BLE001
            log.debug("Não foi possível voltar ao perfil principal", exc_info=True)
    return snapshot()


def unlock(method: str) -> dict:
    # V9.6.3: o rosto pedido para um pedido do modo família libera só aquele pedido
    return _set(UNLOCKED, method, so_o_pedido=_no_pedido.get() and familia() == "ligada")


def lock(reason: str = "manual") -> dict:
    forget_restart()  # V8.12.2: bloqueou de propósito: um reinício logo depois não pode liberar
    return _set(LOCKED, reason)


# ------------------------------------------------------------------ V8.12.2: atualizar sem pedir o rosto de novo
# Antes, a atualização reiniciava o JARVIS e ele voltava BLOQUEADO (o estado vive na memória): a central pedia a
# verificação do rosto logo depois de você mesmo ter apertado ATUALIZAR. Agora, logo antes do reinício da
# atualização, guarda que estava liberado; ao ligar de novo (em até 5 min), volta liberado. Bloqueado continua
# bloqueado, e qualquer bloqueio no meio do caminho apaga a marca.
RESUME_TTL_S = 5 * 60


_RESUME_PATH = settings.DATA_DIR / "retomar_apos_atualizar.json"


def _resume_path():
    return _RESUME_PATH


def remember_for_restart(now: Optional[float] = None) -> bool:
    """Chamado logo antes do reinício da atualização. True se a central estava liberada (e foi guardado)."""
    if _state != UNLOCKED:
        forget_restart()
        return False
    from core import safe_io

    try:
        safe_io.write_json(_resume_path(), {"at": now if now is not None else time.time(), "method": _method or ""})
        return True
    except OSError:
        log.exception("Não consegui guardar o acesso para depois da atualização")
        return False


def forget_restart() -> None:
    try:
        _resume_path().unlink(missing_ok=True)
    except OSError:
        log.warning("Não consegui apagar a marca de retomada da atualização", exc_info=True)


def resume_after_restart(now: Optional[float] = None) -> bool:
    """Ao ligar: se a atualização acabou de reiniciar com a central liberada, volta liberado. Usa a marca uma vez."""
    from core import safe_io

    path = _resume_path()
    if not path.exists():
        return False
    try:
        data = safe_io.read_json(path)
    except (OSError, ValueError):
        data = None
    forget_restart()
    at = float((data or {}).get("at") or 0) if isinstance(data, dict) else 0.0
    age = (now if now is not None else time.time()) - at
    if not (0 <= age <= RESUME_TTL_S):
        return False
    _set(UNLOCKED, "atualizacao")
    log.info("Atualização concluída: a central continua liberada (sem nova verificação).")
    return True


def enter_guest() -> dict:
    return _set(GUEST, "guest")


# ------------------------------------------------------------------ V9.6.3: modo família
# É o modo visitante (rotas pessoais fechadas, perfil do dono parado) com o que é da casa liberado. Decisão do usuário:
# a voz não identifica ninguém, então com ele ligado todo pedido é de visita até o rosto dizer de quem é.
def enter_family() -> dict:
    from core import session

    session.pending_action = None  # um "sim" de quem estava antes não vale para a próxima voz
    return _set(GUEST, "familia")


def familia() -> str:
    """"ligada", "pausada" (só para quem está dentro do pedido que mostrou o rosto) ou ""."""
    if (_state == GUEST and _method == "familia") or _de_fora():
        return "ligada"
    return "pausada" if _familia_pausada else ""


def em_pedido() -> bool:
    """Há um pedido liberado pelo rosto em andamento (o perfil dessa pessoa está ativo)."""
    return _familia_pausada


@contextmanager
def pedido_com_rosto() -> Iterator[None]:
    """Tudo o que roda aqui dentro pode ser liberado pelo rosto; ao sair, a casa volta a ser visita."""
    tok = _no_pedido.set(True)
    try:
        yield
    finally:
        _no_pedido.reset(tok)
        if _familia_pausada:
            enter_family()


def exit_guest() -> dict:
    # Sair do modo visitante volta para o bloqueio: liberar exige rosto ou PIN.
    return _set(LOCKED, "guest_exit")


def reset_for_tests(state: str = LOCKED) -> None:
    _set(state, "test")


# ------------------------------------------------------------------ política de rotas
# Rotas liberadas em QUALQUER estado (tela de bloqueio, sentinela e visitante).
# Tudo o que começa com /api e não está aqui exige acesso liberado (negação por padrão).
_PUBLIC_EXACT = {
    ("GET", "/api/health"),
    ("GET", "/api/desk/lockface"),  # V8.8.0: bloqueio do Modo Desk (aparência do robô e só CONTAGENS, nada pessoal)
    ("GET", "/api/system/update/status"),  # V6.7.2: bolinha de atualização no botão ATUALIZAR do bloqueio
    ("POST", "/api/system/optimize"),
    ("POST", "/api/system/power-off"),  # V9.6.2: ⏻ DESLIGAR no bloqueio (a rota aceita só o próprio PC)
    ("GET", "/api/system/health-check"),
    ("POST", "/api/security/claim"),  # V7.6: aparelho novo pede a própria chave (aprovada no PC)
    ("GET", "/api/security/claim"),
    ("GET", "/api/security/pending"),  # V7.6: só a tela do próprio PC (a rota confere)
  # V7.4: 🩺 DIAGNÓSTICO na tela de bloqueio (só status, nada pessoal)  # V7.2: ⚡ OTIMIZAR na tela de bloqueio (só limpa sobras de áudio)
    ("GET", "/api/integrations/spotify/track"),  # V4.2.2: a rota confere se o cartão está ligado no bloqueio
    ("GET", "/api/presence"),
    ("GET", "/api/profile"),          # devolve só has_photo quando restrito (sem nome)
    ("GET", "/api/prefs"),            # devolve só as chaves públicas quando restrito
    ("GET", "/api/access"),
    ("POST", "/api/access/lock"),
    ("GET", "/api/auth/token"),       # já é restrita ao computador local
    ("POST", "/api/auth/verify"),
    ("GET", "/api/auth/pin/status"),
    ("GET", "/api/auth/lock-key"),   # V9.4: só diz se a tecla de acesso está ligada (nunca qual é)
    ("POST", "/api/auth/lock-key/check"),  # V9.4: confere a tecla apertada no bloqueio (conta as erradas)
    ("GET", "/api/lock/avatar"),      # V9.4: avatar holográfico (a rota confere se o senhor ligou)
    ("GET", "/api/lock/background"),  # V9.6.2: foto de fundo do bloqueio (a rota confere se o senhor escolheu)
    ("POST", "/api/auth/pin"),
    ("POST", "/api/auth/device/unlock"),  # V6.0: entrar com a digital no app (chave do aparelho)
    ("POST", "/api/guest/enter"),
    ("POST", "/api/guest/exit"),
    ("POST", "/api/chat"),            # quando restrito, só responde pedidos públicos (modules/sentinel.py)
    ("GET", "/api/voice/wake/state"),  # V9.6.2: palavra "Jarvis": o ouvido lê modo e pausa (nada pessoal)
    ("POST", "/api/voice/wake"),       # V9.6.2: "Às ordens, senhor." também com a central bloqueada
    ("POST", "/api/voice/wake/end"),
    ("POST", "/api/voice/interrupt"),  # V9.6.3: "Jarvis" no meio da fala: ele se cala (só devolve se cortou)
    # V9.6.3: estado do microfone (nada pessoal) e o 🎙 do bloqueio; menos o estado, todas só aceitam este PC (routes/microfone.py)
    ("GET", "/api/voice/mic"), ("POST", "/api/voice/mic/ouvido"), ("GET", "/api/voice/mic/ordem"), ("POST", "/api/voice/mic/evento"),
    ("POST", "/api/voice/mic/espera"), ("POST", "/api/voice/mic/falar"), ("POST", "/api/voice/mic/parar"), ("GET", "/api/voice/mic/eventos"),
    ("POST", "/api/voice/wake/duck"),  # V9.6.2: baixa a música ao ouvir "Jarvis" (nada pessoal)
    ("POST", "/api/cancel"),
    ("POST", "/api/speak"),
    ("GET", "/api/weather"),
    ("GET", "/api/timers"),
    ("GET", "/api/fan/match"),
    ("POST", "/api/fan/toggle"),      # V4.4: botão do Modo Torcedor no bloqueio (só o visual do clube)
    ("POST", "/api/background"),      # V5.9.1: botão de fundo no bloqueio (só o visual)
    ("POST", "/api/lock/mic"),        # V6.5.20: microfone do bloqueio lembra se ficou ligado (só esse ajuste)
    ("GET", "/api/audio"),            # V6.5.8: botão de áudio do bloqueio (caixa de som e microfone do PC)
    ("POST", "/api/audio"),
    ("POST", "/api/audio/test"),
    ("GET", "/api/mobile"),           # V4.5: página de download do app Android (sem token, sem dados)
    ("GET", "/api/mobile/app.apk"),
    ("GET", "/api/mobile/certificado"),  # V7.7: certificado do https (público, sem dados)
    ("GET", "/api/mobile/certificado.crt"),
    ("GET", "/api/mobile/info"),      # QR de download da Sentinela
    ("GET", "/api/mobile/notifications"),  # avisos do celular pareado (a rota exige a chave sempre)
    ("GET", "/api/mobile/intruder-photo"),  # V9.6.2: foto do aviso de intruso (a rota exige a chave sempre)
    ("POST", "/api/mobile/pair-pin"),  # parear o app com o PIN do dono (limite de tentativas do PIN)
    ("GET", "/api/profiles/lock-info"),  # V4.5: só se dá para criar perfil e se pede PIN (sem nomes)
    ("POST", "/api/profiles"),        # criar pessoa nova pelo bloqueio (exige o PIN do dono, se houver)
    ("GET", "/api/water"),            # cartão "água de hoje" da tela de bloqueio
    ("GET", "/api/lock/status"),      # V5.6.1: cartão de sistemas do bloqueio (sem nada pessoal)
    ("GET", "/api/hud"),              # V9.6.3: HUD da segunda tela (bloqueada: só relógio e clima; modules/hud.py filtra)
    ("GET", "/api/lock/public-info"),  # V5.8: cotações e manchete do bloqueio (informação pública)
    ("POST", "/api/health/biometrics"),  # recebimento do relógio (Android Sync) não pode quebrar
    ("POST", "/api/system/update"),   # botão ATUALIZAR do bloqueio (a rota aceita só o próprio PC)
    ("GET", "/api/alarms/ringing"),   # V5.1: alarme tocando (sem o rótulo)
    ("POST", "/api/alarms/stop"),     # PARAR e SONECA funcionam com a central bloqueada
    ("POST", "/api/alarms/snooze"),
}
_PUBLIC_PREFIX = (
    ("POST", "/api/security/pending/"),  # V7.6: PERMITIR/RECUSAR na tela do PC, mesmo bloqueada (só local)
    ("GET", "/api/integrations/google-calendar/callback"),  # o estado OAuth já protege
    ("GET", "/api/integrations/spotify/callback"),
)
# Extras do modo visitante: controles de música.
_GUEST_EXTRA = {
    ("GET", "/api/hoje"),  # V9.6.3: tela Hoje (em visita, a rota devolve só clima e lista da casa)
    ("GET", "/api/integrations/spotify/status"),
    ("GET", "/api/integrations/spotify/now-playing"),
    ("POST", "/api/integrations/spotify/control"),
}
# Exceção: trocar a foto bloqueado só vale quando NÃO há PIN (senão vira atalho para burlar o rosto).
_PROFILE_WRITE = ("POST", "/api/profile")


def is_allowed(method: str, path: str, state: Optional[str] = None) -> bool:
    """Diz se a rota pode ser usada no estado informado (padrão: estado efetivo atual)."""
    state = state or effective_state()
    method = method.upper()
    if not path.startswith("/api"):
        return True
    if state == UNLOCKED:
        return True
    key = (method, path.rstrip("/") or "/")
    if method == "GET" and path.startswith("/api/fan/logo"):
        return True
    if key in _PUBLIC_EXACT:
        return True
    if any(method == m and path.startswith(p) for m, p in _PUBLIC_PREFIX):
        return True
    if state == GUEST and key in _GUEST_EXTRA:
        return True
    if state == GUEST and key == ("GET", "/api/familia") and familia() == "ligada":
        return True  # V9.6.3: só o que é da casa
    if key == _PROFILE_WRITE and state == LOCKED:
        from modules import lock_pin
        return not lock_pin.has_pin()
    return False


def denial_detail(state: Optional[str] = None) -> dict:
    state = state or effective_state()
    if state == GUEST:
        return {"detail": "Recurso indisponível no modo visitante.", "code": "guest"}
    return {"detail": "Central bloqueada. Faça o escaneamento facial ou use o PIN.", "code": "locked"}
