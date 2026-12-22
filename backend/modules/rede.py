"""V9.6.3: tem internet agora? Resposta rápida para o motor de conversa e para a voz.

Antes, sem internet, um pedido que dependia da IA esperava cada provedor falhar antes de o JARVIS dizer o motivo, e cada
fala tentava primeiro a voz da Microsoft. Agora uma conexão simples (sem mandar dado nenhum) responde em poucos
milissegundos, e o resultado vale por alguns segundos.
"""
from __future__ import annotations

import logging
import socket
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

log = logging.getLogger("jarvis.rede")

ALVOS = (("1.1.1.1", 443), ("8.8.8.8", 53), ("www.google.com", 443))
# V9.6.3: rede de empresa com proxy ou firewall fecha a porta desses três e deixa a IA passar. Antes de dizer "sem
# internet", tenta os endereços da própria IA e um pedido pelo proxy do Windows (só o endereço vai; nenhum dado).
ALVOS_IA = (("generativelanguage.googleapis.com", 443), ("api.groq.com", 443), ("api.openai.com", 443),
            ("api.anthropic.com", 443))
PELO_PROXY = "https://www.gstatic.com/generate_204"
IA_RECENTE_S = 120.0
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


def _pelo_proxy() -> bool:
    """Só quando há proxy configurado (Windows ou variável de ambiente). Qualquer resposta de um site prova a rede."""
    if not any(urllib.request.getproxies().get(k) for k in ("https", "http", "all")):
        return False
    try:
        with urllib.request.urlopen(PELO_PROXY, timeout=2.5):  # noqa: S310 - endereço fixo
            return True
    except urllib.error.HTTPError as exc:
        return exc.code not in (502, 503, 504)  # o próprio proxy dizendo que não alcança
    except Exception as exc:  # noqa: BLE001
        return "CERTIFICATE" in str(exc).upper()  # firewall que troca o certificado: a rede existe


def _outro_caminho() -> bool:
    """A IA funciona por outro caminho? (respondeu há pouco, aceita conexão direta, ou há saída pelo proxy)"""
    from modules import servicos

    ia = servicos.ultimo("ia", IA_RECENTE_S)
    with ThreadPoolExecutor(max_workers=len(ALVOS_IA) + 1, thread_name_prefix="rede") as ex:
        proxy = ex.submit(_pelo_proxy)
        diretos = [ex.submit(_conecta, h, p) for h, p in ALVOS_IA]
        if any(f.result() for f in diretos) or proxy.result():
            return True
    return bool(ia and ia["funcionou"] and ia["ha_s"] < VALE_S)


def sem_internet() -> bool:
    """Confere a conexão (bloqueia até uns 6 s no pior caso: chame com asyncio.to_thread)."""
    agora = time.monotonic()
    if _cache["em"] and agora - _cache["em"] < VALE_S:
        return _cache["fora"]
    fora = not any(_conecta(h, p) for h, p in ALVOS) and not _outro_caminho()
    if fora != _cache["fora"]:
        log.info("Internet: %s", "sem conexão" if fora else "voltou")
    _cache.update(em=time.monotonic(), fora=fora)
    return fora


def fora_recente() -> bool:
    """A última conferência, sem tocar a rede: vale só enquanto é recente (a voz não espera por isto)."""
    return bool(_cache["fora"] and _cache["em"] and time.monotonic() - _cache["em"] < VALE_S * 3)
