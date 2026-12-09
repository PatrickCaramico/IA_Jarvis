"""V9.6.2: timer sempre à vista — pausar, continuar, somar e cancelar (voz e botões da pílula), o "pausado" na lista
e no arquivo, e a contagem falada dos últimos 10 segundos."""
import asyncio
import json
import time

import pytest
from fastapi.testclient import TestClient

from core.skills import registry
from modules import prefs, tools
from modules.quick_replies import _norm


@pytest.fixture(autouse=True)
def _isolate_timers(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "_TIMERS_PATH", tmp_path / "timers.json")
    tools._timers.clear()
    yield
    for job in tools._timers.values():
        if job.get("task"):
            job["task"].cancel()
    tools._timers.clear()


def run(coro):
    return asyncio.run(coro)


def test_pausar_continuar_e_somar():
    async def go():
        tid = tools._start_timer(300, "pizza", 300)
        assert tools._pause_timer(tid) and not tools._pause_timer(tid)
        item = tools.get_active_timers_list()[0]
        assert item["paused"] is True and 298 <= item["seconds_left"] <= 300
        await asyncio.sleep(0.05)
        assert tid in tools._timers  # cancelar a tarefa ao pausar não apaga o timer
        saved = json.loads(tools._TIMERS_PATH.read_text(encoding="utf-8"))
        assert saved[0]["paused_left"] is not None
        left = tools._add_to_timer(tid, 60)
        assert 358 <= left <= 360 and tools._timers[tid]["total_seconds"] == 360
        assert tools.get_active_timers_list()[0]["paused"] is True  # somar não despausa
        assert tools._resume_timer(tid) and not tools._resume_timer(tid)
        item = tools.get_active_timers_list()[0]
        assert item["paused"] is False and 357 <= item["seconds_left"] <= 360
        assert "pausado" not in await tools._h_timer("quais timers estao ativos", "quais timers estao ativos", 4, "")
    run(go())


def test_pausado_sobrevive_ao_reinicio():
    async def go():
        tools._TIMERS_PATH.write_text(json.dumps([
            {"id": 4, "label": "bolo", "ends_at": time.time() - 999, "total_seconds": 600, "paused_left": 120.0},
        ]), encoding="utf-8")
        await tools.restore_timers()
        item = tools.get_active_timers_list()[0]
        assert item == {"id": 4, "seconds_left": 120, "total_seconds": 600, "label": "bolo", "paused": True}
        assert "(pausado)" in await tools._h_timer("quais timers estao ativos", "quais timers estao ativos", 4, "")
        assert tools._start_timer(10, "novo") == 5  # o número continua depois do restaurado
    run(go())


@pytest.mark.parametrize("phrase, name, args", [
    ("pausa o timer", "pausar_timer", {}),
    ("pausa o timer da pizza", "pausar_timer", {"nome": "pizza"}),
    ("jarvis congela o timer", "pausar_timer", {}),
    ("continua o timer", "continuar_timer", {}),
    ("retoma o timer do arroz", "continuar_timer", {"nome": "arroz"}),
    ("liga a contagem falada do timer", "contagem_falada_timer", {"ligar": "liga"}),
    ("desliga a contagem falada", "contagem_falada_timer", {"ligar": "desliga"}),
])
def test_frases_da_voz(real_skills, phrase, name, args):
    sk, got = registry.match(_norm(phrase), phrase)
    assert sk.name == name and got == args


@pytest.mark.parametrize("phrase", ["timer de 10 minutos", "cancela o timer", "mais 5 minutos no timer",
                                    "quanto falta pro arroz", "pausa a musica", "continua a musica"])
def test_frases_que_continuam_no_legado(real_skills, phrase):
    got = registry.match(_norm(phrase), phrase)
    assert got is None or got[0].name not in ("pausar_timer", "continuar_timer", "contagem_falada_timer")


