"""V9.6.3: tem internet agora? Resposta rápida para o motor de conversa e para a voz.

Antes, sem internet, um pedido que dependia da IA esperava cada provedor falhar antes de o JARVIS dizer o motivo, e cada
fala tentava primeiro a voz da Microsoft. Agora uma conexão simples (sem mandar dado nenhum) responde em poucos
milissegundos, e o resultado vale por alguns segundos.
"""
from __future__ import annotations

import logging
import socket
import time

log = logging.getLogger("jarvis.rede")

ALVOS = (("1.1.1.1", 443), ("8.8.8.8", 53), ("www.google.com", 443))
PRAZO_S = 1.2
VALE_S = 10.0
_cache: dict = {"em": 0.0, "fora": False}

RECUSA = ("Estou sem internet, senhor, e isso depende dela. Continuo com timer, volume, música do PC, HUD, foco e "
          "lembretes.")


def _conecta(host: str, porta: int) -> bool:
    try:
        with socket.create_connection((host, porta), timeout=PRAZO_S):
            return True
    except OSError:
        return False


def sem_internet() -> bool:
    """Confere a conexão (bloqueia até uns 3 s no pior caso: chame com asyncio.to_thread)."""
    agora = time.monotonic()
    if _cache["em"] and agora - _cache["em"] < VALE_S:
        return _cache["fora"]
    fora = not any(_conecta(h, p) for h, p in ALVOS)
    if fora != _cache["fora"]:
        log.info("Internet: %s", "sem conexão" if fora else "voltou")
    _cache.update(em=time.monotonic(), fora=fora)
    return fora


def fora_recente() -> bool:
    """A última conferência, sem tocar a rede: vale só enquanto é recente (a voz não espera por isto)."""
    return bool(_cache["fora"] and _cache["em"] and time.monotonic() - _cache["em"] < VALE_S * 3)
