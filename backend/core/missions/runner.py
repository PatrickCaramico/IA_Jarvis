"""V9.6.2: executor das Missões — roda o plano passo a passo pelo mesmo caminho das Skills.

- Cada passo vai pelo `core.skills.executor.execute` (o mesmo do `ctx.call`): permissão, central travada,
  validação dos parâmetros, prazo da skill e o disjuntor (3 falhas = 5 min de pausa) valem igual.
- Passo que pede "sim" (CRITICAL, ou uma skill que oferece algo "só desta vez", como a pesquisa profunda
  desligada do deep_brief): a pergunta que a skill deixou no `core/confirm.py` é embrulhada como
  `confirm.offer("mission", ...)`. O "sim" roda aquele passo já confirmado e a missão segue; o "não" para a
  missão (ou pula o passo, se ele for opcional).
- Falhou: tenta a alternativa do plano UMA vez; sem alternativa (ou se ela também falhar), a missão para e o
  relatório diz o que fez e o que faltou. Passo "opcional" que falha não para a missão.
- Limites: 12 passos (planejador) e 2 h por missão. "Jarvis, cancela a missão" para na hora (a tarefa é
  cancelada no meio do passo).
- O estado vai para data/missoes_jarvis.json a cada mudança; ao religar, `recover()` retoma a missão ou avisa
  que ela parou (um passo de AÇÃO interrompido no meio não é repetido sozinho, para não fazer duas vezes).
- A central acompanha pelo evento {"type": "mission", "mission": view(m)} (cartão MISSÃO).
"""
from __future__ import annotations

import asyncio
import copy
import logging
import time
import uuid
from datetime import datetime
from typing import Optional

from core.missions import state
from core.missions.planner import Plan
from core.missions.recipes import PREVIOUS
from core.missions.state import (ACTIVE, CANCELED, DONE, FAILED, PAUSED, RUNNING, S_FAILED, S_INTERRUPTED, S_OK,
                                 S_PENDING, S_RUNNING, S_SKIPPED, S_WAITING, STOPPED, WAITING)

log = logging.getLogger("jarvis.missions")

MAX_DURATION_S = 2 * 60 * 60
NOTE_CHARS = 160
LOCKED_TEXT = "Senhor, há uma novidade na sua missão."

_live: Optional[dict] = None  # a missão atual em memória (o arquivo é a cópia para sobreviver a um reinício)
_task: Optional[asyncio.Task] = None


# ------------------------------------------------------------------ utilidades
def _skill(name: str):
    from core.skills import registry

    return registry.get(name)


def _title(name: str) -> str:
    sk = _skill(name)
    return (sk.title if sk and sk.title else name.replace("_", " "))


def _permission(name: str) -> str:
    sk = _skill(name)
    return sk.permission.value if sk else "action"


def _note(text: str) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= NOTE_CHARS else text[: NOTE_CHARS - 1].rstrip() + "…"


def get() -> Optional[dict]:
    global _live
    if _live is None:
        _live = state.current()
    return _live


def active() -> Optional[dict]:
    m = get()
    return m if m and m.get("status") in ACTIVE else None


def reset_for_tests() -> None:
    global _live, _task
    if _task is not None and not _task.done():
        _task.cancel()
    _live, _task = None, None


def view(m: dict) -> dict:
    """O que o cartão MISSÃO mostra (sem nada que a tela não precise)."""
    steps = []
    for n, s in enumerate(m.get("passos", []), start=1):
        steps.append({"n": n, "skill": s["skill"], "titulo": s.get("titulo") or s["skill"],
                      "permissao": s.get("permissao", "action"), "porque": s.get("porque", ""),
                      "status": s.get("status", S_PENDING), "nota": s.get("nota", ""),
                      "alternativa": bool(s.get("via_alternativa")), "opcional": bool(s.get("opcional"))})
    return {"id": m["id"], "titulo": m.get("titulo", "Missão"), "objetivo": m.get("objetivo", ""),
            "status": m.get("status"), "inicio": m.get("inicio", ""), "fim": m.get("fim", ""),
            "passos": steps, "feitos": sum(1 for s in steps if s["status"] == S_OK), "total": len(steps),
            "relatorio": m.get("relatorio", "")}


