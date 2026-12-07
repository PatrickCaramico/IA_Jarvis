"""V9.6.2: Modo Torcedor com dado atual e escalação só a oficial (problemas vistos em 06/12/2026).

1. Às 20:38 o cartão do bloqueio ainda dizia "HOJE · 16:00 · Grêmio x Palmeiras · Em 1h 19min": o jogo tinha acabado
   (Grêmio 1 x 2 Palmeiras) e o backend sabia, mas a central ficou parada. Aqui: o backend diz quando consultou a fonte
   (`updated_at`), marca placar estimado (`estimated`), troca o jogo encerrado pelo próximo e reconsulta a agenda de
   hora em hora no dia do jogo. A contagem na tela é calculada na central (frontend/src/utils/fanClock.js).
2. Às 14:01 a skill falou a escalação PROVÁVEL que o ge já mostrava. Aqui: só `squads.isConfirmed = true` vale.

Nada de internet: as páginas do ge são trechos reais salvos em tests/fixtures/ge/ e o relógio é falso.
"""
import asyncio
import copy
import json
from datetime import date, datetime
from pathlib import Path

import pytest

import skills.escalacao as esc
from core.skills import registry, router
from modules import prefs, sports_provider
from modules.sports_provider import SP_TZ

FIX = Path(__file__).parent / "fixtures" / "ge"
GREMIO = (FIX / "jogo_gremio_palmeiras.html").read_text(encoding="utf-8")       # oficial (isConfirmed = true)
CORITIBA = (FIX / "jogo_palmeiras_coritiba.html").read_text(encoding="utf-8")   # provável (isConfirmed = false)
AGENDA = (FIX / "agenda_palmeiras.html").read_text(encoding="utf-8")
GREMIO_URL = "https://ge.globo.com/futebol/copa-do-brasil/jogo/06-12-2026/gremio-palmeiras.ghtml"
DAY = date(2026, 12, 6)
BEFORE = datetime(2026, 12, 6, 14, 1, tzinfo=SP_TZ)  # quando o usuário perguntou
MATCH = {"id": "espn_401", "opponent": "Grêmio", "date": "2026-12-06T16:00:00-03:00", "time_known": True,
         "is_match_day": True, "status": "scheduled"}


def run(coro):
    return asyncio.run(coro)


def _edit(page: str, mutate) -> str:
    start = page.index("transmission:") + len("transmission:")
    raw = page[start:].lstrip()
    obj, end = json.JSONDecoder().raw_decode(raw)
    obj = copy.deepcopy(obj)
    mutate(obj)
    return page[:start] + " " + json.dumps(obj, ensure_ascii=False) + raw[end:]


def _probable_gremio() -> str:
    """A mesma página do Grêmio antes da confirmação: mesma lista, isConfirmed = false (como o ge faz)."""
    return _edit(GREMIO, lambda o: o["match"]["squads"].update(isConfirmed=False))


class Ge:
    def __init__(self):
        self.page = GREMIO
        self.calls = []

    def get(self, url, ttl=0):
        self.calls.append(url)
        if "agenda-de-jogos" in url:
            return AGENDA
        if url == GREMIO_URL:
            return self.page
        raise esc.GeError(f"404 {url}")


@pytest.fixture
def ge(real_skills, monkeypatch):
    fake = Ge()
    fake.announced = []
    monkeypatch.setattr(esc, "_get_html", fake.get)
    monkeypatch.setattr(esc, "_today_match", lambda team_id: dict(MATCH))
    monkeypatch.setattr(esc, "_now", lambda: BEFORE)

    async def announce(team, lineup):
        fake.announced.append(lineup)

    monkeypatch.setattr(esc, "_announce", announce)
    esc._last_check.clear()
    prefs.update({"fan_mode_enabled": True, "fan_team": "palmeiras"})
    yield fake
    esc._last_check.clear()


# ------------------------------------------------------------------ escalação: oficial x provável
def test_official_page_from_ge():
    lineup = esc.parse_lineup(GREMIO, "palmeiras", "Palmeiras")
    assert lineup["official"] is True
    assert lineup["home"] is False and lineup["opponent"] == "Grêmio" and lineup["hour"] == "16:00"
    assert lineup["formation"] == "3-4-3" and lineup["coach"] == "Abel Ferreira"
    names = [p["name"] for p in lineup["starters"]]
    assert names[0] == "Carlos Miguel" and names[-1] == "Arias" and len(names) == 11
    assert len(lineup["bench"]) == 12


def test_probable_page_is_not_official():
    assert esc.parse_lineup(CORITIBA, "palmeiras", "Palmeiras")["official"] is False


