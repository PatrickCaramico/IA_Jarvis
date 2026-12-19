"""V9.6.3: contas sem susto — cadastro por voz, "paguei", consulta, parcelas e avisos 3 dias / 1 dia / no dia."""
import asyncio
from datetime import date, datetime, timedelta

import pytest

from core import safe_io
from core.skills import router
from skills import contas


def say(phrase):
    return asyncio.run(router.try_fast_path(phrase))


@pytest.mark.parametrize("frase,esperado", [
    ("Jarvis, conta de luz vence dia 10, uns 180 reais", {"nome": "Conta de luz", "dia": 10, "valor": 180.0}),
    ("a conta de água vence todo dia 15, R$ 95,50", {"nome": "Conta de água", "dia": 15, "valor": 95.5}),
    ("parcela do celular vence dia 5, 150 reais, faltam 8",
     {"nome": "Parcela do celular", "dia": 5, "valor": 150.0, "parcelas": 8}),
    ("aluguel vence dia 1, 1.200 reais", {"nome": "Aluguel", "dia": 1, "valor": 1200.0}),
    ("cadastra a internet, vence dia 20", {"nome": "Internet", "dia": 20}),
])
def test_cadastro_reconhece(frase, esperado):
    assert contas.parse_cadastro(router._norm(frase), frase) == esperado


@pytest.mark.parametrize("frase", ["o prazo vence dia 10", "minha cnh vence dia 3", "vence dia 10"])
def test_cadastro_nao_captura(frase):
    assert contas.parse_cadastro(router._norm(frase), frase) is None


def test_fluxo_por_voz(real_skills):
    r = say("conta de luz vence dia 10, uns 180 reais")
    assert r.speech == "Anotado, senhor: conta de luz, todo dia 10, uns 180 reais. Aviso 3 dias antes, na véspera e no dia."
    say("internet vence dia 20, 99,90")
    r = say("quanto dá minhas contas fixas?")
    assert r.speech == "Suas 2 contas fixas somam uns 279 reais e 90 centavos por mês, senhor."
    assert r.cards[0]["data"]["tag"] == "CONTAS DO MÊS"
    r = say("paguei a conta de luz")
    assert r.speech.startswith("Marquei conta de luz como paga")
    dados = safe_io.read_json(contas._PATH)
    assert dados["contas"][0]["pagos"]


def test_paguei_com_valor_continua_nas_financas(real_skills):
    say("conta de luz vence dia 10, uns 180 reais")
    assert say("paguei 120 de luz") is None
    assert say("paguei o uber") is None  # não é conta cadastrada


def test_parcelas(real_skills):
    say("parcela do celular vence dia 5, 150 reais, faltam 3")
    r = say("quando terminam minhas parcelas?")
    assert r.speech.startswith("Parcela do celular termina em ") and "libera 150 reais por mês" in r.speech


def test_apagar_pergunta_antes(real_skills):
    say("conta de luz vence dia 10, uns 180 reais")
    r = say("apaga a conta de luz")
    assert "Diga sim" in r.speech
    assert len(safe_io.read_json(contas._PATH)["contas"]) == 1


def _conta(dia, **extra):
    return {"id": 1, "nome": "Conta de luz", "dia": dia, "valor": 180.0, "pagos": [], "avisados": {},
            "inicio": "2000-01", **extra}


@pytest.mark.parametrize("dias,chave", [(3, "3d"), (1, "1d"), (0, "hoje"), (-1, "atrasada"), (2, None), (5, None)])
def test_avisos_nos_dias_certos(dias, chave):
    agora = datetime(2026, 12, 7, 10, 0)
    venc = agora.date() + timedelta(days=dias)
    data = {"contas": [_conta(venc.day)]}
    got = contas.avisos_devidos(data, agora)
    assert [g[2] for g in got] == ([chave] if chave else [])


def test_aviso_nao_repete_nem_de_madrugada_nem_paga():
    agora = datetime(2026, 12, 7, 10, 0)
    c = _conta(10)
    assert contas.avisos_devidos({"contas": [c]}, agora)[0][3] == "Senhor, a conta de luz vence em 3 dias, dia 10, uns 180 reais."
    assert contas.avisos_devidos({"contas": [c]}, agora.replace(hour=23)) == []
    c["avisados"] = {"2026-12": ["3d"]}
    assert contas.avisos_devidos({"contas": [c]}, agora) == []
    assert contas.avisos_devidos({"contas": [_conta(10, pagos=["2026-12"])]}, agora) == []


def test_conta_recem_cadastrada_nao_vira_atrasada():
    hoje = date(2026, 12, 18)
    c = _conta(15, inicio=contas._primeiro_mes(15, hoje))
    assert c["inicio"] == "2027-01"
    assert contas._proximo(c, hoje) == ("2027-01", date(2027, 1, 15))


def test_parcela_encerrada_some():
    c = _conta(5, fim="2026-11")
    assert contas._proximo(c, date(2026, 12, 3)) is None
    assert contas.total_mensal({"contas": [c]}, date(2026, 12, 3)) == 0


def test_dia_31_em_fevereiro():
    assert contas.vencimento({"dia": 31}, "2027-02") == date(2027, 2, 28)


def test_servico_entrega_e_grava(monkeypatch):
    from core import watchers

    monkeypatch.setattr(contas, "AVISO_HORAS", (0, 24))  # o teste vale a qualquer hora
    agora = datetime.now()
    venc = agora.date() + timedelta(days=1)
    safe_io.write_json(contas._PATH, {"contas": [_conta(venc.day)]})
    falas = []

    async def deliver(kind, text):
        falas.append(text)

    async def sleep(_s):
        raise asyncio.CancelledError

    monkeypatch.setattr(watchers, "deliver_alert", deliver)
    monkeypatch.setattr(contas.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(contas.avisos_contas())
    assert falas == ["Senhor, a conta de luz vence amanhã, uns 180 reais."]
    ym = f"{venc.year:04d}-{venc.month:02d}"
    assert safe_io.read_json(contas._PATH)["contas"][0]["avisados"][ym] == ["1d"]
