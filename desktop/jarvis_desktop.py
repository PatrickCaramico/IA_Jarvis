"""V8.0: o app do JARVIS para Windows (ideia 6, Modo Desk).

- Janela própria com o Modo Desk (sem barra do navegador).
- A ILHA: uma barrinha sempre visível no topo da tela (avatar, hora, música e respostas).
  V8.1.3: o app abre SÓ com a ilha; a janela do JARVIS aparece quando você clica na ilha (ABRIR JARVIS ou dois
  cliques) e, ao fechar no X, volta a esconder (a ilha continua). Para sair de vez: ⏻ SAIR na ilha.
- Tecla de atalho para falar com o JARVIS de qualquer lugar (PageDown por padrão; muda em Configurações › Ilha).
- Se o JARVIS não estiver rodando, liga sozinho (Iniciar-JARVIS.bat site, sem abrir o navegador).

O JARVIS de sempre continua por trás (mesmos dados, voz e celular): o app é só a "casa" dele no Windows.
V8.1.1: instalado pelo Gerar-App-Windows.bat como um atalho "JARVIS" que abre este arquivo com o pythonw.exe
oficial (assinado). Antes era um JARVIS.exe do PyInstaller, que o McAfee acusava como vírus (falso positivo).
V9.6.2 (pedido do usuário): "--bloqueio" (ao entrar no Windows, scripts/ligar_jarvis.py) abre também a janela grande,
que mostra a tela de bloqueio (o backend sobe bloqueado). E o X da janela, que só esconde, não pode mais segurar o
desligamento do Windows: com o PC desligando, a janela fecha de verdade. A fala "Sistema desligando, senhor" é do
backend (backend/modules/ligar_desligar.py), com ou sem o app aberto.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple

try:  # gerado pelo build (pasta do JARVIS neste PC e versão)
    from _build_info import JARVIS_ROOT, VERSION  # type: ignore
except Exception:  # noqa: BLE001 - rodando direto do código
    JARVIS_ROOT = str(Path(__file__).resolve().parent.parent)
    VERSION = "dev"

LOG_DIR = Path(os.getenv("APPDATA", ".")) / "JARVIS"
log = logging.getLogger("jarvis.app")

API = "http://127.0.0.1:8000"
FRONT = "http://127.0.0.1:5173"
ISLAND_SIZES = {"pequena": (340, 52), "media": (420, 60), "grande": (500, 70)}  # V8.6.2: maior (avatar bem visível)
HIDE_DELAY_S = 1.4  # V8.7.0: ilha escondida: some esse tempo depois que o mouse sai dela
REVEAL_SIDE_PX = 160  # quanto além das pontas da ilha o mouse no topo da tela ainda a chama
POKE_ZONE_PX = 64  # V8.6.2: o avatar na ponta esquerda da pílula: cliques ali são cutucadas (não abrem a janela grande)
ISLAND_OPEN_H = 120  # altura quando mostra uma resposta
# V8.1.2: modos da ilha (como a "ilha dinâmica"): mini (pílula), resposta (cresce com o texto) e cartão (ao clicar)
ISLAND_MODES = {"mini": (0, 0), "resposta": (80, ISLAND_OPEN_H), "cartao": (180, 210), "painel": (0, 0)}
# V8.3.0 (ideia 9): "painel" = os menus abertos na própria ilha (tamanho fixo, cresce para baixo)
ISLAND_PANEL = (980, 600)  # V8.4.1: o app inteiro (Modo Desk) dentro da ilha, como no vídeo
# V8.5.0: tamanhos do painel aberto (Configurações › Ilha)
PANEL_SIZES = {"compacto": (860, 540), "medio": ISLAND_PANEL, "grande": (1200, 740)}
DUVIDA_S = 3.0  # V9.6.8: a página pergunta a cada 1,2 s: logo depois de gravar, o que ela traz pode ser de antes
CONFERE_VEZES = 20  # perguntas sem resposta antes de desistir (cerca de 6 min, com espera crescente)
DRAG_PX = 6  # arrastar: depois de mover o mouse isso com o botão apertado (senão é um clique)
BAR_H = 40  # altura (px da página) da barra de cima do painel aberto, por onde se arrasta
# teclas para o RegisterHotKey (códigos virtuais do Windows)
VK = {"PageDown": 0x22, "F9": 0x78, "Ctrl+Space": 0x20}
MOD_CONTROL, MOD_NOREPEAT = 0x0002, 0x4000
# o backend reconhece o app pelo "JarvisDesktop/" (a janela não ouve pelo navegador: o ouvido do PC atende)
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 "
              "Safari/537.36 Edg/130.0.0.0 JarvisDesktop/" + str(VERSION))


def patch_json(url: str, body: dict, timeout: float = 4) -> str:
    """PATCH no JARVIS deste PC (só 127.0.0.1). "" = guardou; "recusada" = ele disse não (409); "falhou" = não chegou ou deu erro."""
    try:
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="PATCH",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - só 127.0.0.1
            return "" if 200 <= r.status < 300 else "falhou"
    except Exception as exc:  # noqa: BLE001
        log.info("não consegui salvar a posição da ilha: %s", exc)
        return "recusada" if getattr(exc, "code", 0) == 409 else "falhou"


def get_json(url: str, timeout: float = 2.5) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310 - só 127.0.0.1
            return json.loads(r.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None


def jarvis_up() -> bool:
    return bool(get_json(f"{API}/api/health")) and bool(_front_up())


def _front_up() -> bool:
    try:
        with urllib.request.urlopen(FRONT + "/", timeout=2.5) as r:  # noqa: S310
            return r.status < 500
    except Exception:  # noqa: BLE001
        return False


def start_jarvis(root: str = JARVIS_ROOT) -> bool:
    """Liga o JARVIS (sem abrir o navegador) e espera até 60 s."""
    bat = Path(root) / "Iniciar-JARVIS.bat"
    if not bat.exists():
        return False
    # V8.1.1: janela visível (minimizada), nada escondido: processo oculto é o que antivírus vigiam
    info = None
    if hasattr(subprocess, "STARTUPINFO"):
        info = subprocess.STARTUPINFO()
        info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        info.wShowWindow = 7  # SW_SHOWMINNOACTIVE
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen(["cmd.exe", "/c", str(bat), "site"], cwd=str(bat.parent), creationflags=flags, startupinfo=info)  # noqa: S603,S607
    for _ in range(60):
        if jarvis_up():
            return True
        time.sleep(1)
    return False


def island_position(screen_w: int, size: str, mode: str = "mini", pos: float = 0.5,
                    panel: str = "medio") -> tuple[int, int, int, int]:
    """(x, y, largura, altura) da ilha no topo da tela. `pos` (0..1): onde fica o MEIO da ilha na largura da tela
    (0,5 = centro; V8.4.1: você arrasta para os lados e ela lembra). Nunca sai da tela."""
    w, h = ISLAND_SIZES.get(size, ISLAND_SIZES["media"])
    if mode == "painel":
        pw, ph = PANEL_SIZES.get(panel, ISLAND_PANEL)
        w, h = min(max(w, pw), max(screen_w - 12, 300)), ph
    else:
        extra_w, open_h = ISLAND_MODES.get(mode, ISLAND_MODES["mini"])
        w, h = w + extra_w, max(h, open_h)
    pos = min(1.0, max(0.0, float(pos if pos is not None else 0.5)))
    x = round(pos * screen_w - w / 2)
    return (max(0, min(x, screen_w - w)), 6, w, h)


def hidden_y(h: int) -> int:
    """V8.7.0: posição (y) da ilha escondida: inteira acima da tela."""
    return -(int(h) + 6)


def should_reveal(cursor: tuple[int, int], island_cx: float, island_w: float, scale: float = 1.0) -> bool:
    """O mouse encostou no topo da tela, na altura da ilha (com uma folga para os lados)?"""
    x, y = cursor
    return y <= 2 and abs(x - island_cx) <= island_w / 2 + REVEAL_SIDE_PX * scale


# ------------------------------------------------------------------ V9.6.8: a ilha em qualquer monitor
# Antes ela só conhecia a largura da tela principal. As contas aqui são em pixels de verdade, os mesmos em todos os
# monitores (veja `pixels_reais`): a tela da esquerda tem x negativo, e cada uma tem a sua escala.
MARGEM_TOPO = 6
CONFERE_TELAS_S = 1.0
RELE_TELAS_S = 10.0
MOSTRA_AO_TROCAR_S = 3.0  # trocou de tela por comando ou porque um monitor sumiu: fica à vista esse tempo


class Tela(NamedTuple):
    id: str  # do aparelho (modelo e porta): o mesmo depois de desligar e ligar
    x: int
    y: int
    w: int
    h: int
    ax: int  # área de trabalho: sem a barra de tarefas
    ay: int
    aw: int
    ah: int
    dpi: int = 96
    principal: bool = False


def tela_escolhida(telas: list[Tela], escolhida: str) -> Tela | None:
    """O monitor escolhido; desligado ou desconectado, o principal (a escolha continua guardada para quando ele voltar)."""
    return next((t for t in telas if escolhida and t.id == escolhida), None) or next((t for t in telas if t.principal), telas[0] if telas else None)


def id_serve(telas: list[Tela], tela: Tela | None) -> bool:
    """Dá para guardar a escolha deste monitor? Sem identidade, ou com a mesma de outro, ela apontaria para o lugar errado."""
    return bool(tela and tela.id) and sum(t.id == tela.id for t in telas) == 1


def virou_arraste(desceu: tuple[int, int], agora: tuple[int, int], mudou_de_tela: bool) -> bool:
    """Botão apertado: já é arraste ou ainda é um clique? Rente à fronteira, 1 pixel troca de monitor: só isso não é arraste.
    Entre monitores um em cima do outro, vale o quanto andou para cima ou para baixo."""
    return abs(agora[0] - desceu[0]) > DRAG_PX or (mudou_de_tela and abs(agora[1] - desceu[1]) > DRAG_PX)


def tela_do_ponto(telas: list[Tela], x: int, y: int) -> Tela | None:
    """O monitor onde o ponto está; fora de todos (monitores de alturas diferentes), o mais perto."""
    def longe(t: Tela) -> int:
        return max(t.x - x, x - (t.x + t.w - 1), 0) + max(t.y - y, y - (t.y + t.h - 1), 0)
    return min(telas, key=longe) if telas else None


def lugar_na_tela(tela: Tela, dpi_app: int, size: str, mode: str, pos: float, panel: str) -> tuple[int, int, int, int]:
    """(x, y, largura, altura) da ilha nesse monitor: mesmo tamanho aparente em qualquer escala, dentro da área de trabalho."""
    k = tela.dpi / (dpi_app or 96)
    x, y, w, h = island_position(int(tela.aw / k), size, mode, pos, panel)
    w, h = min(round(w * k), tela.aw), min(round(h * k), tela.ah - 2 * MARGEM_TOPO)
    x = tela.ax + max(0, min(round(x * k), tela.aw - w))
    return x, tela.ay + round(y * k), w, h


def lugar_arrastando(tela: Tela, cursor_x: int, fracao: float, w: int) -> int:
    """x da ilha com o mouse segurando o mesmo ponto dela (`fracao` da largura), sem sair desse monitor."""
    return max(tela.ax, min(round(cursor_x - fracao * w), tela.ax + tela.aw - w))


def lugar_solto(tela: Tela, dpi_app: int, size: str, mode: str, panel: str, cursor_x: int, fracao: float) -> tuple[int, int, int, int]:
    """Onde ela pousa ao ser largada: já no tamanho deste monitor, com o mouse no mesmo ponto dela."""
    _x, y, w, h = lugar_na_tela(tela, dpi_app, size, mode, 0.5, panel)
    return lugar_arrastando(tela, cursor_x, fracao, w), y, w, h


def y_escondida(tela: Tela, h: int) -> int:
    """Logo acima do monitor (com a barra de tarefas no alto, também acima dela)."""
    return tela.y + hidden_y(h)


def aparece_em_outra(telas: list[Tela], tela: Tela, x: int, w: int, h: int) -> bool:
    """Subir para se esconder cairia dentro de outro monitor (o que fica em cima)? Aí a janela some, em vez de subir."""
    y = y_escondida(tela, h)
    return any(t.id != tela.id and x < t.x + t.w and x + w > t.x and y < t.y + t.h and y + h > t.y for t in telas)


@contextmanager
def pixels_reais():
    """Nesta thread, o Windows fala em pixels de verdade em todos os monitores. Sem isto ele converte as medidas dos
    monitores de outra escala: a tela de 1920 à esquerda da de 125% aparecia para o app como 2400 de largura."""
    if sys.platform != "win32":
        yield
        return
    import ctypes

    antes, u = None, ctypes.WinDLL("user32")
    try:
        u.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        u.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        antes = u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
    except AttributeError:
        log.info("Windows antigo: sem pixels reais por monitor")
    try:
        yield
    finally:
        if antes:
            u.SetThreadDpiAwarenessContext(ctypes.c_void_p(antes))


def id_do_monitor(caminho: str, aparelho: str) -> str:
    """"\\\\?\\DISPLAY#GSM5B7F#5&1a&0&UID4353#{...}" -> "GSM5B7F#5&1a&0&UID4353". O "DISPLAY2" troca de dono quando se
    religa um monitor. A mesma regra está em backend/skills/workspace/desktop.py (há teste)."""
    partes = (caminho or "").split("#")
    return f"{partes[1]}#{partes[2]}" if len(partes) >= 3 else aparelho


def ler_telas() -> list[Tela]:
    """Os monitores ligados agora. Lista vazia fora do Windows ou se a leitura falhar."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes as wt

    class INFO(ctypes.Structure):
        _fields_ = [("cb", wt.DWORD), ("m", wt.RECT), ("a", wt.RECT), ("flags", wt.DWORD), ("nome", wt.WCHAR * 32)]

    class DD(ctypes.Structure):
        _fields_ = [("cb", wt.DWORD), ("nome", wt.WCHAR * 32), ("texto", wt.WCHAR * 128), ("flags", wt.DWORD),
                    ("id", wt.WCHAR * 128), ("chave", wt.WCHAR * 128)]

    u, achadas = ctypes.WinDLL("user32"), []
    u.GetMonitorInfoW.argtypes = [wt.HMONITOR, ctypes.c_void_p]

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)
    def cada(hmon, _hdc, _rect, _lp):
        i, dd, dpi, _y = INFO(), DD(), wt.UINT(96), wt.UINT(96)
        i.cb, dd.cb = ctypes.sizeof(INFO), ctypes.sizeof(DD)
        if not u.GetMonitorInfoW(hmon, ctypes.byref(i)):
            return True
        try:
            ctypes.WinDLL("shcore").GetDpiForMonitor(wt.HMONITOR(hmon), 0, ctypes.byref(dpi), ctypes.byref(_y))
        except (OSError, AttributeError):  # Windows antigo: uma escala só
            dpi.value = 96
        u.EnumDisplayDevicesW(i.nome, 0, ctypes.byref(dd), 1)  # EDD_GET_DEVICE_INTERFACE_NAME
        m, a = i.m, i.a
        achadas.append(Tela(id_do_monitor(dd.id, i.nome), m.left, m.top, m.right - m.left, m.bottom - m.top,
                            a.left, a.top, a.right - a.left, a.bottom - a.top, dpi.value or 96, bool(i.flags & 1)))
        return True

    with pixels_reais():
        u.EnumDisplayMonitors(None, None, cada, 0)
    return achadas


