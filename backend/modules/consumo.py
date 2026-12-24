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
PADRAO_VEZES, PADRAO_S = 3, 24 * 3600
MAX_EPISODIOS, DIAS_MEDIAS = 60, 30
GRAVA_CADA = 20           # leituras entre uma gravação das médias e outra (5 min)

_lock = threading.RLock()


# ------------------------------------------------------------------ de quem é o trabalho dentro do backend
_parte: contextvars.ContextVar[str] = contextvars.ContextVar("parte_do_consumo", default="telas")
_segundos: dict[str, float] = {}
_local = threading.local()


def creditar(parte: str, segundos: float) -> None:
    if segundos > 0:
        with _lock:
            _segundos[parte] = _segundos.get(parte, 0.0) + segundos


def marcar(parte: str) -> None:
    """Daqui em diante, o que esta tarefa mandar para threads conta para esta parte."""
    _parte.set(parte)


def parte_do_servico(nome: str) -> str:
    return "camera" if nome in CAMERA else "sync" if nome in SYNC else "fundo"


def _medida(parte: str, fn: Callable, *args: Any, **kw: Any) -> Any:
    ini, fora = time.thread_time(), getattr(_local, "fora", 0.0)
    try:
        return fn(*args, **kw)
    finally:
        dentro = getattr(_local, "fora", 0.0) - fora  # já creditado à câmera por conta()
        creditar(parte, time.thread_time() - ini - dentro)


