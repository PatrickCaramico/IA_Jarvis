"""V9.6.2: rotinas por voz. Antes, as rotinas (os "protocolos": "modo trabalho", "vou dormir", "estou saindo") só
se criavam em Configurações › Automação. Agora, pela voz:

- "cria uma rotina estudo: abre o Notion, toca lofi no YouTube e foco de 25 minutos" (cada pedaço vira um passo; o
  que não for volume/foco/silêncio/música/bloquear/clima/compras/fala vira um pedido comum que o JARVIS já entende);
- "o que faz a rotina estudo?", "quais são minhas rotinas?";
- "roda o modo trabalho todo dia útil às 9h" / "toda segunda às 8" / "tira o horário da rotina trabalho";
- "apaga a rotina estudo" (pergunta antes).

Para usar: "modo estudo", "rotina estudo" ou "protocolo estudo" (modules/protocols.py). No horário marcado, o serviço
`rotinas_agendadas` roda a rotina sozinho (uma vez por dia) e fala o resultado.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
import unicodedata
from datetime import datetime
from typing import Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, service, skill

log = logging.getLogger("jarvis.rotinas")

_PATH = settings.DATA_DIR / "rotinas_agenda.json"  # última vez que cada rotina agendada rodou
INTERVAL_S = 20

DAY_NAMES = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
_DAY_KEYS = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6}
_VERBS = (r"abre|abra|abrir|toca|toque|tocar|coloca|coloque|poe|ponha|liga|ligue|desliga|desligue|bloqueia|bloqueie|"
          r"pausa|pause|para|pare|foco|modo|volume|fala|fale|diz|diga|me|manda|mande|mostra|mostre|inicia|inicie|"
          r"comeca|timer|silencio|abaixa|abaixe|aumenta|aumente|organiza|organize|deixa|deixe|cria|crie|le|leia|"
          r"lista|clima|tempo|resumo|bota|bote|fecha|feche")

# V9.6.2: verbos que, sem vírgula, sempre começam um passo novo ("abre o notion toca lofi")
_STRONG = (r"abre|abra|toca|toque|coloca|coloque|liga|ligue|desliga|desligue|bloqueia|bloqueie|pausa|pause|inicia|"
           r"inicie|organiza|organize|fecha|feche|mostra|mostre|fala|fale|diz|diga|abaixa|abaixe|aumenta|aumente|foco\s+de|"
           r"(?<!o\s)volume\s+(?:em|no|para|pra)")


def soft_norm(text: str) -> str:
    """Minúsculas e sem acento, mas mantendo vírgula, ponto e vírgula e dois-pontos (separam os passos)."""
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9,;:\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# ------------------------------------------------------------------ frase -> passos
def split_steps(text: str) -> list[str]:
    """ "abre o notion, toca lofi e foco de 25 minutos" -> 3 pedaços. " e " só separa antes de um verbo
    ("arroz e feijão" fica junto)."""
    text = text or ""
    parts = re.split(rf"\s*[,;]\s*|\s+e\s+depois\s+|\s+depois\s+|\s+e\s+(?=(?:{_VERBS})\b)", text)
    if not re.search(r"[,;]", text):  # a voz chega sem vírgula: separa também antes de um verbo forte
        parts = [q for part in parts for q in re.split(rf"\s+(?=(?:{_STRONG})\b)", part)]
    out = []
    for p in parts:
        p = re.sub(r"^(?:e|depois|entao)\s+", "", p.strip(" .!"))
        if p:
            out.append(p)
    return out


def step_for(piece: str) -> dict:
    """Um pedaço da frase -> passo do protocolo (as ações nativas quando der; senão, "command")."""
    p = piece.strip()
    m = re.search(r"\b(?:volume|som)\s+(?:em|no|para|pra|a|de)?\s*(\d{1,3})", p)
    if m and int(m.group(1)) <= 100:
        return {"action": "volume", "value": int(m.group(1))}
    m = re.search(r"\bfoco\s+(?:de|por)?\s*(\d{1,3})\s*min", p)
    if m and 1 <= int(m.group(1)) <= 180:
        return {"action": "focus", "value": int(m.group(1))}
    if re.search(r"\b(?:para|pare|desliga|desligue|encerra|termina)\s+(?:o\s+)?(?:modo\s+)?foco\b", p):
        return {"action": "focus_stop", "value": None}
    if re.search(r"\bsilencio(?:so)?\b", p):
        return {"action": "silent", "value": not re.search(r"\b(?:desliga|desligue|tira|sai)\b", p)}
    if re.fullmatch(r"(?:pausa|pause|para|pare)\s+(?:a\s+)?musica", p):
        return {"action": "pause_music", "value": None}
    if re.search(r"\bbloque(?:ia|ie|ar)\s+(?:o\s+)?(?:computador|pc|tela)\b", p):
        return {"action": "lock_pc", "value": None}
    if re.fullmatch(r"(?:(?:fala|fale|diz|diga|me diz|me fala)\s+)?(?:o\s+)?(?:clima|tempo)(?:\s+(?:de\s+)?agora)?", p):
        return {"action": "weather_now", "value": None}
    if re.search(r"\b(?:resumo de amanha|como (?:vai ser|e) amanha|agenda de amanha)\b", p):
        return {"action": "tomorrow", "value": None}
    if re.search(r"\blista de compras\b", p):
        return {"action": "shopping", "value": None}
    m = re.fullmatch(r"(?:fala|fale|diz|diga|dizer)\s+(?:que\s+)?(.+)", p)
    if m and not re.match(r"(?:o\s+)?(?:clima|tempo|horas?)\b", m.group(1)):
        return {"action": "say", "value": m.group(1)[:200]}
    return {"action": "command", "value": p[:200]}


def describe(step: dict) -> str:
    a, v = step.get("action"), step.get("value")
    return {
        "volume": f"volume em {v}", "focus": f"foco de {v} minutos", "focus_stop": "parar o foco",
        "silent": "modo silencioso" if v else "sair do modo silencioso", "pause_music": "pausar a música",
        "lock_pc": "bloquear o computador", "weather_now": "dizer o clima", "tomorrow": "o resumo de amanhã",
        "shopping": "ler a lista de compras", "say": f"dizer \"{v}\"", "open": f"abrir {v}",
        "playlist": "tocar a playlist", "command": str(v),
    }.get(a, str(a))


def join_pt(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " e " + items[-1]


# ------------------------------------------------------------------ dias e hora
def parse_days(text: str) -> Optional[list[int]]:
    t = text or ""
    if re.search(r"\b(?:todo dia|todos os dias|diariamente|toda noite|toda manha|toda tarde)\b", t) \
            and not re.search(r"\b(?:util|uteis)\b", t):
        return list(range(7))
    if re.search(r"\bdias? (?:util|uteis)\b|\bsegunda a sexta\b", t):
        return [0, 1, 2, 3, 4]
    if re.search(r"\bfi(?:m|ns) de semana\b", t):
        return [5, 6]
    found = sorted({d for k, d in _DAY_KEYS.items() if re.search(rf"\b{k}s?\b", t)})
    return found or None


def parse_time(text: str) -> Optional[str]:
    t = text or ""
    if re.search(r"\bmeio dia\b", t):
        return "12:00"
    if re.search(r"\bmeia noite\b", t):
        return "00:00"
    # "as 9h", "as 19 30", "as 7 e 15", "as 10h30", "as 11 da noite"
    m = re.search(r"\b(?:as|a|de)\s+(\d{1,2})(?:\s*(?:h|:|horas?)\s*(?:e\s+)?(\d{2})?|\s+(?:e\s+)?(\d{2})\b)?"
                  r"(?:\s+(?:da|de)\s+(manha|tarde|noite))?", t) \
        or re.search(r"\b(\d{1,2})\s*(?:h|:)\s*(\d{2})?()()", t)
    if not m:
        return None
    hour, minute = int(m.group(1)), int(m.group(2) or m.group(3) or 0)
    part = m.group(4) or ""
    if part in ("tarde", "noite") and hour < 12:
        hour += 12
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


def describe_schedule(sched: Optional[dict]) -> str:
    if not sched:
        return ""
    days = sorted(sched.get("days") or [])
    hhmm = sched.get("time", "")
    h, m = hhmm.split(":") if ":" in hhmm else (hhmm, "00")
    when = f"às {int(h)}h" + (m if m != "00" else "")
    if days == list(range(7)):
        return f"todo dia {when}"
    if days == [0, 1, 2, 3, 4]:
        return f"de segunda a sexta {when}"
    if days == [5, 6]:
        return f"no fim de semana {when}"
    return f"{join_pt([DAY_NAMES[d] for d in days])} {when}"


# ------------------------------------------------------------------ guardar
def _protos() -> dict:
    from modules import prefs, protocols

    user = prefs.get_all().get("protocols") or {}
    # sem nenhum salvo, valem os exemplos: ao salvar o primeiro, eles viram do usuário (não somem)
    return {k: dict(v) for k, v in (user or protocols.DEFAULT_PROTOCOLS).items()}


def _save_protos(protos: dict) -> Optional[str]:
    from modules import prefs, protocols

    err = protocols.validate(protos)
    if err:
        return err
    prefs.update({"protocols": protos})
    return None


def _find(name: str) -> Optional[tuple[str, dict]]:
    from modules import protocols

    return protocols.find(name, _protos())


def _clean_name(name: str) -> str:
    name = re.sub(r"^(?:o|a|do|da|de|meu|minha)\s+", "", (name or "").strip(" .!?"))
    return re.sub(r"^(?:rotina|modo|protocolo)\s+", "", name).strip()


# ------------------------------------------------------------------ voz: criar
_CREATE = re.compile(
    r"^(?:(?:ei|ok)\s+)?(?:jarvis\s+)?(?:cria|crie|criar|monta|monte|faz|faca|adiciona|adicione)\s+"
    r"(?:uma\s+|um\s+|a\s+|o\s+)?(?:nova\s+|novo\s+)?(?:rotina|protocolo|modo)\s+"
    r"(?:chamad[ao]\s+|com\s+o\s+nome\s+(?:de\s+)?)?(?P<resto>.+)$")


def _parse_create(norm: str, original: str = "") -> Optional[dict]:
    text = soft_norm(original) if original else (norm or "")
    text = re.sub(r"^((?:(?:ei|ok)\s+)?jarvis)\s*[,:;]\s*", r"\1 ", text)  # "Jarvis, cria..."
    m = _CREATE.match(text.strip(" .!?"))
    if not m or re.search(r"\bacab(?:ei|amos)\s+de\s+fazer\b", text):  # V9.6.3: skills/rotinas_sugeridas.py cuida
        return None
    rest = m.group("resto").strip()
    sep = re.search(r"\s*:\s*|\s+(?:que|pra|para|com|onde)\s+(?:ele\s+|voce\s+|o jarvis\s+)?", rest)
    if sep and sep.start() > 0:
        name, steps = rest[:sep.start()], rest[sep.end():]
    else:  # "cria a rotina estudo abre o notion": o nome é a 1ª palavra
        name, _, steps = rest.partition(" ")
    name = _clean_name(name)
    if not name or not steps.strip() or len(name) > 40:
        return None
    return {"nome": name, "passos": steps.strip()}


@skill(
    name="criar_rotina",
    title="criar uma rotina",
    description=("Cria (ou refaz) uma rotina com vários passos ditos numa frase: 'cria uma rotina estudo: abre o "
                 "Notion, toca lofi no YouTube e foco de 25 minutos'. Depois o usuário diz 'modo estudo'."),
    permission=Permission.ACTION,
    timeout=8,
    parse=_parse_create,
    params={"type": "object",
            "properties": {"nome": {"type": "string", "description": "Nome curto da rotina (estudo, trabalho)."},
                           "passos": {"type": "string", "description": "Os passos, separados por vírgula."}},
            "required": ["nome", "passos"]},
    examples=["cria uma rotina estudo: abre o Notion, toca lofi no YouTube e foco de 25 minutos"],
)
def criar_rotina(ctx: SkillContext, nome: str, passos: str) -> SkillResult:
    from modules import protocols

    pieces = split_steps(soft_norm(passos))
    steps = [step_for(p) for p in pieces][:protocols.MAX_STEPS]
    if not steps:
        return SkillResult(ok=False, speech="Quais passos a rotina deve ter, senhor?")
    protos = _protos()
    key = protocols.slug(nome)
    old = _find(nome)
    if old:
        key = old[0]
    elif len(protos) >= protocols.MAX_PROTOCOLS:
        return SkillResult(ok=False, speech=f"Já tenho {protocols.MAX_PROTOCOLS} rotinas, senhor. Apague uma antes.")
    label = (old[1].get("label") if old else "") or nome.strip().capitalize()
    # V9.6.3: a primeira execução mostra a prévia (modules/rotina_previa.py)
    entry = {**(old[1] if old else {}), "label": label, "steps": steps, "previa": True}
    protos[key] = entry
    try:
        err = _save_protos(protos)
    except Exception:  # noqa: BLE001
        log.exception("Não consegui salvar a rotina %s", nome)
        return SkillResult(ok=False, speech="Não consegui guardar a rotina agora, senhor. O detalhe ficou no log.")
    if err:
        return SkillResult(ok=False, speech=f"Não guardei a rotina, senhor: {err}")
    what = join_pt([describe(s) for s in steps])
    verb = "refeita" if old else "criada"
    return SkillResult(
        speech=f"Rotina {label} {verb}: {what}. Para usar, diga modo {label.lower()}. Na primeira vez, mostro a prévia antes.",
        cards=[_card(label, entry)])


def _card(label: str, proto: dict) -> dict:
    rows = [{"label": f"{i}.", "value": describe(s)} for i, s in enumerate(proto.get("steps", []), 1)]
    if proto.get("schedule"):
        rows.append({"label": "⏰", "value": describe_schedule(proto["schedule"])})
    if proto.get("when"):
        rows.append({"label": "⚡", "value": describe_when(proto["when"])})
    return {"type": "skill", "data": {"tag": "ROTINA", "source": label, "rows": rows}}


# ------------------------------------------------------------------ voz: ver e listar
@skill(
    name="ver_rotina",
    title="ver uma rotina",
    description="Diz o que uma rotina faz (os passos e o horário, se tiver).",
    permission=Permission.READ,
    timeout=5,
    triggers=[r"^(?:jarvis\s+)?(?:o que (?:faz a|tem na)|como e a|quais (?:sao )?os passos d[ao]|me (?:fala|diz|mostra) a)\s+"
              r"(?:rotina|protocolo|modo)\s+(?P<nome>.+?)\??$"],
    params={"type": "object", "properties": {"nome": {"type": "string"}}, "required": ["nome"]},
    examples=["o que faz a rotina estudo?"],
)
def ver_rotina(ctx: SkillContext, nome: str) -> SkillResult:
    hit = _find(_clean_name(nome))
    if not hit:
        return SkillResult(ok=False, speech=f"Não tenho uma rotina {nome}, senhor.")
    key, proto = hit
    label = proto.get("label", key)
    when = describe_schedule(proto.get("schedule"))
    speech = f"A rotina {label} faz: {join_pt([describe(s) for s in proto['steps']])}."
    if when:
        speech += f" Roda sozinha {when}."
    if proto.get("when"):
        speech += f" Roda sozinha {describe_when(proto['when'])}."
    return SkillResult(speech=speech, cards=[_card(label, proto)])


@skill(
    name="listar_rotinas",
    title="listar as rotinas",
    description="Lista as rotinas (protocolos) que o usuário tem, com o horário das automáticas.",
    permission=Permission.READ,
    timeout=5,
    triggers=[r"^(?:jarvis\s+)?(?:quais|que)\s+(?:sao\s+)?(?:as\s+)?(?:minhas\s+)?rotinas(?:\s+(?:eu tenho|tenho|existem))?\??$",
              r"^(?:jarvis\s+)?(?:lista|mostra|mostre)\s+(?:as\s+)?(?:minhas\s+)?rotinas$"],
    params={"type": "object", "properties": {}},
    examples=["quais são minhas rotinas?"],
)
def listar_rotinas(ctx: SkillContext) -> SkillResult:
    protos = _protos()
    names = []
    rows = []
    for key, p in protos.items():
        label = p.get("label", key)
        when = describe_schedule(p.get("schedule")) or describe_when(p.get("when"))
        names.append(f"{label} ({when})" if when else label)
        rows.append({"label": label, "value": when or f"{len(p.get('steps', []))} passos"})
    return SkillResult(speech=f"Suas rotinas: {join_pt(names)}. Diga modo e o nome para usar.",
                       cards=[{"type": "skill", "data": {"tag": "ROTINAS", "source": f"{len(rows)} rotinas", "rows": rows}}])


# ------------------------------------------------------------------ voz: apagar
def _confirm_delete(args: dict) -> str:
    return f"Apago a rotina {args.get('nome', '')}, senhor? Diga sim para confirmar."


@skill(
    name="apagar_rotina",
    title="apagar uma rotina",
    description="Apaga uma rotina (protocolo). Pergunta antes.",
    permission=Permission.CRITICAL,
    timeout=5,
    confirm_text=_confirm_delete,
    triggers=[r"^(?:jarvis\s+)?(?:apaga|apague|apagar|exclui|exclua|remove|remova|deleta)\s+(?:a\s+|o\s+)?"
              r"(?:rotina|protocolo|modo)\s+(?P<nome>.+)$"],
    params={"type": "object", "properties": {"nome": {"type": "string"}}, "required": ["nome"]},
    examples=["apaga a rotina estudo"],
)
def apagar_rotina(ctx: SkillContext, nome: str) -> SkillResult:
    hit = _find(_clean_name(nome))
    if not hit:
        return SkillResult(ok=False, speech=f"Não tenho uma rotina {nome}, senhor.")
    key, proto = hit
    protos = _protos()
    protos.pop(key, None)
    if not protos:
        return SkillResult(ok=False, speech="Essa é a última rotina, senhor. Mantenho pelo menos uma.")
    err = _save_protos(protos)
    if err:
        return SkillResult(ok=False, speech=f"Não consegui apagar, senhor: {err}")
    return SkillResult(speech=f"Rotina {proto.get('label', key)} apagada, senhor.")


def _deixar_sozinha(key: str, entry: dict, muda: dict, feito: str) -> SkillResult:
    """Dá horário ou gatilho a uma rotina. Sem um "sim" para estes passos, mostra a prévia e só grava depois dele.

    Revisão do PR #199: antes, a rotina nova era aprovada aqui mesmo, e os passos eram ditos depois de agendar."""
    from modules import rotina_previa

    label = entry.get("label", key)
    novo = {**entry, **muda}
    if not rotina_previa.pode_sozinha(entry):
        quando = " e ".join(x for x in (describe_schedule(novo.get("schedule")), describe_when(novo.get("when"))) if x)
        token = rotina_previa.criar("agendar", label, entry["steps"], key=key, aprova=rotina_previa.marca(entry["steps"]),
                                    muda=muda, quando=quando, feito=feito)
        fala, cards = rotina_previa.oferecer(token)
        vai = bool(rotina_previa.passos(rotina_previa.pegar(token) or {"itens": []}))
        return SkillResult(ok=vai, speech=fala, cards=cards, pending=vai)
    protos = _protos()
    protos[key] = novo
    err = _save_protos(protos)
    if err:
        return SkillResult(ok=False, speech=f"Não consegui, senhor: {err}")
    return SkillResult(speech=feito, cards=[_card(label, novo)])


