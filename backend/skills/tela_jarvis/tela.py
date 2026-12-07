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


IDLE_S = 8.0  # sem tecla nem mouse há mais que isso: a tela está livre, mesmo com o mouse parado nela


def _inside(mon: Monitor, x: int, y: int) -> bool:
    return mon.left <= x < mon.right and mon.top <= y < mon.bottom + 60  # +60: a barra de tarefas fica fora da área útil


def user_on_screen(mon: Optional[Monitor], own: bool, cursor: Optional[tuple[int, int]], fg_monitor: Optional[int],
                   idle_s: float, idle_limit: float = IDLE_S) -> bool:
    """O senhor está mexendo na tela do JARVIS? (regra pura, testada)

    Só conta quem mexeu há pouco (tecla ou mouse nos últimos segundos). Com um monitor só para o JARVIS, conta o mouse
    nele ou a janela da frente nele; com um monitor só no PC (janela à parte), qualquer uso recente conta."""
    if mon is None or idle_s >= idle_limit:
        return False
    if not own:
        return True
    if cursor is not None and _inside(mon, *cursor):
        return True
    return fg_monitor == mon.index


def where_phrase(monitors_now: list[Monitor], chosen: int) -> str:
    """Para o aviso de início: "a tela da direita", "o monitor 3", "uma janela à parte"."""
    mon, own = pick_monitor(monitors_now, chosen)
    if mon is None or not own:
        return "uma janela à parte"
    side = position_word(mon, monitors_now)
    return f"a tela da {side}" if side in ("direita", "esquerda") else f"o monitor {mon.index}"


# ------------------------------------------------------------------ Windows
def screen_busy(chosen: int) -> bool:
    """Lê o PC agora: o senhor está usando o monitor do JARVIS? Na dúvida (fora do Windows, erro), diz que não."""
    dk = get_desktop()
    if dk is None:
        return False
    try:
        mon, own = pick_monitor(dk.monitors(), chosen)
        fg = dk.foreground()
        fg_mon = next((w.monitor for w in dk.windows() if w.hwnd == fg), None) if fg else None
        return user_on_screen(mon, own, dk.cursor(), fg_mon, dk.idle_seconds())
    except Exception:  # noqa: BLE001 - leitura do Windows falhou: segue como tela livre, com log
        log.exception("Tela do JARVIS: não consegui ver se o senhor está usando o monitor")
        return False


def foreground() -> Optional[int]:
    dk = get_desktop()
    return dk.foreground() if dk else None


def hide(pids: set[int]) -> None:
    """Minimiza a janela do navegador do JARVIS sem ativá-la (pesquisa em segundo plano)."""
    dk = get_desktop()
    if dk is None or not pids:
        return
    for w in dk.windows():
        if (w.extra or {}).get("pid") in pids and not w.minimized:
            dk.minimize(w.hwnd)


def give_focus_back(previous: Optional[int]) -> None:
    """Se a janela do senhor perdeu o foco para o navegador que acabou de abrir, devolve."""
    dk = get_desktop()
    if dk is None or not previous:
        return
    if dk.foreground() != previous:
        dk.focus(previous)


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
        dk.raise_no_focus(win.hwnd)  # V9.6.2: por cima do que estiver nesse monitor, sem tirar o foco do senhor
        return "monitor"
    dk.move(win.hwnd, separate_rect(mon))
    dk.raise_no_focus(win.hwnd)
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
