"""V9.6: skill "Onde guardei?" (memória de objetos por voz)."""
import asyncio
import logging
from datetime import datetime, timedelta

import pytest

import skills.onde_guardei as og
from core import confirm
from core.skills import registry, router


def run(coro):
    return asyncio.run(coro)


def say(phrase):
    return run(router.try_fast_path(phrase))


# ------------------------------------------------------------------ frases
@pytest.mark.parametrize("phrase,args", [
    ("guardei o passaporte na gaveta do escritorio", {"objeto": "passaporte", "lugar": "na gaveta do escritorio", "verbo": "guardou"}),
    ("jarvis deixei a chave do carro em cima da geladeira", {"objeto": "chave do carro", "lugar": "em cima da geladeira", "verbo": "deixou"}),
    ("coloquei os documentos na pasta azul", {"objeto": "documentos", "lugar": "na pasta azul", "verbo": "colocou"}),
    ("botei o carregador dentro da mochila", {"objeto": "carregador", "lugar": "dentro da mochila", "verbo": "botou"}),
    ("eu guardei meu oculos no porta luvas", {"objeto": "oculos", "lugar": "no porta luvas", "verbo": "guardou"}),
    ("pus a tesoura embaixo da pia", {"objeto": "tesoura", "lugar": "embaixo da pia", "verbo": "pôs"}),
    ("escondi o presente atras do sofa", {"objeto": "presente", "lugar": "atras do sofa", "verbo": "escondeu"}),
])
def test_save_phrases(real_skills, phrase, args):
    sk, got = registry.match(phrase, phrase)
    assert sk.name == "guardar_objeto" and got == args


def test_save_keeps_accents_from_the_original():
    got = og._parse_save(og._norm("Guardei o passaporte na gaveta do escritório."), "Guardei o passaporte na gaveta do escritório.")
    assert got == {"objeto": "passaporte", "lugar": "na gaveta do escritório", "verbo": "guardou"}


@pytest.mark.parametrize("phrase,objeto", [
    ("onde eu guardei a chave do carro", "chave do carro"),
    ("onde deixei os documentos", "documentos"),
    ("onde e que eu coloquei o carregador", "carregador"),
    ("voce sabe onde eu guardei o passaporte", "passaporte"),
    ("onde esta o meu passaporte", "passaporte"),
    ("cade minha chave", "chave"),
    ("jarvis onde ta meu oculos", "oculos"),
])
def test_ask_phrases(real_skills, phrase, objeto):
    sk, got = registry.match(phrase, phrase)
    assert sk.name == "onde_esta_objeto" and got == {"objeto": objeto}


def test_ask_without_possessive_only_when_the_object_was_saved(real_skills):
    assert registry.match("onde esta o passaporte", "onde esta o passaporte") is None
    say("guardei o passaporte na gaveta")
    sk, got = registry.match("onde esta o passaporte", "onde esta o passaporte")
    assert sk.name == "onde_esta_objeto" and got == {"objeto": "passaporte"}


@pytest.mark.parametrize("phrase,skill_name", [
    ("esquece onde esta o passaporte", "esquecer_objeto"),
    ("apaga o registro do passaporte", "esquecer_objeto"),
    ("o que eu ja guardei", "listar_objetos"),
    ("quais objetos eu guardei", "listar_objetos"),
])
def test_forget_and_list_phrases(real_skills, phrase, skill_name):
    sk, _ = registry.match(phrase, phrase)
    assert sk.name == skill_name


@pytest.mark.parametrize("phrase", [
    "guarde isso comprar leite",  # anotação (modules/tools.py)
    "anota comprar pao",
    "guarda o ultimo copiado",  # skills/copiados.py
    "o que eu guardei sobre a viagem",  # skills/memoria_busca.py
    "onde esta o video que gravei ontem",  # busca de arquivos (modules/files.py)
    "onde esta a foto da praia",
    "cade o pdf do contrato",
    "onde fica a farmacia mais perto",  # IA
    "onde esta o neymar",
    "lembre que eu gosto de cafe",  # memória
    "deixei de fumar",
    "me avise em 10 minutos",
])
def test_legacy_phrases_are_not_captured(real_skills, phrase):
    match = registry.match(phrase, phrase)
    assert match is None or not match[0].module.endswith("onde_guardei"), match


# ------------------------------------------------------------------ execução
def test_save_then_ask(real_skills):
    assert say("Guardei o passaporte na gaveta do escritório").speech == "Anotado, senhor: passaporte na gaveta do escritório."
    result = say("onde está o meu passaporte?")
    assert result.speech == "Na gaveta do escritório, senhor. O senhor guardou lá hoje."
    assert result.cards[0]["data"]["tag"] == "ONDE GUARDEI"


