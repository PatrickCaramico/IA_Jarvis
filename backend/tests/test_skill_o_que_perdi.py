"""V9.6.2: "O que eu perdi?" — a ausência (5 min parado ou central bloqueada), o resumo na volta depois de 10 min
(cartão + voz, calado sem novidade, nada pessoal com a central bloqueada) e a pergunta por voz."""
import asyncio
import time
from datetime import datetime, timedelta

import pytest

from core.skills import registry
from modules import event_log, prefs
from modules.quick_replies import _norm
from skills import o_que_perdi as perdi


@pytest.fixture(autouse=True)
def _clean():
    perdi.reset_for_tests()
    yield
    perdi.reset_for_tests()


def run(coro):
    return asyncio.run(coro)


def match(phrase):
    hit = registry.match(_norm(phrase), phrase)
    return (hit[0].name, hit[1]) if hit else (None, None)


def _event(kind, message, detail="", minutes_ago=5):
    events = event_log._PATH.exists() and __import__("json").loads(event_log._PATH.read_text(encoding="utf-8")) or []
    at = (datetime.now() - timedelta(minutes=minutes_ago)).isoformat(timespec="seconds")
    events.append({"kind": kind, "message": message, "detail": detail, "at": at})
    from core import safe_io

    safe_io.write_json(event_log._PATH, events)


@pytest.mark.parametrize("phrase,name,args", [
    ("Jarvis, o que eu perdi?", "o_que_perdi", {}),
    ("o que aconteceu enquanto eu estava fora?", "o_que_perdi", {}),
    ("me põe a par", "o_que_perdi", {}),
    ("desliga o resumo da volta", "resumo_da_volta", {"ligar": False}),
    ("liga o resumo da volta", "resumo_da_volta", {"ligar": True}),
])
def test_frases(real_skills, phrase, name, args):
    assert match(phrase) == (name, args)


@pytest.mark.parametrize("phrase", ["o que aconteceu no jogo do palmeiras", "quais são minhas notificações",
                                    "o que tem na minha agenda", "perdi o celular", "novidades do dia"])
def test_frases_que_nao_sao_dela(real_skills, phrase):
    assert match(phrase)[0] not in {"o_que_perdi", "resumo_da_volta"}


def test_resumo_junta_tudo_e_fala_curto(monkeypatch):
    _event("timer", "timer de pizza")
    _event("reminder", "ligar para o dentista", "14:30")
    _event("trigger", "chuva", "Amanhã deve chover, senhor. Leve o guarda-chuva.")
    _event("protocol", "Rotina Trabalho (horário)", "ok")
    _event("error", "Falha ao tocar", "x")
    _event("timer", "timer antigo", minutes_ago=300)  # fora da janela
    monkeypatch.setattr(perdi, "_next_commitment", lambda now: "reunião, às 15:00")
    d = perdi.digest(datetime.now() - timedelta(hours=1))
    labels = [r["label"] for r in d["items"]]
    assert labels.count("⏱ Timer") == 1 and "⏰ Lembrete" in labels and "📅 A seguir" in labels
    assert d["count"] == 5
    s = d["speech"]
    assert s.startswith("O timer de pizza terminou, o lembrete ligar para o dentista tocou, 1 aviso e a rotina")
    assert "Leve o guarda-chuva." in s and s.count(".") <= 4  # até 3 frases
    assert "Traceback" not in s and "Falha ao tocar" not in s


def test_notificacoes_contam_quando_ligadas(monkeypatch):
    from modules import notifications

    now = datetime.now().isoformat(timespec="seconds")
    monkeypatch.setattr(notifications, "items", lambda: [{"app": "WhatsApp", "received": now}] * 3 + [{"app": "Gmail", "received": now}])
    monkeypatch.setattr(perdi, "_next_commitment", lambda now: None)
    assert perdi.digest(datetime.now() - timedelta(hours=1))["count"] == 0  # central de notificações desligada
    prefs.update({"notifications_enabled": True})
    d = perdi.digest(datetime.now() - timedelta(hours=1))
    assert d["speech"] == "4 notificações, a maioria do WhatsApp."


def test_ausencia_e_volta():
    t0 = 1_000_000.0
    assert perdi.step(t0, 100, False) is None and perdi._state["away_since"] is None
    assert perdi.step(t0, 400, False) is None and perdi._state["away_since"] == t0 - 400  # começou a ficar parado
    assert perdi.step(t0 + 600, 1000, False) is None  # ainda fora
    back = perdi.step(t0 + 700, 5, False)
    assert back == (t0 - 400, t0 + 695)
    assert perdi._state["last_away"] == back and perdi._state["away_since"] is None
    # ausência curta: não dispara o resumo
    assert perdi.step(t0 + 2000, 310, False) is None
    assert perdi.step(t0 + 2100, 0, False) is None
    # bloqueada conta como fora, mesmo mexendo no mouse; volta só ao liberar
    assert perdi.step(t0 + 3000, 0, True) is None
    assert perdi.step(t0 + 4000, 0, True) is None
    assert perdi.step(t0 + 4000, 2, False) == (t0 + 3000, t0 + 3998)