def sinal_das_telas() -> tuple:
    """Muda quando um monitor liga, desliga, troca de resolução ou vira o principal, e quando a barra de tarefas do principal anda. Custa quase nada; a `ler_telas` a cada segundo dobrava o que
    a ilha gasta parada."""
    if sys.platform != "win32":
        return ()
    import ctypes
    from ctypes import wintypes

    u, area = ctypes.WinDLL("user32"), wintypes.RECT()
    u.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0)  # SPI_GETWORKAREA: a tela principal sem a barra de tarefas
    return (*(u.GetSystemMetrics(i) for i in (0, 1, 76, 77, 78, 79, 80)),  # principal, área de todos e quantos são
            area.left, area.top, area.right, area.bottom)


def center_fraction(win_x: int, win_w: int, screen_w: int) -> float:
    """Onde está o meio da ilha (0..1) na largura da tela."""
    if screen_w <= 0:
        return 0.5
    return round(min(1.0, max(0.0, (win_x + win_w / 2) / screen_w)), 4)


def island_radius(mode: str, height: int) -> int:
    """Raio do recorte: pílula inteira no modo mini; cantos arredondados quando abre."""
    if mode == "mini":
        return height
    return 28 if mode == "painel" else 44


ISLAND_TITLE = "Ilha do JARVIS"
PACMAN_TITLE = "Pac-Man do JARVIS"  # V8.6.0: a janelinha do avatar que corre atrás do mouse
PACMAN_SIZE = 120
PACMAN_MAX_CHASE_S = 12  # corre no máximo isso (depois "alcança" de qualquer jeito)
PACMAN_CHEW_S = 2.6  # mastigando o mouse
PACMAN_FRAME_S = 0.015


def _user32():
    """user32 com os tipos certos (HWND de 64 bits não pode virar int de 32)."""
    import ctypes
    from ctypes import wintypes

    u = ctypes.WinDLL("user32", use_last_error=True)
    u.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    u.FindWindowW.restype = wintypes.HWND
    u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.WindowFromPoint.argtypes = [wintypes.POINT]
    u.WindowFromPoint.restype = wintypes.HWND
    u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    u.GetAncestor.restype = wintypes.HWND
    u.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HANDLE, wintypes.BOOL]
    u.GetDpiForWindow.argtypes = [wintypes.HWND]
    u.GetDpiForWindow.restype = wintypes.UINT
    u.SetForegroundWindow.argtypes = [wintypes.HWND]
    u.GetForegroundWindow.restype = wintypes.HWND
    u.IsWindow.argtypes = [wintypes.HWND]
    u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    return u


def por_janela(hwnd: int, x: int, y: int, w: int, h: int) -> None:
    """Lugar e tamanho em pixels de verdade (chame dentro de `pixels_reais`), sem tirar o foco de ninguém."""
    import ctypes
    from ctypes import wintypes

    u = _user32()
    u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
    u.SetWindowPos(hwnd, None, x, y, w, h, 0x0004 | 0x0010)  # SWP_NOZORDER | SWP_NOACTIVATE


def mostrar_janela(hwnd: int, mostra: bool) -> None:
    if sys.platform == "win32" and hwnd:
        _user32().ShowWindow(hwnd, 8 if mostra else 0)  # SW_SHOWNA (sem pegar o foco) | SW_HIDE


def escala_do_app(hwnd: int, telas: list[Tela]) -> int:
    """A escala (dpi) em que o Windows desenha as janelas deste processo: a do monitor principal quando ele abriu. Só a janela
    sabe dizer: antes de ela existir o Windows responde sempre 96 (a ilha nascia 25% maior na tela de 125%)."""
    try:
        dpi = int(_user32().GetDpiForWindow(hwnd)) if sys.platform == "win32" and hwnd else 0
    except AttributeError:  # Windows antigo
        dpi = 0
    return dpi or next((t.dpi for t in telas if t.principal), 96)


def focus_window(hwnd: int) -> bool:
    """V8.3.0: traz a ilha para a frente com o foco do teclado (para digitar nos menus).

    V8.3.2: o Windows só deixa pegar o foco quem está "ligado" à janela da frente; aqui a ilha se liga
    por um instante à fila de entrada dela (AttachThreadInput), pega o foco e se solta. Antes apertava o Alt
    de mentira, o que podia abrir o menu do programa que estava na frente."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        import ctypes
        from ctypes import wintypes

        u = _user32()
        k32 = ctypes.WinDLL("kernel32")
        fg = u.GetForegroundWindow()
        if int(fg or 0) == hwnd:
            return True
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        u.BringWindowToTop.argtypes = [wintypes.HWND]
        u.SetFocus.argtypes = [wintypes.HWND]
        mine = k32.GetCurrentThreadId()
        other = u.GetWindowThreadProcessId(fg, None) if fg else 0
        attached = bool(other and other != mine and u.AttachThreadInput(mine, other, True))
        try:
            u.BringWindowToTop(hwnd)
            ok = bool(u.SetForegroundWindow(hwnd))
        finally:
            if attached:
                u.AttachThreadInput(mine, other, False)
        return ok
    except Exception as exc:  # noqa: BLE001
        log.info("foco na ilha falhou: %s", exc)
        return False


def copy_to_clipboard(text: str) -> bool:
    """V8.3.0: copia um texto pela área de transferência do Windows (a ilha sem foco não consegue pelo navegador)."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    data = (str(text) + "\0").encode("utf-16-le")
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u = ctypes.WinDLL("user32", use_last_error=True)
    k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    k32.GlobalAlloc.restype = wintypes.HGLOBAL
    k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    u.OpenClipboard.argtypes = [wintypes.HWND]
    u.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    u.SetClipboardData.restype = wintypes.HANDLE
    if not u.OpenClipboard(None):
        return False
    try:
        u.EmptyClipboard()
        h = k32.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
        if not h:
            return False
        ptr = k32.GlobalLock(h)
        if not ptr:
            return False
        ctypes.memmove(ptr, data, len(data))
        k32.GlobalUnlock(h)
        return bool(u.SetClipboardData(13, h))  # CF_UNICODETEXT
    finally:
        u.CloseClipboard()


def island_hwnd(window=None) -> int:  # noqa: ARG001 - "window" fica por compatibilidade com quem chama
    """V8.1.4: acha a janela da ilha pelo título (Win32 puro, funciona de qualquer thread).

    V9.5.9: só pelo título. Antes, se a ilha ainda não tinha sido criada, caía no Handle do .NET da janela (o "native"
    do pywebview): lê-lo obriga o .NET a criar a janela FORA da thread da interface, e as threads de vigia (cliques, esconder) chamam isto
    a cada ~30 ms desde a abertura. Em cerca de 2 de cada 5 aberturas o app travava inteiro: a ilha nunca aparecia,
    a janela principal começa escondida, e o app ficava aberto sem nenhuma janela (nada na barra de tarefas).
    Sem a ilha ainda, devolve 0 e quem chamou tenta de novo no próximo ciclo."""
    try:
        h = _user32().FindWindowW(None, ISLAND_TITLE)
        return int(h) if h else 0
    except Exception as exc:  # noqa: BLE001
        log.info("FindWindow falhou: %s", exc)
        return 0


# V9.5.9: identidade própria na barra de tarefas. O app roda no pythonw.exe: sem isto, o Windows agrupava as janelas como
# "Python", com o ícone do Python (o pywebview usa o ícone do executável), e o JARVIS não era reconhecível ali.
APP_ID = "JARVIS.Assistente"
ICON_PATH = Path(__file__).with_name("jarvis.ico")  # gerado pelo Gerar-App-Windows.bat (scripts/desktop/build_exe.ps1)


