"""V9.6.2: Saúde do JARVIS por voz — "Jarvis, como você está?", "por que você demorou hoje?", "você caiu essa semana?".

Lê os registros que já existem (modules/saude.py: ligar.log, eventos do Windows, jarvis.log, guardião,
backend-erro.log) e responde em uma a três frases, sempre com os números reais. O mesmo relatório alimenta a aba
🩺 SAÚDE da Central de Agentes (/api/health/report) e uma linha do briefing da manhã, só quando há algo a dizer.

Serviço de fundo: a cada 5 min anota que o JARVIS está no ar (data/saude.json, para as horas no ar) e, a cada 30 min,
guarda o resumo do dia e confere se ele deixou de ligar com o Windows dois dias seguidos. Nesse caso, um aviso só
(central e celular, com o motivo provável), sem voz e sem repetir para o mesmo dia.
"""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Optional

from core import turn_timing
from core.skills import Permission, SkillContext, SkillResult, service, skill
from modules import autodiagnostico, rota_ia, saude

log = logging.getLogger("jarvis.skills.saude")

BEAT_MIN = 5
CHECK_EVERY = 6  # batidas (30 min)
VERIFICAR_A_CADA = 2  # batidas (10 min): as peças do JARVIS (V9.6.3)
REPORT_TIMEOUT_S = 15

_V = r"(?:voce|vc)"
_PRE = r"^(?:(?:oi|ola|e ai|ei)\s+)?(?:jarvis\s+)?(?:(?:oi|ola|e ai)\s+)?(?:tudo bem\s+)?"
_STATUS = (
    re.compile(rf"{_PRE}como\s+(?:{_V}\s+(?:esta|ta|vai|anda)|vai\s+{_V})(?:\s+(?:hoje|jarvis|ai))*$"),
    re.compile(r"\b(?:saude|status)\s+do\s+jarvis\b"),
    re.compile(r"\bcomo\s+(?:esta|anda|vai)\s+(?:a\s+)?(?:sua|tua)\s+saude\b"),
    re.compile(rf"^(?:jarvis\s+)?{_V}\s+(?:esta|ta)\s+bem(?:\s+jarvis)?$"),
)
_SPEED = (
    re.compile(rf"\bpor\s*que\s+{_V}\s+(?:demorou|esta|ta|anda)\b.*\b(?:responder|resposta|lento|devagar)\b"),
    re.compile(rf"\b{_V}\s+(?:esta|ta|anda)\s+(?:muito\s+)?(?:lento|devagar)\b"),
    re.compile(r"^(?:jarvis\s+)?(?:e\s+)?por\s*que\s+(?:demorou|a\s+demora)(?:\s+(?:tanto|assim))?$"),  # V9.6.3
)
_STARTUP = (
    re.compile(rf"\bpor\s*que\s+{_V}\s+(?:demorou|levou tanto)\b"),
    re.compile(rf"\b{_V}\s+demorou\s+(?:muito\s+|tanto\s+)?(?:pra|para)\s+(?:ligar|abrir|iniciar|subir)\b"),
    re.compile(rf"\b{_V}\s+ligou\s+sozinho\b"),
)
_FALLS = (
    re.compile(rf"\b{_V}\s+(?:caiu|travou|reiniciou|ficou fora do ar)\b"),
    re.compile(rf"\bquantas\s+vezes\s+{_V}\s+caiu\b"),
)


def _parse(norm: str, _original: str) -> Optional[dict]:
    text = re.sub(r"\s+", " ", norm or "").strip()
    for foco, patterns in (("rapidez", _SPEED), ("quedas", _FALLS), ("subida", _STARTUP), ("geral", _STATUS)):
        if any(p.search(text) for p in patterns):
            return {"foco": foco}
    return None


