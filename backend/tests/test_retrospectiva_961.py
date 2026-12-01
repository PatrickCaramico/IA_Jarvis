"""V9.6.1: retrospectiva da semana: ideias, gastos acima do normal e o envio sozinho na sexta à tarde."""
import asyncio
from datetime import date, datetime, timedelta

import skills.tempo_de_tela as tt
from modules import finances, ideas

TODAY = date.today()


def _spend(days_ago: int, amount: float) -> None:
    finances.add("out", amount, "mercado", now=datetime.combine(TODAY - timedelta(days=days_ago), datetime.min.time()).replace(hour=12))


def test_ideas_of_the_week_are_counted():
    ideas.add_idea("app de receitas", now=datetime.now().timestamp())
    ideas.add_idea("velha", now=(datetime.now() - timedelta(days=20)).timestamp())
    assert tt.week_ideas() == 1


def test_spending_above_normal():
    for week in range(1, 5):  # 4 semanas anteriores: 100 por semana
        _spend(7 * week + 1, 100)
    _spend(1, 200)
    g = tt.week_spending()
    assert g == {"gasto": 200.0, "media": 100.0, "alto": True}


def test_spending_normal_is_not_flagged():
    for week in range(1, 5):
        _spend(7 * week + 1, 100)
    _spend(1, 110)
    assert tt.week_spending()["alto"] is False


def test_speech_has_at_most_three_sentences_and_mentions_spending():
    s = {"tarefas": 3, "agua_dias": 5, "ofensiva": 4, "xp": None, "tela_total": 7200, "apps": [("Chrome", 7200)],
         "ideias": 2, "gasto": 250.5, "gasto_media": 120, "gasto_alto": True}
    text = tt.week_speech(s)
    assert len([f for f in text.split(". ") if f]) <= 3
    assert "anotou 2 ideias" in text and "250,50 reais" in text and "120 reais" in text
    s["gasto_alto"] = False
    assert "gastos" not in tt.week_speech(s).lower()


def test_friday_afternoon_sends_once(monkeypatch):
    sent = []

    async def deliver(kind, text):
        sent.append((kind, text))

    from core import watchers

    monkeypatch.setattr(watchers, "deliver_alert", deliver)
    friday = datetime(2026, 12, 4, 17, 5)
    assert asyncio.run(tt.send_retro(friday - timedelta(hours=2))) is False  # 15 h: ainda não
    assert asyncio.run(tt.send_retro(datetime(2026, 12, 3, 18, 0))) is False  # quinta
    assert asyncio.run(tt.send_retro(friday)) is True
    assert asyncio.run(tt.send_retro(friday + timedelta(hours=1))) is False  # uma vez por semana
    assert sent[0][0] == "retrospectiva" and sent[0][1].startswith("Sexta-feira, senhor. Na semana")
    assert asyncio.run(tt.send_retro(friday + timedelta(days=7))) is True  # semana seguinte