def test_saving_again_replaces_and_keeps_history(real_skills):
    say("guardei o passaporte na mesa")
    for n in range(1, 7):
        result = say(f"guardei o passaporte na gaveta {n}")
    assert result.speech == "Anotado, senhor: passaporte agora na gaveta 6. Antes estava na gaveta 5."
    item = og._load()["itens"]["passaporte"]
    assert item["lugar"] == "na gaveta 6" and len(item["historico"]) == og.HISTORY
    assert say("onde eu guardei o passaporte").speech.startswith("Na gaveta 6, senhor.")


def test_not_found(real_skills):
    assert say("onde eu guardei o guarda chuva").speech == "Não tenho registro de onde o senhor guardou isso."


def test_similar_name_offers_and_sim_answers(real_skills):
    say("deixei a chave do carro em cima da geladeira")
    result = say("onde eu deixei a chave")
    assert result.pending and "O senhor quer dizer chave do carro?" in result.speech
    assert run(confirm.answer("sim")).startswith("Em cima da geladeira, senhor.")


def test_relative_dates():
    now = datetime(2026, 11, 30, 15, 0)  # segunda-feira
    assert og.when_text((now - timedelta(hours=3)).isoformat(), now) == "hoje"
    assert og.when_text((now - timedelta(days=1)).isoformat(), now) == "ontem"
    assert og.when_text((now - timedelta(days=2)).isoformat(), now) == "no sábado"
    assert og.when_text((now - timedelta(days=4)).isoformat(), now) == "na quinta-feira"
    assert og.when_text((now - timedelta(days=9)).isoformat(), now) == "na semana passada"
    assert og.when_text(datetime(2026, 11, 3).isoformat(), now) == "no dia 3"
    assert og.when_text(datetime(2026, 10, 3).isoformat(), now) == "no dia 3 de outubro"


def test_old_date_in_the_answer(real_skills, monkeypatch):
    say("guardei o passaporte na gaveta")
    data = og._load()
    data["itens"]["passaporte"]["quando"] = (datetime.now() - timedelta(days=1)).isoformat(timespec="seconds")
    og._save(data)
    assert say("onde eu guardei o passaporte").speech == "Na gaveta, senhor. O senhor guardou lá ontem."


def test_forget_only_after_yes(real_skills):
    say("guardei o passaporte na gaveta")
    result = say("esquece onde está o passaporte")
    assert result.pending and "Apago o registro de onde está passaporte" in result.speech
    assert "passaporte" in og._load()["itens"]
    assert run(confirm.answer("sim")) == "Pronto, senhor. Esqueci onde estava passaporte."
    assert "passaporte" not in og._load()["itens"]


def test_list_speaks_five_and_cards_the_rest(real_skills):
    assert "Ainda não anotei" in say("o que eu já guardei?").speech
    for n in range(7):
        say(f"guardei o objeto {n} na gaveta {n}")
    result = say("o que eu já guardei?")
    assert result.speech.startswith("7 objetos anotados, senhor:") and result.speech.endswith("E mais 2 no cartão.")
    assert len(result.cards[0]["data"]["rows"]) == 7


def test_profiles_are_separate(real_skills, tmp_path, monkeypatch):
    from modules import profiles

    for module_name, attr, _ in profiles.PERSONAL_FILES:  # o monkeypatch devolve tudo no fim
        module = profiles.module_of(module_name)
        if hasattr(module, attr):
            monkeypatch.setattr(module, attr, getattr(module, attr))
    monkeypatch.setattr(profiles.settings, "DATA_DIR", tmp_path)
    monkeypatch.setattr(profiles, "_active", "__nenhum__")
    profiles._point_modules_to(profiles.OWNER_ID)
    monkeypatch.setattr(profiles, "_active", profiles.OWNER_ID)

    say("guardei o passaporte na gaveta")
    pid = profiles.create("Ana")
    profiles.activate(pid)
    assert og._PATH == profiles.PROFILES_DIR / pid / "objetos.json"
    assert say("onde eu guardei o passaporte").speech == "Não tenho registro de onde o senhor guardou isso."
    profiles.activate_owner()
    assert say("onde eu guardei o passaporte").speech.startswith("Na gaveta")


def test_write_failure_is_honest(real_skills, monkeypatch, caplog):
    def boom(data):
        raise OSError("disco cheio")

    monkeypatch.setattr(og, "_save", boom)
    with caplog.at_level(logging.ERROR, logger="jarvis.skills.onde_guardei"):
        result = say("guardei o passaporte na gaveta")
    assert result.ok is False and "Não consegui anotar" in result.speech
    assert any(r.exc_info for r in caplog.records)
    assert og._load()["itens"] == {}
