"""V9.6.2: passos próprios das Missões (usados pelas receitas e pelo planejador).

Estas Skills embrulham funções que já existiam fora do motor (modo torcedor, lembrete do jogo, Spotify, triagem
de e-mail) para que uma Missão consiga usá-las pelo executor das Skills, com permissão e prazo.
Ficam FORA da conversa comum (llm=False e sem gatilhos): as frases de sempre ("modo torcedor", "toca a playlist
X") continuam com as funções de antes, e só a missão chama estes passos.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from core.skills import Permission, SkillContext, SkillResult, skill

log = logging.getLogger("jarvis.missions")


def _hour(match: dict) -> str:
    if not match.get("time_known", True):
        return ""
    try:
        return " às " + datetime.fromisoformat(str(match.get("date", ""))).strftime("%H:%M")
    except ValueError:
        return ""


@skill(
    name="ligar_modo_torcedor",
    title="o modo torcedor",
    description="Liga o modo torcedor da central (tema do time, notícias e placar do jogo de hoje ou do próximo).",
    permission=Permission.ACTION,
    llm=False,
    timeout=25,
    examples=["(passo de missão) noite de jogo"],
)
async def ligar_modo_torcedor(ctx: SkillContext) -> SkillResult:
    # Mesmo efeito da frase "modo torcedor" (core/turns.py), sem a leitura das notícias em voz alta
    from modules import fan_mode, prefs, sports_provider

    team = (await asyncio.to_thread(prefs.get_all)).get("fan_team", "palmeiras") or "palmeiras"
    await asyncio.to_thread(prefs.update, {"fan_mode_enabled": True})
    try:
        await asyncio.to_thread(sports_provider.refresh, team)
    except Exception:  # noqa: BLE001 - sem rede, o placar fica o do cache
        log.warning("Modo torcedor (missão): não consegui atualizar o placar", exc_info=True)
    match = await asyncio.to_thread(sports_provider.get_current_or_next_match, team) or {}
    await asyncio.to_thread(sports_provider.record_manual_activation, True, team, match or None)
    await ctx.broadcast({"type": "prefs_updated", "fan_mode_enabled": True, "fan_team": team,
                         "is_match_day": bool(match.get("is_match_day"))})
    info = fan_mode.get_team_info(team) or {}
    name = info.get("name") or team.capitalize()
    cards = [{"type": "fan_score", "data": {"team": info, "match": match}}] if match else []
    opponent = match.get("opponent")
    if opponent and match.get("is_match_day"):
        speech = f"Modo torcedor ligado, senhor. Hoje tem {name} contra o {opponent}{_hour(match)}."
    elif opponent:
        speech = f"Modo torcedor ligado, senhor. O próximo jogo do {name} é contra o {opponent}."
    else:
        speech = "Modo torcedor ligado, senhor."
    return SkillResult(speech=speech, cards=cards, data={"time": name, "adversario": opponent or ""})


@skill(
    name="lembrete_do_jogo",
    title="o lembrete do jogo",
    description="Marca um lembrete antes do próximo jogo do time do modo torcedor.",
    permission=Permission.ACTION,
    llm=False,
    timeout=15,
    params={"type": "object", "properties": {
        "minutos_antes": {"type": "integer", "description": "Quantos minutos antes do jogo (padrão 30)."}}},
)
async def lembrete_do_jogo(ctx: SkillContext, minutos_antes: int = 30) -> SkillResult:
    from modules import sports_provider

    minutos = max(5, min(240, int(minutos_antes or 30)))
    result = await asyncio.to_thread(sports_provider.create_match_reminder, None, minutos)
    if (result or {}).get("status") != "ok":
        return SkillResult(ok=False, speech="Ainda não tenho a agenda dos próximos jogos, senhor.")
    opponent = ((result.get("match") or {}).get("opponent")) or "o adversário"
    return SkillResult(speech=f"Lembrete marcado para {minutos} minutos antes do jogo contra o {opponent}, senhor.")


@skill(
    name="tocar_playlist",
    title="a playlist",
    description="Procura uma playlist no Spotify pelo nome ou tema (ex.: foco profundo) e começa a tocar.",
    permission=Permission.ACTION,
    llm=False,
    timeout=20,
    params={"type": "object", "required": ["busca"], "properties": {
        "busca": {"type": "string", "description": "Nome ou tema da playlist."}}},
)
async def tocar_playlist(ctx: SkillContext, busca: str) -> SkillResult:
    from modules import spotify

    busca = (busca or "").strip()
    if not busca:
        return SkillResult(ok=False, speech="Faltou dizer qual playlist, senhor.")
    text = await asyncio.to_thread(spotify.search_and_play, busca, True)
    if not text or text.startswith("Não encontrei"):
        return SkillResult(ok=False, speech=f"Não encontrei uma playlist de {busca} no Spotify, senhor.")
    return SkillResult(speech=text)


@skill(
    name="resumo_dos_emails",
    title="o resumo dos e-mails",
    description="Resume a caixa de entrada: quantos e-mails chegaram desde ontem e quais pedem uma ação.",
    permission=Permission.READ,
    llm=False,
    timeout=30,
)
async def resumo_dos_emails(ctx: SkillContext) -> SkillResult:
    from modules import briefing, email_triage

    tri = await asyncio.to_thread(email_triage.triage) or {"connected": False}
    seg = briefing._email_segment(tri)  # noqa: SLF001 - mesma frase do briefing da manhã
    if not tri.get("connected"):
        return SkillResult(ok=False, speech="O e-mail ainda não está conectado, senhor.")
    if tri.get("error") or not seg.get("speech"):
        return SkillResult(ok=False, speech="Não consegui acessar a sua caixa de entrada agora, senhor.")
    rows = [{"label": str(i.get("sender", ""))[:40], "value": str(i.get("summary", ""))[:110]}
            for i in (tri.get("items") or [])[:5]]
    card = {"type": "skill", "data": {"tag": "E-MAIL", "source": f"{tri.get('received', 0)} recebidos", "rows": rows}}
    return SkillResult(speech=seg["speech"], cards=[card] if rows else [],
                       data={"recebidos": tri.get("received", 0), "para_agir": tri.get("to_act", 0)})
