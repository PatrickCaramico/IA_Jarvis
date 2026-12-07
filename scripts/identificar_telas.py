"""V9.6.2: "identificar" da tela do JARVIS — mostra o número grande em cada monitor por alguns segundos.

Chamado pela skill tela_jarvis (backend/skills/tela_jarvis/tela.py) com um JSON no primeiro argumento:
{"segundos": 4, "escolhido": 2, "monitores": [{"n": 1, "x": 0, "y": 0, "w": 1920, "h": 1040, "principal": true}, ...]}
Roda num processo à parte (pythonw, sem console) para não prender o backend; fecha sozinho.
"""
from __future__ import annotations

import json
import sys


def parse_args(argv: list[str]) -> dict:
    try:
        data = json.loads(argv[1]) if len(argv) > 1 else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    mons = [m for m in data.get("monitores") or [] if isinstance(m, dict)
            and all(isinstance(m.get(k), int) for k in ("n", "x", "y", "w", "h"))][:8]
    secs = data.get("segundos", 4)
    secs = min(max(int(secs) if isinstance(secs, (int, float)) else 4, 1), 15)
    chosen = data.get("escolhido") if isinstance(data.get("escolhido"), int) else 0
    return {"segundos": secs, "escolhido": chosen, "monitores": mons}


def label(mon: dict, chosen: int) -> str:
    tags = []
    if mon.get("principal"):
        tags.append("principal")
    if mon["n"] == chosen:
        tags.append("tela do JARVIS")
    return " · ".join(tags)


def main(argv: list[str]) -> int:
    cfg = parse_args(argv)
    if not cfg["monitores"]:
        return 1
    try:  # coordenadas reais em monitores com escalas diferentes
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    for mon in cfg["monitores"]:
        size = max(160, min(mon["w"], mon["h"]) // 4)
        win = tk.Toplevel(root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="#04101c")
        box_w, box_h = int(size * 1.6), int(size * 1.5)
        x = mon["x"] + (mon["w"] - box_w) // 2
        y = mon["y"] + (mon["h"] - box_h) // 2
        win.geometry(f"{box_w}x{box_h}+{x}+{y}")
        on = mon["n"] == cfg["escolhido"]
        color = "#5fe0ff" if on else "#cfefff"
        frame = tk.Frame(win, bg="#04101c", highlightthickness=4, highlightbackground=color)
        frame.pack(fill="both", expand=True)
        tk.Label(frame, text=str(mon["n"]), fg=color, bg="#04101c", font=("Segoe UI", size // 2, "bold")).pack(expand=True)
        tk.Label(frame, text=label(mon, cfg["escolhido"]), fg="#7fbfd6", bg="#04101c",
                 font=("Segoe UI", max(12, size // 12))).pack(pady=(0, size // 10))
    root.after(cfg["segundos"] * 1000, root.destroy)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
