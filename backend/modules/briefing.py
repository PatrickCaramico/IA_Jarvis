"""Resumo matinal / diário do JARVIS (Bom dia com clima, tarefas, lembretes e notícias).

V4.3: build_morning_briefing() monta o briefing em segmentos (clima, agenda, e-mail, notícias,
saúde), cada um com a fala e o card que entra na tela enquanto o JARVIS fala dele.
O fluxo que fala e envia os cards fica em core/briefing_flow.py.
"""
import asyncio
import functools
import json
import logging
import re
from contextvars import ContextVar
from datetime import datetime, timedelta
from urllib.parse import urlparse

from modules import calendar_hub, email_triage, face, google_calendar, health, news, news_radar, reminders, tasks, water  # noqa: F401
from config import settings

log = logging.getLogger("jarvis.briefing")

_WEEKDAYS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
             "sexta-feira", "sábado", "domingo"]
_MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
           "agosto", "setembro", "outubro", "novembro", "dezembro"]

# Abas da barra de progresso, na ordem em que o briefing fala
TABS = [
    {"id": "clima", "label": "Clima"},
    {"id": "agenda", "label": "Agenda"},
    {"id": "proximos", "label": "Próximos dias"},  # V5.6: agenda dos próximos 3 dias e contagens
    {"id": "tarefas", "label": "Tarefas"},   # V5.3: só aparece com tarefas pendentes
    {"id": "ideias", "label": "Ideias"},     # V9.5.6: projetos do bloco de ideias
    {"id": "jogo", "label": "Jogo"},         # V5.3: só em dia de jogo do time do Modo Torcedor
    {"id": "email", "label": "E-mails"},
    {"id": "contas", "label": "Contas"},     # V9.6.3: só com conta vencida ou vencendo em até 3 dias
    {"id": "noticias", "label": "Notícias"},
    {"id": "saude", "label": "Prioridades"},
    {"id": "leitura", "label": "Leitura"},  # V9.6.2: Leitura JARVIS (só com observações)
]

# Um card por tema. "topic" usa as seções do Google News; "query" usa a busca por tema livre.
# V6.2: temas do "bom dia" escolhidos pelo usuário (Configurações > Geral > Notícias do briefing).
# Cada tema: {"title", "query" (busca no Google Notícias) ou "topic" (seção), "count" (1 a 5 manchetes)}.
# Sem nada salvo, valem os padrões abaixo: os três de antes e Marvel com as 3 principais.
MAX_NEWS_THEMES = 6
DEFAULT_NEWS_THEMES = [
    {"title": "Tecnologia", "topic": "tecnologia", "count": 1},
    {"title": "Novos modelos de IA", "query": "novo modelo de inteligência artificial", "count": 1},
    {"title": "Política", "query": "política Brasil", "count": 1},
    {"title": "Marvel", "query": "Marvel", "count": 3},
]


def news_themes() -> list[dict]:
    """Temas de notícias do briefing (os do usuário ou os padrões)."""
    try:
        from modules import prefs

        user = prefs._load().get("briefing_news_themes")
    except Exception:  # noqa: BLE001
        user = None
    themes = user if isinstance(user, list) and user else DEFAULT_NEWS_THEMES
    out = []
    for t in themes[:MAX_NEWS_THEMES]:
        if not isinstance(t, dict) or not str(t.get("title", "")).strip():
            continue
        if not (t.get("query") or t.get("topic")):
            continue
        out.append({**t, "count": max(1, min(5, int(t.get("count") or 1)))})
    return out


def validate_news_themes(value) -> str | None:
    """Valida o que vem das Configurações. Devolve a mensagem de erro ou None."""
    if not isinstance(value, list) or len(value) > MAX_NEWS_THEMES:
        return f"Até {MAX_NEWS_THEMES} temas."
    for t in value:
        if not isinstance(t, dict):
            return "Tema inválido."
        title = str(t.get("title", "")).strip()
        query = str(t.get("query", "") or t.get("topic", "")).strip()
        if not title or len(title) > 40 or not query or len(query) > 80:
            return "Cada tema precisa de um nome (até 40 letras) e uma busca (até 80)."
        if isinstance(t.get("count"), bool) or not isinstance(t.get("count", 1), int) or not 1 <= int(t.get("count", 1)) <= 5:
            return "A quantidade de manchetes vai de 1 a 5."
    return None


# Temas fixos da tela "notícias" (briefing_topics) — o "bom dia" usa news_themes()
NEWS_THEMES = [
    {"title": "Tecnologia", "topic": "tecnologia"},
    {"title": "Novos modelos de IA", "query": "novo modelo de inteligência artificial"},
    {"title": "Política", "query": "política Brasil"},
]

# Abas do fechamento do dia ("boa noite")
EVENING_TABS = [
    {"id": "tarefas", "label": "Tarefas"},
    {"id": "agenda", "label": "Amanhã"},
    {"id": "clima", "label": "Clima"},
    {"id": "agua", "label": "Água"},
    {"id": "notas", "label": "Anotações"},
]

# Frases que disparam o briefing completo (comparadas com o texto normalizado, sem acento)
MORNING_TRIGGERS = ("bom dia", "resumo do dia", "meu dia", "como esta meu dia", "briefing matinal")
# O fechamento vence quando as duas listas batem ("boa noite, resumo do dia")
EVENING_TRIGGERS = ("boa noite", "resumo da noite", "encerrar o dia", "fechar o dia", "fechamento do dia",
                    "resumo de fim de dia", "fim do dia", "balanco do dia")

# Campos da telemetria tratados como leitura sensível (nunca falados em voz alta)
_SENSITIVE_FIELDS = ("bpm", "hrv", "spo2", "stress", "sleep_hours", "sleep_efficiency",
                     "sleep_performance", "skin_temp", "respiration", "recovery", "steps")


def is_evening_request(norm: str) -> bool:
    return any(q in norm for q in EVENING_TRIGGERS)


# V6.5: resumo da tarde
AFTERNOON_TRIGGERS = ("boa tarde", "resumo da tarde", "briefing da tarde", "como esta minha tarde", "minha tarde")


def is_afternoon_request(norm: str) -> bool:
    return not is_evening_request(norm) and any(q in norm for q in AFTERNOON_TRIGGERS)


def is_morning_request(norm: str) -> bool:
    return (not is_evening_request(norm) and not is_afternoon_request(norm)
            and any(q in norm for q in MORNING_TRIGGERS))


def request_mode(norm: str, hour: int | None = None) -> str | None:
    """Qual tela o pedido quer: morning, afternoon, evening, topic:<assunto> ou None.

    "resumo" e "briefing" sozinhos dependem da hora (12h a 18h, a tarde; a partir das 18h, o fechamento).
    As telas por assunto ("notícias", "agenda"...) ficam em modules/briefing_topics.py.
    """
    if re.search(r"\bcheck\s*in\b", norm):  # V9.6.5: "check-in depois do bom dia" muda o horário da pergunta
        return None
    from modules import briefing_topics

    topic = briefing_topics.match(norm)
    if topic:
        return f"topic:{topic}"
    if is_evening_request(norm):
        return "evening"
    if is_afternoon_request(norm):
        return "afternoon"
    if is_morning_request(norm):
        return "morning"
    if norm in ("resumo", "briefing"):
        hour = datetime.now().hour if hour is None else hour
        return "evening" if hour >= 18 else "afternoon" if hour >= 12 else "morning"
    return None


def _date_line(now: datetime) -> str:
    return f"{_WEEKDAYS[now.weekday()]}, {now.day} de {_MONTHS[now.month - 1]}"


def greeting_word(now: datetime) -> str:
    """V5.3: "bom dia" falado às 15h vira "Boa tarde" (o briefing acompanha a hora de verdade)."""
    if now.hour < 12:
        return "Bom dia"
    return "Boa tarde" if now.hour < 18 else "Boa noite"


def _day_note(now: datetime) -> str:
    """V5.3: um toque sobre o dia da semana, como uma pessoa faria."""
    return {
        0: "Começo de semana.",
        4: "Último dia útil da semana.",
        5: "É sábado.",
        6: "É domingo.",
    }.get(now.weekday(), "")


