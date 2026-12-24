"""Tamanho do briefing por voz (V9.6.3): "quero o briefing curto", "briefing completo sempre", "briefing sem notícias".

O "bom dia" curto (padrão) fala só agenda, pendência, e-mail que pede ação, conta, clima e até 2 notícias. O completo é o
de antes. Quem monta é modules/briefing.py; aqui só se guarda a escolha.
"""
from __future__ import annotations

import re
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill

_J = r"^(?:jarvis\s+)?"
_TAMANHO = re.compile(_J + r"(?:quero|prefiro|deixa|deixe|usa|use|coloca|faz|faca)\s+(?:o\s+(?:meu\s+)?)?(?:briefing|bom\s+dia)\s+(?:mais\s+|sempre\s+)?"
                           r"(?P<t>curto|resumido|completo|inteiro)(?:\s+sempre)?$")
_NOTICIAS = re.compile(_J + r"(?:(?:quero|prefiro|deixa|deixe)\s+)?(?:o\s+)?(?:briefing|bom\s+dia)\s+(?P<n>sem|com)\s+(?:as\s+)?noticias$")


def _parse(norm: str, _o: str = "") -> Optional[dict]:
    n = (norm or "").strip()
    m = _TAMANHO.match(n)
    if m:
        return {"tamanho": "curto" if m["t"] in {"curto", "resumido"} else "completo"}
    m = _NOTICIAS.match(n)
    return {"noticias": m["n"] == "com"} if m else None


@skill(
    name="briefing_ajuste",
    title="ajustar o briefing",
    description="Escolhe se o briefing do bom dia é curto (só o que importa) ou completo, e se ele traz notícias.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse,
    params={"type": "object", "properties": {"tamanho": {"type": "string", "enum": ["curto", "completo"]}, "noticias": {"type": "boolean"}}},
    examples=["quero o briefing curto", "quero o briefing completo", "briefing sem notícias"],
)
def briefing_ajuste(ctx: SkillContext, tamanho: str = "", noticias: Optional[bool] = None) -> SkillResult:
    from modules import prefs

    if not tamanho and noticias is None:
        return SkillResult(ok=False, speech="Curto ou completo, senhor?")
    if tamanho:
        prefs.update({"briefing_curto": tamanho == "curto"})
        return SkillResult(speech="Certo, senhor. No bom dia, só o que importa: agenda, pendência, e-mail, conta, clima e poucas notícias."
                           if tamanho == "curto" else "Certo, senhor. O bom dia volta a trazer todos os assuntos.")
    prefs.update({"briefing_noticias": noticias})
    return SkillResult(speech="Certo, senhor. O bom dia curto volta a trazer notícias." if noticias else "Certo, senhor. Bom dia sem notícias.")
