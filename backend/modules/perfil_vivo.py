"""V9.6.2: perfil vivo e memória proativa, o que mais separa o JARVIS de uma Alexa.

A Alexa não lembra de nada e só responde. O JARVIS aprende com as conversas fatos ESTÁVEIS sobre o senhor
(gostos, rotina, pessoas, lugares, trabalho e as preferências do próprio JARVIS), mostra tudo numa tela em que o
senhor vê, corrige e apaga ("O que eu sei de você", nas Configurações) e usa isso na hora certa: no briefing, no
contexto da IA e em sugestões proativas que sempre esperam o "sim".

Antes (V6.7.3) o aprendizado sozinho guardava frases soltas em memoria.json, sem categoria, sem origem e sem como
corrigir; e o que o senhor dizia que ia fazer e não virava lembrete se perdia.

Regras deste módulo (tudo local, em data/perfil_vivo.json, com safe_io; um arquivo por pessoa, ver profiles.py):
- cada fato guarda a ORIGEM (a frase e a data), a CONFIANÇA (0 a 1) e a data em que foi CONFIRMADO;
- nunca guarda senha, documento, cartão ou conta (credenciais), em nenhum caso;
- assunto sensível (saúde, religião, política, finanças detalhadas) só entra se o senhor DISSER com clareza
  ("anota que eu ..."); o aprendizado sozinho, pela IA, nunca guarda esses assuntos;
- "não guardar mais isso" vale para sempre: o assunto vira um bloqueio e não volta, nem pela IA;
- dado pessoal só com a central liberada (prompt_context devolve vazio com ela bloqueada ou no modo visitante).
"""
from __future__ import annotations

import logging
import re
import threading
import time
import unicodedata
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.perfil_vivo")

_PATH = settings.DATA_DIR / "perfil_vivo.json"
_lock = threading.RLock()

MAX_FACTS = 300
MAX_PENDING = 60
PROMPT_CHARS = 700  # o resumo do perfil no contexto da IA nunca passa disso
PROACTIVE_EVERY_S = 60 * 60  # no máximo uma sugestão proativa por hora (fora do briefing)
PENDING_MIN_AGE = timedelta(days=2)  # "esquecida" = dita há pelo menos 2 dias...
PENDING_MAX_AGE = timedelta(days=21)  # ...e não mais que 3 semanas (depois disso, perdeu o sentido)
BIRTHDAY_AHEAD = 3  # aniversário de alguém do perfil daqui a até 3 dias

# categoria -> (rótulo, ícone)
CATEGORIES: dict[str, tuple[str, str]] = {
    "gostos": ("Gostos", "☕"),
    "rotina": ("Rotina", "🗓️"),
    "pessoas": ("Pessoas", "👥"),
    "lugares": ("Lugares", "📍"),
    "trabalho": ("Trabalho e estudo", "💼"),
    "jarvis": ("Preferências do JARVIS", "🤖"),
    "outros": ("Outros", "📝"),
}

# Credenciais: nunca, nem dito pelo senhor (o lugar delas é o cofre, não a memória)
_CREDENTIAL = re.compile(r"\b(?:senha|cpf|rg|cartao|cartao de credito|conta bancaria|agencia|pix|token|codigo de seguranca|"
                         r"cvv|numero do cartao|passaporte n)\b")
# Assuntos sensíveis: só quando o senhor diz com clareza ("anota que eu ...")
_SENSITIVE = re.compile(
    r"\b(?:doenca|diabet\w*|cancer|depress\w*|ansiedade|remedio|medicament\w*|diagnostic\w*|tratamento|terapia|"
    r"psiquiatr\w*|psicolog\w*|gravid\w*|hiv|alergi\w*|pressao alta|hipertens\w*|cirurgia|"
    r"religiao|igreja|evangelic\w*|catolic\w*|espirita|umbanda|candomble|ateu|ateia|judeu|judia|muculman\w*|"
    r"partido|vota em|votou|voto em|eleitor|esquerda|direita|bolsonar\w*|lula|petista|"
    r"salario|ganha \d|divida\w*|emprestimo|financiamento|investe \d|patrimonio|renda de|"
    r"orientacao sexual|gay|lesbica|bissexual)\b")

