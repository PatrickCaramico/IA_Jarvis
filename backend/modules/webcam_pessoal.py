"""V9.6.2: cartão holográfico "sobre você" quando a câmera vê o DONO.

Pedido do usuário: "quando eu abrir a webcam, quero que ele mostre informações sobre a minha pessoa". Quando a
câmera abre (verificação facial no bloqueio ou a câmera da central) e o rosto
reconhecido é o do dono, a tela mostra ao lado do rosto: nome, saudação pela hora, próximo compromisso, tarefas,
água, missões e XP do dia, clima, o próximo jogo do Palmeiras e o que toca no Spotify.

Regras de privacidade (testadas em tests/test_webcam_pessoal_962.py):
- só para o rosto do DONO (perfil "dono"), comparado 1:1 com a foto dele. Ninguém mais é identificado: um rosto
  que não é o do dono vira só "não é o dono", sem nome, sem perfil e sem caixa;
- com a central travada, no modo visitante ou com outro perfil ativo, nada pessoal sai daqui;
- os quadros da câmera ficam só na memória (nada é salvo) e o cartão some quando a câmera fecha (frontend).

As fontes são as mesmas do briefing e do painel (agenda, tarefas, água, missões, clima, cache do Modo Torcedor e
Spotify). Cada uma tem prazo próprio: uma fonte lenta ou fora do ar só some do cartão, sem atrasar as outras.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Optional

log = logging.getLogger("jarvis.webcam_pessoal")

SOURCE_TIMEOUT_S = 4.0   # prazo de cada fonte (clima e Spotify vão à internet)
MATCH_TIMEOUT_S = 6.0    # prazo da comparação do rosto (modelos já carregados: ~0,1 s)
MAX_JPEG_BYTES = 2_000_000
_WEEKDAYS = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")


# ---------------------------------------------------------------- quem pode ver

def owner_session() -> bool:
    """A central está liberada para o DONO (não travada, não visitante, perfil ativo = dono)."""
    from modules import access, profiles

    try:
        if access.is_restricted():
            return False
        return profiles.is_owner_active()
    except Exception:  # noqa: BLE001 - na dúvida, nada pessoal
        log.exception("Não consegui conferir quem está na central")
        return False


def may_show(verified: bool, profile_id: Optional[str]) -> bool:
    """O rosto reconhecido é o do dono e a central é dele. profile_id None = comparado só com o perfil ativo."""
    from modules import profiles

    if not verified:
        return False
    if profile_id not in (None, profiles.OWNER_ID):
        return False
    return owner_session()


# ---------------------------------------------------------------- o rosto é do dono? (1:1, sem identificar outros)

def _owner_photo() -> Path:
    from modules import profiles

    return profiles._base(profiles.OWNER_ID) / "profile.jpg"


def match_owner(jpeg: bytes) -> dict:
    """Compara o MAIOR rosto do quadro com a foto do dono. Devolve {"face", "owner", "box"}.

    A caixa (proporções 0-1 do quadro) só vem quando é o dono: de quem não é, não sai nem a posição do rosto.
    Outros rostos do quadro são ignorados (não são comparados com nada)."""
    import cv2
    import numpy as np

    from config import settings
    from modules import face

    if not jpeg or len(jpeg) > MAX_JPEG_BYTES:
        raise ValueError("Imagem da câmera inválida.")
    photo = _owner_photo()
    if not photo.exists():
        return {"face": False, "owner": False, "box": None, "reason": "no_profile"}
    img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Imagem da câmera inválida.")
    refs = face._reference_embeddings([(face_owner_id(), photo)])
    if not refs:
        return {"face": False, "owner": False, "box": None, "reason": "no_profile"}
    with face._models_lock:
        faces = face._de_perto(face._detect(img), img.shape[1])  # V9.6.5: quem está ao fundo não é comparado
        if not faces:
            return {"face": False, "owner": False, "box": None}
        biggest = face._largest_face(faces)
        try:
            emb = face._recognizer.feature(face._recognizer.alignCrop(img, biggest)).copy()
        except cv2.error:
            return {"face": True, "owner": False, "box": None}
        score = float(face._recognizer.match(refs[0][1], emb, cv2.FaceRecognizerSF_FR_COSINE))
    owner = score >= settings.FACE_THRESHOLD
    h, w = img.shape[:2]
    return {"face": True, "owner": owner, "box": face._norm_box(biggest, w, h) if owner else None}


def face_owner_id() -> str:
    from modules import profiles

    return profiles.OWNER_ID


# ---------------------------------------------------------------- o cartão

def _first_upcoming(now: datetime, events: list[dict], reminders_list: list[dict]) -> Optional[dict]:
    """O próximo compromisso (agenda ou lembrete) a partir de agora. Função pura (testada)."""
    from modules import calendar_hub

    items = []
    for ev in events or []:
        start = calendar_hub.event_start(ev)
        if not start:
            continue
        all_day = "T" not in (ev.get("start") or "")
        if (all_day and start.date() < now.date()) or (not all_day and start < now):
            continue
        items.append({"when": start, "title": ev.get("title") or "Compromisso", "all_day": all_day})
    for r in reminders_list or []:
        try:
            start = datetime.strptime(r.get("data_hora", ""), "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        if start >= now:
            items.append({"when": start, "title": r.get("texto") or "Lembrete", "all_day": False})
    if not items:
        return None
    items.sort(key=lambda i: (i["when"].replace(tzinfo=None) if i["when"].tzinfo else i["when"]))
    first = items[0]
    when = first["when"].replace(tzinfo=None) if first["when"].tzinfo else first["when"]
    days = (when.date() - now.date()).days
    day = "hoje" if days == 0 else "amanhã" if days == 1 else f"{_WEEKDAYS[when.weekday()]} {when.strftime('%d/%m')}"
    return {"title": first["title"], "when": day if first["all_day"] else f"{day} · {when.strftime('%H:%M')}"}


def _agenda_row() -> Optional[dict]:
    from modules import calendar_hub, reminders

    events = calendar_hub.upcoming_events(days=3, limit=10) if calendar_hub.connected() else []
    nxt = _first_upcoming(datetime.now(), events, reminders.get_reminders(only_pending=True))
    if not nxt:
        return {"id": "agenda", "icon": "◷", "label": "PRÓXIMO COMPROMISSO", "value": "Agenda livre", "sub": "nada nos próximos dias"}
    return {"id": "agenda", "icon": "◷", "label": "PRÓXIMO COMPROMISSO", "value": nxt["title"], "sub": nxt["when"]}


def _tasks_row() -> Optional[dict]:
    from modules import tasks

    pending = tasks.get_tasks(include_completed=False)
    n = len(pending)
    if not n:
        return {"id": "tarefas", "icon": "✓", "label": "TAREFAS", "value": "Nenhuma pendente", "sub": ""}
    first = str(pending[0].get("texto") or pending[0].get("titulo") or "").strip()
    return {"id": "tarefas", "icon": "✓", "label": "TAREFAS", "value": f"{n} pendente{'s' if n != 1 else ''}",
            "sub": first[:48]}


def _water_row() -> Optional[dict]:
    from modules import water

    st = water.get_status()
    total, goal = int(st.get("total_ml") or 0), int(st.get("goal_ml") or 0)
    pct = int(st.get("percentage") or 0)
    return {"id": "agua", "icon": "💧", "label": "ÁGUA DE HOJE", "value": f"{total} / {goal} ml",
            "sub": "meta batida" if st.get("goal_reached") else f"{pct}% da meta", "pct": max(0, min(100, pct))}


def xp_today(xp: dict, today: Optional[date] = None) -> int:
    """XP ganho hoje (o registro "hoje" do desk só vale se for do dia). Função pura (testada)."""
    today = today or date.today()
    hoje = (xp or {}).get("hoje") or {}
    if hoje.get("_dia") != today.isoformat():
        return 0
    return sum(int(v) for k, v in hoje.items() if k != "_dia" and isinstance(v, (int, float)))


def _missions_row() -> Optional[dict]:
    from modules import desk, desk_missions

    view = desk_missions.view()
    d = desk._load()
    info = desk.level_info(d["xp"]["total"])
    today_xp = xp_today(d["xp"]) + sum(int(i.get("xp") or 0) for i in view.get("itens", []) if i.get("feita"))
    return {"id": "missoes", "icon": "⚡", "label": "MISSÕES · XP", "value": f"{view.get('feitas', 0)}/{view.get('total', 0)} hoje",
            "sub": f"Nível {info['nivel']} · +{today_xp} XP hoje", "pct": int(info.get("pct") or 0)}


def _weather_row() -> Optional[dict]:
    from config import settings
    from modules.briefing import _weather_segment
    from modules.tools import _fetch_weather

    seg = _weather_segment(_fetch_weather(settings.WEATHER_CITY))
    if not seg:
        return None
    c = seg["card"]
    rain = c.get("rain_probability")
    sub = c.get("title") or ""
    if rain is not None:
        sub = f"{sub} · chuva {round(rain)}%" if sub else f"chuva {round(rain)}%"
    return {"id": "clima", "icon": c.get("icon") or "☁", "label": "CLIMA", "value": f"{round(c['temperature'])}° · {c.get('description', '')}",
            "sub": sub}


def match_text(match: dict, now: Optional[datetime] = None) -> Optional[dict]:
    """O próximo jogo em uma linha ("x Toluco", "qua 09/12 · 14:00"). Função pura (testada)."""
    if not match or match.get("status") in ("unknown", "finished", "postponed"):
        return None
    now = now or datetime.now()
    opponent = match.get("opponent") or "A definir"
    if match.get("status") == "live":
        score = match.get("score") or {}
        return {"value": f"AO VIVO x {opponent}", "sub": f"{score.get('home', 0)} x {score.get('away', 0)} · {match.get('minute') or ''}".strip(" ·")}
    try:
        when = datetime.fromisoformat(match["date"])
    except (KeyError, ValueError):
        return {"value": f"x {opponent}", "sub": match.get("competition", "")}
    when_naive = when.replace(tzinfo=None) if when.tzinfo else when
    days = (when_naive.date() - now.date()).days
    day = "hoje" if days == 0 else "amanhã" if days == 1 else f"{_WEEKDAYS[when_naive.weekday()]} {when_naive.strftime('%d/%m')}"
    hm = when_naive.strftime("%H:%M") if match.get("time_known", True) else "horário a confirmar"
    comp = match.get("competition") or ""
    return {"value": f"x {opponent}", "sub": " · ".join(p for p in (f"{day} {hm}".strip(), comp) if p)}


def _match_row() -> Optional[dict]:
    from modules import fan_mode, prefs, sports_provider

    team_key = (prefs.get_all().get("fan_team") or "palmeiras").strip().lower()
    text = match_text(sports_provider.get_current_or_next_match(team_key))  # só lê o cache (sem rede)
    if not text:
        return None
    team = ((fan_mode.get_team_info(team_key) or {}).get("name")) or team_key.capitalize()
    return {"id": "jogo", "icon": "⚽", "label": f"PRÓXIMO JOGO · {team.upper()}", **text}


def _spotify_row() -> Optional[dict]:
    from modules import spotify

    if not spotify.configured() or not spotify.connected():
        return None
    now = spotify.now_playing()
    if now.get("state") not in ("playing", "paused"):
        return None
    return {"id": "spotify", "icon": "♫", "label": "TOCANDO AGORA" if now["state"] == "playing" else "SPOTIFY · PAUSADO",
            "value": now.get("title") or "", "sub": now.get("artist") or "", "image": now.get("image")}


ROW_ORDER: tuple[tuple[str, Callable[[], Optional[dict]]], ...] = (
    ("agenda", _agenda_row), ("tarefas", _tasks_row), ("agua", _water_row), ("missoes", _missions_row),
    ("clima", _weather_row), ("jogo", _match_row), ("spotify", _spotify_row),
)


async def _safe_row(name: str, fn: Callable[[], Optional[dict]]) -> Optional[dict]:
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn), timeout=SOURCE_TIMEOUT_S)
    except asyncio.TimeoutError:
        log.info("Cartão pessoal: %s passou do prazo (%.0f s); fica de fora", name, SOURCE_TIMEOUT_S)
    except Exception:  # noqa: BLE001 - uma fonte fora do ar só some do cartão
        log.exception("Cartão pessoal: falha em %s", name)
    return None


async def build_card() -> dict:
    """O cartão completo (nome, saudação e as linhas que deram certo). Quem chama confere `may_show` antes."""
    from core import speech
    from modules import face

    rows = await asyncio.gather(*(_safe_row(name, fn) for name, fn in ROW_ORDER))
    name = ""
    try:
        name = face.get_name()
    except Exception:  # noqa: BLE001
        log.exception("Cartão pessoal: nome indisponível")
    return {
        "name": name,
        "greeting": speech.time_greeting(),
        "time": datetime.now().strftime("%H:%M"),
        "rows": [r for r in rows if r],
        "at": time.time(),
    }


async def card_for(verified: bool, profile_id: Optional[str]) -> Optional[dict[str, Any]]:
    """Cartão só quando é o dono; None em qualquer outro caso (nada pessoal sai)."""
    if not may_show(verified, profile_id):
        return None
    return await build_card()
