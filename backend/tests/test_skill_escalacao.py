"""V9.6.2: skill da escalação (Modo Torcedor, ge.globo.com).

Nada de internet: a agenda e a página do jogo são trechos reais do ge salvos em tests/fixtures/ge/ (Palmeiras x
Coritiba, 02/12/2026). O jogo do dia do Modo Torcedor e o relógio são falsos.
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

FIX = Path(__file__).parent / "fixtures" / "ge"
AGENDA = (FIX / "agenda_palmeiras.html").read_text(encoding="utf-8")
PAGE = (FIX / "jogo_palmeiras_coritiba.html").read_text(encoding="utf-8")
GAME_URL = "https://ge.globo.com/sp/futebol/brasileirao-serie-a/jogo/02-12-2026/palmeiras-coritiba.ghtml"
DAY = date(2026, 12, 2)
NOW = datetime(2026, 12, 2, 20, 30, tzinfo=sports_provider.SP_TZ)  # 1 h antes do jogo (21h30)
MATCH = {"id": "espn_1", "opponent": "Coritiba", "date": "2026-12-02T21:30:00-03:00", "time_known": True,
         "is_match_day": True, "status": "scheduled"}


def run(coro):
    return asyncio.run(coro)


def page_without_lineup() -> str:
    """A mesma página antes da escalação: o ge deixa lineUp vazio."""
    return PAGE.replace('"lineUp":[', '"lineUp_ainda_nao":[')


def page_with(mutate) -> str:
    """Troca o JSON da transmissão da página salva (ex.: pôr reservas)."""
    start = PAGE.index("transmission:") + len("transmission:")
    raw = PAGE[start:].lstrip()
    obj, end = json.JSONDecoder().raw_decode(raw)
    obj = copy.deepcopy(obj)
    mutate(obj)
    head = PAGE[:start] + " "
    return head + json.dumps(obj, ensure_ascii=False) + raw[end:]


def _confirm(obj):
    obj["match"]["squads"]["isConfirmed"] = True


# V9.6.2: a página salva (1 h antes do jogo) traz a escalação PROVÁVEL (isConfirmed = false). Os testes do caminho feliz
# usam a mesma página com a marca de oficial; o caso da provável está em test_torcedor_oficial_962.py.
OFFICIAL = page_with(_confirm)


class Ge:
    """O ge falso: responde a agenda e a página do jogo; `down` = fora do ar."""

    def __init__(self):
        self.page = OFFICIAL
        self.agenda = AGENDA
        self.down = False
        self.calls = []

    def get(self, url, ttl=0):
        self.calls.append(url)
        if self.down:
            raise esc.GeError(f"o ge não respondeu ({url}): timeout")
        if "agenda-de-jogos" in url:
            return self.agenda
        if url == GAME_URL:
            return self.page
        raise esc.GeError(f"404 {url}")


@pytest.fixture
def ge(real_skills, monkeypatch):
    fake = Ge()
    monkeypatch.setattr(esc, "_get_html", fake.get)
    monkeypatch.setattr(esc, "_today_match", lambda team_id: dict(MATCH))
    monkeypatch.setattr(esc, "_now", lambda: NOW)
    esc._last_check.clear()
    fake.announced = []

    async def announce(team, lineup):
        fake.announced.append(lineup)

    monkeypatch.setattr(esc, "_announce", announce)
    prefs.update({"fan_mode_enabled": True, "fan_team": "palmeiras"})
    yield fake
    esc._last_check.clear()


# ------------------------------------------------------------------ leitura do ge
def test_find_game_url_from_agenda():
    assert esc.find_game_url(AGENDA, "palmeiras", DAY, "Coritiba") == GAME_URL
    assert esc.find_game_url(AGENDA, "palmeiras", date(2026, 12, 6), "Grêmio") == \
        "https://ge.globo.com/futebol/copa-do-brasil/jogo/06-12-2026/gremio-palmeiras.ghtml"
    assert esc.find_game_url(AGENDA, "palmeiras", date(2026, 12, 3)) is None  # sem jogo nesse dia


def test_find_game_url_layout_changed():
    with pytest.raises(esc.GeError):
        esc.find_game_url("<html><body>agenda nova sem links</body></html>", "palmeiras", DAY)


def test_parse_lineup_from_saved_page():
    lineup = esc.parse_lineup(PAGE, "palmeiras", "Palmeiras")
    assert lineup["team"] == "Palmeiras" and lineup["opponent"] == "Coritiba" and lineup["home"] is True
    assert lineup["formation"] == "3-4-3" and lineup["coach"] == "Abel Ferreira"
    assert lineup["hour"] == "21:30" and lineup["championship"] == "Campeonato Brasileiro"
    names = [p["name"] for p in lineup["starters"]]
    assert len(names) == 11 and names[0] == "Marcelo Lomba" and names[-1] == "Fabiano"
    assert lineup["bench"] == []  # nesta página os reservas ainda não tinham saído
    lines = dict(esc.lines_of(lineup["starters"], lineup["formation"]))
    assert [p["name"] for p in lines["Goleiro"]] == ["Marcelo Lomba"]
    assert len(lines["Defesa"]) == 3 and len(lines["Meio-campo"]) == 4 and len(lines["Ataque"]) == 3


def test_parse_lineup_away_side_is_the_opponent_page():
    """Se o time da página for o visitante, lê o lado certo (aqui: o Coritiba como 'nosso')."""
    lineup = esc.parse_lineup(PAGE, "coritiba", "Coritiba")
    assert lineup["home"] is False and lineup["formation"] == "4-3-3" and lineup["coach"] == "Guilherme Bossle"
    lines = [label for label, _ in esc.lines_of(lineup["starters"], lineup["formation"])]
    assert lines == ["Goleiro", "Defesa", "Meio-campo", "Ataque"]


def test_parse_lineup_not_out_yet():
    assert esc.parse_lineup(page_without_lineup(), "palmeiras", "Palmeiras") is None


@pytest.mark.parametrize("html", [
    "<html><body>página nova</body></html>",
    "<script>window.trv2 = { transmission: {quebrado </script>",
    "<script>window.trv2 = { transmission: {\"semMatch\": 1} };</script>",
])
def test_parse_lineup_layout_changed(html):
    with pytest.raises(esc.GeError):
        esc.parse_lineup(html, "palmeiras", "Palmeiras")


def test_card_with_bench_and_without_formation():
    def add_bench(obj):
        sq = obj["match"]["squads"]["homeTeam"]
        sq["bench"] = [{"popularName": "Weverton", "shirtNumber": "21", "position": {"initials": "GOL"}},
                       {"popularName": "Flaco López", "shirtNumber": "42", "position": {"initials": "ATA"}}]
        sq["formation"] = ""

    lineup = esc.parse_lineup(page_with(add_bench), "palmeiras", "Palmeiras")
    data = esc.card(lineup)["data"]
    rows = {r["label"]: r["value"] for r in data["rows"]}
    assert data["tag"] == "ESCALAÇÃO OFICIAL · PALMEIRAS" and "x Coritiba" in data["source"] and "21h30" in data["source"]
    assert rows["Reservas"] == "Weverton (21), Flaco López (42)"
    assert rows["Goleiro"] == "Marcelo Lomba (14)" and rows["Técnico"] == "Abel Ferreira"
    assert "Esquema" not in rows and "Defesa" in rows and "Ataque" in rows  # sem esquema: agrupa pela posição


def test_card_and_speech():
    lineup = esc.parse_lineup(PAGE, "palmeiras", "Palmeiras")
    rows = {r["label"]: r["value"] for r in esc.card(lineup)["data"]["rows"]}
    assert rows["Esquema"] == "3-4-3" and rows["Reservas"] == "ainda não divulgados"
    assert rows["Ataque"] == "Belé (45), Heittor (39), Fabiano (37)"
    speech = esc.spoken_lineup(lineup)
    assert speech.startswith("O Palmeiras vai de 3-4-3: Marcelo Lomba; ")
    assert "Belé, Heittor e Fabiano." in speech and "*" not in speech


# ------------------------------------------------------------------ frases
@pytest.mark.parametrize("phrase,args", [
    ("qual a escalação do Palmeiras?", {"clube": "palmeiras"}),
    ("jarvis qual é a escalação do palmeiras hoje", {"clube": "palmeiras"}),
    ("já saiu a escalação?", {}),
    ("mostra a escalação do Verdão", {"clube": "palmeiras"}),
    ("como vai ser a escalação do Palmeiras", {"clube": "palmeiras"}),
    ("escalação do jogo de hoje", {}),
])
def test_phrases(ge, phrase, args):
    norm = router._norm(phrase)
    sk, got = registry.match(norm, phrase)
    assert sk.name == "escalacao_time" and got == args


@pytest.mark.parametrize("phrase", [
    "qual a escalação do Flamengo",
    "como está o jogo do palmeiras",
    "qual o placar do jogo",
    "escala o time pra mim",
])
def test_phrases_not_captured(ge, phrase):
    found = registry.match(router._norm(phrase), phrase)
    assert found is None or found[0].name != "escalacao_time"


# ------------------------------------------------------------------ voz
def test_voice_lineup_out(ge):
    res = run(router.try_fast_path("qual a escalação do Palmeiras?"))
    assert res.speech.startswith("O Palmeiras vai de 3-4-3: Marcelo Lomba;")
    assert res.speech.endswith("A escalação completa está na tela, senhor.")
    assert res.cards[0]["type"] == "skill" and res.data["escalacao"]["coach"] == "Abel Ferreira"
    assert esc.already_announced("palmeiras", DAY)  # já viu pela voz: o vigia não repete
    assert run(esc.check_once(NOW)) == "done"


def test_voice_not_out_yet(ge):
    ge.page = page_without_lineup()
    res = run(router.try_fast_path("já saiu a escalação?"))
    assert res.speech == "A escalação oficial ainda não saiu, senhor. Eu aviso quando sair."
    assert not res.cards and not esc.already_announced("palmeiras", DAY)


def test_voice_site_down(ge, caplog):
    ge.down = True
    with caplog.at_level("ERROR", logger="jarvis.skills.escalacao"):
        res = run(router.try_fast_path("qual a escalação do Palmeiras?"))
    assert res.speech == "Não consegui ver a escalação no ge agora, senhor. Tente de novo daqui a pouco."
    assert "não consegui ler o ge" in caplog.text.lower()


def test_voice_no_game_today(ge, monkeypatch):
    monkeypatch.setattr(esc, "_today_match", lambda team_id: None)
    res = run(router.try_fast_path("qual a escalação do Palmeiras?"))
    assert res.speech.startswith("Hoje não tem jogo do Palmeiras, senhor.")
    assert ge.calls == []  # nem foi ao site


def test_voice_layout_changed(ge):
    ge.page = "<html><body>o ge mudou tudo</body></html>"
    res = run(router.try_fast_path("qual a escalação do Palmeiras?"))
    assert "Não consegui ver a escalação" in res.speech and not res.cards


# ------------------------------------------------------------------ vigia
def test_watcher_announces_once(ge):
    ge.page = page_without_lineup()
    assert run(esc.check_once(NOW)) == "not_yet"
    assert ge.announced == []
    assert run(esc.check_once(NOW)) == "wait"  # não volta ao site antes de 5 min
    esc._last_check.clear()  # passaram os 5 min
    ge.page = OFFICIAL
    assert run(esc.check_once(NOW)) == "out"
    assert len(ge.announced) == 1 and ge.announced[0]["coach"] == "Abel Ferreira"
    esc._last_check.clear()
    calls = len(ge.calls)
    assert run(esc.check_once(NOW)) == "done"  # uma vez só, e sem ir de novo ao site
    assert len(ge.announced) == 1 and len(ge.calls) == calls


def test_watcher_agenda_read_once_per_day(ge):
    ge.page = page_without_lineup()
    run(esc.check_once(NOW))
    esc._last_check.clear()
    run(esc.check_once(NOW))
    assert sum("agenda-de-jogos" in u for u in ge.calls) == 1  # a página do jogo fica guardada em data/


def test_watcher_site_down_no_false_alert(ge, caplog):
    ge.down = True
    with caplog.at_level("ERROR", logger="jarvis.skills.escalacao"):
        assert run(esc.check_once(NOW)) == "error"
    assert ge.announced == [] and not esc.already_announced("palmeiras", DAY)
    assert "não consegui ler o ge" in caplog.text.lower()
    esc._last_check["palmeiras"] -= esc.CHECK_EVERY_S  # 5 min depois: ainda espera (site ruim = 10 min)
    assert run(esc.check_once(NOW)) == "wait"


def test_watcher_layout_changed_no_false_alert(ge):
    ge.page = "<html>novo</html>"
    assert run(esc.check_once(NOW)) == "error" and ge.announced == []


def test_watcher_only_with_fan_mode_and_in_window(ge, monkeypatch):
    early = datetime(2026, 12, 2, 18, 0, tzinfo=sports_provider.SP_TZ)  # 3h30 antes
    late = datetime(2026, 12, 2, 22, 30, tzinfo=sports_provider.SP_TZ)  # 1 h depois do início
    assert run(esc.check_once(early)) == "outside"
    assert run(esc.check_once(late)) == "outside"
    monkeypatch.setattr(esc, "_today_match", lambda team_id: None)
    assert run(esc.check_once(NOW)) == "no_match"
    prefs.update({"fan_mode_enabled": False})
    assert run(esc.check_once(NOW)) == "off"
    assert ge.calls == []


def test_window_unknown_time():
    m = {"time_known": False}
    assert esc.in_window(m, datetime(2026, 12, 2, 15, 0, tzinfo=sports_provider.SP_TZ))
    assert not esc.in_window(m, datetime(2026, 12, 2, 7, 0, tzinfo=sports_provider.SP_TZ))


def test_announce_goes_to_screen_phone_log_and_voice(monkeypatch):
    """O aviso real: registro, cartão na central, celular e voz curta de mordomo."""
    from core import runtime, speech
    from modules import event_log

    sent, notes, spoken, logged = [], [], [], []

    async def broadcast(msg):
        sent.append(msg)

    async def say_quietly(text):
        spoken.append(text)

    monkeypatch.setattr(runtime.manager, "broadcast", broadcast)
    monkeypatch.setattr(runtime, "notify", lambda kind, title, body, **k: notes.append((kind, title, body)))
    monkeypatch.setattr(speech, "say_quietly", say_quietly)
    monkeypatch.setattr(event_log, "add", lambda kind, msg, detail="": logged.append((kind, msg)))

    async def go():
        await esc._announce({"name": "Palmeiras"}, esc.parse_lineup(PAGE, "palmeiras", "Palmeiras"))
        await asyncio.sleep(0)

    run(go())
    text = "Senhor, saiu a escalação do Palmeiras para hoje."
    assert spoken == [text] and logged == [("fan", text)]
    assert sent[0]["type"] == "response" and sent[0]["text"] == text and sent[0]["cards"][0]["type"] == "skill"
    assert notes[0][0] == "fan" and "Marcelo Lomba" in notes[0][2]
