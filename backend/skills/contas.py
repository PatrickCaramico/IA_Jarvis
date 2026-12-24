"""Contas sem susto (V9.6.3, Fase A do roadmap de 17/12): lembrete de contas fixas e parcelas, sem mexer em dinheiro.

Frases:
- "conta de luz vence dia 10, uns 180 reais"            -> cadastra (todo mês, no dia 10)
- "parcela do celular vence dia 5, 150 reais, faltam 8"  -> parcela: some sozinha depois da última
- "paguei a conta de luz" / "já paguei a internet"       -> marca o mês como pago (os avisos param)
- "quais contas vencem essa semana?" / "minhas contas" / "quanto dá minhas contas fixas?"
- "quando terminam minhas parcelas?"                     -> o que termina quando e quanto libera por mês
- "apaga a conta de luz"                                 -> pergunta antes
Avisos (@service): 3 dias antes, 1 dia antes, no dia e 1 dia depois se ainda não estiver paga, uma vez cada, só das
9h às 21h, pelo mesmo caminho dos outros avisos (watchers.deliver_alert: tela, celular e voz fora do silêncio; com a
central bloqueada, só "há um aviso").
"Paguei 120 de luz" (com valor logo depois de "paguei") continua com as finanças (modules/finances.py).
Só organização e lembrete: nenhuma movimentação de dinheiro.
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
from modules.quick_replies import _norm

log = logging.getLogger("jarvis.skills.contas")
_PATH = settings.DATA_DIR / "contas.json"
MAX_CONTAS = 40
AVISO_DIAS = {3: "3d", 1: "1d", 0: "hoje", -1: "atrasada"}
AVISO_HORAS = (9, 21)  # parcimônia: nada de aviso de madrugada
_MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
          "novembro", "dezembro"]
_TIPOS = r"(?:conta|boleto|fatura|parcela|mensalidade|carne|carn[eê])"
_SOLTAS = ("aluguel", "condominio", "internet", "plano de saude", "academia", "escola", "faculdade", "iptu", "ipva",
           "seguro", "financiamento", "cartao", "agua", "luz", "gas", "telefone", "celular")


# ------------------------------------------------------------------ dados
def _load() -> dict:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        return {"contas": []}
    except (OSError, ValueError):
        log.exception("Contas: não consegui ler %s", _PATH.name)
        return {"contas": []}
    if not isinstance(data, dict) or not isinstance(data.get("contas"), list):
        return {"contas": []}
    data["contas"] = [c for c in data["contas"] if isinstance(c, dict) and c.get("nome") and c.get("dia")]
    return data


def _save(data: dict) -> None:
    safe_io.write_json(_PATH, data)


def _mes(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _add_mes(ym: str, n: int) -> str:
    y, m = int(ym[:4]), int(ym[5:7]) - 1 + n
    return f"{y + m // 12:04d}-{m % 12 + 1:02d}"


def vencimento(conta: dict, ym: str) -> date:
    """Dia do vencimento naquele mês (dia 31 em fevereiro vira o último dia do mês)."""
    y, m = int(ym[:4]), int(ym[5:7])
    return date(y, m, min(int(conta["dia"]), calendar.monthrange(y, m)[1]))


def ativa(conta: dict, ym: str) -> bool:
    """Parcela encerrada (depois do mês da última) não conta mais."""
    fim = conta.get("fim")
    return not fim or ym <= fim


def paga(conta: dict, ym: str) -> bool:
    return ym in (conta.get("pagos") or [])


def _dinheiro(v: Optional[float]) -> str:
    if v is None:
        return ""
    reais = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {reais[:-3]}" if reais.endswith(",00") else f"R$ {reais}"


def _falado(v: Optional[float]) -> str:
    if v is None:
        return ""
    if float(v).is_integer():
        return f"{int(v)} reais"
    return f"{int(v)} reais e {round((v - int(v)) * 100)} centavos"


def _mes_nome(ym: str) -> str:
    return f"{_MESES[int(ym[5:7]) - 1]} de {ym[:4]}"


def _find(data: dict, nome: str) -> Optional[dict]:
    """Acha pelo nome: "luz" acha "Conta de luz"; o nome exato ganha."""
    want = _norm(_tira_tipo(nome))
    if not want:
        return None
    contas = data["contas"]
    for c in contas:
        if _norm(_tira_tipo(c["nome"])) == want:
            return c
    hits = [c for c in contas if re.search(rf"\b{re.escape(want)}\b", _norm(c["nome"]))]
    return hits[0] if len(hits) == 1 else None


def _tira_tipo(nome: str) -> str:
    return re.sub(rf"^(?:a\s+|o\s+)?{_TIPOS}\s+(?:d[aoe]s?\s+)?", "", _norm(nome)).strip()


# ------------------------------------------------------------------ cadastro
_VENCE = re.compile(r"\bvence(?:m)?\b\s+(?:todo\s+)?(?:o\s+)?(?:dia\s+)?(?P<dia>\d{1,2})\b")
_NUM = r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?"  # "1.200", "1.200,50", "95,50", "180"
_VALOR = re.compile(rf"(?:r\$\s*(?P<a>{_NUM})|(?P<b>{_NUM})\s*(?:reais|real|conto|contos|pila)\b"
                    rf"|(?:uns|umas|de|valor(?:\s+de)?|em\s+torno\s+de|mais\s+ou\s+menos)\s+(?P<c>{_NUM})\b"
                    rf"|^[\s,;]*(?P<d>{_NUM})\b)")
_PARC = re.compile(r"\b(?:faltam|falta|mais|restam|resta)\s+(?P<n>\d{1,2})\s*(?:parcelas?|vezes|meses)?\b"
                   r"|\b(?P<m>\d{1,2})\s+parcelas?\s+(?:restantes|faltando|ainda)\b")
_CMD = re.compile(r"^(?:jarvis[,\s]+)?(?:(?:cadastra|cadastre|adiciona|adicione|anota|anote|registra|registre|salva|"
                  r"salve|coloca|coloque|lembra|lembre)(?:\s+(?:que|de))?\s+)?(?:a\s+|o\s+|minha\s+|meu\s+)?", re.I)


def parse_cadastro(norm: str, original: str) -> Optional[dict]:
    m = _VENCE.search(norm)
    if not m:
        return None
    antes = norm[: m.start()].strip()
    antes_n = re.sub(r"^(?:jarvis\s+)?(?:(?:cadastra|cadastre|adiciona|adicione|anota|anote|registra|registre|salva|"
                     r"salve|coloca|coloque|lembra|lembre)(?:\s+(?:que|de))?\s+)?(?:a\s+|o\s+|minha\s+|meu\s+)?", "", antes)
    if not antes_n or not (re.match(rf"^{_TIPOS}\b", antes_n) or any(re.match(rf"^{s}\b", antes_n) for s in _SOLTAS)):
        return None  # "o prazo vence dia 10" não é conta
    dia = int(m.group("dia"))
    if not 1 <= dia <= 31:
        return None
    # nome com acento: o mesmo trecho da frase original (antes de "vence")
    low = original or ""
    corte = re.search(r"\bvence", low, flags=re.I)
    nome = _CMD.sub("", low[: corte.start()] if corte else antes_n).strip(" ,.;:-")
    nome = " ".join(nome.split())[:40] or antes_n[:40]
    resto = (original or "")[corte.end():] if corte else norm[m.end():]
    resto = re.sub(r"^\s*(?:todo\s+)?(?:o\s+)?(?:dia\s+)?\d{1,2}\b", "", resto.lower())
    valor = None
    v = _VALOR.search(resto)
    if v:
        txt = v.group("a") or v.group("b") or v.group("c") or v.group("d")
        if "," in txt:
            txt = txt.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"\d{1,3}\.\d{3}", txt):  # "1.200" é mil e duzentos
            txt = txt.replace(".", "")
        valor = float(txt)
    p = _PARC.search(_norm(resto))
    parcelas = int(p.group("n") or p.group("m")) if p else None
    out = {"nome": nome[:1].upper() + nome[1:], "dia": dia}
    if valor is not None:
        out["valor"] = valor
    if parcelas:
        out["parcelas"] = parcelas
    return out


def _primeiro_mes(dia: int, hoje: date) -> str:
    """O primeiro vencimento: este mês se ainda não passou, senão o próximo."""
    ym = _mes(hoje)
    return ym if hoje.day <= dia else _add_mes(ym, 1)


@skill(
    name="contas_cadastrar",
    title="cadastrar uma conta",
    description="Cadastra uma conta fixa ou parcela para lembrar do vencimento todo mês (nome, dia, valor aproximado e, "
                "se for parcela, quantas faltam). Só lembrete: não paga nada.",
    permission=Permission.ACTION,
    timeout=5,
    parse=parse_cadastro,
    params={"type": "object", "properties": {
        "nome": {"type": "string", "maxLength": 40},
        "dia": {"type": "integer", "minimum": 1, "maximum": 31},
        "valor": {"type": "number", "minimum": 0},
        "parcelas": {"type": "integer", "minimum": 1, "maximum": 99, "description": "Quantas parcelas faltam."}},
        "required": ["nome", "dia"]},
    examples=["conta de luz vence dia 10, uns 180 reais", "parcela do celular vence dia 5, 150 reais, faltam 8"],
)
def contas_cadastrar(ctx: SkillContext, nome: str, dia: int, valor: Optional[float] = None,
                     parcelas: Optional[int] = None) -> SkillResult:
    hoje = date.today()
    data = _load()
    conta = _find(data, nome)
    novo = conta is None
    if novo:
        if len(data["contas"]) >= MAX_CONTAS:
            return SkillResult(ok=False, speech=f"Já tenho {MAX_CONTAS} contas anotadas, senhor. Apague uma antes.")
        conta = {"id": max((c.get("id", 0) for c in data["contas"]), default=0) + 1, "nome": nome,
                 "criado_em": datetime.now().strftime("%Y-%m-%d %H:%M"), "pagos": [], "avisados": {},
                 "inicio": _primeiro_mes(int(dia), hoje)}  # o vencimento que já passou este mês não vira "atrasada"
        data["contas"].append(conta)
    conta["dia"] = int(dia)
    if valor is not None:
        conta["valor"] = round(float(valor), 2)
    if parcelas:
        conta["fim"] = _add_mes(_primeiro_mes(int(dia), hoje), int(parcelas) - 1)
    _save(data)
    fala = f"Anotado, senhor: {conta['nome'].lower()}, todo dia {conta['dia']}"
    if conta.get("valor") is not None:
        fala += f", uns {_falado(conta['valor'])}"
    if conta.get("fim"):
        fala += f", até {_mes_nome(conta['fim'])}"
    fala += ". Aviso 3 dias antes, na véspera e no dia." if novo else ". Atualizei a conta."
    return SkillResult(speech=fala, cards=[_card(data, hoje)])


# ------------------------------------------------------------------ paguei
def _parse_paguei(norm: str, original: str) -> Optional[dict]:
    m = re.match(r"^(?:jarvis\s+)?(?:eu\s+)?(?:ja\s+)?paguei\s+(?:a\s+|o\s+)?(?P<nome>[a-z].*)$", norm) or \
        re.match(rf"^(?:jarvis\s+)?(?:a\s+|o\s+)?(?P<nome>{_TIPOS}\s+.+?)\s+(?:ta|esta|ja\s+esta|ja\s+ta)\s+pag[ao]$", norm)
    if not m:
        return None
    nome = re.sub(r"\s+(?:desse|deste|do)\s+mes$", "", m.group("nome")).strip()
    if not _find(_load(), nome):
        return None  # não é conta cadastrada: segue para as finanças e para a IA
    return {"nome": nome}


@skill(
    name="contas_paguei",
    title="marcar conta como paga",
    description="Marca uma conta cadastrada como paga neste mês (os avisos dela param até o próximo vencimento).",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_paguei,
    params={"type": "object", "properties": {"nome": {"type": "string"}}, "required": ["nome"]},
    examples=["paguei a conta de luz", "já paguei a internet"],
)
def contas_paguei(ctx: SkillContext, nome: str) -> SkillResult:
    hoje = date.today()
    data = _load()
    conta = _find(data, nome)
    if not conta:
        return SkillResult(ok=False, speech=f"Não tenho a conta {nome} anotada, senhor.")
    este = _mes(hoje)
    alvo = next((ym for ym in (este, _add_mes(este, 1)) if not paga(conta, ym) and ativa(conta, ym)), None)
    if not alvo:
        return SkillResult(speech=f"A {conta['nome'].lower()} já estava paga, senhor.", cards=[_card(data, hoje)])
    conta["pagos"] = sorted(set(conta.get("pagos") or []) | {alvo})[-24:]
    _save(data)
    fala = f"Marquei {conta['nome'].lower()} como paga"
    fala += "." if alvo == este else f", a de {_MESES[int(alvo[5:7]) - 1]}."
    if conta.get("fim") and alvo == conta["fim"]:
        fala += " Era a última parcela, senhor. Parabéns."
    return SkillResult(speech=fala, cards=[_card(data, hoje)])


# ------------------------------------------------------------------ consultar
def _proximo(conta: dict, hoje: date) -> Optional[tuple[str, date]]:
    """O próximo vencimento ainda não pago (este mês ou o seguinte)."""
    este = _mes(hoje)
    inicio = conta.get("inicio") or (conta.get("criado_em") or "")[:7]
    for ym in (_add_mes(este, -1), este, _add_mes(este, 1)):
        if not ativa(conta, ym) or paga(conta, ym) or (inicio and ym < inicio):
            continue
        venc = vencimento(conta, ym)
        if (hoje - venc).days > 5:
            continue  # vencida há mais de 5 dias fica para trás (o senhor provavelmente pagou e não disse)
        return ym, venc
    return None


def em_aberto(conta: dict, de: date, ate: date) -> list[tuple[str, date]]:
    """V9.6.3: vencimentos ainda não pagos entre as duas datas, sem o corte de 5 dias do _proximo (o PC pode ter ficado
    semanas desligado, e a conta que venceu no começo sumia)."""
    inicio = conta.get("inicio") or (conta.get("criado_em") or "")[:7]
    out, ym = [], _mes(de)
    while ym <= _mes(ate):
        venc = vencimento(conta, ym)
        if de <= venc <= ate and ativa(conta, ym) and not paga(conta, ym) and not (inicio and ym < inicio):
            out.append((ym, venc))
        ym = _add_mes(ym, 1)
    return out


def total_mensal(data: dict, hoje: date) -> float:
    ym = _mes(hoje)
    return round(sum(c.get("valor") or 0 for c in data["contas"] if ativa(c, ym)), 2)


def _card(data: dict, hoje: date) -> dict:
    ym = _mes(hoje)
    rows = []
    for c in sorted(data["contas"], key=lambda c: int(c["dia"])):
        if not ativa(c, ym) and not ativa(c, _add_mes(ym, 1)):
            continue
        nx = _proximo(c, hoje)
        status = ("paga ✓" if paga(c, ym) else "atrasada" if nx and nx[1] < hoje
                  else f"vence {nx[1].day:02d}/{nx[1].month:02d}" if nx else "em dia")
        partes = [f"dia {c['dia']}"]
        if c.get("valor") is not None:
            partes.append(_dinheiro(c["valor"]))
        if c.get("fim"):
            partes.append(f"até {_MESES[int(c['fim'][5:7]) - 1][:3]}/{c['fim'][2:4]}")
        partes.append(status)
        rows.append({"label": c["nome"], "value": " · ".join(partes)})
    total = total_mensal(data, hoje)
    return {"type": "skill", "data": {"tag": "CONTAS DO MÊS",
                                      "source": f"total fixo {_dinheiro(total)}" if total else f"{len(rows)} contas",
                                      "rows": rows or [{"label": "", "value": "Nenhuma conta anotada."}]}}


@skill(
    name="contas_consultar",
    title="consultar as contas",
    description="Diz as contas que vencem nos próximos dias, o total fixo do mês e quando terminam as parcelas.",
    permission=Permission.READ,
    timeout=5,
    triggers=[
        r"^(?:jarvis\s+)?(?:quais|que)\s+contas?\s+(?:vence[m]?|tenho\s+(?:que|pra|para)\s+pagar)"
        r"(?:\s+(?P<periodo>essa\s+semana|esta\s+semana|esse\s+mes|este\s+mes|hoje|amanha))?$",
        r"^(?:jarvis\s+)?(?:minhas\s+contas|contas\s+do\s+mes|(?:o\s+)?que\s+(?:eu\s+)?tenho\s+(?:que|pra|para)\s+pagar"
        r"(?:\s+(?P<periodo2>essa\s+semana|esse\s+mes|hoje|amanha))?)$",
        r"^(?:jarvis\s+)?quanto\s+(?:da|e|sao|fica)\s+(?:o\s+total\s+(?:d[ae]s?\s+)?)?(?:minhas\s+)?contas(?:\s+fixas)?"
        r"(?:\s+(?:do|por)\s+mes)?$",
        r"^(?:jarvis\s+)?quando\s+(?:terminam|acabam)\s+(?:as\s+)?(?:minhas\s+)?parcelas$",
    ],
    params={"type": "object", "properties": {"periodo": {"type": "string"}}},
    examples=["quais contas vencem essa semana?", "quanto dá minhas contas fixas?", "quando terminam minhas parcelas?"],
)
def contas_consultar(ctx: SkillContext, periodo: str = "", periodo2: str = "") -> SkillResult:
    hoje = date.today()
    data = _load()
    if not data["contas"]:
        return SkillResult(speech="Não tenho nenhuma conta anotada, senhor. Diga, por exemplo: "
                                  "\"conta de luz vence dia 10, uns 180 reais\".")
    norm = _norm(ctx.message or "")
    card = _card(data, hoje)
    if "parcela" in norm:
        parc = sorted((c for c in data["contas"] if c.get("fim") and ativa(c, _mes(hoje))), key=lambda c: c["fim"])
        if not parc:
            return SkillResult(speech="Não tenho parcelas anotadas, senhor.", cards=[card])
        partes = []
        for c in parc[:4]:
            p = f"{c['nome'].lower()} termina em {_mes_nome(c['fim'])}"
            if c.get("valor"):
                p += f" e libera {_falado(c['valor'])} por mês"
            partes.append(p)
        return SkillResult(speech=_junta(partes).capitalize() + ".", cards=[card])
    if "quanto" in norm:
        total = total_mensal(data, hoje)
        n = sum(1 for c in data["contas"] if ativa(c, _mes(hoje)))
        return SkillResult(speech=f"Suas {n} contas fixas somam uns {_falado(total)} por mês, senhor.", cards=[card])
    periodo = _norm(periodo or periodo2 or "")
    limite = {"hoje": 0, "amanha": 1}.get(periodo, 31 if "mes" in periodo else 7)
    proximas = []
    for c in data["contas"]:
        nx = _proximo(c, hoje)
        if nx and (nx[1] - hoje).days <= limite:
            proximas.append((nx[1], c))
    proximas.sort(key=lambda x: x[0])
    quando = {0: "hoje", 1: "amanhã"}.get(limite, "este mês" if limite == 31 else "nos próximos 7 dias")
    if not proximas:
        return SkillResult(speech=f"Nenhuma conta pendente vence {quando}, senhor.", cards=[card])
    partes = []
    for venc, c in proximas[:5]:
        d = (venc - hoje).days
        dia = "atrasada" if d < 0 else "hoje" if d == 0 else "amanhã" if d == 1 else f"dia {venc.day}"
        p = f"{c['nome'].lower()}, {dia}"
        if c.get("valor") is not None:
            p += f", {_falado(c['valor'])}"
        partes.append(p)
    return SkillResult(speech=f"Vencem {quando}: {_junta(partes)}.", cards=[card])


def _junta(partes: list[str]) -> str:
    return partes[0] if len(partes) == 1 else "; ".join(partes[:-1]) + " e " + partes[-1]


# ------------------------------------------------------------------ apagar
def _parse_apagar(norm: str, original: str) -> Optional[dict]:
    m = re.match(r"^(?:jarvis\s+)?(?:apaga|apague|remove|remova|exclui|exclua|tira|tire|esquece|esqueca)\s+"
                 rf"(?:a\s+|o\s+)?(?P<nome>{_TIPOS}\s+.+?)(?:\s+da(?:s)?\s+(?:minhas\s+)?contas)?$", norm)
    if not m or not _find(_load(), m.group("nome")):
        return None
    return {"nome": m.group("nome")}


def _confirm_apagar(args: dict) -> str:
    return f"Apago a {args.get('nome', '')} das suas contas, senhor? Diga sim para confirmar."


@skill(
    name="contas_apagar",
    title="apagar uma conta",
    description="Apaga uma conta cadastrada (para de avisar). Pergunta antes.",
    permission=Permission.CRITICAL,
    timeout=5,
    confirm_text=_confirm_apagar,
    parse=_parse_apagar,
    params={"type": "object", "properties": {"nome": {"type": "string"}}, "required": ["nome"]},
    llm=False,
    examples=["apaga a conta de luz"],
)
def contas_apagar(ctx: SkillContext, nome: str) -> SkillResult:
    data = _load()
    conta = _find(data, nome)
    if not conta:
        return SkillResult(ok=False, speech=f"Não tenho a conta {nome} anotada, senhor.")
    data["contas"] = [c for c in data["contas"] if c is not conta]
    _save(data)
    return SkillResult(speech=f"Apaguei {conta['nome'].lower()}, senhor. Não aviso mais dela.")


# ------------------------------------------------------------------ avisos
def avisos_devidos(data: dict, agora: datetime) -> list[tuple[dict, str, str, str]]:
    """(conta, mês, chave do aviso, texto) dos avisos a dar agora. Não grava nada."""
    if not AVISO_HORAS[0] <= agora.hour < AVISO_HORAS[1]:
        return []
    hoje = agora.date()
    out = []
    for c in data["contas"]:
        nx = _proximo(c, hoje)
        if not nx:
            continue
        ym, venc = nx
        chave = AVISO_DIAS.get((venc - hoje).days)
        if not chave or chave in ((c.get("avisados") or {}).get(ym) or []):
            continue
        out.append((c, ym, chave, aviso_texto(c, chave, venc)))
    return out


def aviso_texto(c: dict, chave: str, venc: date) -> str:
    nome = c["nome"].lower()
    valor = f", uns {_falado(c['valor'])}" if c.get("valor") is not None else ""
    if chave == "3d":
        return f"Senhor, a {nome} vence em 3 dias, dia {venc.day}{valor}."
    if chave == "1d":
        return f"Senhor, a {nome} vence amanhã{valor}."
    if chave == "hoje":
        return f"Senhor, a {nome} vence hoje{valor}. Quando pagar, diga \"paguei a {nome}\"."
    return f"Senhor, a {nome} venceu ontem e ainda não está marcada como paga. Se já pagou, diga \"paguei a {nome}\"."


@service("avisos_contas")
async def avisos_contas() -> None:
    from core import watchers

    while True:
        try:
            data = await asyncio.to_thread(_load)
            devidos = avisos_devidos(data, datetime.now())
            if devidos:
                for c, ym, chave, _texto in devidos:  # grava antes de falar: nunca avisa duas vezes
                    av = c.setdefault("avisados", {})
                    av[ym] = sorted(set(av.get(ym) or []) | {chave})
                    for velho in [k for k in av if k < _add_mes(ym, -3)]:
                        av.pop(velho, None)
                await asyncio.to_thread(_save, data)
                for _c, _ym, _chave, texto in devidos[:3]:
                    await watchers.deliver_alert("conta", texto)
        except Exception:  # noqa: BLE001
            log.exception("Contas: o laço dos avisos falhou")
        await asyncio.sleep(600)
