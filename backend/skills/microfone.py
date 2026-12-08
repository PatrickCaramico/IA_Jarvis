"""Skill do microfone (V8.11): "microfone só no botão" ou "pode ficar me ouvindo".

V9.6.2: e o modo do meio, "só quando eu chamar Jarvis" (palavra de ativação; ver modules/palavra_jarvis.py),
mais o "Jarvis, para de ouvir" (volta ao botão; vale com a central bloqueada).

Microfone só no botão (padrão): nada fica ouvindo sozinho. O microfone abre quando o senhor toca no 🎙 (ou na tecla
do app do Windows) e fecha ao terminar a frase. Assim o Windows não trata o PC como "em chamada": a música no fone
Bluetooth não fica abafada/distorcida e os outros sons não abaixam.
Ouvindo sempre: "Jarvis, ..." sem tocar em nada (central, bloqueio, palmas e ouvido offline).
"""
from __future__ import annotations

import re
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill

_PUSH = re.compile(r"\b(?:microfone|mic)\s+(?:so|somente|apenas)\s+(?:no|quando\s+eu\s+apertar\s+o|pelo)\s+botao\b"
                   r"|\b(?:para|pare|parar)\s+de\s+(?:me\s+)?(?:ouvir|escutar)\s+(?:o\s+tempo\s+todo|toda\s+hora|sempre)\b"
                   r"|\b(?:desliga|desligue|desativa|desative)\s+(?:a\s+)?escuta\s+continua\b")
_ALWAYS = re.compile(r"\b(?:pode\s+)?(?:fica|ficar|fique)\s+(?:me\s+)?(?:ouvindo|escutando)\s+(?:o\s+tempo\s+todo|sempre|toda\s+hora)\b"
                     r"|\b(?:liga|ligue|ativa|ative)\s+(?:a\s+)?escuta\s+continua\b"
                     r"|\b(?:microfone|mic)\s+sempre\s+(?:ligado|ativo|ouvindo)\b")


# V9.6.2: palavra de ativação ("só quando eu chamar Jarvis")
_WAKE = re.compile(r"\b(?:(?:so|somente|apenas)\s+(?:me\s+)?(?:ou[cv]a|escuta|escute|ouve|ouvir|escutar|responda|responde)"
                   r"|(?:microfone|mic|me\s+ou[cv]a|me\s+escuta|me\s+escute|ouve|ouvir|escuta|escutar)\s+(?:so|somente|apenas))\s+"
                   r"quando\s+eu\s+(?:chamar|falar|disser)(?:\s+(?:o\s+)?(?:seu\s+nome|jarvis))?\b"
                   r"|\b(?:liga|ligue|ativa|ative)\s+(?:a\s+)?palavra\s+(?:de\s+)?ativacao\b")
# "Jarvis, para de ouvir": volta para o microfone só no botão (frase inteira; vale também com a central bloqueada)
_STOP_LISTENING = re.compile(r"^(?:jarvis\s+)?(?:para|pare|parar)\s+de\s+(?:me\s+)?(?:ouvir|escutar)(?:\s+por\s+enquanto)?$"
                             r"|^(?:jarvis\s+)?(?:desliga|desligue|desativa|desative)\s+(?:a\s+)?palavra\s+(?:de\s+)?ativacao$")

SPEECH = {
    "botao": ("Certo, senhor: o microfone só abre quando o senhor tocar no botão. Nada fica ouvindo sozinho, então a "
              "música não é mais atrapalhada."),
    "palavra": ("Certo, senhor: só respondo quando o senhor chamar Jarvis. A escuta é local e nada é gravado. Para "
                "desligar, diga: Jarvis, para de ouvir."),
    "sempre": ("Certo, senhor: volto a ouvir o tempo todo; é só dizer Jarvis. Se a música no fone ficar abafada, diga: "
               "microfone só no botão."),
}


def _parse(norm: str, _original: str) -> Optional[dict]:
    if _WAKE.search(norm):
        return {"modo": "palavra"}
    if _PUSH.search(norm):
        return {"so_no_botao": True}
    if _ALWAYS.search(norm):
        return {"so_no_botao": False}
    return None


async def _apply(ctx: SkillContext, modo: str) -> SkillResult:
    import asyncio

    from modules import palavra_jarvis, prefs

    patch = palavra_jarvis.sync_patch({"mic_mode": modo})
    await asyncio.to_thread(prefs.update, patch)
    await ctx.broadcast({"type": "prefs_updated", "mic_push_to_talk": patch["mic_push_to_talk"], "mic_mode": modo})
    return SkillResult(speech=SPEECH[modo])


@skill(
    name="modo_microfone",
    title="mudar o modo do microfone",
    description=("Escolhe o modo do microfone: só no botão (não atrapalha música nem chamadas), só quando o usuário "
                 "chamar 'Jarvis' (palavra de ativação, escuta local) ou ouvindo o tempo todo."),
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse,
    params={"type": "object", "properties": {"so_no_botao": {"type": "boolean"},
                                             "modo": {"type": "string", "enum": ["botao", "palavra", "sempre"]}}},
    examples=["microfone só no botão", "só me ouça quando eu chamar Jarvis", "pode ficar me ouvindo o tempo todo"],
)
async def modo_microfone(ctx: SkillContext, so_no_botao: Optional[bool] = None, modo: str = "") -> SkillResult:
    if modo not in SPEECH:
        if so_no_botao is None:
            return SkillResult(speech="Qual modo, senhor: só no botão, só quando me chamar, ou o tempo todo?")
        modo = "botao" if so_no_botao else "sempre"
    return await _apply(ctx, modo)


def _parse_stop(norm: str, _original: str) -> Optional[dict]:
    return {} if _STOP_LISTENING.match(norm) else None


@skill(
    name="parar_de_ouvir",
    title="parar de ouvir",
    description="Para de ouvir a palavra 'Jarvis': o microfone volta a abrir só no botão.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_stop,
    params={"type": "object", "properties": {}},
    public=True,  # nada pessoal e só FECHA o microfone: vale com a central bloqueada
    examples=["Jarvis, para de ouvir"],
)
async def parar_de_ouvir(ctx: SkillContext) -> SkillResult:
    return await _apply(ctx, "botao")
