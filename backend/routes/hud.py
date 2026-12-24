"""HUD do segundo monitor (V9.6.3). A regra do que pode aparecer fica em modules/hud.py."""
from __future__ import annotations

from fastapi import APIRouter

from modules import hoje, hud

router = APIRouter()


@router.get("/api/hud")
async def get_hud() -> dict:
    """O que a tela ambiente desenha agora. Pública porque com a central bloqueada devolve só o relógio e o clima."""
    return await hud.para_tela()


@router.get("/api/hoje")
async def get_hoje() -> dict:
    """Os cartões da tela Hoje (V9.6.3). Em visita ou no modo família, só o clima e o que é da casa (modules/hoje.py)."""
    return await hoje.para_tela()