def set_app_id(app_id: str = APP_ID) -> bool:
    """Dá ao processo um AppUserModelID próprio (antes de criar as janelas): a barra de tarefas trata o app como JARVIS."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        return ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(app_id)) == 0
    except Exception as exc:  # noqa: BLE001 - sem isto o app funciona igual, só agrupado como Python
        log.info("AppUserModelID não definido: %s", exc)
        return False


def own_window(title: str) -> int:
    """A janela de topo DESTE processo com esse título (0 se não houver). Win32 puro, seguro em qualquer thread.
    Não usa FindWindow: outra janela do Windows também pode se chamar "JARVIS" (uma pasta aberta, por exemplo)."""
    if sys.platform != "win32":
        return 0
    try:
        import ctypes
        from ctypes import wintypes

        u = ctypes.WinDLL("user32")
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        me, found = os.getpid(), []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(hwnd, _):
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == me:
                buf = ctypes.create_unicode_buffer(256)
                u.GetWindowTextW(hwnd, buf, 256)
                if buf.value == title:
                    found.append(int(hwnd))
                    return False
            return True

        u.EnumWindows(visit, 0)
        return found[0] if found else 0
    except Exception as exc:  # noqa: BLE001
        log.info("procurar a janela %r falhou: %s", title, exc)
        return 0


def set_window_icon(title: str, path: Path = ICON_PATH) -> bool:
    """Põe o ícone do JARVIS na janela (barra de tarefas e Alt+Tab). Sem o .ico (app instalado antes), fica o do Python."""
    if sys.platform != "win32" or not path.is_file():
        return False
    hwnd = own_window(title)
    if not hwnd:
        return False
    try:
        import ctypes
        from ctypes import wintypes

        u = ctypes.WinDLL("user32")
        u.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u.LoadImageW.restype = wintypes.HANDLE
        u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        ok = False
        # (ICON_BIG = 1 com SM_CXICON/SM_CYICON) e (ICON_SMALL = 0 com SM_CXSMICON/SM_CYSMICON)
        for kind, mx, my in ((1, 11, 12), (0, 49, 50)):
            icon = u.LoadImageW(None, str(path), 1, u.GetSystemMetrics(mx), u.GetSystemMetrics(my), 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
            if icon:  # PostMessage (não SendMessage): não espera a thread da interface
                ok = bool(u.PostMessageW(hwnd, 0x0080, kind, icon)) or ok  # WM_SETICON
        return ok
    except Exception as exc:  # noqa: BLE001
        log.info("ícone da janela %r falhou: %s", title, exc)
        return False


# V9.6.2: cantos da ilha pelo próprio Windows 11 (DWM). O recorte (SetWindowRgn) deixava uma borda BRANCA em volta da
# pílula: o WebView2 desenha por outra camada (DirectComposition) e o Windows pintava de branco a parte cortada. Testado
# no PC do usuário (07/12/2026): com os cantos do DWM e sem a borda fina, a ilha fica limpa e o clique continua na ilha
# (a janela transparente do pywebview tirava o branco, mas deixava o clique atravessar a pílula, como na V8.1.2).
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWCP_ROUND = 2
DWMWA_COLOR_NONE = 0xFFFFFFFE
WIN11_BUILD = 22000


def windows_build() -> int:
    """Número da build do Windows (0 fora do Windows ou se não der para ler)."""
    if sys.platform != "win32":
        return 0
    try:
        return int(sys.getwindowsversion().build)
    except Exception:  # noqa: BLE001 - sem a build, fica com o recorte antigo
        return 0


def use_dwm_corners(build: int | None = None) -> bool:
    """Windows 11 em diante arredonda a janela pelo DWM; no 10 a ilha continua com o recorte."""
    return (windows_build() if build is None else build) >= WIN11_BUILD


def round_corners(hwnd, redondo: bool = True) -> bool:
    """V9.6.2: cantos arredondados do Windows 11 e sem a borda fina; tira o recorte antigo, se houver."""
    import ctypes

    try:
        dwm = ctypes.WinDLL("dwmapi")
        pref = ctypes.c_int(DWMWCP_ROUND if redondo else 1)  # 1 = DWMWCP_DONOTROUND
        ok = dwm.DwmSetWindowAttribute(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(pref), ctypes.sizeof(pref)) == 0
        color = ctypes.c_uint(DWMWA_COLOR_NONE)
        dwm.DwmSetWindowAttribute(hwnd, DWMWA_BORDER_COLOR, ctypes.byref(color), ctypes.sizeof(color))
        _user32().SetWindowRgn(hwnd, None, True)  # sem recorte: era ele que pintava a borda branca
        return ok
    except Exception as exc:  # noqa: BLE001 - sem os cantos a ilha continua funcionando (só fica retangular)
        log.info("cantos da ilha (DWM) falharam: %s", exc)
        return False


def shape_window(window, radius: int) -> bool:
    """Dá à ilha o formato arredondado. Windows 11: cantos do DWM (V9.6.2). Windows 10: recorta em pílula
    (SetWindowRgn). Devolve se conseguiu."""
    if sys.platform != "win32" or window is None:
        return False
    try:
        import ctypes
        from ctypes import wintypes

        hwnd = island_hwnd(window)
        if not hwnd:
            log.info("recorte da ilha: janela não encontrada")
            return False
        if use_dwm_corners():
            ok = round_corners(hwnd)
            log.info("cantos da ilha pelo Windows 11: %s", "ok" if ok else "falhou")
            return ok
        user32 = _user32()
        gdi32 = ctypes.WinDLL("gdi32")
        gdi32.CreateRoundRectRgn.restype = wintypes.HANDLE
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        w, h = rect.right - rect.left, rect.bottom - rect.top
        try:
            scale = (user32.GetDpiForWindow(hwnd) or 96) / 96
        except Exception:  # noqa: BLE001 - Windows antigo
            scale = 1
        r = min(int(radius * scale), h)
        # V8.6.2: o recorte fica 1 px para dentro: some o filete claro que aparecia na borda da pílula
        rgn = gdi32.CreateRoundRectRgn(1, 1, w, h, max(2, r - 2), max(2, r - 2))
        ok = bool(user32.SetWindowRgn(hwnd, rgn, True))
        log.info("recorte da ilha %sx%s raio %s: %s", w, h, r, "ok" if ok else "falhou")
        return ok
    except Exception as exc:  # noqa: BLE001 - sem recorte a ilha continua funcionando (só fica retangular)
        log.info("recorte da ilha falhou: %s", exc)
        return False


def windows_desligando() -> bool:
    """V9.6.2: o Windows está desligando ou reiniciando (GetSystemMetrics(SM_SHUTTINGDOWN))?"""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.user32.GetSystemMetrics(0x2000))
    except Exception:  # noqa: BLE001 - sem como perguntar: segue o comportamento de sempre
        return False


def abrir_no_bloqueio(argv: list[str]) -> bool:
    """V9.6.2: aberto ao entrar no Windows com a escolha "o app na tela de bloqueio"."""
    return "--bloqueio" in argv


def hotkey_spec(name: str) -> tuple[int, int]:
    """(modificadores, tecla) para o RegisterHotKey."""
    vk = VK.get(name, VK["PageDown"])
    mods = MOD_NOREPEAT | (MOD_CONTROL if name.startswith("Ctrl+") else 0)
    return mods, vk


SEM_IDENTIDADE = "O Windows não deixa distinguir essa tela. A ilha volta para onde estava."
NAO_GUARDOU = "Não consegui guardar o lugar da ilha. Ela pode voltar para onde estava."


class Bridge:
    """Funções que as páginas chamam pelo window.pywebview.api.

    V8.1.6: TODO o estado fica em atributos com "_" na frente. O pywebview publica para a página tudo o que é
    público aqui, entrando nos objetos (de forma recursiva): com as janelas guardadas em "main"/"island" ele
    varria os objetos .NET das janelas, travava ("Python não está respondendo") e a página ficava sem as funções
    (por isso a ilha não respondia ao clique). Só os métodos abaixo podem ser públicos.
    """

    def __init__(self) -> None:
        self._main = None
        self._island = None
        self._size = "media"
        self._mode = "mini"
        self._screen_w = 1920
        self._pos = 0.5  # V8.4.1: onde fica a ilha (0..1 na largura da tela)
        self._panel = "medio"  # V8.5.0: tamanho do painel aberto
        self._chaser = None  # V8.6.0: janela do modo Pac-Man
        self._live = False  # V9.6.2: True quando o laço do pywebview está rodando (main)
        self._main_shown = False  # V8.7.0
        self._gamer = False  # V9.6.3
        self._autohide = True  # V8.7.0: a ilha fica escondida no topo e desce quando o mouse chega lá
        self._hidden = False
        self._pac_running = False
        self._quitting = False
        self._main_min = False  # V9.6.3: minimizada (também não desenha)
        self._marcas: dict[str, tuple[bool, bool]] = {}  # janela -> (tem que estar parada?, a página já sabe?)
        self._sem_marca: set[tuple[str, bool]] = set()  # (janela, escondida?) cuja falha já foi para o log
        self._telas: list[Tela] = []  # V9.6.8: os monitores ligados agora
        self._dpi_app = 96  # a escala em que o Windows abriu o app (a da tela principal)
        self._tela_id = ""  # o monitor escolhido ("" = o principal)
        self._por_tela: dict[str, dict] = {}  # {monitor: {"posicao": 0..1, "tamanho": ...}}
        self._padrao = {"posicao": 0.5, "tamanho": "media"}  # monitor em que ela nunca esteve
        self._hwnd = 0
        self._sumida = False  # escondida sem subir: há outro monitor em cima
        self._arrastando = False
        self._ajustar_ao_soltar = False
        self._modo_trava = threading.RLock()  # V9.6.8: abrir o painel e recolher a ilha chegam por threads diferentes
        self._acertos = 0  # um monitor mudou: o Windows ainda pode mexer na janela por alguns segundos
        self._sinal, self._reler_em = (), 0.0
        self._mostrar_ate = 0.0
        self._fila: list[dict] = []  # V9.6.8: o que falta gravar da ilha, em ordem
        self._fila_trava = threading.Lock()
        self._gravando, self._duvida_ate = False, 0.0
        self._veio: dict | None = None  # config que a página trouxe e ainda falta conferir (só a última interessa)
        self._conferindo, self._geracao = False, 0  # uma conferência por vez; mudou a geração no meio, ela pergunta de novo
        self._telao = None  # V9.6.8: a janela dos cartões na segunda tela; só existe enquanto há o que mostrar
        self._telao_id = 0
        self._telao_quer: dict = {}  # o último pedido que chegou; as threads leem daqui, não do que receberam
        self._telao_lugar = (0, 0, 0, 0)
        self._telao_trava = threading.Lock()

    def telao(self, pedido: dict | None) -> None:
        """V9.6.8: a página da ilha diz que cartões devem estar na segunda tela agora (None = nenhum)."""
        self._telao_quer = pedido if isinstance(pedido, dict) else {}
        threading.Thread(target=self._por_telao, daemon=True).start()

    def telao_fim(self, n: int) -> None:
        """A própria janela viu que acabou: some já, sem esperar a página da ilha."""
        if n == self._telao_id:
            self.telao(None)

    def _por_telao(self) -> None:
        """Deixa a janela como o último pedido manda. O mesmo pedido pode abrir de novo: a página da ilha recarregou ou voltou."""
        with self._telao_trava:
            pedido = self._telao_quer
            n = inteiro(pedido.get("id"), 0)
            if self._quitting or not (n or self._telao):
                return
            t = next((t for t in self._telas if t.id == pedido.get("monitor") and not t.principal), None) if n else None
            lugar = lugar_do_telao(t, str(pedido.get("tipo")), self._dpi_app, str(pedido.get("forma")), inteiro(pedido.get("texto"), 100)) if t else None
            try:
                if n == self._telao_id and t and self._telao:  # a mesma janela: no máximo muda de lugar
                    if lugar != self._telao_lugar:
                        self._telao_lugar = lugar
                        mover_telao(lugar)
                    return
                velha, self._telao, self._telao_id = self._telao, None, n
                if velha:
                    velha.destroy()
                if t:
                    self._telao_lugar = lugar
                    self._telao = abrir_telao(n, lugar, self.telao_fim, lambda: not self._quitting and inteiro(self._telao_quer.get("id"), 0) == n)
            except Exception:  # noqa: BLE001 - sem a janela, o backend desiste em segundos e tudo segue na central
                log.exception("não consegui mostrar os cartões na segunda tela")

    def show_main(self) -> None:
        log.info("mostrando a janela do JARVIS")
        if self._main:
            self._main.show()
            self._main.restore()
            self._main_shown, self._main_min = True, False
            self._main_mark()

    def hide_main(self) -> None:
        if self._main:
            self._main.hide()
            self._main_shown = False
            self._main_mark()

    def _main_mark(self, minimizada: bool | None = None) -> None:
        """V8.7.0: a janela grande escondida congela as animações (antes desenhava tudo, invisível).
        V9.6.3: escondida OU minimizada: a página recarregada enquanto minimizada voltava a desenhar."""
        if minimizada is not None:
            self._main_min = minimizada
        self._mark(self._main, not self._main_shown or self._main_min)

    def _mark(self, window, hidden: bool) -> None:
        """V9.6.3: vale também para a ilha: escondida no topo, ela seguia desenhando 60 quadros por segundo."""
        if window:
            nome = "ilha" if window is self._island else "janela"
            self._marcas[nome] = (hidden, False)
            self._aplicar_marca(nome)

    def _aplicar_marca(self, nome: str) -> None:
        window = self._island if nome == "ilha" else self._main
        for _ in range(3):  # quem mudou de ideia enquanto a página respondia vale mais
            if self._quitting:
                return
            hidden, _sabe = self._marcas[nome]
            try:
                window.evaluate_js(f"document.documentElement.classList.{'add' if hidden else 'remove'}('is-app-hidden')")
            except Exception as exc:  # noqa: BLE001 - reconciliar tenta de novo
                # a conferência tenta a cada poucos segundos: uma linha por janela e por direção, não uma por tentativa. Antes, "não
                # consegui mostrar" ficava calado se "não consegui esconder" já tinha ido para o log, e é ele que deixa a tela parada
                if (nome, hidden) not in self._sem_marca:
                    self._sem_marca.add((nome, hidden))
                    log.info("não consegui marcar a %s (%s), sigo tentando: %s", nome, "escondida" if hidden else "visível", exc)
                return
            self._sem_marca -= {(nome, True), (nome, False)}
            if self._marcas[nome][0] == hidden:
                self._marcas[nome] = (hidden, True)
                return

    def _reconciliar(self) -> None:
        """V9.6.3: uma marca que falhou deixava a ilha parada à vista, ou desenhando escondida, até a próxima mudança."""
        for nome, (_hidden, sabe) in list(self._marcas.items()):
            if not sabe:
                self._aplicar_marca(nome)

    def _conferir_janela(self, ler=None) -> None:
        """V9.6.3: o atalho mostra a janela por fora (outro processo faz o ShowWindow), e o pywebview não avisa: a página ficava parada à
        vista. Vale o que o Windows diz, lido duas vezes: um show/hide daqui pode estar no meio."""
        ler = ler or estado_da_janela
        visto = ler()
        if visto is None or not self._difere(visto):
            return
        time.sleep(0.3)
        if self._quitting or ler() != visto or not self._difere(visto):
            return
        self._main_shown = visto[0]
        if visto[0]:
            self._main_min = visto[1]
        log.info("a janela mudou por fora do app: %s", "escondida" if not visto[0] else "minimizada" if visto[1] else "à vista")
        self._main_mark()

    def _difere(self, visto: tuple[bool, bool]) -> bool:
        return visto[0] != self._main_shown or (visto[0] and visto[1] != self._main_min)

    def on_main_closing(self):
        """X da janela: com a ilha ligada, só esconde (a ilha continua no topo). Devolver False cancela o fechamento."""
        if self._quitting or not self._island:
            return True
        if windows_desligando():
            # V9.6.2: o Windows fecha as janelas ao desligar; cancelar aqui fazia o app "impedir o desligamento"
            log.info("o Windows está desligando: fechando o app")
            self._quitting = True
            return True
        threading.Thread(target=self.hide_main, daemon=True).start()
        return False

    def quit(self) -> None:
        """⏻ SAIR na ilha: fecha o app de vez (o JARVIS continua rodando no PC).

        V9.6.2: fecha também a janelinha escondida do Pac-Man. Antes ela ficava aberta, o pywebview não terminava e o
        processo seguia vivo, sem janela nenhuma, segurando a trava de instância única: dali em diante, dois cliques
        no atalho caíam em "o app já estava aberto" e nada aparecia (08/12, 08:11 e 11:21)."""
        log.info("saindo do app (⏻)")
        self._quitting = True
        for w in (self._telao, self._chaser, self._island, self._main):
            try:
                if w:
                    w.destroy()
            except Exception as exc:  # noqa: BLE001 - segue fechando as outras; a rede de segurança abaixo garante a saída
                log.info("não consegui fechar uma janela ao sair: %s", exc)
        if self._live:  # só no app de verdade (nos testes não há laço do pywebview para encerrar)
            t = threading.Timer(QUIT_GRACE_S, force_exit)
            t.daemon = True  # saiu normalmente antes do prazo: o processo acaba e o timer vai junto
            t.start()

    def shutdown_all(self) -> None:
        """V9.6.2: ⏻ na ilha e no Modo Desk = desligar o JARVIS inteiro, não só fechar o app.

        Antes o ⏻ fechava só a janela e a ilha: o backend, o guardião e o ouvido offline seguiam rodando, e o ouvido
        confundia conversa e TV com "Jarvis" e bipava esperando o pedido (dezenas de vezes por noite, 15/12). Agora
        roda o Parar-JARVIS.bat (guardião primeiro, para não religar; backend; servidor da central; ouvido) e sai.
        Não depende do backend: funciona mesmo com ele travado."""
        log.info("desligando o JARVIS inteiro (⏻)")
        try:
            stop_services()
        except Exception:  # noqa: BLE001 - mesmo sem conseguir parar os serviços, o app fecha (o detalhe fica no log)
            log.exception("não consegui rodar o Parar-JARVIS.bat")
        self.quit()

    def log(self, msg: str) -> None:
        """A página da ilha registra problemas aqui (%APPDATA%\\JARVIS\\app.log)."""
        log.info("ilha: %s", str(msg)[:300])

    def island_expand(self, open_: bool) -> None:  # 8.0 (ainda usado por versões antigas da página)
        self.island_mode("resposta" if open_ else "mini")

    def island_mode(self, mode: str) -> None:
        """mini | resposta | cartao: muda o tamanho mantendo a ilha centralizada e recorta o formato."""
        self._por_modo(mode, foco=True)

    def _por_modo(self, mode: str, foco: bool = False) -> None:
        if not self._island or mode not in ISLAND_MODES:
            return
        # V9.6.8: o painel que estava escondido também conta como aberto agora: voltava à vista sem o teclado
        with self._modo_trava:
            abriu, self._mode = mode == "painel" and (self._mode != "painel" or (foco and self._hidden)), mode
            aparece = self._hidden and (mode != "mini" or not self._autohide)
            if aparece:
                self._hidden = False  # respondendo ou com o painel aberto: aparece
        log.info("ilha: modo %s", mode)
        if aparece:
            self._mark(self._island, False)
        h = self._assentar()
        shape_window(self._island, island_radius(mode, h))
        # V8.5.0: o Windows muda o tamanho um instante DEPOIS; o recorte feito antes ficava com o tamanho antigo
        # (a pílula voltava com cantos "quadrados"). Refaz o recorte quando o tamanho novo já valeu.
        threading.Thread(target=self._reshape_later, args=(mode, h), daemon=True).start()
        if abriu:  # V9.6.8: só ao abrir (trocar de monitor com o painel aberto tirava o teclado de quem digitava). Os menus abertos: a ilha pega o foco do teclado (para digitar)
            focus_window(island_hwnd(self._island))

    # -------------------------------------------------------------- V9.6.8: monitores
    def _tela(self) -> Tela | None:
        return tela_escolhida(self._telas, self._tela_id)

    def _guardado(self, tela: Tela | None) -> tuple[float, str]:
        """(posição, tamanho) da ilha nesse monitor."""
        g = {**self._padrao, **(self._por_tela.get(tela.id) or {} if tela else {})}
        try:
            pos = min(1.0, max(0.0, float(g["posicao"])))
        except (TypeError, ValueError):
            pos = 0.5
        return pos, g["tamanho"] if g["tamanho"] in ISLAND_SIZES else "media"

    def _lugar(self) -> tuple[int, int, int, int]:
        t = self._tela()
        if t is None:  # não deu para ler os monitores: as contas de antes
            return island_position(self._screen_w, self._size, self._mode, self._pos, self._panel)
        return lugar_na_tela(t, self._dpi_app, self._size, self._mode, self._pos, self._panel)

    def _janela(self) -> int:
        """A janela da ilha DESTE processo (guardada: procurar entre todas as do Windows a cada passo pesaria)."""
        if not self._hwnd or not _user32().IsWindow(self._hwnd):
            self._hwnd = own_window(ISLAND_TITLE)
        return self._hwnd

    def _por(self, x: int, y: int, w: int, h: int) -> None:
        hwnd = self._janela() if sys.platform == "win32" else 0
        if not hwnd:
            self._island.resize(w, h)
            self._island.move(x, y)
            return
        with pixels_reais():  # o move() do pywebview multiplicava pela escala e o resize() não: "no centro" ficava 52 px à esquerda
            por_janela(hwnd, x, y, w, h)

    def _sumir(self, some: bool) -> None:
        if some != self._sumida:
            self._sumida = some
            mostrar_janela(self._janela(), not some)

    def _teto_ocupado(self, x: int, w: int, h: int) -> bool:
        t = self._tela()
        return t is not None and aparece_em_outra(self._telas, t, x, w, h)

    def _assentar(self) -> int:
        """Põe a ilha onde ela deve estar agora (à vista ou escondida). Devolve a altura."""
        self._dpi_app = escala_do_app(self._janela() if self._telas else 0, self._telas)
        x, y, w, h = self._lugar()
        some = self._hidden and self._teto_ocupado(x, w, h)
        if self._hidden and not some:
            t = self._tela()
            y = y_escondida(t, h) if t else hidden_y(h)
        self._por(x, y, w, h)
        self._sumir(some)
        return h

    def _ajustar(self, mostrar: bool = False) -> None:
        """Mudou de monitor, de lugar ou de tamanho: carrega o que ficou guardado para este monitor e vai para lá."""
        if self._arrastando:  # está na mão do senhor: ao soltar, ela se ajusta
            self._ajustar_ao_soltar = True
            return
        self._pos, self._size = self._guardado(self._tela())
        if not self._island:
            return
        self._por_modo(self._mode)
        if mostrar and not self._gamer:  # mostra onde ficou; no jogo, continua recolhida
            self._mostrar_ate = time.time() + MOSTRA_AO_TROCAR_S
            self.island_reveal()

    def _conferir_telas(self) -> None:
        """Um monitor ligou, desligou, trocou de escala ou de lugar? O escolhido sumiu: vai para o principal; voltou: volta."""
        if self._arrastando:
            return
        sinal, hora = sinal_das_telas(), time.time()
        novo = sinal != self._sinal or hora >= self._reler_em  # de tempos em tempos lê tudo: a escala e a barra de tarefas não dão sinal
        if novo:
            self._sinal, self._reler_em = sinal, hora + RELE_TELAS_S
        agora = ler_telas() if novo or self._acertos else []
        if agora and agora != self._telas:
            antes, self._telas = self._tela(), agora
            t = self._tela()
            log.info("monitores: %d; ilha no %s (%dx%d, escala %d%%)", len(agora), "principal" if t.principal else "secundário", t.w, t.h, t.dpi * 100 // 96)
            self._acertos = 4
            self._ajustar(mostrar=antes is not None and antes.id != t.id)
            if self._telao:  # os cartões também: o monitor deles mudou de lugar, de escala ou virou o principal
                self.telao(self._telao_quer)
        elif self._acertos:  # o Windows reorganiza as janelas depois da troca e podia deixar a ilha fora de vista
            self._acertos -= 1
            self._assentar()

    def island_config(self, ilha: dict) -> None:
        """A página avisa: o monitor, a posição ou o tamanho mudaram (Configurações › Ilha ou por voz)."""
        if not isinstance(ilha, dict):
            return
        with self._fila_trava:
            # arrastando também: num arraste longo a página traz a config de antes dele
            duvida = self._arrastando or self._gravando or self._conferindo or time.monotonic() < self._duvida_ate
            if duvida:
                self._veio, self._geracao = ilha, self._geracao + 1
        if duvida:
            self._conferir_logo()
        else:
            self._aplicar_config(ilha)

    def _conferir_logo(self) -> None:
        """Confere o que a página trouxe, se há o que conferir. Gravando ou arrastando, quem chama de novo é o fim deles."""
        with self._fila_trava:
            if self._veio is None or self._conferindo or self._gravando or self._arrastando:
                return
            self._conferindo = True
        threading.Thread(target=self._conferir_config, daemon=True).start()

    def _conferir_config(self) -> None:
        """O que a página trouxe pode ser de antes do último arraste, e desfaria ele: vale o que o JARVIS tem guardado agora.
        Sem resposta, pergunta de novo: a ilha fica onde está, em vez de ir para onde a página velha dizia."""
        falhas = 0
        try:
            while falhas < CONFERE_VEZES:
                with self._fila_trava:
                    if self._veio is None or self._gravando or self._arrastando:
                        return
                    geracao = self._geracao
                guardado = (get_json(f"{API}/api/desk/island") or {}).get("ilha")
                if not isinstance(guardado, dict) or "telas" not in guardado:
                    falhas += 1
                    time.sleep(min(30, falhas))
                    continue
                with self._fila_trava:
                    if self._gravando or self._arrastando:  # começou um arraste no meio: confere depois dele
                        return
                    if geracao != self._geracao:  # mudou algo enquanto a resposta vinha: ela pode ser velha
                        continue
                self._aplicar_config(guardado, geracao)  # confere tudo de novo: o arraste pode começar agora mesmo
            log.info("ilha: o JARVIS não disse o lugar dela; fica onde está")
            with self._fila_trava:
                self._veio = None
        finally:
            with self._fila_trava:
                self._conferindo = False
            self._conferir_logo()  # chegou outra na saída

    def _gravar(self, ilha: dict) -> None:
        """Uma gravação por vez, na ordem dos arrastes: em paralelo, a primeira podia chegar por último e valer."""
        with self._fila_trava:
            self._fila.append(ilha)
            self._geracao += 1
            if self._gravando:
                return
            self._gravando = True
        threading.Thread(target=self._escoar, daemon=True).start()

    def _escoar(self) -> None:
        while True:
            with self._fila_trava:
                if not self._fila:
                    self._gravando, self._duvida_ate = False, time.monotonic() + DUVIDA_S
                    break
                ilha = self._fila.pop(0)
            motivo = "falhou"
            try:
                for espera in (1, 3, 0):  # o JARVIS pode estar religando
                    motivo = patch_json(f"{API}/api/desk", {"ilha": ilha})
                    if motivo != "falhou" or not espera or self._fila:  # já há um lugar mais novo para gravar: vale ele
                        break
                    time.sleep(espera)
            except Exception:  # noqa: BLE001 - uma gravação que falha não pode travar as próximas para sempre
                log.exception("ilha: não consegui gravar o lugar dela")
            if motivo and not self._fila:  # antes ela só voltava para o lugar guardado, sem ninguém saber por quê
                self._avisar(SEM_IDENTIDADE if motivo == "recusada" else NAO_GUARDOU)
        self._conferir_logo()

    def _avisar(self, texto: str) -> None:
        """Uma frase na própria ilha, por alguns segundos. No jogo, só o registro."""
        log.warning("ilha: %s", texto)
        if self._gamer or not self._island:
            return

        def faz() -> None:
            try:
                self._island.evaluate_js(f"window.__jarvisIslandAviso && window.__jarvisIslandAviso({json.dumps(texto)})")
            except Exception as exc:  # noqa: BLE001
                log.info("ilha: o aviso não saiu: %s", exc)
        threading.Thread(target=faz, daemon=True).start()

    def _aplicar_config(self, ilha: dict, geracao: int | None = None) -> bool:
        """False = começou um arraste ou uma gravação: fica para conferir depois deles, sem mudar nada aqui."""
        with self._fila_trava:
            if self._arrastando or self._gravando or (geracao is not None and geracao != self._geracao):
                self._veio = self._veio or ilha
                return False
            if geracao is not None:
                self._veio = None
            antes, tinha = self._tela(), (self._pos, self._size)
            self._tela_id = str(ilha.get("tela") or "")
            self._por_tela = {str(k): dict(v) for k, v in (ilha.get("telas") or {}).items() if isinstance(v, dict)}
            self._padrao.update({k: v for k, v in (ilha.get("padrao") or {}).items() if k in self._padrao})
            t = self._tela()
            trocou = t is not None and antes is not None and t.id != antes.id
            muda = trocou or self._guardado(t) != tinha
        if muda:
            self._ajustar(mostrar=trocou)
        return True

    def _zoom(self, k: float) -> None:
        """O desenho acompanha a janela, que não muda de tamanho enquanto é arrastada. Em thread: o arraste não espera a página."""
        def faz() -> None:
            try:
                self._island.evaluate_js(f"document.documentElement.style.zoom = '{k:.4g}'")
            except Exception as exc:  # noqa: BLE001
                log.info("ilha: zoom do arraste falhou: %s", exc)
        threading.Thread(target=faz, daemon=True).start()

    def _soltou(self, tela: Tela, pos: float) -> None:
        """Largou a ilha: lembra o lugar neste monitor e, se mudou de monitor, que agora ela mora nele."""
        antes = self._tela()
        mudou = antes is None or (antes.id, antes.x, antes.y) != (tela.id, tela.x, tela.y)
        if mudou and not id_serve(self._telas, tela):  # não há como lembrar esta tela: volta, em vez de guardar uma escolha errada
            log.warning("ilha: o monitor %dx%d não tem identidade própria; não dá para guardar a escolha", tela.w, tela.h)
            self._arrastando = self._ajustar_ao_soltar = False
            self._ajustar(mostrar=True)
            self._avisar(SEM_IDENTIDADE)
            return self._conferir_logo()  # este arraste não grava nada: o que esperava por ele confere já
        if mudou:
            self._tela_id = tela.id
        self._arrastando = False
        ajustar, self._ajustar_ao_soltar = mudou or self._ajustar_ao_soltar, False
        if not self._gamer:
            self._mostrar_ate = time.time() + MOSTRA_AO_TROCAR_S  # antes ela subia no mesmo instante, sem mostrar onde ficou
        self._set_pos(pos, mudou)
        if ajustar:
            self._ajustar()

    def _reshape_later(self, mode: str, h: int) -> None:
        for wait in (0.15, 0.5, 1.2):
            time.sleep(wait)
            if self._mode != mode:
                return
            shape_window(self._island, island_radius(mode, h))

    def island_layout(self, panel: str) -> None:
        """V8.5.0: tamanho do painel aberto (compacto | medio | grande), escolhido em Configurações › Ilha."""
        if panel not in PANEL_SIZES or panel == self._panel:
            return
        self._panel = panel
        if self._mode == "painel":
            self.island_mode("painel")

    def idle_seconds(self) -> float:
        """V8.6.0: há quanto tempo ninguém mexe no PC (mouse/teclado), para as brincadeiras do avatar. -1 se não sabe."""
        return system_idle_seconds()

    def pacman_start(self) -> bool:
        """V8.6.0: cutucaram demais o avatar: ele sai da ilha e corre atrás do mouse (Pac-Man)."""
        if self._pac_running or sys.platform != "win32":
            return False
        if not self._chaser:  # V8.6.2: a janelinha não foi criada na abertura: cria agora
            self._chaser = create_chaser_window()
            if not self._chaser:
                log.info("pac-man: sem a janelinha, não dá")
                return False
            time.sleep(1.0)
        self._pac_running = True
        threading.Thread(target=run_pacman, args=(self,), daemon=True).start()
        return True

    def island_set_pos(self, pos: float) -> None:
        """A posição mudou em Configurações › Ilha (ex.: "Centralizar"): move a ilha (sem salvar de novo)."""
        try:
            p = min(1.0, max(0.0, float(pos)))
        except (TypeError, ValueError):
            return
        if abs(p - self._pos) < 0.001:
            return
        self._pos = p
        self.island_mode(self._mode)

    def island_autohide(self, on: bool) -> None:
        """V8.7.0: Configurações › Ilha › "Esconder a ilha no topo"."""
        self._autohide = bool(on)
        if not self._autohide and self._hidden:
            self.island_reveal()

    def island_gamer(self, on: bool) -> None:
        """V9.6.3: Modo Gamer: a ilha recolhe e o mouse no topo da tela (comum no jogo) não a chama."""
        self._gamer = bool(on)
        if self._gamer:
            self._autohide = True
            self.island_conceal()

    def island_reveal(self) -> None:
        """Desce a ilha (o mouse chegou no topo da tela)."""
        with self._modo_trava:
            if not self._island or not self._hidden:
                return
            self._hidden = False
        self._mark(self._island, False)
        self._slide(True)

    def island_conceal(self) -> None:
        """Sobe a ilha para fora da tela (só a pílula fechada; aberta ou respondendo ela fica)."""
        with self._modo_trava:  # V9.6.8: o painel abre por outra thread: a pergunta e a decisão são uma coisa só
            if not self._island or self._hidden or not self._autohide or self._mode != "mini":
                return
            self._hidden = True
        x, _y, w, h = self._lugar()
        if self._teto_ocupado(x, w, h):  # V9.6.8: subindo, ela apareceria no monitor de cima
            self._sumir(True)
        else:
            self._slide(False)
        with self._modo_trava:
            subiu = self._hidden
            if subiu:
                self._mark(self._island, True)
        if not subiu:  # o painel abriu, ou o mouse voltou, enquanto ela subia: o último passo da subida não vale
            self._assentar()

    def _slide(self, down: bool) -> None:
        x, y, w, h = self._lugar()
        if down and self._sumida:
            self._assentar()
            return
        t = self._tela()
        fora = y_escondida(t, h) if t else hidden_y(h)
        start, end = (fora, y) if down else (y, fora)
        for i in range(1, 7):
            if self._hidden is down:  # mudaram de ideia no meio do caminho
                return
            try:
                self._por(x, round(start + (end - start) * i / 6), w, h)
            except Exception as exc:  # noqa: BLE001
                log.info("ilha: não consegui mover: %s", exc)
                return
            time.sleep(0.016)

    def island_center(self) -> None:
        """Dois cliques no espaço vazio da barra: a ilha volta para o meio da tela."""
        self._set_pos(0.5)
        self.island_mode(self._mode)

    def _set_pos(self, pos: float, mudou_de_tela: bool = False) -> None:
        """Guarda a posição (aqui e no JARVIS, para lembrar na próxima vez). V9.6.8: uma por monitor."""
        self._pos = min(1.0, max(0.0, float(pos)))
        t, ilha = self._tela(), {"posicao": self._pos}
        if t and not id_serve(self._telas, t):  # a posição vale para qualquer tela sem lugar próprio
            self._padrao["posicao"] = self._pos
        elif t:
            self._por_tela[t.id] = {**(self._por_tela.get(t.id) or {}), "posicao": self._pos}
            ilha = {"telas": {t.id: {"posicao": self._pos}}, **({"tela": t.id} if mudou_de_tela else {})}
        self._gravar(ilha)

    def copy_text(self, text: str) -> bool:
        """⧉ Copiados na ilha: copia de novo pelo Windows."""
        try:
            return copy_to_clipboard(str(text)[:100000])
        except Exception as exc:  # noqa: BLE001
            log.info("copiar pela ilha falhou: %s", exc)
            return False

    def talk(self) -> None:
        """Botão 🎙 da ilha: abre a janela do JARVIS já ouvindo."""
        self.show_main()
        if self._main:
            self._main.evaluate_js("window.dispatchEvent(new CustomEvent('jarvis-desktop-talk'))")

    def version(self) -> str:
        return VERSION


def island_hit(pt: tuple[int, int], rect: tuple[int, int, int, int], scale: float) -> tuple[int, int] | None:
    """Clique da tela (pixels reais) -> ponto dentro da página da ilha (pixels CSS), ou None se for fora."""
    x, y = pt
    left, top, right, bottom = rect
    if not (left <= x < right and top <= y < bottom):
        return None
    scale = scale or 1
    return int((x - left) / scale), int((y - top) / scale)


def autohide_tick(bridge: Bridge, user32, hide_at: float) -> float:
    """V8.7.0: ilha escondida no topo. Mouse no topo da tela, na altura dela: desce. Mouse longe dela por
    HIDE_DELAY_S: sobe de novo. Devolve o novo horário de esconder."""
    import ctypes
    from ctypes import wintypes

    try:
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        hwnd, tela = bridge._janela(), bridge._tela()
        if not hwnd or not tela:
            return hide_at
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        w = r.right - r.left
        now = time.time()
        hide_at = max(hide_at, bridge._mostrar_ate)
        if bridge._hidden:
            nela = tela.x <= pt.x < tela.x + tela.w and tela.y <= pt.y  # o topo dos outros monitores não a chama
            if not bridge._gamer and nela and should_reveal((pt.x, pt.y - tela.y), tela.ax + bridge._pos * tela.aw, w, tela.dpi / 96):
                bridge.island_reveal()
                return now + HIDE_DELAY_S
            return hide_at
        near = r.left - 30 <= pt.x <= r.right + 30 and tela.y - 30 <= pt.y <= r.bottom + 30
        if near:
            return now + HIDE_DELAY_S
        if now >= hide_at:
            bridge.island_conceal()
        return hide_at
    except Exception as exc:  # noqa: BLE001
        log.info("ilha: esconder falhou: %s", exc)
        return hide_at


def watch_island_clicks(bridge: Bridge) -> None:
    """V8.1.3/8.1.4: garante o clique na ilha, sem depender do WebView2 receber o mouse.

    V8.4.1: e ARRASTA a ilha para os lados (como no vídeo):
    - botão desce em cima da pílula (ou da barra de cima do painel aberto): começa a acompanhar;
    - mexeu mais que DRAG_PX com o botão apertado: é arraste (a ilha anda junto e, ao soltar, lembra o lugar);
    - soltou sem arrastar: na pílula é um clique (a página recebe o toque); dois cliques rápidos abrem a janela
      grande do JARVIS. Com o painel aberto, o resto do painel recebe o mouse normalmente (não é repassado);
    - clicou fora com o painel aberto: fecha o painel.
    O ponto é testado contra a janela da ilha achada pelo título (Win32), não pelo .NET.
    V9.6.8: arrasta para qualquer monitor; ela fica sempre no topo daquele em que o mouse está.
    """
    if sys.platform != "win32":
        return
    with pixels_reais():
        _vigiar_ilha(bridge)


def _vigiar_ilha(bridge: Bridge) -> None:
    import ctypes
    from ctypes import wintypes

    user32 = _user32()
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    was_down, last_click, shaped = False, 0.0, False
    last_mode = "mini"  # V8.3.2: o modo da ilha no PRIMEIRO clique (o 1º clique já abre o painel)
    press = None  # {"hit", "desceu", "fracao", "tela", "hwnd", "dragging", "mode"} enquanto o botão está apertado
    conferir_em = 0.0
    hide_at = time.time() + 4  # V8.7.0: esconde logo depois de abrir (dá tempo de ver que ela está lá)
    started = time.time()

    def js(code: str) -> None:
        try:
            bridge._island.evaluate_js(code)
        except Exception as exc:  # noqa: BLE001
            log.info("ilha: js falhou: %s", exc)

    while not bridge._quitting:
        time.sleep(0.02 if press else 0.03)
        if not shaped and time.time() - started > 1.5:  # o recorte de novo, depois que a janela existe de verdade
            shaped = shape_window(bridge._island, 9999 if bridge._mode == "mini" else 44) or time.time() - started > 20
        down = bool(user32.GetAsyncKeyState(0x01) & 0x8000)  # VK_LBUTTON
        if bridge._island and not press and time.time() >= conferir_em:
            conferir_em = time.time() + CONFERE_TELAS_S
            try:
                bridge._conferir_telas()
            except Exception as exc:  # noqa: BLE001 - tenta de novo no próximo segundo
                log.info("ilha: conferir os monitores falhou: %s", exc)
        if bridge._autohide and bridge._mode == "mini" and not press and bridge._island:
            hide_at = autohide_tick(bridge, user32, hide_at)
        try:
            if down and not was_down and bridge._island:  # o botão DESCEU
                hwnd, tela = bridge._janela(), bridge._tela()
                pt = wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                under = user32.GetAncestor(user32.WindowFromPoint(pt), 2) or 0  # GA_ROOT
                r = wintypes.RECT()
                hit = None
                if hwnd:
                    user32.GetWindowRect(hwnd, ctypes.byref(r))
                    scale = tela.dpi / 96 if tela else 1
                    hit = None if bridge._sumida else island_hit((pt.x, pt.y), (r.left, r.top, r.right, r.bottom), scale)
                if hit and (int(under) == hwnd or not under):
                    on_bar = bridge._mode != "painel" or hit[1] < BAR_H
                    if on_bar:
                        press = {"hit": hit, "desceu": (pt.x, pt.y), "fracao": (pt.x - r.left) / max(1, r.right - r.left), "tela": tela,
                                 "dragging": False, "mode": bridge._mode, "hwnd": hwnd, "wh": (r.right - r.left, r.bottom - r.top)}
                        if bridge._mode != "painel":
                            js("window.__jarvisIslandDown && window.__jarvisIslandDown()")
                elif hit:
                    log.info("clique sobre a ilha, mas outra janela está por cima (%s)", under)
                elif hwnd and bridge._mode == "painel":  # clicou fora: fecha o painel
                    js("window.__jarvisIslandOutside && window.__jarvisIslandOutside()")
            elif down and press:  # segurando: arrastou?
                pt = wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                tela = tela_do_ponto(bridge._telas, pt.x, pt.y)
                if tela and (press["dragging"] or virou_arraste(press["desceu"], (pt.x, pt.y), tela != press["tela"])):
                    press["dragging"] = bridge._arrastando = True
                    # V9.6.8: na mão ela não muda de tamanho; antes pulava ao cruzar para uma tela de outra escala ou tamanho
                    solta = lugar_solto(tela, bridge._dpi_app, bridge._guardado(tela)[1], bridge._mode, bridge._panel, pt.x, press["fracao"])
                    por_janela(press["hwnd"], lugar_arrastando(tela, pt.x, press["fracao"], press["wh"][0]), solta[1], *press["wh"])
                    if tela.dpi != press.get("dpi", press["tela"].dpi if press["tela"] else tela.dpi):  # o Windows redesenha a página na outra escala
                        bridge._zoom(press["tela"].dpi / tela.dpi)
                    press.update(dpi=tela.dpi, solta=(tela, solta))
            elif not down and was_down and press:  # SOLTOU
                if press["dragging"]:
                    tela, (x, y, w, h) = press["solta"]
                    por_janela(press["hwnd"], x, y, w, h)
                    if "dpi" in press and press["tela"] and press["dpi"] != press["tela"].dpi:
                        bridge._zoom(1)
                    bridge._soltou(tela, center_fraction(x - tela.ax, w, tela.aw))
                    log.info("ilha arrastada para %.2f da tela (%d ligadas)", bridge._pos, len(bridge._telas))
                    js("window.__jarvisIslandDragged && window.__jarvisIslandDragged()")
                else:
                    now = time.time()
                    # dois cliques na pílula fechada (o 1º já abriu o painel: vale o modo do 1º clique)
                    on_avatar = press["mode"] != "painel" and press["hit"][0] < POKE_ZONE_PX  # cutucando o avatar
                    if not on_avatar and last_mode != "painel" and now - last_click < 0.45:
                        log.info("dois cliques na ilha: abrindo o JARVIS")
                        js("window.__jarvisIslandDragged && window.__jarvisIslandDragged()")
                        js("window.__jarvisIslandOutside && window.__jarvisIslandOutside()")
                        bridge.show_main()
                        last_click = 0.0
                    elif press["mode"] != "painel":  # um clique na pílula
                        last_click, last_mode = now, press["mode"]
                        hit = press["hit"]
                        log.info("clique na ilha em %s", hit)
                        js(f"window.__jarvisIslandPress && window.__jarvisIslandPress({hit[0]}, {hit[1]})")
                press = None
        except Exception as exc:  # noqa: BLE001
            log.info("clique na ilha falhou: %s", exc)
            press, bridge._arrastando = None, False
            bridge._conferir_logo()  # o arraste que quebrou não grava nada: o que esperava por ele confere já
        was_down = down


def system_idle_seconds() -> float:
    """Segundos desde a última vez que mexeram no mouse/teclado (Windows: GetLastInputInfo). -1 fora do Windows."""
    if sys.platform != "win32":
        return -1.0
    try:
        import ctypes
        from ctypes import wintypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return -1.0
        ticks = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        return max(0.0, ((ticks - info.dwTime) & 0xFFFFFFFF) / 1000.0)
    except Exception:  # noqa: BLE001
        return -1.0


def chase_step(pos: tuple[float, float], target: tuple[float, float], speed: float) -> tuple[tuple[float, float], float]:
    """Um passo do Pac-Man na direção do mouse. Devolve (nova posição, distância que faltava)."""
    dx, dy = target[0] - pos[0], target[1] - pos[1]
    dist = (dx * dx + dy * dy) ** 0.5
    if dist <= speed or dist == 0:
        return (float(target[0]), float(target[1])), dist
    return (pos[0] + dx / dist * speed, pos[1] + dy / dist * speed), dist


def chase_speed(elapsed: float, scale: float = 1.0) -> float:
    """Pixels por quadro: começa devagar (dá para fugir um pouco) e vai acelerando."""
    return scale * min(26.0, 7.0 + elapsed * 2.2)


TELAO_TITLE = "Cartões do JARVIS"


def inteiro(valor, padrao: int) -> int:
    """Número que veio da página: estranho vale o padrão, em vez de derrubar a janela."""
    try:
        return int(valor or padrao)
    except (TypeError, ValueError, OverflowError):
        return padrao


def lugar_do_telao(t: Tela, tipo: str, dpi: int, forma: str = "canto", texto: int = 100) -> tuple[int, int, int, int]:
    """V9.6.8: (x, y, largura, altura) em pixels de verdade. "cheia": a área livre inteira; "canto": no alto, à direita, abaixo dos
    botões de uma janela maximizada e sem passar do meio da tela. texto (100, 115, 130) = o tamanho da letra: a janela cresce junto.
    dpi é a do app: é nela que a página é desenhada, em qualquer monitor."""
    texto = min(200, max(100, texto))
    if forma == "cheia" and tipo != "novidade":
        return t.ax, t.ay, t.aw, t.ah
    k = dpi / 96
    folga, alto = round(24 * k), round(48 * k)
    lw, lh = (460, 150) if tipo == "novidade" else (480, 500)
    meia = t.aw // 2 - folga
    w = min(round(lw * k * texto / 100), meia if meia >= 360 * k else t.aw)
    h = min(round(lh * k * texto / 100), t.ah)
    return t.ax + max(0, t.aw - w - folga), t.ay + max(0, min(alto, t.ah - h)), w, h


def create_chaser_window():
    """A janelinha transparente do modo Pac-Man (começa escondida). None se o Windows/pywebview não deixar."""
    try:
        import webview

        # V8.6.3: sem "transparent" (no Windows o pywebview não faz janela transparente: ficava um quadrado branco);
        # a janela é RECORTADA no formato da cabeça do robô (shape_chaser), então só o robô aparece.
        return webview.create_window(PACMAN_TITLE, f"{FRONT}/?pacman=1", width=PACMAN_SIZE, height=PACMAN_SIZE,
                                     frameless=True, on_top=True, hidden=True, background_color="#000000",
                                     resizable=False, easy_drag=False, focus=False, min_size=(60, 60))
    except Exception as exc:  # noqa: BLE001 - sem o Pac-Man o resto continua
        log.info("pac-man indisponível: %s", exc)
        return None


class PonteDoTelao:
    """O que a página dos cartões pode pedir ao app: fechar a si mesma e saber se já está à vista."""

    def __init__(self, fim) -> None:
        self._fim = fim

    def telao_fim(self, n: int) -> None:
        self._fim(n)

    def telao_visivel(self) -> bool:
        return telao_a_vista()


def telao_a_vista() -> bool:
    """A janela dos cartões está dentro de algum monitor? Enquanto carrega ela fica fora de todos."""
    hwnd = own_window(TELAO_TITLE)
    u = _user32()
    return bool(hwnd and u.IsWindowVisible(hwnd) and u.MonitorFromWindow(hwnd, 0))  # 0 = nenhum monitor, nenhum valor


def mover_telao(lugar: tuple[int, int, int, int]) -> None:
    hwnd = own_window(TELAO_TITLE)
    if hwnd:
        if use_dwm_corners():
            round_corners(hwnd, redondo=lugar[2] < 1100)  # de ponta a ponta, sem cantos redondos
        with pixels_reais():
            por_janela(hwnd, *lugar)


def abrir_telao(n: int, lugar: tuple[int, int, int, int], fim, ainda=lambda: True):
    """V9.6.8: a janela nasce fora da área visível, vira "sem teclado e sem botão na barra de tarefas" e só então vai para o lugar.
    ainda() diz se o pedido continua valendo: carregar leva segundos, e uma visita nesse meio tempo não pode ver os cartões piscarem."""
    import webview

    x, y, w, h = lugar
    u = _user32()
    antes = u.GetForegroundWindow()
    win = webview.create_window(TELAO_TITLE, f"{FRONT}/?telao={n}", x=-32000, y=-32000, width=w, height=h, frameless=True, on_top=True,
                                background_color="#071021", js_api=PonteDoTelao(fim), resizable=False, easy_drag=False, focus=False, min_size=(200, 80))
    hwnd = own_window(TELAO_TITLE)
    if not hwnd:
        raise RuntimeError("a janela não nasceu")
    mostrar_janela(hwnd, False)  # o botão na barra de tarefas só some se ela mudar escondida
    u.SetWindowLongW(hwnd, -20, u.GetWindowLongW(hwnd, -20) | 0x08000000 | 0x80)  # WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
    mostrar_janela(hwnd, True)
    if antes and u.GetForegroundWindow() == hwnd:
        u.SetForegroundWindow(antes)
    # V9.6.8: a página que não carregou não vai para a tela: seria um retângulo vazio, e o briefing continua na central
    carregou = win.events.loaded.wait(6) is not False
    if not carregou:
        log.warning("cartões na segunda tela: a página não carregou a tempo")
    if not carregou or not ainda():
        win.destroy()
        return None
    mover_telao(lugar)
    return win


# V8.6.3: a cabeça do robô dentro da janelinha do Pac-Man (px da página, janela de PACMAN_SIZE): o rosto arredondado
# e as duas "orelhas". Bate com o RoboAvatar "tight" (viewBox 2 16 116 96) ocupando a janela toda.
PACMAN_HEAD = (11, 17, 109, 103, 70)  # x1, y1, x2, y2, diâmetro do canto
PACMAN_EARS = ((2, 45, 18, 75, 10), (102, 45, 118, 75, 10))


def chaser_shape(scale: float = 1.0) -> list[tuple[int, int, int, int, int]]:
    """Os pedaços (retângulos arredondados) que formam a cabeça, já na escala da tela."""
    return [tuple(round(v * scale) for v in part) for part in (PACMAN_HEAD, *PACMAN_EARS)]


def shape_chaser(hwnd: int, scale: float) -> bool:
    """Recorta a janelinha no formato da cabeça (fora dela, nada aparece: nem fundo branco nem preto)."""
    try:
        import ctypes
        from ctypes import wintypes

        gdi32 = ctypes.WinDLL("gdi32")
        gdi32.CreateRoundRectRgn.restype = wintypes.HANDLE
        gdi32.CombineRgn.argtypes = [wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE, ctypes.c_int]
        parts = [gdi32.CreateRoundRectRgn(x1, y1, x2, y2, r, r) for x1, y1, x2, y2, r in chaser_shape(scale)]
        rgn = parts[0]
        for extra in parts[1:]:
            gdi32.CombineRgn(rgn, rgn, extra, 2)  # RGN_OR
        return bool(_user32().SetWindowRgn(hwnd, rgn, True))
    except Exception as exc:  # noqa: BLE001
        log.info("pac-man: recorte falhou: %s", exc)
        return False


def run_pacman(bridge: Bridge) -> None:
    """V8.6.0: o avatar sai da ilha, corre atrás do mouse com a boca abrindo e fechando; quando alcança, "come" o
    mouse (segura o cursor na boca enquanto mastiga) e depois devolve, feliz, e volta para a ilha.
    Esc a qualquer momento: para tudo e devolve o mouse na hora."""
    import ctypes
    from ctypes import wintypes

    def js(phase: str, direction: str = "") -> None:
        try:
            bridge._chaser.evaluate_js(f"window.__pac && window.__pac({json.dumps(phase)}, {json.dumps(direction)})")
        except Exception:  # noqa: BLE001
            log.info("pac-man: página não respondeu")

    u = _user32()
    u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    u.GetAsyncKeyState.restype = ctypes.c_short
    flags = 0x0001 | 0x0010 | 0x0040  # SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW
    topmost = wintypes.HWND(-1)
    esc = lambda: bool(u.GetAsyncKeyState(0x1B) & 0x8000)  # noqa: E731
    try:
        bridge._chaser.show()
        time.sleep(0.3)
        hwnd = u.FindWindowW(None, PACMAN_TITLE)
        if not hwnd:
            log.info("pac-man: janela não encontrada")
            return
        r = wintypes.RECT()
        u.GetWindowRect(hwnd, ctypes.byref(r))
        w, h = r.right - r.left, r.bottom - r.top
        scale = (u.GetDpiForWindow(hwnd) or 96) / 96
        shape_chaser(hwnd, w / PACMAN_SIZE if w else scale)
        home = (u.GetSystemMetrics(0) / 2, 40 * scale)
        ih = island_hwnd(bridge._island)
        if ih:
            ir = wintypes.RECT()
            u.GetWindowRect(ih, ctypes.byref(ir))
            home = ((ir.left + ir.right) / 2, ir.bottom + h / 2)
        mouth_dy = h * 0.12  # a boca fica um pouco abaixo do meio
        pos = home
        last_dir = ""
        place = lambda p: u.SetWindowPos(hwnd, topmost, int(p[0] - w / 2), int(p[1] - h / 2), 0, 0, flags)  # noqa: E731
        place(pos)
        log.info("pac-man: correndo atrás do mouse")
        js("corre", "right")
        started = time.time()
        while not bridge._quitting:
            if esc():
                log.info("pac-man: Esc, parando")
                return
            pt = wintypes.POINT()
            u.GetCursorPos(ctypes.byref(pt))
            target = (pt.x, pt.y - mouth_dy)
            elapsed = time.time() - started
            pos, dist = chase_step(pos, target, chase_speed(elapsed, scale))
            direction = "left" if target[0] < pos[0] - 2 else "right" if target[0] > pos[0] + 2 else last_dir
            if direction and direction != last_dir:
                last_dir = direction
                js("corre", direction)
            place(pos)
            if dist < 16 * scale or elapsed > PACMAN_MAX_CHASE_S:
                break
            time.sleep(PACMAN_FRAME_S)
        # pegou: mastiga segurando o mouse na boca
        log.info("pac-man: pegou o mouse, mastigando")
        js("mastiga", last_dir)
        mouth = (int(pos[0]), int(pos[1] + mouth_dy))
        end = time.time() + PACMAN_CHEW_S
        while time.time() < end and not bridge._quitting and not esc():
            u.SetCursorPos(*mouth)
            time.sleep(0.012)
        # devolve o mouse (cospe um pouco para o lado) e volta feliz para a ilha
        side = -1 if last_dir == "left" else 1
        u.SetCursorPos(mouth[0] + int(70 * scale) * side, mouth[1] + int(20 * scale))
        js("feliz", last_dir)
        time.sleep(0.9)
        for _ in range(80):
            pos, dist = chase_step(pos, home, 30 * scale)
            place(pos)
            if dist < 4:
                break
            time.sleep(PACMAN_FRAME_S)
    except Exception as exc:  # noqa: BLE001
        log.info("pac-man falhou: %s", exc)
    finally:
        js("parado")
        try:
            bridge._chaser.hide()
        except Exception:  # noqa: BLE001
            log.info("pac-man: não consegui esconder a janela")
        bridge._pac_running = False


def source_fingerprint(path: Path | None = None) -> str:
    """Impressão digital do código deste app (muda quando uma atualização troca o arquivo)."""
    import hashlib

    return hashlib.sha256(Path(path or __file__).read_bytes()).hexdigest()


def should_relaunch(changed_at: float | None, now: float, mode: str, up: bool, settle_s: float = 45) -> bool:
    """Reabre o app quando: o código mudou há um tempinho (a atualização terminou), o JARVIS já está de pé de
    novo e a ilha não está aberta (não interrompe você)."""
    return changed_at is not None and now - changed_at >= settle_s and up and mode != "painel"


REABRINDO = "--reabrindo"
ESPERA_SAIR_S = 20


def relaunch(bloqueio: bool = False) -> bool:
    """Abre uma cópia nova deste app (o pythonw do atalho) e deixa esta fechar. bloqueio: a janela grande continua aberta."""
    try:
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), REABRINDO, *(["--bloqueio"] if bloqueio else [])], cwd=str(Path(__file__).resolve().parent),  # noqa: S603
                         creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception as exc:  # noqa: BLE001
        log.info("não consegui reabrir o app: %s", exc)
        return False


def vigiar_marcas(bridge: Bridge, every: float = 1) -> None:
    """V9.6.3: confere se cada página soube que está escondida ou à vista (só fala com ela se algo mudou ou uma tentativa falhou)."""
    falhou: set[str] = set()
    volta = 0

    def tenta(o_que: str, fn) -> None:  # uma falha na leitura do Windows não pode impedir de acertar as marcas, nem o contrário
        try:
            fn()
            falhou.discard(o_que)
        except Exception as exc:  # noqa: BLE001
            if o_que not in falhou:
                log.info("%s falhou: %s", o_que, exc)
            falhou.add(o_que)

    while not bridge._quitting:
        time.sleep(every)
        if bridge._quitting:  # as janelas já estão fechando
            return
        volta += 1
        tenta("conferir as janelas", bridge._conferir_janela)
        if volta % 5 == 0:
            tenta("acertar as marcas das janelas", bridge._reconciliar)


def watch_self_update(bridge: Bridge, every: float = 30) -> None:
    """V8.5.0: depois de uma atualização que mexeu neste app, ele se reabre sozinho (sem atalho nem CMD)."""
    if getattr(sys, "frozen", False):
        return
    try:
        start = source_fingerprint()
    except OSError:
        return
    changed_at = None
    while not bridge._quitting:
        time.sleep(every)
        try:
            if changed_at is None and source_fingerprint() != start:
                changed_at = time.time()
                log.info("o código do app mudou (atualização): vou reabrir quando o JARVIS voltar")
        except OSError:
            continue
        if should_relaunch(changed_at, time.time(), bridge._mode, jarvis_up()):
            log.info("reabrindo o app com a versão nova")
            # V9.6.3: aberto com --bloqueio e ainda com a janela grande na tela: ela volta. Se o senhor já a fechou ou minimizou, não pula na frente dele
            if relaunch(abrir_no_bloqueio(sys.argv[1:]) and bridge._main_shown and not bridge._main_min):
                bridge.quit()
            return


def listen_hotkey(bridge: Bridge, name: str) -> None:
    """Tecla de atalho global (Windows): manda a janela do JARVIS começar a ouvir."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    mods, vk = hotkey_spec(name)
    if not user32.RegisterHotKey(None, 1, mods, vk):
        return
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
        if msg.message == 0x0312 and bridge._main:  # WM_HOTKEY
            bridge.talk()