# ------------------------------------------------------------------ voz: horário
_SCHED = re.compile(
    r"^(?:jarvis\s+)?(?:(?:roda|rode|rodar|ativa|ative|liga|ligue|executa|execute|faz|faca|agenda|agende|programa|programe)\s+)"
    r"(?:a\s+|o\s+)?(?:rotina|protocolo|modo)\s+(?P<nome>.+?)\s+(?:sozinh[ao]\s+)?(?P<quando>(?:todo|toda|todos|todas|"
    r"de segunda|nos?\s+dias?|no fim|nos fins|aos|segunda|terca|quarta|quinta|sexta|sabado|domingo|diariamente).+)$")
_UNSCHED = re.compile(r"^(?:jarvis\s+)?(?:tira|tire|remove|remova|cancela|cancele|desliga|desligue)\s+(?:o\s+)?"
                      r"(?:horario|agendamento|automatico)\s+d[ao]\s+(?:rotina|protocolo|modo)\s+(?P<nome>.+)$")


def _parse_sched(norm: str, _o: str = "") -> Optional[dict]:
    text = (norm or "").strip(" .!?")
    m = _UNSCHED.match(text)
    if m:
        return {"nome": _clean_name(m.group("nome")), "tirar": True}
    m = _SCHED.match(text)
    if not m:
        return None
    days, hhmm = parse_days(m.group("quando")), parse_time(m.group("quando"))
    if days is None or hhmm is None:
        return None
    return {"nome": _clean_name(m.group("nome")), "dias": days, "hora": hhmm}


