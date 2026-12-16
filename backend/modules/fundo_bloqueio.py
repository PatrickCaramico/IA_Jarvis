"""V9.6.2: foto de fundo da tela de bloqueio (Configurações › Bloqueio › APARÊNCIA › Fundo: foto).

O usuário pediu para deixar a tela de bloqueio "com a cara dele". A imagem enviada é decodificada e regravada como
JPEG (no máximo 1920 px de largura): assim só uma imagem de verdade chega ao disco, nunca o arquivo como veio. Fica
só no PC, em data/fundo_bloqueio.jpg.
"""
from __future__ import annotations

import base64
import logging
from pathlib import Path
from typing import Optional

from config import settings

log = logging.getLogger("jarvis.fundo_bloqueio")

_PATH: Path = settings.DATA_DIR / "fundo_bloqueio.jpg"
MAX_BYTES = 8 * 1024 * 1024
MAX_WIDTH = 1920


def path() -> Optional[Path]:
    return _PATH if _PATH.exists() else None


def decode_data_url(data: str) -> bytes:
    """'data:image/png;base64,....' ou só o base64 → bytes. ValueError se não for base64 válido."""
    if not isinstance(data, str) or not data:
        raise ValueError("Imagem vazia.")
    if data.startswith("data:"):
        _, _, data = data.partition(",")
    raw = base64.b64decode(data, validate=False)
    if not raw:
        raise ValueError("Imagem vazia.")
    if len(raw) > MAX_BYTES:
        raise ValueError("Imagem grande demais (máximo 8 MB).")
    return raw


def save(raw: bytes) -> Path:
    """Decodifica, reduz e grava como JPEG. ValueError se não for uma imagem."""
    import cv2
    import numpy as np

    img = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("O arquivo não é uma imagem.")
    h, w = img.shape[:2]
    if w > MAX_WIDTH:
        img = cv2.resize(img, (MAX_WIDTH, max(1, round(h * MAX_WIDTH / w))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 86])
    if not ok:
        raise ValueError("Não consegui converter a imagem.")
    _PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = _PATH.with_suffix(".tmp")
    tmp.write_bytes(buf.tobytes())
    tmp.replace(_PATH)  # troca atômica: o bloqueio nunca lê meia imagem
    return _PATH


def remove() -> bool:
    if _PATH.exists():
        _PATH.unlink()
        return True
    return False
