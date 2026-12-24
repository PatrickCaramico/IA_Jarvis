"""V6.5.4: a fila de avisos do celular fica em disco.

Antes ficava só na memória: cada reinício do JARVIS (toda atualização publicada reinicia) apagava os
avisos que o celular ainda não tinha buscado — e as notícias já marcadas como avisadas nunca chegavam.
"""
from __future__ import annotations

import logging

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.phone_feed")

_PATH = settings.DATA_DIR / "avisos_celular.json"
KEEP = 50


def load() -> list[dict]:
    try:
        data = safe_io.read_json(_PATH)
        return [d for d in data if isinstance(d, dict) and isinstance(d.get("id"), int)][-KEEP:]
    except (OSError, ValueError, TypeError):
        return []


def save(items) -> None:
    try:
        _PATH.parent.mkdir(parents=True, exist_ok=True)
        safe_io.write_json(_PATH, list(items)[-KEEP:])
    except OSError as exc:
        log.warning("Não consegui guardar os avisos do celular: %s", exc)
