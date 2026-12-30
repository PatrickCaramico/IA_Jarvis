"""V8.0: rotas do MODO DESK (aparência, nível e XP, hábitos, copiados, memória em mapa, testar a IA)."""
from __future__ import annotations

import asyncio
import logging
import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from modules import desk, desk_missions

router = APIRouter()
log = logging.getLogger("jarvis.desk")


def _config(cfg: dict) -> dict:
    """V9.6.8: a identidade dos monitores não sai deste PC."""
    from core import voice_route
    from modules import ilha_telas

    return {**cfg, "ilha": ilha_telas.para_fora(cfg["ilha"])} if voice_route.is_remote() else cfg


@router.get("/api/desk")
async def desk_get() -> dict:
    from modules import modo_leve

    return {**_config(desk.config()), "leve_agora": await asyncio.to_thread(modo_leve.estado)}


@router.patch("/api/desk")
async def desk_patch(body: dict) -> dict:
    from core import voice_route
    from modules import ilha_telas

    if voice_route.is_remote() and isinstance(body, dict) and isinstance(body.get("ilha"), dict):
        body = {**body, "ilha": ilha_telas.para_fora(body["ilha"])}  # V9.6.8: em que tela ela fica, só daqui
    ilha = body.get("ilha") if isinstance(body, dict) else None
    recusada = isinstance(ilha, dict) and isinstance(ilha.get("tela"), str) and not await asyncio.to_thread(ilha_telas.conferir, ilha["tela"])
    if recusada:  # só a troca de tela é recusada (e o lugar nela, que valeria para outra): o resto do pedido é guardado
        telas = {k: v for k, v in (ilha.get("telas") or {}).items() if k != ilha["tela"]} if isinstance(ilha.get("telas"), dict) else {}
        body = {**body, "ilha": {**{k: v for k, v in ilha.items() if k not in {"tela", "telas"}}, **({"telas": telas} if telas else {})}}
    try:
        out = _config(desk.update_config(body if isinstance(body, dict) else {}))
        if isinstance(body, dict) and "desempenho" in body:  # V9.6.3: as outras telas mudam na hora
            from modules import modo_leve

            await modo_leve.anunciar(forcar=True)
        if recusada:
            raise HTTPException(status_code=409, detail="O Windows não deixa distinguir essa tela: não dá para guardar a escolha.")
        return out
    except ValueError as exc:  # item do guarda-roupa ainda bloqueado
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.get("/api/desk/telas")
async def desk_telas() -> dict:
    """V9.6.8: os monitores ligados e em qual a ilha está."""
    from modules import ilha_telas

    return await asyncio.to_thread(ilha_telas.para_tela, desk.config()["ilha"])


@router.get("/api/desk/xp")
async def desk_xp() -> dict:
    d = desk._load()
    return {**desk.level_info(d["xp"]["total"]), "eventos": d["xp"].get("eventos", [])[:10]}


class HabitRequest(BaseModel):
    nome: str
    icone: str = ""
    lembrete: str = ""


class HabitToggle(BaseModel):
    feito: bool | None = None


@router.get("/api/desk/habits")
async def habits_get() -> dict:
    return desk.habits()


@router.post("/api/desk/habits")
async def habits_add(req: HabitRequest) -> dict:
    try:
        out = desk.habit_add(req.nome, req.icone, req.lembrete)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await _broadcast()
    return out


@router.post("/api/desk/habits/{ref}/toggle")
async def habits_toggle(ref: str, req: HabitToggle) -> dict:
    try:
        out = desk.habit_toggle(ref, req.feito)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await _broadcast()
    return out


@router.delete("/api/desk/habits/{ref}")
async def habits_delete(ref: str) -> dict:
    try:
        out = desk.habit_remove(ref)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await _broadcast()
    return out


class ClipPause(BaseModel):
    pausado: bool


@router.get("/api/desk/clips")
async def clips_get() -> dict:
    return desk.clips()


@router.post("/api/desk/clips/pause")
async def clips_pause(req: ClipPause) -> dict:
    return desk.clip_pause(req.pausado)


@router.delete("/api/desk/clips")
async def clips_clear() -> dict:
    return desk.clip_remove(None)


class ClipPin(BaseModel):
    fixado: bool = True


@router.post("/api/desk/clips/{item_id}/pin")
async def clips_pin(item_id: str, req: ClipPin) -> dict:
    """V9.0: fixa (★) um copiado: não sai por limite nem no LIMPAR."""
    try:
        return desk.clip_pin(item_id, req.fixado)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Copiado não encontrado.") from exc


