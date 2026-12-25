"""V9.6.4: "desliga o tema de Natal", "liga o tema de festas", "tira a neve". A regra das datas mora em modules/festas.py."""
from __future__ import annotations

import asyncio
import re
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill
from modules import festas, prefs

_J = r"^(?:jarvis\s+)?"
_FESTA = r"(?:festas?|natal|natalino|ano\s+novo|reveillon|fim\s+de\s+ano)"
_NOME = rf"(?:(?:o\s+|a\s+)?(?:tema|modo|decoracao|clima|visual)\s+(?:de\s+|do\s+|das?\s+)?{_FESTA}|(?:a\s+)?neve(?:\s+da\s+tela)?)"
_LIGA = re.compile(rf"{_J}(?:liga|ligue|ativa|ative|coloca|coloque|poe|bota|volta\s+com)\s+{_NOME}$")
_DESLIGA = re.compile(rf"{_J}(?:desliga|desligue|desativa|desative|tira|tire|remove|remova)\s+{_NOME}$")


def _parse(norm: str, _original: str = "") -> Optional[dict]:
    if _DESLIGA.search(norm):
        return {"ligar": False}
    return {"ligar": True} if _LIGA.search(norm) else None


def _data(md: str) -> str:
    return f"{int(md[3:])}/{md[:2]}"


@skill(
    name="tema_de_festas",
    title="mudar o tema de festas",
    description="Liga ou desliga o tema temporário de Natal e Ano Novo nas telas (cores, neve e brilho). Não toca som.",
    permission=Permission.ACTION,
    timeout=6,
    parse=_parse,
    params={"type": "object", "required": ["ligar"], "properties": {"ligar": {"type": "boolean"}}},
    examples=["desliga o tema de Natal", "liga o tema de festas"],
)
async def tema_de_festas(ctx: SkillContext, ligar: bool) -> SkillResult:
    cfg = await asyncio.to_thread(festas.ligar, bool(ligar))
    await ctx.broadcast({"type": "prefs_updated", "festas": prefs.get_all()["festas"]})
    t = festas.tema(st=cfg)
    if ligar:
        if t["festa"]:
            return SkillResult(speech=f"Tema de {festas.NOMES[t['festa']]} ligado, senhor. Ele sai sozinho no fim do dia {_data(cfg[t['festa']][1])}.")
        return SkillResult(speech=f"Tema de festas ligado, senhor. Ele aparece sozinho no Natal, dia {_data(cfg['natal'][0])}, "
                                  f"e no Ano Novo, dia {_data(cfg['ano_novo'][0])}.")
    if t["chave"]:
        return SkillResult(speech=f"Tirei o tema de {festas.NOMES[t['chave'].rsplit('-', 1)[0]]}, senhor. O da próxima festa continua marcado.")
    return SkillResult(speech="Tema de festas desligado, senhor. Ele não aparece mais, até o senhor ligar.")
