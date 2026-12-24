"""V9.6.2: briefing no modelo do vídeo — prévia das notícias (imagem da página) e a Leitura JARVIS."""
import asyncio
from datetime import datetime

import pytest

from modules import leitura, news_preview, prefs

# ---------------------------------------------------------------- prévia das notícias

PAGE = """<html><head>
<meta property="og:title" content="Chips novos">
<meta content="/img/capa.jpg" property="og:image">
<meta name="twitter:image" content="https://cdn.exemplo.com.br/tw.jpg">
</head><body>...</body></html>"""

BING_RSS = b"""<?xml version="1.0" encoding="utf-8"?><rss version="2.0" xmlns:News="https://www.bing.com/news"><channel>
<item><title>Chips novos prometem dobrar a autonomia de notebooks</title>
<link>http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url=https%3a%2f%2foutro.com.br%2fchips&amp;mkt=pt-br</link>
<News:Image>http://www.bing.com/th?id=OUTRO&amp;pid=News</News:Image></item>
<item><title>Nova geracao de chips promete dobrar autonomia de notebooks</title>
<link>http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url=https%3a%2f%2fwww.tecmundo.com.br%2fchips-novos&amp;mkt=pt-br</link>
<News:Image>http://www.bing.com/th?id=TEC&amp;pid=News</News:Image></item>
<item><title>Futebol: resultado da rodada</title>
<link>http://www.bing.com/news/apiclick.aspx?url=https%3a%2f%2fge.globo.com%2fx</link></item>
</channel></rss>"""

HEADLINE = "Nova geração de chips promete dobrar autonomia de notebooks"
GOOGLE_LINK = "https://news.google.com/rss/articles/CBMiabc?oc=5"


def test_page_image_prefers_og_and_resolves_relative():
    assert news_preview.page_image(PAGE, "https://www.tecmundo.com.br/materia") == "https://www.tecmundo.com.br/img/capa.jpg"
    only_tw = '<meta name="twitter:image" content="https://cdn.exemplo.com.br/tw.jpg">'
    assert news_preview.page_image(only_tw) == "https://cdn.exemplo.com.br/tw.jpg"


def test_page_image_ignores_google_logo_and_unsafe():
    google = '<meta property="og:image" content="https://news.google.com/logo.png">'
    assert news_preview.page_image(google) == ""
    assert news_preview.page_image('<meta property="og:image" content="http://192.168.0.10/a.jpg">') == ""
    assert news_preview.page_image("<html>sem meta</html>") == ""


@pytest.mark.parametrize("url,ok", [
    ("https://g1.globo.com/a", True),
    ("http://localhost:8000/x", False),
    ("http://127.0.0.1/x", False),
    ("http://10.0.0.5/x", False),
    ("http://roteador/x", False),
    ("file:///c:/x", False),
    ("https://user:pw@site.com/x", False),
    ("javascript:alert(1)", False),
])
def test_safe_url(url, ok):
    assert news_preview.safe_url(url) is ok


def test_same_headline():
    assert news_preview.same_headline(HEADLINE, "Nova geracao de chips promete dobrar autonomia de notebooks - Tecmundo")
    assert not news_preview.same_headline(HEADLINE, "Futebol: resultado da rodada")


def test_bing_lookup_prefers_the_source_site(monkeypatch):
    monkeypatch.setattr(news_preview.http_client, "get_bytes", lambda *a, **k: BING_RSS)
    hit = news_preview.bing_lookup(HEADLINE, "tecmundo.com.br")
    assert hit["url"] == "https://www.tecmundo.com.br/chips-novos"
    assert hit["thumb"].startswith("https://www.bing.com/th?id=TEC")
    # sem a fonte, fica a primeira manchete parecida
    assert news_preview.bing_lookup(HEADLINE)["url"] == "https://outro.com.br/chips"


def test_preview_google_link_goes_through_bing_and_page(monkeypatch):
    monkeypatch.setattr(news_preview.http_client, "get_bytes", lambda *a, **k: BING_RSS)
    pages = []

    def fake_page(url):
        pages.append(url)
        return PAGE

    monkeypatch.setattr(news_preview, "_fetch_page", fake_page)
    info = news_preview.preview(GOOGLE_LINK, HEADLINE, "www.tecmundo.com.br")
    assert info == {"article_url": "https://www.tecmundo.com.br/chips-novos", "image": "https://www.tecmundo.com.br/img/capa.jpg"}
    assert pages == ["https://www.tecmundo.com.br/chips-novos"]
    # cache: a mesma notícia não é buscada de novo
    news_preview.preview(GOOGLE_LINK, HEADLINE, "www.tecmundo.com.br")
    assert len(pages) == 1