@skill(
    name="agendar_rotina",
    title="agendar uma rotina",
    description=("Faz uma rotina rodar sozinha em dias e hora fixos ('roda o modo trabalho todo dia útil às 9h'), "
                 "ou tira o horário (tirar=true). dias: 0 = segunda a 6 = domingo; hora: HH:MM."),
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_sched,
    params={"type": "object",
            "properties": {"nome": {"type": "string"},
                           "dias": {"type": "array", "items": {"type": "integer", "minimum": 0, "maximum": 6}},
                           "hora": {"type": "string", "description": "HH:MM"},
                           "tirar": {"type": "boolean"}},
            "required": ["nome"]},
    examples=["roda o modo trabalho todo dia útil às 9h", "tira o horário da rotina trabalho"],
)
def agendar_rotina(ctx: SkillContext, nome: str, dias: Optional[list] = None, hora: str = "",
                   tirar: bool = False) -> SkillResult:
    hit = _find(nome)
    if not hit:
        return SkillResult(ok=False, speech=f"Não tenho uma rotina {nome}, senhor. Crie antes: cria uma rotina {nome} e os passos.")
    key, proto = hit
    label = proto.get("label", key)
    protos = _protos()
    entry = dict(protos[key])
    if tirar:
        entry.pop("schedule", None)
        protos[key] = entry
        err = _save_protos(protos)
        return SkillResult(ok=not err, speech=f"Não consegui, senhor: {err}" if err
                           else f"Certo, senhor. A rotina {label} não roda mais sozinha.")
    if not dias or not hora:
        return SkillResult(ok=False, speech="Em que dias e a que horas, senhor?")
    schedule = {"days": sorted(set(int(d) for d in dias)), "time": hora}
    return _deixar_sozinha(key, entry, {"schedule": schedule},
                           f"Combinado, senhor. A rotina {label} vai rodar sozinha {describe_schedule(schedule)}.")