_CAT_HINTS: list[tuple[str, re.Pattern]] = [
    ("jarvis", re.compile(r"\b(?:jarvis|voce|me chame|me chama|chame de|voz|fale mais|falar mais|responda|resposta|"
                          r"briefing|avis\w+|notifica\w*|tema|volume)\b")),
    ("pessoas", re.compile(r"\b(?:mae|pai|esposa|esposo|marido|mulher|namorad\w|filh\w|irma\w?|av[oó]\w?|tio|tia|"
                           r"prim\w|amig\w|chefe|sogr\w|cunhad\w|neto|neta|afilhad\w|padrinho|madrinha|cachorro|gato|"
                           r"se chama|aniversario)\b")),
    ("rotina", re.compile(r"\b(?:treina|acorda|dorme|almoca|janta|todo dia|todos os dias|toda|todas as|segunda|terca|"
                          r"quarta|quinta|sexta|sabado|domingo|as \d{1,2}h|\d{1,2}h\b|de manha|a noite|costuma|rotina)\b")),
    ("lugares", re.compile(r"\b(?:mora|morar|bairro|cidade|rua|casa d\w|apartamento|academia|escritorio|"
                           r"viaj\w+|praia|restaurante|mercado|lugar)\b")),
    ("trabalho", re.compile(r"\b(?:trabalh\w+|empresa|emprego|cargo|profissao|e programador|desenvolvedor|estud\w+|"
                            r"faculdade|curso|projeto|cliente|reuniao)\b")),
    ("gostos", re.compile(r"\b(?:gosta|prefere|adora|ama|odeia|detesta|nao gosta|favorit\w|time|torce|musica|banda|"
                          r"filme|serie|comida|cafe|cha|bebe|come|hobby|joga)\b")),
]

_MONTHS = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7, "agosto": 8,
           "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}
_WEEKDAYS = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6}
_STOP_TOKENS = {"que", "com", "para", "dos", "das", "uma", "ele", "ela", "sua", "seu", "nos", "nas", "por", "mais",
                "muito", "gosta", "tem", "esta", "sobre", "isso", "meu", "minha", "eu"}


# ------------------------------------------------------------------ texto
def norm(text: str) -> str:
    n = unicodedata.normalize("NFD", (text or "").lower())
    return re.sub(r"\s+", " ", "".join(c for c in n if unicodedata.category(c) != "Mn")).strip()


def tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"\w{3,}", norm(text)) if w not in _STOP_TOKENS}


def similar(a: str, b: str, limit: float = 0.75) -> bool:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return False
    return len(ta & tb) / min(len(ta), len(tb)) >= limit


def is_credential(text: str) -> bool:
    return bool(_CREDENTIAL.search(norm(text)))


def is_sensitive(text: str) -> bool:
    return bool(_SENSITIVE.search(norm(text)))


def categorize(text: str) -> str:
    n = norm(text)
    for cat, rx in _CAT_HINTS:
        if rx.search(n):
            return cat
    return "outros"


def birthday_of(text: str) -> Optional[str]:
    """'MM-DD' quando o fato fala de aniversário com uma data (12/03, 12 de março)."""
    n = norm(text)
    if "aniversario" not in n and "nasceu" not in n:
        return None
    m = re.search(r"\b(\d{1,2})/(\d{1,2})\b", n)
    if m:
        d, mo = int(m.group(1)), int(m.group(2))
    else:
        m = re.search(r"\b(\d{1,2})\s+de\s+(" + "|".join(_MONTHS) + r")\b", n)
        if not m:
            return None
        d, mo = int(m.group(1)), _MONTHS[m.group(2)]
    try:
        date(2024, mo, d)  # 2024: aceita 29/02
    except ValueError:
        return None
    return f"{mo:02d}-{d:02d}"


