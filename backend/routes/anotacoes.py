"""V9.6.3: rotas do segundo cérebro (aba 🧩 CÉREBRO da Central de Agentes). Exigem a central liberada.

- GET    /api/notas?q=                 notas (com as ligadas) e os assuntos
- POST   /api/notas                    {texto, assunto?}
- PATCH  /api/notas/{id}               {texto?, assunto?}
- POST   /api/notas/{id}/ligar         {outra, junto}
- DELETE /api/notas/{id}
"""
from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from modules import anotacoes

router = APIRouter()


class NotaIn(BaseModel):
    texto: str
    assunto: str = ""


class MudaIn(BaseModel):
    texto: Optional[str] = None
    assunto: Optional[str] = None


class LigaIn(BaseModel):
    outra: int
    junto: bool = True


def _tudo(q: str = "") -> dict:
    todas = anotacoes.listar()
    notas = anotacoes.buscar(q) if q.strip() else todas
    return {"notas": [{**n, "relacionadas": [{"id": r["id"], "texto": r["texto"][:120], "manual": r["manual"], "comum": r["comum"][:4]}
                                             for r in anotacoes.relacionadas(n, todas)]} for n in notas[:300]],
            "assuntos": [{"nome": a, "notas": k} for a, k in anotacoes.assuntos()], "total": len(todas)}


async def _executar(fn, *args) -> dict:
    try:
        feito = await asyncio.to_thread(fn, *args)
    except anotacoes.Recusada as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not feito:
        raise HTTPException(status_code=404, detail="Essa nota não existe mais.")
    return await asyncio.to_thread(_tudo)


@router.get("/api/notas")
async def listar(q: str = "") -> dict:
    return await asyncio.to_thread(_tudo, q[:80])


@router.post("/api/notas")
async def criar(req: NotaIn) -> dict:
    return await _executar(anotacoes.adicionar, req.texto, req.assunto)


@router.patch("/api/notas/{ident}")
async def mudar(ident: int, req: MudaIn) -> dict:
    return await _executar(anotacoes.mudar, ident, req.texto, req.assunto)


@router.post("/api/notas/{ident}/ligar")
async def ligar(ident: int, req: LigaIn) -> dict:
    return await _executar(anotacoes.ligar, ident, req.outra, req.junto)


@router.delete("/api/notas/{ident}")
async def apagar(ident: int) -> dict:
    return await _executar(anotacoes.apagar, {ident})