@skill(
    name="autorizar_rotina",
    title="autorizar uma rotina a rodar sozinha",
    description="Mostra a prévia de uma rotina com horário ou gatilho e, com o sim, deixa ela rodar sozinha.",
    permission=Permission.ACTION,
    timeout=5,
    llm=False,
    triggers=[r"^(?:jarvis[\s,]+)?(?:autoriza|autorize|aprova|aprove)\s+(?:a\s+|o\s+)?(?:rotina|protocolo|modo)\s+(?P<nome>.+)$"],
    params={"type": "object", "properties": {"nome": {"type": "string"}}, "required": ["nome"]},
    examples=["autoriza a rotina trabalho"],
)
def autorizar_rotina(ctx: SkillContext, nome: str) -> SkillResult:
    from modules import rotina_previa

    hit = _find(_clean_name(nome))
    if not hit:
        return SkillResult(ok=False, speech=f"Não tenho uma rotina {nome}, senhor.")
    key, entry = hit
    label = entry.get("label", key)
    if not entry.get("schedule") and not entry.get("when"):
        return SkillResult(ok=False, speech=f"A rotina {label} não tem horário nem gatilho, senhor; ela só roda quando o senhor pede.")
    if rotina_previa.pode_sozinha(entry):
        return SkillResult(speech=f"A rotina {label} já está autorizada, senhor.")
    return _deixar_sozinha(key, dict(entry), {}, f"Autorizada, senhor. A rotina {label} volta a rodar sozinha.")


