"""V9.6.5: ajuda para conectar o aplicativo do celular. Só fatos medidos agora: o que não dá para saber vem como None.

O caminho é o que já existe (routes/mobile.py, device_access.py): QR da central liberada, o app abre e o PC aprova.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any, Callable, Optional

log = logging.getLogger("jarvis.conectar_celular")


def _nums(v: str) -> tuple[int, ...]:
    partes = [int("".join(c for c in p if c.isdigit()) or 0) for p in str(v or "").lstrip("vV").replace("-", ".").split(".")[:3]]
    return tuple(partes + [0] * (3 - len(partes)))


def _ha(iso: Optional[str]) -> Optional[int]:
    """Segundos desde então. None = não dá para saber (vazio, ilegível ou no futuro: relógio mudado não vira "agora")."""
    try:
        quando = datetime.fromisoformat(str(iso))
    except ValueError:
        return None
    segundos = int((datetime.now(quando.tzinfo) - quando).total_seconds())
    return None if segundos < -60 else max(0, segundos)


def _medir(nome: str, medida: Callable[[], Any]) -> Any:
    """Uma medida que falha vira None ("não consegui conferir") e não derruba as outras."""
    try:
        return medida()
    except Exception:  # noqa: BLE001
        log.exception("Ajuda do celular: não consegui medir %s", nome)
        return None


def situacao(remoto: bool = False) -> dict[str, Any]:
    """remoto=True: quem pergunta é outro aparelho. Decisão (V9.6.5): os nomes e o último uso dos aparelhos só saem neste PC;
    para fora, "celulares" vem None."""
    from config import settings
    from modules import cloud_sync, device_access
    from routes import mobile
    from routes.system import local_ip, tailscale_ip
    from version import VERSION

    no_pc = _medir("o aplicativo guardado", lambda: mobile.apk_version() if mobile.apk_available() else "")
    agora = time.time()

    def celulares() -> list[dict]:
        return [{"id": d["id"], "nome": d["name"], "ha_s": _ha(d.get("last_seen")),
                 "app": d["app"],  # a versão que ESTE aparelho informou; "" = abriu pelo navegador ou ainda não disse
                 "atualizar": _nums(no_pc) > _nums(d["app"]) if no_pc and d["app"] else None,
                 "pediu_s": max(0, int(agora - d["pedido_ts"])) if d["pedido_ts"] else None}
                for d in device_access.celulares()[:4]]

    return {
        "pc": VERSION,
        "rede": _medir("a rede", lambda: bool(settings.NETWORK_MODE and local_ip())),
        "app_no_pc": no_pc,
        "celulares": None if remoto else _medir("os aparelhos", celulares),
        "remoto": remoto,
        "pedidos": _medir("os pedidos", lambda: len(device_access.pending_requests())),
        "nuvem": _medir("a nuvem", lambda: {"ligada": cloud_sync.enabled(), "ha_s": _ha(cloud_sync.STATE.get("last_ok"))}),
        "tailscale": _medir("o Tailscale", lambda: bool(tailscale_ip())),
    }


DE_FORA = "O código de conexão só aparece no PC, senhor. Abra a central nele e peça a mesma coisa lá: os passos aparecem na tela dele."
COM_VISITA = "O código dá acesso à central, senhor, e há visita usando. Libere a central e peça de novo."


def resumo(s: dict[str, Any]) -> str:
    """A fala no PC: no máximo três frases, só com o que foi medido. O resto está na tela."""
    if s.get("rede") is False:
        return "O PC não está aceitando o celular agora, senhor. Abra o JARVIS pelo Iniciar JARVIS Rede; os passos estão na central."
    if s.get("app_no_pc") == "":
        return "Falta gerar o aplicativo neste PC, senhor: rode o Gerar App Android. Os passos estão na central."
    fala = ("Os passos estão na central, senhor. Com o celular no mesmo Wi-Fi, aponte a câmera para o código quando ele aparecer; "
            "depois, permita o aparelho aqui no PC.")
    if any(c.get("atualizar") for c in s.get("celulares") or []):
        fala += " Há celular com versão antiga: instale por cima, sem desinstalar."
    return fala