def test_skills_pausar_e_continuar(real_skills):
    from core.skills import executor

    async def go():
        assert "nenhum timer" in (await executor.execute("pausar_timer", {})).speech.lower()
        tid = tools._start_timer(600, "pizza", 600)
        tools._start_timer(900, "arroz", 900)
        r = await executor.execute("pausar_timer", {})
        assert not r.ok and "qual deles" in r.speech.lower()
        r = await executor.execute("pausar_timer", {"nome": "pizza"})
        assert r.ok and r.speech.startswith("Timer de pizza pausado, faltando")
        assert tools._timers[tid]["paused_left"] is not None
        r = await executor.execute("continuar_timer", {})  # só um pausado: é ele
        assert r.ok and "pizza rodando de novo" in r.speech
        assert "nenhum timer está pausado" in (await executor.execute("continuar_timer", {})).speech.lower()
    run(go())


def test_contagem_falada_liga_e_desliga(real_skills):
    from core.skills import executor

    run(executor.execute("contagem_falada_timer", {"ligar": "liga"}))
    assert prefs.get_all()["timer_voz_final"] is True
    run(executor.execute("contagem_falada_timer", {"ligar": "desliga"}))
    assert prefs.get_all()["timer_voz_final"] is False


def test_dez_segundos_antes_do_fim(monkeypatch):
    from core import runtime, speech

    spoken, sleeps = [], []

    async def fake_speak(text, *a, **k):
        spoken.append(text)

    async def fake_sleep(s):
        sleeps.append(round(s, 1))

    monkeypatch.setattr(speech, "speak", fake_speak)
    monkeypatch.setattr(runtime, "track", lambda coro: asyncio.ensure_future(coro))
    monkeypatch.setattr(tools.asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(tools, "_announce", None)

    async def go(on, seconds):
        spoken.clear()
        sleeps.clear()
        monkeypatch.setattr(tools, "_final_voice_on", lambda: on)
        await tools._timer_job(99, seconds, "", int(seconds))
        await asyncio.gather(*[t for t in asyncio.all_tasks() if t is not asyncio.current_task()], return_exceptions=True)

    run(go(True, 60))
    assert spoken == ["Dez segundos, senhor."] and sleeps == [50.0, 10]
    run(go(False, 60))
    assert spoken == [] and sleeps == [60]
    run(go(True, 15))  # timer curto: sem aviso
    assert spoken == [] and sleeps == [15]


def test_botoes_da_pilula(isolated_data, monkeypatch):
    import main
    from modules import access

    access.reset_for_tests(access.UNLOCKED)
    try:
        client = TestClient(main.app)
        tools._timers[3] = {"task": None, "ends": 0.0, "ends_at": time.time() + 300, "label": "pizza",
                            "total_seconds": 300, "paused_left": 300.0}
        assert client.get("/api/timers").json()["timers"][0]["paused"] is True
        assert client.post("/api/timers/3/somar?seconds=60").json()["timers"][0]["total_seconds"] == 360
        # (o cliente de teste fecha o loop a cada pedido e levaria a tarefa do timer junto: o religar é falso aqui)
        monkeypatch.setattr(tools, "_resume_timer", lambda tid: tools._timers[tid].update(paused_left=None) or True)
        assert client.post("/api/timers/3/continuar").json()["timers"][0]["paused"] is False
        tools._timers[3]["paused_left"] = 200.0
        assert client.post("/api/timers/3/explodir").status_code == 400
        assert client.post("/api/timers/3/somar?seconds=99999").status_code == 400
        assert client.post("/api/timers/3/cancelar").json()["timers"] == []
        assert client.post("/api/timers/3/pausar").status_code == 404
        from modules import lock_pin

        lock_pin.set_pin("4821")  # sem PIN o bloqueio não vale (como em test_access_routes)
        access.lock("test")
        tools._timers[3] = {"task": None, "ends": 0.0, "ends_at": time.time() + 300, "label": "pizza",
                            "total_seconds": 300, "paused_left": 300.0}
        assert client.get("/api/timers").status_code == 200  # ver vale bloqueado
        assert client.post("/api/timers/3/cancelar").status_code == 403  # bloqueado: a pílula só mostra
    finally:
        access.reset_for_tests(access.LOCKED)
