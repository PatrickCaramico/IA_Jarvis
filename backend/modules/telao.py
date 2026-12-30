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
LUGARES = ("auto", "canto", "cheia")  # preferência `telao_lugar`; "auto" = tela cheia se ela estiver livre, canto se houver algo aberto
# em tela cheia, só estes são vídeo ou navegação; qualquer outro programa conta como jogo
VIDEO = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "vlc.exe", "mpv.exe", "mpc-hc64.exe", "mpc-be64.exe",
         "potplayermini64.exe", "kmplayer64.exe", "wmplayer.exe", "stremio.exe", "microsoft.media.player.exe", "video.ui.exe",
         "applicationframehost.exe", "plex.exe", "spotify.exe", "disneyplus.exe", "netflix.exe"}
MODOS = ("morning", "afternoon", "evening")  # tela por assunto ("agenda", "meus dados de saúde") não é o briefing do dia
NOVIDADE_S = 12.0
SAIDA_S = 0.6
DESPEDIDA_S = 6.0  # quanto os cartões ficam depois da última fala
ABRIR_S = 12.0  # a janela não apareceu nesse tempo: fica na central
# a página pergunta a cada meio segundo. V9.6.8: eram 4 s: um engasgo do PC (o Spotify abrindo) já fechava os cartões no meio
SUMIU_S = 12.0
CONFERE_S = 3.0
PASSO_S = 0.5
MOTIVOS = {
    "nunca": "está desligado nas configurações", "so_briefing": "está ligado só para o briefing", "acesso": "a central está bloqueada ou com visita",
    "remoto": "o pedido veio de outro aparelho", "gamer": "o Modo Gamer está ligado", "jogo": "há um jogo ou programa em tela cheia",
    "gravacao": "há uma gravação", "compartilhando": "há uma reunião ou a tela pode estar sendo compartilhada", "calado": "não é hora de mostrar novidade",
    "app": "a ilha do JARVIS não está aberta", "um_monitor": "há só um monitor ligado", "principal": "a tela escolhida para o JARVIS é a principal",
    "sem_monitor": "não consegui identificar a segunda tela", "central": "a central já está nessa tela", "demorou": "a janela não apareceu a tempo",
}
_COMPARTILHA = re.compile(r"compartilhando (?:sua|a) tela|sharing (?:your screen|a window)|\bis sharing\b|^meet\b.*[-–:]|google meet|zoom meeting|reunião (?:do|no) zoom|"
                          r"(?:reunião|meeting|chamada|call)\b.*microsoft teams|jitsi meet|whereby|webex meeting", re.I)
# quem o Windows anota usando microfone, câmera ou captura de tela sem ser conversa nem reunião: o próprio JARVIS e o sistema
_NAO_E_REUNIAO = {"python.exe", "pythonw.exe", "jarvis.exe", "msedgewebview2.exe", "svchost.exe", "windows.immersivecontrolpanel", "microsoft.screensketch"}
_USOS = ("microphone", "webcam", "graphicsCaptureProgrammatic", "graphicsCaptureWithoutBorder")
_CONSENTIMENTO = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"
# Decisão do senhor (28/12): assunto pessoal nunca vai por extenso para a segunda tela; o detalhe fica na central. Só passa o que
# está nestas duas listas: o que ninguém classificou é pessoal (há teste que obriga a classificar).
# novidade: a segurança do PC, o próprio JARVIS e o mundo; nestas, texto que fale de saúde, senha ou documento também não vai
TEXTO_ABERTO = {"vigia", "cpu_high", "mundo", "microfone", "guardiao", "falha"}
ABAS_ABERTAS = {"clima", "noticias", "jogo"}  # briefing
_PESSOAL = {"kind": "metrics", "badge": "◈", "label": "AVISO PESSOAL", "title": "Aviso pessoal", "items": [], "footer": "O detalhe está na central"}
_FALA_PESSOAL = "Assunto pessoal: o detalhe está na central."
_OLA = {"morning": "Bom dia, senhor.", "afternoon": "Boa tarde, senhor.", "evening": "Boa noite, senhor."}
VER_S = 8.0  # quanto o pedido por voz espera a janela aparecer antes de dizer que não foi