def routine_slots(text: str) -> list[tuple[int, str]]:
    """[(dia_da_semana, 'HH:MM')] de um fato de rotina ('treina terça e quinta às 19h')."""
    n = norm(text)
    hm = re.search(r"\b(?:as\s+)?(\d{1,2})(?:h(\d{2})?|:(\d{2}))\b", n)
    if not hm:
        return []
    hour, minute = int(hm.group(1)), int(hm.group(2) or hm.group(3) or 0)
    if hour > 23 or minute > 59:
        return []
    days = [wd for name, wd in _WEEKDAYS.items() if re.search(rf"\b{name}\b", n)]
    if re.search(r"\b(?:todo dia|todos os dias|diariamente)\b", n):
        days = list(range(7))
    elif re.search(r"\bde segunda a sexta\b", n):
        days = [0, 1, 2, 3, 4]
    return [(d, f"{hour:02d}:{minute:02d}") for d in sorted(set(days))]


def _who(text: str) -> str:
    """A pessoa de um fato de aniversário ('Aniversário da mãe: 12/03' -> 'da mãe')."""
    m = re.search(r"anivers[aá]rio\s+(d[oa]s?\s+[^:,.0-9]+?)(?:\s+(?:é|e|em|dia|:)|[:,.]|\s+\d|$)", text, re.I)
    if m:
        return m.group(1).strip()
    m = re.search(r"^(?:[OoAa]s?\s+)?([^\s]+(?:\s+[^\s]+)?)\s+(?:faz|fará)\s+anivers", text)
    return f"de {m.group(1)}" if m else ""


# ------------------------------------------------------------------ arquivo
def _fresh() -> dict[str, Any]:
    return {"versao": 1, "fatos": [], "bloqueios": [], "pendencias": [],
            "proativo": {"ultima": 0.0, "nunca": [], "sugeridos": {}, "ligado": True}, "importado_memoria": False}


def _load() -> dict[str, Any]:
    try:
        data = safe_io.read_json(_PATH) if _PATH.exists() else {}
    except (OSError, ValueError):
        log.exception("Perfil vivo ilegível; começando vazio (a cópia do arquivo ruim fica guardada pelo safe_io)")
        data = {}
    base = _fresh()
    if isinstance(data, dict):
        base.update({k: v for k, v in data.items() if k in base})
        base["proativo"] = {**_fresh()["proativo"], **(data.get("proativo") or {})}
    if not base["importado_memoria"]:
        _import_old_memory(base)
    return base


def _save(data: dict[str, Any]) -> None:
    data["fatos"] = data["fatos"][-MAX_FACTS:]
    data["pendencias"] = data["pendencias"][-MAX_PENDING:]
    safe_io.write_json(_PATH, data)


def _import_old_memory(data: dict[str, Any]) -> None:
    """Uma vez só: o que o aprendizado sozinho (V6.7.3) guardou em memoria.json vem para o perfil, com categoria.
    As anotações ditas ("lembre que o wifi da praia é...") continuam na memória de sempre."""
    data["importado_memoria"] = True
    try:
        from modules import memory

        mem = memory.get_memory()
        auto = [f for f in mem.get("facts", []) if isinstance(f, dict) and f.get("source") == "auto"]
        for f in auto:
            text = str(f.get("text") or "").strip()
            if text and not is_credential(text):
                data["fatos"].append(_new_fact(text, None, {"frase": "", "data": f.get("created_at", ""),
                                                            "como": "memoria"}, 0.6))
        if auto:
            mem["facts"] = [f for f in mem["facts"] if f not in auto]
            memory._save(mem)  # noqa: SLF001 - mudança de dono do dado, sem cópia dupla
            log.info("Perfil vivo: %d fato(s) aprendidos antes vieram da memória.", len(auto))
        _save(data)
    except Exception:  # noqa: BLE001 - sem a importação, o perfil começa vazio e a memória antiga fica onde está
        log.exception("Perfil vivo: não consegui importar a memória antiga")


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _new_fact(text: str, category: Optional[str], origin: dict, confidence: float) -> dict[str, Any]:
    text = re.sub(r"\s+", " ", text).strip().rstrip(".")
    text = text[:1].upper() + text[1:]
    fact = {"id": "f_" + uuid.uuid4().hex[:10], "texto": text,
            "categoria": category if category in CATEGORIES else categorize(text),
            "origem": {"frase": str(origin.get("frase") or "")[:300], "data": origin.get("data") or _now_iso(),
                       "como": origin.get("como") or "conversa"},
            "confianca": round(max(0.0, min(1.0, confidence)), 2),
            "confirmado_em": date.today().isoformat() if confidence >= 1 else None,
            "criado_em": _now_iso()}
    bday = birthday_of(text)
    if bday:
        fact["aniversario"] = bday
        fact["categoria"] = "pessoas"
    return fact


