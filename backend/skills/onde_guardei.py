"""V9.6: "Onde guardei?" — memória de objetos por voz.

  - "guardei o passaporte na gaveta do escritório" / "deixei a chave do carro em cima da geladeira"
    -> "Anotado, senhor: passaporte na gaveta do escritório."
  - "onde está o passaporte?" / "onde eu guardei a chave do carro?"
    -> "Na gaveta do escritório, senhor. O senhor guardou lá no dia 3."
  - "esquece onde está o passaporte" (pede o "sim") / "o que eu já guardei?"

Guardar o mesmo objeto de novo troca o lugar e mantém os últimos 5 lugares no histórico. Os dados são pessoais:
ficam em data/objetos.json (um arquivo por perfil, via modules/profiles.PERSONAL_FILES) e nada vale com a
central bloqueada (public=False).

Frases que NÃO são desta skill (continuam onde estavam):
  - "guarde isso: ..." / "anota ..." (anotações, modules/tools.py) e "guarda uma ideia" (skills/ideias.py);
  - "guarda o último copiado" (skills/copiados.py), "guarda esse layout" (skills/workspace);
  - "onde está o vídeo/a foto/o pdf ..." (busca de arquivos, modules/files.py), a não ser que o usuário tenha
    guardado um objeto com esse nome;
  - "o que eu guardei sobre ..." (memória pesquisável, skills/memoria_busca.py);
  - "onde fica a farmácia" / "onde está o Neymar" (IA): sem "meu/minha" e sem objeto guardado, a frase segue.
"""
from __future__ import annotations

import difflib
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, skill

log = logging.getLogger("jarvis.skills.onde_guardei")

_PATH: Path = settings.DATA_DIR / "objetos.json"
HISTORY = 5  # últimos lugares de cada objeto
LIST_SPOKEN = 5  # itens falados no "o que eu já guardei"

# 1ª pessoa do passado -> 3ª pessoa ("O senhor guardou lá")
_VERBS = {"guardei": "guardou", "deixei": "deixou", "coloquei": "colocou", "botei": "botou", "pus": "pôs",
          "escondi": "escondeu", "larguei": "largou"}
_VERB_RX = "|".join(_VERBS)
_PLACE_RX = (r"(?:na|no|nas|nos|em|dentro|embaixo|debaixo|atras|ao lado|perto|junto|sobre|detras|entre|"
             r"la na|la no|ali na|ali no|aqui na|aqui no)")

_SAVE = re.compile(rf"^(?:jarvis\s+)?(?:eu\s+)?(?:ja\s+)?(?P<verbo>{_VERB_RX})\s+(?P<objeto>.+?)\s+(?P<lugar>{_PLACE_RX}\s+.+)$")
_ASK_ALWAYS = re.compile(
    rf"^(?:jarvis\s+)?(?:(?:voce\s+)?sabe\s+)?onde\s+(?:(?:e\s+)?que\s+)?(?:eu\s+)?(?:{_VERB_RX})\s+(?P<objeto>.+)$")
_ASK_MAYBE = re.compile(
    r"^(?:jarvis\s+)?(?:(?:voce\s+)?sabe\s+)?(?:onde\s+(?:esta|estao|ta|tao|fica|ficam|ficou|foi parar)|cade)\s+(?P<objeto>.+)$")
_FORGET = re.compile(
    rf"^(?:jarvis\s+)?(?:esquece|esqueca|apaga|apague|remove|remova)\s+(?:onde\s+(?:esta|estao|ficou|fica|eu\s+)?(?:{_VERB_RX})?\s*|"
    r"o\s+registro\s+(?:d[oa]s?|de)\s+)(?P<objeto>.+)$")
_LIST = re.compile(
    r"^(?:jarvis\s+)?(?:o\s+que\s+(?:eu\s+)?(?:ja\s+)?guardei|quais\s+(?:objetos|coisas)\s+(?:eu\s+)?(?:ja\s+)?guardei|"
    r"(?:lista|liste|mostra|mostre)\s+(?:os\s+)?(?:meus\s+)?objetos(?:\s+guardados)?|onde\s+estao\s+as\s+minhas\s+coisas|"
    r"quais\s+objetos\s+voce\s+(?:sabe|lembra))$")