def _card(r: dict) -> dict:
    lg, na, pd = r["logins"], r["no_ar"], r["pedidos"]
    marks = "".join({"ok": "✅", "reserva": "⚠️", "falhou": "❌"}[i["status"]] for i in lg["items"])
    rows = [{"label": "Ligou com o Windows", "value": f"{marks} {lg['sozinho']} de {lg['total']} sozinho" if lg["total"] else "sem registro"},
            {"label": "No ar", "value": f"{na['horas']:.0f} h · {na['quedas']} queda(s)".replace(".", ",")}]
    if pd.get("mediana_semana_s"):
        rows.append({"label": "Pedidos", "value": f"mediana {pd['mediana_semana_s']:.1f} s".replace(".", ",")})
    if lg.get("ultima") and "pronto_s" in lg["ultima"]:
        rows.append({"label": "Última subida", "value": f"login → pronto em {lg['ultima']['pronto_s']} s"})
    return {"type": "skill", "data": {"tag": "🩺 SAÚDE DO JARVIS", "source": f"últimos {r['dias']} dias", "rows": rows}}


MARCA = {"ok": "✅", "atencao": "⚠️", "fora": "❌", "nao_sei": "❔"}


def cartao_pecas(itens: list[dict], fonte: str = "verificado agora") -> dict:
    ordem = sorted(itens, key=lambda x: ("fora", "atencao", "nao_sei", "ok").index(x["status"]))
    return {"type": "skill", "data": {"tag": "🩺 COMO EU ESTOU", "source": fonte, "rows": [
        {"label": f"{MARCA[x['status']]} {x['nome']}",
         "value": x["detalhe"] + (" (por causa da internet)" if x.get("por_causa") else "")} for x in ordem]}}


def _data(r: dict) -> dict:
    """Resumo para a IA explicar (sem as listas longas)."""
    lg, na, pd = r["logins"], r["no_ar"], r["pedidos"]
    return {"logins": {k: lg[k] for k in ("total", "sozinho", "reserva", "falhou", "mediana_pronto_s", "pior_pronto_s")},
            "ultima_entrada": lg.get("ultima"),
            "no_ar": {k: na[k] for k in ("horas", "quedas", "religadas", "desistiu", "ultima_queda")},
            "pedidos": {k: pd[k] for k in ("mediana_semana_s", "mediana_anterior_s", "ficando_lento", "mais_lento")},
            "nivel": r["nivel"]}


SPEECH = {"geral": saude.speech_status, "subida": saude.speech_startup, "quedas": saude.speech_falls,
          "rapidez": saude.speech_speed}


@skill(
    name="saude_do_jarvis",
    title="ver a saúde do JARVIS",
    description=("Diz como o próprio JARVIS está: se ligou sozinho com o Windows nos últimos logins, quanto tempo levou "
                 "para ficar pronto, se caiu ou foi religado pelo guardião na semana e quão rápido responde aos pedidos. "
                 "Em 'geral', verifica também as peças agora: internet, IA, voz, microfone, som, agenda, disco, backup e versão. "
                 "Use para 'como você está?', 'por que você demorou hoje?', 'por que você demorou para responder?', 'você caiu essa semana?', 'você está lento?'."),
    permission=Permission.READ,
    timeout=REPORT_TIMEOUT_S + 3,
    parse=_parse,
    params={"type": "object", "properties": {"foco": {
        "type": "string", "enum": ["geral", "subida", "quedas", "rapidez"],
        "description": "geral (resumo), subida (ligar com o Windows / demora para ligar), quedas, rapidez (pedidos)."}}},
    examples=["Jarvis, como você está?", "por que você demorou para responder?", "por que você demorou hoje?", "você caiu essa semana?", "você está lento?"],
)
async def saude_do_jarvis(ctx: SkillContext, foco: str = "geral") -> SkillResult:
    ultima = turn_timing.ultimo()  # antes deste pedido entrar na conta
    pecas = asyncio.create_task(autodiagnostico.verificar(True)) if foco == "geral" else None
    try:
        r = await asyncio.wait_for(asyncio.to_thread(saude.report), timeout=REPORT_TIMEOUT_S)
    except Exception:  # noqa: BLE001 - registro ilegível ou lento: frase honesta e o detalhe no log
        log.exception("Saúde do JARVIS: não consegui montar o relatório")
        if pecas:
            itens = await pecas
            if itens:  # os registros da semana falharam, mas as peças de agora foram vistas
                return SkillResult(speech=autodiagnostico.fala_geral(itens, "Não consegui ler os registros da semana, senhor, mas o que "
                                                                     "verifiquei agora está funcionando.", "atencao"),
                                   cards=[cartao_pecas(itens)])
        return SkillResult(ok=False, speech="Não consegui ler os meus registros agora, senhor. Tente de novo em instantes.")
    speech = SPEECH.get(foco, saude.speech_status)(r)
    cards, data = [_card(r)], _data(r)
    if foco == "rapidez":
        rota = rota_ia.ULTIMA if ultima and ultima.get("caminho") == "ia" else {}
        porque = f" Usei a rota {rota_ia.ROTULOS[rota['rota']]}: {rota['motivo']}." if rota else ""  # V9.6.3
        speech = f"{autodiagnostico.fala_ultima_resposta(ultima)}{porque} {speech}".strip()
    if pecas:
        itens = await pecas
        speech = autodiagnostico.fala_geral(itens, speech, r["nivel"])
        if itens:
            cards.insert(0, cartao_pecas(itens))
            data["pecas"] = [{k: x[k] for k in ("nome", "status", "detalhe")} for x in itens]
    return SkillResult(speech=speech, cards=cards, data=data)


