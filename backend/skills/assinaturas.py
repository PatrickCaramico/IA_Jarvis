"""Assinaturas sob controle (V9.6.3, Fase B do roadmap de 17/12). Só organização: o JARVIS não cancela nada.

Frases:
- "assino Netflix, 55 reais, renova dia 12" / "minha assinatura do Spotify é 21,90 todo dia 5"
- "assino Prime, 119 reais por ano, renova 10 de março"     -> anual
- "a Netflix aumentou para 59,90"                          -> troca o valor e diz quanto subiu
- "quais assinaturas eu tenho?" / "quanto eu gasto com assinaturas?"
- "cancelei a Netflix"                                     -> tira da lista (pergunta antes)
Aviso (@service): 3 dias antes de renovar, das 9h às 21h, uma vez por renovação, com o valor e a lembrança de que
dá para cancelar antes ("se não usa mais, dá tempo de cancelar").
"""
from __future__ import annotations

import asyncio
import calendar
import logging
import re
from datetime import date, datetime
from typing import Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, service, skill

log = logging.getLogger("jarvis.skills.assinaturas")
_PATH = settings.DATA_DIR / "assinaturas.json"
MAX_ASSINATURAS = 40
AVISO_DIAS = 3
AVISO_HORAS = (9, 21)
_MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
          "novembro", "dezembro"]
_MESES_N = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7, "agosto": 8,
            "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}
_NUM = r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?"


def _norm(text: str) -> str:
    from modules.quick_replies import _norm as n

    return n(text or "")


# ------------------------------------------------------------------ dados
def _load() -> dict:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        return {"itens": []}
    except (OSError, ValueError):
        log.exception("Assinaturas: não consegui ler %s", _PATH.name)
        return {"itens": []}
    if not isinstance(data, dict) or not isinstance(data.get("itens"), list):
        return {"itens": []}
    data["itens"] = [i for i in data["itens"] if isinstance(i, dict) and i.get("nome") and i.get("dia")]
    return data


def _save(data: dict) -> None:
    safe_io.write_json(_PATH, data)


def _find(data: dict, nome: str) -> Optional[dict]:
    want = re.sub(r"^(?:o|a|do|da|de|meu|minha)\s+", "", _norm(nome))
    want = re.sub(r"^(?:assinatura|plano)\s+(?:d[oae]\s+)?", "", want).strip()
    if not want:
        return None
    for i in data["itens"]:
        if _norm(i["nome"]) == want:
            return i
    hits = [i for i in data["itens"] if want in _norm(i["nome"]) or _norm(i["nome"]) in want]
    return hits[0] if len(hits) == 1 else None


def _valor(txt: str) -> float:
    if "," in txt:
        txt = txt.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}\.\d{3}", txt):
        txt = txt.replace(".", "")
    return float(txt)


def _reais(v: float) -> str:
    if float(v).is_integer():
        return f"{int(v)} reais"
    return f"{int(v)} reais e {round((v - int(v)) * 100)} centavos"


def _dinheiro(v: float) -> str:
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return "R$ " + (s[:-3] if s.endswith(",00") else s)


def mensal(i: dict) -> float:
    return round(i["valor"] / 12, 2) if i.get("anual") else i["valor"]


def proxima(i: dict, hoje: date) -> date:
    """A próxima renovação (hoje conta)."""
    if i.get("anual"):
        mo = int(i.get("mes") or 1)
        for y in (hoje.year, hoje.year + 1):
            d = date(y, mo, min(int(i["dia"]), calendar.monthrange(y, mo)[1]))
            if d >= hoje:
                return d
    y, mo = hoje.year, hoje.month
    for _ in range(2):
        d = date(y, mo, min(int(i["dia"]), calendar.monthrange(y, mo)[1]))
        if d >= hoje:
            return d
        y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
    return d


def _quando(d: date, hoje: date) -> str:
    diff = (d - hoje).days
    if diff == 0:
        return "hoje"
    if diff == 1:
        return "amanhã"
    return f"dia {d.day} de {_MESES[d.month - 1]}" if diff > 31 else f"dia {d.day}"


