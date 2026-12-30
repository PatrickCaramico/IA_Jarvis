"""V9.5.5: música do "bom dia" no Spotify do PC. Antes, com o Spotify do celular aberto, o JARVIS escolhia o celular e
nem abria o programa no PC; uma tentativa que falhou cedo bloqueava a música do dia; e o briefing não avisava que
estava esperando o Spotify. V9.6.8: ele não espera mais (ver test_briefing_vivo_968.py)."""
from datetime import date

from modules import morning_music as mm
from modules import prefs, spotify

TODAY = date(2026, 11, 25)
PHONE = {"id": "cel", "type": "Smartphone", "is_active": False}
PC = {"id": "pc1", "type": "Computer", "is_active": False}


# ------------------------------------------------------------------ o Spotify do PC
def test_prefere_o_pc_mesmo_com_o_celular_aberto(monkeypatch):
    rodadas = iter([[PHONE], [PHONE], [PHONE, PC]])
    abriu = []
    monkeypatch.setattr(spotify, "devices", lambda: next(rodadas))
    monkeypatch.setattr(spotify, "_launch_app", lambda: abriu.append(True) or True)
    got = spotify.ensure_device(wait_s=10, sleep=lambda s: None, prefer_computer=True)
    assert got == "pc1" and abriu == [True]  # abriu o programa no PC e esperou ele aparecer


def test_pc_ja_aberto_nao_abre_de_novo(monkeypatch):
    monkeypatch.setattr(spotify, "devices", lambda: [PHONE, PC])
    monkeypatch.setattr(spotify, "_launch_app", lambda: (_ for _ in ()).throw(AssertionError("não devia abrir")))
    assert spotify.ensure_device(prefer_computer=True) == "pc1"


def test_pc_nao_aparece_usa_o_celular(monkeypatch):
    monkeypatch.setattr(spotify, "devices", lambda: [PHONE])
    monkeypatch.setattr(spotify, "_launch_app", lambda: True)
    assert spotify.ensure_device(wait_s=0.01, sleep=lambda s: None, prefer_computer=True) == "cel"


def test_sem_preferir_o_pc_continua_como_antes(monkeypatch):
    monkeypatch.setattr(spotify, "devices", lambda: [PHONE])
    assert spotify.ensure_device() == "cel"


# ------------------------------------------------------------------ a marca antiga não bloqueia mais
def test_marcas_de_ja_tocou_hoje_nao_bloqueiam(monkeypatch):
    # V9.5.7: nenhuma marca do dia bloqueia mais (toca em todo briefing que o senhor iniciar)
    monkeypatch.setattr(spotify, "connected", lambda: True)
    prefs.update(intro_song_morning_day=TODAY.isoformat(), intro_song_morning_ok_day=TODAY.isoformat())
    assert mm.wanted(TODAY)
