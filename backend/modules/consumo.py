"""V9.6.3 (Mega Otimização): quanto o JARVIS pesa, parte por parte, quanto o resto do PC pesa, e quando vale avisar.

Antes, dois vigias avisavam do processador (o do sistema e um gatilho), cada um com a sua conta, e os dois esqueciam que
já tinham avisado quando o JARVIS reiniciava. E o culpado só era procurado entre os programas que mais usam MEMÓRIA:
em 22/12 saíram quatro avisos seguidos sem dizer quem era. Aqui a medida é uma só, de todos os processos.

- foto(): todos os processos numa chamada do Windows (~10 ms). O psutil, processo por processo, gastava de 1 a 5 s de
  processador aqui: o medidor não pode ser o que pesa.
- parte(): de quem é o trabalho feito dentro do backend (câmera, tarefas de fundo, sincronizações, pedidos e IA). Ele é um programa
  só, então o tempo de cada parte é contado nas threads dela; o que não dá para separar aparece como "atender as telas e o resto".
- Vigia: junta as leituras em episódios. Pico curto só entra no histórico; episódio longo avisa uma vez, com a causa medida.

data/consumo.json fica no PC: horário, contexto, nome de programa e porcentagens. Nada de título de janela ou conteúdo.
"""
from __future__ import annotations

import contextvars
import copy
import ctypes
import functools
import logging
import os
import re
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.consumo")

_PATH = settings.DATA_DIR / "consumo.json"
PARTES = {"voz": "ouvido do microfone", "janelas": "ilha e janelas do app", "camera": "câmera e segurança", "fundo": "tarefas de fundo",
          "sync": "sincronizações", "ia": "pedidos e IA", "telas": "atender as telas e o resto", "apoio": "guardião e servidor da central"}
SYNC = {"spotify_conexao", "caixa_de_entrada", "piloto_agenda", "sync_loop", "news_watcher_loop"}
CAMERA = {"vigia_camera", "vigia_usb", "resumo_de_seguranca"}
WINDOWS = {"msmpeng.exe": "antivírus do Windows", "dwm.exe": "desenho das janelas do Windows", "system": "núcleo do Windows",
           "memcompression": "compactação da memória do Windows", "memory compression": "compactação da memória do Windows",
           "svchost.exe": "serviços do Windows", "searchindexer.exe": "busca do Windows", "tiworker.exe": "atualização do Windows",
           "trustedinstaller.exe": "atualização do Windows", "explorer.exe": "Explorador de Arquivos", "audiodg.exe": "som do Windows",
           "wmiprvse.exe": "serviço de informações do Windows"}
JOGANDO = {"gamer", "partida", "jogo"}
CALADO = JOGANDO | {"estudio"}  # nestes, processador alto só vai para o resumo
ROTULO_CTX = {"gamer": "jogando", "partida": "jogando", "jogo": "com programa em tela cheia", "estudio": "gravando", "chamada": "com o microfone em uso por outro programa",
              "bateria": "na bateria"}
CAUSA_MIN = 15.0          # % do PC: abaixo disso ninguém é "o culpado"
FOLGA = 10.0              # o episódio só começa a acabar abaixo de limite - FOLGA
FECHA_S = 60              # tanto tempo abaixo disso encerra o episódio
PICO_MIN_S = 45           # mais curto que isso nem entra no histórico
BURACO_S = 300            # sem leitura por tanto tempo (suspenso, desligado): outro episódio
MESMA_CAUSA_S = 6 * 3600  # o mesmo culpado não rende outro aviso antes disso
SEM_MEDIDA_S = 3600     # "não sei quem é" não vale como culpado: não cala seis horas de picos, só não repete na mesma hora
CAUSA_VOLTA = 4         # leituras completas para trocar "não sei" pelo nome
PADRAO_VEZES, PADRAO_S = 3, 24 * 3600
MAX_EPISODIOS, DIAS_MEDIAS = 60, 30
GRAVA_CADA = 20           # leituras entre uma gravação das médias e outra (5 min)

_lock = threading.RLock()


# ------------------------------------------------------------------ de quem é o trabalho dentro do backend
_parte: contextvars.ContextVar[str] = contextvars.ContextVar("parte_do_consumo", default="telas")
_segundos: dict[str, float] = {}
_servico: contextvars.ContextVar[str] = contextvars.ContextVar("servico_do_consumo", default="")
_por_servico: dict[str, float] = {}  # para o supervisor (modules/recuperacao.py) saber qual tarefa pesa
_em_curso: dict[str, dict[object, tuple[int, float, float]]] = {}  # serviço -> trabalhos em threads (thread, cpu no começo, relógio)
_batidas: dict[str, int] = {}
_local = threading.local()


def creditar(parte: str, segundos: float) -> None:
    if segundos > 0:
        with _lock:
            _segundos[parte] = _segundos.get(parte, 0.0) + segundos


def marcar(parte: str, servico: str = "") -> None:
    """Daqui em diante, o que esta tarefa mandar para threads conta para esta parte (e para este serviço)."""
    _parte.set(parte)
    _servico.set(servico)


def _cpu_da_thread(numero: int) -> Optional[float]:
    """Segundos de processador de uma thread viva deste programa. None = acabou ou o Windows não deixou ver."""
    if os.name != "nt":
        return _threads().get(numero)
    k = ctypes.WinDLL("kernel32")
    k.OpenThread.restype = ctypes.c_void_p
    h = ctypes.c_void_p(k.OpenThread(0x0800, False, numero))  # só consulta
    if not h:
        return None
    try:
        v = [ctypes.c_ulonglong() for _ in range(4)]
        return (v[2].value + v[3].value) / 1e7 if k.GetThreadTimes(h, *map(ctypes.byref, v)) else None
    finally:
        k.CloseHandle(h)