# ------------------------------------------------------------------ cadastrar
_CAD = re.compile(
    rf"^(?:jarvis\s+)?(?:(?:eu\s+)?assino\s+(?:o\s+|a\s+)?|(?:a\s+)?minha\s+assinatura\s+d[oae]\s+|anota\s+a\s+assinatura\s+d[oae]\s+|"
    rf"(?:cadastra|adiciona)\s+a\s+assinatura\s+d[oae]\s+)(?P<nome>[a-z0-9][a-z0-9 +]*?)\s+(?:e\s+|de\s+|por\s+|custa\s+)?"
    rf"(?:r\s+)?(?P<valor>\d{{1,3}}(?:\s\d{{3}})+|\d+(?:\s\d{{1,2}})?)\s*(?:reais|real|conto|contos)?\s*(?P<anual>por\s+ano|ao\s+ano|anual)?\s*"
    rf"(?:por\s+mes|ao\s+mes|mensal)?\s*(?:(?:e\s+)?(?:renova|vence|cobra|debita)\s+)?(?:todo\s+)?(?:o\s+)?(?:dia\s+)?"
    rf"(?P<dia>\d{{1,2}})(?:\s+de\s+(?P<mes>{'|'.join(_MESES_N)}))?(?:\s+de\s+todo\s+mes)?$")


def parse_cadastro(norm: str, original: str) -> Optional[dict]:
    m = _CAD.match(norm)
    if not m:
        return None
    dia = int(m.group("dia"))
    if not 1 <= dia <= 31:
        return None
    # o valor vem da frase original ("21,90" vira "21 90" na normalizada)
    vm = re.search(rf"(?:r\$\s*)?({_NUM})\s*(?:reais|real|conto|contos)?", re.sub(r"^.*?\b(?:assino|assinatura\s+d[oae])\s+", "",
                                                                                    original or "", flags=re.I))
    valor = _valor(vm.group(1)) if vm else float(m.group("valor").replace(" ", "."))
    anual = bool(m.group("anual")) or bool(m.group("mes"))
    nome = _com_acento(m.group("nome"), original).strip()
    out = {"nome": nome[:1].upper() + nome[1:40], "valor": valor, "dia": dia, "anual": anual}
    if m.group("mes"):
        out["mes"] = _MESES_N[m.group("mes")]
    return out


def _com_acento(nome_norm: str, original: str) -> str:
    alvo = nome_norm.split()
    toks = re.findall(r"[\wÀ-ÿ+]+", original or "")
    for i in range(len(toks)):
        if alvo and [_norm(t) for t in toks[i:i + len(alvo)]] == alvo:
            return " ".join(toks[i:i + len(alvo)])
    return nome_norm


@skill(
    name="assinatura_cadastrar",
    title="anotar uma assinatura",
    description="Anota uma assinatura (streaming, app, academia...) com o valor e o dia da renovação, mensal ou anual.",
    permission=Permission.ACTION,
    timeout=5,
    parse=parse_cadastro,
    params={"type": "object", "properties": {
        "nome": {"type": "string", "maxLength": 40}, "valor": {"type": "number", "minimum": 0},
        "dia": {"type": "integer", "minimum": 1, "maximum": 31}, "anual": {"type": "boolean"},
        "mes": {"type": "integer", "minimum": 1, "maximum": 12}}, "required": ["nome", "valor", "dia"]},
    examples=["assino Netflix, 55 reais, renova dia 12", "assino Prime, 119 reais por ano, renova 10 de março"],
)
def assinatura_cadastrar(ctx: SkillContext, nome: str, valor: float, dia: int, anual: bool = False,
                         mes: Optional[int] = None) -> SkillResult:
    data = _load()
    i = _find(data, nome)
    if i is None:
        if len(data["itens"]) >= MAX_ASSINATURAS:
            return SkillResult(ok=False, speech="Já tenho muitas assinaturas anotadas, senhor.")
        i = {"nome": nome, "desde": date.today().isoformat(), "historico": [], "avisados": []}
        data["itens"].append(i)
    i.update({"valor": round(float(valor), 2), "dia": int(dia), "anual": bool(anual)})
    if anual:
        i["mes"] = int(mes or date.today().month)
    else:
        i.pop("mes", None)
    _save(data)
    hoje = date.today()
    periodo = "por ano" if anual else "por mês"
    return SkillResult(speech=f"Anotado, senhor: {i['nome']}, {_reais(i['valor'])} {periodo}, renova "
                              f"{_quando(proxima(i, hoje), hoje)}. Aviso 3 dias antes.", cards=[_card(data, hoje)])


