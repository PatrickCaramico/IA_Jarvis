"""V9.6.2 (pedido do usuário): "quando eu ligar o PC, o JARVIS já abre no modo bloqueio e avisa que o sistema foi
ligado; quando eu desligar, ele fala: sistema desligando, senhor."

LIGAR. Quem sabe que o PC acabou de ligar é o scripts/ligar_jarvis.py, chamado pelos gatilhos da entrada no Windows
("--logon"). Ele deixa a marca logs/entrada_windows.json ({"at", "chave", "via"}) logo antes de ligar o backend. Ao
subir, o backend (serviço abaixo) lê a marca e, se ela é desta entrada e ainda não foi anunciada:
  - bloqueia a central de verdade (modules/access.py), mesmo se uma atualização tivesse deixado a marca de "voltar
    liberado";
  - quando a central responde (a mesma hora em que o app abre), fala uma frase curta ("Sistema ligado, senhor. Tudo
    pronto."), com uma frase a mais se o atalho do Windows falhou e foi a reserva que ligou.
A chave anunciada fica em data/ligar_desligar.json: religadas comuns (atualização, guardião, Iniciar manual, botão
LIGAR do site) não deixam marca nova, e a marca velha já foi usada. Nada é dito se a marca é de antes de o PC ligar.

DESLIGAR. No Windows, o aviso de desligamento (WM_QUERYENDSESSION / WM_ENDSESSION) só chega para quem tem uma janela.
O backend roda sem janela (pythonw), então cria uma janela invisível só para isso, numa thread própria. Ao receber o
aviso: grava logs/desligando.flag (o guardião e o ouvido não religam o JARVIS enquanto o PC desliga), segura o
desligamento com ShutdownBlockReasonCreate ("O JARVIS está se despedindo") e toca o áudio JÁ PRONTO (gerado quando o
JARVIS liga, porque no desligamento a rede pode já ter caído) por no máximo 4 s; depois solta. Responde sempre "pode
desligar": nunca impede o desligamento. O Windows não diz se é desligar ou reiniciar (só se é "sair da conta"), então
a fala é a mesma para os dois.

Quem fala no desligamento é o backend, com ou sem o app aberto (os dois falando juntos seria pior). O app Windows só
não pode segurar o desligamento (ele escondia a janela em vez de fechar; veja desktop/jarvis_desktop.py).

Preferências: "abrir_ao_entrar" ganhou "bloqueio" (o app na tela de bloqueio, o novo padrão) e
"avisar_ligar_desligar" (padrão: ligado) liga e desliga as duas falas.
"""
from __future__ import annotations

import asyncio
import logging
import os
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.ligar_desligar")

_PATH = settings.DATA_DIR / "ligar_desligar.json"
AUDIO_DIR = settings.DATA_DIR / "voz_ligar_desligar"
LOGS = settings.BASE_DIR / "logs"
MARCA = "entrada_windows.json"  # o mesmo nome do scripts/ligar_jarvis.py
FLAG_DESLIGANDO = "desligando.flag"  # o mesmo nome do scripts/ligar_jarvis.py (guardião e ouvido leem)
MARCA_VALE_S = 15 * 60  # marca mais velha que isso não é desta entrada (o backend sobe em menos de 1 min)
PRONTO_ESPERA_S = 90  # espera a central (porta 5173) responder antes de falar; passou disso, fala assim mesmo
DESPEDIDA_MAX_S = 4.0  # nunca segura o desligamento mais que isso
REVISAR_S = 10 * 60  # confere o áudio da despedida (voz trocada, preferência mudada)
BLOCK_REASON = "O JARVIS está se despedindo"

FRASES_LIGAR = (
    "Sistema ligado, senhor. Tudo pronto.",
    "Sistema online, senhor. Às suas ordens.",
    "{saudacao}, senhor. Sistema ligado e pronto.",
    "Sistemas no ar, senhor. Pronto quando o senhor estiver.",
)
NOTA_RESERVA = "O atalho do Windows não me chamou desta vez; liguei pela reserva."
FRASES_DESLIGAR = {
    "desligar": "Sistema desligando, senhor.",
    "sair": "Encerrando a sessão, senhor.",
}
ENDSESSION_LOGOFF = 0x80000000


