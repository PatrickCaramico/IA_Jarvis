"""Não esquecer ninguém (V9.6.3, Fase A do roadmap de 17/12): aniversários com aviso antecipado e mensagem no tom certo.

Frases:
- "o aniversário da Ana é 12 de março" / "aniversário da minha mãe é dia 12/03" / "a Ana faz aniversário dia 5 de maio"
- "quais aniversários tem esse mês?" / "próximos aniversários" / "quando é o aniversário da Ana?"
- "sugere uma mensagem de parabéns pra Ana" / "escreve os parabéns da minha mãe"
Os aniversários ficam no perfil vivo (modules/perfil_vivo.py), o mesmo de "anota que o aniversário da minha mãe é…":
aparecem em "O que eu sei de você" e o senhor corrige ou apaga por lá. Nada de arquivo paralelo.
Avisos (@service): uma semana antes e no dia, uma vez cada, das 9h às 21h, pelo watchers.deliver_alert. Entre 1 e 3 dias
antes, a memória proativa (skills/memoria_proativa.py) já oferece o lembrete: aqui não se repete isso.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import date, datetime
from typing import Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, service, skill

log = logging.getLogger("jarvis.skills.aniversarios")
_PATH = settings.DATA_DIR / "aniversarios_avisos.json"  # que avisos já saíram (chave: fato + data + tipo)
AVISO_SEMANA = 7
AVISO_HORAS = (9, 21)
MSG_MAX_TOKENS = 300
_MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
          "novembro", "dezembro"]
_MESES_N = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7, "agosto": 8,
            "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}
# "12/03" chega normalizado como "12 03" (a barra vira espaço)
_DATA = r"(?:dia\s+)?\d{1,2}(?:\s*/\s*\d{1,2}|\s+\d{1,2}|\s+de\s+(?:" + "|".join(_MESES_N) + r"))"
_FAMILIA = ("mae", "pai", "vo", "avo", "vovo", "irma", "irmao", "filho", "filha", "esposa", "marido", "namorada",
            "namorado", "noiva", "noivo", "tia", "tio", "prima", "primo", "sogra", "sogro", "madrinha", "padrinho")
_TRABALHO = ("chefe", "gerente", "colega", "cliente", "diretor", "diretora", "professor", "professora")


# ------------------------------------------------------------------ texto
def _norm(text: str) -> str:
    from modules.quick_replies import _norm as n

    return n(text or "")


def _data_texto(md: str) -> str:
    mo, d = (int(x) for x in md.split("-"))
    return f"{d} de {_MESES[mo - 1]}"


_POSSE = {"meu": "seu", "minha": "sua", "meus": "seus", "minhas": "suas"}


def _quem_falado(quem: str) -> str:
    """'da minha mãe' -> 'da sua mãe' (o JARVIS fala com o senhor)."""
    return re.sub(r"\b(meus|minhas|meu|minha)\b", lambda m: _POSSE[m.group(1).lower()], quem or "").strip()


def _nome(quem: str) -> str:
    """'da minha mãe' -> 'Minha mãe'; 'da Ana' -> 'Ana' (rótulo do cartão)."""
    n = re.sub(r"^(?:d[oa]s?|de)\s+", "", (quem or "alguém").strip())
    return n[:1].upper() + n[1:]


def tom(quem: str) -> str:
    n = _norm(quem)
    if any(re.search(rf"\b{w}s?\b", n) for w in _FAMILIA):
        return "família"
    if any(re.search(rf"\b{w}s?\b", n) for w in _TRABALHO):
        return "trabalho"
    return "amizade"


# ------------------------------------------------------------------ cadastro
_CAD = [
    re.compile(rf"^(?:jarvis\s+)?(?:o\s+)?aniversario\s+(?P<quem>d[oa]s?\s+.+?)\s+(?:e|eh|sera|cai)\s+(?:em\s+|no\s+)?(?P<data>{_DATA})$"),
    re.compile(rf"^(?:jarvis\s+)?(?:o\s+|a\s+)?(?P<nome>.+?)\s+faz\s+aniversario\s+(?:em\s+|no\s+)?(?P<data>{_DATA})$"),
]


def _md(data: str) -> Optional[str]:
    m = re.search(r"(\d{1,2})\s*(?:/|\s)\s*(\d{1,2})\b", data)
    if m:
        d, mo = int(m.group(1)), int(m.group(2))
    else:
        m = re.search(r"(\d{1,2})\s+de\s+(\w+)", data)
        if not m or m.group(2) not in _MESES_N:
            return None
        d, mo = int(m.group(1)), _MESES_N[m.group(2)]
    try:
        date(2024, mo, d)  # 2024 aceita 29/02
    except ValueError:
        return None
    return f"{mo:02d}-{d:02d}"


def _quem_original(original: str, norm_quem: str) -> str:
    """O trecho da frase original (com acento e maiúscula) que corresponde a quem faz aniversário."""
    palavras = norm_quem.split()
    toks = re.findall(r"[\wÀ-ÿ]+", original or "")
    for i in range(len(toks)):
        if [_norm(t) for t in toks[i:i + len(palavras)]] == palavras:
            return " ".join(toks[i:i + len(palavras)])
    return norm_quem


def parse_cadastro(norm: str, original: str) -> Optional[dict]:
    if "aniversario" not in norm:
        return None
    for i, rx in enumerate(_CAD):
        m = rx.match(norm)
        if not m:
            continue
        md = _md(m.group("data"))
        if not md:
            return None
        if i == 0:
            quem = _quem_original(original, m.group("quem"))
        else:
            nome = m.group("nome")
            if re.match(r"^(?:eu|meu|minha)$", nome):
                return None  # "eu faço aniversário…" é do senhor: fica com o perfil
            nome_orig = _quem_original(original, nome)
            quem = ("do " if re.match(r"^(?:meu|seu)\b", nome) else "da " if re.match(r"^(?:minha|sua)\b", nome)
                    else "de ") + nome_orig
        return {"quem": quem[:50], "data": md}
    return None


@skill(
    name="aniversario_anotar",
    title="anotar um aniversário",
    description="Anota o aniversário de alguém no perfil do senhor, para avisar uma semana antes e no dia.",
    permission=Permission.ACTION,
    timeout=5,
    parse=parse_cadastro,
    params={"type": "object", "properties": {
        "quem": {"type": "string", "maxLength": 50, "description": "Ex.: 'da Ana', 'da minha mãe', 'do João'."},
        "data": {"type": "string", "pattern": r"^\d{2}-\d{2}$", "description": "MM-DD"}},
        "required": ["quem", "data"]},
    examples=["o aniversário da Ana é 12 de março", "a minha mãe faz aniversário dia 5 de maio"],
)
def aniversario_anotar(ctx: SkillContext, quem: str, data: str) -> SkillResult:
    from modules import perfil_vivo

    texto = f"Aniversário {quem}: {_data_texto(data)}"
    # o mesmo aniversário com outra data: troca (não deixa dois "aniversário da Ana")
    chave = _norm(quem)
    for f in perfil_vivo.facts():
        if f.get("aniversario") and _norm(perfil_vivo._who(f["texto"])) == chave and f["aniversario"] != data:  # noqa: SLF001
            perfil_vivo.delete(f["id"])
    fato, situacao = perfil_vivo.add(texto, category="pessoas", phrase=ctx.message or texto, how="dito")
    if not fato:
        return SkillResult(ok=False, speech="Não consegui anotar esse aniversário, senhor.")
    falado = _quem_falado(quem)
    fim = " Já sabia, senhor; confirmei." if situacao == "confirmado" else " Aviso uma semana antes e no dia."
    return SkillResult(speech=f"Anotado: aniversário {falado}, {_data_texto(data)}.{fim}",
                       cards=[_card(date.today())])


# ------------------------------------------------------------------ consulta
def proximos(hoje: date, dias: int = 366) -> list[dict]:
    from modules import perfil_vivo

    return perfil_vivo.upcoming_birthdays(hoje, ahead=dias)


def _quando(dias: int, data_iso: str) -> str:
    if dias == 0:
        return "hoje"
    if dias == 1:
        return "amanhã"
    d = date.fromisoformat(data_iso)
    return f"dia {d.day} de {_MESES[d.month - 1]}" + (f", daqui a {dias} dias" if dias <= 10 else "")


def _card(hoje: date) -> dict:
    rows = [{"label": _nome(b["quem"]), "value": _quando(b["dias"], b["data"])} for b in proximos(hoje)[:8]]
    return {"type": "skill", "data": {"tag": "ANIVERSÁRIOS", "source": f"{len(rows)} próximos",
                                      "rows": rows or [{"label": "", "value": "Nenhum aniversário anotado."}]}}


@skill(
    name="aniversarios_consultar",
    title="consultar aniversários",
    description="Diz os próximos aniversários anotados, os do mês ou a data de uma pessoa.",
    permission=Permission.READ,
    timeout=5,
    triggers=[
        r"^(?:jarvis\s+)?(?:quais|que)\s+(?:sao\s+os\s+)?aniversarios\s+(?:tem|temos|tenho|vem|vao ter)?\s*(?P<periodo>(?:esse|este|nesse|neste)\s+mes|essa\s+semana|esta\s+semana)?$",
        r"^(?:jarvis\s+)?(?:os\s+)?(?:proximos\s+aniversarios|aniversarios\s+(?:do\s+mes|da\s+semana|que\s+vem))$",
        r"^(?:jarvis\s+)?quando\s+(?:e|eh|sera|cai)\s+o\s+aniversario\s+(?P<quem>d[oa]s?\s+.+)$",
    ],
    params={"type": "object", "properties": {"periodo": {"type": "string"}, "quem": {"type": "string"}}},
    examples=["quais aniversários tem esse mês?", "quando é o aniversário da Ana?"],
)
def aniversarios_consultar(ctx: SkillContext, periodo: str = "", quem: str = "") -> SkillResult:
    hoje = date.today()
    lista = proximos(hoje)
    card = _card(hoje)
    if not lista:
        return SkillResult(speech="Não tenho nenhum aniversário anotado, senhor. Diga, por exemplo: "
                                  "\"o aniversário da Ana é 12 de março\".", cards=[card])
    if quem:
        alvo = _norm(quem)
        hit = next((b for b in lista if _norm(b["quem"]) == alvo), None) or \
            next((b for b in lista if alvo.split()[-1] in _norm(b["quem"]).split()), None)
        if not hit:
            return SkillResult(speech=f"Não tenho o aniversário {_quem_falado(quem)} anotado, senhor.", cards=[card])
        return SkillResult(speech=f"O aniversário {_quem_falado(hit['quem'])} é {_quando(hit['dias'], hit['data'])}.",
                           cards=[card])
    p = _norm(periodo) or _norm(ctx.message or "")
    if "semana" in p:
        lista, quando = [b for b in lista if b["dias"] <= 7], "nesta semana"
    elif "mes" in p:
        lista, quando = [b for b in lista if date.fromisoformat(b["data"]).month == hoje.month
                         and date.fromisoformat(b["data"]).year == hoje.year], "neste mês"
    else:
        lista, quando = lista[:3], "nos próximos dias"
    if not lista:
        return SkillResult(speech=f"Nenhum aniversário {quando}, senhor.", cards=[card])
    partes = [f"{_quem_falado(b['quem'])}, {_quando(b['dias'], b['data'])}" for b in lista[:5]]
    return SkillResult(speech="Aniversário " + "; ".join(partes) + ".", cards=[card])


# ------------------------------------------------------------------ mensagem
_MSG = re.compile(r"^(?:jarvis\s+)?(?:(?:me\s+)?(?:sugere|sugira|escreve|escreva|cria|crie|faz|faca|monta|monte|manda|me\s+da|me\s+de)\s+)"
                  r"(?:uma\s+|a\s+)?(?:mensagem\s+de\s+)?(?:os\s+)?parabens\s+(?:pr[ao]|para\s+[oa]|para|d[oa]s?|ao|a)\s+(?P<quem>.+)$")


def _parse_msg(norm: str, original: str) -> Optional[dict]:
    m = _MSG.match(norm)
    if not m:
        return None
    quem = re.sub(r"\s+(?:no\s+whatsapp|por\s+mensagem)$", "", m.group("quem")).strip()
    quem = re.sub(r"^(?:o|a)\s+", "", quem)
    pref = "" if re.match(r"^(?:d[oa]s?|de)\s", quem) else ("da " if re.match(r"^minha\b", quem) else
                                                           "do " if re.match(r"^meu\b", quem) else "de ")
    return {"quem": pref + _quem_original(original, quem)}


def mensagem_prompt(quem: str, estilo: str) -> str:
    alvo = re.sub(r"^(?:d[oa]s?|de)\s+", "", quem)
    jeito = {"família": "carinhoso e próximo, como de filho, neto, irmão ou parceiro",
             "trabalho": "cordial e respeitoso, sem intimidade",
             "amizade": "leve e descontraído, de amigo"}[estilo]
    return (f"Escreva uma mensagem curta de feliz aniversário para {alvo} (2 a 3 frases, português do Brasil, "
            f"tom {jeito}). Escreva em primeira pessoa, como se fosse o próprio remetente. Sem hashtags, sem markdown, "
            "no máximo 1 emoji. Não invente fatos sobre a pessoa. Responda só com a mensagem.")


@skill(
    name="aniversario_mensagem",
    title="sugerir mensagem de parabéns",
    description="Escreve uma mensagem de feliz aniversário no tom certo (família, amizade ou trabalho) e copia para a "
                "área de transferência. Não envia nada.",
    permission=Permission.ACTION,
    timeout=40,
    parse=_parse_msg,
    params={"type": "object", "properties": {"quem": {"type": "string", "maxLength": 50}}, "required": ["quem"]},
    llm=False,
    examples=["sugere uma mensagem de parabéns pra Ana", "escreve os parabéns da minha mãe"],
)
def aniversario_mensagem(ctx: SkillContext, quem: str) -> SkillResult:
    from services import llm_orchestrator as llm
    from skills.clipboard_ai import clean_output, write_clipboard

    estilo = tom(quem)
    try:
        texto = clean_output(llm.ask_text(mensagem_prompt(quem, estilo), max_tokens=MSG_MAX_TOKENS))
    except Exception as exc:  # noqa: BLE001
        log.exception("Aniversários: a IA não escreveu a mensagem")
        return SkillResult(ok=False, speech=llm.friendly_error(exc))
    texto = (texto or "").strip().strip('"')
    if not texto:
        return SkillResult(ok=False, speech="A inteligência artificial não devolveu a mensagem desta vez, senhor. "
                                            "Tente de novo.")
    copiado = write_clipboard(texto)
    fim = " Já está na área de transferência; é só colar." if copiado else " Ficou na tela para o senhor copiar."
    return SkillResult(speech=f"Pronto, senhor, uma mensagem para o aniversário {_quem_falado(quem)}.{fim}",
                       cards=[{"type": "skill", "data": {"tag": "PARABÉNS", "source": f"tom de {estilo}",
                                                         "rows": [{"label": "", "value": texto[:600]}]}}])


# ------------------------------------------------------------------ avisos
def _avisados() -> dict:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.exception("Aniversários: não consegui ler %s", _PATH.name)
        return {}
    return data if isinstance(data, dict) else {}


def avisos_devidos(lista: list[dict], avisados: dict, agora: datetime) -> list[tuple[str, str]]:
    """(chave, texto) dos avisos a dar agora: uma semana antes e no dia. Não grava nada."""
    if not AVISO_HORAS[0] <= agora.hour < AVISO_HORAS[1]:
        return []
    out = []
    for b in lista:
        tipo = "hoje" if b["dias"] == 0 else "semana" if b["dias"] == AVISO_SEMANA else None
        if not tipo:
            continue
        chave = f"{b['fato']['id']}|{b['data']}|{tipo}"
        if chave in avisados:
            continue
        quem = _quem_falado(b["quem"] or "de alguém próximo")
        if tipo == "hoje":
            alvo = re.sub(r"^(?:d[oa]s?|de)\s+", "", b["quem"] or "")
            texto = (f"Senhor, hoje é o aniversário {quem}. Se quiser, eu escrevo os parabéns: diga "
                     f"\"sugere uma mensagem de parabéns pra {alvo}\".") if alvo else f"Senhor, hoje é o aniversário {quem}."
        else:
            d = date.fromisoformat(b["data"])
            texto = f"Senhor, daqui a uma semana, dia {d.day}, é o aniversário {quem}. Dá tempo de pensar num presente."
        out.append((chave, texto))
    return out


@service("avisos_aniversarios")
async def avisos_aniversarios() -> None:
    from core import watchers

    while True:
        try:
            agora = datetime.now()
            lista = await asyncio.to_thread(proximos, agora.date(), AVISO_SEMANA)
            avisados = await asyncio.to_thread(_avisados)
            devidos = avisos_devidos(lista, avisados, agora)
            if devidos:
                hoje = agora.date().isoformat()
                for chave, _t in devidos:
                    avisados[chave] = hoje
                corte = date.fromordinal(agora.date().toordinal() - 400).isoformat()
                avisados = {k: v for k, v in avisados.items() if isinstance(v, str) and v >= corte}
                await asyncio.to_thread(safe_io.write_json, _PATH, avisados)
                for _chave, texto in devidos[:3]:
                    await watchers.deliver_alert("aniversario", texto)
        except Exception:  # noqa: BLE001
            log.exception("Aniversários: o laço dos avisos falhou")
        await asyncio.sleep(900)