# ------------------------------------------------------------------ aumento
def _parse_aumento(norm: str, original: str) -> Optional[dict]:
    m = re.match(r"^(?:jarvis\s+)?(?:a\s+|o\s+)?(?P<nome>.+?)\s+(?:aumentou|subiu|foi|passou|mudou)\s+(?:para|pra)\s+"
                 r"(?:r\s+)?\d", norm)
    if not m or not _find(_load(), m.group("nome")):
        return None
    vm = re.search(rf"(?:para|pra)\s+(?:R\$\s*)?({_NUM})", original or "", flags=re.I)
    if not vm:
        return None
    return {"nome": m.group("nome"), "valor": _valor(vm.group(1))}


@skill(
    name="assinatura_aumento",
    title="atualizar o valor de uma assinatura",
    description="Atualiza o valor de uma assinatura anotada e diz quanto subiu.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_aumento,
    params={"type": "object", "properties": {"nome": {"type": "string"}, "valor": {"type": "number", "minimum": 0}},
            "required": ["nome", "valor"]},
    examples=["a Netflix aumentou para 59,90"],
)
def assinatura_aumento(ctx: SkillContext, nome: str, valor: float) -> SkillResult:
    data = _load()
    i = _find(data, nome)
    if not i:
        return SkillResult(ok=False, speech=f"Não tenho a assinatura {nome} anotada, senhor.")
    antes = i["valor"]
    i.setdefault("historico", []).append({"data": date.today().isoformat(), "valor": antes})
    i["historico"] = i["historico"][-12:]
    i["valor"] = round(float(valor), 2)
    _save(data)
    if antes and valor > antes:
        pct = round((valor - antes) / antes * 100)
        fala = f"Anotado, senhor: {i['nome']} subiu de {_reais(antes)} para {_reais(valor)}, {pct}% a mais."
    else:
        fala = f"Anotado, senhor: {i['nome']} agora custa {_reais(valor)}."
    return SkillResult(speech=fala, cards=[_card(data, date.today())])


# ------------------------------------------------------------------ consultar
def total_mensal(data: dict) -> float:
    return round(sum(mensal(i) for i in data["itens"]), 2)


def _card(data: dict, hoje: date) -> dict:
    rows = []
    for i in sorted(data["itens"], key=lambda i: proxima(i, hoje)):
        valor = _dinheiro(i["valor"]) + ("/ano" if i.get("anual") else "/mês")
        rows.append({"label": i["nome"], "value": f"{valor} · renova {_quando(proxima(i, hoje), hoje)}"})
    total = total_mensal(data)
    return {"type": "skill", "data": {"tag": "ASSINATURAS", "source": f"{_dinheiro(total)} por mês" if rows else "nenhuma",
                                      "rows": rows or [{"label": "", "value": "Nenhuma assinatura anotada."}]}}


