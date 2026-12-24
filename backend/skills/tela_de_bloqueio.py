"""Tela de bloqueio por voz (V9.4): mostrar ou tirar o clima e o relógio.

V9.6.3: bloqueada, a tela mostra só relógio, data, clima geral e o estado do JARVIS. Spotify, água, próximo jogo e avatar
não aparecem mais nela; pedir por voz recebe essa explicação, em vez de um "pronto" que não muda nada. O que o senhor
tinha escolhido continua guardado.
"""
from __future__ import annotations

import asyncio
import re
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill

# palavra falada -> chave do cartão (modules/prefs.py LOCK_CARD_KEYS) ou "avatar"
_WIDGETS = [
    ("weather", r"clima|tempo|previsao(?: do tempo)?|temperatura"),
    ("clock", r"relogio|hora|horario"),
    ("spotify", r"spotify|musica|o que (?:esta|ta) tocando"),
    ("water", r"agua|hidratacao"),
    ("fan_match", r"(?:proximo )?jogo|futebol|palmeiras|placar"),
    ("avatar", r"avatar|(?:meu )?rosto|holograma"),
]
NAMES = {"weather": "o clima", "clock": "o relógio", "spotify": "o Spotify", "water": "a água de hoje",
         "fan_match": "o próximo jogo", "avatar": "o seu avatar"}
NA_TELA = ("weather", "clock")  # o que ainda pode aparecer com a central bloqueada

_PLACE = re.compile(r"\b(?:na|no|da|do|pra|para a|para o)\s+(?:tela\s+(?:de\s+)?bloqueio|tela\s+bloqueada|bloqueio)\b")
_ADD = re.compile(r"\b(?:deixa|deixe|coloca|coloque|poe|ponha|bota|mostra|mostre|fixa|fixe|adiciona|adicione|quero|"
                  r"liga|ligue|ativa|ative|aparece|aparecer)\b")
_REMOVE = re.compile(r"\b(?:tira|tire|remove|remova|esconde|esconda|desliga|desligue|desativa|desative|some com|"
                     r"nao (?:quero|mostra|mostre))\b")


def widgets_in(norm: str) -> list[str]:
    found = []
    for key, rx in _WIDGETS:
        if re.search(rf"\b(?:{rx})\b", norm):
            found.append(key)
    return found


def _parse(norm: str, _original: str) -> Optional[dict]:
    if not _PLACE.search(norm):
        return None
    keys = widgets_in(norm)
    if not keys:
        return None
    if _REMOVE.search(norm):
        acao = "tirar"
    elif _ADD.search(norm):
        acao = "mostrar"
    else:
        return None
    return {"widgets": keys, "acao": acao}


def apply(current: list[str], clock: str, widgets: list[str], show: bool) -> tuple[list[str], str, list[str], list[str]]:
    """Parte pura: (cartões novos, estilo do relógio, o que mudou, o que já estava assim). Os cartões antigos ficam como estão."""
    cards, changed, same = list(current), [], []
    for key in widgets:
        tem = clock != "escondido" if key == "clock" else key in cards
        if tem == show:
            same.append(key)
            continue
        changed.append(key)
        if key == "clock":
            clock = "grande" if show else "escondido"
        elif show:
            cards.append(key)
        else:
            cards.remove(key)
    return cards, clock, changed, same


def _names(keys: list[str]) -> str:
    from skills.workspace.layouts import spoken_list

    return spoken_list([NAMES[k] for k in keys])


@skill(
    name="widgets_do_bloqueio",
    title="mudar a tela de bloqueio",
    description=("Mostra ou tira o clima e o relógio da tela de bloqueio. Spotify, água, próximo jogo e avatar não "
                 "aparecem com a central bloqueada."),
    permission=Permission.ACTION,
    timeout=10,
    parse=_parse,
    params={"type": "object", "required": ["widgets", "acao"], "properties": {
        "widgets": {"type": "array", "items": {"type": "string", "enum": [k for k, _ in _WIDGETS]}},
        "acao": {"type": "string", "enum": ["mostrar", "tirar"]},
    }},
    examples=["deixa o clima sempre aparecer na tela de bloqueio", "tira o clima da tela de bloqueio",
              "tira o relógio da tela de bloqueio"],
)
async def widgets_do_bloqueio(ctx: SkillContext, widgets: list, acao: str) -> SkillResult:
    from modules import prefs

    show = acao == "mostrar"
    want = list(dict.fromkeys(widgets))
    fora = [k for k in want if k not in NA_TELA]
    valem = [k for k in want if k in NA_TELA]
    nao = f"{_names(fora).capitalize()} não aparece{'m' if len(fora) > 1 else ''} com a central bloqueada, senhor." if fora else ""
    if not valem:
        return SkillResult(ok=not show, speech=nao + (" Lá ficam só o relógio, o clima e o meu estado." if show else ""))
    p = await asyncio.to_thread(prefs.get_all)
    cards, clock, changed, same = apply(list(p.get("lock_cards") or []), str(p.get("lock_clock_style") or "grande"), valem, show)
    if changed:
        await asyncio.to_thread(prefs.update, lock_cards=cards, lock_clock_style=clock)
        await ctx.broadcast({"type": "prefs_updated", "lock_cards": cards, "lock_clock_style": clock})
    if not changed:
        where = "já está" if len(same) == 1 else "já estão"
        if not show:
            where = "já não aparece" if len(same) == 1 else "já não aparecem"
        speech = f"{_names(same).capitalize()} {where} na tela de bloqueio, senhor."
    elif show:
        speech = f"Pronto, senhor: {_names(changed)} {'ficam' if len(changed) > 1 else 'fica'} na tela de bloqueio."
    else:
        speech = f"Pronto, senhor: tirei {_names(changed)} da tela de bloqueio."
    return SkillResult(speech=f"{speech} {nao}".strip())
