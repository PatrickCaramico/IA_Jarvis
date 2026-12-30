"""V9.6.8: pausar, continuar e encerrar o briefing pela voz."""
import asyncio

import pytest

from core import briefing_flow
from core.skills import registry
from skills import briefing_controle as bc


@pytest.mark.parametrize("frase,acao", [
    ("continua o briefing", "continuar"), ("jarvis, pode continuar o briefing", "continuar"), ("volta ao briefing", "continuar"),
    ("retoma o briefing", "continuar"), ("pausa o briefing", "pausar"), ("encerra o briefing", "encerrar"), ("para o briefing", "encerrar"),
    ("chega de briefing", "encerrar")])
def test_frases(frase, acao):
    assert bc._parse(frase, frase) == {"acao": acao}


@pytest.mark.parametrize("frase", ["traz o briefing de volta", "volta o briefing pra ca", "briefing", "me da o briefing", "para a musica", "continua a musica",
                                   "continua o livro", "continua", "manda o briefing para a outra tela"])
def test_o_que_nao_e_dela(frase, monkeypatch):
    monkeypatch.setattr(briefing_flow, "_pausa", None)
    assert bc._parse(frase, frase) is None


def test_continua_sozinho_so_com_um_briefing_pausado(monkeypatch):
    monkeypatch.setattr(briefing_flow, "_pausa", {"motivo": "parar"})
    assert bc._parse("continua", "continua") == {"acao": "continuar"}
    assert bc._parse("continua a musica", "continua a música") is None


def test_sem_briefing_ele_diz(monkeypatch):
    monkeypatch.setattr(briefing_flow, "_pausa", None)
    r = asyncio.run(bc.briefing_controle(None, "continuar"))
    assert "Não há briefing" in r.speech


@pytest.mark.parametrize("acao,chama", [("continuar", "continuar_depois"), ("pausar", "segurar"), ("encerrar", "encerrar")])
def test_cada_acao(acao, chama, monkeypatch):
    feito = []
    monkeypatch.setattr(briefing_flow, "_pausa", {"motivo": "pedido"})
    monkeypatch.setattr(briefing_flow, chama, lambda: feito.append(chama) or True)
    r = asyncio.run(bc.briefing_controle(None, acao))
    assert feito == [chama] and r.speech


def test_esta_no_catalogo(real_skills):
    assert registry.get("briefing_controle") is not None