_s: Optional[dict[str, Any]] = None  # o que está na segunda tela (ou a caminho dela)
_passando: Optional[dict[str, Any]] = None  # o briefing em andamento, esteja onde estiver
_n = 0
_abrindo: Optional[dict[str, Any]] = None  # quem está conferindo se pode abrir: um por vez
JANELA = "Cartões do JARVIS"  # TELAO_TITLE no app (há teste)


# ------------------------------------------------------------------ pode?
def escolha() -> str:
    from modules import prefs

    v = prefs.get_all().get("telao")
    return v if v in ESCOLHAS else ESCOLHAS[0]


def animado() -> bool:
    from modules import prefs

    return prefs.get_all().get("telao_animacao") is not False


def lugar() -> str:
    from modules import prefs

    v = prefs.get_all().get("telao_lugar")
    return v if v in LUGARES else LUGARES[0]


def _tela_toda(w: Any, mon: Any) -> bool:
    """A janela cobre o monitor inteiro, com a barra de tarefas (jogo, vídeo em tela cheia)."""
    x1, y1, x2, y2 = w.rect
    return bool(mon.real[0]) and not w.maximized and x2 - x1 >= mon.real[0] and y2 - y1 >= mon.real[1]


def _nele(mon: Any, janelas: list) -> list:
    # V9.6.8: a dos próprios cartões não conta. Com a barra de tarefas se escondendo ela cobre o monitor inteiro, parecia um jogo e
    # os cartões se fechavam sozinhos
    return [w for w in janelas if w.monitor == mon.index and not w.minimized and "J.A.R.V.I.S." not in w.title and w.title != JANELA]


def _forma(tipo: str, mon: Any, janelas: list) -> str:
    """"cheia" = o papel de parede ocupa a tela toda; "canto" = discreto, no alto à direita, sem cobrir o meio."""
    if tipo == "novidade":
        return "canto"
    if lugar() != "auto":
        return lugar()
    return "canto" if any(w.maximized or _tela_toda(w, mon) for w in _nele(mon, janelas)) else "cheia"


def _em_uso() -> set[str]:
    """Programas que o Windows anota usando microfone, câmera ou captura de tela AGORA (hora de parar = 0). É assim que se vê o
    Discord e a reunião no navegador, que não dão sinal no título."""
    try:
        import winreg
    except ImportError:  # fora do Windows
        return set()
    import psutil

    ligou = (psutil.boot_time() + 11644473600) * 1e7  # anotação de antes de ligar o PC: o programa caiu sem avisar que parou
    achou: set[str] = set()
    for uso in _USOS:
        for ramo in (uso, uso + r"\NonPackaged"):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CONSENTIMENTO + "\\" + ramo) as pai:
                    for i in range(winreg.QueryInfoKey(pai)[0]):
                        nome = winreg.EnumKey(pai, i)
                        try:
                            with winreg.OpenKey(pai, nome) as k:
                                if winreg.QueryValueEx(k, "LastUsedTimeStop")[0] == 0 and winreg.QueryValueEx(k, "LastUsedTimeStart")[0] >= ligou:
                                    achou.add(nome.rsplit("#", 1)[-1].lower())
                        except OSError:  # nunca usou
                            continue
            except OSError:  # este Windows não tem esse registro
                continue
    return achou


def _numa_conversa() -> bool:
    from modules import palavra_jarvis

    usando = {n for n in _em_uso() if n not in _NAO_E_REUNIAO and n.rsplit("_", 1)[0] not in _NAO_E_REUNIAO}
    exes = {n for n in usando if n.endswith(".exe")}
    return bool(usando - exes) or bool(exes) and palavra_jarvis._running(exes)  # noqa: SLF001 - o que caiu no meio fica anotado para sempre


def _compartilhando() -> bool:
    """O Windows não conta quem está vendo a tela: isto é palpite. Sinais: reunião, apresentação, a barra "compartilhando sua tela" e
    alguém usando o microfone, a câmera ou a captura de tela."""
    from modules import palavra_jarvis
    from skills.workspace.desktop import get_desktop

    if palavra_jarvis._in_meeting() or palavra_jarvis._notification_state() == 4:  # noqa: SLF001 - 4 = modo de apresentação
        return True
    if _numa_conversa():
        return True
    dk = get_desktop()
    return dk is not None and any(not w.minimized and (_COMPARTILHA.search(w.title) or w.process.lower() in palavra_jarvis.MEETING_EXES)
                                  for w in dk.windows())


