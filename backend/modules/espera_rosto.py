"""V9.6.3: quando a central pode ligar a câmera para reconhecer o rosto e abrir.

Antes, abrir a página bastava, e uma falha não mudava nada: a próxima palma, voz ou recarga tentava de novo na hora.
- Tentativa automática (a página abriu): só com alguém mexendo no teclado ou no mouse.
- Depois de cada falha, a próxima tentativa que não seja um clique espera mais: 20 s, 40 s, 80 s... até 15 min.
O clique no botão, a tecla de acesso e o PIN valem sempre. O limiar do rosto não muda aqui.
"""
from __future__ import annotations

import logging
import time
from typing import Optional

log = logging.getLogger("jarvis.espera_rosto")

MEXEU_S = 60
PRIMEIRA_S = 20
MAXIMA_S = 15 * 60
_st = {"falhas": 0, "ate": 0.0}


def reset() -> None:
    _st.update(falhas=0, ate=0.0)


def falhou(agora: Optional[float] = None) -> float:
    """Conta a falha e devolve quantos segundos esperar."""
    agora = time.monotonic() if agora is None else agora
    espera = min(MAXIMA_S, PRIMEIRA_S * 2 ** min(_st["falhas"], 10))
    _st.update(falhas=_st["falhas"] + 1, ate=agora + espera)
    return espera


def restante(agora: Optional[float] = None) -> float:
    return max(0.0, _st["ate"] - (time.monotonic() if agora is None else agora))


def alguem_mexendo() -> bool:
    """Mexeram no teclado ou no mouse há pouco? Sem conseguir ler, a resposta é sim: o vigia não pode ficar cego."""
    try:
        from skills.tempo_de_tela import idle_seconds

        return idle_seconds() <= MEXEU_S
    except Exception:  # noqa: BLE001
        log.exception("Não consegui ver se há alguém mexendo no PC")
        return True


def recusa(trigger: str) -> Optional[str]:
    """None = pode ligar a câmera. Senão, a frase para a tela ("" = nada a dizer)."""
    if trigger not in {"auto", "clap", "wake"}:
        return None
    if trigger == "auto" and not alguem_mexendo():
        return ""
    if restante():
        return "Não reconheci há pouco e estou esperando para tentar de novo. Use o botão ou o PIN."
    return None