@router.delete("/api/desk/clips/{item_id}")
async def clips_delete(item_id: str) -> dict:
    return desk.clip_remove(item_id)


@router.get("/api/desk/memory-map")
async def memory_map() -> dict:
    return desk.memory_map()


class ForgetRequest(BaseModel):
    texto: str


@router.post("/api/desk/memory/forget")
async def memory_forget(req: ForgetRequest) -> dict:
    """Apaga uma memória do mapa (fato, rotina ou preferência "chave: valor")."""
    texto = (req.texto or "").strip()
    if not texto:
        raise HTTPException(status_code=400, detail="Qual memória?")
    from modules import perfil_vivo

    n = sum(1 for f in perfil_vivo.facts() if f["texto"] == texto and perfil_vivo.delete(f["id"]))
    return {"apagadas": n, **desk.memory_map()}


class TestAi(BaseModel):
    provedor: str | None = None


@router.post("/api/desk/test-ai")
async def test_ai(req: TestAi | None = None) -> dict:
    """Cérebro (IA) › Testar esta IA: a resposta e quanto tempo levou (V8.2: dá para escolher qual IA)."""
    from config import settings
    from services import llm_orchestrator

    prov = (req.provedor if req else None) or ""
    if prov and prov not in ("auto", "groq", "gemini", "openai", "anthropic"):
        raise HTTPException(status_code=400, detail="IA desconhecida.")
    start = time.perf_counter()
    try:
        pergunta = "Diga em uma frase curta uma curiosidade rápida, em português do Brasil."
        if prov:
            text = await asyncio.to_thread(llm_orchestrator.ask_with_provider, pergunta, prov)
        else:
            text = await asyncio.to_thread(llm_orchestrator.ask_text, pergunta)
    except Exception as exc:  # noqa: BLE001
        log.info("Teste da IA falhou: %s", exc)
        raise HTTPException(status_code=502, detail=f"A IA não respondeu: {exc}"[:200]) from exc
    return {"resposta": (text or "").strip()[:400], "segundos": round(time.perf_counter() - start, 1),
            "provedor": llm_orchestrator.last_provider() or getattr(settings, "LLM_PROVIDER", "")}


# --------------------------------------------------------------------------- V8.2: Cérebro (IA)
class BrainKey(BaseModel):
    provedor: str
    chave: str


@router.get("/api/brain")
async def brain_status() -> dict:
    from modules import brain_keys

    return brain_keys.status()


@router.post("/api/brain/key")
async def brain_key(req: BrainKey, request: Request) -> dict:
    """Cola a chave da Groq/Gemini: salva só no .env deste PC (pedido feito no próprio PC, central liberada)."""
    from core import runtime
    from modules import access, brain_keys, prefs, primeiro_uso

    if not runtime.is_local_conn(request) or access.is_restricted():
        raise HTTPException(status_code=403, detail="A chave só pode ser colada no próprio PC, com a central liberada.")
    try:
        if req.provedor == "anthropic":  # V9.6.3: chave recusada ficava guardada e só falhava no primeiro pedido
            teste = await asyncio.to_thread(primeiro_uso.testar_chave, "anthropic", brain_keys.clean("anthropic", req.chave))
            if teste["testada"] and not teste["ok"]:
                raise ValueError(teste["motivo"])
        out = await asyncio.to_thread(brain_keys.save_key, req.provedor, req.chave)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="IA desconhecida.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if req.provedor == "groq" and str(prefs._load().get("llm_provider") or "") != "auto":
        prefs.update({"llm_provider": "auto"})  # conectou a Groq: liga o Automático grátis
        out = brain_keys.status()
    log.info("Cérebro: chave da %s conectada.", req.provedor)
    return out


@router.delete("/api/brain/key/{provedor}")
async def brain_key_remove(provedor: str, request: Request) -> dict:
    from core import runtime
    from modules import access, brain_keys

    if not runtime.is_local_conn(request) or access.is_restricted():
        raise HTTPException(status_code=403, detail="Só no próprio PC, com a central liberada.")
    try:
        return await asyncio.to_thread(brain_keys.remove_key, provedor)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="IA desconhecida.") from exc


async def _broadcast() -> None:
    try:
        from core import runtime

        await runtime.manager.broadcast({"type": "desk_habits", "data": desk.habits()})
    except Exception:  # noqa: BLE001
        pass