def _destino() -> tuple[Any, str, list, str]:
    """(monitor, lado dele, janelas, "") ou (None, "", [], por que não há)."""
    from skills.tela_jarvis import load_prefs, tela

    dk = tela.get_desktop()
    mons = dk.monitors() if dk else []
    mon, proprio = tela.pick_monitor(mons, load_prefs()["monitor"])
    if mon is None or not mon.id or not proprio:
        return None, "", [], "um_monitor" if len(mons) == 1 else "sem_monitor"
    if mon.primary:  # a tela principal fica livre
        return None, "", [], "principal"
    principal = next((m for m in mons if m.primary), mon)
    return mon, "esquerda" if mon.left < principal.left else "direita", dk.windows(), ""


def impede(tipo: str = "briefing", abrindo: bool = False) -> str:
    """Por que NÃO jogar agora (chave de MOTIVOS), ou "". Bloqueante: chame por thread."""
    from modules import access, atencao, ilha_telas, palavra_jarvis, partida

    quer = escolha()
    if quer == "nunca":
        return "nunca"
    if tipo == "novidade" and quer != "tudo":
        return "so_briefing"
    # barato: sai antes de olhar as janelas. V9.6.8: só para abrir; aberta, quem dá sinal de vida é a própria janela
    if abrindo and not ilha_telas.aberta():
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
    mon, _lado, janelas, falta = _destino()
    if mon is None:
        return falta
    if any((_tela_toda(w, mon) and w.process.lower() not in VIDEO) or partida.e_jogo(w.process, w.exe, w.title, w.extra.get("pid", 0)) for w in _nele(mon, janelas)):
        return "jogo"  # nesse monitor, sem estar na frente (o contexto só olha a da frente). Jogo conhecido segura até em janela
    if abrindo and any(w.monitor == mon.index and not w.minimized and "J.A.R.V.I.S." in w.title for w in janelas):
        return "central"
    return ""


async def _pode(tipo: str, abrindo: bool = False) -> bool:
    try:
        motivo = await asyncio.wait_for(asyncio.to_thread(impede, tipo, abrindo), timeout=8)
    except Exception:  # noqa: BLE001 - na dúvida, nada sai da central
        log.exception("Segunda tela: não consegui conferir se posso")
        return False
    if motivo:  # V9.6.8: antes só dizia na abertura; quando sumiam no meio, o registro não contava por quê
        log.info("Segunda tela: %s (%s)", "fica na central" if abrindo else "os cartões voltam para a central", MOTIVOS[motivo])
    return not motivo


# ------------------------------------------------------------------ abrir, acompanhar, fechar
async def _avisar(na_tela: bool, lado: str, motivo: str = "", tipo: str = "briefing") -> None:
    from core import runtime

    await runtime.manager.broadcast({"type": "telao", "tipo": tipo, "na_tela": na_tela, "motivo": motivo, "lado": lado,
                                     "animado": animado(), "so_pc": True})


async def _abrir(tipo: str, conteudo: dict[str, Any], fecha_em: float = 0.0) -> bool:
    """V9.6.8: um por vez. Duas novidades juntas passavam as duas, e a segunda tomava o lugar da primeira sem fechá-la. O briefing passa
    na frente da novidade, à vista ou a caminho; o mesmo briefing pedido de novo espera o que já está abrindo."""
    global _s, _n, _abrindo
    from core import runtime

    dono = conteudo.get("dono")
    while dono is not None and _abrindo is not None and _abrindo["dono"] is dono:
        await asyncio.sleep(0.02)
        if _abrindo is None or _abrindo["dono"] is not dono:
            return bool(_s and _s.get("dono") is dono)
    if tipo == "novidade" and (_s or _abrindo):
        return False
    eu = _abrindo = {"dono": dono}
    try:
        # o destino vem antes e a permissão por último: o jogo ou a visita que chega enquanto confiro não vê os cartões
        mon, lado, janelas, _falta = await asyncio.wait_for(asyncio.to_thread(_destino), timeout=8)
        if not await _pode(tipo, abrindo=True):
            return False
        if mon is None or _abrindo is not eu or _passando is not dono:  # acabou, ou outro começou, enquanto eu conferia
            return False
        if _s:
            await fechar("impedido")
            if _abrindo is not eu:
                return False
    except Exception:  # noqa: BLE001 - na dúvida, fica na central
        log.exception("Segunda tela: não consegui abrir")
        return False
    finally:
        if _abrindo is eu:
            _abrindo = None
    _n += 1
    _s = {"id": _n, "tipo": tipo, "monitor": mon.id, "lado": lado, "nasceu": time.monotonic(), "visto": 0.0, "fecha_em": fecha_em,
          "forma": _forma(tipo, mon, janelas), **conteudo}
    runtime.manter(_vigiar(_n))  # V9.6.8: o Cancelar matava este vigia, e a janela ficava sem quem a fechasse
    return True


