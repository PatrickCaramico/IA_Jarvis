"""V9.6.1: intenção solta vira oferta de lembrete (só cria depois do "sim"; no máximo 1 oferta a cada 30 min)."""
import asyncio
from datetime import datetime

import pytest

import skills.intencao as it
from core import confirm
from core.skills import registry, router
from modules import reminders

MONDAY = datetime(2026, 11, 30, 14, 0)


@pytest.fixture(autouse=True)
def _clean():
    it.reset_for_tests()
    yield
    it.reset_for_tests()


def say(phrase):
    return asyncio.run(router.try_fast_path(phrase))


@pytest.mark.parametrize("phrase,acao,quando", [
    ("preciso ligar pro dentista essa semana", "ligar pro dentista", "essa semana"),
    ("jarvis tenho que pagar a conta de luz amanha", "pagar a conta de luz", "amanha"),
    ("nao posso esquecer de comprar o presente da minha mae ate sexta", "comprar o presente da minha mae", "ate sexta"),
    ("preciso renovar a cnh semana que vem", "renovar a cnh", "semana que vem"),
    ("eu tenho que mandar o relatorio hoje", "mandar o relatorio", "hoje"),
    ("preciso marcar o medico na quinta", "marcar o medico", "na quinta"),
])
def test_phrases(real_skills, phrase, acao, quando):
    sk, args = registry.match(phrase, phrase)
    assert sk.name == "intencao_oferta" and args == {"acao": acao, "quando": quando}


@pytest.mark.parametrize("phrase", [
    "preciso ir pra casa", "preciso ir ao mercado amanha", "preciso descansar hoje", "preciso de ajuda",
    "me lembra de ligar pro dentista amanha as 9", "o que tenho que fazer hoje", "preciso ligar pro dentista",
    "estou cansado preciso dormir", "preciso ligar pro dentista essa semana, qual o telefone?",
])
def test_not_captured(real_skills, phrase):
    from modules.quick_replies import _norm

    match = registry.match(_norm(phrase), phrase)
    assert match is None or match[0].name != "intencao_oferta", match


@pytest.mark.parametrize("quando,expected", [
    ("essa semana", datetime(2026, 12, 3, 9, 0)),  # segunda -> quinta
    ("amanha", datetime(2026, 12, 1, 9, 0)),
    ("hoje", datetime(2026, 11, 30, 16, 0)),
    ("hoje a noite", datetime(2026, 11, 30, 19, 0)),
    ("semana que vem", datetime(2026, 12, 7, 9, 0)),
    ("na sexta", datetime(2026, 12, 4, 9, 0)),
    ("ate sexta", datetime(2026, 12, 3, 9, 0)),
    ("na segunda", datetime(2026, 12, 7, 9, 0)),  # hoje é segunda: a próxima
])
def test_suggested_time(quando, expected):
    assert it.suggest(quando, MONDAY) == expected


def test_essa_semana_late_in_the_week():
    assert it.suggest("essa semana", datetime(2026, 12, 3, 10, 0)) == datetime(2026, 12, 4, 9, 0)


def test_offer_then_yes_creates_the_reminder(real_skills, monkeypatch):
    monkeypatch.setattr(it, "_now", lambda: MONDAY)
    result = say("Preciso ligar pro dentista essa semana")
    assert result.pending and result.speech == "Quer que eu crie um lembrete para quinta às 09:00, senhor?"
    assert reminders.get_reminders() == []  # nada antes do "sim"
    answer = asyncio.run(confirm.answer("sim"))
    assert answer == "Lembrete criado para quinta às 09:00, senhor: ligar pro dentista."
    rem = reminders.get_reminders()[0]
    assert rem["texto"] == "Ligar pro dentista" and rem["data_hora"] == "2026-12-03 09:00"


def test_no_creates_nothing(real_skills):
    say("preciso pagar o boleto amanha")
    asyncio.run(confirm.answer("nao"))
    assert reminders.get_reminders() == []


def test_one_offer_per_conversation(real_skills):
    assert say("preciso pagar o boleto amanha").pending
    asyncio.run(confirm.answer("nao"))
    assert registry.match("preciso ligar pro dentista essa semana", "") is None  # segue para a IA
    it._last_offer["at"] -= it.COOLDOWN_S + 1
    assert registry.match("preciso ligar pro dentista essa semana", "")[0].name == "intencao_oferta"


def test_reminder_failure_is_honest(real_skills, monkeypatch):
    def boom(*a, **k):
        raise OSError("disco cheio")

    monkeypatch.setattr(reminders, "add_reminder", boom)
    say("preciso pagar o boleto amanha")
    assert "Não consegui criar o lembrete" in asyncio.run(confirm.answer("sim"))
