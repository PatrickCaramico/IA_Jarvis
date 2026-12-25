"""V9.6.3 (Atualização Baymax): a tela do diário de saúde. Nenhuma rota é pública e todas recusam com visita ou família.

O corpo de resposta tem dado de saúde: por isso a tela busca aqui, e o aviso pela conexão ao vivo diz só "releia".
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from config import cofre
from modules import diario_saude as ds

log = logging.getLogger("jarvis.routes.diario_saude")


def _so_o_dono() -> None:
    if ds.com_visita():
        raise HTTPException(status_code=403, detail="O diário de saúde não abre com visita ou no Modo Família.")


router = APIRouter(prefix="/api/diario-saude", dependencies=[Depends(_so_o_dono)])


class CheckinIn(BaseModel):
    estado: Optional[str] = None
    dia: Optional[str] = Field(default=None, max_length=200)
    nao: bool = False
    sono: Optional[str] = Field(default=None, max_length=20)  # V9.6.5: a pergunta da manhã
    energia: Optional[int] = Field(default=None, ge=1, le=5)
    ontem: Optional[str] = Field(default=None, max_length=200)
    pular: bool = False


class DorIn(BaseModel):
    nivel: Optional[int] = None
    regioes: Optional[list[str]] = Field(default=None, max_length=40)
    desde: Optional[str] = Field(default=None, max_length=80)
    tomou: Optional[str] = Field(default=None, max_length=80)
    tipo: Optional[str] = Field(default=None, max_length=20)
    qual: Optional[str] = Field(default=None, max_length=60)
    pulou: Optional[Literal["nivel", "onde", "lado"]] = None


class ReverIn(BaseModel):
    horas: int = Field(ge=1, le=24)


class RegistroIn(DorIn):
    estado: Optional[str] = None
    dia: Optional[str] = Field(default=None, max_length=200)
    sono: Optional[str] = Field(default=None, max_length=20)
    energia: Optional[int] = Field(default=None, ge=1, le=5)


class LoteIn(BaseModel):
    """versoes: {id: versão que a prévia mostrou}. Registro corrigido depois da prévia tem outra versão."""
    versoes: dict[str, str] = Field(max_length=5000)
    confirmar: int


class PrazoIn(BaseModel):
    versoes: dict[str, str] = Field(min_length=1, max_length=5000)
    acao: Literal["avisado", "guardar", "pode_sair", "desfazer"]


class SimIn(BaseModel):
    sim: bool
    id: str


async def _faz(fn: Callable[..., Any], *args: Any) -> Any:
    """Roda fora do laço principal e traduz as falhas do diário em frases (sem dado nenhum no texto)."""
    try:
        return await asyncio.to_thread(fn, *args)
    except ds.DiarioFechado as exc:
        raise HTTPException(status_code=423, detail="Este Windows não abre o diário de saúde.") from exc
    except KeyError as exc:
        raise HTTPException(status_code=409, detail="A lista mudou enquanto o senhor olhava. Não mexi em nada; escolha de novo.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (cofre.CofreErro, OSError) as exc:
        log.exception("Diário de saúde: não gravei")
        raise HTTPException(status_code=500, detail="Não consegui guardar com segurança, então não guardei nada.") from exc


def _tudo() -> dict:
    from modules import prefs

    a = ds.aberto()
    regioes = [{"id": k, "nome": v} for k, v in ds.REGIOES.items()]
    tipos = [{"id": k, "nome": n, "nivel": tem, "pergunta": p, "rotulo": r} for k, (n, tem, p, r) in ds.TIPOS.items()]
    base = {"tipos": tipos, "regioes": regioes, "comparacao": None, "fecho": None, "rever": "", "emergencia": "", "estados": [{"id": k, "nome": v} for k, v in ds.ESTADOS.items()], "sonos": list(ds.SONO), "fechado": False}
    try:
        d = ds.ler()
    except ds.DiarioFechado:
        return {**base, "fechado": True, "dor": None, "checkin": "", "manha": None, "registros": [], "a_vencer": [], "consulta_junto": [], "semana": "", "sugestao": None, "nao_sugerir": []}
    from datetime import date

    c = d["checkin"]
    hoje = c.get("data") == date.today().isoformat()
    s = ds.sugestao_atual(d)
    vencem = ds.a_vencer(d)
    ultimo = next((x for x in d["dores"] if x["id"] == ds.fecho()), None)
    return {**base,
            "dor": {k: a[k] for k in ("tipo", "qual", "pulou", "regioes", "nivel", "desde", "tomou", "passo", "sem_lado", "checkin", "rever")} if a else None,
            "emergencia": ds.EMERGENCIA if a and _sinal(a) else "",
            "comparacao": ds.comparar(d, a) if a and a["passo"] == "confirmar" else ds.comparar(d, ultimo) if ultimo and not a else None,
            "fecho": {"id": ultimo["id"], "consulta": any(ultimo["id"] in c["dores"] for c in d["consulta"])} if ultimo and not a else None,
            "rever": ds.rever_marcado(d),
            "checkin": c.get("estado", "") if hoje else "", "manha": _manha(c) if hoje else None, "resumo_semanal": bool(prefs.get_all().get("saude_resumo_semanal")) and date.today().weekday() == 6,
            "registros": ds.registros(d), "a_vencer": vencem, "consulta_junto": ds.consultas_junto(d, vencem), "semana": ds.semana(),
            "sugestao": {"id": s["id"], "motivo": s["motivo"]} if s else None,
            "nao_sugerir": [{"id": g, "nome": ds.CORPO[g][0] if g in ds.CORPO else ds.nome_grupo(g)} for g in d["nao_sugerir"]]}


def _manha(c: dict) -> Optional[dict]:
    """V9.6.5: em que passo está a pergunta da manhã e o que ele já respondeu (ainda não guardado)."""
    from datetime import date, timedelta

    from modules import datas_especiais

    if not c.get("manha"):
        return None
    passo = ds.passo_do_checkin(c)
    r = ds.rascunho() or {}
    return {"passo": passo if passo in {"sono", "ontem", "confirmar"} else "", "sono": r.get("sono", ""), "energia": r.get("energia"), "ontem": r.get("ontem", ""),
            "data": datas_especiais.nome(date.today() - timedelta(days=1), com_pessoas=True)}


def _sinal(a: dict) -> bool:
    """Sinal de emergência no que foi marcado ou escrito na tela (o que é falado já é olhado antes, em core/turns.py)."""
    escrito = [a.get("qual"), a.get("desde"), f"{a.get('qual')} {a.get('tomou')}" if a.get("tipo") == "outro" else a.get("tomou")]
    return "peito" in a["regioes"] or any(ds.emergencia(t) for t in escrito if t)


async def _dizer(fala: str, forcar: bool = False) -> None:
    from core import runtime, speech

    runtime.track(speech.say_quietly(fala, forcar=forcar, privada=True))


@router.get("")
async def ver() -> dict:
    return await _faz(_tudo)


@router.post("/checkin")
async def checkin(req: CheckinIn) -> dict:
    from skills import diario_saude as skill

    manha = {k: v for k, v in (("sono", req.sono), ("energia", req.energia), ("ontem", (req.ontem or "").strip()), ("pular", req.pular)) if v}
    if req.sono and req.sono not in ds.SONO:
        raise HTTPException(status_code=400, detail="Não conheço essa resposta.")
    if not req.nao and not manha and not req.estado and not (req.dia or "").strip():
        raise HTTPException(status_code=400, detail="Escolha uma resposta, escreva uma frase ou pule. Nada mudou.")
    r = {"nao": "1"} if req.nao else manha if manha else {"estado": req.estado} if req.estado else {"dia": req.dia or ""}
    if req.estado and req.estado not in ds.ESTADOS:
        raise HTTPException(status_code=400, detail="Não conheço essa resposta.")
    if not await _faz(_cabe, r):
        raise HTTPException(status_code=409, detail="Essa pergunta já não está aberta. Não anotei nada; a tela mostra como está agora.")
    try:
        fala = await skill.responder(r)
    except (ds.DiarioFechado, cofre.CofreErro, OSError) as exc:
        await _faz(_levantar(exc))
        raise
    if fala == ds.CONFIRMA_MANHA:
        from core import confirm

        confirm.registrar(fala)  # sem voz, o "sim" falado também vale para o que está na tela
    socorro = "192" in fala
    if socorro:
        await _dizer(fala, forcar=True)
    return {"fala": fala, "socorro": socorro, **(await _faz(_tudo))}


@router.post("/manha/guardar")
async def guardar_manha() -> dict:
    from skills import diario_saude as skill

    await _faz(ds.ler)
    if not ds.rascunho():
        raise HTTPException(status_code=409, detail="Essas respostas já tinham vencido. Nada foi guardado.")
    try:
        fala = await skill.guardar_manha()
    except (cofre.CofreErro, OSError) as exc:
        await _faz(_levantar(exc))
        raise
    return {"fala": fala, **(await _faz(_tudo))}


def _cabe(r: dict) -> bool:
    """Revisão do #266: a resposta só vale para a pergunta que está aberta na tela. Fora dela, uma aba velha mudava o diário calada."""
    from datetime import date

    c = ds._checkin(ds.ler())  # noqa: SLF001
    hoje = c["data"] == date.today().isoformat()
    passo = ds.passo_do_checkin(c) if hoje else ""
    if r.get("nao"):
        return not (hoje and c["estado"] == "respondido")
    if "estado" in r:  # "como você está" pode ser respondido a qualquer hora, menos no meio da pergunta da manhã
        return passo not in {"sono", "ontem", "confirmar"}
    if "dia" in r:
        return passo == "dia"
    if "pular" in r:
        return passo in {"sono", "ontem"}
    return passo == "confirmar" or passo == ("ontem" if "ontem" in r else "sono")