_LEADING = {"o", "a", "os", "as", "um", "uma", "meu", "minha", "meus", "minhas", "seu", "sua", "aquele", "aquela",
            "esse", "essa", "este", "esta"}
_POSSESSIVE = re.compile(r"^(?:o\s+|a\s+|os\s+|as\s+)?(?:meu|minha|meus|minhas)\b")


# ------------------------------------------------------------------ texto
def _norm(text: str) -> str:
    from modules.quick_replies import _norm as norm

    return norm(text or "")


def key_of(objeto: str) -> str:
    """'o meu Passaporte' -> 'passaporte' (para comparar)."""
    words = _norm(objeto).split()
    while words and words[0] in _LEADING:
        words.pop(0)
    return " ".join(words)


def _display(objeto: str) -> str:
    """Nome para falar, com acentos, sem o artigo/possessivo do começo."""
    words = str(objeto or "").strip(" .,!?;:").split()
    while words and _norm(words[0]) in _LEADING:
        words.pop(0)
    return " ".join(words) or str(objeto or "").strip()


def _original_slice(norm: str, original: str, start: int, end: int) -> str:
    """O trecho [start:end] da frase normalizada, mas com as palavras da frase ORIGINAL (acentos)."""
    first = len(norm[:start].split())
    count = len(norm[start:end].split())
    tokens = re.findall(r"[^\W_]+", str(original or ""))
    if len(tokens) != len(norm.split()):
        return norm[start:end]
    return " ".join(tokens[first:first + count])


# ------------------------------------------------------------------ dados
def _load() -> dict:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        return {"itens": {}}
    except (OSError, ValueError):
        log.exception("Não consegui ler %s", _PATH)
        return {"itens": {}}
    if not isinstance(data, dict) or not isinstance(data.get("itens"), dict):
        return {"itens": {}}
    return data


def _save(data: dict) -> None:
    safe_io.write_json(_PATH, data)


def _find_similar(items: dict, key: str) -> list[str]:
    """Objetos com nome parecido ('chave' x 'chave do carro')."""
    words = set(key.split())
    out = []
    for k in items:
        other = set(k.split())
        if words and (words <= other or other <= words):
            out.append(k)
        elif difflib.SequenceMatcher(None, key, k).ratio() >= 0.8:
            out.append(k)
    return out


def _known(key: str) -> bool:
    items = _load()["itens"]
    return key in items or bool(_find_similar(items, key))


# ------------------------------------------------------------------ datas
_WEEKDAYS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
_MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
           "novembro", "dezembro"]


def when_text(iso: str, now: Optional[datetime] = None) -> str:
    """'hoje', 'ontem', 'na terça-feira', 'na semana passada', 'no dia 3', 'no dia 3 de outubro'."""
    now = now or datetime.now()
    try:
        at = datetime.fromisoformat(str(iso))
    except ValueError:
        return ""
    days = (now.date() - at.date()).days
    if days <= 0:
        return "hoje"
    if days == 1:
        return "ontem"
    if days < 7:
        day = _WEEKDAYS[at.weekday()]
        return ("no " if day in ("sábado", "domingo") else "na ") + day
    if days < 14:
        return "na semana passada"
    if (at.year, at.month) == (now.year, now.month):
        return f"no dia {at.day}"
    if at.year == now.year:
        return f"no dia {at.day} de {_MONTHS[at.month - 1]}"
    return f"no dia {at.day} de {_MONTHS[at.month - 1]} de {at.year}"


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


# ------------------------------------------------------------------ gatilhos
def _parse_save(norm: str, original: str) -> Optional[dict]:
    m = _SAVE.match(norm.strip())
    if not m:
        return None
    objeto = _original_slice(norm, original, m.start("objeto"), m.end("objeto"))
    lugar = _original_slice(norm, original, m.start("lugar"), m.end("lugar"))
    if not key_of(objeto) or len(lugar.split()) < 2:
        return None
    return {"objeto": _display(objeto), "lugar": lugar.strip(" .,!?"), "verbo": _VERBS[m.group("verbo")]}


