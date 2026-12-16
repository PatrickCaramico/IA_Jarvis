"""V8.0: JARVIS.exe (ilha no topo) e as rotas de download e da ilha."""
import importlib.util
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from core import runtime
from modules import access

ROOT = Path(__file__).resolve().parents[2]


def _desktop():
    spec = importlib.util.spec_from_file_location("jarvis_desktop", ROOT / "desktop" / "jarvis_desktop.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jarvis_desktop"] = mod
    spec.loader.exec_module(mod)
    return mod


def _client():
    import main

    access.reset_for_tests(access.UNLOCKED)
    return TestClient(main.app)


def test_island_geometry_and_hotkeys():
    d = _desktop()
    x, y, w, h = d.island_position(1920, "media")
    assert (w, h) == d.ISLAND_SIZES["media"] and x == (1920 - w) // 2 and y < 20
    assert d.island_position(1920, "xyz")[2:] == d.ISLAND_SIZES["media"]
    # V8.1.2: ao clicar a ilha vira cartão, continua centralizada e o recorte arredonda os cantos
    cx, _, cw, ch = d.island_position(1920, "media", "cartao")
    assert cw > w and ch >= 200 and cx + cw // 2 in (960, 959)
    assert d.island_radius("mini", h) == h and d.island_radius("cartao", ch) < ch
    d.shape_window(None, 10)  # sem janela (ou fora do Windows) não quebra
    assert d.hotkey_spec("PageDown") == (d.MOD_NOREPEAT, 0x22)
    assert d.hotkey_spec("Ctrl+Space") == (d.MOD_NOREPEAT | d.MOD_CONTROL, 0x20)
    assert "JarvisDesktop/" in d.USER_AGENT


def test_desktop_client_does_not_silence_pc_ear():
    dev = runtime.describe_device("127.0.0.1", "Mozilla/5.0 Edg/130 JarvisDesktop/8.0.0", True)
    assert dev["kind"] == "desktop"
    assert runtime.describe_device("127.0.0.1", "Mozilla/5.0 Chrome/130", True)["kind"] == "pc"


def test_island_state_and_routes(tmp_path, monkeypatch):
    runtime.note_island({"type": "state", "state": "speaking"})
    runtime.note_island({"type": "response", "text": "  Claro,\n senhor.  "})
    c = _client()
    il = c.get("/api/desk/island").json()
    assert il["estado"] == "speaking" and il["resposta"] == "Claro, senhor." and il["hora"]
    from routes import desktop

    monkeypatch.setattr(desktop, "MARK", tmp_path / "app.json")
    monkeypatch.setattr(desktop, "OLD_EXE", tmp_path / "JARVIS.exe")
    info = c.get("/api/desktop/info").json()
    assert info["instalado"] is False and info["local"] is True and "Gerar-App-Windows.bat" in info["como_instalar"]
    assert c.get("/api/desktop/app").status_code == 410  # V8.1.1: sem exe para baixar (antivírus)
    assert c.post("/api/desktop/open").status_code == 404
    (tmp_path / "app.json").write_text('\ufeff{"versao": "8.1.1", "instalado_em": "15/11/2026 20:00", "atalho": ""}', encoding="utf-8")
    info = c.get("/api/desktop/info").json()
    assert info["instalado"] is True and info["versao"] == "8.1.1"


def test_installer_has_no_pyinstaller_exe():
    """V8.1.1: o McAfee acusava o exe "onefile" do PyInstaller; o instalador agora só cria o atalho com o pythonw.exe."""
    ps = (ROOT / "scripts" / "desktop" / "build_exe.ps1").read_text(encoding="utf-8-sig")
    assert "PyInstaller" not in ps.split("\n", 6)[-1].split("$ErrorActionPreference", 1)[-1]
    assert "pythonw.exe" in ps and "CreateShortcut" in ps and "app.json" in ps
    src = (ROOT / "desktop" / "jarvis_desktop.py").read_text(encoding="utf-8")
    assert "CREATE_NO_WINDOW" not in src