def test_preview_uses_rss_thumb_when_page_fails(monkeypatch):
    monkeypatch.setattr(news_preview.http_client, "get_bytes", lambda *a, **k: BING_RSS)

    def boom(url):
        raise TimeoutError("lento")

    monkeypatch.setattr(news_preview, "_fetch_page", boom)
    info = news_preview.preview(GOOGLE_LINK, HEADLINE, "tecmundo.com.br")
    assert info["image"].startswith("https://www.bing.com/th?id=TEC")


def test_preview_direct_link_skips_bing(monkeypatch):
    def no_bing(*a, **k):
        raise AssertionError("não devia buscar no Bing")

    monkeypatch.setattr(news_preview.http_client, "get_bytes", no_bing)
    monkeypatch.setattr(news_preview, "_fetch_page", lambda url: PAGE)
    info = news_preview.preview("https://www.tecmundo.com.br/materia", HEADLINE)
    assert info["image"] == "https://www.tecmundo.com.br/img/capa.jpg"


class _Resp:
    def __init__(self, url, status=200, location="", body=b"<meta property='og:image' content='https://a.com/x.jpg'>"):
        self.url, self.status_code, self.body = url, status, body
        self.headers = {"content-type": "text/html", **({"location": location} if location else {})}
        self.is_redirect = bool(location)
        self.encoding = "utf-8"

    def raise_for_status(self):
        return None

    def iter_content(self, size):
        yield self.body

    def close(self):
        return None


def test_fetch_page_never_follows_redirect_to_internal_network(monkeypatch):
    asked = []

    def fake_request(method, url, **kw):
        asked.append(url)
        assert kw["allow_redirects"] is False and kw["timeout"] <= news_preview.REQUEST_TIMEOUT_S
        return _Resp(url, 302, location="http://192.168.0.1/admin")

    monkeypatch.setattr(news_preview.http_client, "request", fake_request)
    with pytest.raises(ValueError):
        news_preview._fetch_page("https://site.com.br/a")
    assert asked == ["https://site.com.br/a"]


def test_fetch_page_follows_public_redirect(monkeypatch):
    def fake_request(method, url, **kw):
        if url == "https://site.com.br/a":
            return _Resp(url, 301, location="/b")
        return _Resp(url)

    monkeypatch.setattr(news_preview.http_client, "request", fake_request)
    assert "og:image" in news_preview._fetch_page("https://site.com.br/a")


def test_attach_only_single_headline_cards_and_keeps_card_on_failure(monkeypatch):
    calls = []

    def fake_preview(link, headline, source_host):
        calls.append(headline)
        if headline == "falha":
            raise RuntimeError("fora do ar")
        return {"image": "https://a.com/x.jpg", "article_url": "https://a.com/m"}

    monkeypatch.setattr(news_preview, "preview", fake_preview)
    single = {"kind": "news", "headline": "Uma manchete", "link": GOOGLE_LINK, "domain": "a.com"}
    multi = {"kind": "news", "headline": "Lista", "items": [{"title": "a"}, {"title": "b"}]}
    broken = {"kind": "news", "headline": "falha", "link": GOOGLE_LINK}
    other = {"kind": "weather"}
    n = asyncio.run(news_preview.attach([single, multi, broken, other]))
    assert n == 1
    assert single["image"] == "https://a.com/x.jpg" and single["article_url"] == "https://a.com/m"
    assert "image" not in multi and "image" not in broken
    assert calls == ["Uma manchete", "falha"]


def test_attach_respects_total_budget(monkeypatch):
    import time

    monkeypatch.setattr(news_preview, "preview", lambda *a: time.sleep(1) or {"image": "https://a.com/x.jpg"})
    card = {"kind": "news", "headline": "Lenta", "link": GOOGLE_LINK}
    start = time.monotonic()
    assert asyncio.run(news_preview.attach([card], budget=0.2)) == 0
    assert time.monotonic() - start < 1.5


