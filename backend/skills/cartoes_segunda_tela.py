"""Os cartões da segunda tela por voz ou texto (V9.6.8): trazer de volta, fechar, jogar para lá."""
from __future__ import annotations

import asyncio
import re
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill

_J = r"^(?:jarvis[\s,]+)?(?:por\s+favor[\s,]+)?"
_COISA = r"(?:o\s+briefing|os\s+(?:cartoes|cards)(?:\s+do\s+briefing)?)"
_LA = r"(?:(?:a\s+)?(?:outra|segunda)\s+tela|(?:o\s+)?(?:outro|segundo)\s+monitor|(?:a\s+)?tela\s+d[aoe]\s+(?:lado|esquerda|direita))"
_ACOES = [
    ("trazer", rf"{_J}(?:traz|traga|volta|volte|devolve|devolva)\s+{_COISA}(?:\s+de\s+volta)?(?:\s+(?:para|pra)\s+(?:ca|(?:a\s+)?(?:central|tela\s+principal)))?$"),
    ("fechar", rf"{_J}(?:fecha|feche|tira|tire|some\s+com|limpa|limpe)\s+(?:{_COISA}\s+(?:d|n)?{_LA}|{_COISA}|(?:a\s+)?segunda\s+tela)$"),
    ("jogar", rf"{_J}(?:joga|jogue|manda|mande|leva|leve|poe|ponha|coloca|coloque|passa|passe|mostra|mostre)\s+{_COISA}\s+(?:para|pra|pro|na|no|em)\s*{_LA}$"),
]


_TUDO = re.compile(rf"{_J}(?:traz|traga|volta|volte|devolve|devolva|passa|passe)\s+tudo\s+(?:de\s+volta(?:\s+(?:para|pra)\s+(?:ca|aqui|(?:a\s+)?(?:central|tela\s+principal)))?|"
                   r"(?:para|pra)\s+(?:ca|aqui|(?:a\s+)?(?:central|tela\s+principal))|(?:d[aoe]|n[ao])\s+(?:outra|segunda)\s+tela(?:\s+de\s+volta)?)$")


def _parse_tudo(norm: str, _original: str) -> Optional[dict]:
    return {} if _TUDO.match(norm.strip(" .!?")) else None


def _parse(norm: str, _original: str) -> Optional[dict]:
    texto = norm.strip(" .!?")
    return next(({"acao": a} for a, rx in _ACOES if re.match(rx, texto)), None)


@skill(
    name="cartoes_segunda_tela",
    title="mudar os cartões de tela",
    description="Leva os cartões do briefing para a segunda tela, traz de volta para a central ou fecha.",
    permission=Permission.ACTION,
    timeout=12,
    parse=_parse,
    params={"type": "object", "required": ["acao"], "properties": {"acao": {"type": "string", "enum": ["trazer", "fechar", "jogar"]}}},
    examples=["traz os cartões de volta para a central", "fecha os cartões da outra tela", "joga o briefing para a segunda tela"],
)
async def cartoes_segunda_tela(ctx: SkillContext, acao: str) -> SkillResult:
    from modules import telao

    if acao == "jogar":
        motivo = await telao.jogar()
        if not motivo:
            return SkillResult(speech="Cartões na outra tela, senhor.")
        if motivo == "sem_briefing":
            return SkillResult(ok=False, speech="Não há briefing passando agora, senhor.")
        if motivo == "demorou":
            return SkillResult(ok=False, speech="A janela da outra tela não apareceu, senhor. Os cartões seguem na central.")
        return SkillResult(ok=False, speech=f"Não joguei para a outra tela, senhor: {telao.MOTIVOS[motivo]}.")
    if not await telao.fechar("trazido" if acao == "trazer" else "fechado"):
        return SkillResult(ok=False, speech="Não há cartões na outra tela agora, senhor.")
    return SkillResult(speech="Cartões de volta na central, senhor." if acao == "trazer" else "Cartões fechados, senhor.")


@skill(
    name="tudo_de_volta",
    title="trazer tudo para a tela principal",
    description="Traz de volta para a tela principal o que o JARVIS pôs em outra tela: os cartões do briefing e a ilha.",
    permission=Permission.ACTION,
    timeout=12,
    parse=_parse_tudo,
    params={"type": "object", "properties": {}},
    examples=["traz tudo de volta", "traz tudo para a tela principal"],
)
async def tudo_de_volta(ctx: SkillContext) -> SkillResult:
    from modules import desk, ilha_telas, telao

    cartoes = await telao.fechar("trazido")
    mons, ilha = await asyncio.to_thread(ilha_telas.monitores), desk.config()["ilha"]
    onde, principal = ilha_telas.atual(ilha), next((m for m in mons if m.primary), None)
    if principal is None:
        presa = fora = bool(ilha.get("tela"))  # sem ver os monitores, não dá para dizer que ela já está aqui
    elif ilha_telas.serve(principal, mons):
        fora = not ilha_telas.mesma(onde, principal)
        presa = fora and not await asyncio.to_thread(ilha_telas.escolher, principal, mons)
    else:  # sem identidade própria: a escolha guardada pode ser de qualquer uma das duas
        presa = fora = bool(ilha.get("tela"))
    fora = fora and not presa
    vieram = " e ".join([*(["os cartões"] if cartoes else []), *(["a ilha"] if fora else [])])
    if presa:
        return SkillResult(ok=False, speech=("Os cartões voltaram, senhor, mas não" if cartoes else "Não") + " consegui trazer a ilha.")
    if not vieram:
        return SkillResult(speech="Já está tudo na tela principal, senhor.")
    return SkillResult(speech=f"De volta na tela principal, senhor: {vieram}.")
