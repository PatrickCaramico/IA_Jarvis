"""V9.6.2: o ⏻ SAIR do app fecha tudo (também o Pac-Man escondido) e o processo termina de verdade.

Antes, a janelinha escondida do Pac-Man ficava aberta: o app seguia vivo sem janela nenhuma, segurando a trava de
instância única, e dois cliques no atalho caíam em "o app já estava aberto" sem mostrar nada."""
import importlib.util
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _desktop():
    spec = importlib.util.spec_from_file_location("jarvis_desktop_sair", ROOT / "desktop" / "jarvis_desktop.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["jarvis_desktop_sair"] = mod
    spec.loader.exec_module(mod)
    return mod


class W:
    destroyed = False

    def destroy(self):
        self.destroyed = True


class Preso(W):
    def destroy(self):
        raise RuntimeError("janela presa")


def test_sair_fecha_o_pacman_tambem():
    d = _desktop()
    b = d.Bridge()
    b._main, b._island, b._chaser = W(), W(), W()
    b.quit()
    assert b._quitting
    assert b._main.destroyed and b._island.destroyed and b._chaser.destroyed


def test_sair_encerra_o_processo_se_nao_terminar(monkeypatch):
    d = _desktop()
    chamado = threading.Event()
    monkeypatch.setattr(d, "force_exit", chamado.set)
    monkeypatch.setattr(d, "QUIT_GRACE_S", 0.01)
    b = d.Bridge()
    b._main, b._island, b._chaser = W(), Preso(), W()  # uma janela que não fecha não impede o resto
    b._live = True
    b.quit()
    assert b._main.destroyed and b._chaser.destroyed
    assert chamado.wait(2), "a rede de segurança tem que encerrar o processo"


def test_nos_testes_sair_nao_encerra_nada(monkeypatch):
    d = _desktop()
    chamado = threading.Event()
    monkeypatch.setattr(d, "force_exit", chamado.set)
    monkeypatch.setattr(d, "QUIT_GRACE_S", 0.01)
    b = d.Bridge()  # _live = False: sem o laço do pywebview
    b.quit()
    assert not chamado.wait(0.2)


def test_segunda_copia_procura_tambem_a_ilha_e_avisa_no_log():
    src = (ROOT / "desktop" / "jarvis_desktop.py").read_text(encoding="utf-8")
    assert 'FindWindowW(None, ISLAND_TITLE)' in src
    assert "o app aberto não tem janela para mostrar" in src
    assert "bridge._live = True" in src