def _minutes_until(now: datetime, hm: str) -> int | None:
    try:
        h, m = (int(x) for x in hm.split(":"))
    except ValueError:
        return None
    return int((now.replace(hour=h, minute=m, second=0, microsecond=0) - now).total_seconds() // 60)


def _in_words(minutes: int) -> str:
    if minutes < 60:
        return f"daqui a {minutes} {'minuto' if minutes == 1 else 'minutos'}"
    hours, rest = divmod(minutes, 60)
    base = f"daqui a {hours} {'hora' if hours == 1 else 'horas'}"
    return base + (f" e {rest} minutos" if rest >= 10 else "")


def _fmt(value, digits: int = 1) -> str:
    """Número no formato brasileiro (26,7)."""
    return f"{value:.{digits}f}".replace(".", ",")


# ------------------------------------------------------------------ segmentos
def _weather_segment(result: dict | None) -> dict | None:
    if not result:
        return None
    from modules.tools import _WMO

    data, place = result["data"], result["place"]
    cur, daily = data.get("current", {}), data.get("daily", {})
    temp = cur.get("temperature_2m")
    if temp is None:
        return None
    desc = _WMO.get(cur.get("weather_code"), "tempo variável")
    t_min = (daily.get("temperature_2m_min") or [None])[0]
    t_max = (daily.get("temperature_2m_max") or [None])[0]
    rain = (daily.get("precipitation_probability_max") or [None])[0]
    tip = weather_tip(t_min, t_max, rain, cur.get("weather_code"))
    card = {
        "kind": "weather",
        "label": "PANORAMA · CLIMA",
        "icon": weather_icon(cur.get("weather_code")),
        "tip": tip,
        "title": place,
        "temperature": temp,
        "description": desc,
        "minimum": t_min,
        "maximum": t_max,
        "apparent": cur.get("apparent_temperature"),
        "rain_probability": rain,
        "wind": cur.get("wind_speed_10m"),
        "footer": f"Open-Meteo · {datetime.now().strftime('%H:%M')}",
    }
    speech = f"Em {place}, {round(temp)} graus e {desc}"
    if t_min is not None and t_max is not None:
        speech += f", com mínima de {round(t_min)} e máxima de {round(t_max)}"
    speech += "."
    if rain is not None and rain >= 50:
        speech += f" A chance de chuva é de {round(rain)} por cento."
    if tip:
        speech += f" {tip}"
    return {"tab": "clima", "progress": "Lendo o clima de hoje...", "speech": speech, "card": card}


def weather_icon(code) -> str:
    """V5.3: ícone do card conforme o tempo (antes era sempre ☀)."""
    if code is None:
        return "☀"
    if code >= 95:
        return "⚡"
    if code >= 51:
        return "☂"
    if code >= 45:
        return "≋"
    if code >= 2:
        return "☁"
    return "☀"


def weather_tip(t_min, t_max, rain, code=None) -> str:
    """V5.3: um conselho prático, só quando faz diferença (trovoada, chuva, calor, frio)."""
    if code is not None and code >= 95:
        return "Há risco de trovoadas: evite sair no pior horário."
    if rain is not None and rain >= 50:
        return "Vale levar um guarda-chuva."
    if t_max is not None and t_max >= 31:
        return "Vai fazer calor: capriche na água."
    if t_min is not None and t_min <= 14:
        return "Começa frio: leve um casaco."
    return ""


def _agenda_segment(day: datetime, calendar_events: list[dict], when: str = "hoje") -> dict:
    today = day.strftime("%Y-%m-%d")
    items = []
    for ev in calendar_events:
        start = ev.get("start") or ""
        if not start.startswith(today):
            continue
        time_str = start[11:16] if "T" in start else "Dia todo"
        items.append({"time": time_str, "title": ev.get("title", "Sem título"), "location": ev.get("location", "")})
    for r in reminders.get_reminders(only_pending=True):
        data_hora = r.get("data_hora", "")
        if data_hora.startswith(today):
            items.append({"time": data_hora[11:16], "title": r.get("texto", "Lembrete"), "location": "Lembrete"})
    items.sort(key=lambda i: i["time"])

    source = f"{calendar_hub.source_name()} + lembretes" if calendar_hub.connected() else "Lembretes do JARVIS"
    card = {"kind": "agenda", "label": f"AGENDA · {when.upper()}", "items": items[:5],
            "more": max(0, len(items) - 5), "footer": source}
    if not items:
        card.update(title="Agenda livre", empty_text="Nenhum compromisso registrado",
                    empty_sub="Seu horário permanece disponível")
        speech = f"Sua agenda está livre {when}."
    else:
        card["title"] = f"{len(items)} compromisso{'s' if len(items) != 1 else ''}"
        speech = f"Você tem {len(items)} {'compromisso' if len(items) == 1 else 'compromissos'} {when}. "
        timed = [i for i in items if ":" in i["time"]]
        # V5.3: hoje, fala do PRÓXIMO (não de um que já passou) e de quanto falta, se for logo
        now = datetime.now()
        ahead = timed
        if when == "hoje":
            ahead = [i for i in timed if (_minutes_until(now, i["time"]) or 0) >= 0]
        if ahead:
            nxt = ahead[0]
            speech += f"{'O primeiro' if nxt is timed[0] else 'O próximo'} é {nxt['title']}, às {nxt['time']}"
            mins = _minutes_until(now, nxt["time"]) if when == "hoje" else None
            if mins is not None and 0 <= mins <= 120:
                speech += f", {_in_words(mins)}"
                card["next_in"] = mins
            speech += "."
            if len(ahead) > 1:
                speech += f" Depois, {ahead[1]['title']} às {ahead[1]['time']}."
        elif timed:
            speech += "Os horários de hoje já passaram."
        else:
            speech += f"O primeiro é {items[0]['title']}."
    return {"tab": "agenda", "progress": f"Conferindo a agenda de {when}...", "speech": speech, "card": card}


def _email_segment(tri: dict) -> dict:
    card = {"kind": "email", "label": "COMUNICAÇÕES · E-MAIL", "connected": tri.get("connected", False),
            "received": tri.get("received", 0), "to_act": tri.get("to_act", 0),
            "items": tri.get("items", [])[:3], "more": max(0, len(tri.get("items", [])) - 3),
            "footer": "Triagem do briefing · somente itens verificados"}
    if not tri.get("connected"):
        card.update(title="E-mail não conectado", footer="Configure EMAIL_IMAP_* no .env")
        return {"tab": "email", "progress": "Verificando e-mails importantes...", "speech": "", "card": card}
    if tri.get("error"):
        card.update(title="Caixa indisponível", footer=tri["error"])
        return {"tab": "email", "progress": "Verificando e-mails importantes...",
                "speech": "Não consegui acessar sua caixa de entrada agora.", "card": {**card, "falhou": True}}
    if card["to_act"]:
        card["title"] = "Pedem sua atenção"
        senders = ", ".join(dict.fromkeys(i["sender"] for i in card["items"][:2]))
        speech = (f"Chegaram {card['received']} e-mails desde ontem, e {card['to_act']} "
                  f"{'pede' if card['to_act'] == 1 else 'pedem'} uma ação sua, a começar por {senders}.")
    else:
        card["title"] = "Caixa em dia"
        speech = f"Chegaram {card['received']} e-mails desde ontem; nenhum exige ação."
    return {"tab": "email", "progress": "Verificando e-mails importantes...", "speech": speech, "card": card}


def _dedupe_titles(items: list[dict]) -> list[dict]:
    """Tira manchetes quase iguais (o mesmo fato em dois sites)."""
    import re
    import unicodedata

    def key(t: str) -> set[str]:
        n = unicodedata.normalize("NFD", t.lower())
        n = "".join(c for c in n if unicodedata.category(c) != "Mn")
        return {w for w in re.findall(r"[a-z0-9]{4,}", n)}

    out, seen = [], []
    for it in items:
        k = key(it.get("title", ""))
        if any(len(k & s) >= max(3, int(0.6 * min(len(k), len(s)))) for s in seen):
            continue
        seen.append(k)
        out.append(it)
    return out


def _news_segment(theme: dict, items: list[dict]) -> dict | None:
    if not items:
        return None
    count = max(1, min(5, int(theme.get("count") or 1)))
    if count > 1:
        return _news_multi_segment(theme, _dedupe_titles(items)[:count])
    top = items[0]
    domain = urlparse(top.get("source_url") or "").netloc
    card = {
        "kind": "news",
        "label": "RADAR · NOTÍCIAS",
        "title": theme["title"],
        "headline": top["title"],
        "source": top.get("source") or domain or "Google News",
        "domain": domain,
        "link": top.get("link", ""),
        "published": top.get("published", ""),
        "footer": "Google News",
    }
    speech = f"Em {theme['title'].lower()}: {top['title']}."
    if card["source"]:
        speech += f" A informação é do {card['source']}."
    return {"tab": "noticias", "progress": "Atualizando o radar de notícias...", "speech": speech, "card": card}


def _news_multi_segment(theme: dict, items: list[dict]) -> dict | None:
    """V6.2: tema com várias manchetes (ex.: "as 3 principais sobre Marvel"): um card com a lista."""
    if not items:
        return None
    top = items[0]
    domain = urlparse(top.get("source_url") or "").netloc
    card = {
        "kind": "news",
        "label": f"RADAR · {theme['title'].upper()}",
        "title": theme["title"],
        "headline": top["title"],
        "source": top.get("source") or domain or "Google News",
        "domain": domain,
        "link": top.get("link", ""),
        "published": top.get("published", ""),
        # V9.6.1: cada manchete leva a hora dela (o Radar de notícias da tela final mostra "HÁ 2 H" em cada uma)
        "items": [{"title": i["title"], "source": i.get("source", ""), "link": i.get("link", ""),
                   "published": i.get("published", "")} for i in items],
        "footer": f"Google Notícias · {len(items)} principais",
    }
    n = len(items)
    words = {2: "as duas principais", 3: "as três principais", 4: "as quatro principais", 5: "as cinco principais"}
    titles = [i["title"].rstrip(".") for i in items]
    if n == 1:
        speech = f"Em {theme['title']}: {titles[0]}."
    else:
        speech = f"Em {theme['title']}, {words.get(n, 'as principais')}. Primeira: {titles[0]}."
        middle = ["Segunda", "Terceira", "Quarta", "Quinta"]
        for idx, t in enumerate(titles[1:], start=0):
            speech += f" {middle[idx]}: {t}."
    return {"tab": "noticias", "progress": f"Buscando as notícias de {theme['title']}...", "speech": speech, "card": card}


def _health_segment(tele: dict) -> tuple[dict, dict | None]:
    """Saúde fica sob demanda: o card só diz quantas leituras existem; nenhum valor é falado."""
    readings = sum(1 for f in _SENSITIVE_FIELDS if tele.get(f) is not None) + len(tele.get("bpm_history") or [])
    card = {
        "kind": "health",
        "label": "SAÚDE · LEITURA DE DADOS",
        "title": "Observações disponíveis",
        "chip": "sob demanda",
        "text": "Por privacidade, não leio detalhes de saúde automaticamente. Peça \"meus dados de saúde\" quando quiser.",
        "footer": f"{readings} leituras sensíveis preservadas",
    }
    segment = {"tab": "saude", "progress": "Organizando prioridades...",
               "speech": "Seus dados de saúde estão disponíveis sob demanda.", "card": card}

    readiness = None
    if tele.get("recovery") is not None:
        water_l = 0.0
        try:
            water_l = water.get_status().get("total_ml", 0) / 1000
        except Exception:  # noqa: BLE001
            pass
        readiness = {
            "recovery": tele.get("recovery"),
            "metrics": [
                {"label": "Movimento", "value": f"{tele.get('steps') or 0} passos"},
                {"label": "Esforço", "value": f"{tele.get('stress') or 0}"},
                {"label": "Sono", "value": f"{_fmt(tele.get('sleep_hours') or 0)} h"},
                {"label": "Hidratação", "value": f"{_fmt(water_l)} L"},
            ],
            "footer": f"{tele.get('device_name', 'Relógio')} · {tele.get('last_sync', '')}",
        }
    return segment, readiness


def _days_word(days: int) -> str:
    return "amanhã" if days == 1 else "depois de amanhã" if days == 2 else f"em {days} dias"


def _upcoming_segment(now: datetime, calendar_events: list[dict], ahead: int = 3) -> dict | None:
    """V5.6: compromissos dos próximos 3 dias (agenda + lembretes), com quanto falta, e as contagens."""
    from modules import countdowns

    items = []
    for ev in calendar_events:
        start = calendar_hub.event_start(ev)
        if not start:
            continue
        days = (start.date() - now.date()).days
        if 1 <= days <= ahead:
            hm = start.strftime("%H:%M") if "T" in (ev.get("start") or "") else ""
            items.append({"days": days, "hm": hm, "title": ev.get("title", "Compromisso"), "when": start})
    for r in reminders.get_reminders(only_pending=True):
        try:
            start = datetime.strptime(r.get("data_hora", ""), "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        days = (start.date() - now.date()).days
        if 1 <= days <= ahead:
            items.append({"days": days, "hm": start.strftime("%H:%M"), "title": r.get("texto", "Lembrete"), "when": start})
    items.sort(key=lambda i: i["when"])
    counting = countdowns.briefing_lines(now)
    if not items and not counting:
        return None

    rows = [{"time": "AMANHÃ" if i["days"] == 1 else f"EM {i['days']}D",
             "title": i["title"],
             "location": f"{_WEEKDAYS[i['when'].weekday()]}" + (f", {i['hm']}" if i["hm"] else ", dia todo")}
            for i in items]
    card = {"kind": "agenda", "badge": "◷", "label": "PRÓXIMOS 3 DIAS",
            "title": f"{len(items)} compromisso{'s' if len(items) != 1 else ''} chegando" if items else "Contagem regressiva",
            "items": rows[:5], "more": max(0, len(rows) - 5),
            "footer": " · ".join(counting[:2]) if counting else (calendar_hub.source_name() or "Lembretes do JARVIS")}
    if not items:
        card.update(empty_text="Nada marcado nos próximos 3 dias", empty_sub="As contagens seguem abaixo")

    parts = []
    if items:
        spoken = [f"{_days_word(i['days'])}, {i['title']}" + (f" às {i['hm']}" if i["hm"] else "") for i in items[:3]]
        parts.append("Nos próximos dias: " + "; ".join(spoken) + ".")
    parts += counting[:2]
    return {"tab": "proximos", "progress": "Olhando os próximos dias...", "speech": " ".join(parts), "card": card}


def _focus_segment(pending: list[dict]) -> dict | None:
    """V5.3: no "bom dia", as tarefas viram um plano: as três mais antigas primeiro."""
    items = [{"text": t.get("texto", "")} for t in pending if t.get("texto")]
    if not items:
        return None
    card = {"kind": "tasks", "label": "PRIORIDADES · HOJE", "title": f"Comece por: {items[0]['text']}",
            "items": items[:3], "more": max(0, len(items) - 3), "total": len(items),
            "footer": 'As mais antigas primeiro · diga "concluir tarefa" ao terminar'}
    if len(items) == 1:
        speech = f"Você tem uma tarefa pendente: {items[0]['text']}."
    else:
        speech = (f"Você tem {len(items)} tarefas pendentes. Sugiro começar por {items[0]['text']}"
                  f", e depois {items[1]['text']}.")
    return {"tab": "tarefas", "progress": "Montando as prioridades do dia...", "speech": speech, "card": card}


def _ideas_segment(limit: int = 5) -> dict | None:
    """V9.5.6: no "bom dia", os projetos do 💡 BLOCO DE IDEIAS (os marcados como projeto; sem nenhum, as ideias mais
    recentes). Fica de fora com o bloco vazio."""
    from modules import ideas

    try:
        items = ideas.projects(limit)
    except Exception:  # noqa: BLE001 - sem o bloco, o briefing segue
        log.exception("Briefing: não consegui ler o bloco de ideias")
        return None
    if not items:
        return None
    rows = [{"text": i.get("titulo") or "sem título"} for i in items]
    marked = any(i.get("projeto") for i in items)
    card = {"kind": "tasks", "label": "PROJETOS · BLOCO DE IDEIAS" if marked else "IDEIAS RECENTES · BLOCO DE IDEIAS",
            "title": f"Em andamento: {rows[0]['text']}", "items": rows[:5], "more": 0, "total": len(rows),
            "footer": "Abra em CONTROLES › 💡 BLOCO DE IDEIAS"}
    return {"tab": "ideias", "progress": "Lendo o bloco de ideias...", "speech": ideas.briefing_speech(items), "card": card}


def _match_segment(now: datetime) -> dict | None:
    """V5.3: dia de jogo do time do Modo Torcedor entra no "bom dia" (só lê o cache, sem rede)."""
    from modules import fan_mode, prefs, sports_provider

    try:
        p = prefs._load()
        if not p.get("fan_mode_enabled"):
            return None
        team_key = p.get("fan_team", "palmeiras")
        match = sports_provider.get_current_or_next_match(team_key)
    except Exception as exc:  # noqa: BLE001
        log.warning("Briefing: jogo do time indisponível: %s", exc)
        return None
    if not match.get("is_match_day") or match.get("status") in ("finished", "postponed", "unknown"):
        return None
    team = ((fan_mode.get_team_info(team_key) or {}).get("name")) or team_key.capitalize()
    hm = ""
    if match.get("time_known", True):
        try:
            hm = datetime.fromisoformat(match["date"]).strftime("%H:%M")
        except (KeyError, ValueError):
            hm = ""
    opponent = match.get("opponent") or "A definir"
    rows = [{"label": "Adversário", "value": opponent},
            {"label": "Horário", "value": hm or "a confirmar"},
            {"label": "Competição", "value": match.get("competition", "")}]
    if match.get("venue"):
        rows.append({"label": "Local", "value": match["venue"]})
    card = {"kind": "metrics", "badge": "◉", "label": "MODO TORCEDOR · HOJE", "title": f"{team} x {opponent}",
            "items": rows, "footer": "Agenda do time · ESPN"}
    if match.get("status") == "live":
        speech = f"E o {team} está em campo agora, contra {opponent}."
    else:
        speech = f"E hoje tem {team}, contra {opponent}" + (f", às {hm}." if hm else ", com horário a confirmar.")
    return {"tab": "jogo", "progress": "Conferindo o jogo de hoje...", "speech": speech, "card": card}


def _alarm_segment(tomorrow: datetime) -> dict | None:
    """V5.3: no "boa noite", o despertador de amanhã (se houver)."""
    from modules import alarms

    try:
        day = tomorrow.strftime("%Y-%m-%d")
        items = [a for a in alarms.list_alarms() if a.get("proximo", "").startswith(day)]
    except Exception as exc:  # noqa: BLE001
        log.warning("Fechamento: alarmes indisponíveis: %s", exc)
        return None
    if not items:
        return None
    first = items[0]
    rows = [{"label": "Toca às", "value": first["hora"]}]
    if first.get("rotulo"):
        rows.append({"label": "Para", "value": first["rotulo"]})
    if len(items) > 1:
        rows.append({"label": "Outros", "value": ", ".join(a["hora"] for a in items[1:3])})
    card = {"kind": "metrics", "badge": "◷", "label": "DESPERTADOR · AMANHÃ", "title": f"Alarme às {first['hora']}",
            "items": rows, "footer": 'Diga "cancela o alarme" para desmarcar'}
    speech = f"Seu despertador de amanhã está marcado para as {first['hora']}."
    return {"tab": "agenda", "progress": "Conferindo o despertador...", "speech": speech, "card": card}


def _deviations(now: datetime, weather: dict | None) -> list[str]:
    """Pontos que justificam interromper a manhã (briefing por exceção)."""
    out = []
    overdue = 0
    for r in reminders.get_reminders(only_pending=True):
        try:
            if datetime.strptime(r.get("data_hora", ""), "%Y-%m-%d %H:%M") < now:
                overdue += 1
        except ValueError:
            continue
    if overdue:
        out.append(f"{overdue} {'lembrete atrasado' if overdue == 1 else 'lembretes atrasados'}")
    code = (weather or {}).get("data", {}).get("current", {}).get("weather_code")
    if code is not None and code >= 95:
        out.append("alerta de trovoadas")
    return out


def _closing(card_weather: dict | None, agenda_items: int, to_act: int, pending_tasks: int,
             first_task: str = "", next_event: dict | None = None) -> str:
    # V5.3: quando dá, o conselho junta a primeira tarefa e o próximo compromisso
    if first_task and next_event and ":" in next_event.get("time", ""):
        return f"Hoje, resolva {first_task} antes de {next_event['title']}, às {next_event['time']}."
    if to_act >= 3:
        return "Hoje, resolva primeiro os e-mails que pedem ação e depois mantenha o foco no essencial."
    if card_weather and (card_weather.get("rain_probability") or 0) >= 60:
        if first_task:
            return f"Hoje, leve um guarda-chuva e comece por {first_task}."
        return "Hoje, leve um guarda-chuva e mantenha o foco no essencial."
    if agenda_items >= 4:
        return "Hoje o dia está cheio; proteja os intervalos entre os compromissos."
    if pending_tasks >= 5:
        return f"Hoje, escolha duas das {pending_tasks} tarefas pendentes e comece por elas."
    if first_task:
        return f"Hoje, comece por {first_task} e mantenha o foco no essencial."
    return "Hoje, mantenha o foco no essencial."


async def _health_note() -> str | None:
    """V9.6.2: Saúde do JARVIS no "bom dia": uma linha só quando há algo a dizer (o Windows não o abriu sozinho
    hoje, ou os pedidos ficaram 50% mais lentos que na semana anterior). Lê os registros numa thread, com prazo:
    passou de 6 s ou falhou, o briefing segue sem a linha."""
    from modules import saude

    try:
        report = await asyncio.wait_for(asyncio.to_thread(saude.report), timeout=6)
        return saude.briefing_line(report)
    except Exception:  # noqa: BLE001 - a linha é um extra: o briefing não depende dela
        log.exception("Briefing: não consegui ler a saúde do JARVIS")
        return None


def _personal_notes(now: datetime, agenda: list[dict], segments: list[dict]) -> list[dict]:
    """V9.6.2: conexões do perfil vivo para a Leitura JARVIS (aniversário chegando, jogo no horário de um
    compromisso, rotina x agenda). Só lê o perfil e o que o briefing já montou; com falha, fica de fora."""
    from modules import perfil_vivo

    match = None
    jogo = next((s for s in segments if s.get("tab") == "jogo"), None)
    if jogo:
        card = jogo.get("card") or {}
        hm = next((i.get("value") for i in card.get("items", []) if i.get("label") == "Horário"), "")
        match = {"hm": hm if re.fullmatch(r"\d{2}:\d{2}", str(hm or "")) else "",
                 "team": str(card.get("title") or "").split(" x ")[0]}
    try:
        return perfil_vivo.connections(now, agenda=agenda, match=match)
    except Exception:  # noqa: BLE001 - sem o perfil, o briefing segue
        log.exception("Briefing: não consegui ligar o perfil vivo ao dia")
        return []


def _bills_segment(now: datetime) -> dict | None:
    """V9.6.3: contas que venceram ou vencem em até 3 dias (as cadastradas por voz). Sem nenhuma, fica de fora."""
    from skills import contas

    try:
        achadas = []
        for c in contas._load()["contas"]:  # noqa: SLF001
            p = contas._proximo(c, now.date())  # noqa: SLF001
            if p and (p[1] - now.date()).days <= 3:
                achadas.append((p[1], str(c["nome"])))
    except Exception:  # noqa: BLE001 - as contas não derrubam o briefing
        log.exception("Briefing: não consegui ler as contas")
        return None
    if not achadas:
        return None

    def quando(d) -> str:
        n = (d - now.date()).days
        return "já venceu" if n < 0 else "vence hoje" if n == 0 else "vence amanhã" if n == 1 else f"vence em {n} dias"

    achadas.sort()
    itens = [f"{n[:1].upper()}{n[1:]}: {quando(d)}" for d, n in achadas]
    mais = len(achadas) - 1
    fala = f"A conta {achadas[0][1]} {quando(achadas[0][0])}" + (f", e há mais {mais} por perto." if mais else ".")
    card = {"kind": "tasks", "label": "CONTAS · PRÓXIMOS DIAS", "title": itens[0], "items": [{"text": i} for i in itens[:3]],
            "more": max(0, len(itens) - 3), "total": len(itens), "footer": 'Quando pagar, diga "paguei a conta"'}
    return {"tab": "contas", "progress": "Conferindo as contas...", "speech": fala, "card": card}


CURTO_NOTICIAS = 2


def _curto(segments: list[dict], noticias: bool) -> list[dict]:
    """V9.6.3: o "bom dia" curto, em ordem de importância: agenda, pendência, e-mail que pede ação, conta, clima e até 2
    notícias. Os outros assuntos (próximos dias, ideias, jogo, saúde) continuam no completo e quando o senhor pergunta."""
    por = {}
    for s in segments:
        por.setdefault(s["tab"], s)
    email = por.get("email")
    if email and not email["card"].get("to_act") and not email["card"].get("falhou"):
        por.pop("email")  # a caixa que não respondeu fica: calar parecia "nenhum e-mail"
    news = [s for s in segments if s["card"].get("kind") == "news"][:CURTO_NOTICIAS] if noticias else []
    return [por[t] for t in ("agenda", "tarefas", "email", "contas", "clima") if t in por] + news


def _festiva(now: datetime, nome_str: str) -> str:
    """V9.6.4: no Natal e no Ano Novo, a abertura troca o "bom dia" pela saudação, uma vez. Não vira aviso à parte."""
    from modules import festas

    oi = festas.saudacao(now)
    return festas.abertura(oi, nome_str, _date_line(now)) if oi else ""


async def _manha_de_festa(now: datetime, nome_str: str) -> dict:
    """V9.6.5: o bom dia de Natal e de Ano Novo, uma vez: saudação, clima, a agenda se houver e um toque curto. E-mail,
    contas, tarefas e notícias não entram: o segundo "bom dia" traz o resumo de sempre, e o fim avisa isso."""
    from modules import festas, phrases
    from modules.tools import _fetch_weather

    async def ler(fn, *args):
        try:
            return await asyncio.to_thread(fn, *args), False
        except Exception:  # noqa: BLE001
            log.exception("Bom dia de festa: uma parte falhou")
            return None, True

    ligada = calendar_hub.connected()

    def compromissos() -> list[dict]:
        return calendar_hub.upcoming_events(days=1, limit=10) if ligada else []

    (tempo, _), (eventos, agenda_falhou) = await asyncio.gather(ler(_fetch_weather, settings.WEATHER_CITY), ler(compromissos))
    segments = [_weather_segment(tempo) or {  # o clima que falha também é dito: sumir parecia escolha
        "tab": "clima", "progress": "Consultando o clima...", "speech": "Não consegui ver o clima agora.",
        "card": {"kind": "agenda", "label": "CLIMA", "items": [], "more": 0, "footer": "", "title": "Clima sem resposta",
                 "empty_text": "Não consegui ver o clima", "empty_sub": "Tente de novo daqui a pouco"}}]
    agenda = _agenda_segment(now, eventos or [])
    if agenda_falhou or not ligada:  # calar parecia "dia livre"
        fala, titulo, sub = ("Não consegui ler o Google Agenda agora.", "Agenda sem resposta", "Tente de novo daqui a pouco") if ligada else \
            ("O Google Agenda não está conectado, então não sei dos compromissos de hoje.", "Agenda desconectada", "Conecte em Fontes de dados")
        agenda["speech"] = fala + (f" {agenda['speech']}" if agenda["card"]["items"] else "")
        agenda["card"].update(empty_text="Não consegui ler a agenda", empty_sub=sub)
        if not agenda["card"]["items"]:
            agenda["card"]["title"] = titulo
    if agenda_falhou or not ligada or agenda["card"]["items"]:
        segments.append(agenda)
    natal = festas.do_dia(now) == festas.SAUDACAO["natal"]
    greeting = _festiva(now, nome_str)
    toque = phrases.pick("toque_natal" if natal else "toque_ano_novo")
    closing = phrases.pick("fecho_festa")
    usadas = {s["tab"] for s in segments}
    return {
        "mode": "morning", "title": "BOM DIA DE NATAL" if natal else "BOM DIA DE ANO NOVO", "festivo": True, "insight": None,
        "health_note": None, "greeting": greeting, "opening": festas.do_dia(now), "opening_sub": toque.rstrip("."), "opening_speech": toque,
        "segments": segments, "readiness": None, "closing": closing, "tabs": [t for t in TABS if t["id"] in usadas],
        "speech": " ".join([greeting, toque, *(s["speech"] for s in segments), closing]),
    }


async def para_visita(modo: str = "morning") -> str:
    """V9.6.5: com visita ou no Modo Família, o bom dia é genérico: cumprimento, data e clima. Sem nome, cidade, agenda nem
    aviso de que existe algo pessoal. O "boa noite" se despede e diz o clima de amanhã."""
    from modules import festas
    from modules.tools import _WMO, _fetch_weather

    now = datetime.now()
    oi = festas.do_dia(now)
    noite = modo == "evening"
    partes = [f"Boa noite{', e ' + oi[:1].lower() + oi[1:] + ' a todos' if oi else ''}. Bom descanso."] if noite else \
        [f"{oi + ' a todos' if oi else greeting_word(now)}. Hoje é {_date_line(now)}."]
    try:
        tempo = await asyncio.wait_for(asyncio.to_thread(_fetch_weather, settings.WEATHER_CITY), timeout=8)
        atual, dia = tempo["data"]["current"], tempo["data"]["daily"]
        if noite:
            partes.append(f"Amanhã, mínima de {round(dia['temperature_2m_min'][1])} e máxima de {round(dia['temperature_2m_max'][1])} graus.")
            return " ".join(partes)
        partes.append(f"Agora faz {round(atual['temperature_2m'])} graus, {_WMO.get(atual.get('weather_code'), 'tempo variável')}, "
                      f"com máxima de {round(dia['temperature_2m_max'][0])}.")
    except Exception:  # noqa: BLE001 - sem o clima, fica o cumprimento
        log.warning("Bom dia da visita: o clima não veio", exc_info=True)
    return " ".join(partes)


async def _briefing_da_visita(modo: str = "morning") -> dict:
    fala = await para_visita(modo)
    return {"mode": "visita", "title": "BOA NOITE" if modo == "evening" else "BOA TARDE" if modo == "afternoon" else "BOM DIA", "insight": None, "health_note": None, "greeting": fala, "opening": "", "opening_sub": "",
            "opening_speech": "", "segments": [], "readiness": None, "closing": "Por enquanto é isso.", "tabs": [], "speech": fala}


async def build_morning_briefing() -> dict:
    """V4.3: briefing em segmentos para o "bom dia".

    Retorna {greeting, opening, opening_sub, segments: [{tab, progress, speech, card}], readiness,
    closing, tabs, speech}. As fontes são buscadas em paralelo; a que falhar fica de fora.
    """
    now = datetime.now()
    user_name = face.get_name()
    nome_str = f", {user_name}" if user_name else ""
    from modules import festas

    if greeting_word(now) == "Bom dia" and festas.manha_de_festa(now):
        return await _manha_de_festa(now, nome_str)

    async def safe(fn, *args, default=None):
        try:
            return await asyncio.to_thread(fn, *args)
        except Exception as exc:  # noqa: BLE001
            log.warning("Briefing: falha em %s: %s", getattr(fn, "__name__", fn), exc)
            return default

    from modules.tools import _fetch_weather

    def calendar_events() -> list[dict]:
        # V5.6: 4 dias (hoje + os próximos 3) e qualquer agenda conectada (Google ou iCal)
        return calendar_hub.upcoming_events(days=4, limit=30) if calendar_hub.connected() else []

    def news_for(theme: dict) -> list[dict]:
        limit = max(3, int(theme.get("count") or 1) + 3)  # sobra para tirar repetidas
        if theme.get("topic"):
            return news_radar.fetch_news_by_category(theme["topic"], limit=limit)
        return news_radar.fetch_news_by_query(theme["query"], limit=limit)

    from modules import prefs

    ajustes = await asyncio.to_thread(prefs.get_all)
    curto, com_noticias = bool(ajustes.get("briefing_curto", True)), bool(ajustes.get("briefing_noticias", True))
    themes = news_themes()
    if not com_noticias:  # vale também para o completo (antes, "sem notícias" só mudava o curto)
        themes = []
    elif curto:  # poucas: uma manchete de cada um dos 2 primeiros temas
        themes = [{**t, "count": 1} for t in themes[:CURTO_NOTICIAS]]

    def ideas_from_google() -> None:
        # V9.5.6: o que foi anotado no app do Google Tarefas (lista "Ideias JARVIS") entra antes de ler os projetos
        from modules import google_tasks

        google_tasks.safe(google_tasks.pull)

    async def ideas_sync_capped() -> None:
        # o Google lento não atrasa o "bom dia": passou de 10 s, o briefing segue com o bloco do JARVIS
        try:
            await asyncio.wait_for(safe(ideas_from_google), timeout=10)
        except asyncio.TimeoutError:
            log.warning("Briefing: o Google Tarefas demorou; li o bloco de ideias do JARVIS.")

    weather_res, events, tri, _ideas_sync, *news_lists = await asyncio.gather(
        safe(_fetch_weather, settings.WEATHER_CITY),
        safe(calendar_events, default=[]),
        safe(email_triage.triage, default={"connected": False}),
        ideas_sync_capped(),
        *(safe(news_for, t, default=[]) for t in themes),
    )

    segments = []
    weather_seg = _weather_segment(weather_res)
    if weather_seg:
        segments.append(weather_seg)
    agenda_seg = _agenda_segment(now, events or [])
    segments.append(agenda_seg)
    upcoming_seg = _upcoming_segment(now, events or [])
    if upcoming_seg:
        segments.append(upcoming_seg)
    bills_seg = _bills_segment(now)
    if bills_seg:
        segments.append(bills_seg)
    pending_list = tasks.get_tasks(include_completed=False)
    for extra in (_focus_segment(pending_list), _ideas_segment(), _match_segment(now)):  # V9.5.6: projetos
        if extra:
            segments.append(extra)
    email_seg = _email_segment(tri or {"connected": False})
    segments.append(email_seg)
    for theme, items in zip(themes, news_lists):
        seg = _news_segment(theme, items or [])
        if seg:
            segments.append(seg)
    health_seg, readiness = _health_segment(health.load_telemetry())
    segments.append(health_seg)
    if curto:
        segments = _curto(segments, com_noticias)

    deviations = _deviations(now, weather_res)
    note = _day_note(now)
    from modules import phrases

    greeting = _saudacao("morning", now, nome_str)
    greeting += f" {note}" if note else ""
    if deviations:
        opening = f"Atenção a {len(deviations)} {'ponto' if len(deviations) == 1 else 'pontos'}"
        opening_sub = "; ".join(deviations)
        opening_speech = f"Antes do briefing, um aviso: {opening_sub}."
    else:
        opening = "Sem desvios relevantes"
        opening_sub = "dados consolidados desde ontem"
        opening_speech = phrases.pick(  # V6.5.3: varia
            "no_deviations", period="manhã" if now.hour < 12 else "tarde" if now.hour < 18 else "noite")

    pending = len(pending_list)
    upcoming = [i for i in agenda_seg["card"]["items"]
                if ":" in i["time"] and (_minutes_until(now, i["time"]) or 0) >= 0]
    first_task = (pending_list[0].get("texto") or "") if pending_list else ""
    closing = _closing(weather_seg["card"] if weather_seg else None, len(agenda_seg["card"]["items"]),
                       email_seg["card"]["to_act"], pending, first_task, upcoming[0] if upcoming else None)
    if curto:  # o conselho final repetia a tarefa e o compromisso ditos segundos antes
        closing = "Por enquanto é isso, senhor."

    # V9.6.2: Leitura JARVIS, de 1 a 3 observações cruzando o que o briefing já leu (nada inventado). Vai à parte
    # ("insight") e é falada por último, antes do conselho final; sem observação, o briefing termina como antes.
    from modules import leitura

    today_str = now.strftime("%Y-%m-%d")
    insight = leitura.segment(leitura.observations(
        now,
        agenda=agenda_seg["card"]["items"],
        reminders=[r for r in reminders.get_reminders(only_pending=True) if (r.get("data_hora") or "") <= f"{today_str} 23:59"],
        tasks=pending_list,
        email=email_seg["card"],
        weather=weather_seg["card"] if weather_seg else None,
        pessoal=_personal_notes(now, agenda_seg["card"]["items"], segments),
    )) if not curto else None  # V9.6.3: no curto, só a ordem de importância
    spoken = [*segments, insight] if insight else segments
    health_note = await _health_note()
    if health_note:  # quem fala parte por parte usa a abertura: a nota só existia no texto corrido e nunca era dita
        opening_speech = f"{opening_speech} {health_note}"
    speech = " ".join(p for p in [greeting, opening_speech, *(s["speech"] for s in spoken), closing] if p)
    used_tabs = {s["tab"] for s in spoken}
    return {
        "insight": insight,
        "health_note": health_note,
        "mode": "morning",
        "title": "BRIEFING",
        "greeting": greeting,
        "opening": opening,
        "opening_sub": opening_sub,
        "opening_speech": opening_speech,
        "segments": segments,
        "readiness": readiness,
        "closing": closing,
        "tabs": [t for t in TABS if t["id"] in used_tabs],
        "speech": speech,
    }


async def generate_daily_briefing() -> str:
    """Texto corrido do briefing (rota /api/briefing e telas sem a sequência de cards)."""
    try:
        return (await build_morning_briefing())["speech"]
    except Exception as exc:  # noqa: BLE001
        log.warning("Briefing em segmentos falhou, usando o resumo simples: %s", exc)
        return await _simple_daily_briefing()


async def _simple_daily_briefing() -> str:
    """Resumo da 4.2 (reserva caso o briefing em segmentos falhe)."""
    now = datetime.now()
    user_name = face.get_name()
    nome_str = f", {user_name}" if user_name else ""

    # 1. Saudação
    greeting = f"Bom dia{nome_str}! Hoje é {_date_line(now)}."

    # 2. Clima
    weather_part = ""
    try:
        from modules.tools import _fetch_weather
        w_data = await asyncio.to_thread(_fetch_weather, settings.WEATHER_CITY)
        if w_data and "data" in w_data:
            cur = w_data["data"].get("current", {})
            temp = cur.get("temperature_2m")
            if temp is not None:
                weather_part = f"Em {w_data['place']}, a temperatura atual é de {round(temp)} graus."
    except Exception as exc:  # noqa: BLE001
        log.warning("Falha ao obter clima para o resumo: %s", exc)

    # 3. Tarefas pendentes
    pendentes = tasks.get_tasks(include_completed=False)
    tasks_part = ""
    if pendentes:
        t_count = len(pendentes)
        tasks_part = f"Você tem {t_count} {'tarefa pendente' if t_count == 1 else 'tarefas pendentes'} na sua lista."
    else:
        tasks_part = "Sua lista de tarefas está em dia."

    # 4. Lembretes de hoje
    rems = reminders.get_reminders(only_pending=True)
    today_rems = []
    today_str = now.strftime("%Y-%m-%d")
    for r in rems:
        if r.get("data_hora", "").startswith(today_str):
            today_rems.append(r)

    rems_part = ""
    if today_rems:
        rems_part = f"Você tem {len(today_rems)} lembrete agendado para hoje."

    # 5. Destaque de notícias
    news_part = ""
    try:
        top_news = await asyncio.to_thread(news.fetch_top_news)
        if top_news:
            first_title = top_news[0]["title"]
            news_part = f"Nos destaques de hoje: {first_title}."
    except Exception as exc:  # noqa: BLE001
        log.warning("Falha ao obter notícias para o resumo: %s", exc)

    # Monta a fala final
    partes = [greeting, weather_part, tasks_part, rems_part, news_part, "Como posso te ajudar agora?"]
    return " ".join([p for p in partes if p]).strip()


def _tasks_segment(pending: list[dict]) -> dict:
    items = [{"text": t.get("texto", "")} for t in pending if t.get("texto")]
    card = {"kind": "tasks", "label": "TAREFAS · PENDENTES", "items": items[:4], "more": max(0, len(items) - 4),
            "total": len(items), "footer": "Lista de tarefas do JARVIS"}
    if not items:
        card.update(title="Tudo concluído", empty_text="Nenhuma tarefa pendente",
                    empty_sub="A lista fica limpa para amanhã")
        speech = "Todas as tarefas foram concluídas."
    else:
        card["title"] = f"{len(items)} pendente{'s' if len(items) != 1 else ''}"
        names = ", ".join(i["text"] for i in items[:2])
        more = f" e mais {len(items) - 2}" if len(items) > 2 else ""
        speech = (f"Ficaram {len(items)} {'tarefa pendente' if len(items) == 1 else 'tarefas pendentes'}: "
                  f"{names}{more}.")
    return {"tab": "tarefas", "progress": "Conferindo as tarefas do dia...", "speech": speech, "card": card}


def _tomorrow_weather_segment(result: dict | None) -> dict | None:
    if not result:
        return None
    from modules.tools import _WMO

    daily = result["data"].get("daily", {})

    def at(key):
        values = daily.get(key) or []
        return values[1] if len(values) > 1 else None

    t_min, t_max = at("temperature_2m_min"), at("temperature_2m_max")
    if t_min is None or t_max is None:
        return None
    desc = _WMO.get(at("weather_code"), "tempo variável")
    rain = at("precipitation_probability_max")
    card = {
        "kind": "weather",
        "label": "PANORAMA · CLIMA AMANHÃ",
        "icon": weather_icon(at("weather_code")),
        "tip": weather_tip(t_min, t_max, rain, at("weather_code")),
        "title": result["place"],
        "temperature": t_max,
        "description": desc,
        "minimum": t_min,
        "maximum": t_max,
        "apparent": None,
        "rain_probability": rain,
        "wind": None,
        "footer": "Open-Meteo · previsão para amanhã",
    }
    speech = f"Amanhã em {result['place']}: {desc}, entre {round(t_min)} e {round(t_max)} graus."
    if rain is not None and rain >= 50:
        speech += f" Chance de chuva de {round(rain)} por cento."
    return {"tab": "clima", "progress": "Lendo a previsão de amanhã...", "speech": speech, "card": card}


def _water_segment() -> dict | None:
    try:
        st = water.get_status()
    except Exception:  # noqa: BLE001
        return None
    liters = st["total_ml"] / 1000
    card = {"kind": "water", "label": "HIDRATAÇÃO · HOJE", "title": f"{_fmt(liters)} L de {_fmt(st['goal_ml'] / 1000)} L",
            "percentage": st["percentage"], "goal_reached": st["goal_reached"], "footer": "Registro de água do JARVIS"}
    if st["goal_reached"]:
        speech = "A meta de água do dia foi batida."
    else:
        speech = f"Você bebeu {_fmt(liters)} litros de água hoje, {st['percentage']} por cento da meta."
    return {"tab": "agua", "progress": "Somando a hidratação...", "speech": speech, "card": card}


def _today_notes(now: datetime) -> list[dict]:
    from modules import anotacoes  # noqa: PLC0415

    notes_path = anotacoes._PATH  # V4.5: notas do perfil ativo
    if not notes_path.exists():
        return []
    try:
        data = json.loads(notes_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        log.warning("Falha ao ler anotações para o resumo da noite: %s", exc)
        return []
    prefix = now.strftime("%d/%m")
    return [n for n in data if isinstance(n, dict) and n.get("quando", "").startswith(prefix)] if isinstance(data, list) else []


def _notes_segment(notes: list[dict]) -> dict | None:
    if not notes:
        return None
    # "quando" é gravado como "04/11 às 21:30" (tools.py)
    items = [{"time": n.get("quando", "").split("às")[-1].strip() or "—", "title": n.get("texto", ""), "location": ""}
             for n in notes if n.get("texto")]
    card = {"kind": "agenda", "label": "ANOTAÇÕES · HOJE", "title": f"{len(items)} anotaç{'ões' if len(items) != 1 else 'ão'}",
            "items": items[:4], "more": max(0, len(items) - 4), "footer": "Anotações por voz"}
    speech = (f"Você registrou {len(items)} {'anotação' if len(items) == 1 else 'anotações'} hoje. "
              f"A última: {items[-1]['title']}.")
    return {"tab": "notas", "progress": "Revisando as anotações...", "speech": speech, "card": card}


def _evening_closing(pending: int, tomorrow_items: list[dict], rain, has_alarm: bool = True) -> str:
    if tomorrow_items and tomorrow_items[0]["time"] < "09:00":
        if not has_alarm:
            # V5.3: começa cedo e não tem despertador: oferece marcar
            return (f"Amanhã começa cedo, às {tomorrow_items[0]['time']}, e não há despertador marcado. "
                    'Se quiser, diga "me acorda às" e o horário.')
        return f"Amanhã começa cedo, às {tomorrow_items[0]['time']}. Vale dormir um pouco antes hoje."
    if rain is not None and rain >= 60:
        return "Deixe o guarda-chuva separado para amanhã e descanse bem."
    if pending >= 3:
        return "Escolha agora a primeira tarefa de amanhã e deixe o resto para depois. Bom descanso."
    return "Desligue as telas um pouco antes de dormir. Bom descanso."


async def build_evening_briefing() -> dict:
    """V4.3: fechamento do dia em segmentos para o "boa noite" (mesmo formato do briefing da manhã)."""
    now = datetime.now()
    tomorrow = now + timedelta(days=1)
    user_name = face.get_name()
    nome_str = f", {user_name}" if user_name else ""

    from modules.tools import _fetch_weather

    async def safe(fn, *args, default=None):
        try:
            return await asyncio.to_thread(fn, *args)
        except Exception as exc:  # noqa: BLE001
            log.warning("Fechamento: falha em %s: %s", getattr(fn, "__name__", fn), exc)
            return default

    def calendar_events() -> list[dict]:
        return calendar_hub.upcoming_events(days=2, limit=15) if calendar_hub.connected() else []

    weather_res, events = await asyncio.gather(
        safe(_fetch_weather, settings.WEATHER_CITY),
        safe(calendar_events, default=[]),
    )
    pending = tasks.get_tasks(include_completed=False)

    segments = [_tasks_segment(pending)]
    agenda_seg = _agenda_segment(tomorrow, events or [], when="amanhã")
    segments.append(agenda_seg)
    alarm_seg = _alarm_segment(tomorrow)
    if alarm_seg:
        segments.append(alarm_seg)
    weather_seg = _tomorrow_weather_segment(weather_res)
    if weather_seg:
        segments.append(weather_seg)
    for seg in (_water_segment(), _notes_segment(_today_notes(now))):
        if seg:
            segments.append(seg)

    greeting = _saudacao("evening", now, nome_str)
    tomorrow_items = agenda_seg["card"]["items"]
    if not pending and not tomorrow_items:
        opening, opening_sub = "Dia encerrado sem pendências", "nada ficou para amanhã"
        opening_speech = "O dia está limpo: nenhuma tarefa pendente e nada marcado para amanhã."
    else:
        opening = "Fechamento do dia"
        opening_sub = f"{len(pending)} pendente{'s' if len(pending) != 1 else ''} · {len(tomorrow_items)} para amanhã"
        opening_speech = ""
    rain = weather_seg["card"]["rain_probability"] if weather_seg else None
    closing = _evening_closing(len(pending), tomorrow_items, rain, has_alarm=alarm_seg is not None)

    speech = " ".join(p for p in [greeting, opening_speech, *(s["speech"] for s in segments), closing] if p)
    used_tabs = {s["tab"] for s in segments}
    return {
        "mode": "evening",
        "title": "FECHAMENTO DO DIA",
        "greeting": greeting,
        "opening": opening,
        "opening_sub": opening_sub,
        "opening_speech": opening_speech,
        "segments": segments,
        "readiness": None,
        "closing": closing,
        "tabs": [t for t in EVENING_TABS if t["id"] in used_tabs],
        "speech": speech,
    }


async def generate_evening_briefing() -> str:
    """Texto corrido do fechamento do dia (telas sem a sequência de cards)."""
    try:
        return (await build_evening_briefing())["speech"]
    except Exception as exc:  # noqa: BLE001
        log.warning("Fechamento em segmentos falhou, usando o resumo simples: %s", exc)
        return await _simple_evening_briefing()


async def _simple_evening_briefing() -> str:
    """Gera um resumo de encerramento do dia (Boa noite com tarefas pendentes, lembretes de amanhã e anotações)."""
    now = datetime.now()
    user_name = face.get_name()
    nome_str = f", {user_name}" if user_name else ""

    # 1. Tarefas pendentes
    pendentes = tasks.get_tasks(include_completed=False)
    tasks_text = ""
    if pendentes:
        t_count = len(pendentes)
        titulos = [t.get("texto", "") for t in pendentes[:3] if t.get("texto")]
        lista_str = ", ".join(titulos)
        mais = f" e mais {t_count - 3}" if t_count > 3 else ""
        tasks_text = f"Ficaram {t_count} {'tarefa pendente' if t_count == 1 else 'tarefas pendentes'}: {lista_str}{mais}."
    
    # 2. Lembretes de amanhã
    tomorrow = now + timedelta(days=1)
    tomorrow_str = tomorrow.strftime("%Y-%m-%d")
    rems = reminders.get_reminders(only_pending=True)
    tomorrow_rems = [r for r in rems if r.get("data_hora", "").startswith(tomorrow_str)]
    rems_text = ""
    if tomorrow_rems:
        r_count = len(tomorrow_rems)
        titulos_r = [r.get("texto", "") for r in tomorrow_rems[:3] if r.get("texto")]
        rems_text = f"Para amanhã você tem {r_count} {'lembrete agendado' if r_count == 1 else 'lembretes agendados'}: {', '.join(titulos_r)}."

    # 3. Anotações de hoje
    from modules import anotacoes  # noqa: PLC0415

    notes_path = anotacoes._PATH  # V4.5: notas do perfil ativo
    today_prefix = now.strftime("%d/%m")
    today_notes = []
    if notes_path.exists():
        try:
            notes_data = json.loads(notes_path.read_text(encoding="utf-8"))
            if isinstance(notes_data, list):
                today_notes = [n for n in notes_data if n.get("quando", "").startswith(today_prefix)]
        except Exception as exc:  # noqa: BLE001
            log.warning("Falha ao ler anotações para o resumo da noite: %s", exc)

    notes_text = ""
    if today_notes:
        n_count = len(today_notes)
        textos_n = [n.get("texto", "") for n in today_notes[:3] if n.get("texto")]
        notes_text = f"Você registrou {n_count} {'anotação hoje' if n_count == 1 else 'anotações hoje'}: {'; '.join(textos_n)}."

    # 4. Caso o dia esteja totalmente limpo
    if not pendentes and not tomorrow_rems and not today_notes:
        return f"Boa noite{nome_str}. O dia está limpo: nenhuma tarefa pendente e nenhum lembrete para amanhã. Bom descanso."

    # 5. Montagem da fala com itens presentes
    partes = [
        f"Boa noite{nome_str}! Aqui está o fechamento do seu dia.",
        tasks_text if tasks_text else "Todas as tarefas foram concluídas.",
        rems_text if rems_text else "Nenhum lembrete para amanhã.",
        notes_text,
        "Tenha uma ótima noite e bom descanso!"
    ]
    return " ".join([p for p in partes if p]).strip()


# ---------------------------------------------------------------------- V6.5: "boa tarde"
AFTERNOON_TABS = [
    {"id": "agenda", "label": "Resto do dia"},
    {"id": "tarefas", "label": "Tarefas"},
    {"id": "clima", "label": "Clima"},
    {"id": "agua", "label": "Água"},
    {"id": "email", "label": "E-mails"},
    {"id": "noticias", "label": "Notícias"},
]


def _afternoon_closing(ahead: list[dict], pending: int, rain) -> str:
    parts = []
    if ahead:
        parts.append(f"O próximo compromisso é {ahead[0]['title']}, às {ahead[0]['time']}.")
    if pending:
        parts.append("Se der, vale riscar mais uma tarefa antes do fim do expediente.")
    if isinstance(rain, (int, float)) and rain >= 50:
        parts.append("E leve o guarda-chuva na volta.")
    return " ".join(parts) or "A tarde está tranquila. Qualquer coisa, é só chamar."


async def build_afternoon_briefing() -> dict:
    """V6.5: resumo da tarde ("boa tarde"): o que falta do dia, tarefas, clima, água, e-mails e notícias.

    Mesmo formato dos outros briefings (segmentos com cards), mais curto que o "bom dia".
    """
    now = datetime.now()
    user_name = face.get_name()
    nome_str = f", {user_name}" if user_name else ""

    async def safe(fn, *args, default=None):
        try:
            return await asyncio.to_thread(fn, *args)
        except Exception as exc:  # noqa: BLE001
            log.warning("Resumo da tarde: falha em %s: %s", getattr(fn, "__name__", fn), exc)
            return default

    from modules.tools import _fetch_weather

    def calendar_events() -> list[dict]:
        return calendar_hub.upcoming_events(days=1, limit=15) if calendar_hub.connected() else []

    def news_for(theme: dict) -> list[dict]:
        limit = max(3, int(theme.get("count") or 1) + 3)
        if theme.get("topic"):
            return news_radar.fetch_news_by_category(theme["topic"], limit=limit)
        return news_radar.fetch_news_by_query(theme["query"], limit=limit)

    themes = news_themes()
    weather_res, events, tri, *news_lists = await asyncio.gather(
        safe(_fetch_weather, settings.WEATHER_CITY),
        safe(calendar_events, default=[]),
        safe(email_triage.triage, default={"connected": False}),
        *(safe(news_for, t, default=[]) for t in themes),
    )

    segments = []
    agenda_seg = _agenda_segment(now, events or [], when="hoje")
    agenda_seg["card"]["label"] = "AGENDA · RESTO DO DIA"
    segments.append(agenda_seg)
    pending_list = tasks.get_tasks(include_completed=False)
    if pending_list:
        tasks_seg = _tasks_segment(pending_list)
        tasks_seg["speech"] = tasks_seg["speech"].replace("Ficaram", "Ainda falta" if len(pending_list) == 1 else "Ainda faltam", 1)
        tasks_seg["progress"] = "Conferindo o que falta fazer..."
        segments.append(tasks_seg)
    weather_seg = _weather_segment(weather_res)
    if weather_seg:
        segments.append(weather_seg)
    water_seg = _water_segment()
    if water_seg:
        segments.append(water_seg)
    email_seg = _email_segment(tri or {"connected": False})
    if (tri or {}).get("connected"):
        segments.append(email_seg)
    for theme, items in zip(themes, news_lists):
        seg = _news_segment(theme, items or [])
        if seg:
            segments.append(seg)

    greeting = _saudacao("afternoon", now, nome_str)
    ahead = [i for i in agenda_seg["card"]["items"]
             if ":" in i["time"] and (_minutes_until(now, i["time"]) or 0) >= 0]
    pending = len(pending_list)
    if not ahead and not pending:
        opening, opening_sub = "Tarde livre", "nada marcado e nenhuma tarefa pendente"
        opening_speech = "A tarde está livre: nada marcado e nenhuma tarefa pendente."
    else:
        opening = "Resumo da tarde"
        opening_sub = (f"{len(ahead)} compromisso{'s' if len(ahead) != 1 else ''} pela frente · "
                       f"{pending} tarefa{'s' if pending != 1 else ''}")
        opening_speech = ""
    rain = weather_seg["card"].get("rain_probability") if weather_seg else None
    closing = _afternoon_closing(ahead, pending, rain)

    speech = " ".join(p for p in [greeting, opening_speech, *(s["speech"] for s in segments), closing] if p)
    used_tabs = {s["tab"] for s in segments}
    return {
        "mode": "afternoon",
        "title": "RESUMO DA TARDE",
        "greeting": greeting,
        "opening": opening,
        "opening_sub": opening_sub,
        "opening_speech": opening_speech,
        "segments": segments,
        "readiness": None,
        "closing": closing,
        "tabs": [t for t in AFTERNOON_TABS if t["id"] in used_tabs],
        "speech": speech,
    }


async def generate_afternoon_briefing() -> str:
    """Texto corrido do resumo da tarde (telas sem a sequência de cards)."""
    try:
        return (await build_afternoon_briefing())["speech"]
    except Exception as exc:  # noqa: BLE001
        log.warning("Resumo da tarde em segmentos falhou, usando o resumo simples: %s", exc)
        return await _simple_daily_briefing()


def routine_mode(hour: int | None = None) -> str:
    """V6.5: o briefing da entrada/rotina acompanha a hora: de 12h às 18h, o resumo da tarde."""
    hour = datetime.now().hour if hour is None else hour
    return "afternoon" if 12 <= hour < 18 else "morning"


# V9.6.8: o cumprimento que já está sendo falado enquanto o resto é montado: quem monta usa o mesmo
_ja_dito: ContextVar[str] = ContextVar("jarvis_briefing_ola", default="")
TITULOS = {"morning": "BRIEFING", "afternoon": "RESUMO DA TARDE", "evening": "FECHAMENTO DO DIA"}


def _saudacao(mode: str, now: datetime, nome_str: str) -> str:
    """V6.5.3: a abertura varia."""
    from modules import phrases

    if _ja_dito.get():
        return _ja_dito.get()
    if mode == "evening":
        return phrases.pick("briefing_evening", who=nome_str, day=_date_line(now))
    festiva = _festiva(now, nome_str)
    if festiva:
        return festiva
    if mode == "afternoon":
        return phrases.pick("briefing_afternoon", who=nome_str, day=_date_line(now))
    if greeting_word(now) == "Bom dia":
        return phrases.pick("briefing_morning", who=nome_str, day=_date_line(now))
    return f"{greeting_word(now)}{nome_str}. Hoje é {_date_line(now)}."


def ola_ja(mode: str) -> str:
    """V9.6.8: o cumprimento, sem esperar clima, agenda e notícias (nada de rede aqui). "" = este espera ficar pronto: com visita
    ou em dia de festa, a saudação é outra e só se gasta quando o briefing inteiro existe."""
    now = datetime.now()
    nome = face.get_name()
    _ja_dito.set("")
    if _com_visita() or _festiva(now, ""):
        return ""
    ola = _saudacao(mode, now, f", {nome}" if nome else "")
    _ja_dito.set(ola)
    return ola


def esquecer_ola() -> None:
    _ja_dito.set("")


def _com_visita() -> bool:
    """Vale também no pedido liberado pelo rosto durante o Modo Família: quem está na sala ouve."""
    from modules import diario_saude

    return diario_saude.com_visita()


def build_for(mode: str):
    """Construtor do briefing de cada modo (morning | afternoon | evening)."""
    if _com_visita():
        return functools.partial(_briefing_da_visita, mode)
    return {"evening": build_evening_briefing, "afternoon": build_afternoon_briefing}.get(mode, build_morning_briefing)


def text_for(mode: str):
    if _com_visita():
        return functools.partial(para_visita, mode)
    return {"evening": generate_evening_briefing, "afternoon": generate_afternoon_briefing}.get(mode, generate_daily_briefing)