# ------------------------------------------------------------------ serviço: horas no ar e o aviso de 2 dias
async def _check() -> None:
    from core import watchers
    from core.skills import registry
    from modules import event_log

    r = await asyncio.wait_for(asyncio.to_thread(saude.report), timeout=REPORT_TIMEOUT_S * 2)
    await asyncio.to_thread(saude.save_daily, r)
    item = saude.failed_two_days(r)
    if item is None or not registry.is_enabled("saude_do_jarvis"):
        return
    if not await asyncio.to_thread(saude.mark_notice, "nao_ligou", item["dia_iso"]):
        return  # já avisado para este dia
    text = saude.alert_text(item)
    event_log.add("warning", "O JARVIS não ligou com o Windows dois dias seguidos", item["motivo"])
    await watchers.deliver_alert("saude", text, evento=False, publico=True,
                                 celular=("system", "🩺 O JARVIS não ligou com o Windows", ""))
    log.warning("Saúde do JARVIS: %s", text)


async def rodada_pecas() -> list[dict]:
    """V9.6.3: verifica as peças sem abrir o microfone nem gastar a IA. Avisa uma vez por falha, tudo num aviso só."""
    from core import watchers
    from core.skills import registry

    itens = await autodiagnostico.verificar(False)
    novas = await asyncio.to_thread(autodiagnostico.registrar, itens)
    if not novas or not registry.is_enabled("saude_do_jarvis"):
        return []  # desligada: a falha continua "sem aviso" e sai quando a skill for religada
    grave = any(f["status"] == "fora" and f["id"] in autodiagnostico.ESSENCIAIS for f in novas)
    texto = autodiagnostico.aviso(novas)
    log.warning("Autodiagnóstico: %s", texto)
    acao = await watchers.deliver_alert("falha" if grave else "saude", texto, publico=True, falar=grave,
                                        celular=("system", "🩺 O JARVIS precisa de atenção", "") if grave else None)
    if acao == "repetido":  # a tentativa anterior parou no meio: esta não saiu, tenta na próxima rodada
        return []
    await asyncio.to_thread(autodiagnostico.marcar_avisado, {f["id"] for f in novas})
    return novas


@service("saude_do_jarvis")
async def saude_loop() -> None:
    try:  # já deixa as entradas no Windows lidas (o "bom dia" logo depois de entrar não espera o PowerShell)
        await asyncio.to_thread(saude.windows_logons)
    except Exception:  # noqa: BLE001
        log.exception("Saúde do JARVIS: não consegui ler as entradas no Windows")
    tick = 0
    while True:
        await asyncio.sleep(BEAT_MIN * 60)
        tick += 1
        try:
            await asyncio.to_thread(saude.heartbeat, BEAT_MIN)
            if tick % VERIFICAR_A_CADA == 1:
                await rodada_pecas()
            if tick % CHECK_EVERY == 1:  # 5 min depois de ligar e depois a cada 30 min
                await _check()
        except Exception:  # noqa: BLE001 - o laço continua; o próximo sinal tenta de novo
            log.exception("Saúde do JARVIS: falha no serviço de fundo")
