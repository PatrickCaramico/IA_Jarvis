"""V9.5.1: comandos no bloqueio. "Abre o clima" responde (V9.6.3: sem cartão na tela) e um pedido feito
enquanto o JARVIS ainda fala a resposta anterior é atendido (antes voltava 409 e sumia em silêncio)."""
import asyncio

from core import runtime, session, speech, turns
from modules import access, sentinel, tools

FAKE = {"data": {"daily": {"temperature_2m_max": [30, 28], "temperature_2m_min": [20, 19], "weather_code": [61, 3],
                           "precipitation_probability_max": [90, 20]},
                 "current": {"weather_code": 61, "temperature_2m": 25}}, "place": "São Paulo"}


def ask(text, state="locked"):
    return asyncio.run(sentinel.classify_and_answer(text, state))


def test_abrir_clima_responde_sem_abrir_cartao(monkeypatch):
    monkeypatch.setattr(tools, "_fetch_weather", lambda city: FAKE)
    for frase in ("jarvis, abrir clima", "como está o clima?"):
        r = ask(frase)
        assert r["public"] and not r["requires_unlock"] and "open" not in r
        assert "25 graus" in r["reply"]


def test_abrir_outros_cartoes_pede_o_rosto():
    """V9.6.3: os cartões saíram do bloqueio: "aqui está o mercado" não mostraria nada. O pedido roda depois de entrar."""
    for frase in ("abre o mercado", "abre a água", "mostra os sistemas"):
        r = ask(frase)
        assert r["requires_unlock"] and "Aqui está" not in r["reply"], frase


def test_spotify_continua_protegido():
    assert ask("jarvis abre o spotify")["requires_unlock"]


def test_pedido_enquanto_fala_e_atendido(monkeypatch):
    sent = []

    async def fake_broadcast(msg):
        sent.append(msg)

    interrupted = []

    async def fake_interrupt():
        interrupted.append(True)
        session.busy = False

    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    monkeypatch.setattr(speech, "only_speaking", lambda: True)
    monkeypatch.setattr(speech, "interrupt", fake_interrupt)
    monkeypatch.setattr(speech, "speak", lambda text, **kw: asyncio.sleep(0))
    monkeypatch.setattr(access, "effective_state", lambda: "locked")
    session.busy = True
    try:
        r = asyncio.run(turns.handle_restricted_turn("abre o mercado"))
    finally:
        session.busy = False
    assert interrupted == [True]
    assert r["requires_unlock"]
    assert any(m.get("type") == "sentinel_reply" for m in sent)


def test_ocupado_de_verdade_responde_com_calma(monkeypatch):
    sent = []

    async def fake_broadcast(msg):
        sent.append(msg)

    async def no_sleep(_s):
        return None

    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    monkeypatch.setattr(speech, "only_speaking", lambda: False)
    monkeypatch.setattr(turns.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(access, "effective_state", lambda: "locked")
    session.busy = True
    try:
        r = asyncio.run(turns.handle_restricted_turn("abre o clima"))
    finally:
        session.busy = False
    assert r["status"] == "busy"
    assert r["response"].startswith("Um instante, senhor")
    assert sent and sent[0]["type"] == "sentinel_reply"