# ------------------------------------------------------------------ fatos
def facts(category: str = "", query: str = "") -> list[dict[str, Any]]:
    with _lock:
        items = list(_load()["fatos"])
    if category:
        items = [f for f in items if f.get("categoria") == category]
    q = norm(query)
    if q:
        words = q.split()
        items = [f for f in items if all(w in norm(f"{f['texto']} {CATEGORIES.get(f['categoria'], ('',))[0]}")
                                         for w in words)]
    return items


def texts(limit: int = 60) -> list[str]:
    return [f["texto"] for f in facts()[-limit:]]


def grouped(query: str = "") -> list[dict[str, Any]]:
    """Para a tela: [{id, rotulo, icone, fatos: [...]}] só das categorias com fatos, na ordem de CATEGORIES."""
    items = facts(query=query)
    out = []
    for key, (label, icon) in CATEGORIES.items():
        mine = [f for f in items if f.get("categoria") == key]
        if mine:
            out.append({"id": key, "rotulo": label, "icone": icon, "fatos": list(reversed(mine))})
    return out


def is_blocked(text: str) -> bool:
    with _lock:
        blocks = _load()["bloqueios"]
    return any(similar(text, b.get("texto", ""), 0.6) for b in blocks)


def add(text: str, *, category: Optional[str] = None, phrase: str = "", how: str = "dito",
        confidence: Optional[float] = None) -> tuple[Optional[dict[str, Any]], str]:
    """Guarda um fato. Devolve (fato, situação): novo | confirmado | bloqueado | credencial | sensivel | vazio.

    how: "dito" (o senhor pediu: "anota que eu..."), "tela" (escrito na tela), "conversa" (a IA deduziu da frase).
    Só "dito" e "tela" guardam assunto sensível; "conversa" nunca.
    """
    text = re.sub(r"\s+", " ", str(text or "")).strip().rstrip(".")
    if len(text) < 4:
        return None, "vazio"
    if is_credential(text):
        return None, "credencial"
    if how == "conversa" and is_sensitive(text):
        return None, "sensivel"
    if is_blocked(text):
        return None, "bloqueado"
    conf = confidence if confidence is not None else (1.0 if how in {"dito", "tela"} else 0.7)
    with _lock:
        data = _load()
        for f in data["fatos"]:
            if similar(text, f["texto"]):
                # já sabia: o senhor repetir é uma confirmação (sobe a confiança e anota a data)
                f["confianca"] = round(min(1.0, max(float(f.get("confianca") or 0), conf) + 0.1), 2)
                f["confirmado_em"] = date.today().isoformat()
                if how in {"dito", "tela"} and text != f["texto"]:
                    f["texto"] = text[:1].upper() + text[1:]
                _save(data)
                return dict(f), "confirmado"
        fact = _new_fact(text, category, {"frase": phrase, "como": how}, conf)
        data["fatos"].append(fact)
        _save(data)
    _last_added["id"] = fact["id"]
    _last_added["texto"] = fact["texto"]
    return dict(fact), "novo"