def test_briefing_flow_attaches_previews_in_background(monkeypatch):
    """A prévia não atrasa o começo: o briefing fala enquanto ela chega, e a imagem vai junto no passo da notícia."""
    from core import briefing_flow, runtime, speech

    sent: list[dict] = []
    monkeypatch.setattr(news_preview, "ENABLED", True)
    monkeypatch.setattr(news_preview, "preview", lambda *a: {"image": "https://a.com/x.jpg", "article_url": "https://a.com/m"})

    async def fake_broadcast(msg):
        sent.append(msg)

    async def fake_speak(text, **_kw):
        await asyncio.sleep(0.05)
        return True

    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    monkeypatch.setattr(speech, "speak", fake_speak)
    monkeypatch.setattr(briefing_flow.prefs, "is_silent_mode", lambda: False)
    monkeypatch.setattr(briefing_flow.tts_module, "prefetch", lambda *a, **k: 0)

    class _Musica:
        async def wait_pause(self):
            return None

        async def wait_ready(self, say=None):
            return None

        async def finish(self, canceled):
            return None

    news = {"kind": "news", "title": "Tecnologia", "headline": HEADLINE, "link": GOOGLE_LINK, "domain": "a.com"}
    insight = leitura.segment([{"icon": "✉", "title": "5 e-mails para agir", "text": "5 e-mails pedem uma ação sua."}])
    data = {"mode": "morning", "title": "BRIEFING", "tabs": [], "greeting": "Bom dia.", "opening_speech": "",
            "opening": "Sem desvios", "opening_sub": "", "readiness": None, "closing": "Hoje, foco.", "speech": "",
            "segments": [{"tab": "clima", "progress": "", "card": {"kind": "weather"}, "speech": "Sol."},
                         {"tab": "noticias", "progress": "", "card": news, "speech": "Chips."}],
            "insight": insight}
    asyncio.run(briefing_flow.run_sequence("bom dia", 0, data, 10, music=_Musica()))
    steps = [m for m in sent if m["type"] == "briefing_step"]
    start = next(m for m in sent if m["type"] == "briefing_start")
    assert start["total"] == 3 and start["plan"][-1]["kind"] == "insight"
    assert [s["card"]["kind"] for s in steps] == ["weather", "news", "insight"]  # a Leitura é a última parte
    assert steps[1]["card"]["image"] == "https://a.com/x.jpg"
    end = next(m for m in sent if m["type"] == "briefing_end")
    assert end["cards"][-1]["label"] == "LEITURA JARVIS"


# ---------------------------------------------------------------- Leitura JARVIS

NOW = datetime(2026, 12, 3, 9, 0)


def test_pending_payment_today_is_the_first_note():
    notes = leitura.observations(NOW, reminders=[{"texto": "pagar o plano de saúde", "data_hora": "2026-12-03 18:00"}])
    assert notes[0]["title"] == "Pagamento pendente"
    assert notes[0]["text"] == "O lembrete pagar o plano de saúde está marcado para hoje, às 18:00, e ainda pendente."


def test_late_reminder_is_not_repeated_when_it_is_the_payment():
    notes = leitura.observations(NOW, reminders=[{"texto": "pagar boleto", "data_hora": "2026-12-03 08:00"},
                                                 {"texto": "ligar para a Ana", "data_hora": "2026-12-03 08:30"}])
    assert [n["title"] for n in notes] == ["Pagamento pendente", "Lembrete atrasado"]
    assert "ligar para a Ana" in notes[1]["text"] and "08:30" in notes[1]["text"]


def test_conflict_and_rain_with_an_outing():
    agenda = [{"time": "10:00", "title": "Dentista", "location": "Rua A, 10"},
              {"time": "10:00", "title": "Reunião", "location": "Google Meet"},
              {"time": "15:00", "title": "Banco", "location": "Centro"}]
    notes = leitura.observations(NOW, agenda=agenda, weather={"rain_probability": 70})
    assert notes[0]["text"] == "Há dois compromissos às 10:00: Dentista e Reunião."
    assert notes[1]["title"] == "Chuva e saída marcada" and "Dentista às 10:00" in notes[1]["text"]


def test_rain_ignores_online_and_past_and_low_chance():
    online = [{"time": "10:00", "title": "Reunião", "location": "Zoom"}]
    past = [{"time": "07:00", "title": "Academia", "location": "Smart Fit"}]
    assert leitura.observations(NOW, agenda=online, weather={"rain_probability": 90}) == []
    assert leitura.observations(NOW, agenda=past, weather={"rain_probability": 90}) == []
    assert leitura.observations(NOW, agenda=[{"time": "10:00", "title": "X", "location": "Centro"}],
                                weather={"rain_probability": 20}) == []


def test_emails_need_three_and_a_connected_box():
    card = {"connected": True, "to_act": 5, "items": [{"sender": "Stripe"}, {"sender": "Santander"}]}
    assert leitura.observations(NOW, email=card)[0]["text"] == "5 e-mails pedem uma ação sua, a começar por Stripe."
    assert leitura.observations(NOW, email={**card, "to_act": 2}) == []
    assert leitura.observations(NOW, email={**card, "connected": False}) == []


