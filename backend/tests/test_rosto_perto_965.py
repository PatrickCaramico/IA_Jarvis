"""V9.6.5: a central só tenta reconhecer quem está na frente; quem passa ao fundo não conta."""
import cv2
import numpy as np
import pytest

from modules import face, webcam_pessoal
from skills import seguranca


def _rosto(largura):
    return [100.0, 80.0, float(largura), float(largura) * 1.2]


def test_quem_passa_ao_fundo_nao_e_comparado():
    longe, perto = _rosto(40), _rosto(140)
    assert face._de_perto([longe], 640) == []  # noqa: SLF001
    assert face._largest_face(face._de_perto([longe, perto], 640)) is perto  # noqa: SLF001
    assert face._largest_face(face._de_perto([], 640)) is None  # noqa: SLF001


def test_vale_em_qualquer_resolucao():
    assert face._de_perto([_rosto(52)], 640) and not face._de_perto([_rosto(52)], 1280)  # noqa: SLF001


# ------------------------------------------------------------------ em todos os caminhos que comparam ou guardam foto
class _Rede:
    comparou = 0

    def alignCrop(self, img, f):  # noqa: N802 - API do OpenCV
        return img

    def feature(self, img):
        return np.ones((1, 128), np.float32)

    def match(self, a, b, kind):
        _Rede.comparou += 1
        return 0.0  # ninguém conhecido


class _Camera:
    def read(self):
        return True, np.zeros((480, 640, 3), np.uint8)

    def release(self):
        pass


@pytest.fixture
def cena(monkeypatch, tmp_path):
    foto = tmp_path / "eu.jpg"
    foto.write_bytes(b"x")
    _Rede.comparou = 0
    monkeypatch.setattr(face, "PHOTO_PATH", foto)
    monkeypatch.setattr(face, "_load_models", lambda: None)
    monkeypatch.setattr(face, "_recognizer", _Rede())
    monkeypatch.setattr(face, "open_camera", _Camera)
    monkeypatch.setattr(face, "release_later", lambda cap: None)
    monkeypatch.setattr(face, "_reference_embeddings", lambda refs=None: [("dono", np.ones((1, 128), np.float32))])
    monkeypatch.setattr(face.settings, "FACE_TIMEOUT", 0.6)
    vistos = []
    # a detecção de verdade roda numa cópia de 320 px: o filtro tem de valer depois da volta para o tamanho original
    monkeypatch.setattr(face, "_faces", lambda img: [np.array([10, 10, larg * img.shape[1] / 640, larg * img.shape[1] / 640] + [0] * 11, np.float32)
                                                    for larg in vistos])
    return vistos


LIMITE = int(face.PERTO_MIN * 640)  # 51 px numa webcam de 640


def test_vigia_e_pin_errado_ignoram_o_fundo(cena):
    cena[:] = [LIMITE - 6]
    r = face.look_once()
    assert (r["faces"], r["longe"], r["unknown"], r["jpeg"]) == (0, 1, 0, None) and _Rede.comparou == 0
    cena[:] = [LIMITE - 6, LIMITE + 6]
    r = face.look_once()
    assert (r["faces"], r["longe"], r["unknown"]) == (1, 1, 1) and r["jpeg"] and _Rede.comparou == 1


def test_desbloqueio_ignora_o_fundo(cena):
    cena[:] = [LIMITE - 6]
    assert face.verify_against_profile()["verified"] is False and _Rede.comparou == 0
    cena[:] = [LIMITE + 6]
    face.verify_against_profile()
    assert _Rede.comparou > 0


def test_camera_pessoal_ignora_o_fundo(cena, monkeypatch, tmp_path):
    monkeypatch.setattr(webcam_pessoal, "_owner_photo", lambda: face.PHOTO_PATH)
    jpeg = cv2.imencode(".jpg", np.zeros((480, 640, 3), np.uint8))[1].tobytes()
    cena[:] = [LIMITE - 6]
    assert webcam_pessoal.match_owner(jpeg) == {"face": False, "owner": False, "box": None} and _Rede.comparou == 0
    cena[:] = [LIMITE + 6]
    assert webcam_pessoal.match_owner(jpeg)["face"] is True and _Rede.comparou == 1


def test_presenca_aceita_de_longe_sem_comparar(cena):
    cena[:] = [LIMITE - 6]
    assert face.detect_presence(0.4) is True and _Rede.comparou == 0


def test_dono_longe_da_mesa_so_adia_a_tranca_por_ausencia():
    def quando(look):
        g = seguranca.CameraGuard()
        g.step(0, False, {"known": 1})
        return next(t for t in range(60, 3600, 60) if "ausente" in g.step(t, False, look, 5))

    assert quando({"longe": 0}) == 300 and quando({"longe": 1}) == 600
