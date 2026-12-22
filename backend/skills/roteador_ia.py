"""Roteador de IA por voz (V9.6.3): qual IA respondeu, quanto já custou no mês e o teto de gasto.

"Jarvis, qual IA você usou?"            -> a rota e o motivo da última resposta
"Jarvis, quanto gastei de IA esse mês?" -> a estimativa do mês
"Jarvis, teto de IA de 30 reais"        -> muda o limite do mês
"Usa o modo caprichado nisso" e "responde rápido" mudam a rota do pedido e ficam em core/turns.py (modules/rota_ia.py
decide). "Por que demorou?" continua na skill saude_do_jarvis, que passou a dizer também a rota.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, service, skill
from modules import rota_ia

log = logging.getLogger("jarvis.roteador_ia")
_J = r"^(?:jarvis\s+)?"
CONFERE_S = 60
CAMBIO_S = 12 * 3600


@skill(
    name="ia_qual_usou",
    title="dizer qual IA usei",
    description="Diz qual inteligência artificial respondeu ao último pedido, por qual rota e por quê.",
    permission=Permission.READ,
    timeout=5,
    llm=False,
    triggers=[_J + r"(?:e\s+)?(?:qual|que)\s+(?:ia|inteligencia(?:\s+artificial)?|modelo)\s+(?:foi\s+que\s+)?(?:(?:voce|vc|tu)\s+)?"
                   r"(?:usou|respondeu|ta\s+usando|esta\s+usando)(?:\s+(?:agora|nisso|nessa|nessa\s+resposta|pra\s+isso|para\s+isso))?$"],
    examples=["qual IA você usou?"],
)
def ia_qual_usou(ctx: SkillContext) -> SkillResult:
    return SkillResult(speech=rota_ia.fala_qual())


@skill(
    name="ia_quanto_gastei",
    title="ver o gasto com IA",
    description="Diz a estimativa do gasto do mês com inteligência artificial e o teto configurado.",
    permission=Permission.READ,
    timeout=5,
    llm=False,
    triggers=[_J + r"(?:quanto|qual)\s+(?:(?:eu|a\s+gente|voce|ja)\s+)*(?:gastei|gastou|gastamos|foi|e|esta|ta)?\s*(?:o\s+)?(?:gasto|custo)?\s*"
                   r"(?:de|com|da|em)\s+(?:a\s+)?(?:ia|inteligencia\s+artificial|claude)(?:\s+(?:esse|este|neste|nesse|no)\s+mes|\s+ate\s+agora)?$"],
    examples=["quanto gastei de IA esse mês?"],
)
def ia_quanto_gastei(ctx: SkillContext) -> SkillResult:
    g = rota_ia.gasto()
    return SkillResult(speech=rota_ia.fala_gasto(), cards=[{"type": "skill", "data": {
        "tag": "GASTO COM IA", "source": "estimativa do mês", "rows": [
            {"label": "Claude", "value": f"cerca de {rota_ia.dinheiro(round(g['reais'], 2) or g['reais'])}"},
            {"label": "Chamadas", "value": str(g["pedidos"])},
            {"label": "Teto do mês", "value": f"{rota_ia.dinheiro(g['teto'])} ({min(999, round(g['parte'] * 100))}% usado)"}]}}])


_IA = r"(?:ia|inteligencia\s+artificial|claude)"
_TETO = re.compile(_J + rf"(?:(?:muda|mude|define|defina|coloca|coloque|poe|aumenta|aumente|diminui|diminua|baixa|baixe)\s+)?(?:o\s+)?(?:meu\s+)?"
                        rf"(?:teto|limite)\s+(?:de\s+gastos?\s+)?(?:de|da|do|com|com\s+a)\s+{_IA}\s+(?:para|pra|em|de|e|a)?\s*(?:r\s*)?(\d{{1,4}})(?:\s+reais)?"
                        r"(?:\s+(?:por|ao)\s+mes)?$")


def _parse_teto(norm: str, original: str) -> Optional[dict]:
    m = _TETO.match(norm)
    return {"reais": int(m.group(1))} if m else None


@skill(
    name="ia_teto",
    title="mudar o teto de gasto com IA",
    description="Muda o teto de gasto do mês com inteligência artificial, em reais.",
    permission=Permission.ACTION,
    timeout=5,
    llm=False,
    parse=_parse_teto,
    params={"type": "object", "properties": {"reais": {"type": "integer", "minimum": 1, "maximum": 1000}}, "required": ["reais"]},
    examples=["muda o teto de IA para 30 reais"],
)
def ia_teto(ctx: SkillContext, reais: int) -> SkillResult:
    rota_ia.definir_teto(reais)
    g = rota_ia.gasto()
    passou = " Esse valor já foi atingido neste mês." if g["parte"] >= 1 else ""
    return SkillResult(speech=f"Teto de IA em {rota_ia.dinheiro(reais)} por mês, senhor. Eu aviso ao chegar em 80%.{passou}")


async def conferir_gasto() -> bool:
    """Avisa uma vez perto do teto e uma vez no teto. Só marca depois de entregar."""
    from core import watchers

    aviso = await asyncio.to_thread(rota_ia.aviso_pendente)
    if not aviso:
        return False
    marca, texto = aviso
    if await watchers.deliver_alert("gasto_ia", texto) == "repetido":
        return False
    await asyncio.to_thread(rota_ia.marcar_aviso, marca)
    return True


@service("gasto_com_ia")
async def gasto_com_ia() -> None:
    cotacao = 0.0
    while True:
        try:
            if time.monotonic() >= cotacao:
                await asyncio.to_thread(rota_ia.conferir_chave)
                ok = await asyncio.to_thread(rota_ia.atualizar_cambio)
                cotacao = time.monotonic() + (CAMBIO_S if ok else 1800)
            await conferir_gasto()
        except Exception:  # noqa: BLE001
            log.exception("Gasto com IA: a conferência falhou")
        await asyncio.sleep(CONFERE_S)
