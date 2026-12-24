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

V9.6.3 (camada de confiança, recurso 2): esta é a ÚNICA memória. O "lembre que ..." de modules/memory.py, as missões e
o mapa do Modo Desk leem e gravam aqui (antes havia duas listas, e corrigir uma deixava a versão antiga na outra).
Cada fato ganhou TIPO, VALIDADE (permanente, até uma data ou reconfirmar a cada X dias) e PRIVADA. Memória vencida
nunca é afirmada: o JARVIS pergunta se ainda vale. Corrigir troca o texto e a fonte no mesmo fato; apagar tira também
da busca, das conversas guardadas e das frases do histórico de ações.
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

MAX_FACTS = 300  # passando disso, só sai o que a IA deduziu e o senhor nunca confirmou (ver _cortar)
MAX_PENDING = 60
PROMPT_CHARS = 1000  # o resumo do perfil no contexto da IA nunca passa disso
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
    ("rotina", re.compile(r"\b(?:treino|acordo|durmo|almoco|janto|costumo|treina|acorda|dorme|almoca|janta|todo dia|todos os dias|toda|todas as|segunda|terca|"
                          r"quarta|quinta|sexta|sabado|domingo|as \d{1,2}h|\d{1,2}h\b|de manha|a noite|costuma|rotina)\b")),
    ("lugares", re.compile(r"\b(?:mora|morar|bairro|cidade|rua|casa d\w|apartamento|academia|escritorio|"
                           r"viaj\w+|praia|restaurante|mercado|lugar)\b")),
    ("trabalho", re.compile(r"\b(?:trabalh\w+|empresa|emprego|cargo|profissao|e programador|desenvolvedor|estud\w+|"
                            r"faculdade|curso|projeto|cliente|reuniao)\b")),
    ("gostos", re.compile(r"\b(?:gosto|prefiro|adoro|amo|odeio|detesto|torco|gosta|prefere|adora|ama|odeia|detesta|nao gosta|favorit\w|time|torce|musica|banda|"
                          r"filme|serie|comida|cafe|cha|bebe|come|hobby|joga)\b")),
]

# V9.6.3: tipo do fato (a categoria continua sendo o grupo da tela)
TIPOS = {"preferencia": "Preferência", "fato": "Fato", "combinado": "Combinado", "pessoa": "Pessoa",
         "projeto": "Projeto", "rotina": "Rotina"}
_TIPO_CAT = {"gostos": "preferencia", "jarvis": "preferencia", "pessoas": "pessoa", "rotina": "rotina"}
PERMANENTE = {"tipo": "permanente"}
APAGADO_S = 120  # por esse tempo, a conversa e o histórico não regravam o que acabou de ser apagado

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
    for f in base["fatos"]:
        _completar(f)
    _import_old_memory(base)
    return base


def tipo_de(text: str, category: str) -> str:
    n = norm(text)
    if re.search(r"\bcombin(?:ei|amos|ou|ado)\b", n):
        return "combinado"
    if re.search(r"\bprojeto\b", n):
        return "projeto"
    return _TIPO_CAT.get(category, "fato")


def _completar(f: dict[str, Any]) -> dict[str, Any]:
    """V9.6.3: campos novos nos fatos gravados por versões anteriores."""
    if f.get("tipo") not in TIPOS:
        f["tipo"] = tipo_de(f.get("texto", ""), f.get("categoria", ""))
    if not isinstance(f.get("validade"), dict):
        f["validade"] = dict(PERMANENTE)
    if not isinstance(f.get("privada"), bool):
        f["privada"] = is_sensitive(f.get("texto", "")) or is_credential(f.get("texto", ""))
    return f


