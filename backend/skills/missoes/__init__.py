"""Skill Missões (V9.6.2): o usuário dá um objetivo e o JARVIS planeja e executa os passos com as Skills.

Frases (caminho rápido, sem IA na escolha da skill; o plano em si é montado pela IA):
- "inicia a missão de deixar o PC pronto para trabalhar", "missão: preparar a noite de jogo"
- receitas prontas: "noite de jogo", "me deixa pronto para trabalhar",
  "pesquisa sobre carros elétricos e manda o resumo pro celular"
- "como está a missão?", "pausa a missão", "continua a missão", "cancela a missão"
O plano é montado pela IA (core/missions/planner.py), com as Skills como funções e as receitas prontas.

O motor fica em core/missions/ (planejador, executor e estado). Os passos próprios das receitas (modo torcedor,
lembrete do jogo, playlist, e-mails) estão em passos.py.
"""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Optional

from core.missions import planner, recipes, runner
from core.skills import Permission, SkillContext, SkillResult, service, skill
from skills.missoes import passos  # noqa: F401 - registra os passos próprios das missões

log = logging.getLogger("jarvis.missions")

_START_RE = re.compile(
    r"^(?:jarvis[\s,]+)?(?:(?:inicia|inicie|iniciar|comeca|comece|comecar|cria|crie|criar|monta|monte|montar|"
    r"abre|abra|faz|faca|nova)\s+(?:uma\s+|a\s+|essa\s+)?missao|missao)\b[\s:,]*(?:de\s+|para\s+|pra\s+)?"
    r"(?P<objetivo>.*)$")
_MISSION_WORD = re.compile(r"miss[aã]o\b[\s:,]*(?:de\s+|para\s+|pra\s+)?", re.I)


def _original_goal(message: str, norm_goal: str) -> str:
    """O objetivo como foi dito (com acentos): o que vem depois de "missão" na frase original."""
    m = _MISSION_WORD.search(message or "")
    text = (message[m.end():] if m else "").strip(" .,!?:")
    return text or norm_goal


def _parse_start(norm: str, message: str) -> Optional[dict]:
    m = _START_RE.search(norm)
    if m:
        goal = m.group("objetivo").strip(" .,!?")
        return {"objetivo": _original_goal(message, goal) if goal else ""}
    if recipes.match(norm):
        return {"objetivo": (message or norm).strip(" .,!?")}
    return None


@skill(
    name="iniciar_missao",
    title="a missão",
    description=("Inicia uma MISSÃO: planeja e executa em sequência várias habilidades para cumprir um objetivo com "
                 "mais de uma etapa (ex.: 'me deixa pronto para trabalhar', 'prepara a noite de jogo', 'pesquisa X "
                 "e manda pro celular'). Use só quando o pedido tiver várias etapas ou o usuário falar em missão."),
    permission=Permission.ACTION,
    # o plano é a própria IA montando (até LLM_TURN_BUDGET_S): dentro de um turno da IA estouraria o prazo dele,
    # então fica fora do function calling da conversa e entra pelas frases (missão… e as receitas).
    llm=False,
    timeout=70,
    parse=_parse_start,
    params={"type": "object", "required": ["objetivo"], "properties": {
        "objetivo": {"type": "string", "description": "O objetivo da missão, com as palavras do usuário."}}},
    examples=["noite de jogo", "me deixa pronto para trabalhar", "pesquisa sobre energia solar e manda pro celular",
              "inicia a missão de organizar meu dia"],
)
async def iniciar_missao(ctx: SkillContext, objetivo: str) -> SkillResult:
    objetivo = (objetivo or "").strip()
    if not objetivo:
        return SkillResult(ok=False, speech="Qual é o objetivo da missão, senhor?")
    current = runner.active()
    if current:
        return SkillResult(ok=False, speech=f"Já há uma missão em andamento, {current.get('titulo')}. "
                                            f"Diga cancela a missão para começar outra, senhor.")
    from core.skills.router import _norm

    plan = await planner.make_plan(objetivo, ctx.norm or _norm(objetivo))
    if not plan.ok:
        return SkillResult(ok=False, speech="Não consegui montar um plano seguro para isso com as minhas habilidades, "
                                            "senhor. Nada foi feito.")
    mission = runner.new_mission(plan, objetivo, ctx.user_name, ctx.device, ctx.remote)
    await runner.start(mission)
    n = len(plan.passos)
    speech = f"Missão {mission['titulo']}: {n} {'passo' if n == 1 else 'passos'}. Começando, senhor."
    if plan.cortados:
        speech += f" O plano passou de {planner.MAX_STEPS} passos; fiquei com os {planner.MAX_STEPS} primeiros."
    return SkillResult(speech=speech, data={"missao": runner.view(mission)})