async def _acompanhar_a_tela() -> None:
    """Com os cartões à vista: abriram algo em cima deles (vão para o canto) ou o Windows trocou a tela principal (mudam de monitor)."""
    global _n
    n = _s["id"]
    mon, lado, janelas, _falta = await asyncio.wait_for(asyncio.to_thread(_destino), timeout=8)
    if mon is None or not _s or _s["id"] != n:
        return
    if mon.id != _s["monitor"]:
        _n += 1  # outra janela, no monitor certo
        _s.update(id=_n, monitor=mon.id, lado=lado, nasceu=time.monotonic(), visto=0.0)
    forma = _forma(_s["tipo"], mon, janelas)
    if forma == "canto" or lugar() == "cheia":  # no automático não cresce de volta no meio
        _s["forma"] = forma


async def _vigiar(n: int) -> None:
    """Avisa a central quando a janela apareceu e fecha tudo se deixou de poder, se ela não veio ou se acabou."""
    avisou, confere = False, 0.0  # V9.6.8: a primeira conferida é já: esperar 3 s mostrava os cartões a um jogo que acabou de abrir
    while _s and _s["id"] == n:
        agora = time.monotonic()
        if _s["visto"] and not avisou:
            avisou = True
            if _s["tipo"] == "briefing":
                await _avisar(True, _s["lado"])
            elif _s["tipo"] == "novidade":
                await _avisar(True, _s["lado"], tipo="novidade")  # na central, só o voo do cartão
                if not _s or _s["id"] != n:
                    return
                _s["fecha_em"] = agora + NOVIDADE_S  # conta de quando apareceu
        if agora >= confere:
            confere = agora + CONFERE_S
            if not await _pode(_s["tipo"]) and _s and _s["id"] == n:
                return await fechar("impedido")
            if _s and _s["id"] == n:
                try:
                    await _acompanhar_a_tela()
                except Exception:  # noqa: BLE001 - segue onde está e tenta de novo na próxima
                    log.exception("Segunda tela: não consegui conferir o monitor")
                if _s and _s["id"] == _n != n:
                    n, avisou = _n, _s["tipo"] == "novidade"
        if not _s or _s["id"] != n:
            return
        if _s["fecha_em"] and agora >= _s["fecha_em"]:
            if _s.get("saindo"):
                return await fechar("fim")
            _s.update(saindo=True, fecha_em=agora + SAIDA_S)  # a página se apaga antes de a janela sumir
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
    log.info("Segunda tela: cartões fechados (%s).", motivo)
    if era["tipo"] == "briefing" and era["visto"]:
        if motivo == "fim" and _passando is not None and _passando is not era["dono"]:
            motivo = "impedido"  # já começou outro briefing: "fim" tiraria da central o que está passando
        await _avisar(False, era["lado"], motivo)
    return True


# ------------------------------------------------------------------ briefing
def preparar(mode: str) -> dict[str, Any]:
    """O briefing do dia vai começar: a janela já nasce enquanto ele é montado, sem ele esperar por ela. Devolve o dono: é com ele
    que esse briefing conta o que passa e diz que terminou, sem mexer no de outro."""
    global _passando
    from core import runtime, voice_route

    dono: dict[str, Any] = {"briefing": None}
    if mode in MODOS and not voice_route.is_remote():
        _passando = dono
        runtime.manter(_abrir("briefing", {"dono": dono}))
    return dono