_last_added: dict[str, str] = {"id": "", "texto": ""}


def last_added() -> Optional[dict[str, Any]]:
    fid = _last_added.get("id")
    return next((f for f in facts() if f["id"] == fid), None) if fid else None


def update(fact_id: str, *, text: Optional[str] = None, category: Optional[str] = None) -> Optional[dict[str, Any]]:
    """Correção pela tela: vale como confirmação (confiança 1)."""
    with _lock:
        data = _load()
        for f in data["fatos"]:
            if f["id"] != fact_id:
                continue
            if text is not None:
                clean = re.sub(r"\s+", " ", text).strip().rstrip(".")
                if len(clean) < 4 or is_credential(clean):
                    raise ValueError("Esse texto não pode ser guardado (curto demais ou com dado de acesso).")
                f["texto"] = clean[:1].upper() + clean[1:]
                bday = birthday_of(clean)
                if bday:
                    f["aniversario"] = bday
                else:
                    f.pop("aniversario", None)
            if category is not None:
                if category not in CATEGORIES:
                    raise ValueError("Categoria desconhecida.")
                f["categoria"] = category
            f["confianca"] = 1.0
            f["confirmado_em"] = date.today().isoformat()
            _save(data)
            return dict(f)
    return None


def confirm_fact(fact_id: str) -> Optional[dict[str, Any]]:
    return update(fact_id)


def delete(fact_id: str) -> Optional[dict[str, Any]]:
    with _lock:
        data = _load()
        hit = next((f for f in data["fatos"] if f["id"] == fact_id), None)
        if hit:
            data["fatos"] = [f for f in data["fatos"] if f["id"] != fact_id]
            _save(data)
    return hit


def forget(about: str) -> list[dict[str, Any]]:
    """'esquece que eu gosto de café': apaga os fatos que falam disso. Devolve os apagados."""
    want = tokens(about)
    if not want:
        return []
    with _lock:
        data = _load()
        gone = []
        for f in data["fatos"]:
            have = tokens(f["texto"])
            # todas as palavras importantes do pedido estão no fato (ou o fato inteiro está no pedido)
            if have and (want <= have or have <= want or similar(about, f["texto"])):
                gone.append(f)
        if gone:
            ids = {f["id"] for f in gone}
            data["fatos"] = [f for f in data["fatos"] if f["id"] not in ids]
            _save(data)
    return gone


def block(text: str) -> dict[str, Any]:
    """'Não guardar mais isso': apaga o que já sabe sobre o assunto e impede que volte (nem pela IA)."""
    text = re.sub(r"\s+", " ", str(text or "")).strip().rstrip(".")
    if not tokens(text):
        raise ValueError("Diga qual assunto não devo guardar.")
    removed = forget(text)
    with _lock:
        data = _load()
        if not any(similar(text, b.get("texto", ""), 0.9) for b in data["bloqueios"]):
            data["bloqueios"].append({"id": "b_" + uuid.uuid4().hex[:8], "texto": text, "criado_em": _now_iso()})
            _save(data)
    return {"texto": text, "apagados": len(removed)}


def block_fact(fact_id: str) -> Optional[dict[str, Any]]:
    hit = next((f for f in facts() if f["id"] == fact_id), None)
    if not hit:
        return None
    block(hit["texto"])
    return hit


def blocks() -> list[dict[str, Any]]:
    with _lock:
        return list(_load()["bloqueios"])


def unblock(block_id: str) -> bool:
    with _lock:
        data = _load()
        before = len(data["bloqueios"])
        data["bloqueios"] = [b for b in data["bloqueios"] if b.get("id") != block_id]
        if len(data["bloqueios"]) != before:
            _save(data)
            return True
    return False