QUIT_GRACE_S = 5.0  # V9.6.2: depois do ⏻, se o app ainda não saiu (alguma janela presa), sai à força


def stop_services() -> bool:
    """V9.6.2: roda o Parar-JARVIS.bat solto do app (continua depois que o app sai). True se rodou.

    Abre na janelinha dele ("Encerrando serviços… [OK]", fecha sozinha em 3 s): nada de processo escondido aqui, que
    o antivírus estranha (V8.1.1, test_desktop_80)."""
    bat = Path(JARVIS_ROOT) / "Parar-JARVIS.bat"
    if not bat.exists():
        log.warning("Parar-JARVIS.bat não encontrado em %s", bat)
        return False
    flags = 0
    if os.name == "nt":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NEW_CONSOLE
    subprocess.Popen(["cmd.exe", "/c", str(bat)], cwd=str(bat.parent), creationflags=flags,  # noqa: S603
                     close_fds=True)
    return True


def force_exit() -> None:
    """V9.6.2: o ⏻ fechou as janelas mas o processo não terminou: encerra de vez para soltar a trava de instância
    única (senão o próximo clique no atalho não abre nada)."""
    log.info("o app não terminou depois de sair: encerrando o processo")
    logging.shutdown()
    os._exit(0)


MUTEX_NAME = r"Local\JARVIS.AppIlha"
_mutex = None  # fica guardado enquanto o app roda (o Windows solta a trava quando o processo sai)


