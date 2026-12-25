"""V9.6.4: tema de Natal e Ano Novo: entra e sai pelas datas, desliga na hora e não mostra nada pessoal."""
import json
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from modules import access, cloud_sync, desk, face, festas, hoje, prefs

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