def creditar_servico(nome: str, segundos: float) -> None:
    if nome and segundos > 0:
        with _lock:
            _por_servico[nome] = _por_servico.get(nome, 0.0) + segundos


def trabalho(nome: str) -> Optional[dict[str, float]]:
    """O trabalho mais antigo que este serviço tem agora numa thread: {"desde" (relógio), "cpu" (segundos até aqui)}. None = nenhum."""
    with _lock:
        jobs = list(_em_curso.get(nome, {}).values())
    if not jobs:
        return None
    return {"desde": min(j[2] for j in jobs), "cpu": sum(max(0.0, (_cpu_da_thread(j[0]) or j[1]) - j[1]) for j in jobs)}


def segundos_do_servico(nome: str) -> float:
    """O que o serviço já gastou, no laço e nas threads, contando o trabalho que ainda não terminou.

    Limite: threads e programas que o próprio trabalho abre (um git, um PowerShell, um ThreadPool dele) não entram."""
    j = trabalho(nome)
    with _lock:
        return _por_servico.get(nome, 0.0) + (j["cpu"] if j else 0.0)


def batida() -> None:
    """Para trabalho comprido numa thread: "ainda estou andando" (o supervisor não o toma por travado)."""
    nome = _servico.get()
    if nome:
        with _lock:
            _batidas[nome] = _batidas.get(nome, 0) + 1


def batidas(nome: str) -> int:
    with _lock:
        return _batidas.get(nome, 0)


def parte_do_servico(nome: str) -> str:
    return "camera" if nome in CAMERA else "sync" if nome in SYNC else "fundo"


def _medida(parte: str, servico: str, fn: Callable, *args: Any, **kw: Any) -> Any:
    ini, fora, eu = time.thread_time(), getattr(_local, "fora", 0.0), object()
    if servico:
        with _lock:
            _em_curso.setdefault(servico, {})[eu] = (threading.get_native_id(), ini, time.monotonic())
    try:
        return fn(*args, **kw)
    finally:
        dentro = getattr(_local, "fora", 0.0) - fora  # já creditado à câmera por conta()
        gasto = time.thread_time() - ini
        creditar(parte, gasto - dentro)
        if servico:
            with _lock:
                _em_curso[servico].pop(eu, None)
                _por_servico[servico] = _por_servico.get(servico, 0.0) + gasto


def _threads() -> dict[int, float]:
    """{número da thread: segundos de processador} das threads vivas deste programa."""
    if os.name != "nt":
        import psutil

        return {t.id: t.user_time + t.system_time for t in psutil.Process().threads()}
    nt, k = ctypes.WinDLL("ntdll"), ctypes.WinDLL("kernel32")
    eu, atual, out = ctypes.c_void_p(-1), ctypes.c_void_p(), {}
    try:
        while True:
            prox = ctypes.c_void_p()
            if nt.NtGetNextThread(eu, atual, 0x0800, 0, 0, ctypes.byref(prox)):  # acabou (0x0800: só consulta)
                return out
            if atual:
                k.CloseHandle(atual)
            atual = prox
            v = [ctypes.c_ulonglong() for _ in range(4)]
            if k.GetThreadTimes(atual, *map(ctypes.byref, v)):
                out[k.GetThreadId(atual)] = (v[2].value + v[3].value) / 1e7
    finally:
        if atual:
            k.CloseHandle(atual)


MARCO_VEZES, MARCO_PAUSA_S = 3, 0.002


def _marco() -> Optional[tuple[dict[int, float], set[int]]]:
    """O marco, com nova tentativa curta: a lista de threads falha quando uma delas termina no meio da leitura, e o trecho se perdia."""
    for vez in range(MARCO_VEZES):
        if vez:
            time.sleep(MARCO_PAUSA_S)
        if (lido := _ler_marco()) is not None:
            return lido
    return None


def _ler_marco() -> Optional[tuple[dict[int, float], set[int]]]:
    """(segundos das threads vivas que não são do Python, números das que são). As do OpenCV ficam vivas entre um trabalho e outro.

    None = não deu para ler, que é diferente de "nenhuma" ({}). A lista do Python é lida antes e depois: uma thread que nasce ou
    termina bem nesta hora ainda é (ou já era) dele."""
    try:
        do_python = {t.native_id for t in threading.enumerate()}
        todas = _threads()
        do_python |= {t.native_id for t in threading.enumerate()}
    except Exception:  # noqa: BLE001 - sem elas, a câmera conta só a própria thread
        log.debug("Consumo: sem a lista de threads", exc_info=True)
        return None
    return {n: v for n, v in todas.items() if n not in do_python}, {n for n in do_python if n}


def _fora_do_python(antes: Optional[tuple], depois: Optional[tuple]) -> float:
    """O que elas gastaram entre os dois marcos. Soma quem está vivo, e não "o programa menos o Python": assim, uma thread curta
    que nasce e morre no meio não cai na câmera (fica em "telas"). A que era do Python no primeiro marco também não entra: ao
    terminar, ela sai da lista dele um instante antes de o Windows encerrá-la.
    Faltando um dos marcos é 0: sem o começo, a vida inteira de cada thread (horas de câmera) cairia neste trabalho.
    Limite: outra biblioteca com threads próprias trabalhando exatamente enquanto a câmera trabalha ainda entra na conta dela."""
    if antes is None or depois is None:
        return 0.0
    return sum(max(0.0, v - antes[0].get(n, 0.0)) for n, v in depois[0].items() if n not in antes[1])


_nativo: dict[str, Any] = {"ativos": 0, "marco": None}