@skill(
    name="assinaturas_consultar",
    title="consultar as assinaturas",
    description="Lista as assinaturas, quando renovam e o total por mês (as anuais divididas por 12).",
    permission=Permission.READ,
    timeout=5,
    triggers=[r"^(?:jarvis\s+)?(?:quais|que)\s+assinaturas\s+(?:eu\s+)?(?:tenho|pago|assino)$",
              r"^(?:jarvis\s+)?(?:minhas\s+assinaturas|quanto\s+(?:eu\s+)?(?:gasto|pago)\s+(?:com|de|em)\s+assinaturas"
              r"(?:\s+por\s+mes)?|qual\s+assinatura\s+renova\s+(?:agora|essa\s+semana|primeiro))$"],
    examples=["quais assinaturas eu tenho?", "quanto eu gasto com assinaturas?"],
)
def assinaturas_consultar(ctx: SkillContext) -> SkillResult:
    hoje = date.today()
    data = _load()
    card = _card(data, hoje)
    if not data["itens"]:
        return SkillResult(speech="Não tenho assinaturas anotadas, senhor. Diga, por exemplo: "
                                  "\"assino Netflix, 55 reais, renova dia 12\".", cards=[card])
    total = total_mensal(data)
    prox = min(data["itens"], key=lambda i: proxima(i, hoje))
    return SkillResult(speech=f"São {len(data['itens'])} assinaturas, uns {_reais(round(total))} por mês. A próxima a "
                              f"renovar é {prox['nome']}, {_quando(proxima(prox, hoje), hoje)}.", cards=[card])


# ------------------------------------------------------------------ cancelei
def _parse_cancelei(norm: str, original: str) -> Optional[dict]:
    m = re.match(r"^(?:jarvis\s+)?(?:(?:eu\s+)?cancelei|tira|tire|apaga|apague|remove)\s+(?:a\s+|o\s+)?(?:assinatura\s+d[oae]\s+)?"
                 r"(?P<nome>.+?)(?:\s+das?\s+(?:minhas\s+)?assinaturas)?$", norm)
    if not m or not _find(_load(), m.group("nome")):
        return None
    return {"nome": m.group("nome")}


@skill(
    name="assinatura_cancelei",
    title="tirar uma assinatura da lista",
    description="Tira da lista uma assinatura que o senhor cancelou (o JARVIS não cancela nada). Pergunta antes.",
    permission=Permission.CRITICAL,
    timeout=5,
    confirm_text=lambda args: f"Tiro {args.get('nome', 'essa assinatura')} das suas assinaturas, senhor? Diga sim para confirmar.",
    parse=_parse_cancelei,
    params={"type": "object", "properties": {"nome": {"type": "string"}}, "required": ["nome"]},
    llm=False,
    examples=["cancelei a Netflix"],
)
def assinatura_cancelei(ctx: SkillContext, nome: str) -> SkillResult:
    data = _load()
    i = _find(data, nome)
    if not i:
        return SkillResult(ok=False, speech=f"Não tenho a assinatura {nome} anotada, senhor.")
    data["itens"] = [x for x in data["itens"] if x is not i]
    _save(data)
    economia = f" São uns {_reais(round(mensal(i)))} a menos por mês." if mensal(i) else ""
    return SkillResult(speech=f"Tirei {i['nome']} das assinaturas, senhor.{economia}")


# ------------------------------------------------------------------ aviso
def avisos_devidos(data: dict, agora: datetime) -> list[tuple[dict, str, str]]:
    if not AVISO_HORAS[0] <= agora.hour < AVISO_HORAS[1]:
        return []
    hoje = agora.date()
    out = []
    for i in data["itens"]:
        d = proxima(i, hoje)
        if (d - hoje).days != AVISO_DIAS or d.isoformat() in (i.get("avisados") or []):
            continue
        texto = (f"Senhor, {i['nome']} renova em {AVISO_DIAS} dias, dia {d.day}, {_reais(i['valor'])}. "
                 "Se não usa mais, dá tempo de cancelar.")
        out.append((i, d.isoformat(), texto))
    return out


@service("avisos_assinaturas")
async def avisos_assinaturas() -> None:
    from core import watchers

    while True:
        try:
            data = await asyncio.to_thread(_load)
            devidos = avisos_devidos(data, datetime.now())
            if devidos:
                for i, chave, _t in devidos:
                    i["avisados"] = (list(i.get("avisados") or []) + [chave])[-6:]
                await asyncio.to_thread(_save, data)
                for _i, _c, texto in devidos[:3]:
                    await watchers.deliver_alert("assinatura", texto)
        except Exception:  # noqa: BLE001
            log.exception("Assinaturas: o laço dos avisos falhou")
        await asyncio.sleep(1800)
