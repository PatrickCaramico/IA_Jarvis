"""V8.11: Skill System Guard (programas pesados, fechar programa com "sim" e o vigia)."""
import asyncio

import pytest

from core import confirm, session
from core.skills import executor, registry, router
from core.skills.base import SkillContext
from modules import access, consumo
from skills import system_guard as sg

RUNNING = ["chrome.exe", "Discord.exe", "Code.exe", "explorer.exe", "python.exe"]
PROCS = [
    {"name": "chrome.exe", "label": "Google Chrome", "count": 14, "mem_mb": 2150, "mem_percent": 13.0, "cpu_percent": 22.0, "protected": False},
    {"name": "Discord.exe", "label": "Discord", "count": 5, "mem_mb": 420, "mem_percent": 2.6, "cpu_percent": 1.0, "protected": False},
    {"name": "Code.exe", "label": "VS Code", "count": 8, "mem_mb": 900, "mem_percent": 5.5, "cpu_percent": 3.0, "protected": False},
    {"name": "explorer.exe", "label": "explorer", "count": 1, "mem_mb": 150, "mem_percent": 1.0, "cpu_percent": 0.5, "protected": True},
]


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def guard(real_skills, monkeypatch):
    monkeypatch.setattr(sg, "running_names", lambda: list(RUNNING))
    monkeypatch.setattr(sg, "processes", lambda: [dict(p) for p in PROCS])
    closed = []

    def fake_close(names):
        closed.append(list(names))
        return {"closed": [{"name": n, "label": n.replace(".exe", ""), "count": 5} for n in names], "blocked": []}

    from modules import pc_scan

    monkeypatch.setattr(pc_scan, "close_programs", fake_close)
    return closed


def test_match_process_names():
    assert sg.match_process("chrome", RUNNING) == ["chrome.exe"]
    assert sg.match_process("vs code", RUNNING) == ["Code.exe"]
    assert sg.match_process("discord", RUNNING) == ["Discord.exe"]
    assert sg.match_process("photoshop", RUNNING) == []


def test_heavy_programs_answer(guard):
    result = run(router.try_fast_path("o que está pesando no PC?"))
    assert result.speech.startswith("O que mais pesa agora: Google Chrome (2,1 GB de memória, 22% do processador)")
    assert "explorer" not in result.speech  # programas do Windows ficam fora
    assert result.cards[0]["data"]["tag"] == "O QUE ESTÁ PESANDO"


def test_close_program_asks_then_closes(guard):
    result = run(router.try_fast_path("fecha o discord"))
    assert result.pending and result.speech.startswith("Fecho o Discord, senhor?")
    assert guard == []
    assert run(confirm.answer("sim")).startswith("Fechei o Discord (5 processos)")
    assert guard == [["Discord.exe"]]


def test_close_program_no_answer_closes_nothing(guard):
    run(router.try_fast_path("encerra o chrome"))
    assert run(confirm.answer("nao")) == "Certo, senhor. Não mexi em nada."
    assert guard == []


def test_never_closes_windows_programs(guard):
    assert run(router.try_fast_path("fecha o explorer")).speech.startswith("Por segurança, não fecho o explorer")
    reply = run(confirm.answer("sim"))
    assert "Por segurança" in reply and guard == []


def test_close_phrase_only_when_the_program_is_open(guard):
    assert registry.match("fecha o photoshop", "fecha o photoshop") is None  # não está aberto: segue o fluxo
    assert registry.match("fecha a aba", "fecha a aba") is None
    assert registry.match("fechar o timer", "fechar o timer") is None


def test_close_refused_from_another_device(guard):
    result = run(executor.execute("fechar_programa", {"programa": "chrome"}, SkillContext(remote=True)))
    assert result.ok is False and session.pending_action is None


def test_resources_work_with_the_central_locked(guard, credentials):
    access.reset_for_tests(access.LOCKED)
    result = run(router.try_fast_path("como está o uso do processador?", public_only=True))
    assert result.ok and result.speech.startswith("Agora: processador em")
    assert run(router.try_fast_path("o que está pesando no pc", public_only=True)) is None  # nomes = pessoal


def _memoria(w, dados, t0, leituras):
    out = []
    for i, ram in enumerate(leituras):
        w.add(t0 + i * sg.SAMPLE_S, ram)
        out.append(w.check(t0 + i * sg.SAMPLE_S, dados))
    return [x for x in out if x]


def test_memory_warns_once_until_it_goes_down():
    dados, t0 = {}, 1_000_000.0
    assert _memoria(sg.Watch(), dados, t0, [96] * 240) == ["ram"]  # uma hora cheia: um aviso só
    assert _memoria(sg.Watch(), dados, t0 + 3700, [96] * 60) == []  # o JARVIS reiniciou: o que já avisou continua valendo
    assert _memoria(sg.Watch(), dados, t0 + 9000, [70] + [96] * 10) == ["ram"]  # baixou de verdade e encheu de novo
    assert _memoria(sg.Watch(), {}, t0, [99] * 3) == []  # só 30 s: cedo demais
    assert _memoria(sg.Watch(), {}, t0, [87] * 20) == ["ram_suave"]


def test_ram_text_names_the_hog():
    top = [p for p in PROCS if not p["protected"]]
    text, victim = sg.ram_text(top, 95)
    assert "memória está quase cheia: 95%" in text and "Google Chrome" in text and victim == "chrome.exe"
    assert sg.ram_text([], 95)[1] is None


def aviso_cpu(nome="chrome.exe", pct=36.0):
    ep = {"ini": 0.0, "ultimo": 300.0, "n": 2, "pc": 194.0, "programas": {nome: pct * 2}, "partes": {"janelas": 10.0}}
    return {"motivo": "longo", "ep": ep, "causa": consumo.causa(ep)}


def test_alert_offers_to_close(guard, monkeypatch):
    from core import runtime, speech

    notified, said = [], []
    monkeypatch.setattr(runtime, "notify", lambda kind, title, body, **k: notified.append(body))
    monkeypatch.setattr(speech, "say_quietly", lambda text: _record(said, text))
    run(_alert_then_settle())
    assert "Google Chrome, com 36%" in said[0] and "Quer que eu feche?" in said[0]
    assert notified and "Quer que eu feche?" not in notified[0]  # V9.6.3: a pergunta só existe em voz (e na tela)
    assert session.pending_action["data"]["name"] == "fechar_programa"
    assert session.pending_action["data"]["args"] == {"programa": "chrome"}
    assert run(confirm.answer("sim")).startswith("Fechei o chrome")


async def _record(store, text):
    store.append(text)


async def _alert_then_settle():
    await sg._alert_cpu(aviso_cpu(), "livre", 300.0)
    await asyncio.sleep(0.02)


def test_watch_toggle(guard):
    assert sg.watch_enabled() is True
    assert "desligado" in run(router.try_fast_path("desliga o vigia do sistema")).speech
    assert sg.watch_enabled() is False
    assert "ligado" in run(router.try_fast_path("liga os alertas do sistema")).speech
    assert sg.watch_enabled() is True