def test_island_click_fallback_and_hidden_main(monkeypatch):
    """V8.1.3: o toque na ilha é convertido para a página; o X da janela só esconde (a ilha continua)."""
    d = _desktop()
    # V9.6.2: o Windows é falso aqui. Antes o FindWindowW de verdade achava a ilha do app aberta no PC do usuário e o
    # "sem ilha devolve 0" falhava só na máquina dele (no CI não há ilha).
    class _NoWindows:
        def FindWindowW(self, cls, title):  # noqa: N802 - nome da API do Windows
            return 0

    monkeypatch.setattr(d, "_user32", lambda: _NoWindows())
    assert d.island_hit((1000, 20), (770, 6, 1150, 98), 2.0) == (115, 7)
    assert d.island_hit((10, 20), (770, 6, 1150, 98), 2.0) is None

    class W:
        hidden = destroyed = False

        def hide(self):
            self.hidden = True

        def destroy(self):
            self.destroyed = True

    b = d.Bridge()
    b._main, b._island = W(), W()
    assert b.on_main_closing() is False  # cancela o fechamento e esconde
    import time as _t

    _t.sleep(0.05)
    assert b._main.hidden is True
    b.quit()
    assert b._quitting and b._main.destroyed and b._island.destroyed
    assert b.on_main_closing() is True
    src = (ROOT / "desktop" / "jarvis_desktop.py").read_text(encoding="utf-8")
    assert "hidden=island_on" in src and "min_size=(120, 30)" in src
    # V8.1.4: a ilha é achada pelo título (Win32); fora do Windows não quebra
    assert d.island_hwnd(None) == 0 and d.shape_window(None, 10) is False
    assert "FindWindowW" in src and "dois cliques na ilha" in src


def test_bridge_exposes_only_methods():
    """V8.1.6: o pywebview publica (recursivamente) tudo o que é público no js_api. Se o Bridge guardar as
    janelas em atributos públicos, ele varre os objetos .NET, trava e a página fica sem as funções."""
    import inspect

    d = _desktop()
    b = d.Bridge()
    b._main = b._island = object()
    public = {n: getattr(b, n) for n in dir(b) if not n.startswith("_")}
    assert public and all(inspect.ismethod(v) for v in public.values()), [n for n, v in public.items() if not inspect.ismethod(v)]
    assert {"show_main", "island_mode", "talk", "quit", "log"} <= set(public)


def test_island_panel_v830():
    """V8.3.0 (ideia 9): os menus abrem na própria ilha: painel de tamanho fixo, centralizado, que cresce para baixo."""
    d = _desktop()
    for size in d.ISLAND_SIZES:
        x, y, w, h = d.island_position(1920, size, "painel")
        assert (w, h) == (max(d.ISLAND_SIZES[size][0], d.ISLAND_PANEL[0]), d.ISLAND_PANEL[1])
        assert x == (1920 - w) // 2 and y < 20
    assert d.island_radius("painel", 560) < 560
    b = d.Bridge()
    assert inspect_public(b) >= {"copy_text", "island_mode"}
    b.island_mode("painel")  # sem janela não quebra
    assert d.focus_window(0) is False
    if __import__("sys").platform != "win32":
        assert d.copy_to_clipboard("oi") is False and b.copy_text("oi") is False
    src = (Path(d.__file__)).read_text(encoding="utf-8")
    # com os menus abertos, cliques rápidos não abrem o JARVIS e clicar fora fecha
    assert 'last_mode != "painel" and now - last_click' in src and 'last_click, last_mode = now, press["mode"]' in src
    assert "keybd_event" not in src and "AttachThreadInput" in src  # V8.3.2: foco sem apertar o Alt de mentira
    assert "__jarvisIslandOutside" in src


def inspect_public(b) -> set:
    return {n for n in dir(b) if not n.startswith("_")}



def test_island_drag_and_position_v841():
    """V8.4.1: arrastar a ilha para os lados (lembra onde ficou) e o app inteiro no painel, como no vídeo."""
    from modules import desk

    d = _desktop()
    x, _, w, _ = d.island_position(1920, "media", "mini", 0.5)
    assert x == (1920 - w) // 2 or abs(x - (1920 - w) / 2) <= 1
    x0, _, w0, _ = d.island_position(1920, "media", "mini", 0.0)
    assert x0 == 0  # encostada na esquerda, sem sair da tela
    x1, _, w1, _ = d.island_position(1920, "media", "painel", 1.0)
    assert x1 + w1 == 1920 and w1 >= 900  # painel largo, sem passar da direita
    _, _, wsmall, _ = d.island_position(800, "media", "painel", 0.5)
    assert wsmall <= 800
    assert d.drag_x(100, 500, 650, 380, 1920) == 250
    assert d.drag_x(100, 500, -400, 380, 1920) == 0 and d.drag_x(100, 500, 9000, 380, 1920) == 1920 - 380
    assert d.center_fraction(770, 380, 1920) == 0.5 and d.center_fraction(0, 0, 0) == 0.5
    b = d.Bridge()
    assert "island_center" in {n for n in dir(b) if not n.startswith("_")}
    cfg = desk.update_config({"ilha": {"posicao": 0.2}})
    assert cfg["ilha"]["posicao"] == 0.2
    assert desk.update_config({"ilha": {"posicao": 7}})["ilha"]["posicao"] == 1.0
    assert desk.update_config({"ilha": {"posicao": "x"}})["ilha"]["posicao"] == 1.0
    src = Path(d.__file__).read_text(encoding="utf-8")
    assert "DRAG_PX" in src and "SetWindowPos" in src and "__jarvisIslandDragged" in src