# ------------------------------------------------------------------ contexto da IA
def prompt_context(message: str = "", max_chars: int = PROMPT_CHARS) -> str:
    """Resumo curto e relevante do perfil para a IA (vazio com a central bloqueada ou no modo visitante).

    Primeiro as preferências do JARVIS (valem sempre), depois o que tem palavras em comum com a frase, depois os
    mais confiáveis. Nunca passa de `max_chars`: o prompt não estoura e as regras de veracidade continuam valendo
    (o texto pede para não inventar além disso)."""
    try:
        from modules import access

        if access.is_restricted():
            return ""
    except Exception:  # noqa: BLE001 - sem saber o estado do acesso, não arrisca dado pessoal
        log.exception("Perfil vivo: estado do acesso indisponível; contexto pessoal fica de fora")
        return ""
    items = facts()
    if not items:
        return ""
    want = tokens(message)

    def score(f: dict) -> tuple:
        return (f.get("categoria") == "jarvis", len(want & tokens(f["texto"])), float(f.get("confianca") or 0),
                f.get("criado_em", ""))

    head = ("Perfil do usuário (fatos que ele contou; use só quando ajudar a resposta, com naturalidade, sem listar "
            "e sem inventar nada além disto): ")
    picked: list[str] = []
    size = len(head)
    for f in sorted(items, key=score, reverse=True):
        piece = f["texto"]
        if size + len(piece) + 2 > max_chars:
            continue
        picked.append(piece)
        size += len(piece) + 2
    return head + "; ".join(picked) if picked else ""


# ------------------------------------------------------------------ pendências (o que o senhor disse que ia fazer)
_TASK_VERBS = ("ligar|pagar|marcar|desmarcar|comprar|mandar|enviar|levar|buscar|pegar|resolver|renovar|agendar|entregar|"
               "devolver|responder|cancelar|consertar|trocar|imprimir|assinar|declarar|transferir|depositar|"
               "falar com|conversar com|visitar|agradecer|parabenizar|retirar|tirar|fazer|ir ao medico|ir no medico|"
               "ir ao dentista|ir no dentista")
_PENDING_RE = re.compile(
    r"^(?:jarvis\s+)?(?:eu\s+)?(?:preciso|tenho\s+que|tenho\s+de|nao\s+posso\s+(?:me\s+)?esquecer\s+de|devia|deveria|"
    rf"vou\s+ter\s+que)\s+(?P<acao>(?:{_TASK_VERBS})\b.+?)[.!?]*$")


def pending_from(message: str) -> Optional[str]:
    """A ação de 'preciso ligar pro dentista (essa semana)' ou None."""
    n = norm(message).replace(",", " ")
    n = re.sub(r"\s+", " ", n).strip()
    m = _PENDING_RE.match(n)
    if not m:
        return None
    acao = m.group("acao").strip()
    return acao if 2 <= len(acao.split()) <= 14 else None


def record_pending(acao: str, phrase: str = "", when: str = "", offered: bool = False) -> Optional[dict[str, Any]]:
    """Anota o que o senhor disse que ia fazer. `offered` = o JARVIS já ofereceu o lembrete na hora (não insiste)."""
    acao = re.sub(r"\s+", " ", str(acao or "")).strip(" .!?")
    if len(acao) < 4 or is_credential(acao):
        return None
    with _lock:
        data = _load()
        for p in data["pendencias"]:
            if p.get("status") in {"aberta", "oferecida"} and similar(acao, p["acao"]):
                if offered:
                    p["status"] = "oferecida"
                    _save(data)
                return dict(p)
        item = {"id": "p_" + uuid.uuid4().hex[:8], "acao": acao, "frase": str(phrase or "")[:300], "quando": when,
                "data": _now_iso(), "status": "oferecida" if offered else "aberta"}
        data["pendencias"].append(item)
        _save(data)
    return dict(item)


def capture_pending(message: str) -> Optional[dict[str, Any]]:
    acao = pending_from(message)
    return record_pending(acao, message) if acao else None


