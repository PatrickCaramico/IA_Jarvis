"""V9.6.3: despensa e validade — guardar com a data, consultar, usei/acabou (vai para a lista) e avisos."""
import asyncio
from datetime import date, datetime, timedelta

import pytest

from core import safe_io
from core.skills import router
from modules import shopping
from skills import despensa as dp


def say(phrase):
    return asyncio.run(router.try_fast_path(phrase))


HOJE = date(2026, 12, 18)


@pytest.mark.parametrize("texto,esperado", [
    ("dia 20", date(2026, 12, 20)), ("dia 5", date(2027, 1, 5)), ("22/12", date(2026, 12, 22)),
    ("3 de janeiro", date(2027, 1, 3)), ("amanhã", date(2026, 12, 19)), ("daqui a 5 dias", date(2026, 12, 23)),
    ("semana que vem", date(2026, 12, 25)), ("qualquer dia", None),
])
def test_validade(texto, esperado):
    assert dp.parse_validade(texto, HOJE) == esperado


@pytest.mark.parametrize("frase,itens", [
    ("guardei leite, vence amanhã", ["leite"]),
    ("comprei 2 iogurtes e pão de forma que vencem amanhã", ["2 iogurtes", "pão de forma"]),
    ("o queijo vence amanhã", ["queijo"]),
    ("tem frango na geladeira, vence amanhã", ["frango"]),
])
def test_guardar_reconhece(frase, itens):
    got = dp.parse_guardar(router._norm(frase), frase)
    assert got["itens"] == itens and got["vence"] == (date.today() + timedelta(days=1)).isoformat()


@pytest.mark.parametrize("frase", ["conta de luz vence dia 10", "minha cnh vence dia 3 de março",
                                   "o prazo vence amanhã", "guardei leite"])
def test_guardar_nao_captura(frase):
    assert dp.parse_guardar(router._norm(frase), frase) is None


def test_fluxo(real_skills):
    r = say("guardei 2 litros de leite e queijo, vence amanhã")
    assert r.speech == "Anotado, senhor: leite e queijo, vence amanhã. Aviso 2 dias antes e no dia."
    itens = safe_io.read_json(dp._PATH)["itens"]
    assert [(i["nome"], i["qtd"]) for i in itens] == [("Leite", "2 litros"), ("Queijo", "")]
    assert say("o que vence essa semana?").speech == "Vencem nesta semana: leite, amanhã e queijo, amanhã."
    assert say("o que tem na despensa?").speech == "Na despensa: leite e queijo."
    assert say("usei o queijo").speech == "Tirei queijo da despensa, senhor."
    r = say("acabou o leite")
    assert r.speech == "Tirei leite da despensa e coloquei na lista de compras, senhor."
    assert [i["texto"] for i in shopping.list_items()] == ["Leite"]
    assert say("o que tem na despensa?").speech.startswith("A despensa está vazia")


def test_acabou_outra_coisa_nao_e_despensa(real_skills):
    say("guardei leite, vence amanhã")
    assert say("acabou a música") is None or "despensa" not in (say("acabou a música").speech or "")


def test_cozinhar(real_skills, monkeypatch):
    from services import llm_orchestrator

    pedidos = []
    monkeypatch.setattr(llm_orchestrator, "ask_text", lambda p, **kw: pedidos.append(p) or "Faça um omelete.")
    assert say("o que dá pra cozinhar com o que tem?").speech.startswith("Não tenho nada anotado")
    say("guardei ovos, vence amanhã")
    assert say("o que dá pra cozinhar com o que tem?").speech == "Faça um omelete."
    assert "Ovos (amanhã)" in pedidos[0]


def _i(nome, dias, **extra):
    return {"nome": nome, "vence": (HOJE + timedelta(days=dias)).isoformat(), "avisados": [], **extra}


def test_avisos():
    agora = datetime(2026, 12, 18, 10)
    data = {"itens": [_i("Leite", 2), _i("Queijo", 2), _i("Pão", 0), _i("Ovos", 1)]}
    got = dp.avisos_devidos(data, agora)
    assert [g[2] for g in got] == [
        "Senhor, vencem depois de amanhã: leite e queijo.",
        "Senhor, vence hoje: pão. Se acabar, diga \"acabou\" e o nome, que eu ponho na lista de compras."]
    assert dp.avisos_devidos({"itens": [_i("Leite", 2, avisados=["2d"])]}, agora) == []
    assert dp.avisos_devidos(data, agora.replace(hour=6)) == []


def test_servico(monkeypatch):
    from core import watchers

    monkeypatch.setattr(dp, "AVISO_HORAS", (0, 24))
    safe_io.write_json(dp._PATH, {"itens": [{"nome": "Leite", "vence": date.today().isoformat(), "avisados": []}]})
    falas = []

    async def deliver(kind, text):
        falas.append(text)

    async def sleep(_s):
        raise asyncio.CancelledError

    monkeypatch.setattr(watchers, "deliver_alert", deliver)
    monkeypatch.setattr(dp.asyncio, "sleep", sleep)
    for _ in range(2):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(dp.avisos_despensa())
    assert len(falas) == 1 and falas[0].startswith("Senhor, vence hoje: leite.")