async def _broadcast(m: dict) -> None:
    try:
        from core import runtime

        await runtime.manager.broadcast({"type": "mission", "mission": view(m)})
    except Exception:  # noqa: BLE001 - a tela nunca atrapalha a missão
        log.debug("Evento da missão não foi para a tela", exc_info=True)


def _um_turno_so(m: dict) -> None:
    """V9.6.3 (mobile): cada execução tem o próprio bilhete. Um passo que só responde neste PC marca a missão até o fim (e depois de
    um reinício): o relatório pode citar o que ele disse."""
    from core import runtime

    runtime.bilhete_avulso()
    if m.get("so_pc"):
        runtime.marcar_so_neste_pc()


async def _persist(m: dict) -> None:
    from core import runtime

    if runtime.so_neste_pc():
        m["so_pc"] = True
    try:
        await asyncio.to_thread(state.save, copy.deepcopy(m))
    except Exception:  # noqa: BLE001 - sem o arquivo a missão segue, mas não retoma num reinício
        log.exception("Missão: não consegui gravar o estado")
    await _broadcast(m)


async def _say(text: str) -> None:
    """Fala e mostra um aviso da missão (o relatório final e as respostas das consultas), sem atropelar a fala
    do turno que está tocando. Com a central bloqueada, o aviso é genérico (pode ter dado pessoal)."""
    if not text:
        return
    try:
        from core import session, watchers

        for _ in range(60):  # até 30 s esperando a fala anterior terminar
            if not session.busy and not getattr(session, "speaking", 0):
                break
            await asyncio.sleep(0.5)
        await watchers.deliver_alert("missao", text, evento=False, celular=None, travado=LOCKED_TEXT)
    except Exception:  # noqa: BLE001
        log.exception("Missão: não consegui falar o aviso")


def _event(kind: str, title: str, detail: str = "") -> None:
    try:
        from modules import event_log

        event_log.add(kind, title, detail)
    except Exception:  # noqa: BLE001
        log.debug("event_log indisponível", exc_info=True)


def _ctx(m: dict, confirmed: bool = False):
    from core.skills.base import SkillContext

    # depth=1: é uma chamada de skill dentro da missão (como o ctx.call), não um pedido novo do usuário
    return SkillContext(message=m.get("objetivo", ""), origin="mission", user_name=m.get("usuario", ""),
                        device=m.get("aparelho"), remote=bool(m.get("remoto")), confirmed=confirmed, depth=1)


def _resolve(args: dict, m: dict) -> dict:
    """Troca o marcador {{anterior}} pela resposta do último passo que deu certo (sem resposta: tira o parâmetro)."""
    prev = m.get("ultima_fala", "")
    out = {}
    for k, v in (args or {}).items():
        if v == PREVIOUS:
            if prev:
                out[k] = prev
            continue
        out[k] = v
    return out


async def _call(m: dict, name: str, args: dict, confirmed: bool = False):
    from core.skills import executor

    return await executor.execute(name, _resolve(args, m), _ctx(m, confirmed))


def _clear_offer() -> None:
    from core import confirm, session

    pend = confirm.pending()
    if pend and pend.get("kind") == "mission":
        session.pending_action = None


# ------------------------------------------------------------------ criação
def new_mission(plan: Plan, goal: str, user_name: str = "", device: Optional[str] = None,
                remote: bool = False) -> dict:
    now = datetime.now()
    steps = []
    for s in plan.passos:
        step = {**copy.deepcopy(s), "titulo": _title(s["skill"]), "permissao": _permission(s["skill"]),
                "status": S_PENDING, "nota": ""}
        steps.append(step)
    return {"id": uuid.uuid4().hex[:10], "titulo": plan.titulo or "Missão", "objetivo": goal.strip()[:400],
            "receita": plan.receita, "status": RUNNING, "inicio": now.isoformat(timespec="seconds"),
            "inicio_ts": time.time(), "fim": "", "passos": steps, "usuario": user_name, "aparelho": device,
            "remoto": bool(remote), "ultima_fala": "", "relatorio": ""}


