"""V9.6.2: o ⏻ da ilha e do Modo Desk desliga o JARVIS inteiro (Parar-JARVIS.bat) e fecha o app.

Antes o ⏻ fechava só o app: backend, guardião e ouvido offline seguiam rodando, e o ouvido bipava confundindo
conversa e TV com "Jarvis"."""
import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _desktop():
    spec = importlib.util.spec_from_file_location("jarvis_desktop_desligar", ROOT / "desktop" / "jarvis_desktop.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jarvis_desktop_desligar"] = mod
    spec.loader.exec_module(mod)
    return mod


class W:
    destroyed = False

    def destroy(self):
        self.destroyed = True


def test_desligar_roda_o_parar_e_fecha_o_app(monkeypatch, tmp_path):
    d = _desktop()
    (tmp_path / "Parar-JARVIS.bat").write_text("@echo off\r\n", encoding="ascii")
    monkeypatch.setattr(d, "JARVIS_ROOT", str(tmp_path))
    calls = []
    monkeypatch.setattr(d.subprocess, "Popen", lambda args, **kw: calls.append((args, kw)))
    b = d.Bridge()
    b._main, b._island, b._chaser = W(), W(), W()
    b.shutdown_all()
    assert calls and calls[0][0] == ["cmd.exe", "/c", str(tmp_path / "Parar-JARVIS.bat")]
    assert calls[0][1]["cwd"] == str(tmp_path) and calls[0][1]["stdin"] == subprocess.DEVNULL
    assert "shell" not in calls[0][1]
    assert b._quitting and b._main.destroyed and b._island.destroyed


def test_sem_o_parar_o_app_fecha_mesmo_assim(monkeypatch, tmp_path):
    d = _desktop()
    monkeypatch.setattr(d, "JARVIS_ROOT", str(tmp_path))
    b = d.Bridge()
    b._main, b._island, b._chaser = W(), W(), W()
    b.shutdown_all()
    assert b._quitting and b._main.destroyed


def test_falha_ao_parar_nao_impede_fechar(monkeypatch, tmp_path):
    d = _desktop()
    (tmp_path / "Parar-JARVIS.bat").write_text("@echo off\r\n", encoding="ascii")
    monkeypatch.setattr(d, "JARVIS_ROOT", str(tmp_path))

    def boom(*a, **k):
        raise OSError("sem cmd")

    monkeypatch.setattr(d.subprocess, "Popen", boom)
    b = d.Bridge()
    b._main, b._island, b._chaser = W(), W(), W()
    b.shutdown_all()
    assert b._quitting


def test_parar_encerra_guardiao_antes_e_o_ouvido():
    bat = (ROOT / "Parar-JARVIS.bat").read_text(encoding="utf-8", errors="ignore")
    assert bat.index("guardiao.pid") < bat.index("LocalPort 8000") and "ouvido.pid" in bat


def test_botoes_chamam_desligar_tudo():
    for name in ("IslandApp.jsx", "DeskApp.jsx"):
        src = (ROOT / "frontend" / "src" / "components" / name).read_text(encoding="utf-8")
        assert "powerOff(" in src and "Desligar o JARVIS" in src
