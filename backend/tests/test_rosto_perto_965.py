"""V9.6.5: a central só tenta reconhecer quem está na frente; quem passa ao fundo não conta."""
from modules import face


def _rosto(largura):
    return [100.0, 80.0, float(largura), float(largura) * 1.2]


def test_quem_passa_ao_fundo_nao_e_comparado():
    longe, perto = _rosto(40), _rosto(140)
    assert face._de_perto([longe], 640) == []  # noqa: SLF001
    assert face._largest_face(face._de_perto([longe, perto], 640)) is perto  # noqa: SLF001
    assert face._largest_face(face._de_perto([], 640)) is None  # noqa: SLF001


def test_vale_em_qualquer_resolucao():
    assert face._de_perto([_rosto(52)], 640) and not face._de_perto([_rosto(52)], 1280)  # noqa: SLF001
