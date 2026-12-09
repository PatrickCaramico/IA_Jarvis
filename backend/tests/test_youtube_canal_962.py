"""V9.6.2: "pesquisa o canal da Casé TV no YouTube" respondia "Pesquisando…" e não abria nada.

Três causas: (1) a frase ia para o agente de pesquisa, não para a skill do canal; (2) "case tv" escolhia um canal
pequeno chamado "Case TV" em vez da CazéTV (agora o nome bate também pelo som e o desempate é por inscritos);
(3) com a preferência "perguntar o navegador", agentes e skills guardavam o site e não perguntavam nada."""
import asyncio

import pytest

from core.skills import registry
from modules import agents, browser_choice
from modules.quick_replies import _norm
from skills import youtube as yt


def run(coro):
    return asyncio.run(coro)


def match(phrase):
    hit = registry.match(_norm(phrase), phrase)
    return (hit[0].name, hit[1]) if hit else (None, None)


@pytest.mark.parametrize("phrase", ["pesquisa o canal da Casé TV no YouTube", "procura o canal da Casé TV no YouTube",
                                    "busca o canal da Casé TV no YouTube", "me mostra o canal da Casé TV no YouTube",
                                    "abre o YouTube no canal da Casé TV", "abre o canal da Casé TV no YouTube"])
def test_frases_de_canal_vao_para_a_skill(real_skills, phrase):
    assert match(phrase) == ("youtube_canal", {"canal": "case tv"})
    assert not any(a.match(_norm(phrase), phrase) for a in agents.AGENTS)


def test_pesquisa_comum_continua_no_agente(real_skills):
    phrase = "pesquisa receita de bolo no YouTube"
    assert match(phrase)[0] is None
    assert agents.SearchAgent().match(_norm(phrase), phrase) == {"query": "receita de bolo"}


def test_abre_nome_no_youtube(real_skills):
    assert match("abre a Casé TV no YouTube") == ("youtube_video", {"acao": "abrir", "busca": "case tv"})
    assert match("abre o youtube") == (None, None)
    assert match("toca Coldplay Yellow no YouTube")[1]["acao"] == "video"


@pytest.mark.parametrize("text,n", [("42,1 mi de inscritos", 42_100_000), ("257 mil inscritos", 257_000),
                                    ("1,9 mil inscritos", 1_900), ("1.2M subscribers", 1_200_000), ("@CazeTV", 0)])
def test_inscritos(text, n):
    assert yt.subscribers(text) == n


FOUND = [{"title": "CazéTV", "url": "https://www.youtube.com/@CazeTV", "subs": 42_100_000},
         {"title": "Cortes da CazéTV", "url": "https://www.youtube.com/@cazetv-cortes", "subs": 257_000},
         {"title": "Case TV", "url": "https://www.youtube.com/@casetvcgmg", "subs": 1_900}]


def test_canal_pelo_som_e_pelos_inscritos():
    assert yt.best_channel("case tv", FOUND)["title"] == "CazéTV"
    assert yt.best_channel("caze tv", FOUND)["title"] == "CazéTV"
    felipe = [{"title": "Felipe Neto", "url": "https://www.youtube.com/@felipenetovlog", "subs": 490_000},
              {"title": "Felipe Neto", "url": "https://www.youtube.com/@felipeneto", "subs": 48_200_000}]
    assert yt.best_channel("felipe neto", felipe)["url"].endswith("@felipeneto")


def test_abrir_vira_canal_ou_video(monkeypatch):
    monkeypatch.setattr(yt, "find_channel", lambda q: FOUND[0])
    res = yt.run("abrir", busca="case tv")
    assert res.url.endswith("@CazeTV") and "canal CazéTV" in res.speech
    monkeypatch.setattr(yt, "find_channel", lambda q: FOUND[2])
    monkeypatch.setattr(yt, "search_videos", lambda q: [{"id": "abc", "title": "Gol", "channel": "X"}])
    assert yt.run("abrir", busca="gol do palmeiras").url.endswith("watch?v=abc")


@pytest.fixture
def ask_browser(monkeypatch):
    from core import runtime
    from modules import tools

    sent = []

    async def fake_broadcast(msg):
        sent.append(msg)

    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    monkeypatch.setattr(browser_choice, "installed", lambda: [{"key": "chrome", "name": "Chrome"},
                                                              {"key": "edge", "name": "Edge"}])
    monkeypatch.setattr(tools, "_open_in_default_browser", lambda url: browser_choice.request(url))
    browser_choice.clear()
    yield sent
    browser_choice.clear()


def test_agente_pergunta_o_navegador(ask_browser):
    reply = run(agents.handle("pesquisa receita de bolo no YouTube"))
    assert reply.startswith("Pesquisando receita de bolo no YouTube") and "Em qual navegador, senhor? Chrome ou Edge?" in reply
    assert any(m.get("type") == "browser_choice" for m in ask_browser)


def test_skill_pergunta_o_navegador(real_skills, ask_browser, monkeypatch):
    from core.skills import router

    monkeypatch.setattr(yt, "find_channel", lambda q: FOUND[0])
    res = run(router.try_fast_path("pesquisa o canal da Casé TV no YouTube"))
    assert "Abrindo o canal CazéTV" in res.speech and "Em qual navegador" in res.speech


def test_sem_pergunta_quando_ja_abriu(ask_browser, monkeypatch):
    from modules import tools

    monkeypatch.setattr(tools, "_open_in_default_browser", lambda url: None)
    assert run(agents.handle("pesquisa receita de bolo no YouTube")) == "Pesquisando receita de bolo no YouTube, senhor."