def single_instance(name: str = MUTEX_NAME) -> bool:
    """V9.6.2: só um app com a ilha por vez. Ao entrar no Windows, o JARVIS pode abrir o app (ligar_jarvis.py) e o
    usuário pode clicar no atalho também: antes isso abria duas ilhas. Devolve False se outro app já estiver aberto."""
    global _mutex
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        k32.CreateMutexW.restype = wintypes.HANDLE
        handle = k32.CreateMutexW(None, False, name)
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            k32.CloseHandle(handle)
            return False
        _mutex = handle
    except Exception as exc:  # noqa: BLE001 - sem a trava, abre do mesmo jeito (como antes)
        log.info("trava de instância única indisponível: %s", exc)
    return True


def pode_abrir(reabrindo: bool) -> bool:
    """V9.6.3: False = há outro app aberto de verdade (e a janela dele já veio para a frente).

    Na atualização, a cópia nova nasce antes de a antiga terminar de sair. Ela via a trava, achava que o app "já estava
    aberto" e fechava também: a ilha sumia até alguém clicar no atalho (24/12, 12:00). Trava sem janela para mostrar é
    um app saindo: espera a vez dele acabar."""
    fim = time.monotonic() + ESPERA_SAIR_S
    tentou = reabrindo  # mostra a janela uma vez no começo e, no máximo, outra no fim (eram até 40, roubando o foco)
    while not single_instance():
        if not tentou:
            tentou = True
            if show_running_app():
                log.info("o app já estava aberto: mostrei a janela dele")
                return False
        if time.monotonic() >= fim:
            log.info("o outro app não saiu em %d s: não abri outra ilha", ESPERA_SAIR_S)
            show_running_app()
            return False
        time.sleep(0.5)
    return True