def _cortar(fatos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Antes, o corte levava os mais antigos, fossem quais fossem: podia sumir o que o senhor contou (ou o que acabara de
    vir da memória antiga). Agora só sai dedução não confirmada; o que o senhor disse fica, mesmo passando do limite."""
    sobra = len(fatos) - MAX_FACTS
    if sobra <= 0:
        return fatos
    fora = {f["id"] for f in [f for f in fatos[:-1] if (f.get("origem") or {}).get("como") == "conversa"
                              and not f.get("confirmado_em")][:sobra]}
    if fora:
        log.info("Perfil vivo cheio: %d dedução(ões) não confirmada(s) saíram.", len(fora))
    return [f for f in fatos if f["id"] not in fora]


def _save(data: dict[str, Any]) -> None:
    data["fatos"] = _cortar(data["fatos"])
    data["pendencias"] = data["pendencias"][-MAX_PENDING:]
    safe_io.write_json(_PATH, data)


_SABE = {"dito": 3, "tela": 3, "missao": 3, "conversa": 2, "memoria": 1, "antiga": 0, "desconhecida": -1}


def _juntar_antiga(f: dict[str, Any], origem: dict[str, Any], categoria: Any) -> None:
    """A memória antiga repete um fato que já existe: a fonte que diz mais fica, e a outra não some."""
    atual = f.get("origem") or {}
    melhor, outra = (origem, atual) if _SABE.get(origem["como"], -1) > _SABE.get(atual.get("como"), -1) else (atual, origem)
    f["origem"] = melhor
    if outra and outra not in f.setdefault("outras_origens", []):
        f["outras_origens"].append(outra)
    if categoria in CATEGORIES and categoria != f.get("categoria"):
        if f.get("categoria") == "outros":
            f["categoria"] = categoria
        else:
            f["categoria_antiga"] = categoria


def _import_old_memory(data: dict[str, Any]) -> None:
    """O que ainda estiver nas listas de memoria.json (versões anteriores) muda de dono: vem para cá e sai de lá.

    A fonte é a que se sabe: sem registro de como foi aprendido, fica "antiga" ou "desconhecida", nunca inventada.
    Nada se perde: uma anotação antiga com dado de acesso vem marcada como privada (não vai para a IA nem a nuvem)."""
    try:
        from modules import memory

        old = memory.listas_antigas()
        if not old:
            data["importado_memoria"] = True
            return
        have = {norm(f["texto"]): f for f in data["fatos"]}
        novos = []
        for item in old:
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            como = {"auto": "memoria", "missao": "missao"}.get(item.get("source"),
                                                                "antiga" if item.get("created_at") else "desconhecida")
            f = _new_fact(text, item.get("category"), {"frase": "", "data": item.get("created_at") or None, "como": como},
                          0.6 if como == "memoria" else 0.9)
            if como == "desconhecida":
                f["origem"]["data"] = ""
            igual = have.get(norm(f["texto"]))
            if igual:
                _juntar_antiga(igual, f["origem"], item.get("category"))
                continue
            novos.append(f)
            have[norm(f["texto"])] = f
        data["fatos"] = novos + data["fatos"]
        data["importado_memoria"] = True
        _save(data)
        ficaram = {f["id"] for f in data["fatos"]}
        if any(f["id"] not in ficaram for f in novos):
            log.error("Perfil vivo: parte da memória antiga não coube; ela continua em memoria.json")
            return
        memory.limpar_listas_antigas()  # só depois de gravado aqui, e com tudo dentro
        log.info("Perfil vivo: %d fato(s) vieram da memória antiga.", len(novos))
    except Exception:  # noqa: BLE001 - sem a importação, a memória antiga fica onde está e tentamos de novo
        log.exception("Perfil vivo: não consegui importar a memória antiga")


# ------------------------------------------------------------------ fato novo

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
    return _completar(fact)


# ------------------------------------------------------------------ V9.6.3: validade
def vencida(f: dict[str, Any], hoje: Optional[date] = None) -> bool:
    """Passou da data, ou do prazo de reconfirmação? Então não pode ser afirmada como fato."""
    hoje = hoje or date.today()
    v = f.get("validade") or PERMANENTE
    try:
        if v.get("tipo") == "ate":
            return hoje > date.fromisoformat(v["data"])
        if v.get("tipo") == "reconfirmar":
            # o prazo conta de quando foi pedido ou da última confirmação, o que for mais novo: antes, pedir "a cada 30
            # dias" num fato confirmado há 40 já nascia vencido
            base = max(str(v.get("desde") or ""), str(f.get("confirmado_em") or ("" if v.get("desde") else f.get("criado_em")) or ""))[:10]
            return hoje > date.fromisoformat(base) + timedelta(days=int(v["dias"]))
    except (KeyError, TypeError, ValueError):
        log.warning("Perfil vivo: validade ilegível no fato %s; peço para reconfirmar", f.get("id"))
        return True
    return False


def validade_ok(v: Any) -> dict[str, Any]:
    """Confere a validade vinda da tela ou da voz (ValueError com o motivo)."""
    tipo = v.get("tipo") if isinstance(v, dict) else None
    if tipo == "permanente":
        return dict(PERMANENTE)
    if tipo == "ate":
        try:
            return {"tipo": "ate", "data": date.fromisoformat(str(v.get("data") or "")).isoformat()}
        except ValueError as exc:
            raise ValueError("Data de validade inválida.") from exc
    if tipo == "reconfirmar":
        try:
            dias = int(v.get("dias"))
        except (TypeError, ValueError) as exc:
            raise ValueError("Diga de quantos em quantos dias devo reconfirmar.") from exc
        if not 1 <= dias <= 3650:
            raise ValueError("O prazo de reconfirmação vai de 1 a 3650 dias.")
        return {"tipo": "reconfirmar", "dias": dias}
    raise ValueError("Validade desconhecida.")


def validos() -> list[dict[str, Any]]:
    """Os fatos que o JARVIS pode afirmar (sem os vencidos)."""
    return [f for f in facts() if not vencida(f)]


def ajustar(fact_id: str, *, validade: Optional[dict] = None, privada: Optional[bool] = None,
            tipo: Optional[str] = None) -> Optional[dict[str, Any]]:
    """Muda validade, privacidade ou tipo, sem mexer no texto, na fonte nem na confirmação."""
    if validade is not None:
        validade = validade_ok(validade)
    if tipo is not None and tipo not in TIPOS:
        raise ValueError("Tipo desconhecido.")
    with _lock:
        data = _load()
        f = next((x for x in data["fatos"] if x["id"] == fact_id), None)
        if not f:
            return None
        if validade is not None:
            if validade["tipo"] == "reconfirmar":
                validade["desde"] = date.today().isoformat()
            f["validade"] = validade
        if privada is not None:
            f["privada"] = bool(privada)
        if tipo is not None:
            f["tipo"] = tipo
        _save(data)
        return dict(f)


# ------------------------------------------------------------------ V9.6.3: de qual memória estamos falando ("isso")
_foco: dict[str, Any] = {"id": "", "ts": 0.0}
_usados: dict[str, Any] = {"ids": [], "ts": 0.0}


def focar(fact_id: str) -> None:
    _foco.update(id=fact_id, ts=time.time())


def em_foco() -> Optional[dict[str, Any]]:
    """A memória a que "isso" se refere: a que acabou de ser dita ou anotada, ou a que a IA usou na última resposta.

    None quando não dá para saber: melhor perguntar do que atribuir uma fonte errada."""
    from modules import memory

    last = memory.last_exchange()
    try:
        at = datetime.fromisoformat(str(last["at"])).timestamp() if last else 0.0
    except (KeyError, ValueError):
        at = 0.0
    todos = {f["id"]: f for f in facts()}
    # a troca em que o fato foi dito é gravada logo depois dele; qualquer conversa posterior muda o assunto
    if _foco["id"] in todos and time.time() - _foco["ts"] < 600 and at <= _foco["ts"] + 20:
        return todos[_foco["id"]]
    if not last or not -1 <= at - _usados["ts"] < 180:
        return None
    dito = tokens(str(last.get("assistant") or ""))
    notas = []
    for fid in _usados["ids"]:
        t = tokens(todos[fid]["texto"]) if fid in todos else set()
        if t and len(t & dito) / len(t) >= 0.75:
            notas.append((len(t & dito), fid))
    notas.sort(reverse=True)
    if not notas or (len(notas) > 1 and notas[0][0] == notas[1][0]):
        return None
    return todos[notas[0][1]]


# ------------------------------------------------------------------ V9.6.3: apagar de verdade
_apagados: list[tuple[float, dict[str, Any]]] = []


def _plano(text: str) -> str:
    return " ".join(re.findall(r"\w+", norm(text)))


def _trechos(f: dict[str, Any]) -> list[str]:
    """As formas em que o fato aparece numa conversa: o texto e a frase dita (com e sem o "anota que")."""
    frase = _plano((f.get("origem") or {}).get("frase") or "")
    out = [_plano(f["texto"]), frase, re.sub(r"^.*?\bque ", "", frase)]
    return list(dict.fromkeys(t for t in out if len(t.split()) >= 2))


def fala_de(f: dict[str, Any], text: str) -> bool:
    n = f" {_plano(text)} "
    t = tokens(f["texto"])
    return any(f" {x} " in n for x in _trechos(f)) or (len(t) >= 3 and t <= tokens(text))


def recem_apagado(text: str) -> bool:
    agora = time.time()
    return any(agora - ts < APAGADO_S and fala_de(f, text) for ts, f in _apagados)


def _purgar(gone: list[dict[str, Any]]) -> None:
    """Tira os fatos apagados da busca, das conversas guardadas e das frases do histórico de ações."""
    if not gone:
        return
    _apagados[:] = [(ts, f) for ts, f in _apagados if time.time() - ts < APAGADO_S] + [(time.time(), f) for f in gone]
    from modules import acoes, memory, memory_index

    for nome, limpa in (("conversas", memory.esquecer_conversas), ("busca", memory_index.esquecer),
                        ("histórico", acoes.esquecer_frases)):
        try:
            limpa(gone)
        except Exception:  # noqa: BLE001 - uma limpeza que falha não pode impedir as outras
            log.exception("Perfil vivo: não consegui limpar %s do que foi apagado", nome)


def apagar_tudo() -> int:
    """Apaga todos os fatos e pendências, sem cópia para desfazer. Os "não guardar mais" continuam valendo."""
    with _lock:
        data = _load()
        # a frase de uma pendência ("preciso ligar pro dentista") também sai das conversas e do histórico
        gone = data["fatos"] + [{"id": p.get("id"), "texto": p.get("acao") or "", "origem": {"frase": p.get("frase") or ""}}
                                for p in data["pendencias"]]
        total = len(data["fatos"])
        data["fatos"], data["pendencias"] = [], []
        _save(data)
    _purgar(gone)
    from modules import acoes

    acoes.esquecer_copias({_PATH.name, "memoria.json"})
    return total


def exportar() -> dict[str, Any]:
    with _lock:
        data = _load()
    return {"exportado_em": _now_iso(), "memorias": data["fatos"], "nao_guardar": data["bloqueios"]}


# ------------------------------------------------------------------ fatos
def _sem_prazo_vencido(f: dict[str, Any]) -> bool:
    """O senhor confirmou, repetiu ou corrigiu: o prazo segue o mesmo. Só o "vale até" que já passou sai, e isso é dito
    (True), em vez de virar permanente em silêncio. O "a cada X dias" recomeça sozinho, pela data da confirmação."""
    if (f.get("validade") or {}).get("tipo") == "ate" and vencida(f):
        f["validade"] = dict(PERMANENTE)
        return True
    return False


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
                    f["origem"] = {"frase": phrase[:300], "data": _now_iso(), "como": how}  # a fonte do texto atual
                saiu = _sem_prazo_vencido(f)
                _save(data)
                focar(f["id"])
                return {**f, "prazo_saiu": saiu}, "confirmado"
        fact = _new_fact(text, category, {"frase": phrase, "como": how}, conf)
        data["fatos"].append(fact)
        _save(data)
    _apagados[:] = [(ts, f) for ts, f in _apagados if not similar(text, f["texto"])]  # voltou a pedido do senhor
    if how != "conversa":
        focar(fact["id"])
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
                novo = clean[:1].upper() + clean[1:]
                if novo != f["texto"]:  # V9.6.3: a fonte mostrada é a da versão que vale, não a da antiga
                    f["origem"] = {"frase": "", "data": _now_iso(), "como": "tela"}
                f["texto"] = novo
                bday = birthday_of(clean)
                if bday:
                    f["aniversario"] = bday
                else:
                    f.pop("aniversario", None)
            if category is not None:
                if category not in CATEGORIES:
                    raise ValueError("Categoria desconhecida.")
                f["categoria"] = category
            saiu = _sem_prazo_vencido(f)
            f["confianca"] = 1.0
            f["confirmado_em"] = date.today().isoformat()
            _save(data)
            return {**f, "prazo_saiu": saiu}
    return None


def corrigir(fact_id: str, text: str, phrase: str = "") -> Optional[tuple[dict[str, Any], str]]:
    """V9.6.3: "isso mudou: agora é ...". Troca no MESMO fato e tira as cópias da versão antiga. (fato, texto antigo)."""
    clean = re.sub(r"\s+", " ", text or "").strip().rstrip(".")
    if len(clean) < 4 or is_credential(clean):
        raise ValueError("Esse texto não pode ser guardado (curto demais ou com dado de acesso).")
    with _lock:
        data = _load()
        f = next((x for x in data["fatos"] if x["id"] == fact_id), None)
        if not f:
            return None
        antigo = f["texto"]
        f["texto"] = clean[:1].upper() + clean[1:]
        f["origem"] = {"frase": phrase[:300], "data": _now_iso(), "como": "dito"}
        saiu = _sem_prazo_vencido(f)
        f["confianca"], f["confirmado_em"] = 1.0, date.today().isoformat()
        f["privada"] = bool(f.get("privada")) or is_sensitive(clean)
        f.pop("aniversario", None)
        if birthday_of(clean):
            f["aniversario"] = birthday_of(clean)
        iguais = {norm(antigo), norm(f["texto"])}
        copias = [x for x in data["fatos"] if x["id"] != fact_id and norm(x["texto"]) in iguais]
        data["fatos"] = [x for x in data["fatos"] if x not in copias]
        _save(data)
    # a cópia da versão antiga também sai da busca, das conversas e do histórico; a que já dizia a versão nova não é
    # purgada, porque a frase dela continua valendo
    _purgar([x for x in copias if not fala_de(x, f["texto"])])
    focar(fact_id)
    return {**f, "prazo_saiu": saiu}, antigo


def confirm_fact(fact_id: str) -> Optional[dict[str, Any]]:
    return update(fact_id)


def delete(fact_id: str) -> Optional[dict[str, Any]]:
    with _lock:
        data = _load()
        hit = next((f for f in data["fatos"] if f["id"] == fact_id), None)
        if hit:
            data["fatos"] = [f for f in data["fatos"] if f["id"] != fact_id]
            _save(data)
    _purgar([hit] if hit else [])
    return hit


def achar(about: str) -> list[dict[str, Any]]:
    """Os fatos que falam do assunto: todas as palavras importantes do pedido (ou o fato inteiro no pedido)."""
    want = tokens(about)
    if not want:
        return []
    out = []
    for f in facts():
        have = tokens(f["texto"])
        if have and (want <= have or have <= want or similar(about, f["texto"])):
            out.append(f)
    return out


def forget(about: str) -> list[dict[str, Any]]:
    """'esquece que eu gosto de café': apaga os fatos que falam disso. Devolve os apagados."""
    with _lock:
        gone = achar(about)
        if gone:
            data = _load()
            ids = {f["id"] for f in gone}
            data["fatos"] = [f for f in data["fatos"] if f["id"] not in ids]
            _save(data)
    _purgar(gone)
    return gone


def apagar_ids(ids: list[str]) -> list[dict[str, Any]]:
    """Apaga exatamente estes fatos (o conjunto que o senhor viu na pergunta), e não o que casar com o assunto agora."""
    with _lock:
        data = _load()
        gone = [f for f in data["fatos"] if f["id"] in set(ids)]
        if gone:
            data["fatos"] = [f for f in data["fatos"] if f not in gone]
            _save(data)
    _purgar(gone)
    return gone


LOTE = 3  # mais que isso de uma vez é apagar em lote: prévia e "sim" antes


def perguntar_lote(assunto: str, achados: list[dict[str, Any]]) -> str:
    from core import confirm

    ids = [f["id"] for f in achados]
    confirm.offer("skill", {"name": "memoria_apagar_assunto", "args": {"assunto": assunto, "ids": ids}, "message": ""})
    return pergunta_lote(ids)


def pergunta_lote(ids: list[str]) -> str:
    alvo = [f["texto"] for f in facts() if f["id"] in set(ids)]
    resto = f", e mais {len(alvo) - 3}" if len(alvo) > 3 else ""
    return (f"Isso apaga {len(alvo)} {'memória' if len(alvo) == 1 else 'memórias'}, senhor: {'; '.join(alvo[:3])}{resto}. "
            "Diga sim para confirmar.")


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
# palavras que aparecem em qualquer frase: dividir só isso não quer dizer que a pergunta é sobre o fato
_FRACAS = set(_WEEKDAYS) | set(_MONTHS) | {
    "hoje", "amanha", "ontem", "dia", "dias", "hora", "horas", "semana", "mes", "ano", "todo", "toda", "todos", "todas", "cada",
    "manha", "tarde", "noite", "faz", "fazer", "quando", "qual", "quais", "quanto", "quantos", "onde", "como", "quem", "porque",
    "posso", "pode", "quero", "vou", "tenho", "ser", "era", "foi", "sao", "voce", "jarvis", "senhor", "bom", "boa", "favor"}


def _importantes(text: str) -> set[str]:
    return {w for w in tokens(text) if w not in _FRACAS and not w[0].isdigit()}


def pergunta_sobre(message: str, f: dict[str, Any]) -> bool:
    """A frase é mesmo sobre este fato? Duas palavras importantes em comum, ou a frase só fala disso ("e a terapia?").

    É a porta da memória privada para a IA: antes, uma palavra qualquer em comum já a levava junto."""
    quer, tem = _importantes(message), _importantes(f["texto"])
    return bool(quer) and (len(quer & tem) >= 2 or quer <= tem)


# V9.6.3 (mobile): para fora só vai o que foi aprovado: gostos, rotina e como o JARVIS deve se portar. Antes ia tudo o que não
# tivesse uma palavra proibida, e "Reúne na Acme às 9h" ou "A Ana faz anos em maio" passavam por não terem nenhuma
SAI_DAQUI = frozenset({"gostos", "rotina", "jarvis"})
_IDENTIFICA = re.compile(r"\d{4,}|\(\d{2}\)|@|\b(?:cep|endereco|avenida|av|travessa|alameda|rodovia|condominio|bloco|apto|telefone|whatsapp|zap|"
                         r"numero d\w+|e ?mail|anos em|nasceu|nascimento|chefe|colegas?|vizinh\w+)\b")
# nome próprio depois de "com o", "da", "na": pessoa, empresa ou lugar que nenhuma palavra denuncia
_NOME_PROPRIO = re.compile(r"\b(?:[Cc]om|[Pp]ara|[Pp]ra|[Dd][ao]s?|[Nn][ao]s?|[Ee]m|[Aa]o?|[Àà])\s+(?:[oa]s?\s+)?(?!J(?:arvis|ARVIS|\.A))[A-ZÀ-Ý]")
_TORCE = re.compile(r"\b[Tt]or[cç]\w+\s+(?:para|pra|pel[oa])\s+(?:[oa]\s+)?")


def texto_pode_sair(texto: str, categoria: Optional[str] = None) -> bool:
    """Uma frase solta ou o texto de um fato. A categoria guardada não basta: a frase também não pode falar de gente, lugar ou trabalho."""
    from modules import rota_ia

    n = norm(texto)
    if (categoria or categorize(texto)) not in SAI_DAQUI or any(rx.search(n) for c, rx in _CAT_HINTS if c not in SAI_DAQUI):
        return False
    return not (_IDENTIFICA.search(n) or _NOME_PROPRIO.search(_TORCE.sub("", texto)) or birthday_of(texto) or rota_ia.tem_dado_pessoal(texto))


def pode_sair(f: dict[str, Any]) -> bool:
    """V9.6.3 (mobile): este fato pode ir para a nuvem ou responder a outro aparelho?"""
    return not f.get("privada") and not vencida(f) and texto_pode_sair(f["texto"], f.get("categoria") or "outros")


def cita_privada(texto: str) -> bool:
    """O texto (uma conversa guardada) conta alguma memória privada?"""
    t = tokens(texto)
    return any(fala_de(f, texto) or (len(i := _importantes(f["texto"])) >= 2 and i <= t) for f in facts() if f.get("privada"))


def prompt_context(message: str = "", max_chars: int = PROMPT_CHARS, sem=None) -> str:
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
    want = tokens(message)
    _usados.update(ids=[], ts=time.time())
    # V9.6.3: a privada só vai quando a pergunta é sobre ela; dado de acesso (anotação antiga) nunca vai
    items = [f for f in facts() if not is_credential(f["texto"]) and (not f.get("privada") or pergunta_sobre(message, f))]
    from core import voice_route

    if voice_route.is_remote():  # V9.6.3 (mobile): a memória privada não responde a outro aparelho, nem perguntando dela
        items = [f for f in items if pode_sair(f)]
    if sem is not None:  # V9.6.3: a IA que não é o Claude não recebe saúde, dinheiro nem família
        items = [f for f in items if not f.get("privada") and not sem(f["texto"])]
    if not items:
        return ""
    duvida = [f["texto"] for f in items if vencida(f) and want & tokens(f["texto"])][:2]
    items = [f for f in items if not vencida(f)]
    tail = ("Memórias VENCIDAS (não afirme como fato; pergunte ao usuário se ainda vale antes de usar): "
            + "; ".join(t[:120] for t in duvida)) if duvida else ""

    def score(f: dict) -> tuple:
        return (f.get("categoria") == "jarvis", len(want & tokens(f["texto"])), float(f.get("confianca") or 0),
                f.get("criado_em", ""))

    head = ("Perfil do usuário (use só quando ajudar a resposta, com naturalidade, sem listar e sem inventar nada além "
            "disto; vale mais que conversas antigas): ")
    picked: list[str] = []
    size = len(head) + len(tail) + 1
    for f in sorted(items, key=score, reverse=True):
        piece = f["texto"]
        if size + len(piece) + 2 > max_chars:
            continue
        picked.append(piece)
        _usados["ids"].append(f["id"])
        size += len(piece) + 2
    return "\n".join(x for x in (head + "; ".join(picked) if picked else "", tail) if x)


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
    for f in validos():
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
    for f in [x for x in validos() if x.get("categoria") == "rotina"]:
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


def last_kind(ate_s: Optional[float] = None) -> str:
    """O tipo da última sugestão; com ate_s, só se ela foi feita há no máximo tantos segundos."""
    est = proactive_state()
    if ate_s is not None and time.time() - float(est.get("ultima") or 0) > ate_s:
        return ""
    return str(est.get("ultimo_tipo") or "")


def reset_for_tests() -> None:
    _last_added.update(id="", texto="")
    _foco.update(id="", ts=0.0)
    _usados.update(ids=[], ts=0.0)
    _apagados.clear()
