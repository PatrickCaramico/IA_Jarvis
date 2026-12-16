"""V9.6.2: "Era o senhor?" no relatório de segurança. ERA EU guarda a foto como referência extra do rosto do dono e
tira o aviso (e os outros avisos novos em que ele passa a ser reconhecido)."""
import pytest
from fastapi.testclient import TestClient

from modules import access, face, lock_log
from skills import seguranca


@pytest.fixture
def client():
    import main

    access.reset_for_tests(access.UNLOCKED)
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def owner(monkeypatch, tmp_path):
    photo = tmp_path / "perfil" / "profile.jpg"
    photo.parent.mkdir()
    photo.write_bytes(b"principal")
    monkeypatch.setattr(face, "PHOTO_PATH", photo)
    monkeypatch.setattr(face, "_embedding_of_bytes", lambda jpeg: None if jpeg == b"sem rosto" else [1.0])
    return photo


def _event(kind, photo_bytes=None, name=None):
    photo = None
    if photo_bytes is not None:
        lock_log.INTRUDERS_DIR.mkdir(parents=True, exist_ok=True)
        photo = name or f"tentativa_{len(list(lock_log.INTRUDERS_DIR.glob('*.jpg')))}.jpg"
        (lock_log.INTRUDERS_DIR / photo).write_bytes(photo_bytes)
    return seguranca.add_event(kind, f"evento {kind}", photo)


# ------------------------------------------------------------------ fotos extras do rosto
def test_foto_extra_vira_referencia_junto_com_a_principal(owner):
    assert face.extras_count() == 0
    face.learn_from_photo(b"eu de lado")
    items = face._with_extras([("dono", owner)])
    assert items[0] == ("dono", owner)
    assert len(items) == 2 and items[1][0] == "dono" and items[1][1].parent == face.extras_dir(owner)


def test_guarda_no_maximo_as_mais_novas(owner, monkeypatch):
    monkeypatch.setattr(face, "MAX_EXTRA", 3)
    for i in range(5):
        face.learn_from_photo(f"foto {i}".encode())
    assert face.extras_count() == 3


def test_foto_sem_rosto_nao_e_guardada(owner):
    with pytest.raises(ValueError):
        face.learn_from_photo(b"sem rosto")
    assert face.extras_count() == 0


def test_sem_rosto_cadastrado_nao_aprende(owner):
    owner.unlink()
    with pytest.raises(ValueError):
        face.learn_from_photo(b"eu")


# ------------------------------------------------------------------ ERA EU
def test_era_eu_aprende_e_tira_os_avisos_dele(isolated_data, owner, monkeypatch):
    eu1 = _event("intruso", b"eu 1")
    eu2 = _event("intruso", b"eu 2")
    outro = _event("intruso", b"outra pessoa")
    usb = _event("usb")
    monkeypatch.setattr(face, "photo_matches", lambda jpeg, refs=None: jpeg.startswith(b"eu"))
    out = seguranca.confirm_owner(eu1["id"])
    assert out == {"removed": 2, "extras": 1}
    left = {e["id"] for e in seguranca._load()["events"]}
    assert left == {outro["id"], usb["id"]}
    assert not (lock_log.INTRUDERS_DIR / eu1["photo"]).exists()
    assert not (lock_log.INTRUDERS_DIR / eu2["photo"]).exists()
    assert (lock_log.INTRUDERS_DIR / outro["photo"]).exists()


def test_era_eu_sem_foto_ou_de_outro_tipo(isolated_data, owner):
    sem = _event("tentativa")
    usb = _event("usb")
    with pytest.raises(ValueError):
        seguranca.confirm_owner(sem["id"])
    with pytest.raises(ValueError):
        seguranca.confirm_owner(usb["id"])
    with pytest.raises(ValueError):
        seguranca.confirm_owner("naoexiste")
    assert face.extras_count() == 0


def test_rota_era_eu(client, isolated_data, owner, monkeypatch):
    access.reset_for_tests(access.UNLOCKED)  # o isolated_data volta a central para travada
    monkeypatch.setattr(face, "photo_matches", lambda jpeg, refs=None: False)
    ev = _event("intruso", b"eu")
    r = client.post(f"/api/security/events/{ev['id']}/era-eu")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and body["removed"] == 1
    assert body["text"] == "Obrigado, senhor. Guardei essa foto para reconhecê-lo melhor e tirei o aviso."
    assert client.post("/api/security/events/../../x/era-eu").status_code == 404
    assert client.post("/api/security/events/abcdef123456/era-eu").status_code == 400


def test_era_eu_exige_a_central_liberada():
    assert not access.is_allowed("POST", "/api/security/events/abcdef123456/era-eu", access.LOCKED)