def test_at_most_three_and_no_invention():
    agenda = [{"time": "10:00", "title": "A", "location": "Rua"}, {"time": "10:00", "title": "B", "location": "Rua"}]
    notes = leitura.observations(
        NOW, agenda=agenda, weather={"rain_probability": 80},
        reminders=[{"texto": "pagar a luz", "data_hora": "2026-12-03 20:00"}, {"texto": "x", "data_hora": "2026-12-02 08:00"}],
        email={"connected": True, "to_act": 4, "items": []})
    assert len(notes) == 3
    assert leitura.observations(NOW) == []
    assert leitura.segment([]) is None


def test_segment_speech_is_short_and_butler():
    one = leitura.segment([{"icon": "$", "title": "Pagamento pendente", "text": "O lembrete pagar a luz está marcado para hoje."}])
    assert one["card"]["kind"] == "insight" and one["card"]["title"] == "Pagamento pendente"
    assert one["speech"] == "Uma observação, senhor. O lembrete pagar a luz está marcado para hoje."
    two = leitura.segment([{"icon": "a", "title": "A", "text": "Primeiro fato."}, {"icon": "b", "title": "B", "text": "Segundo fato."}])
    assert two["card"]["title"] == "Observações do dia" and two["card"]["chip"] == "2 observações"
    assert two["speech"] == "Duas observações, senhor. Primeira: Primeiro fato. Segunda: Segundo fato."
    assert "*" not in two["speech"]


def test_morning_briefing_brings_the_reading(monkeypatch, isolated_data):
    """O "bom dia" de verdade: a Leitura vem à parte (os segmentos não mudam) e entra na fala, antes do conselho."""
    from modules import briefing, email_triage, google_calendar, health, news_radar, reminders, tasks, tools

    weather = {"place": "Maragogi", "data": {"current": {"temperature_2m": 26.0, "weather_code": 61},
                                             "daily": {"temperature_2m_min": [23.0], "temperature_2m_max": [28.0],
                                                       "precipitation_probability_max": [70]}}}
    today = datetime.now().strftime("%Y-%m-%d")
    prefs.update({"briefing_curto": False})  # V9.6.3: a Leitura é do briefing completo
    monkeypatch.setattr(tools, "_fetch_weather", lambda city: weather)
    monkeypatch.setattr(google_calendar, "connected", lambda: False)
    monkeypatch.setattr(email_triage, "configured", lambda: False)
    monkeypatch.setattr(news_radar, "fetch_news_by_category", lambda *a, **k: [])
    monkeypatch.setattr(news_radar, "fetch_news_by_query", lambda *a, **k: [])
    monkeypatch.setattr(reminders, "get_reminders",
                        lambda only_pending=True: [{"texto": "pagar o plano de saúde", "data_hora": f"{today} 23:58"}])
    monkeypatch.setattr(tasks, "get_tasks", lambda include_completed=False: [])
    monkeypatch.setattr(health, "load_telemetry", lambda: {})
    data = asyncio.run(briefing.build_morning_briefing())
    assert data["segments"][-1]["card"]["kind"] == "health"  # os segmentos de antes continuam iguais
    assert data["insight"]["card"]["title"] == "Pagamento pendente"
    assert "leitura" in [t["id"] for t in data["tabs"]]
    speech = data["speech"]
    assert speech.index("Uma observação, senhor.") < speech.index(data["closing"])


def test_morning_briefing_without_notes_has_no_reading(monkeypatch, isolated_data):
    from modules import briefing, email_triage, google_calendar, health, news_radar, reminders, tasks, tools

    monkeypatch.setattr(tools, "_fetch_weather", lambda city: None)
    monkeypatch.setattr(google_calendar, "connected", lambda: False)
    monkeypatch.setattr(email_triage, "configured", lambda: False)
    monkeypatch.setattr(news_radar, "fetch_news_by_category", lambda *a, **k: [])
    monkeypatch.setattr(news_radar, "fetch_news_by_query", lambda *a, **k: [])
    monkeypatch.setattr(reminders, "get_reminders", lambda only_pending=True: [])
    monkeypatch.setattr(tasks, "get_tasks", lambda include_completed=False: [])
    monkeypatch.setattr(health, "load_telemetry", lambda: {})
    data = asyncio.run(briefing.build_morning_briefing())
    assert data["insight"] is None
    assert "leitura" not in [t["id"] for t in data["tabs"]]
