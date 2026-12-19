"""V9.6.3: pós-sessão do Modo Fã — "já assisti" pergunta a nota, guarda nota e impressão, e o JARVIS pergunta
como foi 3 horas depois da sessão."""
import asyncio
from datetime import datetime, timedelta

import pytest

import skills.modo_fa as skill_fa
from core import runtime
from core.skills import registry, router
from modules import memory_index
from modules import modo_fa as fa
from modules import prefs


def run(coro):
    return asyncio.run(coro)


def say(phrase):
    return run(router.try_fast_path(phrase))


@pytest.fixture
def events(monkeypatch):
    got = []

    async def broadcast(event):
        got.append(event)

    monkeypatch.setattr(runtime.manager, "broadcast", broadcast)
    return got


@pytest.fixture
def lembrancas(monkeypatch):
    got = []
    monkeypatch.setattr(memory_index, "add", lambda kind, body, title="", at=None: got.append((kind, body, title)))
    return got


def _ligado(**extra):
    alvo = (datetime.now() - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M")
    prefs.update(modo_fa={"ativo": True, "titulo": "Vingadores: Doomsday", "sessao": alvo,
                          "cinema": "Cinemark Tietê", **extra})


def test_ja_assisti_pergunta_a_nota_e_guarda(real_skills, events, lembrancas):
    _ligado()
    r = say("voltei do cinema")
    assert r.speech.endswith("Que nota o senhor dá ao filme, de 0 a 10?")
    st = fa.get()
    assert st["assistido"] and not st["ativo"] and st["assistido_em"] and st["nota"] is None
    assert r.cards[0]["data"]["tag"] == "MISSÃO CUMPRIDA"
    assert lembrancas and "Vingadores: Doomsday" in lembrancas[0][1] and "Cinemark Tietê" in lembrancas[0][1]


@pytest.mark.parametrize("frase,nota", [("nota 9", 9), ("9", 9), ("dou nota dez pro filme", 10), ("nove", 9)])
def test_nota_logo_depois(real_skills, events, lembrancas, frase, nota):
    _ligado()
    say("ja assisti o filme")
    r = say(frase)
    assert r is not None and r.speech.startswith(f"Nota {nota} registrada.")
    assert fa.get()["nota"] == nota
    assert f"Nota do senhor: {nota} de 10." in lembrancas[-1][1]
    assert "achei o filme" in r.speech  # pergunta o que achou


def test_impressao_e_depois_a_nota(real_skills, events, lembrancas):
    _ligado()
    say("ja assisti o filme")
    r = say("achei o filme incrível, o vilão é assustador")
    assert r.speech.startswith("Anotado, senhor.") and r.speech.endswith("E a nota, de 0 a 10?")
    assert "vilão é assustador" in fa.get()["impressao"]
    r = say("nota 8")
    assert r.speech == "Nota 8 registrada. O ferro aprova, senhor."


def test_numero_solto_nao_vira_nota_fora_da_hora(real_skills, events):
    _ligado()
    assert say("9") is None or fa.get().get("nota") is None  # sem "já assisti": não é nota
    say("ja assisti o filme")
    st = fa.get()
    st["assistido_em"] = (datetime.now() - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M")
    fa.save(st)
    assert fa.parse_nota("9", fa.get()) is None  # passou dos 10 minutos: só "nota 9"
    assert fa.parse_nota("nota 9", fa.get()) == 9
    st["assistido_em"] = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")
    fa.save(st)
    assert fa.parse_nota("nota 9", fa.get()) is None  # depois de 2 dias, não


def test_frases_comuns_nao_viram_nota(real_skills, events):
    _ligado()
    say("ja assisti o filme")
    for frase in ("anota isso", "voltei", "cheguei em casa"):
        hit = registry.match(frase, frase)
        assert hit is None or hit[0].name not in ("modo_fa_nota", "modo_fa_impressao"), frase


def test_pos_sessao_pergunta_3h_depois_uma_vez(real_skills, events, monkeypatch):
    s = datetime(2026, 12, 19, 10, 15)
    st = fa.normalize({"ativo": True, "sessao": "2026-12-19T10:15"})
    assert fa.due_marcos(st, now=s + timedelta(hours=2)) == []
    assert fa.due_marcos(st, now=s + timedelta(hours=3, minutes=5)) == ["pos"]
    assert fa.due_marcos(fa.normalize({**st, "marcos": ["pos"]}), now=s + timedelta(hours=4)) == []
    assert fa.due_marcos(st, now=s + timedelta(hours=13)) == []  # não fala atrasado
    assert "já assisti o filme" in fa.marco_texto("pos", st)

    _ligado()  # sessão há 3 h: o serviço fala o "pos"
    falas = []

    async def deliver(kind, text):
        falas.append(text)

    from core import watchers

    monkeypatch.setattr(watchers, "deliver_alert", deliver)

    async def once():
        task = asyncio.create_task(skill_fa.modo_fa_marcos())
        await asyncio.sleep(0.2)
        task.cancel()

    run(once())
    assert len(falas) == 1 and "O senhor sobreviveu?" in falas[0]


def test_validacao_da_nota():
    assert fa.validate({"nota": 11})[0]
    assert fa.validate({"nota": True})[0]
    err, st = fa.validate({"nota": 7, "impressao": "  muito   bom "})
    assert err is None and st["nota"] == 7 and st["impressao"] == "muito bom"
