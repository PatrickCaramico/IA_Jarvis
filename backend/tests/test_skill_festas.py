"""V9.6.4: "desliga o tema de Natal"."""
import asyncio
from datetime import date

import pytest

from core.skills import executor, registry
from modules import festas
from skills import festas as skill_festas


@pytest.mark.parametrize("frase,ligar", [
    ("desliga o tema de natal", False), ("tira a neve", False), ("jarvis desativa o modo festas", False), ("tira a decoracao de natal", False),
    ("liga o tema de festas", True), ("ativa o tema de ano novo", True), ("volta com a neve", True)])
def test_frases(real_skills, frase, ligar):
    assert skill_festas._parse(frase) == {"ligar": ligar}  # noqa: SLF001
    assert registry.match(frase, frase)[0].name == "tema_de_festas"


@pytest.mark.parametrize("frase", ["que dia cai o natal", "quanto falta para o natal", "liga a luz da sala", "toca musica de natal", "desliga o modo fa",
                                   "vai ter neve amanha", "conta quanto falta para o ano novo", "desliga o tema"])
def test_nao_captura(frase):
    assert skill_festas._parse(frase) is None  # noqa: SLF001


@pytest.mark.parametrize("dia,ligar,trecho", [
    (date(2026, 12, 25), False, "Tirei o tema de Natal"), (date(2026, 7, 1), False, "não aparece mais"),
    (date(2026, 12, 25), True, "sai sozinho no fim do dia 26/12"), (date(2026, 7, 1), True, "dia 24/12")])
def test_fala(real_skills, monkeypatch, dia, ligar, trecho):
    class Hoje(date):
        @classmethod
        def today(cls):
            return dia

    monkeypatch.setattr(festas, "date", Hoje)
    r = asyncio.run(executor.execute("tema_de_festas", {"ligar": ligar}))
    assert trecho in r.speech


NUMEROS = {"ano": 2026, "tarefas": 12, "ofensiva": 9, "xp": 604, "ideias": 1, "filme": {"titulo": "Filme X", "nota": 9}, "jogos": 4,
           "tela": 7200, "apps": [("Chrome", 3600)], "tela_desde": "23/11"}


def test_retrospectiva_fala_e_cartao(real_skills, monkeypatch):
    monkeypatch.setattr(festas, "retrospectiva", lambda ano: NUMEROS)
    r = asyncio.run(executor.execute("retrospectiva_do_ano", {}))
    assert "12 tarefas concluídas, recorde de 9 dias seguidos de missões e 1 ideia anotada" in r.speech
    assert "Filme X e deu nota 9" in r.speech and "4 jogos do Palmeiras" in r.speech and "desde 23/11" in r.speech
    assert r.cards[0]["data"]["tag"] == "SEU 2026"


def test_retrospectiva_vazia_nao_inventa(real_skills, monkeypatch):
    vazio = {**NUMEROS, "tarefas": 0, "ofensiva": 0, "xp": 0, "ideias": 0, "filme": None, "jogos": 0, "tela": 0, "apps": [], "tela_desde": ""}
    monkeypatch.setattr(festas, "retrospectiva", lambda ano: vazio)
    r = asyncio.run(executor.execute("retrospectiva_do_ano", {}))
    assert "Ainda não tenho registro" in r.speech and not r.cards


@pytest.mark.parametrize("frase", ["retrospectiva do ano", "como foi meu ano", "jarvis mostra a retrospectiva do ano", "resumo do ano"])
def test_frases_da_retrospectiva(real_skills, frase):
    assert registry.match(frase, frase)[0].name == "retrospectiva_do_ano"
    # com visita ou bloqueado, ela nem é oferecida
    assert registry.match(frase, frase, casa=True) is None and registry.match(frase, frase, public_only=True) is None


def test_resumo_da_semana_continua_dele(real_skills):
    assert registry.match("resumo da semana", "resumo da semana")[0].name == "resumo_da_semana"


@pytest.mark.parametrize("frase,fala", [("deseja feliz natal para a casa", "Feliz Natal a todos desta casa."),
                                        ("deseja um feliz ano novo pra todo mundo", "Feliz Ano Novo a todos desta casa."),
                                        ("diz boas festas para a familia", "Boas festas a todos desta casa.")])
def test_saudacao_da_casa_so_a_pedido(real_skills, frase, fala):
    sk, args = registry.match(frase, frase, casa=True)
    assert sk.name == "saudacao_da_casa" and registry.match(frase, frase, public_only=True) is None
    assert asyncio.run(executor.execute(sk.name, args)).speech == fala


def test_feliz_natal_solto_nao_vira_anuncio(real_skills):
    m = registry.match("feliz natal", "feliz natal")
    assert m is None or m[0].name != "saudacao_da_casa"
