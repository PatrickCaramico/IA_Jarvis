"""V9.6: skill "Me avisa quando…" (vigias). psutil, disco e relógio são falsos: nada espera de verdade."""
import asyncio
import logging
import subprocess

import pytest

import skills.me_avisa as ma
from core.skills import executor, registry, router


def run(coro):
    return asyncio.run(coro)


def say(phrase):
    return run(router.try_fast_path(phrase))


class PC:
    """Relógio, processos, CPU e pasta de downloads falsos."""

    def __init__(self):
        self.t = 1_000_000.0
        self.procs = ["obs64.exe", "chrome.exe", "explorer.exe", "setup_jogo.exe"]
        self.cpu = 80.0
        self.downloads = {"partial": False, "files": {}}
        self.alerts = []


@pytest.fixture
def pc(real_skills, monkeypatch):
    fake = PC()
    monkeypatch.setattr(ma, "_now", lambda: fake.t)
    monkeypatch.setattr(ma, "_process_names", lambda: list(fake.procs))
    monkeypatch.setattr(ma, "_cpu", lambda: fake.cpu)
    monkeypatch.setattr(ma, "_scan_downloads", lambda folder, since: {"partial": fake.downloads["partial"],
                                                                      "files": dict(fake.downloads["files"])})

    async def deliver(kind, text):
        fake.alerts.append(text)

    monkeypatch.setattr(ma, "_deliver", deliver)
    return fake


def tick(pc, seconds=ma.INTERVAL_S):
    pc.t += seconds
    return run(ma.check_once())


# ------------------------------------------------------------------ frases
@pytest.mark.parametrize("phrase,args", [
    ("me avisa quando o obs fechar", {"tipo": "programa", "programa": "obs"}),
    ("jarvis me avise quando o chrome for fechado", {"tipo": "programa", "programa": "chrome"}),
    ("me avisa quando o instalador terminar", {"tipo": "programa", "programa": "instalador"}),
    ("avisa quando o spotify fechar", {"tipo": "programa", "programa": "spotify"}),
    ("me avisa quando o download terminar", {"tipo": "download"}),
    ("me avisa quando os downloads acabarem", {"tipo": "download"}),
    ("me avisa quando o processador baixar", {"tipo": "cpu", "limite": 30}),
    ("me avisa quando a cpu ficar abaixo de 20 por cento", {"tipo": "cpu", "limite": 20}),
    ("me avisa quando o uso do processador cair para 40", {"tipo": "cpu", "limite": 40}),
])
def test_create_phrases(pc, phrase, args):
    sk, got = registry.match(phrase, phrase)
    assert sk.name == "criar_vigia" and got == args


def test_list_and_cancel_phrases(pc):
    assert registry.match("o que voce esta vigiando", "")[0].name == "listar_vigias"
    assert registry.match("para de vigiar o download", "") [1] == {"alvo": "download"}
    assert registry.match("para de vigiar", "")[1] == {"alvo": ""}


@pytest.mark.parametrize("phrase", [
    "me avisa em 10 minutos",
    "me avisa as 15h",
    "me avisa as 15 horas",
    "me lembra daqui a 10 minutos",
    "me avisa quando der 15h",
    "me avisa quando for 3 horas",
    "me avisa 5 minutos antes da reuniao",
    "me avisa quando a reuniao terminar",  # não é programa: vai para a IA
    "avisa todo mundo que o jantar esta pronto",
    "desliga os avisos do sistema",
    "cancela os avisos",  # sem vigia ativo: fica com os lembretes
    "cancela os lembretes",
])
def test_reminder_phrases_are_not_captured(pc, phrase):
    match = registry.match(phrase, phrase)
    assert match is None or not match[0].module.endswith("me_avisa"), match


# ------------------------------------------------------------------ criar
def test_program_closed_fires_once_and_goes_away(pc):
    assert say("me avisa quando o OBS fechar").speech == "Combinado, senhor. Aviso quando o OBS fechar."
    assert tick(pc) == 0
    pc.procs.remove("obs64.exe")
    assert tick(pc) == 1 and pc.alerts == ["Senhor, o OBS foi fechado."]
    assert tick(pc) == 0 and ma._load() == []


def test_program_not_open(pc):
    result = say("me avisa quando o spotify fechar")
    assert result.ok is False and result.speech == "Não encontrei o Spotify aberto, senhor."
    assert ma._load() == []


def test_installer_alias_watches_setup_processes(pc):
    say("me avisa quando o instalador terminar")
    assert tick(pc) == 0
    pc.procs.remove("setup_jogo.exe")
    assert tick(pc) == 1 and "instalador" in pc.alerts[0].lower()


