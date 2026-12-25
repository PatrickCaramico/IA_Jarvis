"""V5.6: uma porta só para o calendário do usuário.

Duas fontes, na ordem:
1. Google Calendar pela API (OAuth, GOOGLE_CLIENT_ID no .env) — se estiver conectado;
2. o "endereço secreto no formato iCal" do Google Agenda (ou de qualquer agenda .ics), colado uma vez
   em Fontes de Dados. Não precisa criar projeto no Google Cloud: o Google Agenda dá esse link em
   Configurações › (sua agenda) › Integrar agenda › Endereço secreto no formato iCal.

upcoming_events() devolve sempre o mesmo formato do modules/google_calendar:
{id, title, start ("AAAA-MM-DD" no dia todo, "AAAA-MM-DDTHH:MM:SS" com hora), location, link}.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta
from typing import Optional

import requests

from modules import google_calendar, prefs

log = logging.getLogger("jarvis.calendar")

CACHE_SECONDS = 10 * 60
_cache: dict[str, tuple[float, bytes]] = {}


def ics_url() -> str:
    return (prefs._load().get("calendar_ics_url") or "").strip()


def connected() -> bool:
    return google_calendar.connected() or bool(ics_url())


def source_name() -> str:
    if google_calendar.connected():
        return "Google Agenda"
    return "Agenda (iCal)" if ics_url() else ""


def _valid_url(url: str) -> bool:
    return url.startswith("https://") and len(url) < 2000 and " " not in url


def _fetch(url: str, force: bool = False) -> bytes:
    now = time.time()
    hit = _cache.get(url)
    if hit and not force and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    limpo = None
    try:
        res = requests.get(url, timeout=15, headers={"User-Agent": "JARVIS-agenda/1.0"})
        res.raise_for_status()
    except requests.RequestException as exc:
        # V9.6.3: o texto do erro traz o endereço secreto da agenda, e quem registra a falha o gravava no log
        status = getattr(exc.response, "status_code", None)
        motivo = f"HTTP {status}" if status else "timed out" if isinstance(exc, requests.Timeout) else "cannot connect"
        limpo = type(exc)(f"A agenda iCal não respondeu ({motivo}).", response=exc.response)
    if limpo is not None:
        raise limpo  # fora do except: sem o erro original pendurado
    if b"BEGIN:VCALENDAR" not in res.content[:2000]:
        raise ValueError("O endereço não devolveu uma agenda no formato iCal.")
    _cache[url] = (now, res.content)
    return res.content


def _to_local_naive(value) -> tuple[datetime, bool]:
    """(início local sem fuso, dia_todo)."""
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone().replace(tzinfo=None)
        return value, False
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day), True
    raise TypeError("data inválida")


def _ics_events(days: int, limit: int, now: Optional[datetime] = None, raw: Optional[bytes] = None) -> list[dict]:
    import icalendar
    import recurring_ical_events

    now = now or datetime.now()
    data = raw if raw is not None else _fetch(ics_url())
    cal = icalendar.Calendar.from_ical(data)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = now + timedelta(days=days)
    out = []
    for ev in recurring_ical_events.of(cal).between(start, end):
        try:
            begin, all_day = _to_local_naive(ev.get("DTSTART").dt)
        except Exception:  # noqa: BLE001 - evento sem data: ignora
            continue
        if not all_day and begin < now:
            continue  # já começou/passou hoje
        title = str(ev.get("SUMMARY") or "Sem título").strip()
        end_txt = ""  # V8.11: fim e link da chamada (o piloto automático da agenda usa)
        try:
            if not all_day and ev.get("DTEND") is not None:
                end_txt = _to_local_naive(ev.get("DTEND").dt)[0].strftime("%Y-%m-%dT%H:%M:%S")
        except Exception:  # noqa: BLE001
            end_txt = ""
        out.append({
            "id": str(ev.get("UID") or f"{title}-{begin.isoformat()}"),
            "title": title,
            "start": begin.strftime("%Y-%m-%d") if all_day else begin.strftime("%Y-%m-%dT%H:%M:%S"),
            "end": end_txt,
            "location": str(ev.get("LOCATION") or "").strip(),
            "link": "",
            "meet": str(ev.get("X-GOOGLE-CONFERENCE") or ev.get("URL") or "").strip(),
            "description": str(ev.get("DESCRIPTION") or "").strip()[:1000],
        })
    out.sort(key=lambda e: e["start"])
    return out[:limit]


def upcoming_events(days: int = 14, limit: int = 10) -> list[dict]:
    if google_calendar.connected():
        return google_calendar.upcoming_events(days=days, limit=limit)
    if ics_url():
        return _ics_events(days, limit)
    return []


def set_ics_url(url: str) -> dict:
    """Salva o endereço iCal depois de conferir que ele responde. "" desconecta."""
    url = (url or "").strip()
    if not url:
        prefs.update(calendar_ics_url="")
        return {"connected": google_calendar.connected(), "source": source_name()}
    if url.startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    if not _valid_url(url):
        raise ValueError("Cole o endereço completo, começando com https://")
    raw = _fetch(url, force=True)
    events = _ics_events(30, 50, raw=raw)
    prefs.update(calendar_ics_url=url)
    return {"connected": True, "source": source_name(), "next_30_days": len(events)}


def event_start(ev: dict) -> Optional[datetime]:
    s = ev.get("start") or ""
    try:
        if "T" in s:
            dt = datetime.fromisoformat(s)
            return dt.astimezone().replace(tzinfo=None) if dt.tzinfo else dt
        return datetime.strptime(s[:10], "%Y-%m-%d")
    except ValueError:
        return None


# ------------------------------------------------------------------ V9.6.5: um período qualquer (o calendário na tela)
FALHOU_ESPERA_S = 60  # agenda fora do ar: não segura cada troca de mês por 15 s
FORCAR_MIN_S = 15
_falhou: dict[str, tuple[float, str]] = {}


def _dias_do_evento(inicio: datetime, fim: Optional[datetime], dia_todo: bool) -> tuple[date, date]:
    """Primeiro e último dia em que ele aparece. O fim do dia todo (e o da meia-noite em ponto) não conta como mais um dia."""
    ultimo = fim or inicio
    if fim and fim > inicio and (dia_todo or fim.time() == datetime.min.time()):
        ultimo = fim - timedelta(minutes=1)
    return inicio.date(), max(inicio.date(), ultimo.date())


def _lembrete_ics(ev) -> Optional[int]:
    """Minutos antes, se a agenda informar. O endereço iCal do Google costuma não trazer."""
    minutos = []
    for aviso in ev.walk("VALARM"):
        gatilho = getattr(aviso.get("TRIGGER"), "dt", None)
        if isinstance(gatilho, timedelta) and gatilho <= timedelta(0):
            minutos.append(int(-gatilho.total_seconds() // 60))
    return min(minutos) if minutos else None


def _ics_periodo(raw: bytes, de: date, ate: date) -> list[dict]:
    import icalendar
    import recurring_ical_events

    cal = icalendar.Calendar.from_ical(raw)
    out = []
    for ev in cal.walk("VEVENT"):  # sem fim na agenda, a biblioteca inventa um igual ao começo: marco antes, para não virar "acabou na hora"
        if ev.get("DTEND") is None and ev.get("DURATION") is None:
            ev.add("X-JARVIS-SEM-FIM", "1")
    # Revisão do #271: pedindo por dia, o que começou na véspera e acaba de madrugada não vinha. Com hora e um dia de folga de cada lado
    # vem (o fuso também cabe na folga); periodo() tira o que não é do período
    comeco = datetime(de.year, de.month, de.day)
    for ev in recurring_ical_events.of(cal).between(comeco - timedelta(days=1), comeco + timedelta(days=(ate - de).days + 2)):
        try:
            inicio, dia_todo = _to_local_naive(ev.get("DTSTART").dt)
        except Exception:  # noqa: BLE001 - evento sem data: ignora
            continue
        try:
            fim = None if ev.get("X-JARVIS-SEM-FIM") else _to_local_naive(ev.get("DTEND").dt)[0] if ev.get("DTEND") is not None else inicio + ev.get("DURATION").dt
        except Exception:  # noqa: BLE001 - sem fim: só o começo
            fim = None
        if str(ev.get("STATUS") or "").upper() == "CANCELLED":
            continue
        out.append(_do_periodo(str(ev.get("UID") or ""), str(ev.get("SUMMARY") or "").strip(), inicio, fim, dia_todo, str(ev.get("LOCATION") or "").strip(), _lembrete_ics(ev)))
    return out


def _do_periodo(ident: str, titulo: str, inicio: datetime, fim: Optional[datetime], dia_todo: bool, local: str, lembrete: Optional[int], link: str = "") -> dict:
    primeiro, ultimo = _dias_do_evento(inicio, fim, dia_todo)
    # Revisão do #271: das 00:00 às 00:00 do mesmo dia pode ser 24 horas (acaba na meia-noite seguinte) ou duração zero. Os dois saíam
    # iguais; "instante" marca o segundo
    return {"instante": bool(fim and fim == inicio and not dia_todo), "id": f"{ident}-{inicio:%Y%m%dT%H%M}", "titulo": titulo or "Sem título", "dia_todo": dia_todo, "de": primeiro.isoformat(), "ate": ultimo.isoformat(),
            "inicio": "" if dia_todo else inicio.strftime("%H:%M"), "fim": fim.strftime("%H:%M") if fim and not dia_todo else "", "local": local,
            "lembrete": lembrete, "link": link if link.startswith("https://") else ""}


_google: dict[tuple[date, date], tuple[float, list[dict], str]] = {}


def _google_periodo(de: date, ate: date) -> tuple[list[dict], str]:
    """(eventos, até que dia li). O dia vem vazio quando li o período inteiro."""
    out = []
    lidos, tudo = google_calendar.events_between(de, ate)
    for e in lidos:
        try:
            inicio, dia_todo = _to_local_naive(e["inicio"])
            fim = _to_local_naive(e["fim"])[0] if e["fim"] else None
        except TypeError:
            continue
        out.append(_do_periodo(e["id"], e["titulo"], inicio, fim, dia_todo, e["local"], e["lembrete"], e["link"]))
    if tudo:
        return out, ""
    if not out:  # revisão do #269: veio cortada e nada serviu: não li nenhum dia (antes contava como período lido inteiro)
        return out, (de - timedelta(days=1)).isoformat()
    return out, (date.fromisoformat(max(e["de"] for e in out)) - timedelta(days=1)).isoformat()  # vêm por ordem de início: o último dia pode estar pela metade


def periodo(de: date, ate: date, forcar: bool = False) -> dict:
    """{eventos, em, erro, cobre_ate}: os eventos do período, de quando eles são, o que deu errado e até que dia li ("" = tudo).

    Sem conexão, devolve a última cópia lida, com a hora dela; sem cópia, nenhum evento. Nunca completa o que não leu."""
    agora = time.time()
    pela_api = google_calendar.connected()
    chave = "google" if pela_api else ics_url()
    guardado = _google.get((de, ate)) if pela_api else _cache.get(chave)
    novo = guardado and agora - guardado[0] < (FORCAR_MIN_S if forcar else CACHE_SECONDS)
    erro = ""
    if not novo:
        falha = _falhou.get(chave)
        if falha and not forcar and agora - falha[0] < FALHOU_ESPERA_S:
            erro = falha[1]
        else:
            try:
                if pela_api:
                    guardado = (agora, *_google_periodo(de, ate))
                    while len(_google) > 12:
                        _google.pop(next(iter(_google)))
                    _google[(de, ate)] = guardado
                else:
                    _fetch(chave, force=True)
                    guardado = _cache[chave]
                _falhou.pop(chave, None)
            except Exception as exc:  # noqa: BLE001 - vira frase na tela, com a cópia de antes
                log.warning("Calendário: a agenda não respondeu (%s)", type(exc).__name__)
                erro = _motivo(exc)
                _falhou.clear()
                _falhou[chave] = (agora, erro)
    if not guardado:
        return {"eventos": [], "em": 0.0, "erro": erro, "cobre_ate": ""}
    try:
        eventos = guardado[1] if pela_api else _ics_periodo(guardado[1], de, ate)
    except Exception:  # noqa: BLE001
        log.exception("Calendário: a agenda veio num formato que não consegui ler")
        return {"eventos": [], "em": 0.0, "erro": "A agenda respondeu num formato que não consegui ler.", "cobre_ate": ""}
    return {"eventos": sorted((e for e in eventos if e["ate"] >= de.isoformat() and e["de"] <= ate.isoformat()), key=lambda e: (e["de"], e["inicio"], e["titulo"])),
            "em": guardado[0], "erro": erro, "cobre_ate": guardado[2] if pela_api else ""}


def _motivo(exc: Exception) -> str:
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status in {401, 403, 404} or "expirou" in str(exc):
        return "O Google recusou o acesso à agenda. Conecte de novo em Fontes de dados."
    return "A agenda demorou demais para responder." if isinstance(exc, requests.Timeout) else "Sem conexão com a agenda agora."
