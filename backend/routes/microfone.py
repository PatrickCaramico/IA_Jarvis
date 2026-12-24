"""V9.6.3: rotas do microfone do PC (estado, falar sem chamar e a conversa com o ouvido). Só o estado sai deste PC."""
from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from core import runtime
from modules import access, microfone

log = logging.getLogger("jarvis.microfone")
router = APIRouter(tags=["microfone"])


def so_neste_pc(request: Request) -> None:
    if not runtime.is_local_conn(request):
        raise HTTPException(status_code=403, detail="O microfone do PC só abre pelo próprio PC.")


class Relato(BaseModel):
    estado: str
    motivo: str = ""
    cpu: float | None = None
    nome: str = ""


class Evento(BaseModel):
    id: str
    tipo: str
    texto: str = ""
    conf: float | None = None


class Parar(BaseModel):
    id: str
    descartar: bool = False


@router.get("/api/voice/mic")
async def estado(request: Request) -> dict:
    aqui = runtime.is_local_conn(request)
    s = microfone.situacao()
    return {**(s if aqui else microfone.para_fora(s)), "neste_pc": aqui}  # a tela sabe se o 🎙 daqui é o do PC


@router.post("/api/voice/mic/ouvido", dependencies=[Depends(so_neste_pc)])
async def relato(req: Relato) -> dict:
    if req.estado not in microfone.ESTADOS_DO_OUVIDO:
        raise HTTPException(status_code=422, detail="estado inválido")
    microfone.relatar(req.estado, req.motivo, req.cpu, req.nome)
    await microfone.avisar_telas()
    from modules import prefs

    # V9.6.3: o microfone escolhido vai só para o ouvido; o nome do aparelho saiu das preferências públicas
    return {"status": "ok", "aparelho": (await asyncio.to_thread(prefs.get_all)).get("voice_input_device") or ""}


@router.get("/api/voice/mic/ordem", dependencies=[Depends(so_neste_pc)])
async def ordem(depois: int = 0) -> dict:
    return await microfone.ordem(depois)


@router.post("/api/voice/mic/evento", dependencies=[Depends(so_neste_pc)])
async def evento(req: Evento) -> dict:
    if req.tipo not in ("ouvindo", "parcial", "texto", "erro", "fim"):
        raise HTTPException(status_code=422, detail="tipo inválido")
    return {"aceito": microfone.evento(req.id, req.tipo, req.texto, req.conf)}


class Espera(BaseModel):
    ligada: bool


@router.post("/api/voice/mic/espera")
async def espera(req: Espera) -> dict:
    """O botão das telas. Desligar vale sempre; ligar, só com a central liberada."""
    if req.ligada and access.effective_state() != access.UNLOCKED:
        raise HTTPException(status_code=403, detail="Libere a central para ligar a espera pelo nome.")
    return await microfone.mudar_modo("palavra" if req.ligada else "botao")


@router.post("/api/voice/mic/falar", dependencies=[Depends(so_neste_pc)])
async def falar() -> dict:
    from core import speech

    try:
        await speech.cortar_por_voz()  # ele para de falar: o microfone não ouve a própria voz
    except Exception:  # noqa: BLE001 - não deixa o senhor sem o botão
        log.exception("Não consegui calar a fala ao abrir o microfone")
    try:
        return {"id": microfone.falar()}
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None


@router.post("/api/voice/mic/parar", dependencies=[Depends(so_neste_pc)])
async def parar(req: Parar) -> dict:
    return {"status": "ok" if microfone.parar(req.id, req.descartar) else "nada"}


@router.get("/api/voice/mic/eventos", dependencies=[Depends(so_neste_pc)])
async def eventos(id: str) -> dict:  # noqa: A002
    return await microfone.eventos(id)