# --------------------------------------------------------------------------- estado e preferências
def _load() -> dict:
    try:
        data = safe_io.read_json(_PATH) if _PATH.exists() else {}
    except (OSError, ValueError):
        log.warning("ligar_desligar.json ilegível; começando do zero.", exc_info=True)
        data = {}
    return data if isinstance(data, dict) else {}


def _save(data: dict) -> None:
    safe_io.write_json(_PATH, data)


def avisar() -> bool:
    """Avisar por voz ao ligar e ao desligar (Configurações › Inicialização)."""
    from modules import prefs

    return prefs.get_all().get("avisar_ligar_desligar", True) is not False


def migrar_abrir() -> bool:
    """Uma vez só: quem estava no antigo padrão "app" (só a ilha) passa para "bloqueio" (o app na tela de bloqueio),
    que é o que o usuário pediu. Quem escolheu "nada" ou "central" fica como está; depois disso, vale a escolha."""
    from modules import prefs

    p = prefs.get_all()
    if p.get("abrir_bloqueio_migrado"):
        return False
    patch: dict = {"abrir_bloqueio_migrado": True}
    if p.get("abrir_ao_entrar", "app") == "app":
        patch["abrir_ao_entrar"] = "bloqueio"
    prefs.update(patch)
    if "abrir_ao_entrar" in patch:
        log.info("Ao entrar no Windows: passou a abrir o app na tela de bloqueio (novo padrão da V9.6.2).")
    return "abrir_ao_entrar" in patch


# --------------------------------------------------------------------------- ligar
def ler_marca(logs: Optional[Path] = None) -> Optional[dict]:
    path = (logs or LOGS) / MARCA
    try:
        data = safe_io.read_json(path) if path.exists() else None
    except (OSError, ValueError):
        log.warning("Marca da entrada no Windows ilegível (%s).", path, exc_info=True)
        return None
    return data if isinstance(data, dict) else None


def boot_time() -> Optional[float]:
    """Quando o PC ligou (None se não der para saber)."""
    try:
        import psutil

        return float(psutil.boot_time())
    except Exception:  # noqa: BLE001 - sem a hora, a marca vale só pelo prazo
        log.debug("Sem a hora em que o PC ligou", exc_info=True)
        return None


def deve_anunciar(marca: Optional[dict], estado: dict, agora: float, boot: Optional[float] = None) -> bool:
    """A decisão de falar "sistema ligado": só uma vez por entrada no Windows, e só logo depois dela."""
    if not marca:
        return False
    try:
        at = float(marca.get("at") or 0)
    except (TypeError, ValueError):
        return False
    chave = str(marca.get("chave") or "")
    if not chave or chave == str(estado.get("ultima_chave") or ""):
        return False  # já anunciada (religada do guardião, atualização, Iniciar manual...)
    if not 0 <= agora - at <= MARCA_VALE_S:
        return False
    if boot and at < boot - 60:
        return False  # marca de antes de o PC ligar (o JARVIS caiu e voltou muito depois)
    return True


def frase_ligar(n: int, via: str = "", agora: Optional[float] = None) -> str:
    """A frase ao ligar (varia a cada entrada) e, se foi a reserva que ligou, uma frase a mais."""
    from core import speech

    base = FRASES_LIGAR[n % len(FRASES_LIGAR)]
    if "{saudacao}" in base:
        base = base.format(saudacao=speech.time_greeting())
    if via in ("run", "tarefa"):
        base = f"{base} {NOTA_RESERVA}"
    return base


def _central_responde(timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 5173), timeout=timeout):
            return True
    except OSError:
        return False


async def esperar_pronto(responde: Optional[Callable[[], bool]] = None, prazo_s: float = PRONTO_ESPERA_S,
                         passo_s: float = 2.0) -> bool:
    """Espera a central responder (é quando o app abre). Devolve se ela respondeu dentro do prazo."""
    responde = responde or _central_responde
    fim = time.monotonic() + prazo_s
    while time.monotonic() < fim:
        if await asyncio.to_thread(responde):
            return True
        await asyncio.sleep(passo_s)
    return False