async def start(m: dict) -> None:
    """Guarda a missão nova e começa a rodar em segundo plano."""
    global _live
    _live = m
    await _persist(m)
    _spawn(_run(m["id"]))


def _spawn(coro) -> None:
    global _task
    from core import runtime

    _task = runtime.track(coro)


# ------------------------------------------------------------------ execução
def _next_index(m: dict) -> Optional[int]:
    for i, s in enumerate(m["passos"]):
        if s.get("status") == S_PENDING:
            return i
    return None


def _expired(m: dict) -> bool:
    return time.time() - float(m.get("inicio_ts") or time.time()) > MAX_DURATION_S


async def _run(mid: str) -> None:
    if _live:
        _um_turno_so(_live)
    try:
        while True:
            m = _live
            if not m or m.get("id") != mid or m.get("status") != RUNNING:
                return
            if _expired(m):
                await _finish(m, FAILED, motivo="tempo")
                return
            i = _next_index(m)
            if i is None:
                await _finish(m, DONE)
                return
            outcome = await _attempt(m, i)
            if outcome == "waiting" or outcome == "stop":
                return
            if outcome == "failed" and not m["passos"][i].get("opcional"):
                await _finish(m, FAILED)
                return
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - erro do próprio executor: para com aviso, nunca em silêncio
        log.exception("Missão %s: erro no executor", mid)
        m = _live
        if m and m.get("id") == mid and m.get("status") in ACTIVE:
            await _finish(m, FAILED, motivo="erro")


async def _attempt(m: dict, i: int) -> str:
    step = m["passos"][i]
    step["status"], step["nota"] = S_RUNNING, ""
    m["atual"] = i
    await _persist(m)
    res = await _call(m, step["skill"], step.get("args") or {})
    return await _settle(m, i, res, used_alt=False)


async def _settle(m: dict, i: int, res, used_alt: bool) -> str:
    """Registra o resultado do passo. Devolve "ok", "failed", "waiting" (esperando o "sim") ou "stop"."""
    from core import confirm

    step = m["passos"][i]
    if m.get("status") == CANCELED or _live is not m:
        return "stop"
    if res.pending:
        pend = confirm.pending()
        inner = pend["data"] if pend and pend.get("kind") == "skill" else None
        if m.get("status") == PAUSED or inner is None:
            # pausaram enquanto o passo rodava (ou a pergunta sumiu): o passo volta para a fila e pergunta de novo
            if inner is not None:
                from core import session

                session.pending_action = None
            step["status"], step["nota"] = S_PENDING, ""
            await _persist(m)
            return "stop" if m.get("status") == PAUSED else "failed"
        confirm.offer("mission", {"mission_id": m["id"], "step": i, "inner": inner, "alt": used_alt})
        pergunta = f"Passo {i + 1} da missão: {res.speech}"
        confirm.registrar(pergunta)
        step["status"], step["nota"] = S_WAITING, _note(res.speech)
        m["status"] = WAITING
        await _persist(m)
        await _say(pergunta)
        return "waiting"
    if res.ok:
        step["status"], step["nota"] = S_OK, _note(res.speech or "Feito.")
        if res.speech:
            m["ultima_fala"] = res.speech
        await _persist(m)
        if res.speech and step.get("permissao") == "read":  # consulta: a resposta é o que o usuário quer ouvir
            await _say(res.speech)
        return "ok"
    if not used_alt and step.get("alternativa"):
        alt = step["alternativa"]
        step["via_alternativa"] = True
        step["nota"] = _note(f"Não deu certo; tentando {_title(alt['skill'])}.")
        await _persist(m)
        log.info("Missão %s: passo %d falhou (%s); tentando a alternativa %s", m["id"], i + 1, res.speech,
                 alt["skill"])
        res2 = await _call(m, alt["skill"], alt.get("args") or {})
        return await _settle(m, i, res2, used_alt=True)
    step["status"], step["nota"] = S_FAILED, _note(res.speech or "Não deu certo.")
    await _persist(m)
    log.warning("Missão %s: passo %d (%s) falhou: %s", m["id"], i + 1, step["skill"], res.speech)
    return "failed"


