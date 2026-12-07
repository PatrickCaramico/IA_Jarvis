"""V9.6.2: a ilha do app Windows tinha uma borda branca em volta da pílula. O recorte (SetWindowRgn) não combina com o
WebView2 (que desenha por outra camada) e o Windows pintava de branco a parte cortada. No Windows 11 a ilha passa a usar
os cantos arredondados do próprio Windows (DWM), sem a borda fina; no Windows 10 o recorte continua."""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _desktop():
    spec = importlib.util.spec_from_file_location("jarvis_desktop", ROOT / "desktop" / "jarvis_desktop.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jarvis_desktop"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_windows_11_usa_os_cantos_do_dwm_e_o_10_o_recorte():
    jd = _desktop()
    assert jd.use_dwm_corners(22000) is True
    assert jd.use_dwm_corners(26300) is True  # o PC do usuário
    assert jd.use_dwm_corners(19045) is False  # Windows 10: segue com o recorte
    assert jd.use_dwm_corners(0) is False  # sem saber a build: o jeito antigo


def test_no_windows_11_nao_recorta(monkeypatch):
    jd = _desktop()
    monkeypatch.setattr(jd.sys, "platform", "win32")
    monkeypatch.setattr(jd, "island_hwnd", lambda window=None: 1234)
    monkeypatch.setattr(jd, "use_dwm_corners", lambda build=None: True)
    chamado = []
    monkeypatch.setattr(jd, "round_corners", lambda hwnd: chamado.append(hwnd) or True)
    monkeypatch.setattr(jd, "_user32", lambda: (_ for _ in ()).throw(AssertionError("não pode recortar no Windows 11")))
    assert jd.shape_window(object(), 9999) is True
    assert chamado == [1234]


def test_sem_janela_ou_fora_do_windows_nao_quebra(monkeypatch):
    jd = _desktop()
    monkeypatch.setattr(jd.sys, "platform", "linux")
    assert jd.shape_window(object(), 60) is False
    assert jd.shape_window(None, 60) is False
    assert jd.windows_build() == 0


def test_cantos_que_falham_nao_derrubam_a_ilha(monkeypatch):
    jd = _desktop()

    class SemDwm:
        def __getattr__(self, name):
            raise OSError("sem dwmapi")

    import ctypes

    monkeypatch.setattr(ctypes, "WinDLL", lambda name, **kw: SemDwm(), raising=False)
    assert jd.round_corners(1234) is False
