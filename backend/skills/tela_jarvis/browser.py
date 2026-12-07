"""V9.6.2: o navegador da tela do JARVIS (Chrome ou Edge pelo protocolo de depuração, só em 127.0.0.1).

É um navegador SEPARADO dos outros dois:
- do perfil pessoal do senhor (nada de senhas, cookies ou extensões dele);
- do navegador das macros (`skills/navegador`, porta 9222, onde o senhor pode ter entrado em sites).
Perfil próprio em data/chrome_jarvis_tela, porta 9223, gerenciador de senhas e preenchimento automático desligados.
Fica aberto e é reaproveitado a cada pesquisa (não abre e fecha). Tudo aqui é síncrono e com prazo curto: as skills
chamam por asyncio.to_thread.
"""
from __future__ import annotations

import json
import logging
import subprocess
import time
from typing import Optional
from urllib.parse import quote

import requests

from config import settings
from core import safe_io
from skills.navegador import cdp

log = logging.getLogger("jarvis.skills.tela_jarvis")

HOST = "127.0.0.1"
PORT = 9223
HTTP_TIMEOUT_S = 2.0
LAUNCH_TIMEOUT_S = 12.0
PROFILE_DIR = settings.DATA_DIR / "chrome_jarvis_tela"
SESSION_TTL_S = 30 * 60  # "volta", "rola"... só valem até meia hora depois do último uso da tela
BrowserError = cdp.BrowserError

# Preferências do perfil gravadas antes da primeira abertura: sem gerenciador de senhas, sem preencher cartão/endereço
_PROFILE_PREFS = {
    "credentials_enable_service": False,
    "profile": {"password_manager_enabled": False, "default_content_setting_values": {"notifications": 2,
                                                                                       "geolocation": 2}},
    "autofill": {"profile_enabled": False, "credit_card_enabled": False, "enabled": False},
    "browser": {"has_seen_welcome_page": True},
}

# Estado da conversa com a tela (em memória; morre com o backend, como a própria janela)
SESSION: dict = {"open": False, "last_use": 0.0, "pid": None, "query": "", "results": [], "result_tabs": {},
                 "search_tab": None, "focus": [], "panel": None, "pending_show": 0.0, "close_at": 0.0}


def _url(path: str) -> str:
    return f"http://{HOST}:{PORT}{path}"


def touch() -> None:
    SESSION["open"] = True
    SESSION["last_use"] = time.monotonic()


def session_active() -> bool:
    """Sem rede (roda dentro do reconhecedor de frases): só o que a memória sabe.

    V9.6.2: vale também logo depois de a tela fechar sozinha no fim da pesquisa (os resultados ficam guardados), para
    "abre o segundo resultado" reabrir a tela em vez de cair em outra função."""
    recent = time.monotonic() - SESSION["last_use"] < SESSION_TTL_S
    return recent and (bool(SESSION["open"]) or bool(SESSION["results"]))


def forget() -> None:
    SESSION.update(open=False, last_use=0.0, query="", results=[], result_tabs={}, search_tab=None, focus=[],
                   panel=None, pending_show=0.0, close_at=0.0)


def focused_tab() -> Optional[dict]:
    """A aba que o JARVIS mostrou por último (a que "essa página" quer dizer)."""
    try:
        open_tabs = {t["id"]: t for t in tabs()}
    except BrowserError:
        return None
    for tab_id in reversed(SESSION["focus"]):
        if tab_id in open_tabs:
            return open_tabs[tab_id]
    return next(iter(open_tabs.values()), None)


def set_focus(tab_id: str) -> None:
    focus = [t for t in SESSION["focus"] if t != tab_id] + [tab_id]
    SESSION["focus"] = focus[-12:]


# ------------------------------------------------------------------ HTTP do CDP
def available() -> bool:
    try:
        return requests.get(_url("/json/version"), timeout=HTTP_TIMEOUT_S).ok
    except requests.RequestException:
        return False


