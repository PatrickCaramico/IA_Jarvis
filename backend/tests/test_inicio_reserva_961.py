"""V9.6.1: em 01/12/2026 o JARVIS não ligou ao entrar no Windows e o ligar.log não tinha nenhuma linha.

Cobre:
  - o ligar_jarvis.py anota a chamada e a queda fora do OneDrive (%LOCALAPPDATA%/JARVIS/ligar.log);
  - o gatilho reserva (HKCU\\...\\Run) é criado e apagado junto com o atalho, e o backend cria a reserva em
    instalações antigas sem reativar nada;
  - a reserva só liga se o atalho não ligou e se o atalho não foi desativado.
"""
import sys
from pathlib import Path

import pytest

from modules import always_on, autostart

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import ligar_jarvis  # noqa: E402

DISABLED = bytes([3] + [0] * 11)


@pytest.fixture
def pc(monkeypatch, tmp_path):
    """Windows falso: atalho criado numa pasta temporária; o registro da reserva fica em memória (conftest)."""
    pyw = tmp_path / "pythonw.exe"
    pyw.write_text("", encoding="utf-8")
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))
    monkeypatch.setattr(autostart, "_is_windows", lambda: True)
    monkeypatch.setattr(autostart, "pythonw", lambda: pyw)
    monkeypatch.setattr(autostart.subprocess, "run",
                        lambda args, env=None, **kw: Path(env["JARVIS_LNK"]).write_text("lnk", encoding="utf-8"))
    return pyw


# ------------------------------------------------------------------ gatilho reserva no registro
def test_ligar_cria_o_atalho_e_a_reserva(pc):
    res = autostart.enable()
    assert res["ok"] and res["enabled"] and res["backup"]
    cmd = autostart._read_run()
    assert cmd == f'"{pc}" "{autostart.LAUNCHER}" --logon --via run'


def test_desligar_apaga_os_dois(pc):
    autostart.enable()
    res = autostart.disable()
    assert res["ok"] and not res["enabled"] and not res["backup"]
    assert autostart._read_run() is None and not autostart.shortcut_path().exists()


def test_instalacao_antiga_ganha_a_reserva_ao_subir(pc, monkeypatch):
    autostart.enable()
    autostart._write_run(None)  # como era até a V9.6.0: só o atalho
    monkeypatch.setattr(always_on, "enabled", lambda: True)
    assert always_on.ensure_autostart()["changed"] is True
    assert autostart.status()["backup"] is True
    assert always_on.ensure_autostart()["changed"] is False  # já tem: não mexe


def test_reserva_desativada_conta_como_bloqueio_e_nao_e_reativada_sozinha(pc, monkeypatch):
    autostart.enable()
    monkeypatch.setattr(autostart, "_read_run_approved", lambda: DISABLED)
    st = autostart.status()
    assert st["blocked"] and not st["enabled"] and not st["backup"]
    monkeypatch.setattr(always_on, "enabled", lambda: True)
    monkeypatch.setattr("modules.event_log.add", lambda *a: None)
    assert always_on.ensure_autostart()["changed"] is False  # o conftest falha se tentar gravar no registro


def test_ligar_de_novo_reativa_a_reserva(pc, monkeypatch):
    autostart.enable()
    state = {"v": DISABLED}
    monkeypatch.setattr(autostart, "_read_run_approved", lambda: state["v"])
    monkeypatch.setattr(autostart, "_write_run_approved", lambda v: state.update(v=v))
    res = always_on.set_autostart(True)
    assert res["ok"] and res["enabled"] and state["v"] == autostart.APPROVED_ON


def test_reserva_nao_e_criada_sem_atalho(pc):
    assert autostart.ensure_backup() is False and autostart._read_run() is None


