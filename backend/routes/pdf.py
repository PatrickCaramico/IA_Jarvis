"""V9.6.2: leitor de PDF da conversa (central e Modo Desk). Ver modules/leitor_pdf.py.

POST /api/pdf/abrir?nome=...   corpo = bytes do PDF (application/pdf) -> estado + texto da 1ª página
POST /api/pdf/ler    {pagina?} começa/continua a leitura em voz alta
POST /api/pdf/resumo           resumo com os principais assuntos (a IA; preparado durante a leitura)
POST /api/pdf/parar            para (a posição fica guardada)
POST /api/pdf/fechar           esquece o PDF
GET  /api/pdf/estado
GET  /api/pdf/pagina/{n}       texto de uma página (para a tela mostrar)

As rotas não são públicas: com a central bloqueada, o middleware recusa (o PDF pode ter dado pessoal).
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from modules import leitor_pdf

log = logging.getLogger("jarvis.pdf")
router = APIRouter()


class ReadRequest(BaseModel):
    pagina: Optional[int] = None


def _fail(err: leitor_pdf.PdfError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(err))


@router.post("/api/pdf/abrir")
async def pdf_open(request: Request, nome: str = "documento.pdf") -> dict:
    size = int(request.headers.get("content-length") or 0)
    if size > leitor_pdf.MAX_BYTES:
        raise _fail(leitor_pdf.PdfError("Esse PDF é grande demais, senhor. O limite é de 40 MB."))
    data = await request.body()
    try:
        info = await leitor_pdf.open_pdf(nome, data)
    except leitor_pdf.PdfError as err:
        raise _fail(err) from err
    return {**info, "texto": leitor_pdf.page_text(1)}


@router.post("/api/pdf/ler")
async def pdf_read(req: Optional[ReadRequest] = None) -> dict:
    try:
        return await leitor_pdf.read(req.pagina if req else None)
    except leitor_pdf.PdfError as err:
        raise _fail(err) from err


@router.post("/api/pdf/resumo")
async def pdf_summary() -> dict:
    if not leitor_pdf.is_open():
        raise HTTPException(status_code=400, detail="Nenhum PDF aberto, senhor.")
    result = await leitor_pdf.summary()
    if not result:
        raise HTTPException(status_code=503, detail="Não consegui preparar o resumo agora, senhor. Tente de novo em instantes.")
    return result


@router.post("/api/pdf/parar")
async def pdf_stop() -> dict:
    await leitor_pdf.stop()
    return leitor_pdf.state()


@router.post("/api/pdf/fechar")
async def pdf_close() -> dict:
    await leitor_pdf.close_pdf()
    return leitor_pdf.state()


@router.get("/api/pdf/estado")
async def pdf_state() -> dict:
    return leitor_pdf.state()


@router.get("/api/pdf/pagina/{n}")
async def pdf_page(n: int) -> dict:
    if not leitor_pdf.is_open():
        raise HTTPException(status_code=404, detail="Nenhum PDF aberto.")
    return {"pagina": n, "texto": leitor_pdf.page_text(n)}
