"""V9.6.2: Skill YouTube — abre o vídeo/canal direto. A rede é trocada por páginas falsas do YouTube."""
import asyncio
import json

import pytest

import skills.youtube as yt
from core.skills import executor, registry
from modules import agents


def run(coro):
    return asyncio.run(coro)


def _page(data: dict) -> str:
    return f"<html><script>var ytInitialData = {json.dumps(data)};</script></html>"


def _video(vid, title, channel="Canal X"):
    return {"videoRenderer": {"videoId": vid, "title": {"runs": [{"text": title}]},
                              "ownerText": {"runs": [{"text": channel}]}}}


SEARCH = _page({"contents": {"sectionListRenderer": {"contents": [
    {"itemSectionRenderer": {"contents": [_video("AAAAAAAAAAA", "Coldplay - Yellow (Official Video)", "Coldplay"),
                                          _video("BBBBBBBBBBB", "Yellow ao vivo")]}}]}}})
CHANNELS = _page({"contents": [{"channelRenderer": {
    "channelId": "UC123", "title": {"simpleText": "Casimiro"},
    "navigationEndpoint": {"browseEndpoint": {"canonicalBaseUrl": "/@Casimiro"}}}}]})
# aba Vídeos no formato novo (lockupViewModel)
CHANNEL_VIDEOS = _page({"tabs": [{"richItemRenderer": {"content": {"lockupViewModel": {
    "contentId": "CCCCCCCCCCC", "contentType": "LOCKUP_CONTENT_TYPE_VIDEO",
    "metadata": {"lockupMetadataViewModel": {"title": {"content": "React do jogo de ontem"}}}}}}}]})


@pytest.fixture
def web(monkeypatch):
    calls = []

    def fake_fetch(url):
        calls.append(url)
        if "sp=EgIQAg" in url:
            return CHANNELS
        if url.endswith("/videos") or "/search?query=" in url:
            return CHANNEL_VIDEOS
        return SEARCH

    monkeypatch.setattr(yt, "_fetch", fake_fetch)
    return calls


@pytest.mark.parametrize("phrase, name, args", [
    ("toca coldplay yellow no youtube", "youtube_video", {"acao": "video", "busca": "coldplay yellow"}),
    ("jarvis coloca lofi pra estudar no youtube", "youtube_video", {"acao": "video", "busca": "lofi pra estudar"}),
    ("abre o video de receita de pao no youtube", "youtube_video", {"acao": "video", "busca": "receita de pao"}),
    ("abre o youtube e toca coldplay", "youtube_video", {"acao": "video", "busca": "coldplay"}),
    ("abre o ultimo video do felipe neto", "youtube_video", {"acao": "ultimo", "canal": "felipe neto"}),
    ("toca o video mais recente do canal do casimiro no youtube", "youtube_video",
     {"acao": "ultimo", "canal": "casimiro"}),
    ("abre o video de minecraft do canal do authentic", "youtube_video",
     {"acao": "video_canal", "busca": "minecraft", "canal": "authentic"}),
    ("abre o canal do casimiro no youtube", "youtube_canal", {"canal": "casimiro"}),
    ("entra no canal da nath financas", "youtube_canal", {"canal": "nath financas"}),
])
def test_frases_viram_a_skill_certa(real_skills, phrase, name, args):
    sk, got = registry.match(phrase, phrase)
    assert sk.name == name
    assert got == args


@pytest.mark.parametrize("phrase", [
    "abre o youtube",                     # legado: abre o site
    "procura lofi no youtube",            # agente de pesquisa (busca)
    "abre o youtube e pesquisa receita de bolo",
    "pesquisa no youtube lofi na tela",   # segunda tela
    "toca coldplay",                      # Spotify
    "toca coldplay no spotify",
])
def test_frases_que_nao_sao_desta_skill(real_skills, phrase):
    got = registry.match(phrase, phrase)
    assert got is None or not got[0].name.startswith("youtube")


