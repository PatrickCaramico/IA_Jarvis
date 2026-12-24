"""Preset de janelas do Modo Gamer: guias do navegador, Spotify e aplicativos no segundo monitor.

Regras: a tela principal fica livre; o que já está aberto é aproveitado; nada toma o foco; com jogo em tela cheia na
frente, nada novo abre (abrir uma janela tiraria o jogo da frente). O que falhar é anotado uma vez para o resumo de saída.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

from modules import modo_gamer
from skills.workspace import desktop as _desktop
from skills.workspace.layouts import Monitor, Rect, Window

log = logging.getLogger("jarvis.skills.modo_gamer")

NAVEGADORES = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe"}
_LEITOR = Path(__file__).resolve().parents[3] / "scripts" / "guias_do_navegador.py"
LEITOR_S = 15
ESPERA_S = 10
_um_por_vez = threading.Lock()


def get_desktop():
    return _desktop.get_desktop()


# ------------------------------------------------------------------ partes puras
def escolher_monitor(monitores: list[Monitor], escolhido: int = 0) -> Optional[Monitor]:
    """O monitor do preset: nunca o principal."""
    outros = sorted((m for m in monitores if not m.primary), key=lambda m: m.index)
    return next((m for m in outros if m.index == escolhido), outros[0] if outros else None)


def lugares(m: Monitor, dividir: bool) -> tuple[Rect, Rect]:
    """(navegador, Spotify): dois terços e um terço, ou a tela toda quando só há um deles."""
    if not dividir:
        return (m.left, m.top, m.width, m.height), (m.left, m.top, m.width, m.height)
    w = m.width * 2 // 3
    return (m.left, m.top, w, m.height), (m.left + w, m.top, m.width - w, m.height)


def nome_do_site(url: str) -> str:
    """www.netflix.com -> netflix; www.globo.com.br -> globo."""
    partes = (urlsplit(url).hostname or "").lower().split(".")
    if len(partes) > 2 and len(partes[-1]) == 2 and partes[-2] in {"com", "net", "org", "gov"}:
        partes = partes[:-1]
    return partes[-2] if len(partes) > 1 else ""


def casar(guias: list[str], abertas: dict[int, list[str]]) -> tuple[dict[str, int], list[str]]:
    """({site: janela onde já está}, o que falta abrir). Cada guia aberta vale para um site só."""
    livres = [(h, nome.lower().replace(" ", "")) for h, nomes in abertas.items() for nome in nomes]
    achadas, faltam = {}, []
    for url in guias:
        par = next((x for x in livres if nome_do_site(url) and nome_do_site(url) in x[1]), None)
        if par:
            livres.remove(par)
            achadas[url] = par[0]
        else:
            faltam.append(url)
    return achadas, faltam


# ------------------------------------------------------------------ Windows (trocados nos testes)
def ler_guias(hwnds: list[int]) -> Optional[dict[int, list[str]]]:
    """{janela: nomes das guias}; None quando não deu para ler."""
    if not hwnds:
        return {}
    try:
        r = subprocess.run([sys.executable, str(_LEITOR), *map(str, hwnds)], capture_output=True, text=True,  # noqa: S603
                           encoding="utf-8", timeout=LEITOR_S, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return {int(h): list(nomes) for h, nomes in json.loads(r.stdout).items()}
    except (OSError, ValueError, subprocess.SubprocessError):
        log.exception("Modo Gamer: não consegui ler as guias do navegador")
        return None


def jogo_na_frente() -> bool:
    from modules import auto_update, partida

    if partida.jogo_da_frente():
        return True
    if not auto_update.fullscreen_app():
        return False
    from skills import foco

    exe, titulo = foco.janela_frente()
    return exe not in NAVEGADORES and "jarvis" not in f"{exe} {titulo}".lower()


def _navegador() -> Optional[str]:
    from modules import browser_window, prefs

    escolhido = str(prefs.get_all().get("site_browser") or "")
    return browser_window.exe_for(escolhido) or browser_window.exe_for(browser_window._default_browser()) \
        or browser_window.exe_for("edge")  # noqa: SLF001


def _abrir_navegador(exe: str, urls: list[str]) -> None:
    subprocess.Popen([exe, "-new-window" if "firefox" in exe.lower() else "--new-window", *urls], close_fds=True)  # noqa: S603


def _achar_app(nome: str) -> Optional[str]:
    """O atalho do menu Iniciar. Terminal, ferramenta do sistema e jogo não entram no preset."""
    from modules import partida, tools
    from skills import abrir_programa, foco

    achado = tools._find_start_menu_app(nome)  # noqa: SLF001
    if not achado or abrir_programa.is_dangerous(*achado):
        return None
    alvo = f"{achado[0]}.exe".replace(" ", "")
    return None if alvo in foco.JOGOS_EXE | partida._LANCADORES or achado[1].lower().endswith(".url") else achado[1]  # noqa: SLF001


def _abrir_atalho(caminho: str) -> None:
    os.startfile(caminho)  # type: ignore[attr-defined]  # noqa: S606 - atalho do próprio menu Iniciar


# ------------------------------------------------------------------ o preset
class _Montagem:
    def __init__(self, e: dict[str, Any]) -> None:
        self.e, self.d = e, get_desktop()
        self.alvo = escolher_monitor(self.d.monitors(), e["monitor"])
        self.frente = self.d.foreground()

    def por(self, w: Window, rect: Rect) -> None:
        """Leva a janela ao monitor do preset; se já está lá à vista, não mexe."""
        if w.monitor == self.alvo.index and not w.minimized:
            return
        self.d.place_quiet(w.hwnd, rect)

    def abrir(self, nome: str, acao, serve, rect: Rect) -> Optional[Window]:
        """Abre, espera a janela nova, leva ao lugar e devolve o foco a quem estava com ele."""
        if jogo_na_frente():
            modo_gamer.anotar_falha(f"não abri {nome} para não tirar o jogo da frente")
            return None
        antes = {w.hwnd for w in self.d.windows()}
        try:
            acao()
        except Exception:  # noqa: BLE001
            log.exception("Modo Gamer: %s não abriu", nome)
            modo_gamer.anotar_falha(f"não consegui abrir {nome}")
            return None
        nova, fim = None, time.monotonic() + ESPERA_S
        while nova is None and time.monotonic() < fim:
            time.sleep(0.4)
            nova = next((w for w in self.d.windows() if w.hwnd not in antes and serve(w)), None)
        if nova is None:
            modo_gamer.anotar_falha(f"{nome}: demorou demais para abrir")
        else:
            self.d.place_quiet(nova.hwnd, rect)
        if self.frente and self.d.foreground() != self.frente and not jogo_na_frente():
            self.d.focus(self.frente)
        return nova

    def navegador(self, rect: Rect) -> None:
        janelas = [w for w in self.d.windows() if w.process.lower() in NAVEGADORES and "jarvis" not in w.title.lower()]
        abertas = ler_guias([w.hwnd for w in janelas])
        if abertas is None:  # sem conferir, abrir de novo poderia duplicar
            modo_gamer.anotar_falha("não consegui conferir as guias do navegador, então não abri nenhuma")
            return
        achadas, faltam = casar(self.e["guias"], abertas)
        for w in janelas:
            if w.hwnd in achadas.values():
                self.por(w, rect)
        if not faltam:
            return
        nomes = " e ".join(nome_do_site(u).capitalize() for u in faltam)
        exe = _navegador()
        if not exe:
            modo_gamer.anotar_falha(f"não achei o navegador para abrir {nomes}")
            return
        self.abrir(nomes, lambda: _abrir_navegador(exe, faltam), lambda w: w.process.lower() == os.path.basename(exe).lower(), rect)

    def spotify(self, rect: Rect) -> None:
        from modules import spotify

        def serve(w: Window) -> bool:
            return w.process.lower() == "spotify.exe"

        def ligar() -> None:
            if not spotify._launch_app():  # noqa: SLF001
                raise OSError("o Spotify não está instalado")

        w = next((w for w in self.d.windows() if serve(w)), None)
        if w:
            self.por(w, rect)
        elif not self.abrir("o Spotify", ligar, serve, rect):
            return
        if self.e["spotify"] == "tocando":
            try:
                spotify.play()
            except Exception:  # noqa: BLE001
                log.exception("Modo Gamer: o Spotify não tocou")
                modo_gamer.anotar_falha("o Spotify abriu, mas não tocou")

    def app(self, nome: str, rect: Rect) -> None:
        curto = nome.lower().replace(" ", "")

        def serve(w: Window) -> bool:
            return curto in w.process.lower().replace(" ", "") or curto in w.title.lower().replace(" ", "")

        w = next((w for w in self.d.windows() if serve(w) and w.process.lower() not in NAVEGADORES), None)
        if w:
            return self.por(w, rect)
        caminho = _achar_app(nome)
        if not caminho:
            return modo_gamer.anotar_falha(f"não achei o aplicativo {nome}")
        self.abrir(nome, lambda: _abrir_atalho(caminho), serve, rect)


def montar() -> bool:
    """Arruma o segundo monitor (bloqueante). False = não havia onde, ou outra montagem está em andamento."""
    if not _um_por_vez.acquire(blocking=False):
        return False
    try:
        e = modo_gamer.estado()
        m = _Montagem(e)
        if m.alvo is None:
            return False
        rect_nav, rect_spotify = lugares(m.alvo, bool(e["guias"]) and e["spotify"] != "nao")
        passos = [(m.navegador, (rect_nav,))] if e["guias"] else []
        passos += [(m.spotify, (rect_spotify,))] if e["spotify"] != "nao" else []
        passos += [(m.app, (nome, rect_nav)) for nome in e["apps"]]
        for passo, args in passos:
            if not modo_gamer.ligado():
                break  # o senhor saiu do modo no meio
            try:
                passo(*args)
            except Exception:  # noqa: BLE001 - um item com problema não impede os outros
                log.exception("Modo Gamer: um item do preset falhou")
                modo_gamer.anotar_falha("um item do preset não abriu")
        return True
    finally:
        _um_por_vez.release()
