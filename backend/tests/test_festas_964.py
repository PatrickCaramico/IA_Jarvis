"""V9.6.4: tema de Natal e Ano Novo: entra e sai pelas datas, desliga na hora e não mostra nada pessoal."""
import asyncio
import json
from datetime import date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from modules import access, briefing, cloud_sync, countdowns, desk, face, festas, hoje, prefs, tasks

CASOS = json.loads((Path(__file__).parent / "dados" / "festas_datas.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("caso", CASOS, ids=lambda c: f"{c['dia']}-{c['festa'] or 'nada'}")
def test_datas(caso):
    t = festas.tema(date.fromisoformat(caso["dia"]), caso["cfg"])
    assert (t["festa"], t["chave"]) == (caso["festa"], caso["chave"])


def test_desligar_vale_so_para_a_festa_de_agora():
    festas.ligar(False, date(2026, 12, 25))
    assert festas.tema(date(2026, 12, 25))["festa"] == ""
    assert festas.tema(date(2026, 12, 31))["festa"] == "ano_novo"
    assert festas.tema(date(2027, 12, 25))["festa"] == "natal"
    festas.ligar(True, date(2026, 12, 25))
    assert festas.tema(date(2026, 12, 25))["festa"] == "natal"


def test_desligar_fora_de_epoca_desliga_todas():
    festas.ligar(False, date(2026, 7, 1))
    assert festas.tema(date(2026, 12, 25))["festa"] == "" and festas.tema(date(2026, 12, 31))["festa"] == ""


@pytest.mark.parametrize("ruim", ["x", {"natal": ["12-24"]}, {"natal": ["12-32", "12-33"]}, {"ano_novo": ["01-01", "12-31"]}])
def test_data_que_nao_vale_e_recusada(ruim):
    assert prefs.validate_patch({"festas": ruim})


def test_so_guarda_o_que_conhece():
    corpo = {"festas": {"natal": ["12-20", "12-26"], "segredo": "x", "desligado": "qualquer coisa"}}
    assert prefs.validate_patch(corpo) is None
    assert corpo["festas"] == {**festas.PADRAO, "natal": ["12-20", "12-26"]}


def test_bloqueado_o_tema_vai_e_so_ele(monkeypatch):
    monkeypatch.setattr(face, "has_profile", lambda: True)
    access.reset_for_tests()
    dados = TestClient(main.app).get("/api/prefs").json()
    assert dados["festas"] == festas.PADRAO
    assert "countdowns" not in dados and "calendar_ics_url" not in dados


def test_bloqueado_nao_muda_o_tema(monkeypatch):
    monkeypatch.setattr(face, "has_profile", lambda: True)
    access.reset_for_tests()
    assert TestClient(main.app).patch("/api/prefs", json={"festas": {"ativo": False}}).status_code in {401, 403, 423}


def test_com_visita_o_tema_nao_abre_nada_pessoal(monkeypatch):
    festas.ligar(True)
    access.reset_for_tests(access.GUEST)
    monkeypatch.setattr(hoje, "_clima", lambda: None)
    assert hoje.montar()["cartoes"] == [] and hoje.montar()["atalhos"] == []


def test_a_nuvem_recebe_as_datas():
    assert "festas" in cloud_sync.CLOUD_PREF_KEYS


def test_o_desk_segue_as_mesmas_datas():
    assert desk.season_theme(date(2026, 12, 10)) is None
    assert desk.season_theme(date(2026, 12, 25))["nome"] == "Natal"
    assert desk.season_theme(date(2027, 1, 1))["nome"] == "Ano Novo"
    festas.ligar(False, date(2026, 12, 25))
    assert desk.season_theme(date(2026, 12, 25)) is None


# ------------------------------------------------------------------ bom dia, contagens e retrospectiva
NATAL, ANO = datetime(2026, 12, 25, 8), datetime(2027, 1, 1, 9)


def test_saudacao_uma_vez_por_festa():
    assert festas.saudacao(datetime(2026, 12, 24, 8)) == ""
    assert festas.saudacao(NATAL) == "Feliz Natal"
    festas.marcar_saudacao("Bom dia, senhor.", NATAL)  # não era a festiva: continua valendo
    assert festas.saudacao(NATAL) == "Feliz Natal"
    festas.marcar_saudacao("Feliz Natal, senhor.", NATAL)
    assert festas.saudacao(NATAL) == ""
    assert festas.saudacao(ANO) == "Feliz Ano Novo"
    festas.marcar_saudacao("Feliz Ano Novo.", ANO)
    assert festas.saudacao(ANO) == "" and festas.saudacao(datetime(2027, 12, 25, 8)) == "Feliz Natal"


def test_tema_desligado_nao_sauda():
    festas.ligar(False, NATAL.date())
    assert festas.saudacao(NATAL) == ""


def test_a_abertura_do_briefing_troca_e_nao_soma(monkeypatch):
    monkeypatch.setattr(festas, "saudacao", lambda now=None: "Feliz Natal")
    assert briefing._festiva(NATAL, ", Ana").startswith("Feliz Natal, Ana. Hoje é ")  # noqa: SLF001
    monkeypatch.setattr(festas, "saudacao", lambda now=None: "")
    assert briefing._festiva(NATAL, ", Ana") == ""  # noqa: SLF001


def test_a_fala_do_briefing_gasta_a_saudacao(monkeypatch):
    ditas = []

    async def texto():
        return "Feliz Natal, senhor."

    monkeypatch.setattr(briefing, "generate_daily_briefing", texto)
    monkeypatch.setattr(festas, "marcar_saudacao", ditas.append)
    assert asyncio.run(briefing.text_for("morning")()) == "Feliz Natal, senhor." and ditas == ["Feliz Natal, senhor."]


@pytest.mark.parametrize("frase,agora,alvo,titulo", [
    ("contagem regressiva para a virada", datetime(2026, 12, 31, 20), "2027-01-01T00:00:00", "Virada do ano"),
    ("contagem regressiva para o ano novo", datetime(2026, 12, 31, 20), "2027-01-01T00:00:00", "Virada do ano"),
    ("contagem regressiva para a ceia às 22h", datetime(2026, 12, 24, 18), "2026-12-24T22:00:00", "Ceia"),
    ("contagem regressiva para a ceia às 9", datetime(2026, 12, 24, 18), "2026-12-24T21:00:00", "Ceia"),
    ("contagem regressiva para a ceia à meia-noite", datetime(2026, 12, 24, 18), "2026-12-25T00:00:00", "Ceia"),
    ("contagem regressiva para a ceia de ano novo às 21:30", datetime(2026, 12, 24, 18), "2026-12-31T21:30:00", "Ceia"),
    ("contagem regressiva para a ceia às 20h", datetime(2026, 12, 24, 22), "2026-12-31T20:00:00", "Ceia")])
def test_contagem_com_hora(monkeypatch, frase, agora, alvo, titulo):
    monkeypatch.setattr(countdowns, "_find_event", lambda *_a: None)
    asyncio.run(countdowns.handle_voice(frase, agora))
    (c,) = countdowns.list_countdowns(agora)
    assert (c["target"], c["title"], c["all_day"]) == (alvo, titulo, False)


def test_ceia_sem_hora_pergunta_e_nao_poe_nada(monkeypatch):
    monkeypatch.setattr(countdowns, "_find_event", lambda *_a: None)
    assert "A que horas" in asyncio.run(countdowns.handle_voice("contagem regressiva para a ceia", NATAL))
    assert countdowns.list_countdowns(NATAL) == []


def test_quanto_falta_para_a_virada_so_responde():
    r = asyncio.run(countdowns.handle_voice("quanto falta para a virada", datetime(2026, 12, 31, 21, 30)))
    assert r.startswith("Faltam 2 horas e 30 minutos") and countdowns.list_countdowns(datetime(2026, 12, 31, 21, 30)) == []


def test_retrospectiva_so_com_o_autorizado(monkeypatch):
    monkeypatch.setattr(tasks, "get_tasks", lambda _t=False: [{"concluida_em": "03/12/2026 10:00"}, {"concluida_em": "03/12/2025 10:00"}, {"concluida_em": ""}])
    r = festas.retrospectiva(2026)
    assert set(r) == {"ano", "tarefas", "ofensiva", "xp", "ideias", "filme", "jogos", "tela", "apps", "tela_desde"}
    assert r["tarefas"] == 1 and r["filme"] is None and r["tela_desde"] == ""
    assert festas.ano_da_retrospectiva(date(2026, 12, 31)) == 2026 and festas.ano_da_retrospectiva(date(2027, 1, 3)) == 2026


@pytest.mark.parametrize("dia,tem", [(date(2026, 12, 31), True), (date(2026, 12, 30), False), (date(2027, 1, 1), False)])
def test_botao_da_retrospectiva_so_no_dia_31(monkeypatch, dia, tem):
    class Hoje(date):
        @classmethod
        def today(cls):
            return dia

    monkeypatch.setattr(hoje, "date", Hoje)
    assert bool(hoje._fim_de_ano()) is tem  # noqa: SLF001


def test_retrospectiva_nao_passa_na_frente_do_modo(monkeypatch):
    monkeypatch.setattr(hoje, "_fim_de_ano", lambda: [("Retrospectiva do ano", "retrospectiva do ano")])
    lista = [("A", "a"), ("B", "b"), ("C", "c"), ("D", "d")]
    pedidos = [a["pedir"] for a in hoje._atalhos(hoje._com_o_ano(lista))]  # noqa: SLF001
    assert pedidos[:3] == ["a", "b", "retrospectiva do ano"]
