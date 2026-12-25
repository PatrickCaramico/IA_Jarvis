"""V9.6.5: o calendário na tela. Nenhuma rota é pública; com visita, só as festas saem (modules/calendario.py)."""
from __future__ import annotations

import asyncio
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from core import voice_route
from modules import calendario

router = APIRouter(prefix="/api/calendario")


class EventoIn(BaseModel):
    titulo: str = Field(max_length=120)
    dia: date
    hora: str = Field(default="", pattern=r"^(?:(?:[01]\d|2[0-3]):[0-5]\d)?$")  # vazio: o dia todo
    minutos: int = Field(default=60, ge=5, le=1440)
    local: str = Field(default="", max_length=200)


@router.get("")
async def ver(de: date, ate: date, forcar: bool = False) -> dict:
    try:
        return await asyncio.to_thread(calendario.montar, de, ate, forcar, voice_route.is_remote())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/preparar")
async def preparar(req: EventoIn) -> dict:
    """Só monta a prévia. Quem salva é o senhor, na página do Google."""
    if await asyncio.to_thread(calendario.reservado):
        raise HTTPException(status_code=403, detail="Com visita, a agenda não abre.")
    try:
        return await asyncio.to_thread(calendario.preparar, req.titulo, req.dia, req.hora, req.minutos, req.local)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
