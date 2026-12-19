"""Despensa e validade (V9.6.3, Fase B do roadmap de 17/12).

Frases:
- "guardei leite, vence dia 20" / "comprei 2 iogurtes que vencem 22/12" / "o queijo vence amanhã"
- "o que vence essa semana?" / "o que tem na despensa?" / "o que está vencendo?"
- "usei o leite" / "joguei fora o queijo"   -> tira da despensa
- "acabou o leite"                         -> tira da despensa e põe na lista de compras
- "o que dá pra cozinhar com o que tem?"   -> a IA sugere pratos, usando primeiro o que vence antes
Avisos (@service): 2 dias antes e no dia do vencimento, numa frase só por dia, das 9h às 21h, uma vez cada.
"A conta de luz vence dia 10" continua com as contas (skills/contas.py).
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import date, datetime, timedelta
from typing import Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, service, skill

log = logging.getLogger("jarvis.skills.despensa")
_PATH = settings.DATA_DIR / "despensa.json"
MAX_ITENS = 120
AVISO_HORAS = (9, 21)
_PALAVRAS_LOCAL = r"(?:\s+(?:na|no)\s+(?:geladeira|despensa|armario|freezer|congelador))?"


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
        log.exception("Despensa: não consegui ler %s", _PATH.name)
        return {"itens": []}
    if not isinstance(data, dict) or not isinstance(data.get("itens"), list):
        return {"itens": []}
    data["itens"] = [i for i in data["itens"] if isinstance(i, dict) and i.get("nome")]
    return data


def _save(data: dict) -> None:
    safe_io.write_json(_PATH, data)


def _vence(item: dict) -> Optional[date]:
    try:
        return date.fromisoformat(item.get("vence") or "")
    except ValueError:
        return None


def _quando(d: date, hoje: date) -> str:
    diff = (d - hoje).days
    if diff < 0:
        return "venceu" if diff == -1 else f"venceu há {-diff} dias"
    return {0: "hoje", 1: "amanhã", 2: "depois de amanhã"}.get(diff, f"dia {d.day:02d}/{d.month:02d}")


def _junta(partes: list[str]) -> str:
    return partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " e " + partes[-1]


def _find(data: dict, nome: str) -> Optional[dict]:
    want = re.sub(r"^(?:o|a|os|as|um|uma|meu|minha)\s+", "", _norm(nome)).strip()
    if not want:
        return None
    itens = sorted(data["itens"], key=lambda i: i.get("vence") or "9999")  # o que vence antes sai primeiro
    exato = [i for i in itens if _norm(i["nome"]) == want]
    if exato:
        return exato[0]
    singular = want[:-1] if want.endswith("s") else want
    parte = [i for i in itens if re.search(rf"\b{re.escape(singular)}s?\b", _norm(i["nome"]))]
    return parte[0] if parte else None


# ------------------------------------------------------------------ data de validade
def parse_validade(texto: str, hoje: Optional[date] = None) -> Optional[date]:
    """'dia 20', '22/12', '22 de dezembro', 'amanhã', 'daqui a 5 dias', 'semana que vem'. Sempre no futuro (ou hoje)."""
    from skills import datas

    hoje = hoje or date.today()
    t = datas._norm_keep_slash(texto)  # noqa: SLF001 (a barra de "22/12" precisa ficar)
    m = re.search(r"\bdaqui\s+a\s+(\d{1,3})\s+dias?\b|\bem\s+(\d{1,3})\s+dias?\b", t)
    if m:
        return hoje + timedelta(days=int(m.group(1) or m.group(2)))
    if re.search(r"\bsemana\s+que\s+vem\b|\bproxima\s+semana\b", t):
        return hoje + timedelta(days=7)
    got = datas.parse_date(t, today=hoje, direction="future")
    if got:
        return got[0]
    m = re.search(r"\bdia\s+(\d{1,2})\b", t)
    if m:
        d = int(m.group(1))
        y, mo = hoje.year, hoje.month
        for _ in range(2):
            try:
                cand = date(y, mo, d)
            except ValueError:
                cand = None
            if cand and cand >= hoje:
                return cand
            y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
    return None


# ------------------------------------------------------------------ guardar
_GUARDAR = [
    re.compile(r"^(?:jarvis\s+)?(?:eu\s+)?(?:guardei|comprei|coloquei|botei|tenho|tem)\s+(?P<itens>.+?)" + _PALAVRAS_LOCAL +
               r"\s+(?:que\s+|e\s+|com\s+)?(?:vence|vencem|validade(?:\s+(?:ate|para|pra))?)\s+(?P<data>.+)$"),
    re.compile(r"^(?:jarvis\s+)?(?:o\s+|a\s+|os\s+|as\s+)?(?P<itens>[a-z].+?)" + _PALAVRAS_LOCAL +
               r"\s+(?:vence|vencem|tem\s+validade\s+(?:ate|para|pra))\s+(?P<data>.+)$"),
]


def parse_guardar(norm: str, original: str) -> Optional[dict]:
    if " venc" not in f" {norm}" and "validade" not in norm:
        return None
    from skills import contas

    if contas.parse_cadastro(norm, original):
        return None  # "conta de luz vence dia 10" é conta
    if re.search(r"\b(?:prazo|cnh|documento|passaporte|rg|carteira de motorista|contrato|garantia|seguro|boleto|"
                 r"fatura|parcela|conta|aluguel|assinatura|plano|cartao)\b", norm):
        return None
    for rx in _GUARDAR:
        m = rx.match(norm)
        if not m:
            continue
        quando = parse_validade(_trecho_data(original) or m.group("data"))
        if not quando:
            return None
        itens = _itens_originais(original, m.group("itens"))
        if not itens:
            return None
        return {"itens": itens, "vence": quando.isoformat()}
    return None


def _trecho_data(original: str) -> str:
    m = re.search(r"\b(?:vencem?|validade)\b(.*)$", original or "", flags=re.I)
    return m.group(1) if m else ""


def _itens_originais(original: str, itens_norm: str) -> list[str]:
    """Os itens com acento, tirados da frase original ("leite, pão e ovos")."""
    from modules.shopping import _split

    alvo = itens_norm.split()
    toks = re.findall(r"[\wÀ-ÿ]+|,", original or "")
    trecho = itens_norm
    for i in range(len(toks)):
        janela = [t for t in toks[i:] if t != ","]
        if [_norm(t) for t in janela[:len(alvo)]] == alvo:
            pegos, n = [], 0
            for t in toks[i:]:
                if n >= len(alvo):
                    break
                pegos.append(t)
                n += t != ","
            trecho = " ".join(pegos).replace(" ,", ",")
            break
    return [p for p in _split(trecho) if p][:10]


@skill(
    name="despensa_guardar",
    title="guardar na despensa",
    description="Anota itens da despensa ou geladeira com a data de validade, para avisar antes de vencer.",
    permission=Permission.ACTION,
    timeout=5,
    parse=parse_guardar,
    params={"type": "object", "properties": {
        "itens": {"type": "array", "items": {"type": "string", "maxLength": 60}, "minItems": 1, "maxItems": 10},
        "vence": {"type": "string", "description": "AAAA-MM-DD"}}, "required": ["itens", "vence"]},
    examples=["guardei leite, vence dia 20", "o queijo vence amanhã"],
)
def despensa_guardar(ctx: SkillContext, itens: list, vence: str) -> SkillResult:
    from modules.shopping import split_qtd

    try:
        quando = date.fromisoformat(vence)
    except ValueError:
        return SkillResult(ok=False, speech="Não entendi a data de validade, senhor.")
    data = _load()
    nomes = []
    for raw in itens:
        nome, qtd = split_qtd(str(raw))
        if not nome:
            continue
        ja = next((i for i in data["itens"] if _norm(i["nome"]) == _norm(nome) and i.get("vence") == quando.isoformat()), None)
        if ja:
            if qtd:
                ja["qtd"] = qtd
        else:
            if len(data["itens"]) >= MAX_ITENS:
                break
            data["itens"].append({"nome": nome, "qtd": qtd, "vence": quando.isoformat(),
                                  "guardado_em": datetime.now().isoformat(timespec="minutes"), "avisados": []})
        nomes.append(nome.lower())
    if not nomes:
        return SkillResult(ok=False, speech="Não entendi o que guardar, senhor.")
    _save(data)
    hoje = date.today()
    q = _quando(quando, hoje)
    q = q if q in ("hoje", "amanhã", "depois de amanhã") else f"no dia {quando.day:02d}/{quando.month:02d}"
    return SkillResult(speech=f"Anotado, senhor: {_junta(nomes)}, vence {q}. Aviso 2 dias antes e no dia.",
                       cards=[_card(data, hoje)])


# ------------------------------------------------------------------ consultar
def _card(data: dict, hoje: date) -> dict:
    rows = []
    for i in sorted(data["itens"], key=lambda i: i.get("vence") or "9999")[:12]:
        v = _vence(i)
        nome = i["nome"] + (f" ({i['qtd']})" if i.get("qtd") else "")
        rows.append({"label": nome, "value": _quando(v, hoje) if v else "sem data"})
    return {"type": "skill", "data": {"tag": "DESPENSA", "source": f"{len(data['itens'])} itens",
                                      "rows": rows or [{"label": "", "value": "Despensa vazia."}]}}


@skill(
    name="despensa_consultar",
    title="consultar a despensa",
    description="Diz o que vence hoje, amanhã, na semana ou no mês, ou tudo o que está anotado na despensa.",
    permission=Permission.READ,
    timeout=5,
    triggers=[
        r"^(?:jarvis\s+)?(?:o\s+)?(?:que|oque)\s+(?:vence|esta\s+vencendo|ta\s+vencendo|vai\s+vencer)"
        r"(?:\s+(?P<periodo>hoje|amanha|essa\s+semana|esta\s+semana|esse\s+mes|este\s+mes))?$",
        r"^(?:jarvis\s+)?(?:o\s+)?(?:que|oque)\s+(?:tem|temos|eu\s+tenho)\s+na\s+(?:despensa|geladeira)$",
        r"^(?:jarvis\s+)?(?:minha\s+)?despensa$",
    ],
    params={"type": "object", "properties": {"periodo": {"type": "string"}}},
    examples=["o que vence essa semana?", "o que tem na despensa?"],
)
def despensa_consultar(ctx: SkillContext, periodo: str = "") -> SkillResult:
    hoje = date.today()
    data = _load()
    card = _card(data, hoje)
    if not data["itens"]:
        return SkillResult(speech="A despensa está vazia por aqui, senhor. Diga, por exemplo: "
                                  "\"guardei leite, vence dia 20\".", cards=[card])
    norm = _norm(ctx.message or "")
    if re.search(r"\btem\b|\btemos\b|\btenho\b|^despensa$|minha despensa", norm):
        nomes = [i["nome"].lower() for i in sorted(data["itens"], key=lambda i: i.get("vence") or "9999")[:8]]
        return SkillResult(speech=f"Na despensa: {_junta(nomes)}.", cards=[card])
    p = _norm(periodo)
    limite = {"hoje": 0, "amanha": 1}.get(p, 31 if "mes" in p else 7)
    quando = {0: "hoje", 1: "até amanhã"}.get(limite, "este mês" if limite == 31 else "nesta semana")
    vencendo = []
    for i in sorted(data["itens"], key=lambda i: i.get("vence") or "9999"):
        v = _vence(i)
        if v and (v - hoje).days <= limite:
            vencendo.append(f"{i['nome'].lower()}, {_quando(v, hoje)}")
    if not vencendo:
        return SkillResult(speech=f"Nada vence {quando}, senhor.", cards=[card])
    return SkillResult(speech=f"Vencem {quando}: {_junta(vencendo[:6])}.", cards=[card])


# ------------------------------------------------------------------ usei / acabou
_TIRAR = re.compile(r"^(?:jarvis\s+)?(?:(?P<verbo>usei|terminei|joguei\s+fora|jogo\s+fora|descartei|comi|bebi|tirei)\s+"
                    r"(?:o\s+|a\s+|os\s+|as\s+)?(?P<item1>.+?)|(?:o\s+|a\s+|os\s+|as\s+)?(?P<item2>.+?)\s+(?P<acabou>acabou|acabaram)"
                    r"|(?P<acabou2>acabou|acabaram)\s+(?:o\s+|a\s+|os\s+|as\s+)?(?P<item3>.+?))"
                    r"(?:\s+d[ao]\s+(?:despensa|geladeira))?$")


def parse_tirar(norm: str, original: str) -> Optional[dict]:
    m = _TIRAR.match(norm)
    if not m:
        return None
    item = m.group("item1") or m.group("item2") or m.group("item3")
    data = _load()
    if not data["itens"] or not _find(data, item):
        return None  # "acabou a música" não é despensa
    acabou = bool(m.group("acabou") or m.group("acabou2"))
    return {"item": item, "acabou": acabou}


@skill(
    name="despensa_tirar",
    title="tirar da despensa",
    description="Tira um item da despensa (usou, jogou fora ou acabou). Se acabou, põe na lista de compras.",
    permission=Permission.ACTION,
    timeout=5,
    parse=parse_tirar,
    params={"type": "object", "properties": {"item": {"type": "string"}, "acabou": {"type": "boolean"}},
            "required": ["item"]},
    examples=["usei o leite", "acabou o queijo"],
)
async def despensa_tirar(ctx: SkillContext, item: str, acabou: bool = False) -> SkillResult:
    from modules import shopping

    data = await asyncio.to_thread(_load)
    hit = _find(data, item)
    if not hit:
        return SkillResult(ok=False, speech="Não achei isso na despensa, senhor.")
    data["itens"] = [i for i in data["itens"] if i is not hit]
    await asyncio.to_thread(_save, data)
    nome = hit["nome"].lower()
    if not acabou:
        return SkillResult(speech=f"Tirei {nome} da despensa, senhor.")
    await asyncio.to_thread(shopping.add, [hit["nome"]])
    await shopping.announce()
    return SkillResult(speech=f"Tirei {nome} da despensa e coloquei na lista de compras, senhor.")


# ------------------------------------------------------------------ cozinhar
@skill(
    name="despensa_cozinhar",
    title="sugerir o que cozinhar",
    description="Sugere pratos com o que está na despensa, usando primeiro o que vence antes.",
    permission=Permission.READ,
    timeout=40,
    triggers=[r"^(?:jarvis\s+)?(?:o\s+)?(?:que|oque)\s+(?:da|daria)\s+(?:pra|para)\s+(?:cozinhar|fazer\s+de\s+comida|fazer)"
              r"\s+com\s+o\s+que\s+(?:tem|temos|eu\s+tenho)(?:\s+(?:em\s+casa|na\s+despensa|na\s+geladeira))?$",
              r"^(?:jarvis\s+)?(?:o\s+)?(?:que|oque)\s+(?:eu\s+)?(?:cozinho|faco\s+de\s+comida)\s+com\s+o\s+que\s+(?:tem|tenho)"
              r"(?:\s+(?:em\s+casa|na\s+despensa|na\s+geladeira))?$"],
    llm=False,
    examples=["o que dá pra cozinhar com o que tem?"],
)
def despensa_cozinhar(ctx: SkillContext) -> SkillResult:
    from services import llm_orchestrator as llm

    hoje = date.today()
    data = _load()
    if not data["itens"]:
        return SkillResult(speech="Não tenho nada anotado na despensa, senhor. Diga o que guardou, "
                                  "por exemplo \"guardei frango, vence sexta\".")
    itens = sorted(data["itens"], key=lambda i: i.get("vence") or "9999")[:25]
    lista = "; ".join(f"{i['nome']} ({_quando(_vence(i), hoje) if _vence(i) else 'sem data'})" for i in itens)
    prompt = ("Sugira 2 pratos simples para fazer em casa com estes ingredientes (considere que há sal, óleo e temperos "
              f"básicos): {lista}. Use primeiro o que vence antes. Responda em português do Brasil, em até 3 frases curtas, "
              "sem markdown, sem lista numerada, citando os ingredientes usados. Não invente ingredientes que não estão "
              "na lista além dos básicos.")
    try:
        texto = (llm.ask_text(prompt, max_tokens=300) or "").strip()
    except Exception as exc:  # noqa: BLE001
        log.exception("Despensa: a IA não sugeriu pratos")
        return SkillResult(ok=False, speech=llm.friendly_error(exc))
    if not texto:
        return SkillResult(ok=False, speech="A inteligência artificial não respondeu desta vez, senhor. Tente de novo.")
    return SkillResult(speech=texto, cards=[_card(data, hoje)])


# ------------------------------------------------------------------ avisos
def avisos_devidos(data: dict, agora: datetime) -> list[tuple[str, list[dict], str]]:
    """[(marco, itens, texto)] para "2d" e "hoje", uma frase por marco. Não grava."""
    if not AVISO_HORAS[0] <= agora.hour < AVISO_HORAS[1]:
        return []
    hoje = agora.date()
    grupos: dict[str, list[dict]] = {"2d": [], "hoje": []}
    for i in data["itens"]:
        v = _vence(i)
        if not v:
            continue
        marco = {2: "2d", 0: "hoje"}.get((v - hoje).days)
        if marco and marco not in (i.get("avisados") or []):
            grupos[marco].append(i)
    out = []
    for marco, itens in grupos.items():
        if not itens:
            continue
        nomes = _junta([i["nome"].lower() for i in itens[:6]])
        plural = len(itens) > 1
        texto = (f"Senhor, {'vencem' if plural else 'vence'} depois de amanhã: {nomes}." if marco == "2d"
                 else f"Senhor, {'vencem' if plural else 'vence'} hoje: {nomes}. Se acabar, diga \"acabou\" e o nome, "
                      "que eu ponho na lista de compras.")
        out.append((marco, itens, texto))
    return out


@service("avisos_despensa")
async def avisos_despensa() -> None:
    from core import watchers

    while True:
        try:
            data = await asyncio.to_thread(_load)
            devidos = avisos_devidos(data, datetime.now())
            if devidos:
                for marco, itens, _t in devidos:
                    for i in itens:
                        i["avisados"] = sorted(set(i.get("avisados") or []) | {marco})
                await asyncio.to_thread(_save, data)
                for _m, _i, texto in devidos:
                    await watchers.deliver_alert("despensa", texto)
        except Exception:  # noqa: BLE001
            log.exception("Despensa: o laço dos avisos falhou")
        await asyncio.sleep(1200)
