"""V9.6.3 (Mega Otimização): "Jarvis, modo leve". A regra mora em modules/modo_leve.py."""
from __future__ import annotations

import asyncio
import re
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill
from modules import modo_leve as leve

_NOME = r"modo\s+(?:leve|economico)"
_LIGA = re.compile(rf"^(?:jarvis\s+)?(?:(?:liga|ligue|ativa|ative|entra\s+(?:no|em)|entre\s+(?:no|em)|coloca\s+(?:no|em)|bota\s+(?:no|em)|fica\s+(?:no|em))\s+(?:o\s+)?)?{_NOME}(?:\s+(?:ligado|ativado))?(?:\s+por\s+favor)?$")
_DESLIGA = re.compile(rf"^(?:jarvis\s+)?(?:desliga|desligue|desativa|desative|sai\s+(?:do|de)|saia\s+(?:do|de)|sair\s+(?:do|de)|encerra|tira)\s+(?:o\s+)?{_NOME}(?:\s+por\s+favor)?$")


def _parse(norm: str, _original: str = "") -> Optional[dict]:
    if _DESLIGA.search(norm):
        return {"ativo": False}
    return {"ativo": True} if _LIGA.search(norm) else None


@skill(
    name="modo_leve",
    title="mudar o modo leve",
    description="Liga ou desliga o modo leve do JARVIS: sem animações, telas atualizando mais devagar e tarefas adiáveis para depois.",
    permission=Permission.ACTION,
    timeout=8,
    parse=_parse,
    params={"type": "object", "required": ["ativo"], "properties": {"ativo": {"type": "boolean"}}},
    examples=["modo leve", "desliga o modo leve"],
)
async def modo_leve(ctx: SkillContext, ativo: bool) -> SkillResult:
    e = await asyncio.to_thread(leve.definir, bool(ativo))
    await leve.anunciar(forcar=True)
    if ativo:
        return SkillResult(speech="Modo leve ligado, senhor. Parei as animações e adiei o que pode esperar, até o senhor desligar.")
    resto = {"jogo": " Backup, atualização e varredura continuam esperando o jogo acabar.",
             "gravacao": " Backup, atualização e varredura continuam esperando a gravação acabar."}.get(e.get("esperando") or "", "")
    if e.get("dispensei") == "fraco":  # essa causa não passa: dizer "volta depois que passar" seria falso
        return SkillResult(speech="Modo leve desligado, senhor, e assim fica: este PC tem pouca memória ou poucos núcleos, e isso não muda sozinho. "
                                  "Em jogo, gravação ou bateria ele ainda liga. Para voltar, diga: modo leve." + resto)
    if e.get("dispensei"):
        return SkillResult(speech=f"Modo leve desligado, senhor. Ele tinha ligado porque {leve.MOTIVOS[e['dispensei']]}; só volta sozinho depois que isso passar.{resto}")
    return SkillResult(speech="Modo leve desligado, senhor." + (resto or " Voltei ao normal."))


@skill(
    name="ver_modo_leve",
    title="ver o modo leve",
    description="Diz se o modo leve do JARVIS está ligado e por quê (pedido do usuário, jogo, gravação, bateria, processador no limite).",
    permission=Permission.READ,
    timeout=6,
    triggers=[r"^(?:jarvis\s+)?(?:o\s+)?modo\s+leve\s+(?:esta|ta)\s+(?:ligado|ativo|ativado)$",
              r"^(?:jarvis\s+)?(?:voce|vc)\s+(?:esta|ta)\s+(?:no|em)\s+modo\s+leve$",
              r"^(?:jarvis\s+)?por\s*que\s+(?:voce\s+|vc\s+)?(?:o\s+modo\s+leve\s+(?:esta\s+ligado|ligou)|(?:esta|entrou|ta)\s+(?:no|em)\s+modo\s+leve)$"],
    examples=["o modo leve está ligado?"],
)
def ver_modo_leve(ctx: SkillContext) -> SkillResult:
    e = leve.estado(novo=True)
    if e["ativo"]:
        return SkillResult(speech=f"O modo leve está ligado, senhor, porque {leve.MOTIVOS[e['motivo']]}.")
    fim = " O automático está desligado em Personalizar." if e["leve"] == "nao" else " Ele liga sozinho em jogo, gravação, bateria ou processador no limite."
    return SkillResult(speech="O modo leve está desligado, senhor." + fim)
