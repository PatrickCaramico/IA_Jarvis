"""Skill Modo Gamer (V9.6.3): "modo gamer" cala o JARVIS e arruma o segundo monitor; "sai do modo gamer" dá um resumo só.

As regras do silêncio estão em modules/modo_gamer.py e as janelas em preset.py. Sair não fecha navegador, guia nem Spotify.
"""
from __future__ import annotations

import asyncio
import logging

from core.skills import Permission, SkillContext, SkillResult, skill
from modules import atencao, modo_gamer
from skills.modo_gamer import preset

log = logging.getLogger("jarvis.skills.modo_gamer")
_J = r"^(?:jarvis\s+)?"
_MODO = r"(?:o\s+)?modo\s+(?:gamer|jogo)"


async def _publicar(e: dict) -> None:
    from core import runtime

    await runtime.manager.broadcast({"type": "prefs_updated", "modo_gamer": e})


async def _montar() -> None:
    try:
        await asyncio.to_thread(preset.montar)
    except Exception:  # noqa: BLE001
        log.exception("Modo Gamer: o preset falhou")
        modo_gamer.anotar_falha("não consegui arrumar as janelas")


def _segundo_monitor() -> bool:
    try:
        return preset.escolher_monitor(preset.get_desktop().monitors()) is not None
    except Exception:  # noqa: BLE001
        log.exception("Modo Gamer: não consegui ver os monitores")
        return False


@skill(
    name="modo_gamer",
    title="ligar o Modo Gamer",
    description="Liga o Modo Gamer: silêncio total no jogo e o navegador e o Spotify no segundo monitor.",
    permission=Permission.ACTION,
    timeout=8,
    triggers=[_J + r"(?:(?:liga|ligar|ativa|ativar|entra\s+no|entrar\s+no|inicia|abre)\s+)?" + _MODO + r"$",
              _J + r"vou\s+jogar(?:\s+agora)?$"],
    examples=["modo gamer", "vou jogar"],
)
async def ligar(ctx: SkillContext) -> SkillResult:
    from core import runtime, session

    ja = await asyncio.to_thread(modo_gamer.ligado)
    if not ja:
        modo_gamer.pegar_falhas()
        await _publicar(await asyncio.to_thread(modo_gamer.definir, True))
    modo_gamer.pedir_voz(session.turn_id)  # a confirmação é a última fala
    if not await asyncio.to_thread(_segundo_monitor):
        return SkillResult(speech="O Modo Gamer já está ligado, senhor." if ja else
                           "Modo Gamer ligado, senhor. Só vi um monitor, então não abri nada.")
    jogando = await asyncio.to_thread(preset.jogo_na_frente)
    runtime.track(_montar())
    if ja:
        return SkillResult(speech="O Modo Gamer já está ligado, senhor. Conferi as janelas do segundo monitor.")
    return SkillResult(speech="Modo Gamer ligado, senhor." + (" Com o jogo na frente, só aproveito o que já está aberto." if jogando else ""))


@skill(
    name="modo_gamer_sair",
    title="sair do Modo Gamer",
    description="Desliga o Modo Gamer e conta, num resumo só, o que ficou esperando.",
    permission=Permission.ACTION,
    timeout=8,
    triggers=[_J + r"(?:sai|sair|saia|desliga|desligar|desativa|desativar|encerra|fecha|termina)\s+(?:do\s+|o\s+)?modo\s+(?:gamer|jogo)$"],
    examples=["sai do modo gamer"],
)
async def sair(ctx: SkillContext) -> SkillResult:
    if not (await asyncio.to_thread(modo_gamer.estado))["ativo"]:
        return SkillResult(speech="O Modo Gamer já está desligado, senhor.")
    await _publicar(await asyncio.to_thread(modo_gamer.definir, False))
    itens = await asyncio.to_thread(atencao.pegar_retidos, {"gamer"})
    falhas = modo_gamer.pegar_falhas()
    partes = ["Modo Gamer desligado, senhor."]
    if itens:
        partes.append(atencao.frase(itens, "Guardei"))
    if falhas:
        partes.append(f"Nas janelas: {'; '.join(falhas)}.")
    return SkillResult(speech=" ".join(partes), cards=[atencao.cartao(itens, "Modo Gamer")] if itens else [])