def _levantar(exc: Exception) -> Callable[[], None]:
    def f() -> None:
        raise exc
    return f


@router.post("/dor")
async def dor(req: DorIn) -> dict:
    """Toque na tela: abre um relato ou muda o que está aberto."""
    from skills import diario_saude as skill

    antes = ds.aberto()
    a = await _faz(ds.ajustar, req.model_dump(exclude_none=True))
    skill.esquecer_confirmacao()
    if a["passo"] == "confirmar":
        skill.oferecer_confirmacao()
        from core import confirm

        confirm.registrar(skill.PERGUNTAS["confirmar"])  # sem voz, o "sim" falado ainda ouve a pergunta antes de valer
    if _sinal(a) and not (antes and _sinal(antes)):
        await _dizer(ds.EMERGENCIA, forcar=True)
    return await _faz(_tudo)


@router.post("/dor/salvar")
async def salvar() -> dict:
    from skills import diario_saude as skill

    await _faz(ds.ler)  # não abre? recusa antes de mexer no relato
    try:
        fala = await skill.guardar()
    except (ValueError, cofre.CofreErro, OSError) as exc:
        await _faz(_levantar(exc))
        raise
    return {"fala": fala, **(await _faz(_tudo))}


@router.post("/dor/cancelar")
async def cancelar() -> dict:
    from skills import diario_saude as skill

    ds.fechar()
    skill.esquecer_confirmacao()
    return await _faz(_tudo)