_sem_janela = False  # já foi dito no log que a janela grande não foi achada


def estado_da_janela() -> tuple[bool, bool] | None:
    """(à vista?, minimizada?) da janela grande DESTE processo, pelo Windows. None = não dá para saber."""
    global _sem_janela
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    u, pid, hwnd = _user32(), wintypes.DWORD(), None
    u.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    u.FindWindowExW.restype = wintypes.HWND
    for _ in range(20):  # outra janela pode ter o mesmo título (uma pasta "JARVIS" aberta no Explorador)
        hwnd = u.FindWindowExW(None, hwnd, None, "JARVIS")
        if not hwnd:
            break
        u.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        if pid.value == os.getpid():
            _sem_janela = False
            return bool(u.IsWindowVisible(wintypes.HWND(hwnd))), bool(u.IsIconic(wintypes.HWND(hwnd)))
    if not _sem_janela:  # confere todo segundo: uma linha só, até achar de novo
        _sem_janela = True
        log.info("não achei a janela grande do app: não dá para conferir se ela está à vista")
    return None


def show_running_app() -> bool:
    """V9.6.2: o app já está aberto: traz a janela grande dele para a frente (em vez de abrir outra ilha).
    True = há uma janela e ela foi mostrada, mesmo que o Windows não tenha dado o foco do teclado a ela."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        u = _user32()
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        hwnd = u.FindWindowW(None, "JARVIS") or u.FindWindowW(None, ISLAND_TITLE)  # V9.6.2: sem a janela grande, a ilha
        if not hwnd:
            log.info("o app aberto não tem janela para mostrar")  # V9.6.2: antes saía calado
            return False
        u.ShowWindow(hwnd, 9)  # SW_RESTORE (também mostra a janela escondida)
        if not focus_window(int(hwnd)):
            log.info("o Windows não deu o foco à janela do app")
        return True
    except Exception as exc:  # noqa: BLE001
        log.info("não consegui mostrar o app aberto: %s", exc)
        return False


def _maximizar(window) -> None:
    try:
        window.maximize()
    except Exception as exc:  # noqa: BLE001 - pywebview antigo: fica no tamanho padrão
        log.info("não consegui maximizar a janela: %s", exc)


def main() -> None:
    # V8.6.3: o fundo padrão do navegador embutido (WebView2) é BRANCO e aparecia nas pontas da pílula e em volta do
    # Pac-Man. Preto combina com tudo do app (e é o que fica por baixo das partes recortadas).
    os.environ.setdefault("WEBVIEW2_DEFAULT_BACKGROUND_COLOR", "FF000000")
    set_app_id()  # V9.5.9: antes de qualquer janela (a barra de tarefas lê o ID quando a janela nasce)
    import webview  # pywebview

    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(filename=str(LOG_DIR / "app.log"), level=logging.INFO, format="%(asctime)s %(message)s", encoding="utf-8")
        log.info("app %s abrindo (pywebview %s)", VERSION, getattr(webview, "__version__", "?"))
    except Exception:  # noqa: BLE001
        pass

    if not pode_abrir(REABRINDO in sys.argv):  # V9.6.2: já há uma ilha aberta: mostra o app que já está rodando e sai
        return
    if not jarvis_up() and not start_jarvis():
        webview.create_window("JARVIS", html=(
            "<body style='background:#0b0d12;color:#eef2f7;font-family:sans-serif;display:grid;place-items:center;height:100vh;margin:0'>"
            "<div style='text-align:center'><h2>O JARVIS não está rodando</h2>"
            f"<p>Abra a pasta do JARVIS ({JARVIS_ROOT}) e rode o Iniciar-JARVIS.bat. Depois abra o atalho JARVIS de novo.</p></div></body>"))
        webview.start()
        return
    cfg = (get_json(f"{API}/api/desk") or {}).get("ilha") or {}
    bridge = Bridge()
    bridge._size = cfg.get("tamanho", "media")
    try:
        bridge._pos = min(1.0, max(0.0, float(cfg.get("posicao", 0.5))))
    except (TypeError, ValueError):
        bridge._pos = 0.5
    bridge._padrao = {"posicao": bridge._pos, "tamanho": bridge._size}
    bridge._telas = ler_telas()  # V9.6.8
    bridge._dpi_app = escala_do_app(0, bridge._telas)
    bridge.island_config({"tela": cfg.get("tela"), "telas": cfg.get("telas")})  # ainda sem janela: só carrega
    if cfg.get("painel") in PANEL_SIZES:
        bridge._panel = cfg["painel"]
    bridge._autohide = cfg.get("ocultar", True) is not False
    island_on = cfg.get("ligada", True)
    bloqueio = abrir_no_bloqueio(sys.argv[1:])  # V9.6.2: ao entrar no Windows, a janela grande já na tela de bloqueio
    bridge._main_shown = bloqueio or not island_on
    # V8.1.3: com a ilha ligada, a janela do JARVIS começa escondida e só aparece quando você clica na ilha
    bridge._main = webview.create_window("JARVIS", f"{FRONT}/?desk=1&app=windows", width=1280, height=820, min_size=(900, 600),
                                        background_color="#0b0d12", js_api=bridge, text_select=True,
                                        hidden=island_on and not bloqueio)
    bridge._main.events.closing += bridge.on_main_closing
    bridge._main.events.shown += lambda: set_window_icon("JARVIS")  # V9.5.9: ícone do JARVIS, não o do Python
    if bloqueio:
        log.info("aberto ao entrar no Windows: janela grande na tela de bloqueio")
        bridge._main.events.shown += lambda: _maximizar(bridge._main)
    # V9.6.3: minimizada também congela
    bridge._main.events.minimized += lambda: bridge._main_mark(True)
    bridge._main.events.restored += lambda: bridge._main_mark(False)
    bridge._main.events.maximized += lambda: bridge._main_mark(False)
    bridge._main.events.loaded += lambda: bridge._main_mark()  # página nova (começa escondida, ou recarregou): conta de novo como ela está
    if island_on:
        screens = webview.screens
        bridge._screen_w = screens[0].width if screens else 1920
        x, y, w, h = island_position(bridge._screen_w, bridge._size, "mini", bridge._pos)
        # V8.1.2: sem transparent (o clique atravessava); a pílula é recortada no shown (SetWindowRgn)
        bridge._island = webview.create_window(ISLAND_TITLE, f"{FRONT}/?ilha=1", x=x, y=y, width=w, height=h, frameless=True,
                                              on_top=True, resizable=False, easy_drag=False, background_color="#000000",
                                              js_api=bridge, focus=True, min_size=(120, 30))  # o padrão (200x100) esticava a ilha
        bridge._island.events.loaded += lambda: bridge._mark(bridge._island, bridge._hidden)  # V9.6.3: a página nova não sabe que está escondida
        bridge._island.events.shown += lambda: bridge._assentar()  # V9.6.8: no monitor em que ela estava, na medida dele
        bridge._island.events.shown += lambda: shape_window(bridge._island, island_radius("mini", 9999))
        bridge._island.events.shown += lambda: set_window_icon(ISLAND_TITLE)  # V9.5.9
        # V8.6.0: a janelinha do modo Pac-Man (transparente e "atravessável": só o avatar aparece; começa escondida)
        bridge._chaser = create_chaser_window()
        threading.Thread(target=watch_island_clicks, args=(bridge,), daemon=True).start()
    threading.Thread(target=listen_hotkey, args=(bridge, cfg.get("atalho", "PageDown")), daemon=True).start()
    threading.Thread(target=vigiar_marcas, args=(bridge,), daemon=True).start()
    threading.Thread(target=watch_self_update, args=(bridge,), daemon=True).start()  # V8.5.0
    os.environ.setdefault("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--autoplay-policy=no-user-gesture-required")
    bridge._live = True  # V9.6.2: o ⏻ pode encerrar o processo se ele não terminar sozinho
    webview.start(private_mode=False, user_agent=USER_AGENT, storage_path=str(Path(os.getenv("APPDATA", ".")) / "JARVIS" / "webview"))


if __name__ == "__main__":
    main()
