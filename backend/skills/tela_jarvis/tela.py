"""V9.6.2: qual monitor é a tela do JARVIS e como a janela do navegador dele fica nela.

Escolha (data/tela_jarvis.json, "monitor"): 0 = automático (o primeiro monitor que não é o principal); 1, 2...
= aquele monitor. Sem segundo monitor, o navegador fica numa janela à parte, na metade direita do mesmo monitor.
As partes puras (`pick_monitor`, `side_monitor`, `separate_rect`, `describe`) são testadas em qualquer sistema;
`place` e `identify` mexem no Windows (bloqueantes: as skills chamam por thread).
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

from skills.workspace import desktop as _desktop
from skills.workspace.layouts import Monitor, Rect

log = logging.getLogger("jarvis.skills.tela_jarvis")

AUTO = 0
_IDENTIFY_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "identificar_telas.py"
IDENTIFY_SECONDS = 4


def get_desktop():
    return _desktop.get_desktop()


# ------------------------------------------------------------------ partes puras
def pick_monitor(monitors: list[Monitor], chosen: int) -> tuple[Optional[Monitor], bool]:
    """(monitor da tela do JARVIS, é um monitor só dele?). Sem monitores: (None, False)."""
    if not monitors:
        return None, False
    ordered = sorted(monitors, key=lambda m: m.index)
    if len(ordered) == 1:
        return ordered[0], False
    hit = next((m for m in ordered if m.index == chosen), None) if chosen else None
    if hit is None:  # automático (ou o monitor escolhido foi desligado): o primeiro que não é o principal
        hit = next((m for m in ordered if not m.primary), ordered[-1])
    return hit, True


def side_monitor(monitors: list[Monitor], side: str) -> Optional[Monitor]:
    """"a tela da direita" / "da esquerda" / "a outra" / "a principal" -> o monitor."""
    if not monitors:
        return None
    ordered = sorted(monitors, key=lambda m: (m.left, m.top))
    if side == "direita":
        return ordered[-1]
    if side == "esquerda":
        return ordered[0]
    if side == "principal":
        return next((m for m in monitors if m.primary), ordered[0])
    if side == "outra":
        return next((m for m in sorted(monitors, key=lambda m: m.index) if not m.primary), None)
    return None


def separate_rect(mon: Monitor) -> Rect:
    """Janela à parte no mesmo monitor: a metade direita (um pouco menos), sem cobrir a central inteira."""
    w = int(mon.width * 0.46)
    return (mon.right - w - 8, mon.top + 8, w, mon.height - 16)


def position_word(mon: Monitor, monitors: list[Monitor]) -> str:
    if len(monitors) < 2:
        return ""
    ordered = sorted(monitors, key=lambda m: (m.left, m.top))
    if mon is ordered[-1] or mon.left == ordered[-1].left:
        return "direita"
    if mon is ordered[0] or mon.left == ordered[0].left:
        return "esquerda"
    return "meio"


def describe(monitors: list[Monitor], chosen: int) -> list[dict]:
    """A lista para as Configurações: número, tamanho, se é o principal, o lado e se é a tela do JARVIS."""
    target, _own = pick_monitor(monitors, chosen)
    return [{"numero": m.index, "largura": m.width, "altura": m.height, "principal": m.primary,
             "lado": position_word(m, monitors), "esquerda": m.left, "topo": m.top,
             "escolhido": target is not None and m.index == target.index}
            for m in sorted(monitors, key=lambda m: m.index)]


def spoken_monitor(mon: Monitor, monitors: list[Monitor]) -> str:
    side = position_word(mon, monitors)
    base = f"o monitor {mon.index}"
    return base + (f", da {side}" if side in ("direita", "esquerda") else "") + (" (o principal)" if mon.primary else "")


# ------------------------------------------------------------------ Windows
def monitors() -> list[Monitor]:
    dk = get_desktop()
    return dk.monitors() if dk else []


def place(pids: set[int], chosen: int) -> str:
    """Leva a janela do navegador do JARVIS para a tela dele (maximizada) ou para a janela à parte.

    Devolve "monitor" | "janela" | "" (não achou a janela / fora do Windows: o navegador abre onde o Windows quiser)."""
    dk = get_desktop()
    if dk is None or not pids:
        return ""
    wins = [w for w in dk.windows() if (w.extra or {}).get("pid") in pids and not w.minimized] or \
           [w for w in dk.windows() if (w.extra or {}).get("pid") in pids]
    if not wins:
        return ""
    win = wins[0]
    mon, own = pick_monitor(dk.monitors(), chosen)
    if mon is None:
        return ""
    if own:
        dk.move(win.hwnd, (mon.left, mon.top, mon.width, mon.height))
        dk.maximize(win.hwnd)
        return "monitor"
    dk.move(win.hwnd, separate_rect(mon))
    return "janela"


def _pythonw() -> str:
    exe = Path(sys.executable)
    windowless = exe.with_name("pythonw.exe")
    return str(windowless if windowless.exists() else exe)


def identify(mons: list[Monitor], chosen: Optional[int]) -> None:
    """Mostra o número grande em cada monitor por alguns segundos (scripts/identificar_telas.py, sem janela de console)."""
    payload = json.dumps({"segundos": IDENTIFY_SECONDS, "escolhido": chosen or 0,
                          "monitores": [{"n": m.index, "x": m.left, "y": m.top, "w": m.width, "h": m.height,
                                         "principal": m.primary} for m in mons]})
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    subprocess.Popen([_pythonw(), str(_IDENTIFY_SCRIPT), payload], close_fds=True, creationflags=flags)  # noqa: S603
