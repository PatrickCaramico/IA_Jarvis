"""V9.6.2: a rota PATCH /api/prefs aceita todas as chaves que as telas salvam.

Antes, o modelo da rota não tinha os campos da APARÊNCIA do bloqueio, do vigia da câmera e de outros interruptores:
o pydantic descartava sem erro, a rota devolvia o valor antigo e a central voltava a escolha ("não consigo mexer").
"""
import re
from pathlib import Path

import pytest

pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from modules import prefs  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

# Valor diferente do padrão para cada chave que a central salva pela rota.
CHANGES = {
    "lock_accent": "dourado",
    "lock_background": "estrelas",
    "lock_clock_style": "compacto",
    "lock_phrase": "Bem-vindo de volta, senhor.",
    "lock_motion": "leve",
    "lock_avatar_enabled": True,
    "lock_mic_on": False,
    "camera_guard_enabled": False,
    "camera_guard_auto_lock": False,
    "camera_guard_away_minutes": 10,
    "camera_guard_lock_windows": True,
    "usb_alert_enabled": False,
    "auto_optimize_enabled": False,
    "avisar_ligar_desligar": False,
    "briefing_end_volume": 60,
}


@pytest.fixture
def client(isolated_data):
    return TestClient(main.app)


@pytest.mark.parametrize("key,value", list(CHANGES.items()))
def test_patch_salva_a_chave(client, key, value):
    assert prefs.get_all()[key] != value
    r = client.patch("/api/prefs", json={key: value})
    assert r.status_code == 200, r.text
    assert r.json()[key] == value
    assert prefs.get_all()[key] == value


def test_aparencia_invalida_e_recusada(client):
    assert client.patch("/api/prefs", json={"lock_accent": "rosa-choque"}).status_code == 400
    assert client.patch("/api/prefs", json={"lock_phrase": "x" * 61}).status_code == 400


def test_toda_chave_que_as_telas_salvam_e_aceita():
    """Procura nas telas onPatch({chave: ...}) e PATCH /api/prefs com {chave: ...}: toda chave precisa existir na rota."""
    from routes.profile import PrefsRequest

    src = ROOT / "frontend" / "src"
    keys = set()
    for f in list(src.rglob("*.jsx")) + list(src.rglob("*.js")):
        text = f.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"onPatch\(\{\s*([a-z0-9_]+)\s*:", text):
            keys.add(m.group(1))
        for m in re.finditer(r"/api/prefs\",\s*\{[^}]*JSON\.stringify\(\{\s*([a-z0-9_]+)\s*:", text):
            keys.add(m.group(1))
    keys &= set(prefs._DEFAULTS)
    assert keys, "não achei nenhuma chave nas telas"
    faltando = sorted(k for k in keys if k not in PrefsRequest.model_fields)
    assert not faltando, f"a rota descarta: {faltando}"