@skill(
    name="rotina_agendar_previa",
    title="deixar a rotina rodar sozinha",
    description="Grava o horário ou o gatilho da rotina cuja prévia foi aprovada.",
    permission=Permission.ACTION,
    timeout=5,
    llm=False,
    params={"type": "object", "required": ["previa"], "properties": {"previa": {"type": "string"}}},
)
def rotina_agendar_previa(ctx: SkillContext, previa: str) -> SkillResult:
    from modules import rotina_previa

    p = rotina_previa.usar(previa)
    if not p:
        return SkillResult(ok=False, speech="Essa prévia já passou, senhor. Peça o horário de novo.")
    protos = _protos()
    atual = protos.get(p["key"])
    if not atual or rotina_previa.marca(atual["steps"]) != p["aprova"]:
        return SkillResult(ok=False, speech=f"A rotina {p['label']} mudou depois da prévia, senhor, então não gravei. Peça de novo.")
    novo = {**rotina_previa.aprovar({**atual, **p["muda"]}), "sozinha": p["aprova"]}
    protos[p["key"]] = novo
    err = _save_protos(protos)
    if err:
        return SkillResult(ok=False, speech=f"Não consegui, senhor: {err}")
    return SkillResult(speech=p["feito"], cards=[_card(p["label"], novo)])


