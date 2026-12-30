"""Em que monitor a ilha fica (V9.6.8): a lista para as Configurações e para a voz, e o que vale agora.

A escolha mora em data/desk.json ("ilha": {"tela": id, "telas": {id: {"posicao", "tamanho"}}}). Quem move a janela é o app
(desktop/jarvis_desktop.py), que recebe a mudança pela página da ilha. Monitor escolhido e desligado: vale o principal,
e a escolha continua guardada para quando ele voltar.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Optional

log = logging.getLogger("jarvis.ilha_telas")
VALE_S = 5.0  # a página da ilha pergunta a cada 1,2 s
ABERTA_S = 12.0
_cache: dict[str, Any] = {"ts": 0.0, "mons": []}
_vista = 0.0


def monitores() -> list:
    """Os monitores ligados (Monitor), do cache curto. Vazio fora do Windows. Bloqueante só na primeira vez."""
    from skills.tela_jarvis import tela

    if time.monotonic() - _cache["ts"] > VALE_S or not _cache["ts"]:
        try:
            _cache["mons"] = tela.monitors()
        except Exception:  # noqa: BLE001 - sem a lista, a ilha segue onde está
            log.exception("não consegui ler os monitores")
            _cache["mons"] = []
        _cache["ts"] = time.monotonic()
    return _cache["mons"]


def atual(ilha: dict) -> Optional[Any]:
    mons = monitores()
    return next((m for m in mons if m.id and m.id == ilha.get("tela")), None) or next((m for m in mons if m.primary), None)


def serve(m: Any, mons: list) -> bool:
    """Dá para guardar a escolha deste monitor? Sem identidade, com uma que não cabe ou com a mesma de outro, ela apontaria para o
    lugar errado."""
    from modules import desk

    return bool(m.id and desk.MONITOR_ID.fullmatch(m.id)) and sum(o.id == m.id for o in mons) == 1


def conferir(tela: str) -> bool:
    """A escolha que chegou pela tela das Configurações ou pelo app: vale? "" é "ficar na principal". Sem conseguir ler os
    monitores, vale a forma (quem confere depois é o app)."""
    from modules import desk

    if not tela:
        return True
    mons = monitores()
    if mons and all(m.id != tela for m in mons):  # acabou de ser ligado: a lista guardada ainda não o tem
        _cache["ts"] = 0.0
        mons = monitores()
    if not mons:
        return bool(desk.MONITOR_ID.fullmatch(tela))
    return any(m.id == tela and serve(m, mons) for m in mons)


def mesma(a: Any, b: Any) -> bool:
    """O mesmo monitor? Pelo número: o resto (área livre, resolução) muda sem ele deixar de ser o mesmo."""
    return a is not None and b is not None and a.index == b.index


def escolher(alvo: Any, mons: list) -> bool:
    """Guarda a ilha neste monitor. False = não guardou: ele não tem identidade, ou é a mesma de outro."""
    from modules import desk

    if not serve(alvo, mons):
        log.warning("Ilha: o monitor %s não tem identidade própria (%r)", alvo.index, alvo.id)
        return False
    return desk.update_config({"ilha": {"tela": alvo.id}})["ilha"]["tela"] == alvo.id


def para_fora(ilha: dict) -> dict:
    """A ilha como outro aparelho a vê: sem a identidade dos monitores deste PC."""
    return {k: v for k, v in ilha.items() if k not in {"tela", "telas", "tela_atual", "padrao"}}


def resolver(ilha: dict) -> dict:
    """A ilha como ela está neste monitor. `padrao` é o que vale num monitor em que ela nunca esteve."""
    m = atual(ilha)
    guardado = (ilha.get("telas") or {}).get(m.id, {}) if m else {}
    return {**ilha, **guardado, "tela_atual": m.id if m else "", "padrao": {k: ilha[k] for k in ("posicao", "tamanho")}}


def para_tela(ilha: dict) -> dict:
    """/api/desk/telas: os monitores para escolher nas Configurações."""
    from skills.tela_jarvis import tela

    mons, agora = monitores(), atual(ilha)
    r = resolver(ilha)
    return {"escolhida": ilha.get("tela") or "", "atual": r["tela_atual"], "tamanho": r["tamanho"], "posicao": r["posicao"],
            "desligada": bool(ilha.get("tela")) and bool(mons) and all(m.id != ilha["tela"] for m in mons),
            "telas": [{"id": m.id, "numero": m.index, "largura": m.real[0] or m.width, "altura": m.real[1] or m.height, "principal": m.primary,
                       "lado": tela.position_word(m, mons), "atual": mesma(m, agora), "id_serve": serve(m, mons)} for m in mons]}


def anotar_vista() -> None:
    """A página da ilha acabou de perguntar: ela está aberta."""
    global _vista
    _vista = time.monotonic()


def aberta() -> bool:
    return bool(_vista) and time.monotonic() - _vista < ABERTA_S


def reset_for_tests() -> None:
    global _vista
    _cache.update(ts=0.0, mons=[])
    _vista = 0.0