def conta(parte: str) -> Callable:
    """Para trabalho que abre threads próprias (OpenCV): vale a thread dele mais as que não são do Python.

    Antes valia o programa inteiro enquanto ele rodava: uma sincronização no mesmo instante contava duas vezes, nela e na câmera.
    O marco é um só para todos, então dois trabalhos destes ao mesmo tempo também não contam o mesmo trecho duas vezes. Limite:
    com duas partes diferentes ao mesmo tempo, as threads nativas de cada trecho vão para quem terminou primeiro (hoje só a câmera usa)."""
    def deco(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def dentro(*args: Any, **kw: Any) -> Any:
            with _lock:
                if not _nativo["ativos"] or _nativo["marco"] is None:  # sem o começo de quem já trabalha: conta daqui em diante
                    _nativo["marco"] = _marco()
                _nativo["ativos"] += 1
            thr, fora = time.thread_time(), getattr(_local, "fora", 0.0)
            try:
                return fn(*args, **kw)
            finally:
                meu = time.thread_time() - thr
                creditar(parte, meu - (getattr(_local, "fora", 0.0) - fora))
                _local.fora = fora + meu
                with _lock:
                    _nativo["ativos"] = max(0, _nativo["ativos"] - 1)
                    agora = _marco()
                    if agora is not None:  # falhou agora: o marco antigo fica, e quem terminar depois conta este trecho
                        creditar(parte, _fora_do_python(_nativo["marco"], agora))
                        _nativo["marco"] = agora
        return dentro
    return deco


class Executor(ThreadPoolExecutor):
    """O executor do asyncio.to_thread, anotando de qual parte é cada trabalho (o submit roda no contexto de quem pediu)."""

    def submit(self, fn: Callable, /, *args: Any, **kw: Any):
        return super().submit(_medida, _parte.get(), _servico.get(), fn, *args, **kw)


def instalar(loop: Any) -> None:
    loop.set_default_executor(Executor(max_workers=min(32, (os.cpu_count() or 1) + 4), thread_name_prefix="asyncio"))


# ------------------------------------------------------------------ foto dos processos
_buf_len = 1 << 20


def _ler_buffer(raw: bytes, base: int) -> dict[int, dict[str, Any]]:
    """SYSTEM_PROCESS_INFORMATION (64 bits): cada bloco diz onde começa o seguinte."""
    out, pos = {}, 0
    while True:
        prox, _threads = struct.unpack_from("<II", raw, pos)
        criado, usuario, kernel = struct.unpack_from("<qqq", raw, pos + 32)
        tam, _max, ptr = struct.unpack_from("<HH4xQ", raw, pos + 56)
        pid, pai = struct.unpack_from("<QQ", raw, pos + 80)
        mem = struct.unpack_from("<Q", raw, pos + 144)[0]
        ini = ptr - base
        nome = raw[ini:ini + tam].decode("utf-16-le", "replace") if ptr and 0 <= ini <= len(raw) - tam else ""
        if pid:  # o 0 é o tempo ocioso
            out[pid] = {"nome": nome or "System", "pai": pai, "cpu": (usuario + kernel) / 1e7, "mem": mem, "criado": criado}
        if not prox:
            return out
        pos += prox


TENTA_S, TENTA_MAX_S = 60, 3600
FALHA: dict[str, Any] = {"desde": 0.0, "proxima": 0.0, "espera": 0.0}  # a leitura direta do Windows parou de funcionar


def degradada() -> bool:
    return FALHA["desde"] > 0


def python_32() -> bool:
    """A leitura direta é a do Windows de 64 bits. Com um Python de 32 ela nunca volta sozinha."""
    return os.name == "nt" and struct.calcsize("P") != 8


def windows_64() -> bool:
    """Um programa de 32 bits só recebe PROCESSOR_ARCHITEW6432 quando o Windows é de 64."""
    return struct.calcsize("P") == 8 or bool(os.environ.get("PROCESSOR_ARCHITEW6432"))


def por_que_parcial() -> tuple[str, str]:
    """(causa de verdade, o que o senhor pode fazer) da medição parcial."""
    if python_32() and windows_64():
        return ("o Python deste JARVIS é de 32 bits e não lê a lista de programas do Windows de 64",
                "Instale o Python 3.12 de 64 bits, feche o JARVIS pelo Parar-JARVIS, apague a pasta backend\\venv e abra o Iniciar-JARVIS: ele monta tudo de novo.")
    if python_32():
        return "este Windows é de 32 bits, e o medidor completo só lê o de 64", "Neste PC, o medidor fica só com o total."
    return "o Windows não está mostrando os programas ao vigia", "Reinicie o PC quando puder; enquanto isso, eu tento de novo sozinho."


def _falhou() -> None:
    novo = not degradada()
    FALHA["desde"] = FALHA["desde"] or time.time()
    FALHA["espera"] = min(TENTA_MAX_S, FALHA["espera"] * 2 or TENTA_S)
    FALHA["proxima"] = time.monotonic() + FALHA["espera"]
    if novo:  # uma vez só: antes, isto ia para o log a cada 15 s
        log.warning("Consumo: a leitura direta do Windows falhou (%s); o vigia mede só o total do PC e tento de novo cada vez mais devagar. "
                    "Quem perguntar ainda recebe a medida completa, mais lenta", por_que_parcial()[0], exc_info=True)


def foto(caro: bool = True) -> Optional[dict[int, dict[str, Any]]]:
    """{pid: nome, pai, cpu (segundos), mem, criado} de todos os processos.

    caro=False (o vigia, a cada 15 s): se a leitura direta falhar, devolve None em vez de cair no psutil, que custa de 1 a 5 s."""
    global _buf_len
    if os.name == "nt" and degradada() and time.monotonic() < FALHA["proxima"]:
        if not caro:
            return None
    elif os.name == "nt":
        try:
            if python_32():
                raise OSError("Python de 32 bits")
            ntdll = ctypes.WinDLL("ntdll")
            for _ in range(6):
                buf, usado = ctypes.create_string_buffer(_buf_len), ctypes.c_ulong(0)
                st = ntdll.NtQuerySystemInformation(5, buf, _buf_len, ctypes.byref(usado)) & 0xFFFFFFFF
                if st == 0:
                    out = _ler_buffer(buf.raw[:usado.value], ctypes.addressof(buf))
                    if degradada():
                        log.info("Consumo: a leitura direta do Windows voltou")
                        FALHA.update(desde=0.0, proxima=0.0, espera=0.0)
                    return out
                if st != 0xC0000004:  # diferente de "o espaço não deu"
                    raise OSError(f"NtQuerySystemInformation: {st:#x}")
                _buf_len = max(_buf_len * 2, usado.value + 65536)
            raise OSError("a lista de processos não coube")
        except Exception:  # noqa: BLE001 - o _falhou registra, uma vez
            _falhou()
            if not caro:
                return None
    import psutil

    out = {}
    for p in psutil.process_iter(["name", "ppid", "cpu_times", "memory_info", "create_time"]):
        t, m = p.info["cpu_times"], p.info["memory_info"]
        if p.pid and t:
            out[p.pid] = {"nome": p.info["name"] or "", "pai": p.info["ppid"], "cpu": t.user + t.system, "mem": m.rss if m else 0,
                          "criado": p.info["create_time"]}
    return out


RAIZ = Path(__file__).resolve().parents[2]
SCRIPTS = {"scripts/voice_listener.py": "voz", "desktop/jarvis_desktop.py": "janelas", "scripts/guardiao.py": "apoio",
           "scripts/serve_frontend.py": "apoio", "backend/run_server.py": "telas"}
_quem: dict[tuple, str] = {}  # (pid, criado) -> parte ("" = não é do JARVIS)


def _script(args: list[str]) -> str:
    """O arquivo que este Python está rodando, lido como o próprio Python lê: opções primeiro, depois o script. O que vem
    depois é do script: "pytest voice_listener.py" não é o ouvido, e "voice_listener.py -m x" é."""
    i = 1
    while i < len(args):
        a = args[i]
        if not a.startswith("-"):
            return a
        if a == "-":
            return ""
        i += 1
        if a.startswith("--"):
            i += a == "--check-hash-based-pycs"
            continue
        for n, letra in enumerate(a[1:], 2):  # as curtas vêm juntas: "-um" é "-u -m"
            if letra in "mc":
                return ""
            if letra in "WX":  # leva um valor: o resto da palavra ou a seguinte
                i += n == len(a)
                break
    return ""


def _na_instalacao(caminho: str) -> bool:
    return Path(os.path.realpath(caminho)).is_relative_to(os.path.realpath(RAIZ))


def _parte_do_processo(pid: int, nome_exe: str = "python.exe") -> str:
    """"" = não é do JARVIS. Vale o arquivo desta instalação: um voice_listener.py ou jarvis.exe de outra pasta é de outro programa."""
    try:
        import psutil

        p = psutil.Process(pid)
        if nome_exe == "jarvis.exe":  # o app antigo (até a 8.1), que ficava em data/desktop
            return "janelas" if _na_instalacao(p.exe()) else ""
        script = _script(p.cmdline())
        nome = re.split(r"[\\/]", script)[-1].lower()
        achado = next(((rel, parte) for rel, parte in SCRIPTS.items() if rel.endswith("/" + nome)), None)
        if not achado:
            return ""
        if not os.path.isabs(script):  # o Iniciar-JARVIS abre pelo nome, de dentro da pasta
            try:
                script = os.path.join(p.cwd(), script)
            except Exception:  # noqa: BLE001 - o Windows negou a pasta: fica valendo o nome
                return achado[1]
        igual = os.path.normcase(os.path.realpath(script)) == os.path.normcase(os.path.realpath(RAIZ / achado[0]))
        return achado[1] if igual else ""
    except Exception:  # noqa: BLE001 - fechou ou é de outro usuário
        return ""


def do_jarvis(f: dict[int, dict[str, Any]]) -> dict[int, str]:
    """{pid: parte} dos processos do JARVIS e dos filhos deles (a janela do app abre vários do WebView)."""
    raiz = {os.getpid(): "telas"}
    vivos = set()
    for pid, p in f.items():
        nome = p["nome"].lower()
        if (nome == "jarvis.exe" or nome.startswith("python")) and pid not in raiz:
            chave = (pid, p["criado"])
            vivos.add(chave)
            if chave not in _quem:
                _quem[chave] = _parte_do_processo(pid, nome)
            if _quem[chave]:
                raiz[pid] = _quem[chave]
    for velho in set(_quem) - vivos:
        _quem.pop(velho, None)
    out = {}
    for pid in f:
        atual, passos = pid, 0
        while atual in f and passos < 12:
            if atual in raiz:
                out[pid] = raiz[atual]
                break
            pai = f[atual]["pai"]
            if pai not in f or f[pai]["criado"] > f[atual]["criado"]:  # o número do pai já é de outro programa
                break
            atual, passos = pai, passos + 1
    return out


def rotulo(nome: str) -> str:
    from modules import pc_scan

    return WINDOWS.get(nome.lower()) or pc_scan.friendly(nome)


def ratear(total: float, gastos: dict[str, float]) -> dict[str, float]:
    """Divide o que o backend gastou entre as partes; a soma é sempre o total. O que sobra é de "telas".

    Um trabalho longo só é creditado quando termina e pode passar do total desta leitura: todos encolhem na mesma proporção
    (antes, quem vinha primeiro na lista ficava com tudo)."""
    gastos = {k: v for k, v in gastos.items() if v > 0}
    soma = sum(gastos.values())
    escala = min(1.0, total / soma) if soma else 1.0
    out = {k: v * escala for k, v in gastos.items()}
    return {**out, "telas": max(0.0, total - sum(out.values()))} if total or out else {}


DEVE_S = 5 * 60


class Medidor:
    """Duas fotos e a diferença. Tudo em % do PC inteiro (100 = todos os núcleos)."""

    def __init__(self, caro: bool = False) -> None:
        self.antes: Optional[tuple] = None
        self.caro = caro
        self.deve: dict[str, float] = {}  # segundos creditados que não couberam no total da leitura

    def _pc(self) -> tuple[float, float]:
        import psutil

        t = psutil.cpu_times()
        return sum(t[:3]), t.idle  # usuário, sistema e ocioso (as interrupções já estão no do sistema, no Windows)

    def _dividir(self, total: float, novos: dict[str, float], agora: float) -> dict[str, float]:
        """O rateio em segundos, levando o que não coube para a leitura seguinte: um trabalho de um minuto é creditado de uma vez,
        no fim, e quase tudo sumia da conta dele (ficava em "telas"). Cada crédito vale DEVE_S contados do dia dele, e o mais antigo é
        pago primeiro: com um prazo só, qualquer crédito novo de outra parte renovava uma dívida que já não explica o peso de agora."""
        lotes = {k: [x for x in v if agora < x[0]] for k, v in self.deve.items()}
        for k, v in novos.items():
            if v > 0:
                lotes.setdefault(k, []).append((agora + DEVE_S, v))
        out = ratear(total, {k: sum(v for _, v in xs) for k, xs in lotes.items() if xs})
        self.deve = {}
        for k, xs in lotes.items():
            pago, resto = out.get(k, 0.0), []
            for ate, v in xs:
                usa = min(pago, v)
                pago -= usa
                if v - usa > 1e-6:
                    resto.append((ate, v - usa))
            if resto:
                self.deve[k] = resto
        return out

    def medir(self) -> Optional[dict[str, Any]]:
        f, agora, (total, ocioso) = foto(self.caro), time.monotonic(), self._pc()
        with _lock:
            seg = dict(_segundos)
        antes, self.antes = self.antes, (f, agora, total, ocioso, seg)
        if antes is None or agora - antes[1] < 1:
            return None
        f0, t0, total0, ocioso0, seg0 = antes
        pc = 100 * (1 - (ocioso - ocioso0) / (total - total0)) if total > total0 else 0.0
        pc = round(min(100.0, max(0.0, pc)), 1)
        if f is None or f0 is None:  # sem a lista de processos: só o total do PC, e quem recebe sabe disso
            return {"pc": pc, "jarvis": 0.0, "partes": {}, "programas": [], "degradado": True}
        por_pct = 100 / ((agora - t0) * (os.cpu_count() or 1))
        donos, partes, progs = do_jarvis(f), {}, {}
        for pid, p in f.items():
            velho = f0.get(pid)
            gasto = p["cpu"] - (velho["cpu"] if velho and velho["criado"] == p["criado"] else 0.0)
            if velho is None and gasto > (agora - t0) * (os.cpu_count() or 1):
                continue  # já rodava e não estava na foto anterior: não dá para saber
            pct = max(0.0, gasto) * por_pct
            if pid in donos:
                partes[donos[pid]] = partes.get(donos[pid], 0.0) + pct
            elif pct:
                progs[p["nome"]] = progs.get(p["nome"], 0.0) + pct
        for k, v in self._dividir(partes.get("telas", 0.0) / por_pct, {k: v - seg0.get(k, 0.0) for k, v in seg.items() if k != "telas"}, agora).items():
            partes[k] = v * por_pct if k == "telas" else partes.get(k, 0.0) + v * por_pct
        return {"pc": pc, "jarvis": round(sum(partes.values()), 2),
                "partes": {k: round(v, 2) for k, v in partes.items()},
                "programas": sorted(({"name": n, "cpu": round(v, 1)} for n, v in progs.items() if v >= 0.5), key=lambda x: -x["cpu"])[:12]}


# ------------------------------------------------------------------ contexto
def outro_no_microfone() -> bool:
    """Outro programa está com o microfone aberto agora? É o sinal que o Windows dá de uma chamada (ele não diz mais que isso)."""
    if os.name != "nt":
        return False
    import winreg

    raiz = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    for base in (raiz, raiz + r"\NonPackaged"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base) as k:
                for i in range(winreg.QueryInfoKey(k)[0]):
                    nome = winreg.EnumKey(k, i)
                    if nome == "NonPackaged" or "python" in nome.lower() or "jarvis" in nome.lower():
                        continue
                    with winreg.OpenKey(k, nome) as sub:
                        if winreg.QueryValueEx(sub, "LastUsedTimeStart")[0] and not winreg.QueryValueEx(sub, "LastUsedTimeStop")[0]:
                            return True
        except OSError:
            continue
    return False


def contexto() -> str:
    """O da central de atenção, mais "chamada" e "bateria" quando ela diz que o senhor está livre."""
    from modules import atencao

    ctx = atencao.contexto()
    if ctx in CALADO:
        return ctx
    if outro_no_microfone():
        return "chamada"
    try:
        import psutil

        b = psutil.sensors_battery()
        if b is not None and not b.power_plugged:
            return "bateria"
    except Exception:  # noqa: BLE001
        log.debug("Consumo: sem a leitura da bateria", exc_info=True)
    return ctx


def situacao(ctx: str, m: dict[str, Any]) -> str:
    """Em que situação esta leitura entra na média: jogando | gravando | camera | ouvindo | espera."""
    from modules import microfone

    if ctx in JOGANDO:
        return "jogando"
    if ctx == "estudio":
        return "gravando"
    if m["partes"].get("camera", 0) >= 0.3:
        return "camera"
    return "ouvindo" if microfone.situacao()["estado"] in {"espera", "ouvindo"} else "espera"


SITUACOES = {"espera": "Em espera", "ouvindo": "Ouvindo pelo nome", "camera": "Com a câmera", "jogando": "Jogando", "gravando": "Gravando"}


# ------------------------------------------------------------------ dados
_vivo: dict[str, Any] = {}  # as médias que ainda não foram para o arquivo


def guardar(d: dict[str, Any]) -> None:
    """Deixa para gravar depois (as médias mudam a cada 15 s; o arquivo, a cada 5 min)."""
    with _lock:
        _vivo.clear()
        _vivo.update(d, _de=str(_PATH))


def ler() -> dict[str, Any]:
    with _lock:
        if _vivo.get("_de") == str(_PATH):
            return copy.deepcopy({k: v for k, v in _vivo.items() if k != "_de"})
    try:
        d = safe_io.read_json(_PATH) if _PATH.exists() else {}
    except (OSError, ValueError):
        log.exception("Consumo: não consegui ler o histórico; recomeçando")
        d = {}
    d = d if isinstance(d, dict) else {}
    return {"episodios": list(d.get("episodios") or []), "medias": dict(d.get("medias") or {}), "aberto": d.get("aberto") or None,
            "avisos": dict(d.get("avisos") or {}), "memoria": dict(d.get("memoria") or {})}


def gravar(d: dict[str, Any]) -> None:
    corte = (datetime.now() - timedelta(days=DIAS_MEDIAS)).date().isoformat()
    d["medias"] = {k: v for k, v in d["medias"].items() if k >= corte}
    d["episodios"] = d["episodios"][-MAX_EPISODIOS:]
    d["avisos"] = {k: v for k, v in d["avisos"].items() if time.time() - v < 2 * PADRAO_S}
    safe_io.write_json(_PATH, d)
    guardar(d)


def somar_media(d: dict[str, Any], quando: float, sit: str, m: dict[str, Any]) -> None:
    if m.get("degradado"):
        return  # sem as partes, a média do JARVIS baixaria sem ele ter ficado mais leve
    dia = d["medias"].setdefault(datetime.fromtimestamp(quando).date().isoformat(), {})
    s = dia.setdefault(sit, {"n": 0, "pc": 0.0, "partes": {}})
    n = s["n"] = s["n"] + 1
    s["pc"] = round(s["pc"] + (m["pc"] - s["pc"]) / n, 3)
    for k in set(s["partes"]) | set(m["partes"]):
        velho = s["partes"].get(k, 0.0)
        s["partes"][k] = round(velho + (m["partes"].get(k, 0.0) - velho) / n, 4)


# ------------------------------------------------------------------ episódios (parte pura)
def causa(ep: dict[str, Any]) -> dict[str, Any]:
    """Quem pesou no episódio, pela média medida: {"tipo": "programa" | "jarvis" | "espalhado" | "sem_medida", ...}. Nunca um palpite."""
    n = ep.get("medidas", ep["n"])
    if not n:
        return {"tipo": "sem_medida", "chave": "sem_medida", "eu": 0}
    progs = sorted(((k, v / n) for k, v in ep["programas"].items()), key=lambda x: -x[1])
    partes = sorted(((k, v / n) for k, v in ep["partes"].items()), key=lambda x: -x[1])
    eu = sum(v for _, v in partes)
    if eu >= CAUSA_MIN and (not progs or eu > progs[0][1]):
        # nenhuma parte com metade do peso: a culpa é do conjunto, e a chave também (senão calava o aviso daquela parte depois)
        varias = partes[0][1] < eu / 2
        return {"tipo": "jarvis", "chave": "jarvis:conjunto" if varias else f"jarvis:{partes[0][0]}", "parte": partes[0][0], "pct": round(eu),
                "parte_pct": round(partes[0][1]), "eu": round(eu), "varias": varias}
    if progs and progs[0][1] >= CAUSA_MIN:
        return {"tipo": "programa", "chave": progs[0][0].lower(), "nome": progs[0][0], "pct": round(progs[0][1]), "eu": round(eu)}
    return {"tipo": "espalhado", "chave": "espalhado", "varios": [(k, round(v)) for k, v in progs[:3] if v >= 3], "eu": round(eu)}


def _fechar(d: dict[str, Any], agora: float, avisar: bool) -> Optional[dict[str, Any]]:
    """Encerra o episódio aberto. Devolve o aviso de padrão, se este foi mais um do mesmo culpado."""
    ep, d["aberto"] = d["aberto"], None
    if ep and ep["ultimo"] - ep["ini"] >= PICO_MIN_S:
        c, ctxs = causa(ep), ep.get("ctxs") or {ep["ctx"]: 1}
        d["episodios"].append({"ini": round(ep["ini"]), "dur": round(ep["ultimo"] - ep["ini"]), "pc": round(ep["pc"] / ep["n"]), "ctx": max(ctxs, key=ctxs.get),
                               "ctx_ini": next(iter(ctxs)), "ctx_fim": ep["ctx"], "causa": c, "avisado": ep["avisado"]})
        return _padrao(d, agora) if avisar else None
    return None


def passo(d: dict[str, Any], agora: float, m: dict[str, Any], ctx: str, limite: float, minutos: float,
          avisar: bool = True) -> Optional[dict[str, Any]]:
    """Uma leitura. Devolve o aviso a dar agora ({"motivo": "longo" | "padrao", "ep": ..., "causa": ...}) ou None.

    avisar=False (vigia desligado) mede e guarda o histórico, mas não conta como avisado: ao religar com o processador
    ainda alto, o aviso sai (antes, ele já tinha sido "gasto" enquanto estava desligado)."""
    ep, padrao = d["aberto"], None
    if ep and agora - ep["visto"] > BURACO_S:
        padrao, ep = _fechar(d, agora, avisar), None
    if ep and ep["avisado"] == "sem_medida" and not m.get("degradado") and m["pc"] >= limite:
        ep["avisado"] = ep.get("medidas", 0) + 1 < CAUSA_VOLTA and "sem_medida"  # a medida voltou: com 1 min dela, dá para dizer quem é
    if ep is None:
        if m["pc"] < limite:
            return padrao
        ep = d["aberto"] = {"ini": agora - 15, "ultimo": agora, "visto": agora, "n": 0, "medidas": 0, "pc": 0.0, "programas": {}, "partes": {},
                            "ctx": ctx, "ctxs": {}, "avisado": False}
    ep["visto"] = agora
    if m["pc"] >= limite - FOLGA:
        ep["ultimo"], ep["ctx"], ep["n"], ep["pc"] = agora, ctx, ep["n"] + 1, ep["pc"] + m["pc"]
        ctxs = ep.setdefault("ctxs", {})
        ctxs[ctx] = ctxs.get(ctx, 0) + 1
        ep["medidas"] = ep.get("medidas", ep["n"] - 1) + (not m.get("degradado"))
        for p in m["programas"]:
            ep["programas"][p["name"]] = round(ep["programas"].get(p["name"], 0.0) + p["cpu"], 1)
        for k, v in m["partes"].items():
            ep["partes"][k] = round(ep["partes"].get(k, 0.0) + v, 2)
    elif agora - ep["ultimo"] >= FECHA_S:
        return _fechar(d, agora, avisar)
    if padrao or not avisar or ep["avisado"] or agora - ep["ini"] < minutos * 60 or ep["pc"] / ep["n"] < limite or ep["ultimo"] != agora:
        return padrao
    ep["avisado"] = True  # antes de entregar: uma falha na entrega não vira repetição
    c = causa(ep)
    if c["tipo"] == "sem_medida":
        ep["avisado"] = "sem_medida"  # se a medida voltar neste episódio, o culpado ainda pode ser dito
    if agora - d["avisos"].get(c["chave"], 0) < (SEM_MEDIDA_S if c["tipo"] == "sem_medida" else MESMA_CAUSA_S):
        return None  # já falei deste culpado hoje: fica só no histórico
    d["avisos"][c["chave"]] = agora
    return {"motivo": "longo", "ep": ep, "causa": c}


def _padrao(d: dict[str, Any], agora: float) -> Optional[dict[str, Any]]:
    """Picos que sozinhos não valem aviso, mas são sempre do mesmo culpado.

    Os medidos com o vigia desligado contam: aconteceram e ninguém foi avisado. O aviso só sai no fim de um pico novo, já com ele ligado."""
    if not d["episodios"]:
        return None
    ult = d["episodios"][-1]
    c = ult["causa"]
    iguais = [e for e in d["episodios"] if e["causa"]["chave"] == c["chave"] and agora - e["ini"] < PADRAO_S and not e["avisado"]]
    if c["tipo"] in {"espalhado", "sem_medida"} or len(iguais) < PADRAO_VEZES or agora - d["avisos"].get(c["chave"], 0) < PADRAO_S:
        return None
    d["avisos"][c["chave"]] = agora
    return {"motivo": "padrao", "ep": ult, "causa": c, "vezes": len(iguais)}


# ------------------------------------------------------------------ frases
def _junta(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " e " + xs[-1] if xs else ""


def nome_da_causa(c: dict[str, Any]) -> str:
    if c["tipo"] == "jarvis":
        return "o próprio JARVIS (várias partes)" if c.get("varias") else f"o próprio JARVIS ({PARTES[c['parte']]})"
    return rotulo(c["nome"]) if c["tipo"] == "programa" else "causa não medida" if c["tipo"] == "sem_medida" else "vários programas"


REINICIE = "Reinicie o JARVIS"
ACOES = {"janelas": "Recolha a ilha", "camera": "Desligue o vigia da câmera enquanto não precisar dele", "voz": "Desligue a espera do microfone enquanto não precisar dela",
         "ia": "Espere o pedido em andamento terminar", "telas": "Feche as telas da central que não estiver usando"}


def acao_para(parte: str) -> str:
    """O que alivia esta parte. As que não têm um botão próprio (tarefas de fundo, sincronizações) só com o reinício."""
    return ACOES.get(parte, REINICIE)


def parte_principal(partes: dict[str, float]) -> str:
    """A parte com pelo menos metade do peso do JARVIS, ou "" quando está espalhado."""
    k = max(partes, key=partes.get, default="")
    return k if k and partes[k] >= sum(partes.values()) / 2 else ""


def contexto_do_pico(e: dict[str, Any]) -> str:
    """"jogando", ou "jogando; começou em uso normal e terminou gravando" quando mudou no meio."""
    nome = lambda c: ROTULO_CTX.get(c, "em uso normal")  # noqa: E731
    ini, fim = e.get("ctx_ini", e["ctx"]), e.get("ctx_fim", e["ctx"])
    if nome(ini) == nome(fim) == nome(e["ctx"]):
        return ROTULO_CTX.get(e["ctx"], "")
    return f"{nome(e['ctx'])}; começou {nome(ini)} e terminou {nome(fim)}"


def do_windows(nome: str) -> bool:
    from modules import pc_scan

    return nome.lower() in WINDOWS or nome.lower() in pc_scan.PROTECTED


def frase(a: dict[str, Any], agora: float, feito: str = "") -> tuple[str, Optional[str]]:
    """(aviso com a causa medida, o que o JARVIS já fez (`feito`) e uma ação, programa que dá para fechar)."""
    ep, c = a["ep"], a["causa"]
    eu = f" Eu estou usando {c['eu']}%." if c["eu"] >= 1 else ""
    if a["motivo"] == "padrao":
        quem = nome_da_causa(c)
        return (f"Senhor, o processador teve {a['vezes']} picos nas últimas 24 horas, quase sempre com {quem}. "
                "Pergunte 'quais foram os picos do processador' para ver os horários."), None
    texto = f"Senhor, o processador está em {ep['pc'] / ep['n']:.0f}% há {max(1, round((agora - ep['ini']) / 60))} minutos."
    if c["tipo"] == "jarvis":
        if c.get("varias"):
            return f"{texto} Desta vez sou eu, com {c['eu']}% somando tudo; a maior parte é {PARTES[c['parte']]}, com {c['parte_pct']}%.{feito} {REINICIE}, se incomodar.", None
        return f"{texto} Desta vez sou eu: {PARTES[c['parte']]}, com {c['parte_pct']}%.{feito} {acao_para(c['parte'])}, se incomodar.", None
    if c["tipo"] == "sem_medida":
        if python_32() and windows_64():
            return texto + " Não consigo ver qual programa é, porque o meu Python é de 32 bits." + feito + " O autodiagnóstico diz como resolver.", None
        return texto + " Desta vez o Windows não me deixou ver qual programa é." + feito + " O Gerenciador de Tarefas mostra.", None
    if c["tipo"] == "programa":
        texto += f" Quem mais usa é {rotulo(c['nome'])}, com {c['pct']}%.{eu}{feito}"
        if do_windows(c["nome"]):
            return texto + " É uma peça do Windows, então não mexo nela. Se demorar a passar, reinicie o PC quando puder.", None
        return texto, c["nome"]
    varios = _junta([f"{rotulo(k)} com {v}%" for k, v in c["varios"]])
    return texto + (f" Não é um programa só: {varios}." if varios else " Não achei um programa só puxando.") + eu + feito + " Feche o que não estiver usando.", None


# ------------------------------------------------------------------ consultas
def resumo_dos_picos(d: dict[str, Any], agora: Optional[float] = None, dias: int = 7) -> list[dict[str, Any]]:
    agora = agora or time.time()
    return [e for e in d["episodios"] if agora - e["ini"] < dias * 86400]


def media(d: dict[str, Any], sit: str, dias: Optional[list[str]] = None) -> Optional[dict[str, Any]]:
    """Média de uma situação nos dias pedidos (todos, se None): {"n", "pc", "jarvis", "partes"}."""
    tot = {"n": 0, "pc": 0.0, "partes": {}}
    for dia, sits in d["medias"].items():
        s = sits.get(sit)
        if s and (dias is None or dia in dias):
            tot["n"] += s["n"]
            tot["pc"] += s["pc"] * s["n"]
            for k, v in s["partes"].items():
                tot["partes"][k] = tot["partes"].get(k, 0.0) + v * s["n"]
    if not tot["n"]:
        return None
    partes = {k: v / tot["n"] for k, v in tot["partes"].items()}
    return {"n": tot["n"], "pc": tot["pc"] / tot["n"], "jarvis": sum(partes.values()), "partes": partes}


CARO_VALE_S = 30
_caro: dict[str, Any] = {"em": -1e9, "m": None}
_caro_trava = threading.Lock()


def agora_mesmo(espera_s: float = 2.0) -> dict[str, Any]:
    """Uma medida na hora, para quem perguntou (bloqueante: duas fotos com uma pausa).

    Com a leitura direta fora do ar, cada foto passa pelo psutil e custa de 1 a 5 s de processador: aí a resposta vale por
    CARO_VALE_S, e quem pergunta junto espera a mesma medida em vez de começar outra. "pc": None = não mediu nada; isso não fica
    guardado (quem perguntar de novo tenta de novo) nem vira "0%"."""
    with _caro_trava:
        if degradada() and _caro["m"] is not None and time.monotonic() - _caro["em"] < CARO_VALE_S:
            return copy.deepcopy(_caro["m"])
        med = Medidor(caro=True)
        try:
            med.medir()
            time.sleep(espera_s)
            m = med.medir()
        except Exception:  # noqa: BLE001 - nem o psutil leu
            log.exception("Consumo: não consegui medir agora")
            m = None
        if m is None:
            return {"pc": None, "jarvis": 0.0, "partes": {}, "programas": [], "degradado": True}
        _caro.update(em=time.monotonic(), m=copy.deepcopy(m))
        return m


ULTIMA: dict[str, Any] = {"em": 0.0, "m": None}


def pct(v: float) -> str:
    return (f"{v:.0f}" if v >= 10 else f"{v:.1f}".replace(".", ",")) + "%"


def reset_for_tests() -> None:
    _segundos.clear()
    _quem.clear()
    _vivo.clear()
    ULTIMA.update(em=0.0, m=None)
    _caro.update(em=-1e9, m=None)
    _nativo.update(ativos=0, marco=None)
    FALHA.update(desde=0.0, proxima=0.0, espera=0.0)