def _abas(tabs: list[dict]) -> tuple[list[dict], dict[str, str]]:
    """As abas de lá, e qual delas vale para cada aba da central. Pessoais vizinhas viram uma "Pessoal" só: "Contas" já diria demais."""
    out, onde = [], {}
    for t in tabs:
        aberta = t["id"] in ABAS_ABERTAS
        if aberta or not out or not out[-1]["id"].startswith("pessoal"):
            out.append(dict(t) if aberta else {"id": f"pessoal{len(out)}", "label": "Pessoal"})
        onde[t["id"]] = out[-1]["id"]
    return out, onde


def _sem_pessoal(ev: dict[str, Any], onde: dict[str, str]) -> dict[str, Any]:
    """O evento como a segunda tela pode mostrar. A abertura e o fim também contam o dia ("3 pendentes", "antes da consulta às 15h")
    e trazem o nome: lá, só o cumprimento. A legenda é o que a voz diz, e segue o cartão."""
    if ev["type"] == "briefing_start":
        abas = ev.get("abas") or []  # a aba de cada cartão da pauta; sem ela, não dá para saber: pessoal
        plan = [c if i < len(abas) and abas[i] in ABAS_ABERTAS else _PESSOAL for i, c in enumerate(ev["plan"])]
        ola = _OLA.get(ev["mode"], "Senhor.")
        return {**ev, "plan": plan, "greeting": ola, "text": ola, "opening": ev["title"], "opening_sub": ""}
    if ev["type"] == "briefing_step" and ev["tab"] not in ABAS_ABERTAS:
        return {**ev, "tab": onde.get(ev["tab"], ""), "card": _PESSOAL, "progress": "Assunto pessoal", "text": _FALA_PESSOAL}
    return {**ev, "closing": "Fim do briefing."} if ev["type"] == "briefing_end" else ev


def acompanhar(ev: dict[str, Any], dono: Optional[dict[str, Any]] = None) -> None:
    """Os eventos que a central recebe, na forma do estado dela (App.jsx) e já sem o que é pessoal: o detalhe nem fica guardado aqui."""
    if _passando is None or (dono is not None and dono is not _passando):
        return
    b = _passando["briefing"]
    if ev["type"] == "briefing_start":
        tabs, _passando["abas"] = _abas(ev["tabs"])
        ev = {**ev, "tabs": tabs}
    ev = _sem_pessoal(ev, _passando.get("abas") or {})
    if ev["type"] == "briefing_start":
        _passando["briefing"] = {"phase": "running", "index": -1, "cards": [], "current": None, "speech": ev["text"],
                                 **{k: ev[k] for k in ("mode", "title", "tabs", "greeting", "opening", "opening_sub", "total", "plan")}, "preparando": bool(ev.get("preparando"))}
    elif b and ev["type"] == "briefing_step":  # V9.6.8: continuando, o mesmo assunto vem de novo: não vira um cartão a mais
        _passando["briefing"] = {**b, "index": ev["index"], "activeTab": ev["tab"], "progress": ev["progress"], "speech": ev["text"],
                                 "current": ev["card"], "cards": [*b["cards"][:ev["index"]], ev["card"]], "pausado": None}
    elif b and ev["type"] == "briefing_pausado":
        _passando["briefing"] = {**b, "pausado": {k: ev[k] for k in ("em", "total", "sozinho")}}
    elif b and ev["type"] == "briefing_end":
        _passando["briefing"] = {**b, "speech": ev["closing"] or b["speech"], "acabou": True}


async def terminou(cancelado: bool, dono: Optional[dict[str, Any]] = None) -> None:
    """Só o briefing que terminou sai: o cancelado que acaba depois de outro começar não derruba o novo."""
    global _passando
    dono = dono or _passando
    if _passando is dono:
        _passando = None
    if _s and _s["tipo"] == "briefing" and _s["dono"] is dono:  # os cartões ficam até a despedida
        if cancelado or not _s["visto"]:
            await fechar("fim")
        else:
            _s["fecha_em"] = time.monotonic() + DESPEDIDA_S


