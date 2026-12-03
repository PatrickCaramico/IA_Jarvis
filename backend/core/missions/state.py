"""V9.6.2: estado das Missões do JARVIS em data/missoes_jarvis.json (gravação segura com safe_io).

O arquivo guarda a missão atual ("current") e as últimas concluídas ("history"). É ele que permite retomar a
missão (ou avisar que ela parou) quando o JARVIS reinicia no meio.

Obs.: o nome NÃO é data/missoes.json porque esse arquivo já é das missões diárias do Modo Desk
(modules/desk_missions.py); usar o mesmo nome apagaria a ofensiva do usuário.
"""
from __future__ import annotations

import logging
import threading
from typing import Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.missions")

_PATH = settings.DATA_DIR / "missoes_jarvis.json"
HISTORY_KEEP = 10
_lock = threading.RLock()

# Situação da missão
PLANNED, RUNNING, PAUSED, WAITING, DONE, FAILED, CANCELED, STOPPED = (
    "planejada", "rodando", "pausada", "esperando_sim", "concluida", "falhou", "cancelada", "parada")
ACTIVE = {PLANNED, RUNNING, PAUSED, WAITING, STOPPED}
# Situação de cada passo
S_PENDING, S_RUNNING, S_WAITING, S_OK, S_FAILED, S_SKIPPED, S_INTERRUPTED = (
    "pendente", "rodando", "esperando_sim", "ok", "falhou", "pulado", "interrompido")


def _empty() -> dict:
    return {"current": None, "history": []}


def load() -> dict:
    with _lock:
        try:
            data = safe_io.read_json(_PATH)
        except FileNotFoundError:
            return _empty()
        except (OSError, ValueError):
            log.exception("Não consegui ler %s; começo sem missão guardada", _PATH)
            return _empty()
        if not isinstance(data, dict):
            return _empty()
        data.setdefault("current", None)
        data.setdefault("history", [])
        return data


def current() -> Optional[dict]:
    cur = load().get("current")
    return cur if isinstance(cur, dict) else None


def save(mission: Optional[dict]) -> None:
    """Grava a missão como a atual. Terminada (concluída, falhou, cancelada) vai para o histórico."""
    with _lock:
        data = load()
        if mission is not None and mission.get("status") not in ACTIVE:
            hist = [m for m in data.get("history", []) if m.get("id") != mission.get("id")]
            data["history"] = ([mission] + hist)[:HISTORY_KEEP]
            if (data.get("current") or {}).get("id") == mission.get("id"):
                data["current"] = None
        else:
            data["current"] = mission
        safe_io.write_json(_PATH, data)


def last_finished() -> Optional[dict]:
    hist = load().get("history") or []
    return hist[0] if hist else None