def test_janela_da_pergunta():
    now = time.time()
    assert perdi.window(now)[1] == "últimas 2 horas"
    perdi._state["last_away"] = (now - 3000, now - 600)
    since, label = perdi.window(now)
    assert since == now - 3000 and label == "40 minutos fora"
    perdi._state["last_away"] = (now - 9000, now - 4000)  # voltou há mais de 30 min
    assert perdi.window(now)[1] == "últimas 2 horas"


def test_volta_fala_e_mostra(monkeypatch):
    from core import runtime, speech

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
    from modules import access, triggers

    access.reset_for_tests(access.UNLOCKED)
    monkeypatch.setattr(triggers, "is_quiet", lambda now: False)
    _event("timer", "timer de pizza", minutes_ago=10)
    start = time.time() - 1800

    async def go():
        await perdi._welcome_back(start, time.time())
        await asyncio.sleep(0)

    run(go())
    assert sent and sent[0]["cards"][0]["data"]["tag"] == "ENQUANTO O SENHOR ESTEVE FORA"
    assert sent[0]["cards"][0]["data"]["source"] == "30 minutos fora"
    assert spoken == ["Bem-vindo de volta, senhor. O timer de pizza terminou."]


def test_volta_sem_novidade_ou_bloqueada_fica_calada(monkeypatch):
    from core import runtime, speech
    from modules import access

    sent, spoken = [], []

    async def bc(msg):
        sent.append(msg)

    async def say(text):
        spoken.append(text)

    monkeypatch.setattr(runtime.manager, "broadcast", bc)
    monkeypatch.setattr(speech, "say_quietly", say)
    monkeypatch.setattr(perdi, "_next_commitment", lambda now: None)
    access.reset_for_tests(access.UNLOCKED)
    run(perdi._welcome_back(time.time() - 1800, time.time()))
    assert not sent and not spoken
    _event("reminder", "remédio", minutes_ago=10)
    from modules import lock_pin

    lock_pin.set_pin("4821")
    access.lock("test")
    run(perdi._welcome_back(time.time() - 1800, time.time()))
    assert not sent and not spoken


def test_pergunta_por_voz(real_skills, monkeypatch):
    from core.skills import router

    monkeypatch.setattr(perdi, "_next_commitment", lambda now: None)
    res = run(router.try_fast_path("o que eu perdi?"))
    assert res.ok and res.speech == "Nada importante enquanto o senhor esteve fora, senhor."
    _event("timer", "timer de pizza", minutes_ago=20)
    res = run(router.try_fast_path("o que eu perdi?"))
    assert res.speech == "O timer de pizza terminou." and res.cards[0]["data"]["source"] == "últimas 2 horas"


def test_erro_e_honesto(real_skills, monkeypatch):
    from core.skills import router

    def boom(_since, now=None):
        raise ValueError("arquivo quebrado")

    monkeypatch.setattr(perdi, "digest", boom)
    res = run(router.try_fast_path("o que eu perdi?"))
    assert not res.ok and "Não consegui montar o resumo" in res.speech and "arquivo" not in res.speech


def test_liga_e_desliga(real_skills):
    from core.skills import router

    assert prefs.get_all()["o_que_perdi_auto"] is True
    res = run(router.try_fast_path("desliga o resumo da volta"))
    assert res.ok and prefs.get_all()["o_que_perdi_auto"] is False


def test_timer_e_lembrete_ficam_no_historico(monkeypatch):
    from modules import tools

    monkeypatch.setattr(tools, "_TIMERS_PATH", event_log._PATH.parent / "timers.json")

    async def go():
        tools._start_timer(0.01, "pizza", 1)
        await asyncio.sleep(0.2)

    run(go())
    from core import speech

    async def bc(_m):
        return None

    from core import runtime

    monkeypatch.setattr(runtime.manager, "broadcast", bc)
    run(speech.reminder_due({"id": 1, "texto": "dentista", "hora": "14:30"}))
    kinds = [(e["kind"], e["message"]) for e in event_log.list_events(10)]
    assert ("timer", "timer de pizza") in kinds and ("reminder", "dentista") in kinds


def test_comandos_md():
    from pathlib import Path

    doc = (Path(__file__).resolve().parents[2] / "docs" / "COMANDOS.md").read_text(encoding="utf-8")
    assert "O que eu perdi?" in doc and "resumo da volta" in doc