def _covered(acao: str) -> bool:
    """A pendência já virou lembrete ou tarefa (o senhor anotou por outro caminho)?"""
    from modules import reminders, tasks

    texts_ = [r.get("texto", "") for r in reminders.get_reminders(only_pending=False)]
    texts_ += [t.get("texto", "") for t in tasks.get_tasks(include_completed=True)]
    return any(similar(acao, t, 0.6) for t in texts_ if t)


def pendings(status: str = "") -> list[dict[str, Any]]:
    with _lock:
        items = list(_load()["pendencias"])
    return [p for p in items if not status or p.get("status") == status]


def refresh_pendings() -> int:
    """Marca como resolvidas as pendências que viraram lembrete ou tarefa. Devolve quantas mudaram."""
    changed = 0
    with _lock:
        data = _load()
        for p in data["pendencias"]:
            if p.get("status") in {"aberta", "oferecida", "sugerida"}:
                try:
                    covered = _covered(p["acao"])
                except Exception:  # noqa: BLE001
                    log.exception("Perfil vivo: não consegui conferir lembretes/tarefas")
                    return changed
                if covered:
                    p["status"] = "resolvida"
                    changed += 1
        if changed:
            _save(data)
    return changed


def forgotten_pending(now: Optional[datetime] = None) -> Optional[dict[str, Any]]:
    """A pendência esquecida mais antiga: dita há 2 dias a 3 semanas, nunca oferecida e sem lembrete/tarefa."""
    now = now or datetime.now()
    refresh_pendings()
    for p in pendings("aberta"):
        try:
            said = datetime.fromisoformat(p["data"])
        except (KeyError, ValueError):
            continue
        if PENDING_MIN_AGE <= now - said <= PENDING_MAX_AGE:
            return p
    return None


def set_pending_status(pending_id: str, status: str) -> None:
    with _lock:
        data = _load()
        for p in data["pendencias"]:
            if p.get("id") == pending_id:
                p["status"] = status
                _save(data)
                return


def said_when(iso: str, now: Optional[datetime] = None) -> str:
    """'ontem', 'há 3 dias', 'na semana passada'..."""
    now = now or datetime.now()
    try:
        days = (now.date() - datetime.fromisoformat(iso).date()).days
    except ValueError:
        return "outro dia"
    if days <= 0:
        return "hoje"
    if days == 1:
        return "ontem"
    if days < 7:
        return f"há {days} dias"
    if days < 14:
        return "na semana passada"
    return f"há {days // 7} semanas"


# ------------------------------------------------------------------ aniversários e conexões (briefing)
def upcoming_birthdays(today: Optional[date] = None, ahead: int = BIRTHDAY_AHEAD) -> list[dict[str, Any]]:
    """[{fato, quem, dias, data}] dos aniversários do perfil de hoje até `ahead` dias."""
    today = today or date.today()
    out = []
    for f in facts():
        md = f.get("aniversario")
        if not md:
            continue
        mo, d = (int(x) for x in md.split("-"))
        for year in (today.year, today.year + 1):
            try:
                day = date(year, mo, d)
            except ValueError:  # 29/02 fora de ano bissexto: comemora em 28/02
                day = date(year, mo, 28)
            diff = (day - today).days
            if 0 <= diff <= ahead:
                out.append({"fato": f, "quem": _who(f["texto"]), "dias": diff, "data": day.isoformat()})
                break
    return sorted(out, key=lambda b: b["dias"])


def _days_word(days: int) -> str:
    return "hoje" if days == 0 else "amanhã" if days == 1 else f"daqui a {days} dias"


