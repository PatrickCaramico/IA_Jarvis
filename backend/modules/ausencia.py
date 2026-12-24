"""V9.6.3: o tempo em que o JARVIS não estava rodando, e o que já foi contado na volta.

Sem isso, "o que você fez enquanto a máquina estava desligada?" ia para a IA, que podia inventar, e o resumo da volta não
sabia que o PC tinha ficado desligado. O serviço de presença (skills/o_que_perdi.py) chama `bater()` a cada volta do
laço; ao subir, a distância entre a última batida e agora é o tempo parado. O PC suspenso aparece do mesmo jeito: uma
volta que devia levar 15 s levou horas. Grava só horários e uma impressão do que já foi contado, nunca o texto.
"""
from __future__ import annotations

import hashlib
import logging
import threading
import time
from typing import Any, Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.ausencia")

_PATH = settings.DATA_DIR / "ausencia.json"
_lock = threading.RLock()
GRAVA_S = 60  # a batida vai para o disco no máximo uma vez por minuto
PARADO_S = 5 * 60  # menos que isso é uma religada comum (atualização), não uma ausência
GUARDA_DIAS = 7
_mem: dict[str, float] = {"batida": 0.0, "gravada": 0.0}


def _load() -> dict[str, Any]:
    try:
        d = safe_io.read_json(_PATH)
    except FileNotFoundError:
        d = {}
    except (OSError, ValueError):
        log.exception("Ausência: não consegui ler o arquivo")
        d = {}
    d = d if isinstance(d, dict) else {}
    return {"batida": float(d.get("batida") or 0), "parado": d.get("parado"), "contados": d.get("contados") or {}}


def bater(agora: Optional[float] = None, boot: Optional[float] = None) -> Optional[dict]:
    """Diz que o JARVIS está vivo. Devolve o período parado ({"inicio", "fim", "motivo"}) quando acabou de sair de um."""
    agora = agora or time.time()
    with _lock:
        ultima, subiu = _mem["batida"], not _mem["batida"]
        if subiu:
            ultima = _load()["batida"]
        _mem["batida"] = agora
        achado = None
        if ultima and agora - ultima >= PARADO_S:
            if subiu:
                from modules import ligar_desligar

                boot = boot if boot is not None else ligar_desligar.boot_time()
                motivo = "pc" if boot and boot > ultima else "jarvis"
            else:
                motivo = "suspenso"
            achado = {"inicio": ultima, "fim": agora, "motivo": motivo}
        if achado or abs(agora - _mem["gravada"]) >= GRAVA_S:  # abs: o relógio pode voltar
            _mem["gravada"] = agora
            d = _load()
            safe_io.write_json(_PATH, {**d, "batida": agora, **({"parado": achado} if achado else {})})
    if achado:
        log.info("Ausência: fiquei parado %.0f min (%s)", (agora - ultima) / 60, achado["motivo"])
    return achado


def ultimo_parado() -> Optional[dict]:
    """O último período em que ele não rodou, se terminou nas últimas 24 horas."""
    p = _load()["parado"]
    return p if isinstance(p, dict) and time.time() - float(p.get("fim") or 0) < 86400 else None


# ------------------------------------------------------------------ o que já foi contado
def _marca(texto: str) -> str:
    return hashlib.sha1(" ".join(str(texto).lower().split()).encode("utf-8")).hexdigest()[:16]


def novos(textos: list[str]) -> list[str]:
    """Só o que ainda não foi contado numa volta. O texto que mudou (a conta venceu, o horário trocou) conta como novo."""
    contados = _load()["contados"]
    return [t for t in textos if _marca(t) not in contados]


def contar(textos: list[str], agora: Optional[float] = None) -> None:
    agora = agora or time.time()
    with _lock:
        d = _load()
        vivos = {k: v for k, v in d["contados"].items() if agora - float(v) < GUARDA_DIAS * 86400}
        safe_io.write_json(_PATH, {**d, "contados": {**vivos, **{_marca(t): agora for t in textos}}})


def reset_for_tests() -> None:
    _mem.update(batida=0.0, gravada=0.0)