async def ao_ligar(agora: Optional[float] = None, boot: Optional[float] = None,
                   pronto: Optional[Callable[[], object]] = None, falar=None) -> Optional[str]:
    """Ao subir o backend: se o PC acabou de ligar, bloqueia a central e fala. Devolve a frase dita (ou None)."""
    from modules import access

    agora = agora if agora is not None else time.time()
    marca = await asyncio.to_thread(ler_marca)
    estado = await asyncio.to_thread(_load)
    if boot is None:
        boot = await asyncio.to_thread(boot_time)
    if not deve_anunciar(marca, estado, agora, boot):
        return None
    n = int(estado.get("anuncios") or 0)
    # grava ANTES de falar: se o backend cair no meio, a religada do guardião não repete a fala
    await asyncio.to_thread(_save, {**estado, "ultima_chave": str(marca["chave"]), "anuncios": n + 1,
                                    "ultimo_ligar": agora, "via": str(marca.get("via") or "")})
    access.lock("ligou_pc")
    log.info("O PC acabou de ligar (entrada %s, via %s): central bloqueada.", marca["chave"], marca.get("via") or "atalho")
    try:
        from core import speech

        await speech.broadcast_access()
    except Exception:  # noqa: BLE001 - a tela pega o estado ao conectar
        log.exception("Não consegui avisar as telas do bloqueio ao ligar")
    if not await asyncio.to_thread(avisar):
        return None
    await (pronto() if pronto else esperar_pronto())
    frase = frase_ligar(n, str(marca.get("via") or ""))
    try:
        if falar is None:
            from core import speech

            falar = speech.say_quietly
        await falar(frase)
    except Exception:  # noqa: BLE001
        log.exception("Não consegui falar o aviso de sistema ligado")
        return None
    return frase


# --------------------------------------------------------------------------- áudio da despedida
def caminho_audio(tipo: str, base: Optional[Path] = None) -> Path:
    return (base or AUDIO_DIR) / f"{tipo}.mp3"


def assinatura_voz() -> str:
    from modules import tts

    return "|".join(tts.voice_params())


async def preparar_despedida(render=None, base: Optional[Path] = None) -> dict:
    """Deixa o áudio do desligamento pronto em disco (gerado com a rede no ar). Sem o aviso ligado, apaga.
    Devolve {tipo: "pronto" | "gerado" | "falhou" | "apagado"}."""
    base = base or AUDIO_DIR
    resultado: dict = {}
    if not await asyncio.to_thread(avisar):
        for tipo in FRASES_DESLIGAR:
            try:
                caminho_audio(tipo, base).unlink(missing_ok=True)
                resultado[tipo] = "apagado"
            except OSError:
                log.warning("Não consegui apagar o áudio da despedida (%s).", tipo, exc_info=True)
        return resultado
    if render is None:
        from modules import tts

        render = tts.render_file
    estado = await asyncio.to_thread(_load)
    feitas = dict(estado.get("despedida") or {})
    voz = await asyncio.to_thread(assinatura_voz)
    base.mkdir(parents=True, exist_ok=True)
    mudou = False
    for tipo, texto in FRASES_DESLIGAR.items():
        destino = caminho_audio(tipo, base)
        assinatura = f"{voz}|{texto}"
        if destino.is_file() and destino.stat().st_size > 0 and feitas.get(tipo) == assinatura:
            resultado[tipo] = "pronto"
            continue
        temp = destino.with_suffix(".tmp")
        try:
            await asyncio.wait_for(render(texto, str(temp)), timeout=30)
            os.replace(temp, destino)
            feitas[tipo] = assinatura
            resultado[tipo] = "gerado"
            mudou = True
        except Exception:  # noqa: BLE001 - sem o áudio, o desligamento só não fala (fica no log)
            log.exception("Não consegui preparar o áudio da despedida (%s)", tipo)
            resultado[tipo] = "falhou"
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
    if mudou:
        await asyncio.to_thread(_save, {**(await asyncio.to_thread(_load)), "despedida": feitas})
    return resultado


# --------------------------------------------------------------------------- desligar (Windows)
def tipo_desligamento(lparam: int) -> str:
    """O Windows só diz se é sair da conta (ENDSESSION_LOGOFF); desligar e reiniciar chegam iguais."""
    return "sair" if int(lparam) & ENDSESSION_LOGOFF else "desligar"


def marcar_desligando(tipo: str, logs: Optional[Path] = None) -> None:
    path = (logs or LOGS) / FLAG_DESLIGANDO
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{int(time.time())} {tipo}", encoding="ascii")  # sinal simples (o guardião lê só a data)
    except OSError:
        log.exception("Não consegui marcar que o PC está desligando")


