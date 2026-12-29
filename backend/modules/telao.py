"""Os cartões do JARVIS na segunda tela (V9.6.8): o briefing do dia e a novidade importante.

A janela é do app do Windows (desktop/jarvis_desktop.py): nasce sem poder receber o teclado, só quando há o que mostrar, e
morre no fim. Quem a pede é a página da ilha, que recebe o `pedido()` em /api/desk/island; a página dela lê `para_tela()`.
Aqui fica a única verdade: o que está passando e se pode. O monitor é o da "tela do JARVIS" (skills/tela_jarvis).

`impede()` é conferido de novo o tempo todo: jogo, gravação, reunião, visita ou bloqueio no meio tiram os cartões na hora, e o
briefing segue na central, que nunca deixa de receber os mesmos eventos.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Any, Optional

log = logging.getLogger("jarvis.telao")

ESCOLHAS = ("tudo", "briefing", "nunca")  # preferência `telao`; "tudo" = briefing e novidade importante
MODOS = ("morning", "afternoon", "evening")  # tela por assunto ("agenda", "meus dados de saúde") não é o briefing do dia
NOVIDADE_S = 12.0
DESPEDIDA_S = 6.0  # quanto os cartões ficam depois da última fala
ABRIR_S = 12.0  # a janela não apareceu nesse tempo: fica na central
SUMIU_S = 4.0  # a página pergunta a cada meio segundo
CONFERE_S = 3.0
PASSO_S = 0.5
MOTIVOS = {
    "nunca": "está desligado nas configurações", "so_briefing": "está ligado só para o briefing", "acesso": "a central está bloqueada ou com visita",
    "remoto": "o pedido veio de outro aparelho", "gamer": "o Modo Gamer está ligado", "jogo": "há um jogo ou programa em tela cheia",
    "gravacao": "há uma gravação", "compartilhando": "há uma reunião ou a tela pode estar sendo compartilhada", "calado": "não é hora de mostrar novidade",
    "app": "a ilha do JARVIS não está aberta", "monitor": "há só um monitor ligado", "central": "a central já está nessa tela",
}
_COMPARTILHA = re.compile(r"compartilhando (?:sua|a) tela|sharing (?:your screen|a window)|\bis sharing\b|^meet\b.*[-–:]|google meet", re.I)

_s: Optional[dict[str, Any]] = None  # o que está na segunda tela (ou a caminho dela)
_passando: Optional[dict[str, Any]] = None  # o briefing em andamento, esteja onde estiver
_n = 0


# ------------------------------------------------------------------ pode?
def escolha() -> str:
    from modules import prefs

    v = prefs.get_all().get("telao")
    return v if v in ESCOLHAS else ESCOLHAS[0]


def animado() -> bool:
    from modules import prefs

    return prefs.get_all().get("telao_animacao") is not False


def _compartilhando() -> bool:
    """O Windows não conta quem está vendo a tela. Reunião, apresentação e a barra "compartilhando sua tela" são os sinais."""
    from modules import palavra_jarvis
    from skills.workspace.desktop import get_desktop

    if palavra_jarvis._in_meeting() or palavra_jarvis._notification_state() == 4:  # noqa: SLF001 - 4 = modo de apresentação
        return True
    dk = get_desktop()
    return dk is not None and any(not w.minimized and (_COMPARTILHA.search(w.title) or w.process.lower() in palavra_jarvis.MEETING_EXES)
                                  for w in dk.windows())


def _destino() -> tuple[Any, str, list]:
    """(monitor, lado dele, janelas) ou (None, "", [])."""
    from skills.tela_jarvis import load_prefs, tela

    dk = tela.get_desktop()
    mons = dk.monitors() if dk else []
    mon, proprio = tela.pick_monitor(mons, load_prefs()["monitor"])
    if mon is None or not proprio or mon.primary or not mon.id:  # a tela principal fica livre
        return None, "", []
    principal = next((m for m in mons if m.primary), mon)
    return mon, "esquerda" if mon.left < principal.left else "direita", dk.windows()


def impede(tipo: str = "briefing", abrindo: bool = False) -> str:
    """Por que NÃO jogar agora (chave de MOTIVOS), ou "". Bloqueante: chame por thread."""
    from modules import access, atencao, ilha_telas, palavra_jarvis

    quer = escolha()
    if quer == "nunca":
        return "nunca"
    if tipo == "novidade" and quer != "tudo":
        return "so_briefing"
    if not ilha_telas.aberta():  # barato: sai antes de olhar as janelas
        return "app"
    if access.is_restricted() or access.familia():
        return "acesso"
    ctx = atencao.contexto()
    if ctx == "gamer":
        return "gamer"
    if ctx == "estudio" or palavra_jarvis._recording():  # noqa: SLF001
        return "gravacao"
    if ctx in {"jogo", "partida"}:
        return "jogo"
    if tipo == "novidade" and ctx != "livre":
        return "calado"
    if _compartilhando():
        return "compartilhando"
    mon, _lado, janelas = _destino()
    if mon is None:
        return "monitor"
    if abrindo and any(w.monitor == mon.index and not w.minimized and "J.A.R.V.I.S." in w.title for w in janelas):
        return "central"
    return ""


async def _pode(tipo: str, abrindo: bool = False) -> bool:
    try:
        motivo = await asyncio.wait_for(asyncio.to_thread(impede, tipo, abrindo), timeout=8)
    except Exception:  # noqa: BLE001 - na dúvida, nada sai da central
        log.exception("Segunda tela: não consegui conferir se posso")
        return False
    if motivo and abrindo:
        log.info("Segunda tela: fica na central (%s)", MOTIVOS[motivo])
    return not motivo


# ------------------------------------------------------------------ abrir, acompanhar, fechar
async def _avisar(na_tela: bool, lado: str, motivo: str = "") -> None:
    from core import runtime

    await runtime.manager.broadcast({"type": "telao", "na_tela": na_tela, "motivo": motivo, "lado": lado,
                                     "animado": animado(), "so_pc": True})


async def _abrir(tipo: str, conteudo: dict[str, Any], fecha_em: float = 0.0) -> bool:
    global _s, _n
    from core import runtime

    if not await _pode(tipo, abrindo=True):
        return False
    mon, lado, _j = await asyncio.to_thread(_destino)
    if mon is None or (tipo == "briefing") != (_passando is not None):  # acabou, ou outro começou, enquanto eu conferia
        return False
    _n += 1
    _s = {"id": _n, "tipo": tipo, "monitor": mon.id, "lado": lado, "nasceu": time.monotonic(), "visto": 0.0, "fecha_em": fecha_em, **conteudo}
    runtime.track(_vigiar(_n))
    return True


async def _vigiar(n: int) -> None:
    """Avisa a central quando a janela apareceu e fecha tudo se deixou de poder, se ela não veio ou se acabou."""
    avisou, confere = False, time.monotonic() + CONFERE_S
    while _s and _s["id"] == n:
        agora = time.monotonic()
        if _s["visto"] and not avisou:
            avisou = True
            if _s["tipo"] == "briefing":
                await _avisar(True, _s["lado"])
            elif _s["tipo"] == "novidade":
                _s["fecha_em"] = agora + NOVIDADE_S  # conta de quando apareceu
        if agora >= confere:
            confere = agora + CONFERE_S
            if not await _pode(_s["tipo"]) and _s and _s["id"] == n:
                return await fechar("impedido")
        if not _s or _s["id"] != n:
            return
        if _s["fecha_em"] and agora >= _s["fecha_em"]:
            return await fechar("fim")
        if agora - (_s["visto"] or _s["nasceu"]) > (SUMIU_S if _s["visto"] else ABRIR_S):
            log.warning("Segunda tela: a janela %s; sigo na central", "sumiu" if _s["visto"] else "não apareceu")
            return await fechar("impedido")
        await asyncio.sleep(PASSO_S)


async def fechar(motivo: str) -> bool:
    """motivo: "fim" | "fechado" (clique ou pedido) | "trazido" (volta para a central) | "impedido"."""
    global _s
    if _s is None:
        return False
    era, _s = _s, None
    if era["tipo"] == "briefing" and era["visto"]:
        await _avisar(False, era["lado"], motivo)
    return True


# ------------------------------------------------------------------ briefing
def preparar(mode: str) -> None:
    """O briefing do dia vai começar: a janela já nasce enquanto ele é montado, sem ele esperar por ela."""
    global _passando
    from core import runtime, voice_route

    if mode not in MODOS or voice_route.is_remote():
        return
    _passando = {"briefing": None}
    runtime.track(_abrir("briefing", {}))


def acompanhar(ev: dict[str, Any]) -> None:
    """Os mesmos eventos que a central recebe, na mesma forma do estado dela (App.jsx)."""
    if _passando is None:
        return
    b = _passando["briefing"]
    if ev["type"] == "briefing_start":
        _passando["briefing"] = {"phase": "running", "index": -1, "cards": [], "current": None, "speech": ev["text"],
                                 **{k: ev[k] for k in ("mode", "title", "tabs", "greeting", "opening", "opening_sub", "total", "plan")}}
    elif b and ev["type"] == "briefing_step":
        _passando["briefing"] = {**b, "index": ev["index"], "activeTab": ev["tab"], "progress": ev["progress"], "speech": ev["text"],
                                 "current": ev["card"], "cards": [*b["cards"], ev["card"]]}
    elif b and ev["type"] == "briefing_end":
        _passando["briefing"] = {**b, "speech": ev["closing"] or b["speech"]}


async def terminou(cancelado: bool) -> None:
    global _passando
    ultimo, _passando = _passando and _passando["briefing"], None
    if _s and _s["tipo"] == "briefing":
        _s["briefing"] = ultimo  # acabou: os cartões ficam até a despedida
        if cancelado or not _s["visto"]:
            await fechar("fim")
        else:
            _s["fecha_em"] = time.monotonic() + DESPEDIDA_S


async def jogar() -> str:
    """Pedido: o briefing que está passando vai (ou volta) para a segunda tela. "" ou o motivo de não ir."""
    if _passando is None:
        return "sem_briefing"
    if _s and _s["tipo"] == "briefing":
        return ""
    if await _abrir("briefing", {}):
        return ""
    return await asyncio.to_thread(impede, "briefing", True) or "app"


# ------------------------------------------------------------------ novidade
async def novidade(kind: str, texto: str) -> None:
    """Aviso que a central acabou de mostrar, com ela liberada. Só o importante, e nunca por cima do briefing."""
    from core import voice_route
    from modules import atencao, hud

    c = atencao.info(kind)
    if c.urgencia not in {"critica", "alta"} or _passando is not None or voice_route.is_remote():
        return
    if _s:  # outra novidade à vista: esta fica só na central
        return
    pessoal = kind in hud.PESSOAIS  # a mesma regra do HUD, que mora no mesmo monitor
    await _abrir("novidade", {"titulo": "aviso pessoal" if pessoal else c.rotulo, "critica": c.urgencia == "critica",
                              "texto": "Os detalhes estão na central." if pessoal else texto})


# ------------------------------------------------------------------ o que as páginas leem
def pedido() -> Optional[dict[str, Any]]:
    """Para o app do Windows: que janela deve existir agora."""
    return {"id": _s["id"], "monitor": _s["monitor"], "tipo": _s["tipo"]} if _s else None


_APARENCIA = ("background_style", "theme_colors", "fan_mode_enabled", "fan_team", "modo_fa", "modo_gamer", "festas",
              "a11y_text_scale", "a11y_high_contrast", "a11y_reduce_motion")


def _tema() -> dict[str, Any]:
    """O que a janela precisa para ter o mesmo papel de parede da central. Vai junto com os cartões: mudou o tema, ela muda."""
    from modules import focus, prefs

    p = prefs.get_all()
    out = {k: p.get(k) for k in _APARENCIA}
    for k in ("modo_fa", "modo_gamer"):  # do modo, só se está ligado
        out[k] = {c: bool((p.get(k) or {}).get(c)) for c in ("ativo", "assistido")}
    return {**out, "modo": "foco" if focus.holding() else ""}  # no foco, o tema de festas espera, como na central


def para_tela(olhando: int = 0) -> dict[str, Any]:
    """olhando = o número da janela que pergunta: é assim que se sabe que ela apareceu. A de um pedido antigo ouve que acabou."""
    if not _s or (olhando and olhando != _s["id"]):
        return {"aberto": False}
    if olhando:
        _s["visto"] = time.monotonic()
    out = {"aberto": True, "id": _s["id"], "tipo": _s["tipo"], "lado": _s["lado"], "animado": animado(), "tema": _tema()}
    if _s["tipo"] == "briefing":
        return {**out, "briefing": _passando["briefing"] if _passando else _s.get("briefing")}
    return {**out, "titulo": _s["titulo"], "texto": _s["texto"], "critica": _s["critica"]}


def situacao() -> dict[str, Any]:
    """Para as Configurações: o que aconteceria agora, com o motivo."""
    motivo = impede("briefing", abrindo=True)
    mon, lado, _j = _destino()
    return {"pode": not motivo, "motivo": MOTIVOS.get(motivo, ""), "monitor": mon.index if mon else 0, "lado": lado}


def reset_for_tests() -> None:
    global _s, _passando
    _s = _passando = None