def tabs() -> list[dict]:
    try:
        data = requests.get(_url("/json/list"), timeout=HTTP_TIMEOUT_S).json()
    except (requests.RequestException, ValueError) as exc:
        raise BrowserError("A tela do JARVIS está fechada, senhor.") from exc
    return [t for t in data if t.get("type") == "page"]


def open_tab(url: str, background: bool = False) -> dict:
    """Aba nova. background=True (V9.6.2): o senhor está usando a tela; a aba nasce atrás, sem trazer a janela."""
    if background:
        return _open_background(url)
    path = "/json/new?" + quote(url, safe=":/?&=#%+@,;~")
    try:
        r = requests.put(_url(path), timeout=HTTP_TIMEOUT_S)
        if not r.ok:  # Chrome antigo só aceita GET
            r = requests.get(_url(path), timeout=HTTP_TIMEOUT_S)
        r.raise_for_status()
        return r.json()
    except (requests.RequestException, ValueError) as exc:
        raise BrowserError("Não consegui abrir uma aba na tela do JARVIS, senhor.") from exc


def _open_background(url: str) -> dict:
    try:
        ver = requests.get(_url("/json/version"), timeout=HTTP_TIMEOUT_S).json()
        target = _send(ver["webSocketDebuggerUrl"], "Target.createTarget", {"url": url, "background": True})
    except (requests.RequestException, ValueError, KeyError, OSError, TimeoutError) as exc:
        raise BrowserError("Não consegui abrir uma aba na tela do JARVIS, senhor.") from exc
    tab_id = target.get("targetId", "")
    found = next((t for t in tabs() if t.get("id") == tab_id), None)
    return found or {"id": tab_id, "type": "page", "url": url,
                     "webSocketDebuggerUrl": f"ws://{HOST}:{PORT}/devtools/page/{tab_id}"}


def activate(tab_id: str) -> None:
    requests.get(_url(f"/json/activate/{quote(tab_id)}"), timeout=HTTP_TIMEOUT_S)
    set_focus(tab_id)


def close_tab(tab_id: str) -> None:
    requests.get(_url(f"/json/close/{quote(tab_id)}"), timeout=HTTP_TIMEOUT_S)


def _send(ws_url: str, method: str, params: Optional[dict] = None, timeout: float = 5.0) -> dict:
    """Um comando CDP avulso (abre, manda, espera a resposta com prazo, fecha)."""
    from websockets.sync.client import connect

    with connect(ws_url, open_timeout=3, close_timeout=1, max_size=4 * 1024 * 1024) as ws:
        ws.send(json.dumps({"id": 1, "method": method, "params": params or {}}))
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError(f"{method} sem resposta")
            msg = json.loads(ws.recv(timeout=left))
            if msg.get("id") == 1:
                if "error" in msg:
                    raise BrowserError("O navegador do JARVIS recusou o passo, senhor.")
                return msg.get("result", {})


def navigate(tab: dict, url: str) -> None:
    ws_url = tab.get("webSocketDebuggerUrl")
    if not ws_url:
        raise BrowserError("Essa aba está ocupada por outra ferramenta, senhor.")
    _send(ws_url, "Page.navigate", {"url": url})


def evaluate(tab: dict, expression: str, timeout: float = 8.0):
    return cdp.evaluate(tab, expression, timeout=timeout)


def wait_ready(tab: dict, limit: float = 10.0, away_from: str = "about:blank") -> bool:
    """Espera a página carregar (com prazo). False = não carregou a tempo.

    V9.6.2: só vale quando o endereço já saiu de `away_from` (a aba nova nasce em about:blank e a navegação de uma
    aba reaproveitada começa com a página antiga ainda "complete"; antes, os dois casos pareciam prontos cedo demais)."""
    from skills.tela_jarvis.leitura import JS_READY

    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        try:
            state, _, href = str(evaluate(tab, JS_READY, timeout=2) or "").partition("|")
            if state in ("complete", "interactive") and href and href != away_from:
                return True
        except (BrowserError, TimeoutError, OSError):
            pass  # página trocando; tenta de novo até o prazo
        time.sleep(0.3)
    return False


