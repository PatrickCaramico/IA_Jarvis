"""V9.6.1: latência por etapa de cada turno, numa linha só do log.

    turno=12 caminho=ia skill=0.01 legado=0.04 ia_1o_token=1.82 ia=2.40 voz=2.31 (segundos desde o pedido)

Sem número não dá para saber se uma melhoria de voz ou de IA funcionou. As etapas são marcadas onde já acontecem:
core/turns.py (skill, legado, ia_1o_token, ia) e core/speech.py (voz: quando o som começa no PC ou a fala é
mandada para o aparelho). O turno vive numa ContextVar, que o runtime.track copia para as tarefas da fala.

A linha sai quando a voz começa (depois do fim do turno) ou, sem voz (modo silencioso, erro), VOICE_WAIT_S depois
do fim. Também fica em memória a média das últimas linhas para o Diagnóstico (summary()). Só números: nada pessoal.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Optional

log = logging.getLogger("jarvis.latencia")

VOICE_WAIT_S = 30.0
ORDER = ("skill", "legado", "ia_1o_token", "ia", "voz")
_recent: deque = deque(maxlen=50)


@dataclass
class Turn:
    turn_id: int
    t0: float = field(default_factory=time.monotonic)
    marks: dict = field(default_factory=dict)
    path: str = ""
    finished: bool = False
    logged: bool = False
    avisou: bool = False  # V9.6.3: passou do prazo e ouviu "Um momento, senhor."


_current: ContextVar[Optional[Turn]] = ContextVar("jarvis_turn_timing", default=None)


def start(turn_id: int):
    """Começa a medir um turno. Devolve o token para o reset (o turno acabou)."""
    return _current.set(Turn(turn_id))


def reset(token) -> None:
    try:
        _current.reset(token)
    except ValueError:  # outro contexto: só esquece
        _current.set(None)


def current() -> Optional[Turn]:
    return _current.get()


def mark(stage: str) -> None:
    """Marca o fim de uma etapa (só a primeira vez conta)."""
    t = _current.get()
    if t is not None and stage not in t.marks:
        t.marks[stage] = round(time.monotonic() - t.t0, 2)


def avisou_demora() -> None:
    t = _current.get()
    if t is not None:
        t.avisou = True
        log.info("Pedido demorado: avisei \"um momento\" (turno=%s).", t.turn_id)


def line(t: Turn) -> str:
    parts = [f"turno={t.turn_id}", f"caminho={t.path or 'local'}"]
    parts += [f"{k}={t.marks[k]:.2f}" for k in ORDER if k in t.marks]
    return " ".join(parts)


def _emit(t: Turn) -> None:
    if t.logged:
        return
    t.logged = True
    log.info("%s (s)", line(t))
    _recent.append({"ts": time.time(), "caminho": t.path or "local", **({"avisou": True} if t.avisou else {}), **{k: t.marks[k] for k in ORDER if k in t.marks}})


def finish(path: str = "") -> None:
    """O turno respondeu. Escreve a linha agora se a voz já começou; senão, espera a voz (ou VOICE_WAIT_S)."""
    t = _current.get()
    if t is None or t.finished:
        return
    t.finished = True
    t.path = path or ("ia" if "ia" in t.marks else "skill" if "skill_ok" in t.marks else
                      "legado" if "legado" in t.marks else "local")
    t.marks.pop("skill_ok", None)
    if "voz" in t.marks:
        _emit(t)
        return
    try:
        asyncio.get_running_loop().call_later(VOICE_WAIT_S, _emit, t)
    except RuntimeError:
        _emit(t)


def voice_started() -> None:
    """A fala do turno começou (som no PC ou mandada para o aparelho)."""
    t = _current.get()
    if t is None or "voz" in t.marks:
        return
    mark("voz")
    if t.finished:
        _emit(t)


def ultimo(validade_s: float = 1800) -> Optional[dict]:
    """O último pedido medido (V9.6.3: "por que você demorou para responder?"), se for recente."""
    t = _recent[-1] if _recent else None
    return dict(t) if t and time.time() - t["ts"] <= validade_s else None


def summary() -> dict:
    """Médias das últimas linhas por etapa (para o Diagnóstico)."""
    out: dict = {"turnos": len(_recent)}
    demorados = sum(1 for r in _recent if r.get("avisou"))
    if demorados:
        out["avisos_de_demora"] = demorados
    for k in ORDER:
        vals = [r[k] for r in _recent if k in r]
        if vals:
            out[k] = round(sum(vals) / len(vals), 2)
    return out


def reset_for_tests() -> None:
    _recent.clear()
    _current.set(None)
