"""V9.6.2: rotas do primeiro uso guiado (modules/primeiro_uso.py).

Tudo exige a central liberada (o middleware de segurança cuida: nenhuma destas rotas é pública). As que gravam uma
chave também exigem o pedido feito no próprio PC, como a chave do Cérebro: a chave nunca passa pela rede de casa.
A resposta nunca traz a chave de volta (só "conectada"/"guardada").
"""
from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from core import runtime
from modules import access, primeiro_uso

log = logging.getLogger("jarvis.setup")
router = APIRouter()


class PassoRequest(BaseModel):
    passo: str
    estado: str


class NomeRequest(BaseModel):
    nome: str


class IaRequest(BaseModel):
    provedor: str
    chave: str


class AppOAuthRequest(BaseModel):
    servico: str
    client_id: str
    client_secret: str


class AbrirRequest(BaseModel):
    valor: str


class RefazerRequest(BaseModel):
    passo: str | None = None


def _so_no_pc(request: Request) -> None:
    if not runtime.is_local_conn(request) or access.is_restricted():
        raise HTTPException(status_code=403, detail="Isso só pode ser feito no próprio PC, com a central liberada.")


@router.get("/api/setup/status")
async def setup_status() -> dict:
    return await asyncio.to_thread(primeiro_uso.status)


@router.post("/api/setup/passo")
async def setup_passo(req: PassoRequest) -> dict:
    try:
        return await asyncio.to_thread(primeiro_uso.marcar, req.passo, req.estado)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/api/setup/nome")
async def setup_nome(req: NomeRequest) -> dict:
    try:
        nome = await asyncio.to_thread(primeiro_uso.salvar_nome, req.nome)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await asyncio.to_thread(primeiro_uso.marcar, "nome", "feito")
    return {"nome": nome}


@router.post("/api/setup/ia")
async def setup_ia(req: IaRequest, request: Request) -> dict:
    """Confere o formato, testa a chave na hora e guarda no cofre (só no próprio PC)."""
    _so_no_pc(request)
    try:
        out = await asyncio.to_thread(primeiro_uso.salvar_ia, req.provedor, req.chave)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="IA desconhecida.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - cofre/disco: frase calma, detalhe no log
        log.exception("Primeiro uso: falha ao guardar a chave da IA")
        raise HTTPException(status_code=500, detail="Não consegui guardar a chave agora. Tente de novo.") from exc
    await asyncio.to_thread(primeiro_uso.marcar, "ia", "feito")
    return out


@router.post("/api/setup/app-oauth")
async def setup_app_oauth(req: AppOAuthRequest, request: Request) -> dict:
    _so_no_pc(request)
    try:
        return await asyncio.to_thread(primeiro_uso.salvar_app_oauth, req.servico, req.client_id, req.client_secret)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Serviço desconhecido.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.exception("Primeiro uso: falha ao guardar o app OAuth")
        raise HTTPException(status_code=500, detail="Não consegui guardar agora. Tente de novo.") from exc


@router.post("/api/setup/proteger-chaves")
async def setup_proteger(request: Request) -> dict:
    """Move as chaves que ainda estão em texto puro no .env para o cofre."""
    _so_no_pc(request)
    try:
        movidas = await asyncio.to_thread(primeiro_uso.proteger_env)
    except Exception as exc:  # noqa: BLE001
        log.exception("Primeiro uso: falha ao mover as chaves do .env para o cofre")
        raise HTTPException(status_code=500, detail="Não consegui guardar as chaves no cofre agora.") from exc
    return {"movidas": movidas}


@router.post("/api/setup/concluir")
async def setup_concluir() -> dict:
    return await asyncio.to_thread(primeiro_uso.concluir)


@router.post("/api/setup/refazer")
async def setup_refazer(req: RefazerRequest | None = None) -> dict:
    try:
        return await asyncio.to_thread(primeiro_uso.refazer, req.passo if req else None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/setup/abrir-ao-entrar")
async def setup_abrir_status() -> dict:
    """V9.6.2: o que abre ao entrar no Windows (nada, a central ou o app com a ilha)."""
    return await asyncio.to_thread(primeiro_uso.abrir_ao_entrar)


@router.post("/api/setup/abrir-ao-entrar")
async def setup_abrir(req: AbrirRequest, request: Request) -> dict:
    if not runtime.is_local_conn(request):
        raise HTTPException(status_code=403, detail="Isso só pode ser mudado no próprio PC.")
    try:
        return await asyncio.to_thread(primeiro_uso.salvar_abrir_ao_entrar, req.valor)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