def page_down(tab: dict) -> bool:
    """A página caiu? (endereço que não responde vira a página de erro do Chrome)."""
    try:
        href = str(evaluate(tab, "location.href", timeout=3) or "")
    except (BrowserError, TimeoutError, OSError):
        return True
    return href.startswith(("chrome-error://", "edge-error://")) or href in ("", "about:blank")


def close_browser(keep_results: bool = False) -> None:
    """Fecha a janela inteira do navegador do JARVIS (Browser.close).

    keep_results=True (V9.6.2, fim da pesquisa): libera o monitor mas guarda pergunta, resultados e painel, para
    "abre o segundo resultado" reabrir a tela logo depois."""
    try:
        ver = requests.get(_url("/json/version"), timeout=HTTP_TIMEOUT_S).json()
        _send(ver["webSocketDebuggerUrl"], "Browser.close", timeout=3)
    except (requests.RequestException, ValueError, KeyError, OSError, TimeoutError, BrowserError):
        log.info("Tela do JARVIS: Browser.close não respondeu (provavelmente já fechou)")
    after_close(keep_results)


def after_close(keep_results: bool) -> None:
    if keep_results:
        SESSION.update(open=False, result_tabs={}, search_tab=None, focus=[], pending_show=0.0, close_at=0.0)
    else:
        forget()


# ------------------------------------------------------------------ abrir
def _prepare_profile() -> None:
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    prefs = PROFILE_DIR / "Default" / "Preferences"
    if not prefs.exists():
        prefs.parent.mkdir(parents=True, exist_ok=True)
        safe_io.write_json(prefs, _PROFILE_PREFS)


def launch(url: str = "about:blank", minimized: bool = False) -> None:
    exe = cdp.find_browser()
    if not exe:
        raise BrowserError("Não achei o Chrome nem o Edge instalados, senhor.")
    _prepare_profile()
    args = [exe, f"--remote-debugging-port={PORT}", f"--user-data-dir={PROFILE_DIR}", "--no-first-run",
            "--no-default-browser-check", "--disable-sync", "--disable-extensions", "--disable-notifications",
            "--deny-permission-prompts", "--new-window", *(["--start-minimized"] if minimized else []), url]
    proc = subprocess.Popen(args, close_fds=True, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))  # noqa: S603
    SESSION["pid"] = proc.pid
    deadline = time.monotonic() + LAUNCH_TIMEOUT_S
    while time.monotonic() < deadline:
        if available():
            return
        time.sleep(0.4)
    raise BrowserError("O navegador do JARVIS abriu, mas não respondeu a tempo, senhor.")


def ensure(minimized: bool = False) -> bool:
    """Liga o navegador do JARVIS se precisar. True = acabou de abrir (a janela ainda vai ser posicionada).

    minimized=True (V9.6.2): o senhor está usando a tela do JARVIS; abre minimizado, sem roubar o foco."""
    if available():
        touch()
        return False
    SESSION.update(search_tab=None, result_tabs={}, focus=[])
    launch(minimized=minimized)
    touch()
    return True


def pids() -> set[int]:
    """O processo principal do navegador do JARVIS (dono das janelas). Procura pela porta se o backend religou."""
    import psutil

    found: set[int] = set()
    pid = SESSION.get("pid")
    if pid and psutil.pid_exists(pid):
        found.add(pid)
    try:
        for proc in psutil.process_iter(["pid", "name", "cmdline"]):
            cmd = proc.info.get("cmdline") or []
            if any(a == f"--remote-debugging-port={PORT}" for a in cmd) and not any(a.startswith("--type=") for a in cmd):
                found.add(proc.info["pid"])
    except (psutil.Error, OSError):
        log.exception("Tela do JARVIS: não consegui listar os processos")
    return found
