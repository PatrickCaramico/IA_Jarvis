"""V9.6.2: controlar o timer pela voz — pausar, continuar e a contagem falada dos últimos segundos.

Criar, cancelar, somar tempo ("mais 5 minutos no timer") e "quanto falta" continuam nas funções de timer de
`modules/tools.py`; aqui só o que faltava. O timer também fica sempre à vista (pílula na central, no Modo Desk, na
ilha e no bloqueio: `frontend/src/components/TimerPill.jsx`).
"""
from __future__ import annotations

import re
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill

_TIMER = r"(?:o\s+|os\s+|meu\s+)?(?:timer|timers|temporizador|cronometro)"


def _pick(nome: str, want_paused: bool) -> tuple[Optional[int], str]:
    """O timer pedido: pelo nome, ou o único no estado certo. Devolve (id, frase de erro)."""
    from modules import tools

    candidates = {tid: j for tid, j in tools._timers.items() if (j.get("paused_left") is not None) == want_paused}
    if not tools._timers:
        return None, "Não há nenhum timer ativo, senhor."
    if nome:
        tid = tools._find_timer(nome.lower())
        if tid is not None and tid in candidates:
            return tid, ""
    if len(candidates) == 1:
        return next(iter(candidates)), ""
    if not candidates:
        return None, ("Esse timer já está pausado, senhor." if want_paused is False
                      else "Nenhum timer está pausado, senhor.")
    names = ", ".join(j["label"] or "sem nome" for j in candidates.values())
    return None, f"Qual deles, senhor? {names}."


_FALADA = re.compile(r"^(?:jarvis\s+)?(?P<verbo>liga|ligue|ativa|ative|desliga|desligue|desativa|desative)\s+(?:a\s+)?"
                     r"contagem\s+(?:falada|regressiva falada|em voz alta)(?:\s+do\s+timer)?$")


def _parse_falada(norm: str) -> Optional[dict]:
    m = _FALADA.match(norm.strip(" .!?"))
    if not m:
        return None
    return {"ligar": "desliga" if m.group("verbo").startswith("des") else "liga"}


def _label(tid: int) -> str:
    from modules import tools

    label = tools._timers[tid]["label"]
    return f" de {label}" if label else ""


@skill(
    name="pausar_timer",
    sempre=True,  # V9.6.6: vai para a IA em todo pedido (core/skills/selector.py)
    title="pausar o timer",
    description="Pausa um timer em andamento (o aviso do fim só sai depois de continuar). Diga o nome se houver vários.",
    permission=Permission.ACTION,
    timeout=5,
    triggers=[rf"^(?:jarvis\s+)?(?:pausa|pause|pausar|congela|congele|segura|segure)\s+{_TIMER}(?:\s+(?:do|da|de)\s+(?P<nome>.+))?$"],
    params={"type": "object", "properties": {"nome": {"type": "string", "description": "Nome do timer (pizza, arroz)."}}},
    examples=["pausa o timer", "pausa o timer da pizza"],
)
async def pausar_timer(ctx: SkillContext, nome: str = "") -> SkillResult:
    from modules import tools

    tid, err = _pick(nome, want_paused=False)
    if tid is None:
        return SkillResult(ok=False, speech=err)
    label = _label(tid)
    tools._pause_timer(tid)
    return SkillResult(speech=f"Timer{label} pausado, faltando {tools._left_text(tools._timers[tid])}, senhor.")


@skill(
    name="continuar_timer",
    sempre=True,  # V9.6.6: vai para a IA em todo pedido (core/skills/selector.py)
    title="continuar o timer",
    description="Continua (retoma) um timer pausado.",
    permission=Permission.ACTION,
    timeout=5,
    triggers=[rf"^(?:jarvis\s+)?(?:continua|continue|continuar|retoma|retome|retomar|despausa|despause|solta|volta)\s+"
              rf"{_TIMER}(?:\s+(?:do|da|de)\s+(?P<nome>.+))?$"],
    params={"type": "object", "properties": {"nome": {"type": "string", "description": "Nome do timer."}}},
    examples=["continua o timer", "retoma o timer do arroz"],
)
async def continuar_timer(ctx: SkillContext, nome: str = "") -> SkillResult:
    from modules import tools

    tid, err = _pick(nome, want_paused=True)
    if tid is None:
        return SkillResult(ok=False, speech=err)
    label = _label(tid)
    tools._resume_timer(tid)
    return SkillResult(speech=f"Timer{label} rodando de novo. Faltam {tools._left_text(tools._timers[tid])}, senhor.")


@skill(
    name="contagem_falada_timer",
    title="contagem falada do timer",
    description="Liga ou desliga o aviso falado 'Dez segundos, senhor.' antes de cada timer acabar.",
    permission=Permission.ACTION,
    timeout=5,
    parse=lambda norm, _o: _parse_falada(norm),
    params={"type": "object", "properties": {"ligar": {"type": "string", "enum": ["liga", "desliga"]}},
            "required": ["ligar"]},
    examples=["liga a contagem falada do timer", "desliga a contagem falada"],
)
def contagem_falada_timer(ctx: SkillContext, ligar: str) -> SkillResult:
    from modules import prefs

    on = ligar == "liga"
    prefs.update({"timer_voz_final": on})
    if on:
        return SkillResult(speech="Combinado, senhor. Aviso dez segundos antes de cada timer acabar.")
    return SkillResult(speech="Certo, senhor. Sem aviso antes do fim do timer.")