@router.get("/api/desk/island")
async def island() -> dict:
    """V8.0: a ilha do JARVIS.exe (estado, última resposta recente, hora e aparência)."""
    from datetime import datetime

    from core import runtime, voice_route
    from modules import ilha_telas, microfone, modo_gamer, modo_leve, telao

    st = runtime.ISLAND
    gamer = modo_gamer.ligado()  # V9.6.3: a ilha fica recolhida e não mostra resposta por cima do jogo
    fora = voice_route.is_remote()  # V9.6.3 (mobile): outro aparelho não lê a resposta privada nem o microfone por aqui
    fresh = not gamer and not (fora and st.get("so_pc")) and time.time() - float(st.get("resposta_em") or 0) < 25
    cfg = desk.config()
    if not fora:  # V9.6.8
        ilha_telas.anotar_vista()
    ilha = await asyncio.to_thread(ilha_telas.resolver, cfg["ilha"])
    if fora:
        ilha = ilha_telas.para_fora(ilha)
    return {"estado": runtime.island_state(), "resposta": st.get("resposta", "") if fresh else "",
            "hora": datetime.now().strftime("%H:%M"), "avatar": cfg["avatar"], "cor": cfg["cor"], "gamer": gamer,
            "ilha": {**ilha, "ocultar": True} if gamer else ilha, "tema": cfg.get("tema"),
            "desempenho": cfg["desempenho"], "leve_agora": await asyncio.to_thread(modo_leve.estado),
            **({} if fora else {"microfone": microfone.situacao(), "telao": telao.pedido()})}


# --------------------------------------------------------------------------- V8.1: missões e ofensiva
class MissionAnswer(BaseModel):
    id: str
    resposta: str


@router.get("/api/desk/missions")
async def missions_get() -> dict:
    return desk_missions.view()


@router.post("/api/desk/missions/{ref}/done")
async def missions_done(ref: str) -> dict:
    try:
        out = desk_missions.mark_done(ref)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Missão não encontrada.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await _broadcast_missions()
    return out


@router.post("/api/desk/missions/answer")
async def missions_answer(req: MissionAnswer) -> dict:
    try:
        out = await asyncio.to_thread(desk_missions.answer, req.id, req.resposta)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Missão não encontrada.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await _broadcast_missions()
    return out


@router.post("/api/desk/missions/seen")
async def missions_seen() -> dict:
    desk_missions.seen()
    return {"ok": True}


@router.post("/api/desk/missions/track/{kind}")
async def missions_track(kind: str) -> dict:
    """O app avisa quando você abre o Holograma ou o Olho de Deus (contam para as missões de uso)."""
    if kind not in ("holograma", "olho"):
        raise HTTPException(status_code=400, detail="Ação desconhecida.")
    done = desk_missions.track(kind)
    if done:
        await _broadcast_missions()
    return {"completas": done}


async def _broadcast_missions() -> None:
    try:
        from core import runtime

        await runtime.manager.broadcast({"type": "desk_missions", "data": desk_missions.view()})
    except Exception:  # noqa: BLE001
        pass




# --------------------------------------------------------------------------- V8.8.0: bloqueio do Modo Desk
@router.get("/api/desk/lockface")
async def desk_lockface() -> dict:
    """O que a tela de BLOQUEIO do Modo Desk pode mostrar (rota pública: a tela está bloqueada).

    Só a aparência do robô e CONTAGENS: nenhum texto de tarefa, lembrete, memória ou conversa aparece para quem
    estiver na frente do PC."""
    from datetime import datetime

    from modules import prefs, reminders, tasks

    cfg = desk.config()
    now = datetime.now()
    pend = [t for t in tasks.get_tasks(False) if not t.get("concluida")]
    today = []
    for r in reminders.get_reminders(True):
        try:
            when = datetime.fromisoformat(str(r.get("data_hora", "")).replace(" ", "T")[:19])
        except ValueError:
            continue
        if when.date() == now.date() and when >= now:
            today.append(when)
    try:
        ofensiva = desk_missions.view().get("ofensiva", {}).get("atual", 0)
    except Exception:  # noqa: BLE001
        ofensiva = 0
    ai = prefs.get_ai_name() or "JARVIS"
    return {"avatar": cfg["avatar"], "cor": cfg["cor"], "tema": cfg.get("tema"), "nome": str(ai)[:20],
            "hora": now.strftime("%H:%M"), "tarefas": len(pend), "lembretes_hoje": len(today),
            "proximo_lembrete": min(today).strftime("%H:%M") if today else None, "ofensiva": int(ofensiva or 0)}