# ------------------------------------------------------------------ relatório
def report(m: dict, motivo: str = "") -> str:
    steps = m.get("passos", [])
    total = len(steps)
    ok = sum(1 for s in steps if s.get("status") == S_OK)
    titulo = m.get("titulo", "Missão")
    failed = next((s for s in steps if s.get("status") == S_FAILED and not s.get("opcional")), None)
    optional_failed = [s for s in steps if s.get("status") == S_FAILED and s.get("opcional")]
    left = [s for s in steps if s.get("status") in (S_PENDING, S_INTERRUPTED, S_WAITING)]
    status = m.get("status")
    if motivo == "recusado":
        refused = next((s for s in steps if s.get("status") == S_SKIPPED), None)
        what = f" sem {refused.get('titulo')}" if refused else ""
        return f"Certo, senhor. Parei a missão {titulo}{what}. Fiz {ok} de {total} passos."
    if status == CANCELED:
        return (f"Missão {titulo} cancelada, senhor. Fiz {ok} de {total} passos"
                f"{'; os outros ficaram de fora' if left else ''}.")
    if motivo == "tempo":
        return f"A missão {titulo} passou do limite de duas horas e eu parei, senhor. Fiz {ok} de {total} passos."
    if motivo == "erro":
        return f"Tive um problema ao conduzir a missão {titulo} e parei, senhor. Fiz {ok} de {total} passos."
    if status == DONE:
        if ok == total:
            return f"Missão {titulo} concluída, senhor: {'o passo deu' if total == 1 else f'os {total} passos deram'} certo."
        miss = ", ".join(s.get("titulo", s["skill"]) for s in optional_failed + [
            s for s in steps if s.get("status") == S_SKIPPED])
        return f"Missão {titulo} concluída, senhor: {ok} de {total} passos deram certo. Ficou sem: {miss}."
    if failed is not None:
        n = steps.index(failed) + 1
        why = failed.get("nota") or "não deu certo"
        alt = " nem pelo caminho alternativo" if failed.get("via_alternativa") else ""
        tail = f" {len(left)} {'passo ficou' if len(left) == 1 else 'passos ficaram'} sem fazer." if left else ""
        return (f"Missão {titulo} interrompida, senhor: {ok} de {total} passos deram certo. O passo {n}, "
                f"{failed.get('titulo')}, não deu certo{alt}: {why.rstrip('.')}.{tail}")
    return f"Missão {titulo} encerrada, senhor. Fiz {ok} de {total} passos."


async def _finish(m: dict, status: str, motivo: str = "") -> str:
    global _live
    m["status"] = status
    m["fim"] = datetime.now().isoformat(timespec="seconds")
    m["relatorio"] = report(m, motivo)
    _clear_offer()
    await _persist(m)
    if status == FAILED:
        _event("error", f"Missão {m.get('titulo')} parou", m["relatorio"])
    else:
        _event("info", f"Missão {m.get('titulo')}", m["relatorio"])
    log.info("Missão %s terminou (%s): %s", m["id"], status, m["relatorio"])
    if _live is m:
        _live = None
    await _say(m["relatorio"])
    return m["relatorio"]


# ------------------------------------------------------------------ controle (skills e "sim")
async def cancel() -> str:
    global _task
    m = active()
    if not m:
        return "Não há nenhuma missão em andamento, senhor."
    task, _task = _task, None
    me = asyncio.current_task()
    if task is not None and not task.done() and task is not me:
        task.cancel()
    for s in m["passos"]:
        if s.get("status") in (S_RUNNING, S_WAITING):
            s["status"], s["nota"] = S_INTERRUPTED, "Cancelado no meio."
    m["status"] = CANCELED
    m["fim"] = datetime.now().isoformat(timespec="seconds")
    m["relatorio"] = report(m)
    _clear_offer()
    await _persist(m)
    _event("info", f"Missão {m.get('titulo')} cancelada", m["relatorio"])
    _forget(m)
    return m["relatorio"]


