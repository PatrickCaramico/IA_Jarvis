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
    if not m:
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
    entry = {**(old[1] if old else {}), "label": label, "steps": steps}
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
        speech=f"Rotina {label} {verb}: {what}. Para usar, diga modo {label.lower()}.",
        cards=[_card(label, entry)])


def _card(label: str, proto: dict) -> dict:
    rows = [{"label": f"{i}.", "value": describe(s)} for i, s in enumerate(proto.get("steps", []), 1)]
    if proto.get("schedule"):
        rows.append({"label": "⏰", "value": describe_schedule(proto["schedule"])})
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
        when = describe_schedule(p.get("schedule"))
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
    entry["schedule"] = {"days": sorted(set(int(d) for d in dias)), "time": hora}
    protos[key] = entry
    err = _save_protos(protos)
    if err:
        return SkillResult(ok=False, speech=f"Não consegui agendar, senhor: {err}")
    return SkillResult(speech=f"Combinado, senhor. A rotina {label} vai rodar sozinha {describe_schedule(entry['schedule'])}.",
                       cards=[_card(label, entry)])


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
    from core import runtime, speech
    from modules import event_log, prefs, protocols

    now = now or datetime.now()
    protos = await asyncio.to_thread(_protos)
    runs = await asyncio.to_thread(_load_runs)
    ran = []
    for key in due(protos, now, runs):
        runs[key] = now.strftime("%Y-%m-%d")
        await asyncio.to_thread(safe_io.write_json, _PATH, runs)  # antes de rodar: nunca roda duas vezes
        result = await protocols.run(key, record=False)
        label = protos[key].get("label", key)
        log.info("Rotina agendada %s rodou: %s", label, result.get("problems") or "ok")
        event_log.add("protocol", f"Rotina {label} (horário)", "; ".join(result.get("problems") or []) or "ok")
        reply = f"Rotina {label}, no horário. {result['reply']}"
        await runtime.manager.broadcast({"type": "response", "text": reply, "cards": [], "local": True})
        if not prefs.is_silent_mode():
            runtime.track(speech.speak(reply))
        ran.append(key)
    return ran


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


