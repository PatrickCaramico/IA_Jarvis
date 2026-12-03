"""V9.6.2: em 02/12/2026 o Windows não chamou nem o atalho nem a reserva ao entrar (os dois abriam o pythonw.exe do
venv, dentro do OneDrive). Cobre o pythonw de fora do OneDrive, a tarefa agendada, o "--via tarefa" e o registro
local que os testes não podem mais sujar."""
import logging
import os
import sys
from pathlib import Path

import pytest

from modules import always_on, autostart

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import ligar_jarvis  # noqa: E402


@pytest.fixture
def pc(monkeypatch, tmp_path):
    """Projeto falso com venv (pythonw dentro) e um Python instalado fora, como no PC do usuário."""
    proj = tmp_path / "OneDrive" / "JARVIS"
    venv_pyw = proj / "backend" / "venv" / "Scripts" / "pythonw.exe"
    venv_pyw.parent.mkdir(parents=True)
    venv_pyw.write_text("", encoding="utf-8")
    base = tmp_path / "Programs" / "Python312"
    base.mkdir(parents=True)
    (base / "pythonw.exe").write_text("", encoding="utf-8")
    (proj / "backend" / "venv" / "pyvenv.cfg").write_text(f"home = {base}\nversion = 3.12\n", encoding="utf-8")
    monkeypatch.setattr(autostart, "ROOT", proj)
    monkeypatch.setattr(autostart, "LAUNCHER", proj / "scripts" / "ligar_jarvis.py")
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))
    monkeypatch.setattr(autostart, "_is_windows", lambda: True)
    monkeypatch.setattr(autostart, "pythonw", lambda: venv_pyw)
    made = {}

    def fake_run(args, env=None, **kw):
        made.update(env)
        Path(env["JARVIS_LNK"]).write_text("lnk", encoding="utf-8")

    monkeypatch.setattr(autostart.subprocess, "run", fake_run)
    return {"base": base / "pythonw.exe", "venv": venv_pyw, "lnk": made}


def test_os_gatilhos_abrem_o_python_de_fora_do_onedrive(pc):
    assert autostart.launcher_pythonw() == pc["base"]
    autostart.enable()
    assert pc["lnk"]["JARVIS_PYW"] == str(pc["base"])  # o atalho
    assert autostart._read_run().startswith(f'"{pc["base"]}"')  # a reserva
    assert autostart._task_exists()


def test_sem_python_instalado_cai_no_do_venv(pc, monkeypatch):
    pc["base"].unlink()
    assert autostart.launcher_pythonw() == pc["venv"]


def test_tarefa_criada_e_apagada_junto(pc, monkeypatch):
    seen = {}
    monkeypatch.setattr(autostart, "_register_task", lambda exe, args: seen.update(exe=exe, args=args) or True)
    autostart.enable()
    assert seen == {"exe": str(pc["base"]), "args": f'"{autostart.LAUNCHER}" --logon --via tarefa'}
    removed = []
    monkeypatch.setattr(autostart, "_unregister_task", lambda: removed.append(1) or True)
    autostart.disable()
    assert removed == [1]


def test_tarefa_que_falha_nao_impede_ligar(pc, monkeypatch):
    monkeypatch.setattr(autostart, "_register_task", lambda exe, args: False)
    res = autostart.enable()
    assert res["ok"] and res["enabled"]  # o atalho e a reserva continuam


def test_reserva_antiga_do_venv_e_trocada_e_a_tarefa_criada(pc, monkeypatch):
    autostart.enable()
    autostart._unregister_task()
    autostart._write_run(f'"{pc["venv"]}" "{autostart.LAUNCHER}" --logon --via run')  # como ficou na V9.6.1
    monkeypatch.setattr(always_on, "enabled", lambda: True)
    assert always_on.ensure_autostart()["changed"] is True
    assert autostart._read_run().startswith(f'"{pc["base"]}"') and autostart._task_exists()
    assert always_on.ensure_autostart()["changed"] is False  # já está certo: não mexe