def _parse_ask(norm: str, original: str) -> Optional[dict]:
    norm = norm.strip()
    m = _ASK_ALWAYS.match(norm)
    if m:
        return {"objeto": _display(_original_slice(norm, original, m.start("objeto"), m.end("objeto")))}
    m = _ASK_MAYBE.match(norm)
    if not m:
        return None
    raw = m.group("objeto")
    key = key_of(raw)
    if not key:
        return None
    if not _known(key):
        from modules.files import KIND_WORDS

        # "onde está o vídeo que gravei ontem" é busca de arquivo; "onde fica a farmácia", da IA
        if key.split()[0] in KIND_WORDS or not _POSSESSIVE.match(raw):
            return None
    return {"objeto": _display(_original_slice(norm, original, m.start("objeto"), m.end("objeto")))}


def _parse_forget(norm: str, original: str) -> Optional[dict]:
    m = _FORGET.match(norm.strip())
    if not m or not key_of(m.group("objeto")):
        return None
    return {"objeto": _display(_original_slice(norm, original, m.start("objeto"), m.end("objeto")))}


# ------------------------------------------------------------------ skills
def _card(rows: list[dict], source: str) -> dict:
    return {"type": "skill", "data": {"tag": "ONDE GUARDEI", "source": source, "rows": rows}}


@skill(
    name="guardar_objeto",
    title="anotar onde guardou o objeto",
    description="Anota onde o usuário guardou ou deixou um objeto (ex.: passaporte na gaveta do escritório), "
                "para responder depois 'onde está'.",
    permission=Permission.ACTION,
    timeout=8,
    parse=_parse_save,
    params={
        "type": "object",
        "properties": {
            "objeto": {"type": "string", "description": "O objeto, sem artigo (ex.: passaporte, chave do carro)."},
            "lugar": {"type": "string", "description": "Onde está, com a preposição (ex.: na gaveta do escritório)."},
            "verbo": {"type": "string", "description": "Como foi guardado: guardou, deixou, colocou..."},
        },
        "required": ["objeto", "lugar"],
    },
    examples=["guardei o passaporte na gaveta do escritório", "deixei a chave do carro em cima da geladeira"],
)
def guardar_objeto(ctx: SkillContext, objeto: str, lugar: str, verbo: str = "guardou") -> SkillResult:
    nome, key, lugar = _display(objeto), key_of(objeto), str(lugar or "").strip(" .,!?")
    if not key or not lugar:
        return SkillResult(ok=False, speech="Não entendi o objeto ou o lugar, senhor. Pode repetir?")
    now = datetime.now().isoformat(timespec="seconds")
    data = _load()
    item = data["itens"].get(key) or {"nome": nome, "historico": []}
    before = item.get("lugar", "")
    item.update({"nome": nome, "lugar": lugar, "quando": now, "verbo": verbo or "guardou"})
    item["historico"] = ([{"lugar": lugar, "quando": now}] + list(item.get("historico") or []))[:HISTORY]
    data["itens"][key] = item
    try:
        _save(data)
    except Exception:  # noqa: BLE001 - nunca dizer "anotado" sem ter gravado
        log.exception("Não consegui gravar onde ficou %s", key)
        from modules import event_log

        event_log.add("error", "Onde guardei: não consegui gravar o objeto.")
        return SkillResult(ok=False, speech="Não consegui anotar agora, senhor. Pode repetir daqui a pouco?")
    if before and _norm(before) != _norm(lugar):
        return SkillResult(speech=f"Anotado, senhor: {nome} agora {lugar}. Antes estava {before}.")
    return SkillResult(speech=f"Anotado, senhor: {nome} {lugar}.")


