"""Treinador de inglês de 2 minutos (V9.6.3): uma frase, uma resposta, uma correção e pronto.

- "Desafio de inglês": ele diz uma frase útil (jogo, filme, compras, rotina ou uma que o senhor perguntou) e o senhor responde
  em inglês, digitando. Falando, só no celular: o ouvido do PC (V9.6.3, tudo local) entende apenas português.
- Corrige UM ponto, com um exemplo. Fora do desafio, nunca corrige.
- "Como falo isso em inglês: ...": traduz, e a frase entra nos próximos desafios (menos a que tiver dado pessoal).
- "Desafio de inglês todo dia às 19h": oferece nesse horário, só com o senhor livre. "Hoje não" adia sem cobrança.
Dados e revisão espaçada: modules/ingles.py.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime
from typing import Any, Optional

from core.skills import Permission, SkillContext, SkillResult, service, skill
from modules import ingles

log = logging.getLogger("jarvis.skills.treinador_ingles")
OLHA_S = 30
_J = r"^(?:jarvis\s+)?"
_CORRIGE = """Um brasileiro treina inglês. Ele precisava dizer em inglês: "{pt}"
Jeito esperado: "{en}". Ele respondeu: "{resposta}" (pode vir de voz: ignore pontuação e maiúsculas).
Aceite qualquer jeito natural com o mesmo sentido. Se houver erro, aponte só o MAIS importante.
Responda só com JSON: {{"certo": true ou false, "ponto": "a única correção, em português, até 15 palavras, sem elogio", "exemplo": "a frase dele corrigida, em inglês"}}"""
_TRADUZ = """Traduza para o inglês do dia a dia, como um falante nativo diria: "{frase}"
Crie também outra frase curta com a mesma construção. Responda só com JSON:
{{"en": "a tradução", "outra_pt": "a outra frase, em português", "outra_en": "a outra frase, em inglês"}}"""


def _json(texto: str) -> dict[str, Any]:
    m = re.search(r"\{.*\}", texto or "", re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


def _pergunta(prompt: str) -> dict[str, Any]:
    from services import llm_orchestrator as llm

    try:
        return _json(llm.ask_text(prompt, max_tokens=300))
    except Exception:  # noqa: BLE001 - sem IA, o desafio segue com a resposta do banco
        log.exception("Inglês: a IA não respondeu")
        return {}


def um_ponto(texto: str) -> str:
    """Só a primeira correção: a IA às vezes manda uma lista, e aula de erros é o que não pode virar."""
    t = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", str(texto or "").strip())
    t = re.split(r"[\n;]|(?<=[.!?])\s+|,?\s+(?:e também|além disso|e ainda)\b", t)[0].strip(" .")
    return t[:140]


def _ingles_na_voz(frase: str) -> str:
    """A frase em inglês sai com uma voz que fala inglês (a do JARVIS leria como português)."""
    from modules import tts

    frase = " ".join(str(frase or "").split()).strip(" \"'")[:160]
    frase = frase if frase[-1:] in ".!?" else frase + "."
    tts.marcar_ingles(frase)
    return frase


async def _avisar_tela(ctx: Optional[SkillContext], aberto: bool) -> None:
    """A central ouve em inglês enquanto o desafio está aberto e volta ao português em seguida."""
    from core import runtime
    from modules import palavra_jarvis

    await runtime.manager.broadcast({"type": "ingles", "aberto": aberto, "segundos": ingles.ABERTO_S if aberto else 0,
                                     "client_id": ctx.device if ctx else None,
                                     # pedido feito ao ouvido ("Jarvis, ..."), que só entende português: a central abre o microfone
                                     "ouvido": palavra_jarvis.ORIGIN.get() == "ouvido"})


def _cartao(rows: list[tuple[str, str]], fonte: str) -> dict:
    return {"type": "skill", "data": {"tag": "INGLÊS EM 2 MINUTOS", "source": fonte, "rows": [{"label": a, "value": b} for a, b in rows]}}


@skill(
    name="ingles_desafio",
    title="desafio de inglês",
    description="Começa um desafio de inglês de até 2 minutos: uma frase para o usuário dizer em inglês.",
    permission=Permission.ACTION,
    timeout=8,
    triggers=[_J + r"(?:(?:me\s+(?:da|faz|manda)|faz|quero|bora|vamos)\s+)?(?:(?:um|o|meu)\s+)?(?:desafio|treino)\s+(?:de|em)\s+ingles$",
              _J + r"(?:quero|vamos|bora)\s+(?:treinar|praticar)\s+(?:o\s+|meu\s+)?ingles$"],
    examples=["desafio de inglês"],
)
async def ingles_desafio(ctx: SkillContext) -> SkillResult:
    a = await asyncio.to_thread(ingles.abrir)
    await _avisar_tela(ctx, True)
    return SkillResult(speech=f"Como se diz em inglês: {a['pt'].rstrip('.')}{'' if a['pt'][-1] in '?!' else '.'}",
                       cards=[_cartao([("COMO SE DIZ", a["pt"])], "responda digitando; no celular, também falando")])


def _parse_resposta(norm: str, original: str) -> Optional[dict]:
    return {"resposta": original.strip()[:200]} if ingles.aberto() and ingles.parece_resposta(original) else None


@skill(
    name="ingles_a_resposta",
    title="conferir a resposta em inglês",
    description="Confere a resposta do desafio de inglês aberto.",
    permission=Permission.ACTION,
    timeout=30,
    llm=False,
    parse=_parse_resposta,
    params={"type": "object", "properties": {"resposta": {"type": "string", "maxLength": 200}}, "required": ["resposta"]},
    examples=["(durante o desafio) I ran out of ammo"],
)
async def ingles_a_resposta(ctx: SkillContext, resposta: str) -> SkillResult:
    a = ingles.aberto()
    if not a:
        return SkillResult(ok=False, speech="O desafio já tinha fechado, senhor. Diga \"desafio de inglês\" para outro.")
    ingles.fechar()  # uma resposta e encerra
    await _avisar_tela(ctx, False)
    certo: Optional[bool] = True
    ponto, exemplo = "", a["en"][0]
    if not ingles.certa(resposta, a["en"]):
        d = await asyncio.to_thread(_pergunta, _CORRIGE.format(pt=a["pt"], en=a["en"][0], resposta=resposta.replace('"', "'")))
        certo = d.get("certo") if isinstance(d.get("certo"), bool) else None
        ponto = um_ponto(d.get("ponto")) if certo is False else ""
        exemplo = str(d.get("exemplo") or exemplo) if certo is False else exemplo
    i = await asyncio.to_thread(ingles.registrar, a["id"], a["frase"], certo)
    frase = _ingles_na_voz(exemplo)
    if certo:
        fim = " Essa está dominada, não volto mais nela." if i.get("aposentada") else ""
        fala = f"Certo, senhor.{fim}"
        rows = [("O SENHOR DISSE", resposta), ("RESULTADO", "certo")]
    elif certo is False:
        fala = f"Quase, senhor. {ponto + '. ' if ponto else ''}Fica assim: {frase}"
        rows = [("O SENHOR DISSE", resposta), ("AJUSTE", ponto or "veja a frase"), ("FICA ASSIM", frase)]
    else:
        fala = f"Não consegui conferir agora, senhor. Um jeito natural é: {frase}"
        rows = [("O SENHOR DISSE", resposta), ("UM JEITO NATURAL", frase)]
    return SkillResult(speech=fala, cards=[_cartao(rows, a["pt"])])


def _parse_hoje_nao(norm: str, _original: str = "") -> Optional[dict]:
    norm = re.sub(r"^jarvis\s+", "", (norm or "").strip(" .!?"))
    if re.fullmatch(r"hoje\s+nao\s+(?:quero\s+)?(?:o\s+)?(?:desafio(?:\s+de\s+ingles)?|(?:treinar\s+)?ingles)", norm):
        return {}
    return {} if norm in {"hoje nao", "agora nao", "hoje nao quero", "pula", "deixa pra la"} and (
        ingles.aberto() or (norm.startswith("hoje") and ingles.oferecido_hoje())) else None


@skill(
    name="ingles_hoje_nao",
    title="deixar o inglês para outro dia",
    description="Adia o desafio de inglês de hoje, sem cobrança.",
    permission=Permission.ACTION,
    timeout=5,
    llm=False,
    parse=_parse_hoje_nao,
    examples=["hoje não"],
)
async def ingles_hoje_nao(ctx: SkillContext) -> SkillResult:
    fala = await asyncio.to_thread(ingles.adiar)
    await _avisar_tela(ctx, False)
    return SkillResult(speech=fala)


_COMO = re.compile(_J + r"como\s+(?:e\s+que\s+)?(?:eu\s+|se\s+|a\s+gente\s+)?(?:falo|digo|diz|fala|falar|dizer)\s+"
                        r"(?:(?:isso\s+)?em\s+ingles(?:\s+(?P<a>.{2,200}))?|(?P<b>.{2,200}?)\s+em\s+ingles)$")


def _parse_como(norm: str, original: str) -> Optional[dict]:
    from skills.estudio import _com_acento

    m = _COMO.match((norm or "").strip(" .!?"))
    if not m:
        return None
    frase = m.group("a") or m.group("b") or ""
    return {"frase": _com_acento(frase, original)} if frase and frase != "isso" else {}


@skill(
    name="ingles_como_falo",
    title="dizer uma frase em inglês",
    description="Diz como falar uma frase em inglês e a guarda para um desafio futuro.",
    permission=Permission.ACTION,
    timeout=30,
    parse=_parse_como,
    params={"type": "object", "properties": {"frase": {"type": "string", "maxLength": 200}}},
    examples=["como falo isso em inglês: estou sem bateria"],
)
async def ingles_como_falo(ctx: SkillContext, frase: str = "") -> SkillResult:
    from modules import perfil_vivo

    if not frase:
        return SkillResult(ok=False, speech="Qual frase, senhor? Diga: como falo em inglês, e a frase.")
    if perfil_vivo.is_credential(frase):
        return SkillResult(ok=False, speech="Isso parece ter um dado de acesso, senhor, então não mando para a IA.")
    d = await asyncio.to_thread(_pergunta, _TRADUZ.format(frase=frase.replace('"', "'")))
    if not d.get("en"):
        return SkillResult(ok=False, speech="Não consegui traduzir agora, senhor. Tente de novo daqui a pouco.")
    en = _ingles_na_voz(d["en"])
    guardou = False
    if not perfil_vivo.is_sensitive(frase):
        frases = [(frase[:1].upper() + frase[1:], [en])]
        if d.get("outra_pt") and d.get("outra_en"):
            frases.append((str(d["outra_pt"])[:160], [str(d["outra_en"])[:160]]))
        guardou = await asyncio.to_thread(ingles.guardar_frase, frases)
    return SkillResult(speech=en, cards=[_cartao([("EM INGLÊS", en), *([("GUARDADA", "volta num desafio")] if guardou else [])], frase)])


_HORARIO = re.compile(_J + r"(?:(?:me\s+)?(?:oferece|manda|faz|quero|coloca|marca)\s+)?(?:(?:o|um)\s+)?(?:desafio|treino)\s+de\s+ingles\s+"
                           r"(?:todos?\s+(?:os\s+)?dias?\s+)?(?:as|a|para\s+as|pras)\s+(?P<h>\d{1,2})(?:(?:\s*h(?:oras)?|\s+e|:|\s)\s*(?P<m>\d{1,2}|meia)?)?(?:\s+todos?\s+(?:os\s+)?dias?)?$")
_DESLIGA = re.compile(_J + r"(?:desliga|para|pare\s+de\s+(?:sugerir|oferecer)|para\s+de\s+(?:sugerir|oferecer)|nao\s+(?:sugere|oferece)\s+mais)\s+"
                           r"(?:com\s+)?(?:o\s+)?(?:desafio|treino)\s+de\s+ingles$")


def _parse_horario(norm: str, original: str) -> Optional[dict]:
    norm = (norm or "").strip(" .!?")
    if _DESLIGA.match(norm):
        return {"hora": "desligar"}
    m = _HORARIO.match(norm)
    if not m:
        return None
    h, mi = int(m.group("h")), 30 if m.group("m") == "meia" else int(m.group("m") or 0)
    return {"hora": f"{h:02d}:{mi:02d}"} if h < 24 and mi < 60 else None


@skill(
    name="ingles_horario",
    title="horário do desafio de inglês",
    description="Escolhe o horário da sugestão diária do desafio de inglês, ou desliga a sugestão.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_horario,
    params={"type": "object", "properties": {"hora": {"type": "string", "description": "HH:MM, ou \"desligar\"",
                                                      "pattern": r"^(?:[01]\d|2[0-3]):[0-5]\d$|^desligar$"}}, "required": ["hora"]},
    examples=["desafio de inglês todo dia às 19h", "desliga o desafio de inglês"],
)
def ingles_horario(ctx: SkillContext, hora: str) -> SkillResult:
    if hora == "desligar":
        ingles.definir_horario("")
        return SkillResult(speech="Não ofereço mais, senhor. Quando quiser, diga: desafio de inglês.")
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", hora):
        return SkillResult(ok=False, speech="Não entendi o horário, senhor. Diga, por exemplo: desafio de inglês todo dia às 19h.")
    ingles.definir_horario(hora)
    return SkillResult(speech=f"Combinado, senhor: ofereço às {hora}, só se o senhor estiver livre. \"Hoje não\" sempre vale.")


@skill(
    name="ingles_progresso",
    title="progresso no inglês",
    description="Quantas frases de inglês o usuário já praticou e quantas já domina.",
    permission=Permission.READ,
    timeout=5,
    triggers=[_J + r"(?:como\s+(?:esta|ta|vai)\s+(?:o\s+)?meu\s+ingles|(?:meu\s+)?progresso\s+(?:no|do|de|em)\s+ingles)$"],
    examples=["como está meu inglês?"],
)
def ingles_progresso(ctx: SkillContext) -> SkillResult:
    p = ingles.progresso()
    if not p["praticadas"]:
        return SkillResult(speech="Ainda não começamos, senhor. Diga: desafio de inglês.")
    n = p["praticadas"]
    return SkillResult(speech=f"{n} {'frase praticada' if n == 1 else 'frases praticadas'}, senhor; {p['aposentadas']} já "
                              f"{'está dominada' if p['aposentadas'] == 1 else 'estão dominadas'}.")


# ------------------------------------------------------------------ sugestão do dia
async def rodada(agora: datetime) -> None:
    from core import watchers
    from core.skills import registry
    from modules import access, atencao

    if not registry.is_enabled("ingles_desafio") or access.is_restricted():
        return
    if not await asyncio.to_thread(ingles.hora_de_oferecer, agora) or not await asyncio.to_thread(atencao.pode_oferecer, "ingles"):
        return  # jogando, gravando ou em foco: espera o senhor ficar livre, sem insistir depois do horário
    texto = "Desafio de inglês de 2 minutos, senhor? Diga sim ou hoje não."
    await watchers.deliver_alert("ingles", texto, celular=None, ao_perguntar=lambda: ingles.marcar_dia("oferecido"),
                                 pergunta=("skill", {"name": "ingles_desafio", "args": {}, "message": "", "ingles": True}))


@service("treinador_de_ingles")
async def ingles_loop() -> None:
    while True:
        await asyncio.sleep(OLHA_S)
        try:
            await rodada(datetime.now())
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Treinador de inglês: a rodada falhou")
