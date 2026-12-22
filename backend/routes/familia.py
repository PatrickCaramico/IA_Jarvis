"""V9.6.3: o que é da casa, para a tela do Modo Família (só leitura; mudar é pela voz ou pela conversa)."""

import asyncio

from fastapi import APIRouter

from modules import familia

router = APIRouter()


@router.get("/api/familia")
async def da_casa() -> dict:
    return await asyncio.to_thread(familia.para_tela)
