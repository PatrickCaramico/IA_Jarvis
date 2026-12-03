"""V9.6.2: escaneamento facial mais rápido sem ficar menos seguro.

Medido no PC: o primeiro escaneamento ao abrir a central levava 5,6 s (modelo 1,7 s + foto 0,4 s + primeira passada
das redes ~2 s + câmera 1 a 3 s, tudo em fila, mais 0,3 s fechando a câmera). Agora: modelos, aquecimento e foto
ficam prontos em segundo plano, a câmera abre em paralelo com o preparo e o fechamento vai para segundo plano.
"""
import threading
import time

import numpy as np
import pytest

from modules import face, vision


class FakeCap:
    def __init__(self):
        self.released = threading.Event()

    def read(self):
        time.sleep(0.002)
        return True, np.zeros((240, 320, 3), dtype=np.uint8)

    def release(self):
        self.released.set()


class FakeRecognizer:
    def __init__(self, score=0.9):
        self.score = score
        self.features = 0

    def alignCrop(self, img, face_box):  # noqa: N802 - API do OpenCV
        return img

    def feature(self, img):
        self.features += 1
        return np.ones((1, 128), dtype=np.float32)

    def match(self, a, b, kind):
        return self.score


@pytest.fixture
def fake(monkeypatch, tmp_path):
    photo = tmp_path / "profile.jpg"
    photo.write_bytes(b"x")
    monkeypatch.setattr(face, "PHOTO_PATH", photo)
    monkeypatch.setattr(face, "_ref_cache", {})
    monkeypatch.setattr(face, "_warmed", False)
    monkeypatch.setattr(face, "_detector", object())
    rec = FakeRecognizer()
    monkeypatch.setattr(face, "_recognizer", rec)
    monkeypatch.setattr(face.cv2, "imdecode", lambda *a, **k: np.zeros((10, 10, 3), dtype=np.uint8))
    calls = {"embedding": 0, "faces": 0}

    def embedding(img):
        calls["embedding"] += 1
        return np.ones((1, 128), dtype=np.float32), 1

    def faces(img):
        calls["faces"] += 1
        return [np.array([80, 60, 100, 120, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.99])]

    monkeypatch.setattr(face, "_embedding", embedding)
    monkeypatch.setattr(face, "_faces", faces)
    monkeypatch.setattr(face.settings, "FACE_TIMEOUT", 2.0)
    monkeypatch.setattr(face.settings, "FACE_STREAM_FPS", 1000.0)
    monkeypatch.setattr(face, "release_later", lambda cap: cap.release())
    return {"photo": photo, "calls": calls, "rec": rec, "mp": monkeypatch}


def test_preload_deixa_tudo_pronto_e_o_escaneamento_nao_recalcula_a_foto(fake):
    assert not face.models_ready()
    took = face.preload()
    assert face.models_ready()
    assert set(took) == {"modelos", "aquecer", "fotos"}
    assert fake["calls"]["embedding"] == 1
    fake["mp"].setattr(face, "open_camera", FakeCap)
    stages = []
    r = face.verify_against_profile(on_stage=stages.append)
    assert r["verified"] is True
    assert fake["calls"]["embedding"] == 1  # a foto não foi recalculada
    assert stages == ["camera"]  # com tudo pronto, só falta a câmera


def test_foto_nova_gera_vetor_novo(fake):
    face.preload()
    photo = fake["photo"]
    photo.write_bytes(b"outra foto maior")  # tamanho e data mudam
    face._reference_embeddings()
    assert fake["calls"]["embedding"] == 2


def test_cache_por_foto_nao_alterna_entre_vigia_e_escaneamento(fake, tmp_path):
    other = tmp_path / "p2.jpg"
    other.write_bytes(b"y")
    face._reference_embeddings()
    face._reference_embeddings([("a", fake["photo"]), ("b", other)])
    face._reference_embeddings()
    face._reference_embeddings([("a", fake["photo"]), ("b", other)])
    assert fake["calls"]["embedding"] == 2  # uma vez por foto


def test_frio_avisa_preparando_e_a_camera_abre_em_paralelo(fake):
    opened_at = {}
    loaded_at = {}

    def slow_load():
        time.sleep(0.3)
        loaded_at["t"] = time.monotonic()

    def open_cam():
        opened_at["t"] = time.monotonic()
        return FakeCap()

    fake["mp"].setattr(face, "_load_models", slow_load)
    fake["mp"].setattr(face, "open_camera", open_cam)
    stages = []
    r = face.verify_against_profile(on_stage=stages.append)
    assert r["verified"] is True
    assert stages[0] == "preparing"
    assert opened_at["t"] < loaded_at["t"]  # a câmera começou a abrir antes do preparo terminar


