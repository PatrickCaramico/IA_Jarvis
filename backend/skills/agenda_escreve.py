"""V9.6.2: agenda que escreve. Antes, o JARVIS só LIA a agenda (briefing, piloto automático, "qual minha próxima
reunião"); para marcar um compromisso era preciso abrir o Google Agenda e digitar.

"Marca dentista quinta às 15h", "agenda reunião com o João amanhã às 10 por 2 horas", "coloca na agenda almoço com a
Ana dia 20 ao meio-dia", "marca consulta 15/12 às 9 e meia", "marca viagem sábado o dia todo".

Sempre pergunta antes ("Marco Dentista quinta, 10/12, às 15:00? Diga sim."). Depois do sim:
- com o Google conectado pela API e a permissão de eventos: grava direto e avisa se bate com outro compromisso;
- sem isso (o caso do iCal, que só lê): abre o Google Agenda com o evento já preenchido; o senhor só clica em Salvar.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Optional
from urllib.parse import urlencode

from core.skills import Permission, SkillContext, SkillResult, skill

log = logging.getLogger("jarvis.agenda_escreve")

TZ = "America/Sao_Paulo"
DEFAULT_MIN = 60
_WEEK = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
_MONTHS = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7, "agosto": 8,
           "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}

_VERB = re.compile(
    r"^(?:(?:ei|ok)\s+)?(?:jarvis\s+)?(?:marca|marque|agenda|agende|(?:anota|coloca|poe|bota|adiciona|poe)\s+na\s+(?:minha\s+)?agenda|"
    r"cria\s+(?:um\s+)?(?:evento|compromisso)|marca\s+na\s+(?:minha\s+)?agenda)\s+(?:um\s+|uma\s+|o\s+|a\s+)?(?P<resto>.+)$")
_NOT_EVENT = re.compile(r"\b(?:lembrete|alarme|despertador|timer|rotina|modo|protocolo|tarefa|ideia)\b")
_DURATION = re.compile(r"\b(?:por|durante|de)\s+(\d{1,2}|uma|um|meia|duas)\s*(?:e\s+meia\s+)?(horas?|h|minutos?|min)\b(\s+e\s+meia)?")
_ALL_DAY = re.compile(r"\b(?:o\s+)?dia\s+(?:todo|inteiro)\b")


def _plain(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9/:\s]", " ", t)).strip()


def _explicit_date(text: str, today: date) -> tuple[Optional[date], str]:
    """"15/12", "15/12/2027", "15 de dezembro": a data e o texto sem ela (o when.py não lê barra)."""
    m = re.search(r"\b(?:dia\s+)?(\d{1,2})\s*/\s*(\d{1,2})(?:\s*/\s*(\d{2,4}))?\b", text) or \
        re.search(r"\b(?:dia\s+)?(\d{1,2})\s+de\s+(" + "|".join(_MONTHS) + r")(?:\s+de\s+(\d{4}))?\b", text)
    if not m:
        return None, text
    day = int(m.group(1))
    month = int(m.group(2)) if m.group(2).isdigit() else _MONTHS[m.group(2)]
    year = int(m.group(3)) if m.group(3) else today.year
    if year < 100:
        year += 2000
    try:
        found = date(year, month, day)
    except ValueError:
        return None, text
    if not m.group(3) and found < today:
        found = date(year + 1, month, day)
    return found, (text[:m.start()] + " " + text[m.end():]).strip()


def _title_from_original(rest_norm: str, original: str) -> str:
    """O título com os acentos da frase original ("reuniao com o joao" -> "Reunião com o João")."""
    words = rest_norm.split()
    if not words:
        return ""
    orig = re.findall(r"[\wÀ-ÿ'-]+", original or "")
    plain = [_plain(w) for w in orig]
    for i in range(len(plain) - len(words) + 1):
        if plain[i:i + len(words)] == words:
            title = " ".join(orig[i:i + len(words)])
            break
    else:
        title = rest_norm
    return title[:1].upper() + title[1:]


def parse(norm: str, original: str = "", now: Optional[datetime] = None) -> Optional[dict]:
    from modules import when

    now = now or datetime.now()
    text = _plain(original) if original else (norm or "")
    m = _VERB.match(text.strip(" .!?"))
    if not m or _NOT_EVENT.search(m.group("resto")):
        return None
    rest = m.group("resto")
    minutes = DEFAULT_MIN
    d = _DURATION.search(rest)
    if d:
        n = {"uma": 1, "um": 1, "duas": 2, "meia": 0.5}.get(d.group(1)) or int(d.group(1))
        minutes = int(n * 60 + (30 if d.group(3) else 0)) if d.group(2).startswith("h") else int(n)
        rest = (rest[:d.start()] + " " + rest[d.end():]).strip()
    all_day = bool(_ALL_DAY.search(rest))
    rest = _ALL_DAY.sub(" ", rest)
    day, rest = _explicit_date(rest, now.date())
    # com a data dita, o horário conta a partir do começo daquele dia ("15/12 às 9 e meia" = 9:30, não 21:30)
    w = when.parse(rest, now=datetime.combine(day, datetime.min.time()) if day else now)
    if all_day and w.at is None and not day:  # "sábado o dia todo": o when.py só acha o dia com um horário
        w = when.parse(rest + " as 12h", now=now)
    title_norm = re.sub(r"^(?:de|do|da|o|a|um|uma|para|pra)\s+", "", w.rest.strip()).strip()
    title_norm = re.sub(r"\s+(?:as|a|no|na|em|de|dia|para|pra)$", "", title_norm).strip()
    if not title_norm or len(title_norm) < 2 or w.days and len(w.days) > 1:
        return None
    if w.at is not None and not all_day:
        start = datetime.combine(day, w.at.time()) if day else w.at
    elif day or all_day or w.at is not None:
        base = day or (w.at.date() if w.at else None)
        if base is None:
            return None
        start, all_day = datetime.combine(base, datetime.min.time()), True
    else:
        return None
    return {"titulo": _title_from_original(title_norm, original)[:120], "inicio": start.strftime("%Y-%m-%dT%H:%M"),
            "minutos": max(5, min(minutes, 24 * 60)), "dia_todo": all_day}


def _start(args: dict) -> datetime:
    return datetime.strptime(args["inicio"], "%Y-%m-%dT%H:%M")


def describe(args: dict, now: Optional[datetime] = None) -> str:
    now = now or datetime.now()
    start = _start(args)
    days = (start.date() - now.date()).days
    day = "hoje" if days == 0 else "amanhã" if days == 1 else f"{_WEEK[start.weekday()]}, {start:%d/%m}"
    if args.get("dia_todo"):
        return f"{day}, o dia todo"
    text = f"{day}, às {start:%H:%M}"
    mins = int(args.get("minutos") or DEFAULT_MIN)
    if mins != DEFAULT_MIN:
        text += f", por {mins // 60} hora{'s' if mins >= 120 else ''}" + (" e meia" if mins % 60 == 30 else "") \
            if mins >= 60 else f", por {mins} minutos"
    return text


def _confirm(args: dict) -> str:
    try:
        return f"Marco {args.get('titulo')} {describe(args)}, senhor? Diga sim para confirmar."
    except (KeyError, ValueError):
        return "Marco esse compromisso na agenda, senhor? Diga sim para confirmar."


def template_url(title: str, start: datetime, end: datetime, all_day: bool) -> str:
    dates = f"{start:%Y%m%d}/{end:%Y%m%d}" if all_day else f"{start:%Y%m%dT%H%M%S}/{end:%Y%m%dT%H%M%S}"
    return "https://calendar.google.com/calendar/render?" + urlencode(
        {"action": "TEMPLATE", "text": title, "dates": dates, "ctz": TZ})


def conflicts(start: datetime, end: datetime, all_day: bool) -> list[str]:
    """Compromissos que se cruzam com o novo (só os com horário)."""
    from modules import calendar_hub

    if all_day or not calendar_hub.connected():
        return []
    out = []
    for e in calendar_hub.upcoming_events(days=60, limit=50):
        try:
            s = datetime.fromisoformat((e.get("start") or "")[:19])
        except ValueError:
            continue
        if len(e.get("start") or "") <= 10:
            continue  # dia todo não conta como choque
        try:
            f = datetime.fromisoformat((e.get("end") or "")[:19]) if e.get("end") else s + timedelta(hours=1)
        except ValueError:
            f = s + timedelta(hours=1)
        if s < end and start < f:
            out.append(f"{e.get('title') or 'outro compromisso'} às {s:%H:%M}")
    return out


@skill(
    name="marcar_compromisso",
    title="marcar na agenda",
    description=("Marca um compromisso no Google Agenda: título, início (AAAA-MM-DDTHH:MM), duração em minutos e se é "
                 "o dia todo. Pergunta antes. Ex.: 'marca dentista quinta às 15h'."),
    permission=Permission.CRITICAL,
    timeout=25,
    confirm_text=_confirm,
    parse=parse,
    params={"type": "object",
            "properties": {"titulo": {"type": "string"},
                           "inicio": {"type": "string", "description": "AAAA-MM-DDTHH:MM"},
                           "minutos": {"type": "integer", "minimum": 5, "maximum": 1440},
                           "dia_todo": {"type": "boolean"}},
            "required": ["titulo", "inicio"]},
    examples=["marca dentista quinta às 15h", "agenda reunião com o João amanhã às 10 por 2 horas"],
)
def marcar_compromisso(ctx: SkillContext, titulo: str, inicio: str, minutos: int = DEFAULT_MIN,
                       dia_todo: bool = False) -> SkillResult:
    from modules import google_calendar

    try:
        start = datetime.strptime(inicio, "%Y-%m-%dT%H:%M")
    except ValueError:
        return SkillResult(ok=False, speech="Não entendi a data do compromisso, senhor. Diga, por exemplo, quinta às 15h.")
    end = start + (timedelta(days=1) if dia_todo else timedelta(minutes=int(minutos or DEFAULT_MIN)))
    args = {"titulo": titulo, "inicio": inicio, "minutos": minutos, "dia_todo": dia_todo}
    when_text = describe(args)
    try:
        clash = conflicts(start, end, dia_todo)
    except Exception:  # noqa: BLE001 - a agenda fora do ar não impede marcar
        log.warning("Não consegui conferir conflitos na agenda", exc_info=True)
        clash = []
    warn = f" Atenção: bate com {clash[0]}." if clash else ""
    card = {"type": "skill", "data": {"tag": "AGENDA", "source": titulo, "rows": [
        {"label": "Quando", "value": when_text}] + ([{"label": "⚠ Choque", "value": "; ".join(clash[:3])}] if clash else [])}}
    if google_calendar.can_write():
        try:
            created = google_calendar.create_event(titulo, start, end, dia_todo)
        except Exception:  # noqa: BLE001
            log.exception("Falha ao criar o evento no Google Agenda")
            return SkillResult(ok=False, speech="O Google não aceitou o evento agora, senhor. Abri a agenda para marcar à mão.",
                               url=template_url(titulo, start, end, dia_todo), cards=[card])
        return SkillResult(speech=f"Marcado, senhor: {titulo}, {when_text}.{warn}", cards=[card],
                           data={"via": "google", "id": created.get("id")})
    return SkillResult(
        speech=f"Abri o Google Agenda com {titulo}, {when_text}. É só clicar em Salvar, senhor.{warn}",
        url=template_url(titulo, start, end, dia_todo), cards=[card], data={"via": "link"})
