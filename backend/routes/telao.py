"""Os cartões do JARVIS na segunda tela (V9.6.8, modules/telao.py). Só este PC, com a central liberada."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException

from modules import telao

router = APIRouter()


@router.get("/api/telao")
async def ver(olhando: int = 0, na_tela: bool = False) -> dict:
    return telao.para_tela(olhando, na_tela)


@router.get("/api/telao/esperar")
async def esperar(tenho: int = 0) -> dict:
    """A página da ilha espera aqui: o pedido de janela chega na hora em que nasce (ou acaba), sem consulta repetida."""
    return {"pedido": await telao.esperar_mudar(tenho)}


@router.get("/api/telao/situacao")
async def situacao() -> dict:
    return await asyncio.wait_for(asyncio.to_thread(telao.situacao), timeout=8)


@router.post("/api/telao/{acao}")
async def agir(acao: str) -> dict:
    if acao == "jogar":
        motivo = await telao.jogar()
        return {"ok": not motivo, "motivo": telao.MOTIVOS.get(motivo, "não há briefing passando agora" if motivo else "")}
    if acao not in {"trazer", "fechar"}:
        raise HTTPException(status_code=404, detail="Ação desconhecida.")
    return {"ok": await telao.fechar("trazido" if acao == "trazer" else "fechado"), "motivo": ""}