def limpar_desligando(logs: Optional[Path] = None) -> None:
    try:
        ((logs or LOGS) / FLAG_DESLIGANDO).unlink(missing_ok=True)
    except OSError:
        log.warning("Não consegui apagar a marca de desligamento", exc_info=True)


class Despedida:
    """O que fazer quando o Windows avisa que vai desligar (parte testável: o Windows entra como funções)."""

    def __init__(self, tocar: Callable[[str, float], bool], bloquear: Callable[[int, str], object],
                 soltar: Callable[[int], object], avisar_fn: Callable[[], bool] = avisar,
                 base: Optional[Path] = None, logs: Optional[Path] = None) -> None:
        self.tocar, self.bloquear, self.soltar, self.avisar = tocar, bloquear, soltar, avisar_fn
        self.base, self.logs = base, logs
        self.ultima: Optional[float] = None

    def perguntou(self, hwnd: int, lparam: int, agora: Optional[float] = None) -> bool:
        """WM_QUERYENDSESSION. Devolve SEMPRE True (pode desligar); fala antes, se der, por no máximo 4 s."""
        agora = agora if agora is not None else time.monotonic()
        tipo = tipo_desligamento(lparam)
        marcar_desligando(tipo, self.logs)
        if self.ultima is not None and agora - self.ultima < 60:
            return True  # o Windows pergunta de novo (desligamento cancelado e repetido): não fala duas vezes
        self.ultima = agora
        log.info("O Windows avisou: %s.", "saindo da conta" if tipo == "sair" else "desligando ou reiniciando")
        try:
            if not self.avisar():
                return True
        except Exception:  # noqa: BLE001 - na dúvida, fala (o padrão é ligado)
            log.exception("Não consegui ler a preferência do aviso ao desligar")
        audio = caminho_audio(tipo, self.base)
        if not audio.is_file():
            log.warning("Desligando sem a fala: o áudio da despedida não estava pronto (%s).", audio.name)
            return True
        bloqueou = False
        try:
            bloqueou = bool(self.bloquear(hwnd, BLOCK_REASON))
            self.tocar(str(audio), DESPEDIDA_MAX_S)
        except Exception:  # noqa: BLE001 - nunca atrapalha o desligamento
            log.exception("Falha ao tocar a despedida")
        finally:
            if bloqueou:
                try:
                    self.soltar(hwnd)
                except Exception:  # noqa: BLE001
                    log.exception("Falha ao soltar o desligamento")
        return True

    def encerrou(self, vai_encerrar: bool) -> None:
        """WM_ENDSESSION: False = o desligamento foi cancelado (outro programa segurou): o guardião volta a valer."""
        if vai_encerrar:
            log.info("Windows encerrando a sessão: até logo.")
            for handler in logging.getLogger().handlers:  # grava o que falta do log antes de o processo acabar
                try:
                    handler.flush()
                except Exception:  # noqa: BLE001
                    pass
        else:
            limpar_desligando(self.logs)
            self.ultima = None
            log.info("O desligamento do Windows foi cancelado; sigo no ar.")


def tocar_mci(caminho: str, prazo_s: float) -> bool:
    """Toca o áudio pelo MCI do Windows (sem pygame nem rede) e para no prazo. Devolve se tocou."""
    import ctypes

    winmm = ctypes.WinDLL("winmm")
    send = winmm.mciSendStringW
    send.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]
    send.restype = ctypes.c_uint
    alias = "jarvis_despedida"
    if send(f'open "{caminho}" type mpegvideo alias {alias}', None, 0, None) != 0:
        return False
    try:
        if send(f"play {alias}", None, 0, None) != 0:
            return False
        buf = ctypes.create_unicode_buffer(64)
        fim = time.monotonic() + prazo_s
        time.sleep(0.15)
        while time.monotonic() < fim:
            send(f"status {alias} mode", buf, 64, None)
            if buf.value != "playing":
                break
            time.sleep(0.1)
        return True
    finally:
        send(f"close {alias}", None, 0, None)


