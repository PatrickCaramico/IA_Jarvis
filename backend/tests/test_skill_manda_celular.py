"""V9.6: skill "Me manda isso no celular". Notificação, memória e aparelhos são falsos."""
import asyncio
import logging
from datetime import datetime, timedelta

import pytest

import skills.manda_celular as mc
from core import runtime, voice_route
from core.skills import executor, registry, router
from modules import access, device_access, memory


def run(coro):
    return asyncio.run(coro)


def say(phrase):
    return run(router.try_fast_path(phrase))


@pytest.fixture
def phone(real_skills, monkeypatch):
    sent = []
    state = {"devices": [{"id": "a1", "name": "Moto G", "kind": "celular"}]}
    monkeypatch.setattr(runtime, "notify", lambda kind, title, body, **k: sent.append((kind, title, body)) or {})
    monkeypatch.setattr(device_access, "list_devices", lambda: list(state["devices"]))
    mc.reset_for_tests()
    return sent, state


def talk(user, assistant, ago_s=10):
    memory.add_conversation(user, assistant)
    data = memory._load()
    data["conversation"][-1]["at"] = (datetime.now() - timedelta(seconds=ago_s)).isoformat(timespec="seconds")
    memory._save(data)


@pytest.mark.parametrize("phrase", [
    "manda isso pro celular", "me manda no celular", "joga isso no meu celular",
    "envia essa resposta pro celular", "jarvis manda pro meu celular", "passa isso pro celular por favor",
])
def test_phrases(real_skills, phrase):
    sk, args = registry.match(phrase, phrase)
    assert sk.name == "manda_pro_celular" and args == {}


@pytest.mark.parametrize("phrase", [
    "manda mensagem pro joao", "manda no whatsapp pro joao dizendo oi", "envia uma mensagem para a maria",
    "manda o chrome pro monitor 2", "manda isso pro monitor principal", "parear o celular",
    "acha meu celular", "onde esta meu celular", "manda um email pro chefe",
])
def test_other_phrases_are_not_captured(real_skills, phrase):
    match = registry.match(phrase, phrase)
    assert match is None or match[0].name != "manda_pro_celular", match


def test_sends_the_previous_answer_without_markdown(phone):
    sent, _ = phone
    talk("Jarvis, me explica juros compostos", "**Juros compostos** são juros sobre juros.\n\n- Rende mais\n- Com o tempo")
    assert say("manda isso pro celular").speech == "Enviado para o seu celular, senhor."
    kind, title, body = sent[0]
    assert kind == "handoff" and title == "Sobre: Me explica juros compostos"
    assert "**" not in body and body.startswith("Juros compostos são juros sobre juros.") and "• Rende mais" in body
    assert "manda isso" not in body  # não manda o próprio pedido


def test_long_answer_is_cut(phone):
    sent, _ = phone
    talk("receita de panqueca", "palavra " * 400)
    say("me manda no celular")
    body = sent[0][2]
    assert len(body) <= mc.MAX_CHARS and body.endswith("…")


def test_link_goes_at_the_end(phone):
    sent, _ = phone
    executor.notify({"kind": "skill", "name": "abrir_site", "url": "https://exemplo.com/receita"})
    talk("abre a receita", "Abri a receita, senhor.", ago_s=1)
    say("manda isso pro celular")
    assert sent[0][2] == "Abri a receita, senhor.\n\nhttps://exemplo.com/receita"


def test_old_link_does_not_go(phone):
    sent, _ = phone
    executor.notify({"kind": "skill", "name": "abrir_site", "url": "https://velho.com"})
    mc._last_url["at"] -= 3600
    talk("que horas sao", "São três horas, senhor.", ago_s=1)
    say("manda isso pro celular")
    assert "velho.com" not in sent[0][2]


def test_nothing_recent(phone):
    sent, _ = phone
    assert say("manda isso pro celular").speech == "Ainda não tenho uma resposta recente para enviar, senhor."
    talk("oi", "Olá, senhor.", ago_s=3 * 3600)
    assert say("manda isso pro celular").speech == "Ainda não tenho uma resposta recente para enviar, senhor."
    assert sent == []


def test_no_paired_phone(phone):
    sent, state = phone
    state["devices"] = [{"id": "b2", "name": "Notebook", "kind": "pc"}]
    talk("oi", "Olá, senhor.")
    assert "Não encontrei um celular pareado" in say("manda isso pro celular").speech
    assert sent == []


def test_request_from_the_phone_itself(phone):
    sent, _ = phone
    talk("oi", "Olá, senhor.")
    token = voice_route.set_remote(True)
    try:
        assert say("manda isso pro celular").speech == "O senhor já está com a resposta no celular."
    finally:
        voice_route.reset_remote(token)
    assert sent == []


def test_notify_failure_is_honest(phone, monkeypatch, caplog):
    talk("oi", "Olá, senhor.")

    def boom(*a):
        raise OSError("disco cheio")

    monkeypatch.setattr(runtime, "notify", boom)
    with caplog.at_level(logging.ERROR, logger="jarvis.skills.manda_celular"):
        result = say("manda isso pro celular")
    assert result.ok is False and "Não consegui enviar" in result.speech
    assert any(r.exc_info for r in caplog.records)


def test_locked_central_does_not_send(phone, credentials):
    # `credentials` finge um perfil cadastrado: sem ele (no CI) a central "travada" não restringe nada
    sent, _ = phone
    talk("oi", "Olá, senhor.")
    access.reset_for_tests(access.LOCKED)
    assert access.is_restricted()
    result = say("manda isso pro celular")
    assert sent == [] and (result is None or "Enviado" not in result.speech)


def test_plain_and_cut_helpers():
    assert mc.plain("# Título\n[site](https://a.com) e `codigo`") == "Título\nsite (https://a.com) e codigo"
    assert mc.cut("abc", 10) == "abc"