def conta(parte: str) -> Callable:
    """Para trabalho que abre threads próprias (OpenCV): vale o processador do programa inteiro enquanto ele roda."""
    def deco(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def dentro(*args: Any, **kw: Any) -> Any:
            proc, thr = time.process_time(), time.thread_time()
            try:
                return fn(*args, **kw)
            finally:
                creditar(parte, time.process_time() - proc)
                _local.fora = getattr(_local, "fora", 0.0) + time.thread_time() - thr
        return dentro
    return deco


class Executor(ThreadPoolExecutor):
    """O executor do asyncio.to_thread, anotando de qual parte é cada trabalho (o submit roda no contexto de quem pediu)."""

    def submit(self, fn: Callable, /, *args: Any, **kw: Any):
        return super().submit(_medida, _parte.get(), fn, *args, **kw)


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


def foto() -> dict[int, dict[str, Any]]:
    """{pid: nome, pai, cpu (segundos), mem, criado} de todos os processos."""
    global _buf_len
    if os.name == "nt" and struct.calcsize("P") == 8:
        try:
            ntdll = ctypes.WinDLL("ntdll")
            for _ in range(6):
                buf, usado = ctypes.create_string_buffer(_buf_len), ctypes.c_ulong(0)
                st = ntdll.NtQuerySystemInformation(5, buf, _buf_len, ctypes.byref(usado)) & 0xFFFFFFFF
                if st == 0:
                    return _ler_buffer(buf.raw[:usado.value], ctypes.addressof(buf))
                if st != 0xC0000004:  # diferente de "o espaço não deu"
                    raise OSError(f"NtQuerySystemInformation: {st:#x}")
                _buf_len = max(_buf_len * 2, usado.value + 65536)
        except Exception:  # noqa: BLE001 - cai no psutil, mais caro mas certo
            log.warning("Consumo: a leitura direta do Windows falhou; usando o psutil", exc_info=True)
    import psutil

    out = {}
    for p in psutil.process_iter(["name", "ppid", "cpu_times", "memory_info", "create_time"]):
        t, m = p.info["cpu_times"], p.info["memory_info"]
        if p.pid and t:
            out[p.pid] = {"nome": p.info["name"] or "", "pai": p.info["ppid"], "cpu": t.user + t.system, "mem": m.rss if m else 0,
                          "criado": p.info["create_time"]}
    return out


SCRIPTS = {"voice_listener.py": "voz", "jarvis_desktop.py": "janelas", "guardiao.py": "apoio", "serve_frontend.py": "apoio", "run_server.py": "telas"}
_quem: dict[tuple, str] = {}  # (pid, criado) -> parte ("" = não é do JARVIS)


def _script(pid: int) -> str:
    """O arquivo .py que este Python está rodando. Só ele: "pytest tests/test_voice_listener.py" cita o ouvido e não é o ouvido."""
    try:
        import psutil

        args = psutil.Process(pid).cmdline()[1:]
        if "-m" in args or "-c" in args:
            return ""
        return next((re.split(r"[\\/]", a)[-1].lower() for a in args if a.lower().endswith(".py")), "")
    except Exception:  # noqa: BLE001 - fechou ou é de outro usuário
        return ""


def do_jarvis(f: dict[int, dict[str, Any]]) -> dict[int, str]:
    """{pid: parte} dos processos do JARVIS e dos filhos deles (a janela do app abre vários do WebView)."""
    raiz = {os.getpid(): "telas"}
    vivos = set()
    for pid, p in f.items():
        nome = p["nome"].lower()
        if nome == "jarvis.exe":
            raiz[pid] = "janelas"
        elif nome.startswith("python") and pid not in raiz:
            chave = (pid, p["criado"])
            vivos.add(chave)
            if chave not in _quem:
                _quem[chave] = SCRIPTS.get(_script(pid), "")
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


class Medidor:
    """Duas fotos e a diferença. Tudo em % do PC inteiro (100 = todos os núcleos)."""

    def __init__(self) -> None:
        self.antes: Optional[tuple] = None

    def _pc(self) -> tuple[float, float]:
        import psutil

        t = psutil.cpu_times()
        return sum(t[:3]), t.idle  # usuário, sistema e ocioso (as interrupções já estão no do sistema, no Windows)

    def medir(self) -> Optional[dict[str, Any]]:
        f, agora, (total, ocioso) = foto(), time.monotonic(), self._pc()
        with _lock:
            seg = dict(_segundos)
        antes, self.antes = self.antes, (f, agora, total, ocioso, seg)
        if antes is None or agora - antes[1] < 1:
            return None
        f0, t0, total0, ocioso0, seg0 = antes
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
        for k, v in seg.items():  # separa o backend: o que cada parte gastou sai de "telas"
            pct = min((v - seg0.get(k, 0.0)) * por_pct, partes.get("telas", 0.0))
            if k != "telas" and pct > 0:
                partes[k] = partes.get(k, 0.0) + pct
                partes["telas"] -= pct
        pc = 100 * (1 - (ocioso - ocioso0) / (total - total0)) if total > total0 else 0.0
        return {"pc": round(min(100.0, max(0.0, pc)), 1), "jarvis": round(sum(partes.values()), 2),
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
    dia = d["medias"].setdefault(datetime.fromtimestamp(quando).date().isoformat(), {})
    s = dia.setdefault(sit, {"n": 0, "pc": 0.0, "partes": {}})
    n = s["n"] = s["n"] + 1
    s["pc"] = round(s["pc"] + (m["pc"] - s["pc"]) / n, 3)
    for k in set(s["partes"]) | set(m["partes"]):
        velho = s["partes"].get(k, 0.0)
        s["partes"][k] = round(velho + (m["partes"].get(k, 0.0) - velho) / n, 4)


# ------------------------------------------------------------------ episódios (parte pura)
def causa(ep: dict[str, Any]) -> dict[str, Any]:
    """Quem pesou no episódio, pela média medida: {"tipo": "programa" | "jarvis" | "espalhado", ...}. Nunca um palpite."""
    n = max(1, ep["n"])
    progs = sorted(((k, v / n) for k, v in ep["programas"].items()), key=lambda x: -x[1])
    partes = sorted(((k, v / n) for k, v in ep["partes"].items()), key=lambda x: -x[1])
    eu = sum(v for _, v in partes)
    if eu >= CAUSA_MIN and (not progs or eu > progs[0][1]):
        return {"tipo": "jarvis", "chave": f"jarvis:{partes[0][0]}", "parte": partes[0][0], "pct": round(eu), "parte_pct": round(partes[0][1]), "eu": round(eu)}
    if progs and progs[0][1] >= CAUSA_MIN:
        return {"tipo": "programa", "chave": progs[0][0].lower(), "nome": progs[0][0], "pct": round(progs[0][1]), "eu": round(eu)}
    return {"tipo": "espalhado", "chave": "espalhado", "varios": [(k, round(v)) for k, v in progs[:3] if v >= 3], "eu": round(eu)}


def _fechar(d: dict[str, Any]) -> None:
    ep, d["aberto"] = d["aberto"], None
    if ep and ep["ultimo"] - ep["ini"] >= PICO_MIN_S:
        c = causa(ep)
        d["episodios"].append({"ini": round(ep["ini"]), "dur": round(ep["ultimo"] - ep["ini"]), "pc": round(ep["pc"] / ep["n"]), "ctx": ep["ctx"],
                               "causa": c, "avisado": ep["avisado"]})


def passo(d: dict[str, Any], agora: float, m: dict[str, Any], ctx: str, limite: float, minutos: float) -> Optional[dict[str, Any]]:
    """Uma leitura. Devolve o aviso a dar agora ({"motivo": "longo" | "padrao", "ep": ..., "causa": ...}) ou None."""
    ep = d["aberto"]
    if ep and agora - ep["visto"] > BURACO_S:
        _fechar(d)
        ep = None
    if ep is None:
        if m["pc"] < limite:
            return None
        ep = d["aberto"] = {"ini": agora - 15, "ultimo": agora, "visto": agora, "n": 0, "pc": 0.0, "programas": {}, "partes": {}, "ctx": ctx, "avisado": False}
    ep["visto"] = agora
    if m["pc"] >= limite - FOLGA:
        ep["ultimo"], ep["ctx"], ep["n"], ep["pc"] = agora, ctx, ep["n"] + 1, ep["pc"] + m["pc"]
        for p in m["programas"]:
            ep["programas"][p["name"]] = round(ep["programas"].get(p["name"], 0.0) + p["cpu"], 1)
        for k, v in m["partes"].items():
            ep["partes"][k] = round(ep["partes"].get(k, 0.0) + v, 2)
    elif agora - ep["ultimo"] >= FECHA_S:
        _fechar(d)
        return _padrao(d, agora)
    if ep["avisado"] or agora - ep["ini"] < minutos * 60 or ep["pc"] / ep["n"] < limite or ep["ultimo"] != agora:
        return None
    ep["avisado"] = True  # antes de entregar: uma falha na entrega não vira repetição
    c = causa(ep)
    if agora - d["avisos"].get(c["chave"], 0) < MESMA_CAUSA_S:
        return None  # já falei deste culpado hoje: fica só no histórico
    d["avisos"][c["chave"]] = agora
    return {"motivo": "longo", "ep": ep, "causa": c}


def _padrao(d: dict[str, Any], agora: float) -> Optional[dict[str, Any]]:
    """Picos que sozinhos não valem aviso, mas são sempre do mesmo culpado."""
    if not d["episodios"]:
        return None
    ult = d["episodios"][-1]
    c = ult["causa"]
    iguais = [e for e in d["episodios"] if e["causa"]["chave"] == c["chave"] and agora - e["ini"] < PADRAO_S and not e["avisado"]]
    if c["tipo"] == "espalhado" or len(iguais) < PADRAO_VEZES or agora - d["avisos"].get(c["chave"], 0) < PADRAO_S:
        return None
    d["avisos"][c["chave"]] = agora
    return {"motivo": "padrao", "ep": ult, "causa": c, "vezes": len(iguais)}


# ------------------------------------------------------------------ frases
def _junta(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " e " + xs[-1] if xs else ""


def nome_da_causa(c: dict[str, Any]) -> str:
    if c["tipo"] == "jarvis":
        return f"o próprio JARVIS ({PARTES[c['parte']]})"
    return rotulo(c["nome"]) if c["tipo"] == "programa" else "vários programas"


def do_windows(nome: str) -> bool:
    from modules import pc_scan

    return nome.lower() in WINDOWS or nome.lower() in pc_scan.PROTECTED


def frase(a: dict[str, Any], agora: float) -> tuple[str, Optional[str]]:
    """(aviso com a causa medida e uma ação, programa que dá para fechar)."""
    ep, c = a["ep"], a["causa"]
    eu = f" Eu estou usando {c['eu']}%." if c["eu"] >= 1 else ""
    if a["motivo"] == "padrao":
        quem = nome_da_causa(c)
        return (f"Senhor, o processador teve {a['vezes']} picos nas últimas 24 horas, quase sempre com {quem}. "
                "Pergunte 'quais foram os picos do processador' para ver os horários."), None
    texto = f"Senhor, o processador está em {ep['pc'] / ep['n']:.0f}% há {max(1, round((agora - ep['ini']) / 60))} minutos."
    if c["tipo"] == "jarvis":
        acao = "Se incomodar, recolha a ilha ou reinicie o JARVIS." if c["parte"] == "janelas" else "Se incomodar, reinicie o JARVIS."
        return f"{texto} Desta vez sou eu: {PARTES[c['parte']]}, com {c['parte_pct']}%. {acao}", None
    if c["tipo"] == "programa":
        texto += f" Quem mais usa é {rotulo(c['nome'])}, com {c['pct']}%.{eu}"
        if do_windows(c["nome"]):
            return texto + " É uma peça do Windows, então não mexo nela. Se demorar a passar, reinicie o PC quando puder.", None
        return texto, c["nome"]
    varios = _junta([f"{rotulo(k)} com {v}%" for k, v in c["varios"]])
    return texto + (f" Não é um programa só: {varios}." if varios else " Não achei um programa só puxando.") + eu + " Feche o que não estiver usando.", None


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


def agora_mesmo(espera_s: float = 2.0) -> dict[str, Any]:
    """Uma medida na hora, para quem perguntou (bloqueante: duas fotos com uma pausa)."""
    med = Medidor()
    med.medir()
    time.sleep(espera_s)
    return med.medir() or {"pc": 0.0, "jarvis": 0.0, "partes": {}, "programas": []}


ULTIMA: dict[str, Any] = {"em": 0.0, "m": None}


def pct(v: float) -> str:
    return (f"{v:.0f}" if v >= 10 else f"{v:.1f}".replace(".", ",")) + "%"


def reset_for_tests() -> None:
    _segundos.clear()
    _quem.clear()
    _vivo.clear()
    ULTIMA.update(em=0.0, m=None)
