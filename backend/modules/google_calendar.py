"""Integração Google Calendar via OAuth 2.0, com tokens armazenados somente localmente."""
import json
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import requests

from config import settings

_TOKEN_PATH = settings.DATA_DIR / "google_calendar_token.json"
_states: set[str] = set()
TASKS_SCOPE = "https://www.googleapis.com/auth/tasks"
# V9.5.6: a mesma conexão do Google também dá acesso ao Google Tarefas (lista "Ideias JARVIS" do 💡 Bloco de ideias).
# Quem conectou antes precisa conectar de novo uma vez para o Google pedir a permissão nova.
# V9.6.2 (agenda que escreve): "marca dentista quinta às 15h" grava o evento; também pede conectar de novo uma vez.
EVENTS_SCOPE = "https://www.googleapis.com/auth/calendar.events"
_SCOPES = f"https://www.googleapis.com/auth/calendar.readonly {EVENTS_SCOPE} {TASKS_SCOPE}"
_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_TOKEN_URL = "https://oauth2.googleapis.com/token"
_EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"


def configured() -> bool:
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET)


def connected() -> bool:
    return _TOKEN_PATH.exists()


def authorization_url() -> str:
    if not configured():
        raise RuntimeError("Google Calendar não configurado. Preencha GOOGLE_CLIENT_ID e GOOGLE_CLIENT_SECRET.")
    state = secrets.token_urlsafe(32)
    _states.add(state)
    query = urlencode({
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": _SCOPES,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    })
    return f"{_AUTH_URL}?{query}"


def exchange_code(code: str, state: str) -> None:
    if state not in _states:
        raise ValueError("Estado OAuth inválido ou expirado.")
    _states.discard(state)
    response = requests.post(_TOKEN_URL, data={
        "code": code,
        "client_id": settings.GOOGLE_CLIENT_ID,
        "client_secret": settings.GOOGLE_CLIENT_SECRET,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "grant_type": "authorization_code",
    }, timeout=20)
    response.raise_for_status()
    token = response.json()
    token["created_at"] = time.time()
    _TOKEN_PATH.write_text(json.dumps(token, ensure_ascii=False), encoding="utf-8")


def disconnect() -> None:
    if _TOKEN_PATH.exists():
        _TOKEN_PATH.unlink()


def _token_data() -> dict:
    if not _TOKEN_PATH.exists():
        raise RuntimeError("Google Calendar ainda não está conectado.")
    return json.loads(_TOKEN_PATH.read_text(encoding="utf-8"))


def granted_scopes() -> set[str]:
    """V9.5.6: as permissões que o Google deu nesta conexão (o token guarda o campo "scope")."""
    try:
        return set(str(_token_data().get("scope") or "").split())
    except (RuntimeError, OSError, ValueError):
        return set()


def access_token() -> str:
    """V9.5.6: token válido (renova sozinho) para outros módulos do Google (Tarefas)."""
    return _access_token()


def _access_token() -> str:
    data = _token_data()
    expires_at = data.get("created_at", 0) + data.get("expires_in", 0)
    if data.get("access_token") and datetime.now().timestamp() < expires_at - 60:
        return data["access_token"]
    if not data.get("refresh_token"):
        raise RuntimeError("Sessão do Google expirou. Conecte o calendário novamente.")
    response = requests.post(_TOKEN_URL, data={
        "client_id": settings.GOOGLE_CLIENT_ID,
        "client_secret": settings.GOOGLE_CLIENT_SECRET,
        "refresh_token": data["refresh_token"],
        "grant_type": "refresh_token",
    }, timeout=20)
    response.raise_for_status()
    refreshed = {**data, **response.json(), "created_at": datetime.now().timestamp()}
    _TOKEN_PATH.write_text(json.dumps(refreshed, ensure_ascii=False), encoding="utf-8")
    return refreshed["access_token"]


def upcoming_events(days: int = 14, limit: int = 10) -> list[dict]:
    now = datetime.now(timezone.utc)
    response = requests.get(_EVENTS_URL, headers={"Authorization": f"Bearer {_access_token()}"}, params={
        "timeMin": now.isoformat(),
        "timeMax": (now + timedelta(days=days)).isoformat(),
        "maxResults": limit,
        "singleEvents": "true",
        "orderBy": "startTime",
    }, timeout=20)
    if response.status_code == 401:
        raise RuntimeError("A autorização do Google expirou. Conecte o calendário novamente.")
    response.raise_for_status()
    events = []
    for item in response.json().get("items", []):
        start = item.get("start", {})
        end = item.get("end", {})
        events.append({
            "id": item.get("id"),
            "title": item.get("summary", "Sem título"),
            "start": start.get("dateTime") or start.get("date"),
            "end": end.get("dateTime") or "",  # V8.11: fim e link da chamada (piloto automático da agenda)
            "location": item.get("location", ""),
            "link": item.get("htmlLink", ""),
            "meet": item.get("hangoutLink", ""),
            "description": (item.get("description") or "")[:1000],
        })
    return events


def events_between(de, ate) -> tuple[list[dict], bool]:
    """V9.6.5: (eventos de um período da agenda PRINCIPAL, com passados e o lembrete; se veio tudo). Até 5 páginas de 250."""
    def quando(x: dict):
        if x.get("dateTime"):
            return datetime.fromisoformat(x["dateTime"].replace("Z", "+00:00"))
        return datetime.strptime(x["date"], "%Y-%m-%d").date() if x.get("date") else None

    inicio = datetime(de.year, de.month, de.day).astimezone()
    fim = (datetime(ate.year, ate.month, ate.day) + timedelta(days=1)).astimezone()
    out, pagina = [], ""
    for _ in range(5):
        r = requests.get(_EVENTS_URL, headers={"Authorization": f"Bearer {_access_token()}"}, params={
            "timeMin": inicio.isoformat(), "timeMax": fim.isoformat(), "maxResults": 250, "singleEvents": "true", "orderBy": "startTime",
            **({"pageToken": pagina} if pagina else {})}, timeout=15)
        if r.status_code == 401:
            raise RuntimeError("A autorização do Google expirou. Conecte o calendário novamente.")
        r.raise_for_status()
        dados = r.json()
        for item in dados.get("items", []):
            avisos = item.get("reminders") or {}
            lista = dados.get("defaultReminders") if avisos.get("useDefault") else avisos.get("overrides")
            minutos = [int(a["minutes"]) for a in lista or [] if a.get("minutes") is not None]
            if item.get("status") != "cancelled":
                out.append({"id": item.get("id") or "", "titulo": item.get("summary") or "", "inicio": quando(item.get("start") or {}), "fim": quando(item.get("end") or {}),
                            "local": item.get("location") or "", "link": item.get("htmlLink") or "", "lembrete": min(minutos) if minutos else None})
        pagina = dados.get("nextPageToken") or ""
        if not pagina:
            break
    return out, not pagina


def can_write() -> bool:
    """V9.6.2: conectado e com a permissão de criar eventos (quem conectou antes precisa conectar de novo)."""
    return connected() and EVENTS_SCOPE in granted_scopes()


def create_event(title: str, start: datetime, end: datetime, all_day: bool = False,
                 tz: str = "America/Sao_Paulo") -> dict:
    """V9.6.2: cria o evento na agenda principal. Devolve {"id", "link"}."""
    if all_day:
        when = {"start": {"date": start.date().isoformat()}, "end": {"date": end.date().isoformat()}}
    else:
        when = {"start": {"dateTime": start.isoformat(timespec="seconds"), "timeZone": tz},
                "end": {"dateTime": end.isoformat(timespec="seconds"), "timeZone": tz}}
    response = requests.post(_EVENTS_URL, headers={"Authorization": f"Bearer {_access_token()}"},
                             json={"summary": title, **when}, timeout=20)
    if response.status_code in (401, 403):
        raise RuntimeError("O Google não deixou criar o evento. Conecte o calendário novamente.")
    response.raise_for_status()
    item = response.json()
    return {"id": item.get("id"), "link": item.get("htmlLink", "")}
