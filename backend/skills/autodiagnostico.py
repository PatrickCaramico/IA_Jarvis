"""V9.6.3: o JARVIS se cuidando, por voz — testar o microfone, "o que quebrou essa semana?" e "qual foi o último erro?".

"Como você está?" e "por que você demorou?" ficam na skill saude_do_jarvis, que também roda as verificações de fundo.
As verificações e as falas estão em modules/autodiagnostico.py.
"""
from __future__ import annotations

import asyncio
import logging
import re

from core.skills import Permission, SkillContext, SkillResult, skill
from modules import audio_sonda, autodiagnostico, prefs, saude

log = logging.getLogger("jarvis.skills.autodiagnostico")
_J = r"^(?:jarvis[\s,]+)?"
_MIC = r"(?:o\s+)?(?:meu\s+)?(?:microfone|mic)"


def _microfone() -> str:
    return prefs.get_all().get("voice_input_device") or ""


@skill(
    name="testar_microfone",
    title="testar o microfone",
    description="Grava 3 segundos do microfone do PC (só mede o volume, nada é guardado) e diz se ele está funcionando.",
    permission=Permission.ACTION,
    timeout=40,
    llm=False,
    triggers=[_J + rf"(?:testa|teste|testar|verifica|confere)\s+{_MIC}$", _J + rf"{_MIC}\s+(?:esta|ta)\s+(?:funcionando|mudo|ligado|bom)$",
              _J + r"(?:voce|vc)\s+(?:esta|ta)\s+me\s+(?:ouvindo|escutando)(?:\s+bem)?$"],
    examples=["testa o microfone"],
)
async def testar_microfone(ctx: SkillContext) -> SkillResult:
    from core import confirm, speech

    estado = None
    try:
        estado = next((x for x in await autodiagnostico.ver_som(True) if x["id"] == "microfone"), None)
    except Exception:  # noqa: BLE001 - sem o estado, ainda dá para ouvir
        log.exception("Teste do microfone: o Windows não disse o estado dele")
    som = None
    if not (estado and (estado["status"] == autodiagnostico.FORA or estado.get("mudo"))):
        pedido = "Fale alguma coisa, senhor."
        await ctx.broadcast({"type": "agent", "agent": "microfone", "label": "Teste do microfone", "icon": "🎤", "status": "working",
                             "text": pedido})
        if not ctx.remote:
            await speech.say_quietly(pedido)
        try:
            som = await asyncio.to_thread(audio_sonda.rodar, "ouvir", _microfone())
        except Exception:  # noqa: BLE001 - a fala diz que não conseguiu abrir
            log.exception("Teste do microfone: não consegui gravar")
        await ctx.broadcast({"type": "agent", "agent": "microfone", "label": "Teste do microfone", "icon": "🎤", "status": "done", "text": ""})
    ok, fala = autodiagnostico.fala_microfone(estado, som)
    if estado and estado.get("mudo"):
        confirm.offer("skill", {"name": "microfone_tirar_do_mudo", "args": {}, "message": ""})
        return SkillResult(ok=False, pending=True, speech=fala)
    return SkillResult(ok=ok, speech=fala)


@skill(
    name="microfone_tirar_do_mudo",
    title="tirar o microfone do mudo",
    description="Tira do mudo, no Windows, o microfone que o JARVIS usa.",
    permission=Permission.ACTION,
    timeout=15,
    llm=False,
    triggers=[_J + rf"(?:tira|tire)\s+{_MIC}\s+do\s+mudo$", _J + rf"(?:desmuta|desmute)\s+{_MIC}$"],
    examples=["tira o microfone do mudo"],
)
async def microfone_tirar_do_mudo(ctx: SkillContext) -> SkillResult:
    try:
        r = await asyncio.to_thread(audio_sonda.rodar, "desmutar", _microfone())
    except Exception:  # noqa: BLE001
        log.exception("Não consegui tirar o microfone do mudo")
        r = {}
    if r.get("mudo") is not False:
        return SkillResult(ok=False, speech="Não consegui tirar o microfone do mudo, senhor. Dá para fazer isso nas configurações de som do Windows.")
    return SkillResult(speech="Pronto, senhor. O microfone saiu do mudo.")


@skill(
    name="o_que_quebrou",
    title="ver o que quebrou na semana",
    description="Diz quais peças do JARVIS falharam nos últimos 7 dias, quando e se voltaram.",
    permission=Permission.READ,
    timeout=20,
    triggers=[_J + r"o\s+que\s+(?:(?:voce|vc)\s+tem\s+de\s+)?(?:quebrou|quebrado|falhou|parou\s+de\s+funcionar)(?:\s+em\s+(?:voce|vc))?"
              r"(?:\s+(?:hoje|(?:n?essa|n?esta)\s+semana|na\s+semana|nos\s+ultimos\s+dias))?$"],
    examples=["o que quebrou essa semana?"],
)
def o_que_quebrou(ctx: SkillContext) -> SkillResult:
    lista, desde = autodiagnostico.falhas()
    quedas = 0
    try:
        quedas = saude.report()["no_ar"]["quedas"]
    except Exception:  # noqa: BLE001 - sem as quedas, as falhas das peças ainda valem
        log.exception("O que quebrou: não consegui ler as quedas")
    fala = autodiagnostico.fala_semana(lista, desde, quedas)
    rows = [{"label": f"{f['nome']} · {f['inicio'][8:10]}/{f['inicio'][5:7]} {f['inicio'][11:16]}",
             "value": f"{f['detalhe']} · {autodiagnostico.duracao(f)}"} for f in lista[:12]]
    return SkillResult(speech=fala, cards=[{"type": "skill", "data": {"tag": "🩺 O QUE QUEBROU", "source": "últimos 7 dias", "rows": rows}}]
                       if rows else [])


@skill(
    name="ultimo_erro",
    title="explicar o último erro",
    description="Explica em português simples o último erro do JARVIS e o que fazer. Se não souber a causa, diz que não sabe.",
    permission=Permission.READ,
    timeout=20,
    triggers=[_J + r"(?:(?:qual|que)\s+foi\s+o\s+(?:seu\s+)?ultimo\s+erro|(?:me\s+)?expli(?:ca|que)\s+(?:esse|o\s+ultimo|o)\s+erro|"
              r"(?:o\s+)?que\s+erro\s+foi\s+esse|(?:o\s+que\s+)?deu\s+errado\s+agora)$"],
    examples=["qual foi o último erro?", "explica esse erro"],
)
async def ultimo_erro(ctx: SkillContext) -> SkillResult:
    from modules import event_log

    eventos = await asyncio.to_thread(event_log.list_events, 200)
    erro = next((e for e in eventos if e.get("kind") == "error"), None)
    itens = await autodiagnostico.verificar(False) if erro else []
    return SkillResult(speech=re.sub(r"\s+", " ", autodiagnostico.fala_ultimo_erro(erro, itens)).strip())
