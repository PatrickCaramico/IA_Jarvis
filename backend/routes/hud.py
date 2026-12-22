"""HUD do segundo monitor (V9.6.3). A regra do que pode aparecer fica em modules/hud.py."""
from __future__ import annotations

from fastapi import APIRouter

from modules import hud

router = APIRouter()


@router.get("/api/hud")
async def get_hud() -> dict:
    """O que a tela ambiente desenha agora. Pública porque com a central bloqueada devolve só o relógio e o clima."""
    return await hud.para_tela()
