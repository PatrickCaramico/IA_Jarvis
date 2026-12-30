"""V9.6.3 (companheiro de jogo): a partida de agora e as sessões que terminaram.

Um serviço (skills/companheiro.py) olha a cada 10 s se há um jogo na frente. Só guarda o NOME do jogo e o tempo, neste PC.
O título da janela só é usado quando o programa está numa pasta de jogos (em outro programa ele pode ser pessoal) ou, num java.exe ou
javaw.exe, para ver se começa por "Minecraft" e a versão.
"tô jogando Elden Ring" cria a partida à mão (videogame com placa de captura, por exemplo); "parei de jogar" encerra.
Marcadores e ideias não moram aqui: ficam no estúdio (data/estudio.json), que o "desfaz" alcança.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from typing import Any, Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.partida")
_PATH = settings.DATA_DIR / "partida.json"
VOLTA_S = 300         # saiu do jogo por menos que isso (alt-tab, tela de carregar): é a mesma sessão
MAX_MANUAL_S = 4 * 3600  # esqueceu de dizer "parei de jogar"
MIN_SESSAO_S = 300
MAX_SESSOES = 60
GRAVA_S = 60
_PASTAS = re.compile(r"\\(?:steamapps\\common|epic games|riot games|xboxgames|gog games|gog galaxy\\games|ea games|"
                     r"ubisoft game launcher\\games|rockstar games|battle\.net games|roblox)\\", re.I)
# V9.6.8: "Minecraft.exe" é o iniciador, não o jogo: aberto na segunda tela, sem ninguém jogando, ele segurava os cartões do briefing.
_LANCADORES = {"steam.exe", "epicgameslauncher.exe", "riotclientservices.exe", "minecraft.exe", "minecraftlauncher.exe"}
# O Minecraft Java roda num javaw.exe comum: o que o denuncia é a pasta do Java que o iniciador baixou (4297127D64EC6 é a da loja).
# São as pastas de verdade, uma a uma: antes bastava "minecraft" em qualquer ponto do caminho, e um programa Java qualquer guardado
# em "projetos-minecraft" virava jogo.
_JAVAS = {"java.exe", "javaw.exe"}
_MINECRAFT_JAVA = re.compile(r"\\(?:\.minecraft|curseforge\\minecraft\\install|minecraft launcher(?:\\content)?|"
                             r"microsoft\.4297127d64ec6_[^\\]+\\localcache\\local)\\runtime\\(?:[^\\]+\\)*javaw?\.exe$", re.I)
# Iniciador de terceiros (Prism, MultiMC, TLauncher), Java escolhido à mão, ou caminho que o Windows não deixa ver: vale o título que o
# próprio jogo põe, "Minecraft 1.21.4" ("Minecraft* ..." com mods). Cliente que troca o título e usa Java próprio só conta em tela cheia.
_MINECRAFT_TITULO = re.compile(r"^minecraft\*?\s+\d", re.I)
_SERVIDOR = re.compile(r"^minecraft server\b", re.I)  # a janela do servidor oficial

_lock = threading.RLock()
_agora: dict[str, Any] = {}  # {jogo, inicio, visto, segundos, manual}
_gravou = 0.0


# ------------------------------------------------------------------ o que está na frente
def _pid_frente() -> int:
    if os.name != "nt":
        return 0
    import ctypes
    from ctypes import wintypes

    pid = wintypes.DWORD()
    ctypes.windll.user32.GetWindowThreadProcessId(ctypes.windll.user32.GetForegroundWindow(), ctypes.byref(pid))
    return pid.value


def _caminho_frente() -> str:
    import psutil

    pid = _pid_frente()
    try:
        return psutil.Process(pid).exe() if pid else ""
    except (psutil.Error, ValueError, OSError):
        return ""  # jogo com proteção não deixa ver a pasta


def _abriu_o_jogo(pid: int) -> Optional[bool]:
    """Este Java abriu o jogo (e não um servidor ou outro .jar)? None = não deu para saber.
    A linha de comando do jogo leva a senha da sessão da conta: só se procura "--gameDir" nela, e nada dela é guardado nem registrado."""
    import psutil

    try:
        p = psutil.Process(pid) if pid else None
        linha = p.cmdline() if p and p.name().lower() in _JAVAS else []
    except (psutil.Error, ValueError, OSError):
        return None
    return any(a.lower().startswith("--gamedir") for a in linha) if linha else None


def minecraft_java(processo: str, caminho: str = "", titulo: str = "", pid: int = 0) -> bool:
    """V9.6.8: este Java é o Minecraft? Pelo título com a versão, ou pela pasta do Java do iniciador MAIS o jeito como foi aberto:
    um servidor ou outro .jar rodando com esse mesmo Java não é jogo. Sem conseguir ver como foi aberto, vale a pasta."""
    if (processo or "").lower() not in _JAVAS:
        return False
    if _MINECRAFT_TITULO.match(titulo or ""):
        return True
    return bool(_MINECRAFT_JAVA.search(caminho or "")) and not _SERVIDOR.search(titulo or "") and _abriu_o_jogo(pid) is not False


def java_da_frente(processo: str) -> dict[str, Any]:
    """O caminho e o número do Java na frente (para o foco, que só tinha o título). Outro programa: nada."""
    return {"caminho": _caminho_frente(), "pid": _pid_frente()} if (processo or "").lower() in _JAVAS else {}


def e_jogo(processo: str, caminho: str, titulo: str = "", pid: int = 0) -> bool:
    """V9.6.8: programa conhecido como jogo, pelo nome ou pela pasta, esteja em tela cheia ou em janela."""
    from skills import foco

    exe = (processo or "").lower()
    return exe not in _LANCADORES and (exe in foco.JOGOS_EXE or bool(_PASTAS.search(caminho or "")) or minecraft_java(exe, caminho, titulo, pid))


def jogo_da_frente() -> str:
    """O nome do jogo na frente, ou "". Vídeo, navegador e a própria central não contam."""
    from modules import palavra_jarvis
    from skills import foco
    from skills.tempo_de_tela import friendly

    try:
        exe, titulo = foco.janela_frente()
        if not exe or exe in palavra_jarvis.NOT_GAMES or exe in _LANCADORES:
            return ""
        de_jogo = e_jogo(exe, _caminho_frente(), titulo, _pid_frente())
        if not de_jogo and not palavra_jarvis._in_game():  # noqa: SLF001
            return ""
        nome = " ".join(re.sub(r"[^\w\s:'’&.+-]", " ", titulo).split())[:50] if de_jogo else ""
        return nome or friendly(exe)
    except Exception:  # noqa: BLE001 - sem saber o que está na frente, não há partida
        log.exception("Partida: não consegui ver o programa da frente")
        return ""


# ------------------------------------------------------------------ dados
def _ler() -> dict[str, Any]:
    try:
        d = safe_io.read_json(_PATH)
    except FileNotFoundError:
        d = {}
    except (OSError, ValueError):
        log.exception("Partida: não consegui ler %s", _PATH.name)
        d = {}
    d = dict(d) if isinstance(d, dict) else {}
    d["sessoes"] = [s for s in d.get("sessoes") or [] if isinstance(s, dict) and "inicio" in s and "fim" in s]
    return d


def _gravar(agora: float) -> None:
    global _gravou
    _gravou = agora
    safe_io.write_json(_PATH, {**_ler(), "aberta": dict(_agora) or None})


def sessoes() -> list[dict[str, Any]]:
    return _ler()["sessoes"]


def atual() -> Optional[dict[str, Any]]:
    """A partida de agora (ou a que saiu da frente há menos de 5 minutos)."""
    with _lock:
        return dict(_agora) if _agora and not _venceu(time.time()) else None


def jogando() -> bool:
    """O senhor está jogando neste momento? (para a central de atenção)"""
    a = atual()
    return bool(a and a.get("manual")) or bool(jogo_da_frente())


def _venceu(agora: float) -> bool:
    return agora - _agora["visto"] > VOLTA_S if not _agora.get("manual") else agora - _agora["inicio"] > MAX_MANUAL_S


# ------------------------------------------------------------------ andamento
def retomar() -> None:
    """O backend religou no meio da partida: continua a mesma, se foi agora há pouco."""
    with _lock:
        a = _ler().get("aberta")
        if not _agora and isinstance(a, dict) and {"jogo", "inicio", "visto", "segundos"} <= set(a):
            _agora.update(a)


def olhar() -> Optional[dict[str, Any]]:
    """Uma olhada: soma o tempo da partida de agora. Devolve a sessão que acabou de terminar, se foi o caso."""
    nome, agora = jogo_da_frente(), time.time()
    with _lock:
        fim = encerrar() if _agora and _venceu(agora) else None
        if nome:
            if not _agora:
                _agora.update(jogo=nome, inicio=agora, visto=agora, segundos=0, manual=False)
                _gravar(agora)
            else:
                if not _agora.get("manual"):
                    passou = agora - _agora["visto"]
                    _agora["segundos"] += passou if passou <= 60 else 0  # fora do jogo não conta
                _agora["visto"] = agora
        if _agora and agora - _gravou > GRAVA_S:
            _gravar(agora)
        return fim


def comecar(jogo: str) -> None:
    """O senhor disse que está jogando: vale até "parei de jogar"."""
    with _lock:
        agora = time.time()
        if _agora and not _venceu(agora):
            _agora.update(jogo=jogo or _agora["jogo"], manual=True)
        else:
            if _agora:
                encerrar()
            _agora.update(jogo=jogo, inicio=agora, visto=agora, segundos=0, manual=True)
        _gravar(agora)


def encerrar() -> Optional[dict[str, Any]]:
    """Fecha a partida de agora e guarda. Devolve a sessão {jogo, inicio, fim, segundos}."""
    with _lock:
        if not _agora:
            return None
        agora = time.time()
        fim = min(agora, _agora["inicio"] + MAX_MANUAL_S) if _agora.get("manual") else _agora["visto"]
        s = {"jogo": _agora["jogo"], "inicio": _agora["inicio"], "fim": fim,
             "segundos": round(fim - _agora["inicio"] if _agora.get("manual") else _agora["segundos"])}
        _agora.clear()
        safe_io.write_json(_PATH, {**_ler(), "aberta": None, "sessoes": [*sessoes(), s][-MAX_SESSOES:]})
        return s


def esquecer() -> None:
    """Trocou o perfil: a partida em andamento é de quem saiu."""
    with _lock:
        _agora.clear()
