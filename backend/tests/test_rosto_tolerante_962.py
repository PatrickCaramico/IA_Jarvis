"""V9.6.2: o ERA EU acha o rosto em miniatura de lado (detector tolerante) e o vigia não chama o dono de intruso quando
a semelhança fica perto do limite (zona de dúvida)."""
from modules import face
from skills.seguranca import CameraGuard


class _FakeDetector:
    def __init__(self, finds_at):
        self.threshold = 0.85
        self.finds_at = finds_at  # o rosto só aparece com este limite ou menos
        self.calls = []

    def setScoreThreshold(self, value):  # noqa: N802 - nome da API do OpenCV
        self.threshold = value


def test_detector_tolerante_acha_e_volta_ao_normal(monkeypatch):
    det = _FakeDetector(finds_at=0.5)
    monkeypatch.setattr(face, "_detector", det, raising=False)
    monkeypatch.setattr(face, "_embedding", lambda img: (("vetor",), 1) if det.threshold <= det.finds_at else (None, 0))
    monkeypatch.setattr(face.cv2, "resize", lambda img, size, interpolation=None: img, raising=False)

    class Img:
        shape = (270, 360, 3)

    assert face._embedding_lenient(Img()) == ("vetor",)
    assert det.threshold == 0.85  # o vigia e o desbloqueio continuam com o limite de sempre


def test_sem_rosto_nem_tolerante_devolve_none(monkeypatch):
    det = _FakeDetector(finds_at=0.1)
    monkeypatch.setattr(face, "_detector", det, raising=False)
    monkeypatch.setattr(face, "_embedding", lambda img: (None, 0))
    monkeypatch.setattr(face.cv2, "resize", lambda img, size, interpolation=None: img, raising=False)

    class Img:
        shape = (270, 360, 3)

    assert face._embedding_lenient(Img()) is None
    assert det.threshold == 0.85


def test_zona_de_duvida_fica_entre_estranho_e_limite():
    from config import settings

    assert 0.2 < face.DOUBT_MIN < settings.FACE_THRESHOLD


def test_rosto_em_duvida_nao_vira_intruso():
    g = CameraGuard()
    doubt = {"faces": 1, "known": 0, "unknown": 0, "doubtful": 1, "best": 0.33}
    actions = []
    for t in range(0, 200, 20):
        actions += g.step(float(t), True, doubt)
    assert "intruso" not in actions


def test_estranho_de_verdade_continua_virando_intruso():
    g = CameraGuard()
    stranger = {"faces": 1, "known": 0, "unknown": 1, "doubtful": 0, "best": 0.05}
    actions = []
    for t in range(0, 100, 20):
        actions += g.step(float(t), True, stranger)
    assert "intruso" in actions
