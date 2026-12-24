"""V9.6.2: vigia da câmera sempre ligado (com a foto de quem tenta entrar), aparência da tela de bloqueio
(cor, fundo com foto própria, relógio, frase, animação) e as rotas da foto de fundo."""
import base64

import pytest
from fastapi.testclient import TestClient

from core import safe_io
from modules import access, fundo_bloqueio, prefs


@pytest.fixture
def client():
    import main

    access.reset_for_tests(access.UNLOCKED)
    with TestClient(main.app) as c:
        yield c


def _png() -> str:
    import cv2
    import numpy as np

    img = np.zeros((40, 3000, 3), dtype=np.uint8)
    img[:, :, 1] = 200
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode()


# ------------------------------------------------------------------ vigia sempre ligado
def test_padrao_novo_vem_com_o_vigia_e_a_foto_ligados():
    p = prefs.get_all()
    assert p["camera_guard_enabled"] is True
    assert p["lock_save_failed_photo"] is True


def test_migracao_liga_o_vigia_uma_vez_sem_travar_de_surpresa():
    safe_io.write_json(prefs._SETTINGS_PATH, {"camera_guard_enabled": False, "lock_save_failed_photo": False,
                                              "camera_guard_auto_lock": True})
    p = prefs.get_all()
    assert p["camera_guard_enabled"] is True
    assert p["lock_save_failed_photo"] is True
    assert p["camera_guard_auto_lock"] is False  # quem não usava o vigia não passa a ter a central travada sozinha
    # depois da migração, a escolha do usuário vale (desligar fica desligado)
    prefs.update(camera_guard_enabled=False)
    assert prefs.get_all()["camera_guard_enabled"] is False


def test_migracao_respeita_quem_ja_usava_o_vigia():
    safe_io.write_json(prefs._SETTINGS_PATH, {"camera_guard_enabled": True, "camera_guard_auto_lock": True})
    p = prefs.get_all()
    assert p["camera_guard_enabled"] is True and p["camera_guard_auto_lock"] is True


def test_tentativa_de_entrar_guarda_foto_com_o_padrao():
    from routes import access as access_routes

    assert access_routes.photos_on() is True


# ------------------------------------------------------------------ aparência: validação
@pytest.mark.parametrize("patch", [
    {"lock_accent": "dourado"}, {"lock_background": "estrelas"}, {"lock_clock_style": "escondido"},
    {"lock_motion": "leve"}, {"lock_phrase": "Bem-vindo de volta, senhor."}, {"lock_phrase": ""},
])
def test_aparencia_valida(patch):
    assert prefs.validate_patch(dict(patch)) is None


@pytest.mark.parametrize("patch", [
    {"lock_accent": "rosa"}, {"lock_background": "video"}, {"lock_clock_style": "gigante"},
    {"lock_motion": "turbo"}, {"lock_phrase": 3}, {"lock_phrase": "a" * 61},
])
def test_aparencia_invalida(patch):
    assert prefs.validate_patch(dict(patch))


def test_frase_tem_os_espacos_limpos():
    patch = {"lock_phrase": "  Olá,    senhor  "}
    assert prefs.validate_patch(patch) is None
    assert patch["lock_phrase"] == "Olá, senhor"


def test_aparencia_e_lida_com_a_central_bloqueada():
    view = prefs.public_view(prefs.get_all())
    for key in ("lock_accent", "lock_background", "lock_background_v", "lock_clock_style", "lock_motion"):
        assert key in view
    assert "lock_phrase" not in view  # V9.6.3: a frase é texto do senhor e não aparece mais bloqueada


# ------------------------------------------------------------------ foto de fundo
def test_foto_de_fundo_envia_mostra_e_remove(client):
    assert client.get("/api/lock/background").status_code == 404
    r = client.post("/api/lock/background", json={"image": _png()})
    assert r.status_code == 200 and r.json()["ok"] is True
    p = prefs.get_all()
    assert p["lock_background"] == "foto" and p["lock_background_v"] > 0
    img = client.get("/api/lock/background")
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    assert img.content[:2] == b"\xff\xd8"  # sempre regravada como JPEG

    import cv2
    import numpy as np

    saved = cv2.imdecode(np.frombuffer(img.content, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert saved.shape[1] == fundo_bloqueio.MAX_WIDTH  # reduzida

    assert client.delete("/api/lock/background").status_code == 200
    assert prefs.get_all()["lock_background"] == "padrao"
    assert client.get("/api/lock/background").status_code == 404


def test_foto_de_fundo_recusa_o_que_nao_e_imagem(client):
    fake = "data:image/png;base64," + base64.b64encode(b"MZ isto e um programa").decode()
    r = client.post("/api/lock/background", json={"image": fake})
    assert r.status_code == 400
    assert fundo_bloqueio.path() is None


def test_foto_so_aparece_com_o_fundo_foto_escolhido(client):
    assert client.post("/api/lock/background", json={"image": _png()}).status_code == 200
    prefs.update(lock_background="liso")
    assert client.get("/api/lock/background").status_code == 404


def test_a_foto_de_fundo_nao_sai_bloqueada():
    assert not access.is_allowed("GET", "/api/lock/background", access.LOCKED)
    assert not access.is_allowed("POST", "/api/lock/background", access.LOCKED)
    assert not access.is_allowed("DELETE", "/api/lock/background", access.LOCKED)
