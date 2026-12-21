"""V9.6.3: rotas do histórico de ações (aba 🕘 HISTÓRICO da Central de Agentes).

- GET  /api/acoes?q=&erros=&dias=&leitura=   lista (mais recentes primeiro), com busca e filtro de erro
- POST /api/acoes/{id}/desfazer              desfaz de verdade (devolve os dados como estavam)
- GET/POST /api/acoes/config                 retenção do histórico antigo ({"retencao_dias": 30})

Exigem a central liberada (modules/access.py nega por padrão as rotas que não estão na lista pública).
"""
from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from modules import acoes, prefs

router = APIRouter()


class ConfigRequest(BaseModel):
    retencao_dias: int = Field(ge=1, le=365)


@router.get("/api/acoes")
async def listar(q: str = "", erros: bool = False, dias: Optional[int] = None, leitura: bool = False) -> dict:
    itens = await asyncio.to_thread(acoes.lista, dias, erros, q[:80], leitura, 300)
    return {"acoes": itens, "retencao_dias": acoes.retencao()}


@router.post("/api/acoes/{ident}/desfazer")
async def desfazer(ident: str) -> dict:
    ok, fala = await asyncio.to_thread(acoes.desfazer, ident[:20])
    return {"ok": ok, "mensagem": fala}


@router.get("/api/acoes/config")
async def ver_config() -> dict:
    return {"retencao_dias": acoes.retencao()}


@router.post("/api/acoes/config")
async def mudar_config(req: ConfigRequest) -> dict:
    await asyncio.to_thread(prefs.update, acoes_retencao_dias=req.retencao_dias)
    saiu = await asyncio.to_thread(acoes.podar)
    return {"retencao_dias": acoes.retencao(), "apagadas": saiu}