@skill(
    name="status_da_missao",
    title="o andamento da missão",
    description="Diz em que passo está a missão em andamento (ou como terminou a última).",
    permission=Permission.READ,
    timeout=5,
    triggers=[r"\b(?:status|andamento|progresso|situacao)\s+da\s+missao\b",
              r"\bcomo (?:esta|anda|vai|ta)\s+a\s+missao\b",
              r"\b(?:em que|qual)\s+passo\b.*\bmissao\b"],
    examples=["como está a missão?", "status da missão"],
)
async def status_da_missao(ctx: SkillContext) -> SkillResult:
    m = runner.active()
    if m:
        await runner._broadcast(m)  # noqa: SLF001 - traz o cartão MISSÃO de volta para a tela
    return SkillResult(speech=runner.status_text())


@skill(
    name="cancelar_missao",
    title="cancelar a missão",
    description="Cancela na hora a missão em andamento (o passo atual é interrompido).",
    permission=Permission.ACTION,
    timeout=10,
    triggers=[r"\b(?:cancela|cancele|cancelar|aborta|aborte|abortar|para|pare|parar|encerra|encerre|encerrar)\s+"
              r"(?:a\s+|essa\s+)?missao\b"],
    examples=["Jarvis, cancela a missão"],
)
async def cancelar_missao(ctx: SkillContext) -> SkillResult:
    return SkillResult(speech=await runner.cancel())


@skill(
    name="pausar_missao",
    title="pausar a missão",
    description="Pausa a missão em andamento depois do passo atual.",
    permission=Permission.ACTION,
    timeout=10,
    triggers=[r"\b(?:pausa|pause|pausar|segura|segure)\s+(?:a\s+|essa\s+)?missao\b"],
    examples=["pausa a missão"],
)
async def pausar_missao(ctx: SkillContext) -> SkillResult:
    return SkillResult(speech=await runner.pause())


@skill(
    name="retomar_missao",
    title="continuar a missão",
    description="Continua a missão pausada (ou parada por um reinício) a partir do passo que faltou.",
    permission=Permission.ACTION,
    timeout=10,
    triggers=[r"\b(?:continua|continue|continuar|retoma|retome|retomar|segue|siga|despausa|despause)\s+"
              r"(?:com\s+)?(?:a\s+|essa\s+)?missao\b"],
    examples=["continua a missão"],
)
async def retomar_missao(ctx: SkillContext) -> SkillResult:
    return SkillResult(speech=await runner.resume())


RECOVER_DELAY_S = 20


@service("missoes_retomar")
async def missoes_retomar() -> None:
    """Ao ligar o JARVIS: retoma a missão interrompida por um reinício, ou avisa que ela parou (roda uma vez)."""
    await asyncio.sleep(RECOVER_DELAY_S)  # deixa a central e a voz subirem antes de falar
    try:
        text = await runner.recover()
    except Exception:  # noqa: BLE001
        log.exception("Missões: não consegui retomar a missão depois do reinício")
        from modules import event_log

        event_log.add("error", "Missões: não consegui retomar a missão depois do reinício.")
        return
    if text:
        await runner._say(text)  # noqa: SLF001
