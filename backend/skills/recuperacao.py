"""V9.6.3 (Mega Otimização): o vigia que religa cada parte isolada (modules/recuperacao.py) e "reinicia o JARVIS"."""
from __future__ import annotations

import asyncio
import logging

from core.skills import Permission, SkillContext, SkillResult, service, skill
from modules import recuperacao

log = logging.getLogger("jarvis.recuperacao")
DEPOIS_DA_FALA_S = 4


async def _reiniciar() -> None:
    from modules import access, self_update

    await asyncio.sleep(DEPOIS_DA_FALA_S)
    try:
        await asyncio.to_thread(access.remember_for_restart)  # estava liberada: volta liberada
        ok = await asyncio.to_thread(self_update.restart)
    except Exception:  # noqa: BLE001 - a falha aparece na tela e no log
        log.exception("Não consegui reiniciar o JARVIS")
        ok = False
    if not ok:
        from core import runtime

        await runtime.manager.broadcast({"type": "error", "message": "Não consegui reiniciar. Feche e abra o JARVIS pelo Iniciar-JARVIS."})


@skill(
    name="reiniciar_jarvis",
    title="reiniciar o JARVIS",
    description="Reinicia só o JARVIS (não o computador), para resolver uma parte travada.",
    permission=Permission.CRITICAL,
    timeout=6,
    triggers=[r"^(?:jarvis\s+)?(?:reinicia|reinicie|reiniciar|religa|religue)\s+(?:o\s+jarvis|voce|os?\s+seus?\s+sistemas?)(?:\s+por\s+favor)?$",
              r"^(?:jarvis\s+)?se\s+(?:reinicia|reinicie|religa|religue)$", r"^(?:jarvis\s+)?(?:reinicia|reinicie)\s*-?\s*se$"],
    confirm_text=lambda args: "Reinicio o JARVIS agora, senhor? Fico fora por cerca de um minuto; o PC não reinicia.",
    examples=["reinicia o JARVIS"],
)
async def reiniciar_jarvis(ctx: SkillContext) -> SkillResult:
    from core import runtime

    runtime.track(_reiniciar())
    return SkillResult(speech="Reiniciando, senhor. Volto em cerca de um minuto.")


@service("recuperacao")
async def recuperacao_loop() -> None:
    while True:
        await asyncio.sleep(recuperacao.CONFERE_S)
        for parte in (recuperacao.conferir, recuperacao.conferir_ouvido):
            try:
                await parte()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - uma conferência ruim não para a outra
                log.exception("Recuperação: a conferência falhou")