# ------------------------------------------------------------------ serviço: rodar no horário
def _load_runs() -> dict:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.exception("Não consegui ler %s", _PATH)
        return {}
    return data if isinstance(data, dict) else {}


def due(protos: dict, now: datetime, runs: dict) -> list[str]:
    """Rotinas agendadas para este minuto que ainda não rodaram hoje (até 2 min de atraso vale: o PC pode ter
    estado ocupado na virada do minuto)."""
    today = now.strftime("%Y-%m-%d")
    out = []
    for key, p in protos.items():
        sched = p.get("schedule")
        if not isinstance(sched, dict) or now.weekday() not in (sched.get("days") or []):
            continue
        try:
            h, m = (int(x) for x in str(sched.get("time", "")).split(":"))
        except ValueError:
            continue
        late = (now.hour * 60 + now.minute) - (h * 60 + m)
        if 0 <= late <= 2 and runs.get(key) != today:
            out.append(key)
    return out


async def check_once(now: Optional[datetime] = None) -> list[str]:
    now = now or datetime.now()
    protos = await asyncio.to_thread(_protos)
    runs = await asyncio.to_thread(_load_runs)
    ran = []
    for key in due(protos, now, runs):
        runs[key] = now.strftime("%Y-%m-%d")
        await asyncio.to_thread(safe_io.write_json, _PATH, runs)  # antes de rodar: nunca roda duas vezes
        await _run_and_tell(key, protos[key].get("label", key), "no horário")
        ran.append(key)
    return ran


async def _run_and_tell(key: str, label: str, reason: str) -> None:
    from core import runtime

    with runtime.turno_proprio():  # V9.6.3 (mobile)
        await _rodar_e_contar(key, label, reason)


async def _rodar_e_contar(key: str, label: str, reason: str) -> None:
    """Roda a rotina sozinha e conta (tela; voz fora do modo silencioso). O protocols.run já registra no histórico."""
    from core import runtime, speech, watchers
    from modules import acoes, prefs, protocols, rotina_previa

    proto = (await asyncio.to_thread(_protos)).get(key) or {}
    if not rotina_previa.pode_sozinha(proto):  # V9.6.3: refeita, ou com passo que sai do PC, sem o "sim" para isso
        await watchers.deliver_alert("sugestao", f"Senhor, a rotina {label} ainda não tem o seu sim para rodar sozinha, então não "
                                     f"rodei. Diga: autoriza a rotina {label.lower()}.", celular=None)
        return
    with acoes.motivo(f"rotina {label}, {reason}"):
        result = await protocols.run(key, record=False)
    log.info("Rotina %s rodou sozinha (%s): %s", label, reason, result.get("problems") or "ok")
    reply = f"Rotina {label}, {reason}. {result['reply']}"
    await runtime.manager.broadcast({"type": "response", "text": reply, "cards": [], "local": True})
    if not prefs.is_silent_mode():
        runtime.track(speech.speak(reply))


@service("rotinas_agendadas")
async def rotinas_loop() -> None:
    while True:
        await asyncio.sleep(INTERVAL_S)
        try:
            await check_once()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Erro no laço das rotinas agendadas")


# ------------------------------------------------------------------ V9.6.2: gatilhos de contexto
# "roda o modo trabalho quando eu abrir o VS Code", "...quando eu conectar o fone", "...quando começar uma reunião"
APP_ALIASES = {
    "vs code": "code", "vscode": "code", "visual studio code": "code", "visual studio": "devenv", "obs": "obs64",
    "obs studio": "obs64", "word": "winword", "excel": "excel", "powerpoint": "powerpnt", "chrome": "chrome",
    "google chrome": "chrome", "edge": "msedge", "navegador": "chrome", "spotify": "spotify", "discord": "discord",
    "steam": "steam", "notion": "notion", "teams": "ms-teams", "zoom": "zoom", "whatsapp": "whatsapp",
    "photoshop": "photoshop", "figma": "figma", "slack": "slack", "outlook": "olk", "telegram": "telegram",
}
COOLDOWN_S = 1800  # a mesma rotina não roda de novo pelo contexto em menos de 30 min
CTX_INTERVAL_S = 5