def test_seguranca_continua_conferindo_o_rosto_de_verdade(fake):
    face.preload()
    fake["rec"].score = 0.1  # abaixo do FACE_THRESHOLD
    fake["mp"].setattr(face.settings, "FACE_TIMEOUT", 0.4)
    fake["mp"].setattr(face, "open_camera", FakeCap)
    before = fake["rec"].features
    r = face.verify_against_profile()
    assert r["verified"] is False and r["saw_face"] is True
    assert fake["rec"].features > before  # cada quadro foi comparado com o rosto cadastrado


def test_erro_no_preparo_solta_a_camera(fake):
    cap = FakeCap()

    def broken():
        raise RuntimeError("modelo corrompido")

    fake["mp"].setattr(face, "_load_models", broken)
    fake["mp"].setattr(face, "open_camera", lambda: cap)
    with pytest.raises(RuntimeError, match="modelo corrompido"):
        face.verify_against_profile()
    assert cap.released.wait(2.0)


def test_foto_sem_rosto_solta_a_camera(fake):
    cap = FakeCap()
    fake["mp"].setattr(face, "_embedding", lambda img: (None, 0))
    fake["mp"].setattr(face, "open_camera", lambda: cap)
    with pytest.raises(RuntimeError, match="foto de perfil"):
        face.verify_against_profile()
    assert cap.released.wait(2.0)


def test_camera_que_nao_abre_vira_erro_honesto(fake):
    def no_cam():
        raise RuntimeError("Não foi possível abrir a câmera")

    fake["mp"].setattr(face, "open_camera", no_cam)
    with pytest.raises(RuntimeError, match="abrir a câmera"):
        face.verify_against_profile()


def test_camera_lenta_demais_tem_prazo_e_e_liberada_quando_abrir(fake):
    cap = FakeCap()
    gate = threading.Event()

    def slow_cam():
        gate.wait(2.0)
        return cap

    fake["mp"].setattr(face, "CAMERA_OPEN_TIMEOUT", 0.2)
    fake["mp"].setattr(face, "open_camera", slow_cam)
    with pytest.raises(RuntimeError, match="não abriu a tempo"):
        face.verify_against_profile()
    gate.set()
    assert cap.released.wait(2.0)  # ninguém fica com a webcam presa


def test_release_later_faz_o_proximo_open_esperar(monkeypatch):
    order = []
    gate = threading.Event()

    class SlowCap:
        def release(self):
            gate.wait(2.0)
            order.append("release")

    class Opened:
        def isOpened(self):  # noqa: N802 - API do OpenCV
            order.append("open")
            return True

    monkeypatch.setattr(vision.cv2, "VideoCapture", lambda *a: Opened())
    vision.release_later(SlowCap())
    t = threading.Thread(target=lambda: vision.open_camera(0))
    t.start()
    time.sleep(0.1)
    assert order == []  # esperando o fechamento
    gate.set()
    t.join(2.0)
    assert order == ["release", "open"]


def test_rota_avisa_a_etapa_para_a_central(isolated_data, monkeypatch):
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    import main
    from core import session, speech
    from modules import access
    from modules import tts as tts_module

    async def fake_speak(text, release_busy=True, idle_after=True):
        session.busy = False if release_busy else session.busy

    monkeypatch.setattr(speech, "speak", fake_speak)
    monkeypatch.setattr(tts_module, "stop_playback", lambda: None)
    session.busy = False
    client = TestClient(main.app)

    sent = []

    async def fake_send_local(event):
        sent.append(event)
        return 1

    async def fake_broadcast(event):
        return 1

    monkeypatch.setattr(main.manager, "send_local", fake_send_local)
    monkeypatch.setattr(main.manager, "broadcast", fake_broadcast)
    monkeypatch.setattr(face, "has_profile", lambda: True)
    monkeypatch.setattr(face, "get_name", lambda: "")

    def fake_verify(timeout=None, on_frame=None, refs=None, on_stage=None):
        on_stage("preparing")
        on_stage("camera")
        time.sleep(0.1)
        return {"verified": False, "saw_face": False, "score": -1.0}

    monkeypatch.setattr(face, "verify_against_profile", fake_verify)
    access.lock("test")
    client.post("/api/auth/verify", json={"mode": "login", "trigger": "button"})
    stages = [e["stage"] for e in sent if e["type"] == "face_scan_stage"]
    assert stages == ["preparing", "camera"]