def test_download_waits_for_partial_and_growing_file(pc):
    pc.downloads = {"partial": True, "files": {}}
    assert say("me avisa quando o download terminar").speech == "Combinado, senhor. Aviso quando o download terminar."
    assert tick(pc) == 0  # .crdownload ainda lá
    pc.downloads = {"partial": False, "files": {"filme.mp4": 100}}
    assert tick(pc) == 0  # acabou de aparecer: espera o tamanho parar
    pc.downloads["files"]["filme.mp4"] = 200
    assert tick(pc) == 0  # ainda crescendo
    assert tick(pc) == 1 and pc.alerts == ["Senhor, o download terminou: filme.mp4."]


def test_cpu_needs_30_seconds_below(pc):
    say("me avisa quando a cpu ficar abaixo de 30 por cento")
    pc.cpu = 20
    assert tick(pc) == 0  # primeira vez abaixo
    pc.cpu = 50
    assert tick(pc) == 0  # subiu de novo: zera
    pc.cpu = 10
    assert tick(pc) == 0 and tick(pc) == 0  # 15 s
    assert tick(pc) == 1 and "menos de 30%" in pc.alerts[0]


def test_expires_after_6_hours_once(pc):
    say("me avisa quando o OBS fechar")
    assert tick(pc, ma.EXPIRE_S + 1) == 1 and "passaram 6 horas" in pc.alerts[0]
    assert tick(pc) == 0 and ma._load() == []


def test_limit_and_no_duplicates(pc):
    assert say("me avisa quando o OBS fechar").ok
    assert say("me avisa quando o OBS fechar").speech == "Já estou de olho, senhor. Aviso quando o OBS fechar."
    assert len(ma._load()) == 1
    for phrase in ("me avisa quando o chrome fechar", "me avisa quando o download terminar",
                   "me avisa quando o processador baixar", "me avisa quando a cpu ficar abaixo de 10"):
        assert say(phrase).ok
    result = say("me avisa quando o instalador terminar")
    assert result.ok is False and "5 avisos ativos" in result.speech


def test_survives_restart(pc):
    say("me avisa quando o OBS fechar")
    from core import safe_io

    safe_io.forget_json_cache()  # como se o JARVIS tivesse reiniciado
    assert [w["alvo"] for w in ma._load()] == ["obs"]
    pc.procs.remove("obs64.exe")
    assert tick(pc) == 1


def test_list_and_cancel(pc):
    assert say("o que você está vigiando?").speech == "Não estou vigiando nada agora, senhor."
    say("me avisa quando o OBS fechar")
    say("me avisa quando o download terminar")
    result = say("o que você está vigiando?")
    assert result.speech == "Estou de olho no OBS e o download, senhor." and result.cards[0]["data"]["tag"] == "VIGIAS"
    assert say("para de vigiar o download").speech == "Aviso cancelado, senhor."
    assert [w["alvo"] for w in ma._load()] == ["obs"]
    assert say("cancela os avisos").speech == "Aviso cancelado, senhor."
    assert ma._load() == []


def test_strange_program_name_never_reaches_subprocess(pc, monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("o nome do programa virou comando")

    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    result = run(executor.execute("criar_vigia", {"tipo": "programa", "programa": "obs; del c:\\"}, None))
    assert "Não encontrei" in result.speech
    assert ma.program_key("obs; del c:\\") == "obs del c"


def test_loop_error_is_logged_and_continues(pc, monkeypatch, caplog):
    say("me avisa quando o OBS fechar")
    say("me avisa quando o processador baixar")

    def broken():
        raise RuntimeError("psutil caiu")

    monkeypatch.setattr(ma, "_process_names", broken)
    pc.cpu = 5
    with caplog.at_level(logging.ERROR, logger="jarvis.skills.me_avisa"):
        assert tick(pc) == 0
    assert any(r.exc_info for r in caplog.records)
    assert len(ma._load()) == 2  # nenhum vigia se perdeu

    calls = []

    async def fake_check():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("falha geral")
        raise asyncio.CancelledError

    async def no_sleep(_):
        return None

    monkeypatch.setattr(ma, "check_once", fake_check)
    monkeypatch.setattr(ma.asyncio, "sleep", no_sleep)
    with caplog.at_level(logging.ERROR, logger="jarvis.skills.me_avisa"), pytest.raises(asyncio.CancelledError):
        run(ma.vigias_loop())
    assert len(calls) == 2  # o erro não parou o laço


def test_locked_alert_hides_the_name(monkeypatch):
    from core import runtime, watchers
    from modules import access, event_log

    sent, notified = [], []

    async def broadcast(event):
        sent.append(event)

    monkeypatch.setattr(runtime.manager, "broadcast", broadcast)
    monkeypatch.setattr(runtime, "notify", lambda *a, **k: notified.append(a))
    monkeypatch.setattr(runtime, "track", lambda coro: coro.close())
    monkeypatch.setattr(event_log, "add", lambda *a: None)
    access.reset_for_tests(access.LOCKED)
    monkeypatch.setattr(access, "is_restricted", lambda: True)
    run(watchers.deliver_alert("vigia", "Senhor, o OBS foi fechado."))
    assert "OBS" not in sent[0]["text"] and sent[0]["text"] == watchers.TRIGGER_LOCKED_TEXT