async def jogar() -> str:
    """Pedido: o briefing que está passando vai (ou volta) para a segunda tela. "" ou o motivo de não ir."""
    if _passando is None:
        return "sem_briefing"
    dono = _passando
    if not (_s and _s.get("dono") is dono) and not await _abrir("briefing", {"dono": dono}):
        return await asyncio.to_thread(impede, "briefing", True) or "demorou"
    limite = time.monotonic() + VER_S
    while _s and _s.get("dono") is dono:  # só diz que foi depois de a janela aparecer
        if _s["visto"]:
            return ""
        if time.monotonic() > limite:
            return "demorou"
        await asyncio.sleep(PASSO_S / 2)
    return await asyncio.to_thread(impede, "briefing", True) or "demorou"


# ------------------------------------------------------------------ novidade
async def novidade(kind: str, texto: str) -> None:
    """Aviso que a central acabou de mostrar, com ela liberada. Só o importante, e nunca por cima do briefing."""
    from core import voice_route
    from modules import atencao, celular

    c = atencao.info(kind)
    if c.urgencia not in {"critica", "alta"} or _passando is not None or voice_route.is_remote():
        return
    if _s:  # outra novidade à vista: esta fica só na central
        return
    pessoal = kind not in TEXTO_ABERTO or celular.texto_sensivel(texto)
    await _abrir("novidade", {"titulo": "aviso pessoal" if pessoal else c.rotulo, "critica": c.urgencia == "critica",
                              "texto": "Os detalhes estão na central." if pessoal else texto})


# ------------------------------------------------------------------ o que as páginas leem
def pedido() -> Optional[dict[str, Any]]:
    """Para o app do Windows: que janela deve existir agora."""
    from modules import prefs

    return {"id": _s["id"], "monitor": _s["monitor"], "tipo": _s["tipo"], "forma": _s["forma"],
            "texto": prefs.get_all().get("a11y_text_scale") or 100} if _s else None  # letra maior, janela maior


async def esperar_mudar(tenho: int, limite: float = 5.0) -> Optional[dict[str, Any]]:
    """O pedido atual, assim que for outro que não `tenho` (0 = nenhum). V9.6.8: a ilha só perguntava a cada 1,2 a 3,5 s."""
    fim = time.monotonic() + limite
    while (_s["id"] if _s else 0) == tenho and time.monotonic() < fim:
        await asyncio.sleep(0.05)
    return pedido()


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


def para_tela(olhando: int = 0, na_tela: bool = True) -> dict[str, Any]:
    """olhando = o número da janela que pergunta: é assim que se sabe que ela apareceu. Sem ele, ou com o de um pedido antigo, nada
    sai. Com visita ou bloqueio também não, sem esperar a próxima conferida. na_tela = o app confirmou que ela já está no lugar: enquanto
    carrega, ela pergunta de fora da área visível, e antes isso já valia como "o senhor está vendo"."""
    from modules import access

    if not _s or olhando != _s["id"] or access.is_restricted() or access.familia():
        return {"aberto": False}
    if na_tela:
        _s["visto"] = time.monotonic()
    out = {"aberto": True, "id": _s["id"], "tipo": _s["tipo"], "lado": _s["lado"], "forma": _s["forma"], "animado": animado(), "tema": _tema(), "saindo": bool(_s.get("saindo"))}
    if _s["tipo"] == "briefing":
        if _s["dono"]["briefing"] and na_tela:
            _s["dono"].setdefault("apareceu", _s["visto"])  # para a medida: o primeiro cartão nesta tela
        return {**out, "briefing": _s["dono"]["briefing"]}
    return {**out, "titulo": _s["titulo"], "texto": _s["texto"], "critica": _s["critica"]}


def situacao() -> dict[str, Any]:
    """Para as Configurações: o que aconteceria agora, com o motivo."""
    motivo = impede("briefing", abrindo=True)
    mon, lado, janelas, _falta = _destino()
    return {"pode": not motivo, "motivo": MOTIVOS.get(motivo, ""), "monitor": mon.index if mon else 0, "lado": lado,
            "forma": _forma("briefing", mon, janelas) if mon else "cheia"}


def reset_for_tests() -> None:
    global _s, _passando, _abrindo
    _s = _passando = _abrindo = None
