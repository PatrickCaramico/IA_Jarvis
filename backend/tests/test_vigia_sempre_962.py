"""V9.6.2: o vigia da câmera vem ligado (e liga uma vez para quem já tinha configurações salvas), para o rosto de
quem tentar abrir o JARVIS aparecer no relatório de segurança."""
from core import safe_io
from modules import prefs


def test_padrao_vem_ligado(isolated_data):
    p = prefs.get_all()
    assert p["camera_guard_enabled"] is True
    assert p["lock_save_failed_photo"] is True


def test_configuracao_antiga_liga_uma_vez(isolated_data):
    safe_io.write_json(prefs._SETTINGS_PATH, {"camera_guard_enabled": False, "lock_save_failed_photo": False,
                                              "_v422_spotify_card": True, "_v44_fan_auto": True})
    p = prefs.get_all()
    assert p["camera_guard_enabled"] is True and p["lock_save_failed_photo"] is True
    assert safe_io.read_json(prefs._SETTINGS_PATH)["_v962_vigia_camera"] is True


def test_desligar_depois_fica_desligado(isolated_data):
    prefs.get_all()
    prefs.update(camera_guard_enabled=False)
    assert prefs.get_all()["camera_guard_enabled"] is False
    assert prefs.get_all()["camera_guard_enabled"] is False