def _janela_de_aviso(despedida: Despedida) -> None:
    """Janela invisível (topo, sem mostrar) que recebe o aviso de desligamento. Roda numa thread própria."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    lresult = ctypes.c_ssize_t
    wndproc_t = ctypes.WINFUNCTYPE(lresult, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = lresult
    user32.ShutdownBlockReasonCreate.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
    user32.ShutdownBlockReasonDestroy.argtypes = [wintypes.HWND]

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", wndproc_t), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                    ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

    despedida.bloquear = lambda hwnd, texto: user32.ShutdownBlockReasonCreate(hwnd, texto)
    despedida.soltar = lambda hwnd: user32.ShutdownBlockReasonDestroy(hwnd)

    def proc(hwnd, msg, wparam, lparam):
        if msg == 0x0011:  # WM_QUERYENDSESSION
            despedida.perguntou(int(hwnd or 0), int(lparam or 0))
            return 1  # sempre "pode desligar"
        if msg == 0x0016:  # WM_ENDSESSION
            despedida.encerrou(bool(wparam))
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    # tipos de 64 bits em tudo: sem eles, o ctypes corta o endereço do módulo em 32 bits e o RegisterClassW quebra
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.RegisterClassW.restype = wintypes.ATOM
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = wintypes.BOOL
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = lresult
    kernel32.SetProcessShutdownParameters.argtypes = [wintypes.DWORD, wintypes.DWORD]
    callback = wndproc_t(proc)
    hinst = kernel32.GetModuleHandleW(None)
    classe = WNDCLASSW()
    classe.lpfnWndProc = callback
    classe.hInstance = hinst
    classe.lpszClassName = f"JarvisAvisoDesligamento{os.getpid()}"
    if not user32.RegisterClassW(ctypes.byref(classe)):
        log.warning("Aviso de desligamento: não consegui registrar a janela (erro %s).", ctypes.get_last_error())
        return
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                       wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    user32.CreateWindowExW.restype = wintypes.HWND
    hwnd = user32.CreateWindowExW(0x80, classe.lpszClassName, "JARVIS - aviso de desligamento", 0x80000000,
                                  0, 0, 0, 0, None, None, hinst, None)  # WS_EX_TOOLWINDOW, WS_POPUP, nunca mostrada
    if not hwnd:
        log.warning("Aviso de desligamento: não consegui criar a janela (erro %s).", ctypes.get_last_error())
        return
    # entre os primeiros a saber do desligamento: a caixa de som ainda está de pé quando a despedida toca
    kernel32.SetProcessShutdownParameters(0x380, 0)
    log.info("Aviso de desligamento do Windows pronto.")
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:  # 0 = WM_QUIT, -1 = erro
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
    _ = callback  # mantém a função viva enquanto a janela existir


_escutando = False


def escutar_desligamento() -> bool:
    """Liga a janela de aviso (uma vez por processo, só no Windows). Devolve se ligou agora."""
    global _escutando
    if sys.platform != "win32" or _escutando:
        return False
    _escutando = True
    despedida = Despedida(tocar=tocar_mci, bloquear=lambda h, t: False, soltar=lambda h: None)
    threading.Thread(target=_janela_de_aviso, args=(despedida,), name="jarvis-aviso-desligamento", daemon=True).start()
    return True


# --------------------------------------------------------------------------- serviço
async def servico() -> None:
    """Ao subir: limpa a marca de desligamento antiga, ajusta a preferência, anuncia (se o PC acabou de ligar),
    prepara o áudio da despedida e fica ouvindo o desligamento. Depois, confere o áudio a cada 10 min."""
    await asyncio.to_thread(limpar_desligando)
    try:
        await asyncio.to_thread(migrar_abrir)
    except Exception:  # noqa: BLE001
        log.exception("Não consegui ajustar a preferência de abrir ao entrar")
    try:
        escutar_desligamento()
    except Exception:  # noqa: BLE001 - sem a janela, o JARVIS só não se despede
        log.exception("Não consegui ligar o aviso de desligamento do Windows")
    try:
        await ao_ligar()
    except Exception:  # noqa: BLE001
        log.exception("Falha no aviso de sistema ligado")
        from modules import event_log

        event_log.add("error", "Não consegui avisar que o sistema ligou.", "veja logs/jarvis.log")
    while True:
        try:
            await preparar_despedida()
        except Exception:  # noqa: BLE001
            log.exception("Falha ao preparar o áudio da despedida")
        await asyncio.sleep(REVISAR_S)


def reset_for_tests() -> None:
    global _escutando
    _escutando = False