@router.post("/fecho/{acao}")
async def fecho(acao: Literal["consulta", "pronto"]) -> dict:
    """O que fazer com o sintoma que acabou de ser guardado. Nada acontece sem este toque."""
    from skills import diario_saude as skill

    skill.esquecer_confirmacao()
    if acao == "consulta":
        await _faz(ds.para_consulta, ds.fecho())
    else:
        ds.encerrar()
    return await _faz(_tudo)


@router.post("/rever")
async def rever(req: ReverIn) -> dict:
    from skills import diario_saude as skill

    skill.esquecer_confirmacao()
    if not await _faz(ds.marcar_rever, "", req.horas):
        raise HTTPException(status_code=409, detail="Esse registro já não está mais aberto. Não marquei nada.")
    ds.encerrar()
    return await _faz(_tudo)


@router.delete("/rever")
async def nao_rever() -> dict:
    await _faz(ds.esquecer_rever)
    return await _faz(_tudo)


@router.post("/consulta")
async def consulta(req: SimIn) -> dict:
    from skills import diario_saude as skill

    skill.esquecer_confirmacao()
    if not await _faz(ds.responder_sugestao, req.sim, req.id):
        raise HTTPException(status_code=409, detail=ds.SUGESTAO_VENCEU)
    return await _faz(_tudo)


@router.delete("/nao-sugerir/{grupo}")
async def voltar_a_sugerir(grupo: str) -> dict:
    await _faz(ds.voltar_a_sugerir, grupo)
    return await _faz(_tudo)


@router.patch("/registros/{ident}")
async def corrigir(ident: str, req: RegistroIn) -> dict:
    await _faz(ds.corrigir, ident, req.model_dump(exclude_none=True))
    return await _faz(_tudo)


@router.post("/registros/apagar-lote")
async def apagar(req: LoteIn) -> dict:
    """Só apaga se a prévia ainda vale: a quantidade bate, todos continuam lá e nenhum mudou desde que ela apareceu."""
    if not req.versoes or req.confirmar != len(req.versoes):
        raise HTTPException(status_code=400, detail="Veja a prévia e confirme quantos registros vão ser apagados.")
    n = await _faz(ds.apagar, req.versoes)
    return {"apagados": n, **(await _faz(_tudo))}


@router.post("/registros/prazo")
async def prazo(req: PrazoIn) -> dict:
    """O aviso de que registros vão sair: foi mostrado, o senhor quer guardar sem prazo, pode sair na data, ou desfez a escolha."""
    await _faz(ds.prazo, req.versoes, req.acao)
    return await _faz(_tudo)


@router.post("/recomecar")
async def recomecar() -> dict:
    await _faz(ds.recomecar)
    return await _faz(_tudo)