def app_matches(spoken: str, exe: str) -> bool:
    exe = (exe or "").lower().removesuffix(".exe")
    if not exe:
        return False
    spoken = soft_norm(spoken)
    target = APP_ALIASES.get(spoken, spoken.replace(" ", ""))
    return exe == target or exe.startswith(target) or (len(target) >= 4 and target in exe)


_MEETING_WORDS = re.compile(r"\b(?:reuni\w*|meet\w*|call|daily|sync|1\s*:\s*1|alinhamento|entrevista)\b")


def is_meeting(ev: dict) -> bool:
    """Reunião = compromisso com link de chamada (Meet, Zoom, Teams...) ou com nome de reunião ("Daily do time")."""
    from skills.context_autopilot import meeting_link

    return bool(meeting_link(ev)) or bool(_MEETING_WORDS.search(soft_norm(ev.get("title") or "")))


def describe_when(when: Optional[dict]) -> str:
    if not when:
        return ""
    if "app" in when:
        return f"quando o senhor abrir o {when['app']}"
    if "fone" in when:
        return "quando o fone conectar"
    kw = when.get("agenda") or ""
    return f"quando começar um compromisso com \"{kw}\" no nome" if kw and kw != "reuniao" else (
        "quando começar uma reunião" if kw else "quando começar um compromisso")


_WHEN = re.compile(
    r"^(?:jarvis\s+)?(?:roda|rode|rodar|ativa|ative|liga|ligue|executa|execute|faz|faca|inicia|inicie)\s+"
    r"(?:a\s+|o\s+)?(?:rotina|protocolo|modo)\s+(?P<nome>.+?)\s+(?:sozinh[ao]\s+)?"
    r"(?:quando|sempre que|toda vez que|assim que)\s+(?P<cond>.+)$")
_UNWHEN = re.compile(r"^(?:jarvis\s+)?(?:tira|tire|remove|remova|cancela|cancele|desliga|desligue)\s+(?:o\s+)?"
                     r"gatilho\s+d[ao]\s+(?:rotina|protocolo|modo)\s+(?P<nome>.+)$")
_FONE = re.compile(r"\b(?:conectar|conecto|ligar|ligo|colocar|coloco|por|ponho|botar|plugar)\s+(?:o\s+|os\s+|meu\s+|meus\s+)?"
                   r"(?:fone|fones|headset|airpods)\b")
_APP = re.compile(r"^(?:eu\s+)?(?:abrir|abro|abri|entrar\s+n[oa]|entro\s+n[oa]|iniciar|inicio|ligar|ligo)\s+(?:o\s+|a\s+)?(?P<app>.+)$")
_AGENDA = re.compile(r"\b(?:comecar|comeca|iniciar|inicia|tiver|chegar)\s+(?:a\s+hora\s+d[ae]\s+)?(?:uma\s+|um\s+|a\s+|o\s+|minha\s+|meu\s+)?"
                     r"(?P<what>reuniao|reunioes|compromisso|evento|call)"
                     r"(?:\s+(?:com|que\s+tenha|que\s+tem)\s+(?P<kw>.+?)\s+no\s+(?:nome|titulo))?$")


def _parse_when(norm: str, _o: str = "") -> Optional[dict]:
    text = (norm or "").strip(" .!?")
    m = _UNWHEN.match(text)
    if m:
        return {"nome": _clean_name(m.group("nome")), "tirar": True}
    m = _WHEN.match(text)
    if not m:
        return None
    name, cond = _clean_name(m.group("nome")), m.group("cond").strip()
    if _FONE.search(cond):
        return {"nome": name, "tipo": "fone"}
    a = _AGENDA.search(cond)
    if a:
        kw = (a.group("kw") or "").strip()
        return {"nome": name, "tipo": "agenda", "valor": kw or ("reuniao" if a.group("what") in ("reuniao", "reunioes", "call") else "")}
    a = _APP.match(cond)
    if a and 2 <= len(a.group("app")) <= 40:
        return {"nome": name, "tipo": "app", "valor": a.group("app").strip()}
    return None


