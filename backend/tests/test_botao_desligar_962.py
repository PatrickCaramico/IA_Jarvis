"""V9.6.2: botão ⏻ DESLIGAR no GERENCIAR do bloqueio e no CONTROLES da central: para todos os serviços
(Parar-JARVIS.bat). Só o próprio PC pode pedir; vale com a central travada."""
import os
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from modules import access, desligar_tudo

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def client():
    import main

    access.reset_for_tests(access.UNLOCKED)
    with TestClient(main.app) as c:
        yield c


class _FakeWindowsOs:
    """V9.6.3: "nt" só para o código testado. Antes o teste trocava o os.name do Python inteiro: no Linux do CI o
    pathlib passava a criar WindowsPath e o próprio pytest caía (INTERNALERROR) ao mostrar qualquer falha."""
    name = "nt"

    def __getattr__(self, attr):
        return getattr(os, attr)


def _pretend_windows(monkeypatch):
    from routes import system as system_routes

    monkeypatch.setattr(desligar_tudo, "os", _FakeWindowsOs())
    monkeypatch.setattr(system_routes, "os", _FakeWindowsOs())


@pytest.fixture
def fake_stop(monkeypatch, tmp_path):
    bat = tmp_path / "Parar-JARVIS.bat"
    bat.write_text("@echo off\r\n", encoding="ascii")
    monkeypatch.setattr(desligar_tudo, "STOP_BAT", bat)
    monkeypatch.setattr(desligar_tudo, "DELAY_S", 0)
    _pretend_windows(monkeypatch)
    ran = []
    monkeypatch.setattr(desligar_tudo, "stop_all", lambda: ran.append(True) or True)
    return ran


def test_pelo_proprio_pc_desliga(client, monkeypatch, fake_stop):
    monkeypatch.setattr("core.runtime.is_local_conn", lambda conn: True)
    r = client.post("/api/system/power-off", json={"confirm": True})
    assert r.status_code == 200 and r.json()["ok"] is True
    for _ in range(100):  # a tarefa roda no laço do servidor de teste, logo depois da resposta
        if fake_stop:
            break
        time.sleep(0.02)
    assert fake_stop == [True]


def test_outro_aparelho_nao_desliga(client, monkeypatch, fake_stop):
    monkeypatch.setattr("core.runtime.is_local_conn", lambda conn: False)
    assert client.post("/api/system/power-off", json={"confirm": True}).status_code in (401, 403)
    assert fake_stop == []


def test_sem_o_parar_avisa(client, monkeypatch, tmp_path):
    monkeypatch.setattr("core.runtime.is_local_conn", lambda conn: True)
    monkeypatch.setattr(desligar_tudo, "STOP_BAT", tmp_path / "nao-existe.bat")
    assert client.post("/api/system/power-off", json={"confirm": True}).status_code == 501


def test_vale_com_a_central_travada():
    assert access.is_allowed("POST", "/api/system/power-off", access.LOCKED)


def test_stop_all_roda_o_parar_solto(monkeypatch, tmp_path):
    bat = tmp_path / "Parar-JARVIS.bat"
    bat.write_text("@echo off\r\n", encoding="ascii")
    monkeypatch.setattr(desligar_tudo, "STOP_BAT", bat)
    _pretend_windows(monkeypatch)
    calls = []
    monkeypatch.setattr(desligar_tudo.subprocess, "Popen", lambda args, **kw: calls.append((args, kw)))
    assert desligar_tudo.stop_all() is True
    args, kw = calls[0]
    assert args == ["cmd.exe", "/c", str(bat)] and "shell" not in kw and kw["stdin"] == subprocess.DEVNULL


def test_botoes_na_tela():
    lock = (ROOT / "frontend" / "src" / "components" / "LockScreen.jsx").read_text(encoding="utf-8")
    hud = (ROOT / "frontend" / "src" / "utils" / "controls.js").read_text(encoding="utf-8")  # V9.6.3: a lista saiu do HudLayout
    assert "<PowerOffButton" in lock and "BACKEND_ON_THIS_PC" in lock
    assert '{ id: "power", icon: "⏻", label: "DESLIGAR"' in hud