def _forget(m: dict) -> None:
    global _live
    if _live is m:
        _live = None


async def pause() -> str:
    m = active()
    if not m:
        return "Não há nenhuma missão em andamento, senhor."
    if m["status"] == PAUSED:
        return "A missão já está pausada, senhor. Diga continua a missão quando quiser."
    if m["status"] == STOPPED:
        return "A missão está parada, senhor. Diga continua a missão para seguir ou cancela a missão."
    waiting = m["status"] == WAITING
    for s in m["passos"]:
        if s.get("status") == S_WAITING:  # a pergunta volta a ser feita quando continuar
            s["status"], s["nota"] = S_PENDING, ""
    _clear_offer()
    m["status"] = PAUSED
    await _persist(m)
    if waiting:
        return "Missão pausada, senhor. Pergunto de novo quando o senhor mandar continuar."
    return "Missão pausada, senhor. Termino o passo atual e espero o senhor mandar continuar."


async def resume() -> str:
    m = active()
    if not m:
        return "Não há nenhuma missão para continuar, senhor."
    if m["status"] in (RUNNING, WAITING):
        return "A missão já está em andamento, senhor."
    if _expired(m):
        await _finish(m, FAILED, motivo="tempo")
        return m["relatorio"]
    for s in m["passos"]:
        if s.get("status") in (S_INTERRUPTED, S_WAITING, S_RUNNING):
            s["status"], s["nota"] = S_PENDING, ""
    m["status"] = RUNNING
    await _persist(m)
    if _task is None or _task.done():
        _spawn(_run(m["id"]))
    i = _next_index(m)
    where = f" do passo {i + 1}, {m['passos'][i]['titulo']}" if i is not None else ""
    return f"Continuando a missão {m.get('titulo')}{where}, senhor."


def status_text() -> str:
    m = active()
    if not m:
        last = state.last_finished()
        if last and last.get("relatorio"):
            return f"Nenhuma missão em andamento, senhor. A última: {last['relatorio']}"
        return "Nenhuma missão em andamento, senhor."
    steps = m["passos"]
    ok = sum(1 for s in steps if s.get("status") == S_OK)
    cur = next((s for s in steps if s.get("status") in (S_RUNNING, S_WAITING)), None)
    head = f"Missão {m.get('titulo')}: {ok} de {len(steps)} passos feitos"
    if m["status"] == PAUSED:
        return f"{head}, e ela está pausada, senhor."
    if m["status"] == STOPPED:
        return f"{head}, e ela está parada, senhor. Diga continua a missão para seguir."
    if m["status"] == WAITING and cur:
        return f"{head}. Estou esperando o seu sim para {cur.get('titulo')}, senhor."
    if cur:
        return f"{head}. Agora: {cur.get('titulo')}, senhor."
    return f"{head}, senhor."


async def on_yes(data: dict) -> str:
    """O usuário disse "sim" para o passo que esperava (core/confirm.py chama)."""
    m = active()
    if not m or m.get("id") != data.get("mission_id") or m.get("status") != WAITING:
        return "Essa missão já não está esperando resposta, senhor."
    i = int(data.get("step", -1))
    inner = data.get("inner") or {}
    if not (0 <= i < len(m["passos"])) or not inner.get("name"):
        return "Não encontrei o passo que esperava o sim, senhor."
    step = m["passos"][i]
    step["status"], step["nota"] = S_RUNNING, ""
    m["status"] = RUNNING
    await _persist(m)
    _spawn(_after_yes(m["id"], i, inner, bool(data.get("alt"))))
    return f"Certo, senhor. Seguindo com a missão: {step.get('titulo')}."