def test_agente_de_pesquisa_nao_pega_mais_o_toca():
    assert agents.SearchAgent().match("toca coldplay no youtube", "toca Coldplay no YouTube") is None
    assert agents.SearchAgent().match("procura lofi no youtube", "procura lofi no YouTube") == {"query": "lofi"}


def test_abre_o_primeiro_video_da_busca(real_skills, web, monkeypatch):
    opened = []

    async def fake_open(url):
        opened.append(url)

    monkeypatch.setattr(executor, "_open_on_device", fake_open)
    r = run(executor.execute("youtube_video", {"acao": "video", "busca": "coldplay yellow"}))
    assert r.ok and opened == ["https://www.youtube.com/watch?v=AAAAAAAAAAA"]
    assert r.speech == "Abrindo Coldplay - Yellow (Official Video), de Coldplay, senhor."
    assert "sp=EgIQAQ" in web[0]  # só vídeos (sem canais nem playlists)


def test_ultimo_video_do_canal(real_skills, web):
    r = yt.run("ultimo", canal="casimiro")
    assert r.url == "https://www.youtube.com/watch?v=CCCCCCCCCCC"
    assert "mais recente de Casimiro" in r.speech
    assert web[1] == "https://www.youtube.com/@Casimiro/videos"


def test_video_dentro_do_canal_e_canal(real_skills, web):
    r = yt.run("video_canal", busca="minecraft", canal="casimiro")
    assert r.url.endswith("CCCCCCCCCCC") and web[1] == "https://www.youtube.com/@Casimiro/search?query=minecraft"
    c = yt.run("canal", canal="casimiro")
    assert c.url == "https://www.youtube.com/@Casimiro" and c.speech == "Abrindo o canal Casimiro, senhor."


def test_escolhe_o_canal_com_o_nome_pedido():
    """Na busca real, "casimiro" trazia primeiro "Cortes do Casimito"; o canal certo é o de nome igual."""
    found = [{"title": "Cortes do Casimito [OFICIAL]", "url": "https://www.youtube.com/@CortesdoCasimitoOFICIAL"},
             {"title": "Casimiro", "url": "https://www.youtube.com/@CasimiroMiguel"}]
    assert yt.best_channel("casimiro", found)["title"] == "Casimiro"
    assert yt.best_channel("nath financas", [{"title": "Outra", "url": "x"},
                                             {"title": "Nath Finanças", "url": "y"}])["url"] == "y"
    assert yt.best_channel("ninguem", found) == found[0]  # nada bate: fica o 1º da busca
    assert yt.best_channel("x", []) is None


def test_sem_resultado_abre_a_busca_e_diz_a_verdade(real_skills, monkeypatch):
    monkeypatch.setattr(yt, "_fetch", lambda url: "<html>consentimento</html>")
    r = yt.run("video", busca="algo raro")
    assert not r.ok and r.url == "https://www.youtube.com/results?search_query=algo+raro"
    assert "abri a busca" in r.speech.lower()
    c = yt.run("canal", canal="ninguem")
    assert not c.ok and "não encontrei o canal" in c.speech.lower()


def test_erro_de_rede_vai_pro_log_e_abre_a_busca(real_skills, monkeypatch, caplog):
    def boom(url):
        raise TimeoutError("sem rede")

    monkeypatch.setattr(yt, "_fetch", boom)
    r = yt.run("video", busca="coldplay")
    assert not r.ok and "youtube.com/results" in r.url
    assert "não respondeu como eu esperava" in r.speech
    assert any("YouTube: não consegui ler" in rec.message for rec in caplog.records)


def test_parametros_faltando(real_skills):
    assert "qual vídeo" in run(executor.execute("youtube_video", {"acao": "video"})).speech.lower()
    assert "qual canal" in run(executor.execute("youtube_video", {"acao": "ultimo"})).speech.lower()
