"""V9.6.2: cartão de consulta — resposta inteira, sem fontes inventadas e sem o bloco "2 FONTES · VERIFICADO"."""
import asyncio

from core import reactive_cards
from core.reactive_cards import answer_fields


def test_answer_fields_tira_cortesia_e_frase_da_tela():
    answer, summary, sentences = answer_fields(
        "Muito bem, senhor. O Palmeiras vai de 3-4-3: Carlos Miguel e Arias. A escalação completa está na tela, senhor.")
    assert answer == "O Palmeiras vai de 3-4-3: Carlos Miguel e Arias."
    assert summary == "O Palmeiras vai de 3-4-3: Carlos Miguel e Arias"
    assert all("na tela" not in s for s in sentences)


def test_answer_fields_corta_em_frase_inteira():
    texto = " ".join(f"Frase número {i} da resposta." for i in range(100))
    answer, _, _ = answer_fields(texto, limit=120)
    assert len(answer) <= 120 and answer.endswith(".")


def test_cartao_sem_fontes_inventadas(monkeypatch):
    monkeypatch.setattr(reactive_cards, "get_last_grounding_data", lambda: {"queries": [], "sources": []})
    monkeypatch.setattr(reactive_cards.tools, "get_last_browser_search_data", lambda: {})
    cards = asyncio.run(reactive_cards.detect_reactive_cards(
        "quem foi santos dumont", "Santos Dumont foi um inventor brasileiro. Ele voou com o 14-Bis em 1906."))
    deep = [c for c in cards if c["type"] == "deep_search"]
    assert deep, cards
    data = deep[0]["data"]
    assert data["sources"] == []  # antes: "Google Pesquisa" e "Fontes Verificadas"
    assert data["metrics"] == []  # antes: "01 · 2 FONTES · VERIFICADO"
    assert data["answer"].startswith("Santos Dumont foi um inventor brasileiro.")
    assert data["query"] == "quem foi santos dumont"
