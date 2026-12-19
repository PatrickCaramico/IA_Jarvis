"""V9.6.3: cozinha — conversão por ingrediente e modo receita guiado."""
import asyncio

import pytest

from core.skills import router
from skills import cozinha as cz


def say(phrase):
    return asyncio.run(router.try_fast_path(phrase))


@pytest.fixture(autouse=True)
def sem_receita():
    cz._receita.clear()
    yield
    cz._receita.clear()


@pytest.mark.parametrize("frase,fala", [
    ("2 xícaras de farinha em gramas", "2 xícaras de farinha dá uns 240 gramas, senhor."),
    ("quantas gramas tem 1 xícara de açúcar", "1 xícara de açúcar dá uns 180 gramas, senhor."),
    ("meia xícara de manteiga em gramas", "0,5 xícara de manteiga dá uns 112 gramas, senhor."),
    ("3 colheres de sopa de açúcar em gramas", "3 colheres de sopa de açúcar dá uns 34 gramas, senhor."),
    ("100 gramas de manteiga em colheres de sopa", "100 gramas de manteiga dá umas 7,1 colheres de sopa, senhor."),
])
def test_conversao(real_skills, frase, fala):
    assert say(frase).speech == fala + " É uma medida caseira, aproximada."


def test_conversao_sem_ingrediente_conhecido_segue(real_skills):
    assert cz.parse_conversao(router._norm("2 xícaras de areia em gramas"), "") is None


RESPOSTA = """INGREDIENTES: 3 cenouras; 3 ovos; 2 xícaras de farinha
PASSOS:
1. Bata as cenouras com os ovos.
2. Misture a farinha.
3. Asse por 40 minutos."""


def test_partes():
    ing, passos = cz.receita_partes(RESPOSTA)
    assert ing == ["3 cenouras", "3 ovos", "2 xícaras de farinha"]
    assert passos == ["Bata as cenouras com os ovos.", "Misture a farinha.", "Asse por 40 minutos."]


def test_receita_guiada(real_skills, monkeypatch):
    from services import llm_orchestrator

    monkeypatch.setattr(llm_orchestrator, "ask_text", lambda p, **kw: RESPOSTA)
    assert say("próximo passo") is None  # sem receita, "próximo" segue para a música e o resto
    r = say("me ensina a receita de bolo de cenoura")
    assert r.speech.startswith("Vamos lá, senhor: bolo de cenoura, em 3 passos. Vai precisar de: 3 cenouras")
    assert "Passo 1 de 3: Bata as cenouras com os ovos." in r.speech
    assert say("próximo passo").speech.startswith("Passo 2 de 3: Misture a farinha.")
    r = say("próximo")
    assert r.speech.startswith("Passo 3 de 3: Asse por 40 minutos. Esse é o último.")
    assert "timer de 40 minutos pro bolo de cenoura" in r.speech
    assert say("próximo").speech.startswith("Esse era o último passo")
    assert say("passo anterior").speech.startswith("Passo 2 de 3")
    assert say("repete").speech.startswith("Passo 2 de 3")
    assert say("quais os ingredientes").speech == "Ingredientes: 3 cenouras; 3 ovos; 2 xícaras de farinha."
    assert say("termina a receita").speech == "Receita encerrada, senhor. Bom apetite com o bolo de cenoura."
    assert say("próximo passo") is None


@pytest.mark.parametrize("frase", ["me ensina a fazer um site", "vamos fazer uma pausa", "me ajuda a fazer um email"])
def test_nao_captura(real_skills, frase, monkeypatch):
    from services import llm_orchestrator

    monkeypatch.setattr(llm_orchestrator, "ask_text", lambda p, **kw: RESPOSTA)
    r = say(frase)
    assert r is None or "Passo 1" not in (r.speech or "")


def test_receita_com_a_ia_fora(real_skills, monkeypatch):
    from services import llm_orchestrator

    def boom(p, **kw):
        raise RuntimeError("sem chave")

    monkeypatch.setattr(llm_orchestrator, "ask_text", boom)
    r = say("modo receita de strogonoff")
    assert r.ok is False and r.speech
