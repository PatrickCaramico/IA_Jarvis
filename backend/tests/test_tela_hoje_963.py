"""Tela Hoje (V9.6.3): poucos cartões, em ordem de importância, e nada pessoal em visita ou no modo família."""
from __future__ import annotations

import asyncio
import time
from datetime import date, datetime, timedelta

import pytest

from core.skills import registry
from modules import access, atencao, familia, hoje, hud, reminders
from modules.quick_replies import _norm
from skills import contas

CLIMA = {"temp": 24, "texto": "nublado", "icone": "", "min": 18, "max": 27}


@pytest.fixture
def dia(real_skills, monkeypatch):
    """Um dia cheio: consulta em 2 h, uma conta que vence amanhã, um lembrete e o clima."""
    em = time.time() + 7200
    monkeypatch.setattr(hud, "_bloco", lambda nome: dict(CLIMA) if nome == "clima" else None)
    monkeypatch.setattr(hud, "_compromisso_bloco", lambda titulo: {"titulo": "Consulta da Ana", "em": em})
    monkeypatch.setattr(hud, "pedir_dados", lambda quais: None)
    monkeypatch.setattr(atencao, "contexto", lambda: "livre")
    monkeypatch.setattr(contas, "_load", lambda: {"contas": [{"id": "1", "nome": "luz"}]})
    monkeypatch.setattr(contas, "_proximo", lambda c, h: ("2026-12", h + timedelta(days=1)))
    monkeypatch.setattr(reminders, "get_reminders", lambda only_pending=True: [
        {"texto": "Ligar para a mãe", "data_hora": datetime.now().replace(hour=21, minute=0).isoformat()},
        {"texto": "Dentista da semana que vem", "data_hora": (datetime.now() + timedelta(days=7)).isoformat()}])
    return monkeypatch


def ids(d):
    return [c["id"] for c in d["cartoes"]]


def test_mostra_o_que_importa_agora(dia):
    d = hoje.montar()
    assert d["acesso"] == "aberto" and ids(d) == ["compromisso", "pendencia", "lembretes", "clima"]
    assert d["cartoes"][0]["valor"] == "Consulta da Ana" and d["cartoes"][1]["detalhe"] == "vence amanhã"
    assert "semana que vem" not in str(d)  # só o que é de hoje
    assert 2 <= len(d["atalhos"]) <= 4


def test_o_que_ja_venceu_vem_primeiro(dia):
    dia.setattr(contas, "_proximo", lambda c, h: ("2026-12", h - timedelta(days=2)))
    d = hoje.montar()
    assert ids(d)[0] == "pendencia" and d["cartoes"][0]["urgente"] and d["cartoes"][0]["detalhe"] == "venceu há 2 dias"


def test_nunca_passa_de_cinco_e_o_foco_abre_a_fila(dia):
    dia.setattr(hud, "_foco", lambda titulo: {"tarefa": "relatório", "pausa": False, "resta": 1500})
    dia.setattr(atencao, "contexto", lambda: "foco")
    d = hoje.montar()
    assert len(d["cartoes"]) == hoje.MAX_CARTOES and ids(d)[0] == "agora" and d["modo"]["rotulo"] == "Modo Foco"


@pytest.mark.parametrize("estado", [access.GUEST, access.LOCKED])
def test_visita_e_central_travada_so_veem_o_clima(dia, credentials, estado):
    access.reset_for_tests(estado)
    d = hoje.montar()
    assert ids(d) == ["clima"] and not d["atalhos"]
    assert not any(p in str(d) for p in ("Ana", "luz", "mãe"))


def test_modo_familia_mostra_a_casa_sem_nada_pessoal(dia):
    dia.setattr(access, "familia", lambda: "ligada")
    dia.setattr(familia, "para_hud", lambda: {"tipo": "casa", "n": 2, "plano": "pizza · sábado"})
    d = hoje.montar()
    assert ids(d) == ["casa", "clima"] and d["cartoes"][0]["valor"] == "2 na lista"
    assert not any(p in str(d) for p in ("Ana", "luz", "mãe"))


def test_uma_fonte_fora_do_ar_tira_so_o_cartao_dela(dia):
    def cai():
        raise RuntimeError("arquivo com problema")
    dia.setattr(contas, "_load", cai)
    assert ids(hoje.montar()) == ["compromisso", "lembretes", "clima"]


def test_nada_pendente_nao_inventa(dia):
    dia.setattr(hud, "_compromisso_bloco", lambda titulo: None)
    dia.setattr(contas, "_load", lambda: {"contas": []})
    dia.setattr(reminders, "get_reminders", lambda only_pending=True: [])
    assert ids(hoje.montar()) == ["clima"]


def test_a_tela_nao_espera_a_internet(dia):
    pedidos = []
    dia.setattr(hud, "pedir_dados", pedidos.append)
    assert asyncio.run(hoje.para_tela())["acesso"] == "aberto" and pedidos == [{"clima", "compromisso"}]


def test_rota_responde_na_visita_e_nao_com_a_central_travada(isolated_data, credentials):
    from fastapi.testclient import TestClient

    import main

    client = TestClient(main.app)
    access.reset_for_tests(access.GUEST)
    assert client.get("/api/hoje").json()["acesso"] == "visita"
    access.reset_for_tests(access.LOCKED)
    assert client.get("/api/hoje").status_code in {401, 403, 423}


@pytest.mark.parametrize("frase", ["o que você segurou para mim?", "quais contas vencem essa semana?",
                                        "o que tem na lista da casa?", "sai do modo gamer", "marca esse clipe",
                                        "comecei a gravar", "acabou o silêncio", "modo família",
                                        "o que eu falei que ia fazer?", "quais marcadores de hoje?"])
def test_os_atalhos_mandam_frases_que_existem(real_skills, frase):
    assert registry.match(_norm(frase), frase)


def test_dia_do_vencimento():
    h = date(2026, 12, 23)
    assert [hoje._dia(h + timedelta(days=n), h) for n in (-1, 0, 1, 3)] == ["venceu ontem", "vence hoje", "vence amanhã", "vence em 3 dias"]  # noqa: SLF001