@skill(
    name="gatilho_rotina",
    title="ligar uma rotina a um contexto",
    description=("Faz uma rotina rodar sozinha quando algo acontece: tipo=app (abriu um programa, valor = nome), "
                 "tipo=fone (o fone conectou) ou tipo=agenda (começou um compromisso; valor = palavra do título, "
                 "'reuniao' ou vazio para qualquer um). tirar=true remove o gatilho."),
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_when,
    params={"type": "object",
            "properties": {"nome": {"type": "string"},
                           "tipo": {"type": "string", "enum": ["app", "fone", "agenda"]},
                           "valor": {"type": "string"},
                           "tirar": {"type": "boolean"}},
            "required": ["nome"]},
    examples=["roda o modo trabalho quando eu abrir o VS Code", "roda a rotina foco quando eu conectar o fone",
              "roda o modo reunião quando começar uma reunião", "tira o gatilho da rotina trabalho"],
)
def gatilho_rotina(ctx: SkillContext, nome: str, tipo: str = "", valor: str = "", tirar: bool = False) -> SkillResult:
    hit = _find(nome)
    if not hit:
        return SkillResult(ok=False, speech=f"Não tenho uma rotina {nome}, senhor. Crie antes: cria uma rotina {nome} e os passos.")
    key, proto = hit
    label = proto.get("label", key)
    protos = _protos()
    entry = dict(protos[key])
    if tirar:
        entry.pop("when", None)
        protos[key] = entry
        err = _save_protos(protos)
        return SkillResult(ok=not err, speech=f"Não consegui, senhor: {err}" if err
                           else f"Certo, senhor. A rotina {label} não depende mais de contexto.")
    if tipo == "fone":
        when: dict = {"fone": True}
    elif tipo == "agenda":
        when = {"agenda": soft_norm(valor or "")}
    elif tipo == "app" and valor.strip():
        when = {"app": soft_norm(valor)}
    else:
        return SkillResult(ok=False, speech="Quando ela deve rodar, senhor? Ao abrir um programa, ao conectar o fone ou no começo de uma reunião.")
    return _deixar_sozinha(key, entry, {"when": when}, f"Combinado, senhor. A rotina {label} vai rodar sozinha {describe_when(when)}.")


_ctx: dict = {"exe": "", "fone": None, "fired": {}, "events": set()}


def reset_context_for_tests() -> None:
    _ctx.update(exe="", fone=None, fired={}, events=set())


def context_due(protos: dict, exe: str, fone: Optional[bool], events: list[dict], now_ts: float) -> list[tuple[str, str]]:
    """Rotinas cujo contexto acabou de acontecer: [(chave, motivo)]. Atualiza o estado (programa e fone anteriores,
    eventos já vistos, espera de 30 min)."""
    out: list[tuple[str, str]] = []
    prev_exe, prev_fone = _ctx["exe"], _ctx["fone"]
    for key, p in protos.items():
        when = p.get("when")
        last = _ctx["fired"].get(key)
        if not isinstance(when, dict) or (last is not None and now_ts - last < COOLDOWN_S):
            continue
        reason = ""
        if "app" in when and app_matches(when["app"], exe) and not app_matches(when["app"], prev_exe):
            reason = f"porque o senhor abriu o {when['app']}"
        elif "fone" in when and fone is True and prev_fone is False:
            reason = "porque o fone conectou"
        elif "agenda" in when:
            kw = soft_norm(str(when.get("agenda") or ""))
            for e in events:
                eid = f"{key}|{e.get('title')}|{e.get('start')}"
                title = soft_norm(e.get("title") or "")
                if eid in _ctx["events"] or (kw == "reuniao" and not is_meeting(e)) or (kw and kw != "reuniao" and kw not in title):
                    continue
                _ctx["events"].add(eid)
                reason = f"porque começou {e.get('title') or 'um compromisso'}"
                break
        if reason:
            _ctx["fired"][key] = now_ts
            out.append((key, reason))
    _ctx["exe"] = exe
    if fone is not None:
        _ctx["fone"] = fone
    return out


def _events_starting(now: datetime) -> list[dict]:
    """Compromissos que começam agora (até 1 min antes ou depois)."""
    from modules import calendar_hub

    if not calendar_hub.connected():
        return []
    out = []
    for e in calendar_hub.upcoming_events(days=1, limit=10):
        try:
            start = datetime.fromisoformat((e.get("start") or "")[:19])
        except ValueError:
            continue  # dia todo
        if abs((start - now).total_seconds()) <= 60:
            out.append(e)
    return out


def _read_context(need_fone: bool, need_agenda: bool) -> tuple[str, Optional[bool], list[dict]]:
    from modules import palavra_jarvis
    from skills.tempo_de_tela import foreground_exe

    exe = foreground_exe()
    fone = palavra_jarvis.is_headphones(palavra_jarvis.current_output_name()) if need_fone else None
    events: list[dict] = []
    if need_agenda:
        try:
            events = _events_starting(datetime.now())
        except Exception:  # noqa: BLE001 - agenda fora do ar não derruba o laço
            log.warning("Agenda indisponível para as rotinas por contexto", exc_info=True)
    return exe, fone, events


@service("rotinas_contexto")
async def rotinas_contexto_loop() -> None:
    from modules import access

    tick = 0
    while True:
        await asyncio.sleep(CTX_INTERVAL_S)
        tick += 1
        try:
            protos = await asyncio.to_thread(_protos)
            whens = [p.get("when") for p in protos.values() if isinstance(p.get("when"), dict)]
            if not whens:
                continue
            need_fone = any("fone" in w for w in whens) and tick % 2 == 0
            need_agenda = any("agenda" in w for w in whens) and tick % 6 == 0
            exe, fone, events = await asyncio.to_thread(_read_context, need_fone, need_agenda)
            fired = context_due(protos, exe, fone, events, time.time())
            if access.is_restricted():
                continue  # central bloqueada: rotina não roda sozinha
            for key, reason in fired:
                await _run_and_tell(key, protos[key].get("label", key), reason)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Erro no laço das rotinas por contexto")