def test_reserva_desativada_nao_e_trocada(pc, monkeypatch):
    autostart.enable()
    old = f'"{pc["venv"]}" "{autostart.LAUNCHER}" --logon --via run'
    autostart._write_run(old)
    monkeypatch.setattr(autostart, "_read_run_approved", lambda: bytes([3] + [0] * 11))
    autostart.ensure_backup()
    assert autostart._read_run() == old


def test_atalho_antigo_e_refeito_ao_subir(pc, monkeypatch):
    autostart.enable()
    monkeypatch.setattr(always_on, "enabled", lambda: True)
    monkeypatch.setattr(autostart, "shortcut_uses_onedrive_python", lambda: True)
    pc["lnk"].clear()
    assert always_on.ensure_autostart()["changed"] is True
    assert pc["lnk"]["JARVIS_PYW"] == str(pc["base"])


# ------------------------------------------------------------------ ligar_jarvis.py --via tarefa
@pytest.fixture
def ligar(monkeypatch, tmp_path):
    started, notes = [], []
    monkeypatch.setattr(ligar_jarvis, "setup_logging", lambda: None)
    monkeypatch.setattr(ligar_jarvis, "logon_times", lambda: (None, None))
    monkeypatch.setattr(ligar_jarvis.time, "sleep", lambda s: None)
    monkeypatch.setattr(ligar_jarvis, "start_hidden", lambda **kw: started.append(kw) or True)
    monkeypatch.setattr(ligar_jarvis, "backend_up", lambda: False)
    monkeypatch.setattr(ligar_jarvis, "shortcut_disabled", lambda: False)
    monkeypatch.setattr(ligar_jarvis, "STARTING_FLAG", tmp_path / "iniciando.flag")
    monkeypatch.setattr(ligar_jarvis, "INICIAR_LOCK", tmp_path / "iniciar.lock")
    for level in ("info", "warning"):
        monkeypatch.setattr(ligar_jarvis.log, level, lambda msg, *a: notes.append(msg % a if a else msg))
    return started, notes, tmp_path


TASK_ARGS = ["--logon", "--via", "tarefa"]


def test_tarefa_liga_quando_ninguem_ligou(ligar):
    started, notes, _ = ligar
    assert ligar_jarvis.main(TASK_ARGS) == 0 and len(started) == 1
    assert notes[0].startswith("Tarefa agendada chamada")
    assert any("ninguém ligou o JARVIS" in n for n in notes)


def test_tarefa_nao_liga_se_outro_gatilho_ja_esta_ligando(ligar):
    started, notes, tmp = ligar
    (tmp / "iniciar.lock").mkdir()
    assert ligar_jarvis.main(TASK_ARGS) == 0 and started == []
    assert any(n.startswith("Tarefa agendada: o JARVIS já estava ligado") for n in notes)


def test_tarefa_respeita_o_atalho_desativado(ligar, monkeypatch):
    started, _, _ = ligar
    monkeypatch.setattr(ligar_jarvis, "shortcut_disabled", lambda: True)
    assert ligar_jarvis.main(TASK_ARGS) == 0 and started == []


# ------------------------------------------------------------------ registro local
def test_testes_nunca_escrevem_no_registro_local_de_verdade():
    """Antes, os testes que rodam o ligar_jarvis.main deixavam linhas no registro local do PC."""
    local = ligar_jarvis.local_log_path()
    assert local is not None and "LocalAppData" in str(local) and "data" in str(local).lower()
    assert os.environ["LOCALAPPDATA"] != os.path.expandvars(r"%USERPROFILE%\AppData\Local")


def test_registro_nao_duplica_linhas(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setattr(ligar_jarvis, "ROOT", tmp_path / "proj")
    root = logging.getLogger()
    before = list(root.handlers)
    try:
        ligar_jarvis.setup_logging()
        ligar_jarvis.setup_logging()
        ligar_jarvis.log.info("uma vez")
    finally:
        for h in root.handlers[:]:
            if h not in before:
                h.close()
                root.removeHandler(h)
    assert ligar_jarvis.local_log_path().read_text(encoding="utf-8").count("uma vez") == 1