async def _after_yes(mid: str, i: int, inner: dict, used_alt: bool) -> None:
    from core.skills import executor

    m = _live
    if not m or m.get("id") != mid:
        return
    _um_turno_so(m)
    try:
        res = await executor.execute(inner["name"], inner.get("args") or {}, _ctx(m, confirmed=True))
        outcome = await _settle(m, i, res, used_alt=used_alt)
        if outcome == "failed" and not m["passos"][i].get("opcional"):
            await _finish(m, FAILED)
            return
        if outcome in ("waiting", "stop"):
            return
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001
        log.exception("Missão %s: erro depois do sim", mid)
        await _finish(m, FAILED, motivo="erro")
        return
    await _run(mid)


async def on_no(data: dict) -> str:
    """O usuário disse "não": passo opcional é pulado e a missão segue; senão, a missão para aqui."""
    m = active()
    if not m or m.get("id") != data.get("mission_id"):
        return "Certo, senhor. Não mexi em nada."
    i = int(data.get("step", -1))
    if not (0 <= i < len(m["passos"])):
        return "Certo, senhor. Não mexi em nada."
    step = m["passos"][i]
    step["status"], step["nota"] = S_SKIPPED, "O senhor não autorizou."
    if step.get("opcional"):
        m["status"] = RUNNING
        await _persist(m)
        _spawn(_run(m["id"]))
        return f"Certo, senhor. Pulei {step.get('titulo')} e sigo com a missão."
    m["status"] = CANCELED
    m["fim"] = datetime.now().isoformat(timespec="seconds")
    m["relatorio"] = report(m, motivo="recusado")
    await _persist(m)
    _event("info", f"Missão {m.get('titulo')} parada no 'não'", m["relatorio"])
    _forget(m)
    return m["relatorio"]


# ------------------------------------------------------------------ reinício
async def recover() -> Optional[str]:
    """Ao ligar o JARVIS: retoma a missão que estava rodando ou avisa que ela parou. Devolve o aviso (ou None)."""
    global _live
    m = state.current()
    if not m or m.get("status") not in ACTIVE:
        return None
    _live = m
    titulo = m.get("titulo", "Missão")
    if _expired(m):
        for s in m["passos"]:
            if s.get("status") in (S_RUNNING, S_WAITING):
                s["status"] = S_INTERRUPTED
        m["status"] = FAILED
        m["fim"] = datetime.now().isoformat(timespec="seconds")
        m["relatorio"] = report(m, motivo="tempo")
        await _persist(m)
        _live = None
        return f"Senhor, reiniciei e a missão {titulo} passou do limite de duas horas; ela parou. {m['relatorio']}"
    if m["status"] == PAUSED:
        await _broadcast(m)
        return f"Senhor, a missão {titulo} continua pausada. Diga continua a missão quando quiser."
    interrupted = None
    for i, s in enumerate(m["passos"]):
        if s.get("status") == S_WAITING:  # o "sim" se perdeu com o reinício: nada rodou, pergunta de novo
            s["status"], s["nota"] = S_PENDING, ""
        elif s.get("status") == S_RUNNING:
            if s.get("permissao") == "read":  # consulta: refazer não tem efeito colateral
                s["status"], s["nota"] = S_PENDING, ""
            else:
                s["status"], s["nota"] = S_INTERRUPTED, "Interrompido por um reinício; não repeti."
                interrupted = (i, s)
        elif s.get("status") == S_INTERRUPTED and interrupted is None:
            interrupted = (i, s)
    if interrupted is not None:
        i, s = interrupted
        m["status"] = STOPPED
        await _persist(m)
        _event("error", f"Missão {titulo} parou num reinício", f"passo {i + 1}: {s.get('skill')}")
        return (f"Senhor, reiniciei no meio da missão {titulo}, no passo {i + 1}, {s.get('titulo')}. Não repeti "
                f"para não fazer duas vezes; diga continua a missão para seguir dali ou cancela a missão.")
    m["status"] = RUNNING
    await _persist(m)
    _spawn(_run(m["id"]))
    i = _next_index(m)
    where = f" do passo {i + 1}" if i is not None else ""
    return f"Senhor, reiniciei no meio da missão {titulo} e já retomei{where}."
