"""V9.6.2: rotas da tela "O que eu sei de você" (Configurações).

Nenhuma é pública: com a central bloqueada ou no modo visitante, o middleware de acesso (modules/access.py)
recusa antes de chegar aqui. O celular segue as mesmas regras de hoje (chave do aparelho + central liberada).

- GET    /api/perfil?q=...               fatos por categoria, bloqueios, pendências e o estado das sugestões
- POST   /api/perfil                     {texto, categoria?} anota um fato (vale como dito pelo senhor)
- PATCH  /api/perfil/{id}                {texto?, categoria?} corrige (vale como confirmação)
- POST   /api/perfil/{id}/confirmar      "está certo" (confiança 1, data de hoje)
- DELETE /api/perfil/{id}                apaga
- POST   /api/perfil/{id}/bloquear       apaga e "não guardar mais isso"
- POST   /api/perfil/bloqueios           {texto} bloqueia um assunto
- DELETE /api/perfil/bloqueios/{id}      libera o assunto de novo
- PATCH  /api/perfil/{id}/ajustes        {validade?, privada?, tipo?} (V9.6.3; não conta como confirmação)
- GET    /api/perfil/exportar            tudo o que está guardado, em JSON (V9.6.3)
- POST   /api/perfil/apagar-tudo         {confirmar: "APAGAR TUDO"} apaga tudo, sem volta (V9.6.3)
- POST   /api/perfil/apagar-lote         {ids, confirmar: quantas} apaga exatamente as que a prévia mostrou (V9.6.3)
- POST   /api/perfil/sugestoes           {ligado} liga/desliga as sugestões proativas (ligar limpa os "nunca")
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from modules import perfil_vivo

log = logging.getLogger("jarvis.routes.perfil")
router = APIRouter()


class FactIn(BaseModel):
    texto: str
    categoria: Optional[str] = None


class FactPatch(BaseModel):
    texto: Optional[str] = None
    categoria: Optional[str] = None


class AjusteIn(BaseModel):
    validade: Optional[dict] = None
    privada: Optional[bool] = None
    tipo: Optional[str] = None


class ApagarTudoIn(BaseModel):
    confirmar: str


class LoteIn(BaseModel):
    ids: list[str]
    confirmar: int


class BlockIn(BaseModel):
    texto: str


class ProactiveIn(BaseModel):
    ligado: bool


def _snapshot(q: str = "") -> dict:
    perfil_vivo.refresh_pendings()
    state = perfil_vivo.proactive_state()
    return {
        "categorias": [{"id": k, "rotulo": v[0], "icone": v[1]} for k, v in perfil_vivo.CATEGORIES.items()],
        "tipos": [{"id": k, "rotulo": v} for k, v in perfil_vivo.TIPOS.items()],
        "grupos": [{**g, "fatos": [{**f, "vencida": perfil_vivo.vencida(f)} for f in g["fatos"]]}
                   for g in perfil_vivo.grouped(q)],
        "total": len(perfil_vivo.facts()),
        "bloqueios": perfil_vivo.blocks(),
        "pendencias": [p for p in perfil_vivo.pendings() if p.get("status") != "resolvida"][-12:],
        "sugestoes": {"ligado": bool(state.get("ligado", True)), "nunca": list(state.get("nunca") or []),
                      "por_hora": 1},
    }


@router.get("/api/perfil")
async def get_perfil(q: str = "") -> dict:
    return await asyncio.to_thread(_snapshot, q[:80])


@router.post("/api/perfil")
async def add_fact(req: FactIn) -> dict:
    fact, status = await asyncio.to_thread(perfil_vivo.add, req.texto, category=req.categoria, phrase="", how="tela")
    if status == "credencial":
        raise HTTPException(status_code=400, detail="Senha, documento ou dado de banco não ficam na memória (use o cofre).")
    if status == "bloqueado":
        raise HTTPException(status_code=409, detail="Esse assunto está em 'não guardar mais'. Libere-o abaixo para anotar.")
    if not fact:
        raise HTTPException(status_code=400, detail="Escreva um fato com pelo menos 4 letras.")
    return {"status": status, "fato": fact, **(await asyncio.to_thread(_snapshot))}


@router.get("/api/perfil/exportar")
async def exportar() -> dict:
    return await asyncio.to_thread(perfil_vivo.exportar)


@router.post("/api/perfil/apagar-tudo")
async def apagar_tudo(req: ApagarTudoIn) -> dict:
    if req.confirmar != "APAGAR TUDO":
        raise HTTPException(status_code=400, detail="Escreva APAGAR TUDO para confirmar.")
    from modules import diario_saude

    try:  # V9.6.3: "apagar tudo" inclui o diário de saúde; se ele não abrir, nada é apagado pela metade
        n = await asyncio.to_thread(diario_saude.apagar_tudo)
    except diario_saude.DiarioFechado as exc:
        raise HTTPException(status_code=423, detail="O diário de saúde não abre neste Windows, então não apaguei nada. Comece um diário novo antes.") from exc
    n += await asyncio.to_thread(perfil_vivo.apagar_tudo)
    return {"apagadas": n, **(await asyncio.to_thread(_snapshot))}


@router.post("/api/perfil/apagar-lote")
async def apagar_lote(req: LoteIn) -> dict:
    """Só apaga se a prévia ainda vale: a quantidade confirmada bate e todas continuam lá. Senão, nada é apagado."""
    ids = set(req.ids)
    if not ids or req.confirmar != len(ids):
        raise HTTPException(status_code=400, detail="Veja a prévia e confirme quantas memórias vão ser apagadas.")
    if ids - {f["id"] for f in await asyncio.to_thread(perfil_vivo.facts)}:
        raise HTTPException(status_code=409, detail="A lista mudou enquanto o senhor olhava. Não apaguei nada; escolha de novo.")
    gone = await asyncio.to_thread(perfil_vivo.apagar_ids, sorted(ids))
    return {"apagadas": len(gone), **(await asyncio.to_thread(_snapshot))}


@router.patch("/api/perfil/{fact_id}/ajustes")
async def ajustar_fact(fact_id: str, req: AjusteIn) -> dict:
    try:
        fact = await asyncio.to_thread(lambda: perfil_vivo.ajustar(fact_id, validade=req.validade, privada=req.privada,
                                                                   tipo=req.tipo))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not fact:
        raise HTTPException(status_code=404, detail="Esse fato não existe mais.")
    return {"fato": fact, **(await asyncio.to_thread(_snapshot))}


@router.patch("/api/perfil/{fact_id}")
async def edit_fact(fact_id: str, req: FactPatch) -> dict:
    try:
        fact = await asyncio.to_thread(perfil_vivo.update, fact_id, text=req.texto, category=req.categoria)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not fact:
        raise HTTPException(status_code=404, detail="Esse fato não existe mais.")
    return {"fato": fact, **(await asyncio.to_thread(_snapshot))}


@router.post("/api/perfil/{fact_id}/confirmar")
async def confirm_fact(fact_id: str) -> dict:
    fact = await asyncio.to_thread(perfil_vivo.confirm_fact, fact_id)
    if not fact:
        raise HTTPException(status_code=404, detail="Esse fato não existe mais.")
    return {"fato": fact, **(await asyncio.to_thread(_snapshot))}


@router.delete("/api/perfil/{fact_id}")
async def delete_fact(fact_id: str) -> dict:
    gone = await asyncio.to_thread(perfil_vivo.delete, fact_id)
    if not gone:
        raise HTTPException(status_code=404, detail="Esse fato não existe mais.")
    return {"apagado": gone, **(await asyncio.to_thread(_snapshot))}


@router.post("/api/perfil/{fact_id}/bloquear")
async def block_fact(fact_id: str) -> dict:
    gone = await asyncio.to_thread(perfil_vivo.block_fact, fact_id)
    if not gone:
        raise HTTPException(status_code=404, detail="Esse fato não existe mais.")
    return {"bloqueado": gone, **(await asyncio.to_thread(_snapshot))}


@router.post("/api/perfil/bloqueios")
async def add_block(req: BlockIn) -> dict:
    try:
        res = await asyncio.to_thread(perfil_vivo.block, req.texto)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"bloqueio": res, **(await asyncio.to_thread(_snapshot))}


@router.delete("/api/perfil/bloqueios/{block_id}")
async def remove_block(block_id: str) -> dict:
    if not await asyncio.to_thread(perfil_vivo.unblock, block_id):
        raise HTTPException(status_code=404, detail="Esse bloqueio não existe mais.")
    return await asyncio.to_thread(_snapshot)


@router.post("/api/perfil/sugestoes")
async def set_suggestions(req: ProactiveIn) -> dict:
    await asyncio.to_thread(perfil_vivo.set_proactive, req.ligado)
    return await asyncio.to_thread(_snapshot)
