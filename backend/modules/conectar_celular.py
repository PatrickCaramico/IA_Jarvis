"""V9.6.5: ajuda para conectar o aplicativo do celular. Só fatos medidos agora: o que não dá para saber vem como None.

O caminho é o que já existe (routes/mobile.py, device_access.py): QR da central liberada, o app abre e o PC aprova.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional


def _nums(v: str) -> tuple[int, ...]:
    partes = [int("".join(c for c in p if c.isdigit()) or 0) for p in str(v or "").lstrip("vV").replace("-", ".").split(".")[:3]]
    return tuple(partes + [0] * (3 - len(partes)))


def _ha(iso: Optional[str]) -> Optional[int]:
    try:
        return max(0, int((datetime.now() - datetime.fromisoformat(str(iso))).total_seconds()))
    except ValueError:
        return None


def situacao() -> dict[str, Any]:
    from config import settings
    from modules import cloud_sync, device_access
    from routes import mobile
    from routes.system import local_ip, tailscale_ip
    from version import VERSION

    no_pc = mobile.apk_version() if mobile.apk_available() else ""
    no_celular = str(mobile.LAST_APP_VERSION["value"] or "")
    celulares = [d for d in device_access.list_devices() if d.get("kind") in {"celular", "tablet"} and not d.get("expired")]
    ok = cloud_sync.STATE.get("last_ok")  # "2026-12-25 11:20"
    return {
        "pc": VERSION,
        "rede": bool(settings.NETWORK_MODE and local_ip()),
        "app_no_pc": no_pc,
        "app_no_celular": no_celular,  # a que ele informou desde que o JARVIS ligou; "" = ainda não apareceu
        "atualizar": _nums(no_pc) > _nums(no_celular) if no_pc and no_celular else None,
        "celulares": [{"nome": d["name"], "ha_s": _ha(d.get("last_seen"))} for d in celulares[:4]],
        "pedidos": len(device_access.pending_requests()),
        "nuvem": {"ligada": cloud_sync.enabled(), "ha_s": _ha(ok)},
        "tailscale": bool(tailscale_ip()),
    }


def resumo(s: dict[str, Any], no_celular: bool = False) -> str:
    """A fala: no máximo três frases. O resto está na tela."""
    if no_celular:  # quem pergunta pelo próprio aplicativo já está conectado
        return ("Este aparelho já está conectado, senhor. Para ligar outro, abra a central no PC e peça a mesma coisa lá: "
                "o código aparece na tela dele.")
    if not s["rede"]:
        return "O PC não está aceitando o celular agora, senhor. Abra o JARVIS pelo Iniciar JARVIS Rede; deixei os passos na tela."
    if not s["app_no_pc"]:
        return "Falta gerar o aplicativo neste PC, senhor: rode o Gerar App Android. Os passos estão na tela."
    fala = "Com o celular no mesmo Wi-Fi, aponte a câmera para o código na tela, senhor. O aplicativo abre, e eu peço para permitir aqui no PC."
    if s["atualizar"]:
        fala += " O seu tem versão nova: instale por cima, sem desinstalar."
    return fala
