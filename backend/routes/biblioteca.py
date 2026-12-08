"""V9.6.2: BIBLIOTECA DE PDFs na central e no Modo Desk. Ver modules/biblioteca_pdf.py e skills/biblioteca_pdf.py.

GET    /api/biblioteca                       livros
POST   /api/biblioteca/guardar               guarda o PDF aberto no leitor
GET    /api/biblioteca/{id}/arquivo          o PDF (para o pdf.js desenhar as páginas)
POST   /api/biblioteca/{id}/abrir {pagina?}  abre no leitor (sem enviar o arquivo de novo)
DELETE /api/biblioteca/{id}
POST   /api/biblioteca/perguntar {pergunta, livro_id?}
GET    /api/biblioteca/marcacoes?livro_id=   | POST /api/biblioteca/marcacoes {livro_id, pagina, trecho?, rotulo?}
DELETE /api/biblioteca/marcacoes/{id}
GET    /api/biblioteca/criacoes              | POST /api/biblioteca/criacoes {pedido, livro_id}
POST   /api/biblioteca/criacoes/{id}/mudar {pedido} | POST /api/biblioteca/criacoes/{id}/versao {indice}
DELETE /api/biblioteca/criacoes/{id}
Nenhuma é pública: com a central bloqueada, o middleware recusa (os livros podem ter dado pessoal).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from core import runtime
from modules import biblioteca_pdf as lib
from modules import leitor_pdf

log = logging.getLogger("jarvis.biblioteca")
router = APIRouter()
AI_TIMEOUT_S = 100.0  # criar/mudar com a IA (a pergunta tem prazo menor)


class OpenRequest(BaseModel):
    pagina: int = 1


class AskRequest(BaseModel):
    pergunta: str = Field(min_length=2, max_length=500)
    livro_id: Optional[str] = None


class MarkRequest(BaseModel):
    livro_id: str
    pagina: int
    trecho: str = ""
    rotulo: str = ""


class CreateRequest(BaseModel):
    pedido: str = Field(min_length=3, max_length=500)
    livro_id: str


class ChangeRequest(BaseModel):
    pedido: str = Field(min_length=2, max_length=500)


class VersionRequest(BaseModel):
    indice: int


def _bad(err: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(err))


async def _ai(fn, *args, timeout: float = AI_TIMEOUT_S):
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn, *args), timeout=timeout)
    except asyncio.TimeoutError as err:
        log.warning("A biblioteca passou de %.0f s em %s", timeout, fn.__name__)
        raise HTTPException(status_code=504, detail="Demorou demais, senhor. Tente de novo em instantes.") from err
    except lib.LibraryError as err:
        raise _bad(err) from err


@router.get("/api/biblioteca")
async def library_list() -> dict:
    return {"livros": await asyncio.to_thread(lib.books), "aberto": leitor_pdf.state().get("livro_id")}


@router.post("/api/biblioteca/guardar")
async def library_save() -> dict:
    try:
        book, new = await leitor_pdf.save_to_library()
    except (leitor_pdf.PdfError, lib.LibraryError) as err:
        raise _bad(err) from err
    return {"livro": book, "novo": new}


@router.get("/api/biblioteca/marcacoes")
async def marks_list(livro_id: Optional[str] = None) -> dict:
    return {"marcacoes": await asyncio.to_thread(lib.marks, livro_id)}


@router.post("/api/biblioteca/marcacoes")
async def marks_add(req: MarkRequest) -> dict:
    try:
        mark = await asyncio.to_thread(lib.add_mark, req.livro_id, req.pagina, req.trecho, req.rotulo)
    except lib.LibraryError as err:
        raise _bad(err) from err
    await runtime.manager.broadcast({"type": "biblioteca_mudou", "livro_id": req.livro_id})
    return {"marcacao": mark}


@router.delete("/api/biblioteca/marcacoes/{mark_id}")
async def marks_remove(mark_id: str) -> dict:
    if not await asyncio.to_thread(lib.remove_mark, mark_id):
        raise HTTPException(status_code=404, detail="Marcação não encontrada.")
    return {"ok": True}


@router.post("/api/biblioteca/perguntar")
async def library_ask(req: AskRequest) -> dict:
    return await _ai(lib.ask, req.pergunta, req.livro_id, timeout=45.0)


@router.get("/api/biblioteca/criacoes")
async def creations_list() -> dict:
    return {"criacoes": await asyncio.to_thread(lib.creations)}


@router.post("/api/biblioteca/criacoes")
async def creations_add(req: CreateRequest) -> dict:
    return {"criacao": await _ai(lib.create, req.pedido, req.livro_id)}


@router.post("/api/biblioteca/criacoes/{cid}/mudar")
async def creations_change(cid: str, req: ChangeRequest) -> dict:
    return {"criacao": await _ai(lib.improve, cid, req.pedido)}


@router.post("/api/biblioteca/criacoes/{cid}/versao")
async def creations_version(cid: str, req: VersionRequest) -> dict:
    try:
        return {"criacao": await asyncio.to_thread(lib.set_version, cid, req.indice)}
    except lib.LibraryError as err:
        raise _bad(err) from err


@router.delete("/api/biblioteca/criacoes/{cid}")
async def creations_remove(cid: str) -> dict:
    if not await asyncio.to_thread(lib.remove_creation, cid):
        raise HTTPException(status_code=404, detail="Criação não encontrada.")
    return {"ok": True}


# As rotas com {id} ficam por último, para não engolirem "marcacoes", "criacoes" etc.
@router.get("/api/biblioteca/{book_id}/arquivo")
async def library_file(book_id: str) -> FileResponse:
    path = await asyncio.to_thread(lib.book_file, book_id)
    if not path:
        raise HTTPException(status_code=404, detail="Livro não encontrado.")
    return FileResponse(path, media_type="application/pdf", headers={"Cache-Control": "private, max-age=86400"})


@router.post("/api/biblioteca/{book_id}/abrir")
async def library_open(book_id: str, req: Optional[OpenRequest] = None) -> dict:
    try:
        info = await leitor_pdf.open_saved(book_id, req.pagina if req else 1)
    except leitor_pdf.PdfError as err:
        raise HTTPException(status_code=404, detail=str(err)) from err
    return {**info, "texto": leitor_pdf.page_text(info.get("pagina") or 1)}


@router.delete("/api/biblioteca/{book_id}")
async def library_remove(book_id: str) -> dict:
    if not await asyncio.to_thread(lib.remove_book, book_id):
        raise HTTPException(status_code=404, detail="Livro não encontrado.")
    if leitor_pdf.state().get("livro_id") == book_id:
        await leitor_pdf.close_pdf()
    await runtime.manager.broadcast({"type": "biblioteca_mudou", "livro_id": book_id})
    return {"ok": True}
