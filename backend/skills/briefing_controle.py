"""Pausar, continuar e encerrar o briefing por voz ou texto (V9.6.8). O estado mora em core/briefing_flow.py."""
from __future__ import annotations

import re
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill

_J = r"^(?:jarvis[\s,]+)?(?:por\s+favor[\s,]+)?(?:pode\s+)?"
_COM_NOME = [
    ("continuar", rf"{_J}(?:continua|continue|continuar|retoma|retome|retomar|segue|siga|seguir|volta|volte)\s+(?:com\s+)?(?:o|ao|no|pro|para\s+o)\s+briefing$"),
    ("encerrar", rf"{_J}(?:encerra|encerre|encerrar|termina|termine|cancela|cancele|cancelar|para|pare|parar|chega\s+d[eo])\s+(?:com\s+)?(?:o\s+)?briefing$"),
    ("pausar", rf"{_J}(?:pausa|pause|pausar|segura|segure)\s+o\s+briefing$"),
]
_SO_PAUSADO = re.compile(rf"{_J}(?:continua|continue|continuar|retoma|retomar|prossiga|segue|seguir)(?:\s+(?:ai|de\s+onde\s+parou))?$")


def _parse(norm: str, _original: str) -> Optional[dict]:
    from core import briefing_flow

    texto = norm.strip(" .!?")
    acao = next((a for a, rx in _COM_NOME if re.match(rx, texto)), None)
    if acao:
        return {"acao": acao}
    # "continua" sozinho só é do briefing se houver um pausado; fora disso é da música, do livro...
    return {"acao": "continuar"} if briefing_flow.pausado() and _SO_PAUSADO.match(texto) else None


@skill(
    name="briefing_controle",
    title="controlar o briefing",
    description="Pausa, continua de onde parou ou encerra o briefing do dia que está passando.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse,
    params={"type": "object", "required": ["acao"], "properties": {"acao": {"type": "string", "enum": ["pausar", "continuar", "encerrar"]}}},
    examples=["continua o briefing", "pausa o briefing", "encerra o briefing"],
)
async def briefing_controle(ctx: SkillContext, acao: str) -> SkillResult:
    from core import briefing_flow

    # o próprio pedido já pausou o que estava passando (core/turns.py); aqui se decide o que vem depois
    if not briefing_flow.pausado():
        return SkillResult(ok=False, speech="Não há briefing em andamento, senhor.")
    if acao == "continuar":
        if not briefing_flow.continuar_depois():
            return SkillResult(ok=False, speech=briefing_flow.VELHO_SPEECH)
        return SkillResult(speech="Pois não, senhor.")
    if acao == "pausar":
        briefing_flow.segurar()
        return SkillResult(speech="Briefing pausado, senhor. É só dizer continua.")
    briefing_flow.encerrar()
    return SkillResult(speech="Briefing encerrado, senhor.")
