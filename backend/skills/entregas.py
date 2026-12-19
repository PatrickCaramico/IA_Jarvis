"""Entregas e encomendas (V9.6.3, Fase A do roadmap de 17/12): anotar o código, lembrar e abrir o rastreio oficial.

Frases:
- "rastreia o código AB123456785BR, é o fone" / "anota a encomenda AB 123 456 785 BR do fone"
- "minhas encomendas" / "o que está a caminho?"
- "onde está o fone?" / "rastreia o fone"   -> abre a página oficial dos Correios e copia o código
- "chegou o fone" / "recebi o fone"         -> encerra
- "esquece a encomenda do fone"             -> pergunta antes
Sem cadastro não há jeito legítimo de o JARVIS consultar o status sozinho: o site dos Correios pede captcha e o serviço
do aplicativo recusa quem não é o app. O JARVIS não burla nada disso. Ele guarda o código, abre a página oficial (o
senhor resolve o captcha) e lembra das encomendas paradas há 15 e 30 dias (@service, das 9h às 21h, uma vez cada).
O código passa pelo dígito verificador dos Correios (S10): um número mal ouvido pela voz é recusado na hora.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime
from typing import Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, service, skill

log = logging.getLogger("jarvis.skills.entregas")
_PATH = settings.DATA_DIR / "entregas.json"
MAX_ATIVAS = 30
GUARDA_DIAS = 30            # entregue some da lista depois disso
AVISO_PARADA = (15, 30)     # dias a caminho em que o JARVIS lembra
AVISO_HORAS = (9, 21)
URL = "https://rastreamento.correios.com.br/app/index.php?objetos={codigo}"
_COD = r"(?P<cod>[a-z]\s?[a-z](?:\s?\d){9}\s?[a-z]\s?[a-z])"
_PESOS = (8, 6, 4, 2, 3, 5, 9, 7)


# ------------------------------------------------------------------ código
def limpa_codigo(texto: str) -> str:
    return re.sub(r"\s+", "", texto or "").upper()


def codigo_valido(cod: str) -> bool:
    """Formato S10 dos Correios (2 letras, 8 números, dígito, 2 letras) com o dígito verificador conferido."""
    m = re.fullmatch(r"[A-Z]{2}(\d{8})(\d)[A-Z]{2}", cod or "")
    if not m:
        return False
    soma = sum(int(d) * p for d, p in zip(m.group(1), _PESOS))
    dv = 11 - soma % 11
    dv = 0 if dv == 10 else 5 if dv == 11 else dv
    return dv == int(m.group(2))


# ------------------------------------------------------------------ dados
def _load() -> dict:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        return {"itens": []}
    except (OSError, ValueError):
        log.exception("Entregas: não consegui ler %s", _PATH.name)
        return {"itens": []}
    if not isinstance(data, dict) or not isinstance(data.get("itens"), list):
        return {"itens": []}
    data["itens"] = [i for i in data["itens"] if isinstance(i, dict) and i.get("codigo")]
    return data


def _save(data: dict) -> None:
    corte = datetime.now().timestamp() - GUARDA_DIAS * 86400
    data["itens"] = [i for i in data["itens"] if not i.get("chegou_em") or _ts(i["chegou_em"]) >= corte]
    safe_io.write_json(_PATH, data)


def _ts(iso: str) -> float:
    try:
        return datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return 0.0


def ativas(data: dict) -> list[dict]:
    return [i for i in data["itens"] if not i.get("chegou_em")]


def _dias(item: dict, agora: Optional[datetime] = None) -> int:
    return max(0, int(((agora or datetime.now()).timestamp() - _ts(item.get("criado_em", ""))) // 86400))


def _nome(item: dict) -> str:
    return item.get("nome") or f"encomenda {item['codigo']}"


def _find(data: dict, texto: str) -> Optional[dict]:
    """Pelo código ou pelo nome ("fone" acha "fone de ouvido"); só entre as que estão a caminho."""
    from modules.quick_replies import _norm

    cod = limpa_codigo(texto)
    lista = ativas(data)
    hit = next((i for i in lista if i["codigo"] == cod), None)
    if hit:
        return hit
    want = re.sub(r"^(?:o|a|os|as|meu|minha|meus|minhas)\s+", "", _norm(texto))
    want = re.sub(r"^(?:encomenda|pacote|pedido)\s+(?:d[oa]s?\s+)?", "", want).strip()
    if not want:
        return lista[0] if len(lista) == 1 else None
    exato = [i for i in lista if _norm(i.get("nome", "")) == want]
    if exato:
        return exato[0]
    parte = [i for i in lista if want in _norm(i.get("nome", "")) or _norm(i.get("nome", "")) and _norm(i.get("nome", "")) in want]
    return parte[0] if len(parte) == 1 else None


# ------------------------------------------------------------------ anotar
_ANOTAR = [
    re.compile(rf"^(?:jarvis\s+)?(?:rastreia|rastreie|acompanha|acompanhe|anota|anote|guarda|guarde|salva|salve|"
               rf"cadastra|cadastre|registra|registre|monitora|monitore)\s+(?:o\s+|a\s+|essa\s+|esse\s+)?"
               rf"(?:(?:codigo|encomenda|pacote|pedido|objeto)\s+)?(?:de\s+rastreio\s+|de\s+rastreamento\s+)?{_COD}"
               rf"(?:\s+(?:(?:que\s+)?(?:e|eh)\s+)?(?:o|a|os|as|do|da|dos|das|um|uma|meu|minha)?\s*(?P<nome>[a-z].*))?$"),
    re.compile(rf"^(?:jarvis\s+)?(?:o\s+codigo\s+(?:de\s+rastreio\s+)?|a\s+)?(?:minha\s+)?(?:encomenda|pacote|pedido|rastreio)"
               rf"\s+(?:d[oa]s?\s+)(?P<nome>.+?)\s+(?:e|eh|tem\s+o\s+codigo)\s+{_COD}$"),
]


def _com_acento(nome_norm: str, original: str) -> str:
    """O mesmo trecho na frase original ("tenis" -> "tênis"), em minúsculas."""
    from modules.quick_replies import _norm

    alvo = nome_norm.split()
    toks = re.findall(r"[\wÀ-ÿ]+", original or "")
    for i in range(len(toks)):
        if alvo and [_norm(t) for t in toks[i:i + len(alvo)]] == alvo:
            return " ".join(toks[i:i + len(alvo)]).lower()
    return nome_norm


def parse_anotar(norm: str, original: str) -> Optional[dict]:
    for rx in _ANOTAR:
        m = rx.match(norm)
        if m:
            nome = (m.groupdict().get("nome") or "").strip()
            nome = re.sub(r"^(?:e|eh)\s+(?:o|a)\s+", "", nome)
            return {"codigo": limpa_codigo(m.group("cod")), "nome": _com_acento(nome, original)[:40]}
    return None


@skill(
    name="entrega_anotar",
    title="anotar uma encomenda",
    description="Anota o código de rastreio dos Correios de uma encomenda (com um nome, como 'fone'), para lembrar e "
                "abrir o rastreio oficial quando o senhor pedir.",
    permission=Permission.ACTION,
    timeout=5,
    parse=parse_anotar,
    params={"type": "object", "properties": {
        "codigo": {"type": "string", "maxLength": 20, "description": "Ex.: AB123456785BR"},
        "nome": {"type": "string", "maxLength": 40}}, "required": ["codigo"]},
    examples=["rastreia o código AB123456785BR, é o fone", "anota a encomenda AB 123 456 785 BR do fone"],
)
def entrega_anotar(ctx: SkillContext, codigo: str, nome: str = "") -> SkillResult:
    cod = limpa_codigo(codigo)
    if not codigo_valido(cod):
        return SkillResult(ok=False, speech="Esse código não confere com o padrão dos Correios, senhor. Pode repetir "
                                            "devagar, ou digitar na central?")
    data = _load()
    ja = next((i for i in ativas(data) if i["codigo"] == cod), None)
    if ja:
        if nome:
            ja["nome"] = nome
            _save(data)
        return SkillResult(speech=f"Já estou de olho nessa, senhor: {_nome(ja)}.", cards=[_card(data)])
    if len(ativas(data)) >= MAX_ATIVAS:
        return SkillResult(ok=False, speech="Já tenho muitas encomendas a caminho, senhor. Diga quais chegaram antes.")
    item = {"codigo": cod, "nome": nome, "criado_em": datetime.now().isoformat(timespec="minutes"), "avisados": []}
    data["itens"].append(item)
    _save(data)
    quem = f" do {nome}" if nome else ""
    return SkillResult(speech=f"Anotado, senhor: encomenda{quem}. Quando quiser saber, diga \"onde está "
                              f"{'o ' + nome if nome else 'minha encomenda'}\" e eu abro o rastreio dos Correios.",
                       cards=[_card(data)])


# ------------------------------------------------------------------ consultar
def _card(data: dict) -> dict:
    rows = [{"label": _nome(i)[:1].upper() + _nome(i)[1:], "value": f"{i['codigo']} · há {_dias(i)} dia(s)"}
            for i in sorted(ativas(data), key=lambda i: i.get("criado_em", ""))]
    return {"type": "skill", "data": {"tag": "ENCOMENDAS", "source": f"{len(rows)} a caminho",
                                      "rows": rows or [{"label": "", "value": "Nenhuma encomenda a caminho."}]}}


@skill(
    name="entregas_listar",
    title="listar as encomendas",
    description="Lista as encomendas anotadas que ainda estão a caminho.",
    permission=Permission.READ,
    timeout=5,
    triggers=[r"^(?:jarvis\s+)?(?:minhas\s+(?:encomendas|entregas)|(?:quais|que)\s+(?:encomendas|entregas)\s+"
              r"(?:estao\s+a\s+caminho|tenho|estou\s+esperando)|(?:o\s+)?que\s+(?:esta|ta)\s+a\s+caminho)$"],
    examples=["minhas encomendas", "o que está a caminho?"],
)
def entregas_listar(ctx: SkillContext) -> SkillResult:
    data = _load()
    lista = sorted(ativas(data), key=lambda i: i.get("criado_em", ""))
    if not lista:
        return SkillResult(speech="Nenhuma encomenda a caminho, senhor. Para anotar, diga \"rastreia o código\" "
                                  "seguido do código.", cards=[_card(data)])
    partes = [f"{_nome(i)}, há {_dias(i)} {'dia' if _dias(i) == 1 else 'dias'}" for i in lista[:5]]
    junta = partes[0] if len(partes) == 1 else "; ".join(partes[:-1]) + " e " + partes[-1]
    return SkillResult(speech=f"A caminho: {junta}.", cards=[_card(data)])


def _parse_onde(norm: str, original: str) -> Optional[dict]:
    m = re.match(r"^(?:jarvis\s+)?(?:onde\s+(?:esta|ta|anda)|rastreia|rastreie|como\s+esta|cade)\s+(?:o\s+|a\s+)?"
                 r"(?P<alvo>(?:minha\s+encomenda|meu\s+pacote|meu\s+pedido|encomenda|pacote|pedido)(?:\s+d[oa]s?\s+.+)?|.+?)$", norm)
    if not m:
        return None
    alvo = m.group("alvo")
    if re.search(r"\d", alvo) and parse_anotar(norm, original):
        return None  # "rastreia o código AB…" é anotar
    data = _load()
    if not ativas(data):
        return None
    if not _find(data, alvo):
        return None  # "onde está o controle" (não é encomenda) segue para as outras skills e a IA
    return {"alvo": alvo}


@skill(
    name="entrega_rastrear",
    title="abrir o rastreio de uma encomenda",
    description="Abre a página oficial de rastreio dos Correios com o código de uma encomenda anotada e copia o código.",
    permission=Permission.ACTION,
    timeout=8,
    parse=_parse_onde,
    params={"type": "object", "properties": {"alvo": {"type": "string"}}, "required": ["alvo"]},
    examples=["onde está o fone?", "rastreia minha encomenda"],
)
def entrega_rastrear(ctx: SkillContext, alvo: str) -> SkillResult:
    from skills.clipboard_ai import write_clipboard

    data = _load()
    item = _find(data, alvo)
    if not item:
        return SkillResult(ok=False, speech="Não achei essa encomenda entre as que estão a caminho, senhor.")
    copiado = write_clipboard(item["codigo"])
    fim = " O código já está copiado, se a página pedir." if copiado else ""
    return SkillResult(speech=f"Abrindo o rastreio dos Correios: {_nome(item)}, a caminho há {_dias(item)} "
                              f"{'dia' if _dias(item) == 1 else 'dias'}.{fim}",
                       url=URL.format(codigo=item["codigo"]), cards=[_card(data)])


# ------------------------------------------------------------------ chegou
def _parse_chegou(norm: str, original: str) -> Optional[dict]:
    m = re.match(r"^(?:jarvis\s+)?(?:(?:ja\s+)?chegou|recebi|ja\s+recebi)\s+(?:o\s+|a\s+|os\s+|as\s+|meu\s+|minha\s+)?(?P<alvo>.+)$", norm) or \
        re.match(r"^(?:jarvis\s+)?(?:o\s+|a\s+|meu\s+|minha\s+)?(?P<alvo>.+?)\s+(?:ja\s+)?chegou$", norm)
    if not m:
        return None
    data = _load()
    if not ativas(data) or not _find(data, m.group("alvo")):
        return None  # "cheguei" e "chegou a hora" não são encomenda
    return {"alvo": m.group("alvo")}


@skill(
    name="entrega_chegou",
    title="marcar encomenda como entregue",
    description="Marca uma encomenda anotada como entregue (sai da lista e dos lembretes).",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_chegou,
    params={"type": "object", "properties": {"alvo": {"type": "string"}}, "required": ["alvo"]},
    examples=["chegou o fone", "recebi a encomenda do fone"],
)
def entrega_chegou(ctx: SkillContext, alvo: str) -> SkillResult:
    data = _load()
    item = _find(data, alvo)
    if not item:
        return SkillResult(ok=False, speech="Não achei essa encomenda entre as que estão a caminho, senhor.")
    item["chegou_em"] = datetime.now().isoformat(timespec="minutes")
    _save(data)
    return SkillResult(speech=f"Que bom, senhor. Marquei {_nome(item)} como entregue.", cards=[_card(data)])


# ------------------------------------------------------------------ esquecer
def _parse_esquecer(norm: str, original: str) -> Optional[dict]:
    m = re.match(r"^(?:jarvis\s+)?(?:esquece|esqueca|apaga|apague|remove|remova|tira|tire|cancela|cancele)\s+"
                 r"(?:a\s+|o\s+)?(?P<alvo>(?:encomenda|pacote|pedido|rastreio)\s+.+)$", norm)
    if not m or not _find(_load(), m.group("alvo")):
        return None
    return {"alvo": m.group("alvo")}


def _confirm_esquecer(args: dict) -> str:
    return f"Paro de acompanhar a {args.get('alvo', 'encomenda')}, senhor? Diga sim para confirmar."


@skill(
    name="entrega_esquecer",
    title="esquecer uma encomenda",
    description="Para de acompanhar uma encomenda anotada. Pergunta antes.",
    permission=Permission.CRITICAL,
    timeout=5,
    confirm_text=_confirm_esquecer,
    parse=_parse_esquecer,
    params={"type": "object", "properties": {"alvo": {"type": "string"}}, "required": ["alvo"]},
    llm=False,
    examples=["esquece a encomenda do fone"],
)
def entrega_esquecer(ctx: SkillContext, alvo: str) -> SkillResult:
    data = _load()
    item = _find(data, alvo)
    if not item:
        return SkillResult(ok=False, speech="Não achei essa encomenda, senhor.")
    data["itens"] = [i for i in data["itens"] if i is not item]
    _save(data)
    return SkillResult(speech=f"Pronto, senhor. Não acompanho mais {_nome(item)}.")


# ------------------------------------------------------------------ lembretes
def avisos_devidos(data: dict, agora: datetime) -> list[tuple[dict, str, str]]:
    """(item, marco, texto) das encomendas paradas há 15 ou 30 dias, uma vez cada, das 9h às 21h. Não grava."""
    if not AVISO_HORAS[0] <= agora.hour < AVISO_HORAS[1]:
        return []
    out = []
    for i in ativas(data):
        dias = _dias(i, agora)
        marco = next((str(d) for d in sorted(AVISO_PARADA, reverse=True) if dias >= d), None)
        if not marco or marco in (i.get("avisados") or []):
            continue
        texto = (f"Senhor, {_nome(i)} está a caminho há {dias} dias. Vale conferir no rastreio dos Correios: "
                 f"diga \"onde está {'o ' + i['nome'] if i.get('nome') else 'minha encomenda'}\". Se já chegou, diga "
                 f"\"chegou {'o ' + i['nome'] if i.get('nome') else 'a encomenda'}\".")
        out.append((i, marco, texto))
    return out


@service("lembretes_entregas")
async def lembretes_entregas() -> None:
    from core import watchers

    while True:
        try:
            data = await asyncio.to_thread(_load)
            devidos = avisos_devidos(data, datetime.now())
            if devidos:
                for item, marco, _t in devidos:  # grava antes de falar: nunca repete
                    item["avisados"] = sorted(set(item.get("avisados") or []) | {m for m in map(str, AVISO_PARADA)
                                                                                 if int(m) <= int(marco)})
                await asyncio.to_thread(_save, data)
                for _i, _m, texto in devidos[:2]:
                    await watchers.deliver_alert("entrega", texto)
        except Exception:  # noqa: BLE001
            log.exception("Entregas: o laço dos lembretes falhou")
        await asyncio.sleep(1800)
