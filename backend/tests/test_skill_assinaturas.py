"""V9.6.3: assinaturas sob controle (só organização; o JARVIS não cancela nada)."""
import asyncio
from datetime import date, datetime

import pytest

from core import safe_io
from core.skills import router
from skills import assinaturas as ass


def say(phrase):
    return asyncio.run(router.try_fast_path(phrase))


@pytest.mark.parametrize("frase,esperado", [
    ("assino Netflix, 55 reais, renova dia 12", {"nome": "Netflix", "valor": 55.0, "dia": 12, "anual": False}),
    ("minha assinatura do Spotify é 21,90 todo dia 5", {"nome": "Spotify", "valor": 21.9, "dia": 5, "anual": False}),
    ("assino Prime, 119 reais por ano, renova 10 de março",
     {"nome": "Prime", "valor": 119.0, "dia": 10, "anual": True, "mes": 3}),
    ("assino academia 1.200 reais por ano renova dia 3", {"nome": "Academia", "valor": 1200.0, "dia": 3, "anual": True}),
])
def test_parse(frase, esperado):
    assert ass.parse_cadastro(router._norm(frase), frase) == esperado


@pytest.mark.parametrize("frase", ["conta de luz vence dia 10, uns 180 reais", "assino embaixo", "assino o contrato dia 40"])
def test_parse_nao_pega(frase):
    assert ass.parse_cadastro(router._norm(frase), frase) is None


def test_proxima():
    i = {"dia": 31, "anual": False}
    assert ass.proxima(i, date(2027, 2, 10)) == date(2027, 2, 28)
    assert ass.proxima({"dia": 5}, date(2026, 12, 19)) == date(2027, 1, 5)
    assert ass.proxima({"dia": 10, "mes": 3, "anual": True}, date(2026, 12, 19)) == date(2027, 3, 10)


def test_fluxo(real_skills):
    r = say("assino Netflix, 55 reais, renova dia 12")
    assert r.speech.startswith("Anotado, senhor: Netflix, 55 reais por mês, renova ")
    assert r.speech.endswith("Aviso 3 dias antes.")
    say("assino Prime, 120 reais por ano, renova 10 de março")
    r = say("quanto eu gasto com assinaturas?")
    assert r.speech.startswith("São 2 assinaturas, uns 65 reais por mês.")
    assert r.cards[0]["data"]["source"] == "R$ 65 por mês"
    r = say("a Netflix aumentou para 59,90")
    assert r.speech == "Anotado, senhor: Netflix subiu de 55 reais para 59 reais e 90 centavos, 9% a mais."
    assert ass._load()["itens"][0]["historico"][0]["valor"] == 55.0


def test_cancelei_pergunta_antes(real_skills):
    say("assino Netflix, 55 reais, renova dia 12")
    assert "Diga sim" in say("cancelei a Netflix").speech
    assert len(ass._load()["itens"]) == 1
    from core import confirm

    assert asyncio.run(confirm.answer("sim")).startswith("Tirei Netflix das assinaturas, senhor.")
    assert ass._load()["itens"] == []


def test_sem_assinaturas(real_skills):
    assert say("quais assinaturas eu tenho?").speech.startswith("Não tenho assinaturas anotadas")


def test_aviso_3_dias_antes():
    hoje = date(2026, 12, 19)
    data = {"itens": [{"nome": "Netflix", "valor": 55.0, "dia": 22, "anual": False, "avisados": []}]}
    got = ass.avisos_devidos(data, datetime(2026, 12, 19, 10))
    assert got[0][2] == "Senhor, Netflix renova em 3 dias, dia 22, 55 reais. Se não usa mais, dá tempo de cancelar."
    assert ass.avisos_devidos(data, datetime(2026, 12, 19, 22)) == []  # fora do horário
    data["itens"][0]["avisados"] = ["2026-12-22"]
    assert ass.avisos_devidos(data, datetime(2026, 12, 19, 10)) == []
    assert hoje


def test_servico_avisa_uma_vez(monkeypatch):
    from core import watchers

    hoje = date.today()
    alvo = date.fromordinal(hoje.toordinal() + 3)
    safe_io.write_json(ass._PATH, {"itens": [{"nome": "Netflix", "valor": 55.0, "dia": alvo.day, "anual": True,
                                              "mes": alvo.month}]})
    falas = []

    async def deliver(kind, text):
        falas.append(text)

    async def sleep(_s):
        raise asyncio.CancelledError

    monkeypatch.setattr(ass, "AVISO_HORAS", (0, 24))
    monkeypatch.setattr(watchers, "deliver_alert", deliver)
    monkeypatch.setattr(ass.asyncio, "sleep", sleep)
    for _ in range(2):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(ass.avisos_assinaturas())
    assert len(falas) == 1 and falas[0].startswith("Senhor, Netflix renova em 3 dias")