def connections(now: datetime, *, agenda: Optional[list[dict]] = None, match: Optional[dict] = None) -> list[dict]:
    """Observações que ligam o perfil ao dia, para a Leitura JARVIS do bom dia: [{icon, title, text}].

    - aniversário de alguém do perfil de hoje a 3 dias;
    - jogo do time no mesmo horário (até 2 h) de um compromisso de hoje;
    - rotina do perfil (treino às 19h) batendo com um compromisso de hoje.
    Nada é inventado: só fatos do perfil e o que o briefing já leu (agenda de hoje e o jogo do cache)."""
    try:
        from modules import access

        if access.is_restricted():
            return []
    except Exception:  # noqa: BLE001
        return []
    notes: list[dict] = []
    for b in upcoming_birthdays(now.date()):
        quem = b["quem"] or "de alguém próximo"
        notes.append({"icon": "🎂", "title": "Aniversário chegando",
                      "text": f"O aniversário {quem} é {_days_word(b['dias'])}."})
        break
    timed = []
    for it in agenda or []:
        hm = str(it.get("time") or "")
        if re.fullmatch(r"\d{2}:\d{2}", hm):
            timed.append((hm, re.sub(r"\s+", " ", str(it.get("title") or "compromisso")).strip()))

    def minutes(hm: str) -> int:
        h, m = hm.split(":")
        return int(h) * 60 + int(m)

    if match and match.get("hm") and re.fullmatch(r"\d{2}:\d{2}", match["hm"]):
        for hm, title in timed:
            if abs(minutes(hm) - minutes(match["hm"])) <= 120:
                notes.append({"icon": "⚽", "title": "Jogo e compromisso",
                              "text": f"O jogo do {match.get('team') or 'time'} às {match['hm']} cai perto de {title}, às {hm}."})
                break
    for f in facts("rotina"):
        slots = [hm for wd, hm in routine_slots(f["texto"]) if wd == now.weekday()]
        hit = next(((s, hm, t) for s in slots for hm, t in timed if abs(minutes(s) - minutes(hm)) < 60), None)
        if hit:
            notes.append({"icon": "🗓", "title": "Rotina e agenda",
                          "text": f"Hoje há {hit[2]} às {hit[1]}, no horário em que o senhor costuma: {f['texto'][:1].lower() + f['texto'][1:]}."})
            break
    return notes


# ------------------------------------------------------------------ sugestões proativas (limites)
def proactive_state() -> dict[str, Any]:
    with _lock:
        return dict(_load()["proativo"])


def proactive_enabled() -> bool:
    return bool(proactive_state().get("ligado", True))


def set_proactive(on: bool) -> None:
    with _lock:
        data = _load()
        data["proativo"]["ligado"] = bool(on)
        if on:
            data["proativo"]["nunca"] = []
        _save(data)


def never(kind: str) -> None:
    """'Para de sugerir isso': aquele tipo de sugestão não volta mais (até o senhor religar)."""
    with _lock:
        data = _load()
        if kind and kind not in data["proativo"]["nunca"]:
            data["proativo"]["nunca"].append(kind)
            _save(data)


def can_suggest(kind: str, key: str, now_ts: Optional[float] = None) -> bool:
    st = proactive_state()
    now_ts = now_ts if now_ts is not None else time.time()
    if not st.get("ligado", True) or kind in (st.get("nunca") or []):
        return False
    if key in (st.get("sugeridos") or {}):
        return False  # cada coisa é sugerida uma vez só (sem insistir)
    return now_ts - float(st.get("ultima") or 0) >= PROACTIVE_EVERY_S


def mark_suggested(kind: str, key: str, now_ts: Optional[float] = None) -> None:
    now_ts = now_ts if now_ts is not None else time.time()
    with _lock:
        data = _load()
        pro = data["proativo"]
        pro["ultima"] = now_ts
        pro["ultimo_tipo"] = kind
        sug = pro.setdefault("sugeridos", {})
        sug[key] = now_ts
        if len(sug) > 200:  # só as mais recentes
            for old in sorted(sug, key=sug.get)[:-200]:
                sug.pop(old, None)
        _save(data)


def last_kind() -> str:
    return str(proactive_state().get("ultimo_tipo") or "")


def reset_for_tests() -> None:
    _last_added.update(id="", texto="")
