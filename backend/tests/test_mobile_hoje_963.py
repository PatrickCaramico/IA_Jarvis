"""V9.6.3 (mobile): a tela Hoje diz o estado do PC só para outro aparelho, e nunca em visita."""
from core import voice_route
from modules import access, hoje


def test_estado_do_pc_so_para_outro_aparelho(isolated_data, monkeypatch):
    monkeypatch.setattr(access, "familia", lambda: "")
    monkeypatch.setattr(access, "effective_state", lambda *a, **k: access.UNLOCKED)
    monkeypatch.setattr(voice_route, "is_remote", lambda: False)
    assert hoje.montar()["pc"] is None
    monkeypatch.setattr(voice_route, "is_remote", lambda: True)
    pc = hoje.montar()["pc"]
    assert pc["estado"] == "ligado" and pc["texto"].startswith("PC ligado")
    assert "checkin" not in [c["id"] for c in hoje.montar()["cartoes"]]
    monkeypatch.setattr(access, "effective_state", lambda *a, **k: access.GUEST)
    assert "pc" not in hoje.montar()
