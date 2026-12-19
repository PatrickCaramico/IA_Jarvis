"""V9.6.3: escudo anti-spoiler do Modo Fã — manchetes do filme somem até o senhor assistir."""
import asyncio

import pytest

from core.skills import router
from modules import modo_fa as fa
from modules import news, news_radar, prefs


def run(coro):
    return asyncio.run(coro)


def say(phrase):
    return run(router.try_fast_path(phrase))


ITEMS = [
    {"title": "Vingadores: Doomsday quebra recorde de bilheteria"},
    {"title": "Marvel revela a cena pós-créditos"},
    {"title": "Doutor Destino aparece no trailer final"},
    {"title": "Lula promete prótese"},
    {"title": "Ações da Marvelous sobem"},
]


def _on(**extra):
    return {"modo_fa": {"ativo": True, "assistido": False, "titulo": "Vingadores: Doomsday", **extra}}


def test_termos_do_doomsday():
    terms = fa.spoiler_terms(fa.normalize({"titulo": "Vingadores: Doomsday"}))
    assert {"vingadores", "doomsday", "avengers", "doutor destino", "marvel"} <= set(terms)
    assert "de" not in terms


def test_esconde_so_o_que_fala_do_filme():
    out = fa.sem_spoiler(ITEMS, _on())
    assert [i["title"] for i in out] == ["Lula promete prótese", "Ações da Marvelous sobem"]


def test_sem_escudo_quando_desligado_assistido_ou_sem_modo():
    assert fa.sem_spoiler(ITEMS, _on(escudo_spoiler=False)) == ITEMS
    assert fa.sem_spoiler(ITEMS, _on(assistido=True)) == ITEMS
    assert fa.sem_spoiler(ITEMS, {"modo_fa": {"ativo": False}}) == ITEMS
    assert fa.sem_spoiler(ITEMS, {}) == ITEMS


def test_outro_filme_usa_as_palavras_do_titulo():
    out = fa.sem_spoiler([{"title": "Duna Parte Três ganha data"}, {"title": "Chuva em SP"}],
                         {"modo_fa": {"ativo": True, "titulo": "Duna: Parte Três"}})
    assert [i["title"] for i in out] == ["Chuva em SP"]


RSS = b"""<rss><channel>
<item><title>Vingadores: Doomsday estreia - G1</title><source url="https://g1">G1</source><link>x</link></item>
<item><title>Dolar cai - G1</title><source url="https://g1">G1</source><link>y</link></item>
</channel></rss>"""


@pytest.fixture
def rss(monkeypatch):
    from services import http_client

    monkeypatch.setattr(http_client, "get_bytes", lambda *a, **k: RSS)
    news_radar._cache.clear()
    yield
    news_radar._cache.clear()


def test_noticias_do_dia_e_da_categoria_passam_pelo_escudo(rss):
    prefs.update(modo_fa={"ativo": True, "titulo": "Vingadores: Doomsday"})
    assert [i["title"] for i in news.fetch_top_news(5)] == ["Dolar cai"]
    assert [i["title"] for i in news_radar.fetch_news_by_category("brasil", 5)] == ["Dolar cai"]
    prefs.update(modo_fa={"ativo": True, "titulo": "Vingadores: Doomsday", "assistido": True})
    assert len(news.fetch_top_news(5)) == 2
    assert len(news_radar.fetch_news_by_category("brasil", 5)) == 2  # o cache guarda tudo


def test_voz_liga_e_desliga(real_skills):
    prefs.update(modo_fa={"ativo": True, "titulo": "Vingadores: Doomsday"})
    off = say("desliga o escudo anti-spoiler")
    assert off.speech.startswith("Escudo anti-spoiler desligado") and fa.get()["escudo_spoiler"] is False
    on = say("liga o escudo anti spoiler")
    assert "Nenhuma notícia de Vingadores: Doomsday" in on.speech and fa.get()["escudo_spoiler"] is True
    assert say("desliga o escudo").speech.startswith("Escudo anti-spoiler desligado")


def test_validacao_aceita_o_escudo():
    err, st = fa.validate({"ativo": True, "escudo_spoiler": False})
    assert err is None and st["escudo_spoiler"] is False