# ------------------------------------------------------------------ ligar_jarvis.py: a reserva
@pytest.fixture
def ligar(monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(ligar_jarvis, "setup_logging", lambda: None)
    monkeypatch.setattr(ligar_jarvis, "logon_times", lambda: (None, None))
    monkeypatch.setattr(ligar_jarvis.time, "sleep", lambda s: None)
    monkeypatch.setattr(ligar_jarvis, "start_hidden", lambda **kw: started.append(kw) or True)
    monkeypatch.setattr(ligar_jarvis, "backend_up", lambda: False)
    monkeypatch.setattr(ligar_jarvis, "shortcut_disabled", lambda: False)
    monkeypatch.setattr(ligar_jarvis, "STARTING_FLAG", tmp_path / "iniciando.flag")
    monkeypatch.setattr(ligar_jarvis, "INICIAR_LOCK", tmp_path / "iniciar.lock")
    return started, tmp_path


RUN_ARGS = ["--logon", "--via", "run"]


def test_reserva_liga_quando_o_atalho_nao_ligou(ligar):
    started, _ = ligar
    assert ligar_jarvis.main(RUN_ARGS) == 0 and len(started) == 1


def test_reserva_nao_liga_se_o_atalho_ja_esta_ligando(ligar):
    started, tmp = ligar
    (tmp / "iniciar.lock").mkdir()
    assert ligar_jarvis.main(RUN_ARGS) == 0 and started == []
    (tmp / "iniciar.lock").rmdir()
    (tmp / "iniciando.flag").write_text("x", encoding="ascii")
    assert ligar_jarvis.main(RUN_ARGS) == 0 and started == []


def test_reserva_nao_liga_com_o_jarvis_no_ar(ligar, monkeypatch):
    started, _ = ligar
    monkeypatch.setattr(ligar_jarvis, "backend_up", lambda: True)
    assert ligar_jarvis.main(RUN_ARGS) == 0 and started == []


def test_reserva_respeita_o_atalho_desativado(ligar, monkeypatch):
    started, _ = ligar
    monkeypatch.setattr(ligar_jarvis, "shortcut_disabled", lambda: True)
    assert ligar_jarvis.main(RUN_ARGS) == 0 and started == []


def test_atalho_normal_continua_igual(ligar):
    started, _ = ligar
    assert ligar_jarvis.main(["--logon"]) == 0 and len(started) == 1


# ------------------------------------------------------------------ registro fora do OneDrive
def test_registro_local_fica_no_localappdata(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert ligar_jarvis.local_log_path() == tmp_path / "Local" / "JARVIS" / "ligar.log"
    ligar_jarvis.note_local("chamado: --logon")
    ligar_jarvis.note_local("caiu: PermissionError")
    text = ligar_jarvis.local_log_path().read_text(encoding="utf-8")
    assert "chamado: --logon" in text and "caiu: PermissionError" in text


def test_registro_local_recomeca_quando_cresce(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    path = ligar_jarvis.local_log_path()
    path.parent.mkdir(parents=True)
    path.write_text("x" * (ligar_jarvis.LOCAL_LOG_MAX + 1), encoding="utf-8")
    ligar_jarvis.note_local("nova")
    assert path.read_text(encoding="utf-8").endswith("nova\n") and path.stat().st_size < 100


def test_registro_local_nunca_derruba(monkeypatch, tmp_path):
    blocker = tmp_path / "arquivo"
    blocker.write_text("", encoding="utf-8")
    monkeypatch.setenv("LOCALAPPDATA", str(blocker))  # "pasta" que é arquivo: não dá para gravar
    ligar_jarvis.note_local("teste")  # não levanta erro


def test_sem_o_registro_do_projeto_ainda_anota_no_local(monkeypatch, tmp_path):
    """O caso de 01/12: o logs/ligar.log não abre (OneDrive segurando); o local precisa receber tudo."""
    import logging

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    blocked_root = tmp_path / "proj"
    (blocked_root / "logs" / "ligar.log").mkdir(parents=True)  # uma pasta no lugar do arquivo: não abre
    monkeypatch.setattr(ligar_jarvis, "ROOT", blocked_root)
    root = logging.getLogger()
    before = list(root.handlers)
    try:
        ligar_jarvis.setup_logging()
        ligar_jarvis.log.info("Ligando o JARVIS (entrada no Windows).")
    finally:
        for h in root.handlers[:]:
            if h not in before:
                h.close()
                root.removeHandler(h)
    text = ligar_jarvis.local_log_path().read_text(encoding="utf-8")
    assert "Não consegui abrir o registro" in text and "Ligando o JARVIS" in text


def test_registro_diz_qual_gatilho_chamou(ligar, monkeypatch):
    notes = []
    monkeypatch.setattr(ligar_jarvis.log, "info", lambda msg, *a: notes.append(msg % a if a else msg))
    ligar_jarvis.main(RUN_ARGS)
    ligar_jarvis.main(["--logon"])
    assert notes[0].startswith("Gatilho reserva chamado")
    assert any(n.startswith("Atalho da Inicialização chamado") for n in notes[1:])