@skill(
    name="onde_esta_objeto",
    title="dizer onde está o objeto",
    description="Diz onde o usuário guardou um objeto que ele anotou antes (ex.: 'onde está o passaporte?').",
    permission=Permission.READ,
    timeout=8,
    parse=_parse_ask,
    params={
        "type": "object",
        "properties": {"objeto": {"type": "string", "description": "O objeto procurado (ex.: passaporte)."}},
        "required": ["objeto"],
    },
    examples=["onde está o passaporte?", "onde eu guardei a chave do carro?"],
)
def onde_esta_objeto(ctx: SkillContext, objeto: str) -> SkillResult:
    key = key_of(objeto)
    items = _load()["itens"]
    item = items.get(key)
    if item is None:
        similar = _find_similar(items, key)
        if len(similar) == 1:
            other = items[similar[0]]
            from core import confirm

            confirm.offer("skill", {"name": "onde_esta_objeto", "args": {"objeto": other.get("nome") or similar[0]}})
            return SkillResult(speech=f"Não tenho registro de {_display(objeto)}, senhor. "
                                      f"O senhor quer dizer {other.get('nome') or similar[0]}?", pending=True)
        if similar:
            nomes = [items[k].get("nome") or k for k in similar[:3]]
            lista = ", ".join(nomes[:-1]) + f" ou {nomes[-1]}"
            return SkillResult(speech=f"Não tenho registro exato, senhor. Seria {lista}?")
        return SkillResult(speech="Não tenho registro de onde o senhor guardou isso.",
                           data={"encontrado": False})
    quando = when_text(item.get("quando", ""))
    fala = f"{_cap(item['lugar'])}, senhor."
    if quando:
        fala += f" O senhor {item.get('verbo') or 'guardou'} lá {quando}."
    rows = [{"label": "📍 agora", "value": item["lugar"]}] + [
        {"label": when_text(h.get("quando", "")) or "antes", "value": h.get("lugar", "")}
        for h in (item.get("historico") or [])[1:]]
    return SkillResult(speech=fala, cards=[_card(rows, item.get("nome") or key)],
                       data={"objeto": item.get("nome"), "lugar": item["lugar"], "quando": quando})


@skill(
    name="esquecer_objeto",
    title="esquecer onde está o objeto",
    description="Apaga o registro de onde está um objeto anotado (pede confirmação).",
    permission=Permission.CRITICAL,
    timeout=8,
    parse=_parse_forget,
    params={
        "type": "object",
        "properties": {"objeto": {"type": "string", "description": "O objeto a esquecer."}},
        "required": ["objeto"],
    },
    confirm_text=lambda a: f"Apago o registro de onde está {_display(a.get('objeto', ''))}, senhor? Diga sim para confirmar.",
    examples=["esquece onde está o passaporte"],
)
def esquecer_objeto(ctx: SkillContext, objeto: str) -> SkillResult:
    key = key_of(objeto)
    data = _load()
    if key not in data["itens"]:
        return SkillResult(speech="Não tenho registro desse objeto, senhor.")
    item = data["itens"].pop(key)
    try:
        _save(data)
    except Exception:  # noqa: BLE001
        log.exception("Não consegui apagar o registro de %s", key)
        return SkillResult(ok=False, speech="Não consegui apagar agora, senhor. Tente de novo daqui a pouco.")
    return SkillResult(speech=f"Pronto, senhor. Esqueci onde estava {item.get('nome') or key}.")


@skill(
    name="listar_objetos",
    title="listar os objetos guardados",
    description="Lista os objetos que o usuário anotou onde guardou.",
    permission=Permission.READ,
    timeout=8,
    triggers=[_LIST.pattern],
    params={"type": "object", "properties": {}},
    examples=["o que eu já guardei?"],
)
def listar_objetos(ctx: SkillContext) -> SkillResult:
    items = sorted(_load()["itens"].values(), key=lambda i: i.get("quando", ""), reverse=True)
    if not items:
        return SkillResult(speech="Ainda não anotei nenhum objeto, senhor. Diga, por exemplo: guardei o passaporte na gaveta.")
    spoken = [f"{i.get('nome')} {i.get('lugar')}" for i in items[:LIST_SPOKEN]]
    fala = "; ".join(spoken)
    extra = len(items) - LIST_SPOKEN
    total = f"{len(items)} objetos anotados" if len(items) > 1 else "1 objeto anotado"
    fala = f"{_cap(total)}, senhor: {fala}." + (f" E mais {extra} no cartão." if extra > 0 else "")
    rows = [{"label": i.get("nome", ""), "value": f"{i.get('lugar', '')} ({when_text(i.get('quando', ''))})"} for i in items]
    return SkillResult(speech=fala, cards=[_card(rows, total)])
