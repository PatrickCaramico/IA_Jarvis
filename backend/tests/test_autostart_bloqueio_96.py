"""V9.6: o Windows pode desativar o atalho da inicialização sem apagá-lo; o JARVIS agora vê isso e reativa ao
ligar de novo (de 24/11 a 30/11 a tela dizia "ligado" e ele não ligava com o Windows)."""
import asyncio
from pathlib import Path

import pytest

from modules import always_on, autostart, event_log

DISABLED = bytes([3, 0, 0, 0, 0x52, 0x68, 0x24, 0x87, 0x1D, 0x7C, 0xDD, 0x01])


@pytest.fixture
def pc(monkeypatch, tmp_path):
    reg = {"value": None, "writes": []}
    pyw = tmp_path / "pythonw.exe"
    pyw.write_text("", encoding="utf-8")
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))
    monkeypatch.setattr(autostart, "_is_windows", lambda: True)
    monkeypatch.setattr(autostart, "pythonw", lambda: pyw)
    monkeypatch.setattr(autostart, "_read_approved", lambda: reg["value"])

    def write(value):
        reg["writes"].append(value)
        reg["value"] = value

    monkeypatch.setattr(autostart, "_write_approved", write)
    monkeypatch.setattr(autostart.subprocess, "run",
                        lambda args, env=None, **kw: Path(env["JARVIS_LNK"]).write_text("lnk", encoding="utf-8"))
    return reg


def test_disabled_by_windows_shows_as_blocked(pc):
    autostart.enable()
    pc["value"] = DISABLED
    st = autostart.status()
    assert st["enabled"] is False and st["blocked"] is True and "Windows desativou" in st["message"]


def test_enabled_value_or_no_value_is_not_blocked(pc):
    autostart.enable()
    for value in (None, autostart.APPROVED_ON, bytes([6] + [0] * 11)):
        pc["value"] = value
        assert autostart.status()["blocked"] is False and autostart.status()["enabled"] is True


def test_turning_on_again_reactivates(pc):
    autostart.enable()
    pc["value"] = DISABLED
    res = always_on.set_autostart(True)
    assert res["ok"] and res["enabled"] and not res["blocked"]
    assert pc["writes"] == [autostart.APPROVED_ON]


def test_enable_does_not_write_when_not_blocked(pc):
    autostart.enable()
    autostart.enable()
    assert pc["writes"] == []


def test_backend_start_only_warns_never_reactivates(pc, monkeypatch):
    autostart.enable()
    pc["value"] = DISABLED
    events = []
    monkeypatch.setattr(event_log, "add", lambda *a: events.append(a))
    monkeypatch.setattr(always_on, "enabled", lambda: True)
    res = always_on.ensure_autostart()
    assert res["changed"] is False and pc["writes"] == []
    assert events and "não liga mais com o Windows" in events[0][1]


def test_voice_consult_tells_the_truth(pc, real_skills):
    from core.skills import router

    autostart.enable()
    pc["value"] = DISABLED
    result = asyncio.run(router.try_fast_path("voce liga junto com o windows?"))
    assert result is not None and "o Windows me desativou" in result.speech
