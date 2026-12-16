"""V9.6.2: desligar o JARVIS inteiro pelo botão ⏻ DESLIGAR (GERENCIAR do bloqueio e CONTROLES da central).

O app da ilha já desliga tudo pelo ⏻ dele (desktop/jarvis_desktop.py: shutdown_all). No navegador não há app: a
página pede a este módulo, que roda o Parar-JARVIS.bat (guardião primeiro, para não religar; backend; servidor da
central; ouvido offline). Só o próprio PC pode pedir (a rota confere)."""
from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

log = logging.getLogger("jarvis.desligar")

ROOT = Path(__file__).resolve().parents[2]
STOP_BAT = ROOT / "Parar-JARVIS.bat"
DELAY_S = 1.5  # dá tempo da resposta chegar à página (e do "Desligando, senhor") antes do .bat encerrar o backend


def stop_all() -> bool:
    """Roda o Parar-JARVIS.bat em segundo plano, solto do backend (que ele mesmo encerra). True se rodou."""
    if os.name != "nt" or not STOP_BAT.exists():
        log.error("Desligar tudo só existe no Windows, com o Parar-JARVIS.bat (%s).", STOP_BAT)
        return False
    # mesmo jeito do self_update.restart: console escondido e grupo próprio (o .bat sobrevive ao fim do backend)
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(  # noqa: S603 - comando fixo, sem nada vindo do pedido
        ["cmd.exe", "/c", str(STOP_BAT)],
        cwd=str(ROOT),
        creationflags=flags,
        close_fds=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    log.info("Desligando o JARVIS inteiro pelo Parar-JARVIS.bat (botão ⏻ DESLIGAR).")
    return True
