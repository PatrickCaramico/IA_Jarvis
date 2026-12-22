"""V9.6.2: com a central travada, o JARVIS dizia "Tenho um aviso novo, senhor. Libere a central para ver os detalhes",
mas ao liberar não aparecia nada. Agora os avisos ficam guardados e aparecem (cartão + uma frase) na liberação."""
import asyncio
import time

import pytest

from core import runtime, speech, watchers
from modules import access, prefs, triggers
from skills import o_que_perdi as perdi


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def capture(monkeypatch):
    sent, spoken = [], []

    async def bc(msg):
        sent.append(msg)

    async def say(text):
        spoken.append(text)

    async def no_sleep(_s):
        return None

    monkeypatch.setattr(runtime.manager, "broadcast", bc)
    monkeypatch.setattr(speech, "say_quietly", say)
    monkeypatch.setattr(perdi.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(perdi, "_next_commitment", lambda now: None)
    monkeypatch.setattr(triggers, "is_quiet", lambda now: False)
    monkeypatch.setattr(prefs, "is_silent_mode", lambda: False)
    watchers.take_held()
    yield sent, spoken
    watchers.take_held()
    access.reset_for_tests(access.UNLOCKED)


def _flush():
    async def go():
        await asyncio.sleep(0)
    run(go())


def test_aviso_com_central_travada_fica_guardado(capture, monkeypatch):
    sent, _ = capture
    monkeypatch.setattr(access, "is_restricted", lambda: True)
    run(watchers.deliver_alert("match_soon", "O jogo do Palmeiras contra Toluca começa em 30 minutos."))
    assert sent[0]["text"] == watchers.TRIGGER_LOCKED_TEXT
    held = watchers.take_held()
    assert [h["text"] for h in held] == ["O jogo do Palmeiras contra Toluca começa em 30 minutos."]
    assert watchers.take_held() == []


def test_central_liberada_nao_guarda(capture):
    access.reset_for_tests(access.UNLOCKED)
    run(watchers.deliver_alert("cpu_high", "Processador alto."))
    assert watchers.take_held() == []


def test_guarda_no_maximo_dez(capture):
    for i in range(15):
        watchers.hold("x", f"aviso {i}")
    held = watchers.take_held()
    assert len(held) == watchers.HELD_MAX and held[-1]["text"] == "aviso 14"


def test_volta_curta_mostra_os_avisos(capture):
    sent, spoken = capture
    access.reset_for_tests(access.UNLOCKED)
    lineup_card = {"type": "lineup", "data": {"team": "Palmeiras"}}
    held = [{"kind": "fan", "text": "Senhor, saiu a escalação do Palmeiras para hoje.", "card": lineup_card},
            {"kind": "match_soon", "text": "O jogo do Palmeiras contra Toluca começa em 30 minutos.", "card": None}]

    async def go():
        await perdi._show_held(held)
        await asyncio.sleep(0)

    run(go())
    cards = sent[0]["cards"]
    assert cards[0]["data"]["tag"] == "ENQUANTO A CENTRAL ESTAVA TRAVADA"
    assert [r["value"] for r in cards[0]["data"]["rows"]] == [h["text"] for h in held]
    assert lineup_card in cards
    assert spoken == ["Senhor, enquanto a central estava travada: 2 avisos. O último: "
                      "O jogo do Palmeiras contra Toluca começa em 30 minutos."]


def test_silencio_mostra_sem_falar(capture, monkeypatch):
    sent, spoken = capture
    monkeypatch.setattr(prefs, "is_silent_mode", lambda: True)
    run(perdi._show_held([{"kind": "x", "text": "Aviso.", "card": None}]))
    _flush()
    assert sent and spoken == []


def test_resumo_da_volta_nao_repete_o_aviso(capture):
    from modules import event_log

    sent, spoken = capture
    access.reset_for_tests(access.UNLOCKED)
    text = "Previsão de chuva amanhã: 91% de chance."
    event_log.add("trigger", "rain_tomorrow", text)
    held = [{"kind": "rain_tomorrow", "text": text, "card": None},
            {"kind": "fan", "text": "Senhor, saiu a escalação do Palmeiras para hoje.", "card": None}]

    async def go():
        await perdi._welcome_back(time.time() - 1800, time.time(), held=held)
        await asyncio.sleep(0)

    run(go())
    rows = [r["value"] for r in sent[0]["cards"][0]["data"]["rows"]]
    assert rows.count(text) == 1 and "Senhor, saiu a escalação do Palmeiras para hoje." in rows
    assert spoken[0].startswith("Bem-vindo de volta, senhor. Senhor, saiu a escalação")


def test_escalacao_com_central_travada_fica_guardada(capture, monkeypatch):
    from skills import escalacao

    monkeypatch.setattr(access, "is_restricted", lambda: True)
    monkeypatch.setattr(escalacao, "card", lambda lineup: {"type": "lineup", "data": {}})
    monkeypatch.setattr(escalacao, "plain_lineup", lambda lineup: "Titulares")
    monkeypatch.setattr(runtime, "notify", lambda *a, **k: None)
    run(escalacao._announce({"name": "Palmeiras"}, {"team": "palmeiras"}))
    _flush()
    held = watchers.take_held()
    assert held and held[0]["kind"] == "fan" and held[0]["card"] == {"type": "lineup", "data": {}}