def test_missing_flag_is_not_official(caplog):
    page = _edit(GREMIO, lambda o: o["match"]["squads"].pop("isConfirmed"))
    with caplog.at_level("WARNING", logger="jarvis.skills.escalacao"):
        assert esc.parse_lineup(page, "palmeiras", "Palmeiras")["official"] is False
    assert "isconfirmed" in caplog.text.lower()


def test_voice_official(ge):
    res = run(router.try_fast_path("qual a escalação do Palmeiras?"))
    assert res.speech.startswith("O Palmeiras vai de 3-4-3: Carlos Miguel;")
    data = res.cards[0]["data"]
    assert data["tag"] == "ESCALAÇÃO OFICIAL · PALMEIRAS" and data["source"].endswith("ge · confirmada")


def test_voice_probable_says_not_out_and_no_names(ge):
    ge.page = _probable_gremio()
    res = run(router.try_fast_path("qual a escalação do Palmeiras?"))
    assert res.speech == "A escalação oficial ainda não saiu, senhor. Eu aviso quando sair."
    assert not res.cards and not res.data
    assert "Carlos Miguel" not in res.speech
    assert not esc.already_announced("palmeiras", DAY)


def test_watcher_waits_for_official(ge):
    ge.page = _probable_gremio()
    assert run(esc.check_once(BEFORE)) == "not_yet" and ge.announced == []
    esc._last_check.clear()  # 5 min depois o ge confirmou
    ge.page = GREMIO
    assert run(esc.check_once(BEFORE)) == "out"
    assert len(ge.announced) == 1 and ge.announced[0]["official"] is True


def test_check_reports_probable():
    from unittest import mock

    with mock.patch.object(esc, "_get_html", lambda url, ttl=0: AGENDA if "agenda" in url else _probable_gremio()):
        got = esc.check("palmeiras", DAY, "Grêmio")
    assert got["status"] == "not_yet" and got["probable"] is True and "lineup" not in got


# ------------------------------------------------------------------ escalação do Palmeiras nunca vai para a IA
@pytest.mark.parametrize("phrase,args", [
    ("escalação do Palmeiras", {"clube": "palmeiras"}),
    ("escalação do Palmeiras contra o Grêmio", {"clube": "palmeiras"}),
    ("me passa a escalação oficial do Verdão pro jogo de hoje", {"clube": "palmeiras"}),
    ("pesquisa a escalação do Palmeiras", {"clube": "palmeiras"}),
    ("quem são os titulares do Palmeiras hoje", {"clube": "palmeiras"}),
    ("escalação do jogo de hoje do Palmeiras", {"clube": "palmeiras"}),
    ("a escalação oficial já saiu?", {}),
    ("qual vai ser a escalação do jogo de hoje", {}),
])
def test_phrases_go_to_skill(ge, phrase, args):
    sk, got = registry.match(router._norm(phrase), phrase)
    assert sk.name == "escalacao_time" and got == args


@pytest.mark.parametrize("phrase", [
    "escalação do Flamengo contra o Palmeiras",
    "qual a escalação do São Paulo",
    "como está o jogo do palmeiras",
    "fui escalado para trabalhar no sábado",
])
def test_phrases_not_captured(ge, phrase):
    found = registry.match(router._norm(phrase), phrase)
    assert found is None or found[0].name != "escalacao_time"


def test_lineup_phrase_answered_without_ai(ge, monkeypatch):
    from services import llm_orchestrator

    def no_ai(*a, **k):
        raise AssertionError("a escalação do Palmeiras não pode ir para a IA")

    for name in ("ask", "ask_web"):
        if hasattr(llm_orchestrator, name):
            monkeypatch.setattr(llm_orchestrator, name, no_ai)
    ge.page = _probable_gremio()
    res = run(router.try_fast_path("escalação do Palmeiras contra o Grêmio"))
    assert res is not None and res.speech.startswith("A escalação oficial ainda não saiu")


# ------------------------------------------------------------------ jogo do dia: atual, encerrado, próximo
def _cache_with(tmp_matches, fetched_at):
    sports_provider.save_fan_cache({"schedule": {"palmeiras": {"fetched_at": fetched_at, "source": "espn",
                                                               "matches": tmp_matches}}})


def _gremio(**extra):
    return {"id": "espn_401", "espn_event_id": "401", "opponent": "Grêmio", "competition": "Copa do Brasil",
            "date": "2026-12-06T16:00:00-03:00", "time_known": True, "venue": "Arena BRB Mané Garrincha",
            "home_away": "away", "status": "scheduled", "score": {"home": 0, "away": 0}, "minute": None, **extra}


TOLUCA = {"id": "espn_402", "espn_event_id": "402", "opponent": "Toluca", "competition": "FIFA Intercontinental Cup",
          "date": "2026-12-09T14:00:00-03:00", "time_known": True, "venue": "", "home_away": "home",
          "status": "scheduled", "score": {"home": 0, "away": 0}, "minute": None}


