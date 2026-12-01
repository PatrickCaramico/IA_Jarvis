"""V9.6.1: "guarda meu trabalho" / "volta pro projeto X". As skills de janelas e abas e o Spotify são falsos."""
import asyncio

import pytest

import skills.projeto as pj
from core.skills import registry, router
from core.skills.base import SkillContext, SkillResult

SONG = {"track_uri": "spotify:track:1", "context_uri": "spotify:playlist:9", "position_ms": 61000,
        "title": "Back In Black", "artist": "AC/DC"}


@pytest.fixture
def pc(real_skills, monkeypatch):
    state = {"calls": [], "fail": set(), "music": dict(SONG), "resumed": []}

    async def fake_call(self, name, **args):
        state["calls"].append((name, args))
        return SkillResult(ok=name not in state["fail"], speech="ok")

    monkeypatch.setattr(SkillContext, "call", fake_call)
    monkeypatch.setattr(pj, "_music_snapshot", lambda: state["music"])
    monkeypatch.setattr(pj, "_music_resume", lambda snap: state["resumed"].append(snap))
    return state


def say(phrase):
    return asyncio.run(router.try_fast_path(phrase))


@pytest.mark.parametrize("phrase,name,args", [
    ("guarda meu trabalho", "guardar_trabalho", {"nome": "trabalho"}),
    ("jarvis guarda meu trabalho como estudo", "guardar_trabalho", {"nome": "estudo"}),
    ("salva o meu trabalho como cliente acme", "guardar_trabalho", {"nome": "cliente acme"}),
    ("volta pro projeto estudo", "voltar_projeto", {"nome": "estudo"}),
    ("retoma o trabalho cliente acme", "voltar_projeto", {"nome": "cliente acme"}),
    ("quais trabalhos eu guardei", "listar_trabalhos", {}),
])
def test_phrases(pc, phrase, name, args):
    sk, got = registry.match(phrase, phrase)
    assert sk.name == name and got == args


@pytest.mark.parametrize("phrase", [
    "salva esse layout como estudo", "salva as abas como sessao estudo", "anota um projeto: site novo",
    "quais sao meus projetos", "salva o projeto estudo", "volta pro trabalho",  # sem trabalho guardado
    "guarda meu espaco de trabalho como estudo",
])
def test_other_phrases(pc, phrase):
    match = registry.match(phrase, phrase)
    assert match is None or not match[0].module.endswith("projeto"), match


def test_save_and_restore_everything(pc):
    result = say("guarda meu trabalho como estudo")
    assert result.speech == ("Trabalho estudo guardado, senhor: as janelas, as abas e a música. "
                             "Para voltar, diga: volta pro projeto estudo.")
    assert pc["calls"] == [("salvar_workspace", {"nome": "estudo"}), ("sessao_navegador", {"acao": "salvar", "nome": "estudo"})]
    pc["calls"].clear()
    assert say("volta pro projeto estudo").speech == "De volta ao estudo, senhor: as janelas, as abas e a música."
    assert pc["calls"] == [("abrir_workspace", {"nome": "estudo"}), ("sessao_navegador", {"acao": "abrir", "nome": "estudo"})]
    assert pc["resumed"] == [SONG]


def test_partial_save_is_honest(pc):
    pc["fail"].add("sessao_navegador")
    pc["music"] = None
    result = say("guarda meu trabalho")
    assert result.speech.startswith("Trabalho trabalho guardado, senhor: as janelas.")
    assert pj._load()["trabalho"]["abas"] is False
    assert registry.match("volta pro trabalho", "volta pro trabalho")[0].name == "voltar_projeto"
    assert say("volta pro trabalho").speech == "De volta ao trabalho, senhor: as janelas."


def test_nothing_saved(pc):
    pc["fail"].update({"salvar_workspace", "sessao_navegador"})
    pc["music"] = None
    result = say("guarda meu trabalho")
    assert result.ok is False and "Não consegui guardar nada" in result.speech
    assert pj._load() == {}


def test_restore_failures_are_said(pc, monkeypatch):
    say("guarda meu trabalho como estudo")

    def broken(snap):
        raise RuntimeError("sem aparelho")

    pc["fail"].add("abrir_workspace")
    monkeypatch.setattr(pj, "_music_resume", broken)
    result = say("volta pro projeto estudo")
    assert result.speech == "De volta ao estudo, senhor: as abas. Não consegui as janelas e a música."


def test_unknown_project_and_list(pc):
    assert "Não tenho um trabalho estudo" in say("volta pro projeto estudo").speech
    say("guarda meu trabalho como estudo")
    say("guarda meu trabalho como cliente")
    assert say("quais trabalhos eu guardei").speech == "Guardei 2 trabalhos, senhor: cliente e estudo."
