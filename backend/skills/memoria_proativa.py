"""V9.6.2: memória proativa. O JARVIS lembra, conecta e OFERECE na hora certa, sempre esperando o "sim".

O que ele oferece (fora do briefing, no máximo UMA sugestão por hora):
- pendência esquecida: o senhor disse "preciso ligar pro dentista" há 2 dias a 3 semanas, aquilo não virou
  lembrete nem tarefa e o JARVIS não tinha oferecido na hora -> "Senhor, na semana passada o senhor falou em ligar
  pro dentista. Quer que eu crie um lembrete para amanhã às 09:00?";
- aniversário de alguém do perfil daqui a 1 a 3 dias -> oferece um lembrete no dia.
No briefing da manhã, as conexões (aniversário, jogo no horário de um compromisso, rotina x agenda) entram na
Leitura JARVIS (modules/perfil_vivo.connections), sem contar para o limite.

Nunca: com a central bloqueada ou no modo visitante, em reunião (modo reunião), gravando uma rotina (modo gravar),
com o jogo do time ao vivo, no modo silencioso, no horário de silêncio, com o JARVIS ocupado ou com outra pergunta
esperando resposta. Cada coisa é sugerida uma vez só (sem insistir). "Para de sugerir isso" (na hora ou depois)
desliga aquele tipo para sempre; "pode voltar a sugerir" religa.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, service, skill

log = logging.getLogger("jarvis.skills.memoria_proativa")

CHECK_EVERY_S = 5 * 60
KINDS = {"pendencia": "pendências esquecidas", "aniversario": "aniversários"}

_STOP = re.compile(r"^(?:jarvis\s+)?(?:para|pare|parar)\s+de\s+(?:me\s+)?(?:sugerir|oferecer)\s*(?P<o_que>.*)$|"
                   r"^(?:jarvis\s+)?nao\s+(?:me\s+)?(?:sugira|sugere|ofereca|oferece)\s+(?:mais\s*(?P<o_que2>.*)|(?:isso|isto)\s+(?:de\s+novo|nunca\s+mais|outra\s+vez))$")
_START = re.compile(r"^(?:jarvis\s+)?(?:pode\s+)?(?:volta|voltar|volte)\s+a\s+(?:me\s+)?(?:sugerir|oferecer)(?:\s+coisas)?$")
_LIST = re.compile(r"^(?:jarvis\s+)?(?:o que (?:eu )?(?:falei|disse) que (?:ia|iria|precisava) fazer|"
                   r"(?:tenho|tem) alguma (?:pendencia|coisa) esquecida|quais (?:sao )?(?:as )?minhas pendencias)\??$")


# ------------------------------------------------------------------ quando NÃO sugerir
def quiet_reason(now: Optional[datetime] = None) -> str:
    """Por que agora não é hora de sugerir ("" = pode). Só leituras rápidas de arquivo (rode numa thread)."""
    from core import confirm, session
    from modules import access, prefs, triggers

    if access.is_restricted():
        return "central bloqueada"
    if session.busy or confirm.pending():
        return "ocupado"
    if prefs.is_silent_mode():
        return "modo silencioso"
    if triggers.is_quiet(now or datetime.now(triggers.SP_TZ)):
        return "horário de silêncio"
    try:
        from skills import context_autopilot

        if (context_autopilot.load_state().get("meeting") or {}).get("active"):
            return "reunião"
    except Exception:  # noqa: BLE001 - na dúvida, não interrompe
        log.exception("Memória proativa: não consegui ler o modo reunião")
        return "reunião?"
    try:
        from skills import modo_gravar

        if modo_gravar.recording():
            return "gravando"
    except Exception:  # noqa: BLE001
        log.exception("Memória proativa: não consegui ler o modo gravar")
        return "gravando?"
    try:
        from modules import sports_provider

        p = prefs._load()  # noqa: SLF001
        if p.get("fan_mode_enabled"):
            match = sports_provider.get_current_or_next_match(p.get("fan_team", "palmeiras"))
            if match.get("status") == "live":
                return "jogo ao vivo"
    except Exception:  # noqa: BLE001
        log.exception("Memória proativa: não consegui ler o jogo do time")
    return ""


# ------------------------------------------------------------------ o que sugerir
def _speak_when(at: datetime, now: datetime) -> str:
    from modules import when

    return when.describe(at, now=now)


def pick(now: Optional[datetime] = None) -> Optional[dict]:
    """A próxima sugestão possível ({kind, key, speech, args, pending_id}) ou None. Respeita o limite por hora,
    o "nunca" e o "uma vez só"; não olha o estado do PC (isso é quiet_reason)."""
    from modules import perfil_vivo
    from skills import intencao

    now = now or datetime.now()
    ts = now.timestamp()
    p = perfil_vivo.forgotten_pending(now)
    if p and perfil_vivo.can_suggest("pendencia", p["id"], ts):
        at = intencao.suggest("amanha", now)
        acao = p["acao"]
        return {"kind": "pendencia", "key": p["id"], "pending_id": p["id"],
                "args": {"texto": acao[:1].upper() + acao[1:], "quando": at.isoformat(timespec="minutes")},
                "speech": (f"Senhor, {perfil_vivo.said_when(p['data'], now)} o senhor falou em {acao}, e não achei lembrete "
                           f"nem tarefa disso. Quer que eu crie um lembrete para {_speak_when(at, now)}?")}
    for b in perfil_vivo.upcoming_birthdays(now.date()):
        if b["dias"] < 1:
            continue
        key = f"aniv-{b['fato']['id']}-{b['data']}"
        if not perfil_vivo.can_suggest("aniversario", key, ts):
            continue
        day = datetime.fromisoformat(b["data"]).replace(hour=9, minute=0)
        quem = b["quem"] or "de alguém próximo"
        dias = "amanhã" if b["dias"] == 1 else f"daqui a {b['dias']} dias"
        return {"kind": "aniversario", "key": key, "pending_id": "",
                "args": {"texto": f"Aniversário {quem}: mandar os parabéns", "quando": day.isoformat(timespec="minutes")},
                "speech": f"Senhor, o aniversário {quem} é {dias}. Quer um lembrete no dia, às 09:00, para mandar os parabéns?"}
    return None


async def check_once(now: Optional[datetime] = None) -> Optional[dict]:
    """Uma rodada: se for hora e houver o que sugerir, oferece (voz + tela) e guarda o "sim" pendente."""
    from core import watchers
    from modules import atencao, perfil_vivo

    if not await asyncio.to_thread(perfil_vivo.proactive_enabled):
        return None
    reason = await asyncio.to_thread(quiet_reason, now)
    if reason:
        log.debug("Memória proativa: sem sugestão agora (%s)", reason)
        return None
    if not await asyncio.to_thread(atencao.pode_oferecer, "sugestao"):
        return None  # V9.6.3: a central de atenção não quer perguntas agora
    sug = await asyncio.to_thread(pick, now)
    if not sug:
        return None
    # V9.6.3: o "sim" só fica valendo, e a sugestão só conta como feita, se a pergunta foi falada
    acao = await watchers.deliver_alert(
        "sugestao", sug["speech"], evento=False, celular=None, extra={"suggestion": f"proativo:{sug['kind']}"},
        pergunta=("skill", {"name": "criar_lembrete_oferta", "args": sug["args"], "message": "", "origin": "proativo",
                            "proativo": sug["kind"]}))
    if acao != "falar":
        return None
    await asyncio.to_thread(perfil_vivo.mark_suggested, sug["kind"], sug["key"], (now or datetime.now()).timestamp())
    if sug["pending_id"]:
        await asyncio.to_thread(perfil_vivo.set_pending_status, sug["pending_id"], "sugerida")
    log.info("Memória proativa: sugeri %s (%s)", sug["kind"], sug["key"])
    return sug


@service("memoria_proativa")
async def memoria_proativa_loop() -> None:
    from modules import modo_leve

    while True:
        await asyncio.sleep(modo_leve.ritmo(CHECK_EVERY_S))
        try:
            await check_once()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - o motor religa o serviço; o erro fica no log
            log.exception("Memória proativa: a rodada falhou")


# ------------------------------------------------------------------ voz
def _parse_stop(norm: str, _o: str) -> Optional[dict]:
    m = _STOP.match(norm.strip())
    if not m:
        return None
    what = (m.group("o_que") or m.group("o_que2") or "").strip(" ?.!")
    if what and not re.search(r"\b(?:isso|isto|coisas|nada|sugest\w+|pendencias?|aniversarios?|lembretes? desses?)\b", what):
        return None  # "para de lembrar o alarme" etc. não é com esta skill
    kind = ("pendencia" if "pendencia" in what else "aniversario" if "aniversario" in what
            else "tudo" if re.search(r"\b(?:coisas|nada|sugestoes)\b", what) else "")
    # V9.6.2: sem tipo, nada de "tipo": "" (o enum não pode ter "": o Gemini recusava TODAS as ferramentas com 400 e a
    # resposta caía no caminho sem ferramentas, uns 30 s mais lenta).
    return {"tipo": kind} if kind else {}


@skill(
    name="parar_sugestoes",
    title="parar as sugestões",
    description=("Para as sugestões proativas do JARVIS: a última que ele fez ('para de sugerir isso'), um tipo "
                 "(pendências, aniversários) ou todas."),
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_stop,
    params={"type": "object", "properties": {"tipo": {"type": "string", "enum": ["pendencia", "aniversario", "tudo"]}}},
    examples=["não sugere isso de novo", "para de sugerir isso", "para de me sugerir coisas"],
)
def parar_sugestoes(ctx: SkillContext, tipo: str = "") -> SkillResult:
    from modules import perfil_vivo

    if tipo == "tudo":
        perfil_vivo.set_proactive(False)
        return SkillResult(speech="Certo, senhor. Não faço mais sugestões por conta própria. Para voltar, diga pode voltar a sugerir.")
    if not tipo:  # V9.6.3: "isso" é a última pergunta que fiz, mesmo que ela já tenha saído da tela
        from core import watchers
        from skills import rotinas_sugeridas

        # a rotina também sai sem pergunta (no resumo, ou quando ele pede a lista): vale a que foi dita por último
        da_rotina = rotinas_sugeridas.quando_a_ultima() > watchers.quando_a_ultima()
        fala = rotinas_sugeridas.parar_a_ultima() if da_rotina else watchers.recusar_ultima_sugestao()
        if fala:
            return SkillResult(speech=fala)
    # sem sugestão recente, "isso" não aponta para nada: antes caía na última de qualquer dia e desligava a errada.
    # O tipo gravado só serve se nada foi sugerido desde que o JARVIS ligou
    kind = tipo or ("" if watchers.quando_a_ultima() else perfil_vivo.last_kind(30 * 60))
    if not kind and perfil_vivo.last_kind():
        return SkillResult(ok=False, speech="Não fiz sugestão na última meia hora, senhor. Diga qual não quer mais: pendências, aniversários ou todas.")
    if not kind:
        return SkillResult(ok=False, speech="Ainda não fiz nenhuma sugestão, senhor. Se quiser, diga para de me sugerir coisas.")
    perfil_vivo.never(kind)
    return SkillResult(speech=f"Entendido, senhor. Não sugiro mais {KINDS.get(kind, 'isso')}.")


@skill(
    name="voltar_sugestoes",
    title="voltar a sugerir",
    description="Religa as sugestões proativas do JARVIS (pendências esquecidas, aniversários).",
    permission=Permission.ACTION,
    timeout=5,
    parse=lambda norm, _o: {} if _START.match(norm.strip()) else None,
    params={"type": "object", "properties": {}},
    examples=["pode voltar a sugerir"],
)
def voltar_sugestoes(ctx: SkillContext) -> SkillResult:
    from modules import perfil_vivo

    perfil_vivo.set_proactive(True)
    return SkillResult(speech="Pode deixar, senhor. Volto a sugerir, no máximo uma vez por hora e sempre perguntando antes.")


@skill(
    name="pendencias_esquecidas",
    title="ver as pendências",
    description=("Lista o que o usuário disse que precisava fazer e ainda não virou lembrete nem tarefa "
                 "(ex.: 'preciso ligar pro dentista')."),
    permission=Permission.READ,
    timeout=5,
    parse=lambda norm, _o: {} if _LIST.match(norm.strip()) else None,
    params={"type": "object", "properties": {}},
    examples=["o que eu falei que ia fazer?"],
)
def pendencias_esquecidas(ctx: SkillContext) -> SkillResult:
    from modules import perfil_vivo

    perfil_vivo.refresh_pendings()
    now = datetime.now()
    items = [p for p in perfil_vivo.pendings() if p.get("status") in {"aberta", "oferecida", "sugerida"}
             and now - datetime.fromisoformat(p["data"]) <= perfil_vivo.PENDING_MAX_AGE + timedelta(days=9)]
    if not items:
        return SkillResult(speech="Nada esquecido, senhor. Tudo o que o senhor disse que ia fazer virou lembrete ou tarefa.",
                           data={"pendencias": []})
    first = items[0]
    speech = (f"{'Uma pendência' if len(items) == 1 else f'{len(items)} pendências'}, senhor. "
              f"A mais antiga: {first['acao']}, {perfil_vivo.said_when(first['data'], now)}. "
              "Se quiser, peço o lembrete: diga me lembra de, e o que for.")
    rows = [{"label": perfil_vivo.said_when(p["data"], now), "value": p["acao"]} for p in items[:8]]
    card = {"type": "skill", "data": {"tag": "PENDÊNCIAS", "source": "o que o senhor disse que ia fazer", "rows": rows}}
    return SkillResult(speech=speech, cards=[card], data={"pendencias": [p["acao"] for p in items]})

