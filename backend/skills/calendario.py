"""Calendário na tela (V9.6.5): "abre o calendário", "mostra o calendário da semana", "calendário do dia 10 de janeiro".

Abre a janela no aparelho que pediu. A voz não lê os compromissos: para ouvir, há "o que tenho hoje?".
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill

_COM_ANO = re.compile(r"\b(?:19|20)\d{2}\b|\d/\d{1,2}/\d{2}\b")
PASSOU_HA_POUCO = timedelta(days=31)
_PEDE = re.compile(r"^(?:jarvis\s+)?(?:(?:me\s+)?(?:abre|abrir|abra|mostra|mostrar|mostre|quero\s+ver|ver)\s+)?(?:o\s+|meu\s+|no\s+|a\s+)?calendario(?P<resto>(?:\s.*)?)$")
_NO_CALENDARIO = re.compile(r"^(?:jarvis\s+)?(?:me\s+)?(?:mostra|abre|quero\s+ver)\s+(?P<resto>.+?)\s+no\s+(?:meu\s+)?calendario$")


def _parse(norm: str, original: str) -> Optional[dict]:
    m = _PEDE.match(norm) or _NO_CALENDARIO.match(norm)
    if not m:
        return None
    resto = re.sub(r"\b(?:do|da|de|no|na|o|a|para|pra|google|jarvis|virtual|desta|deste|dessa|desse|esta|este|essa|esse|minha|meu)\b", " ", m.group("resto"))
    resto = " ".join(resto.split())
    if not resto:
        return {"vista": "mes"}
    from skills.datas import parse_date

    texto = m.group("resto") if "/" not in original else original.lower()
    achou = parse_date(texto)
    # Revisão do #267: em dezembro, "10 de janeiro" abria o janeiro que passou. Sem ano, vale a próxima vez; o que passou há até um mês
    # fica onde está ("dia 20", dito no dia 25). Com o ano dito, vale o ano dito.
    if achou and not _COM_ANO.search(texto) and achou[0] < date.today() - PASSOU_HA_POUCO:
        achou = parse_date(texto, direction="future")
    if achou:
        return {"vista": "dia", "dia": achou[0].isoformat()}
    if resto in {"semana", "mes"}:
        return {"vista": resto}
    return None  # "calendário do brasileirão": não é este


@skill(
    name="calendario_abrir",
    title="abrir o calendário",
    description="Abre na tela o calendário com os compromissos do Google Agenda, por mês, semana ou dia.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse,
    params={"type": "object", "properties": {"vista": {"type": "string", "enum": ["mes", "semana", "dia"]},
                                             "dia": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}}},
    examples=["abre o calendário", "mostra o calendário da semana", "calendário do dia 10 de janeiro"],
)
async def calendario_abrir(ctx: SkillContext, vista: str = "mes", dia: str = "") -> SkillResult:
    await ctx.broadcast({"type": "open_panel", "panel": "calendario", "vista": vista, "dia": dia, "client_id": ctx.device})
    return SkillResult(speech="Está na tela, senhor.")