@pytest.fixture
def clock(monkeypatch):
    box = {}
    monkeypatch.setattr(sports_provider, "_now_sp", lambda: box["now"])
    return box


def at(h, m=0):
    return datetime(2026, 12, 6, h, m, tzinfo=SP_TZ)


def test_finished_shows_score_then_gives_way(clock):
    _cache_with([_gremio(status="finished", minute="Fim", score={"home": 1, "away": 2},
                         live_checked_at="2026-12-06T18:20:00-03:00"), TOLUCA], "2026-12-06T16:16:00-03:00")
    clock["now"] = at(18, 30)
    m = sports_provider.get_current_or_next_match("palmeiras")
    assert m["status"] == "finished" and m["score"] == {"home": 1, "away": 2} and m["estimated"] is False
    assert m["updated_at"] == "2026-12-06T18:20:00-03:00"  # a última leitura do placar
    clock["now"] = at(20, 38)  # o horário do print: o encerrado já deu lugar ao próximo
    m = sports_provider.get_current_or_next_match("palmeiras")
    assert m["opponent"] == "Toluca" and m["is_match_day"] is False and m["status"] == "scheduled"


def test_stale_score_is_marked_estimated(clock):
    # ESPN fora: o cache parou antes do jogo. O backend estima "ao vivo", mas avisa que é estimativa.
    _cache_with([_gremio(live_checked_at="2026-12-06T15:30:00-03:00"), TOLUCA], "2026-12-06T14:00:00-03:00")
    clock["now"] = at(16, 40)
    m = sports_provider.get_current_or_next_match("palmeiras")
    assert m["status"] == "live" and m["estimated"] is True
    assert m["updated_at"] == "2026-12-06T15:30:00-03:00"


def test_lineup_still_today_after_card_moved(clock):
    _cache_with([_gremio(status="finished", minute="Fim", score={"home": 1, "away": 2}), TOLUCA],
                "2026-12-06T16:16:00-03:00")
    clock["now"] = at(21, 0)
    got = esc._today_match("palmeiras")
    assert got and got["opponent"] == "Grêmio" and got["is_match_day"] is True


def test_schedule_rechecked_hourly_on_match_day(clock, monkeypatch):
    calls = []
    monkeypatch.setattr(sports_provider, "_fetch_espn_schedule", lambda tid: calls.append(tid) or [_gremio(), TOLUCA])
    monkeypatch.setattr(sports_provider, "_fetch_espn_live", lambda m, tid: None)
    monkeypatch.setattr(sports_provider, "_fetch_google_matchday", lambda team: {"match_today": True, "articles": 3,
                                                                                 "opponent": "Grêmio"})
    _cache_with([_gremio(), TOLUCA], "2026-12-06T10:00:00-03:00")
    clock["now"] = at(11, 30)  # 1h30 depois: no dia do jogo já reconsulta (antes esperava 6 h)
    sports_provider.refresh("palmeiras")
    assert len(calls) == 1
    clock["now"] = at(11, 50)  # 20 min depois: ainda vale
    sports_provider.refresh("palmeiras")
    assert len(calls) == 1


def test_schedule_six_hours_on_other_days(clock, monkeypatch):
    calls = []
    monkeypatch.setattr(sports_provider, "_fetch_espn_schedule", lambda tid: calls.append(tid) or [TOLUCA])
    monkeypatch.setattr(sports_provider, "_fetch_google_matchday", lambda team: {"match_today": False, "articles": 0,
                                                                                 "opponent": None})
    _cache_with([TOLUCA], "2026-12-07T08:00:00-03:00")
    clock["now"] = datetime(2026, 12, 7, 10, 0, tzinfo=SP_TZ)
    sports_provider.refresh("palmeiras")
    assert calls == []
    clock["now"] = datetime(2026, 12, 7, 14, 30, tzinfo=SP_TZ)
    sports_provider.refresh("palmeiras")
    assert calls == [2029]  # id do Palmeiras na ESPN


def test_fan_route_sends_updated_at(clock, monkeypatch):
    from routes import fan

    monkeypatch.setattr(sports_provider, "refresh", lambda team_id, force=False: {})
    _cache_with([_gremio(), TOLUCA], "2026-12-06T13:00:00-03:00")
    clock["now"] = at(14, 41)
    out = run(fan.get_fan_match())
    assert out["match"]["updated_at"] == "2026-12-06T13:00:00-03:00"
    assert out["match"]["date"] == "2026-12-06T16:00:00-03:00"  # a central calcula a contagem a partir daqui
    assert out["upcoming"][0]["opponent"] == "Toluca"
