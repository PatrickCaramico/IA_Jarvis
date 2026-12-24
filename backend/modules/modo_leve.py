"""V9.6.3 (Mega Otimização): modo leve. Um lugar só decide se o JARVIS deve pesar menos agora.

Antes, "leve" existia só na tela (navegador na bateria): jogando ou gravando, a central animava, a nuvem sincronizava a cada
minuto e o backup ou a varredura podiam começar no meio da partida. Agora a escolha é a mesma de Personalizar (desk.json,
`desempenho.leve`: auto | sim | nao), e quem quer saber pergunta aqui:

- `estado()`: está leve? por quê? (a leitura fica guardada por alguns segundos, sem reler arquivo a cada pergunta das telas);
- `ritmo(s)`: de quanto em quanto tempo uma tarefa que pode esperar deve rodar;
- `trabalho(nome, ...)`: a vez de um trabalho pesado. Um de cada vez, com um minuto entre começos; o adiável espera o jogo, a gravação ou o
  modo leve acabar. Quem avisa de perigo ou de e-mail importante passa na frente e nunca espera mais de um minuto e meio;
- `descansar(nome, s)`: o sono do laço. Se o trabalho foi adiado, volta em minutos quando a causa passa, e não no dia seguinte.

PC fraco deixa a tela e as consultas mais leves, mas não adia backup, atualização nem varredura: a causa nunca passa, e eles sumiriam.

Segurança, lembretes, alarmes e avisos não passam por aqui: não ficam mais lentos.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import threading
import time
from typing import Any, AsyncIterator, Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.modo_leve")

_PATH = settings.DATA_DIR / "modo_leve.json"  # só as causas que o senhor dispensou
VALE_S = 8              # a leitura do contexto olha a janela da frente e o registro do Windows
FOLGA_S = 60            # entre o começo de um trabalho pesado e o do próximo
TETO_URGENTE_S = 90     # aviso de perigo ou de e-mail: no máximo isto na fila, mesmo com um trabalho comprido no meio
TETO_S = 20 * 60        # os outros desistem da fila e tentam de novo em minutos
TENTA_S = 120           # adiado: de quanto em quanto tempo vê se a causa passou
ESPERA_MAX_S = 24 * 3600  # leve por dias seguidos (ligado à mão, bateria): o backup e a atualização não somem
ESQUECE_S = 120         # a causa dispensada precisa sumir por tanto tempo (um Alt+Tab não encerra o jogo)
PICO_S = 60             # processador alto por tanto tempo já liga sozinho
MAIS_LENTO = 3
FRACO_NUCLEOS, FRACO_RAM_GB = 4, 6.0
MOTIVOS = {"manual": "o senhor pediu", "jogo": "há um jogo ou programa em tela cheia", "gravacao": "o senhor está gravando",
           "bateria": "o PC está na bateria", "pico": "o processador está no limite", "fraco": "este PC tem pouca memória ou poucos núcleos"}
ADIAM = {"manual", "bateria", "pico"}  # além do jogo e da gravação, em que nada pesado começa nem depois de um dia

_estado: dict[str, Any] = {"em": 0.0, "leve": "auto", "motivo": "", "ocupado": "", "causas": []}
_dispensados: dict[str, Any] = {"de": None, "causas": {}, "salvar": False}  # "desliga o modo leve": {causa: desde quando ela sumiu (0 = ainda está aí)}
_anunciado = {"ativo": False}
_adiado: dict[str, float] = {}
_fila: dict[str, Any] = {"livre": 0.0, "donos": set(), "espera": [], "n": 0}
_trava = threading.RLock()


def escolha() -> str:
    from modules import desk

    e = desk._load()["desempenho"].get("leve")  # noqa: SLF001
    return e if e in desk.LITE_MODES else "auto"


def esquecer() -> None:
    """O senhor escolheu em Personalizar: vale a escolha nova inteira, sem as dispensas da voz, e a próxima pergunta relê.

    É por aqui (ou dizendo "modo leve") que um PC fraco volta ao automático: a causa dele nunca passa sozinha."""
    with _trava:
        _dispensas()
        _guardar_dispensas({})
        _estado["em"] = 0.0


def _na_bateria() -> bool:
    import psutil

    try:
        b = psutil.sensors_battery()
    except Exception:  # noqa: BLE001 - PC de mesa sem o sensor
        return False
    return b is not None and not b.power_plugged


def _pc_fraco() -> bool:
    import psutil

    return (os.cpu_count() or 8) <= FRACO_NUCLEOS or psutil.virtual_memory().total < FRACO_RAM_GB * 2**30


def _em_pico(agora: float) -> bool:
    from modules import consumo

    ep = consumo.ler()["aberto"]
    return bool(ep) and agora - ep["visto"] < 60 and agora - ep["ini"] >= PICO_S


def _causas(agora: float) -> list[str]:
    """Por que ficar leve sozinho, do mais ao menos importante. Podem ser várias (jogando na bateria)."""
    from modules import atencao, consumo

    ctx = atencao.contexto()
    out = ["gravacao" if ctx == "estudio" else "jogo"] if ctx in consumo.CALADO else []
    return out + [n for n, tem in (("bateria", _na_bateria), ("pico", lambda: _em_pico(agora)), ("fraco", _pc_fraco)) if tem()]


def _dispensas() -> dict[str, float]:
    if _dispensados["de"] != str(_PATH):  # o JARVIS reiniciou no meio do jogo: continua valendo, e o relógio da ausência também
        try:
            d = safe_io.read_json(_PATH) if _PATH.exists() else {}
        except (OSError, ValueError):
            log.exception("Modo leve: não consegui ler o que foi dispensado")
            d = {}
        nomes = d.get("dispensados") if isinstance(d, dict) else None
        if isinstance(nomes, list):  # o formato anterior não guardava o relógio
            nomes = dict.fromkeys((n for n in nomes if isinstance(n, str)), 0.0)
        causas = {n: float(v) for n, v in (nomes.items() if isinstance(nomes, dict) else ()) if n in MOTIVOS and isinstance(v, (int, float))}
        _dispensados.update(de=str(_PATH), causas=causas, salvar=False)
    return _dispensados["causas"]


def _guardar_dispensas(causas: dict[str, float]) -> None:
    """A memória vale na hora; o arquivo, quando der. Falhou (OneDrive, disco): tenta de novo na próxima leitura."""
    if causas == _dispensados["causas"] and not _dispensados["salvar"]:
        return
    novo, _dispensados["causas"] = not _dispensados["salvar"], causas
    try:
        safe_io.write_json(_PATH, {"dispensados": causas})
        _dispensados["salvar"] = False
    except OSError:
        _dispensados["salvar"] = True
        if novo:
            log.exception("Modo leve: não consegui guardar o que foi dispensado; tento de novo")


def _ler(agora: float) -> None:
    causas, fora = _causas(agora), dict(_dispensas())
    for c in list(fora):
        if c in causas:
            fora[c] = 0.0
        elif not 0 < fora[c] <= agora:  # sumiu agora (ou o relógio do PC voltou). Horas sem ninguém perguntar não são ausência
            fora[c] = agora
        elif agora - fora[c] >= ESQUECE_S:
            fora.pop(c)  # a causa passou: da próxima vez, liga sozinho de novo
    _guardar_dispensas(fora)
    quer = escolha()
    motivo = "manual" if quer == "sim" else "" if quer == "nao" else next((c for c in causas if c not in fora), "")
    _estado.update(em=agora, leve=quer, motivo=motivo, ocupado=next((c for c in causas if c in {"jogo", "gravacao"}), ""), causas=causas)


def estado(novo: bool = False) -> dict[str, Any]:
    """{"leve": a escolha, "ativo": está leve agora, "motivo": chave de MOTIVOS ou ""}. Bloqueante só quando relê."""
    agora = time.time()
    with _trava:
        if novo or not 0 <= agora - _estado["em"] < VALE_S:
            try:
                _ler(agora)
            except Exception:  # noqa: BLE001 - sem saber o contexto, vale a última leitura
                log.exception("Modo leve: não consegui ver a situação do PC")
                _estado["em"] = agora
        return {"leve": _estado["leve"], "ativo": bool(_estado["motivo"]), "motivo": _estado["motivo"]}


def definir(ativo: bool) -> dict[str, Any]:
    """A voz. Ligar guarda a escolha de antes; desligar devolve a ela, e vale para todas as causas de agora até cada uma passar."""
    from modules import desk

    with _trava:
        _dispensas()
        if ativo:
            _guardar_dispensas({})
            desk.update_config({"desempenho": {"leve": "sim"}})
            return estado(novo=True)
        if escolha() == "sim":
            antes = desk._load()["desempenho"].get("antes")  # noqa: SLF001
            desk.update_config({"desempenho": {"leve": antes if antes in {"auto", "nao"} else "auto"}})
        e = estado(novo=True)
        if e["ativo"]:
            _guardar_dispensas(dict.fromkeys(_estado["causas"], 0.0))
            e = {**estado(novo=True), "dispensei": e["motivo"]}
        return {**e, "esperando": _estado["ocupado"]}


async def anunciar(forcar: bool = False) -> None:
    """Conta às telas quando muda. Só o vigia do sistema chama no laço; a voz e Personalizar chamam na hora."""
    from core import runtime

    e = await asyncio.to_thread(estado, forcar)
    if e["ativo"] == _anunciado["ativo"] and not forcar:
        return
    _anunciado["ativo"] = e["ativo"]
    log.info("Modo leve %s%s", "ligado" if e["ativo"] else "desligado", f" ({e['motivo']})" if e["motivo"] else "")
    await runtime.manager.broadcast({"type": "desempenho", "data": e})


def ritmo(segundos: float) -> float:
    return segundos * MAIS_LENTO if _estado["motivo"] else segundos


def _segura(nome: str, espera: str, agora: float) -> bool:
    motivo = estado(novo=True)["motivo"]  # quem vai começar agora não pode confiar na leitura de até 8 s atrás
    if not (_estado["ocupado"] or (espera == "leve" and motivo in ADIAM)):
        return False
    desde = _adiado.setdefault(nome, agora)
    return bool(_estado["ocupado"]) or agora - desde < ESPERA_MAX_S


async def _entrar(nome: str, espera: str, urgente: bool) -> Optional[object]:
    eu = object()
    _fila["n"] += 1
    lugar = (0 if urgente else 1, _fila["n"], eu)
    _fila["espera"].append(lugar)
    limite = time.monotonic() + (TETO_URGENTE_S if urgente else TETO_S)
    try:
        while True:
            # confere a cada volta: o jogo pode ter começado enquanto ele esperava na fila
            if espera and await asyncio.to_thread(_segura, nome, espera, time.time()):
                log.debug("Modo leve: %s fica para depois", nome)
                return None
            agora = time.monotonic()
            primeiro, falta = min(_fila["espera"], key=lambda x: x[:2])[2] is eu, _fila["livre"] - agora
            if (primeiro and not _fila["donos"] and falta <= 0) or (urgente and agora >= limite):
                _adiado.pop(nome, None)
                _fila["donos"].add(eu)  # o urgente pode entrar com outro ainda trabalhando: a vaga só abre quando os dois saírem
                _fila["livre"] = agora + FOLGA_S
                return eu
            if agora >= limite:
                _adiado.setdefault(nome, time.time())
                return None
            await asyncio.sleep(min(falta if primeiro and not _fila["donos"] else 5, limite - agora, 15))
    finally:  # também se for cancelado: quem desiste não deixa a vaga presa
        _fila["espera"].remove(lugar)


@contextlib.asynccontextmanager
async def trabalho(nome: str, espera: str = "", urgente: bool = False) -> AsyncIterator[bool]:
    """`async with trabalho("backup", "leve") as pode:` a vaga é dele até sair do bloco. pode=False = agora não.

    espera="" só entra na fila; "jogo" também não roda jogando ou gravando; "leve" também não roda no modo leve (até um dia).
    urgente=True passa na frente e espera no máximo TETO_URGENTE_S."""
    eu = await _entrar(nome, espera, urgente)
    try:
        yield eu is not None
    finally:
        _fila["donos"].discard(eu)


async def descansar(nome: str, segundos: float, espera: str = "leve") -> None:
    """O sono entre uma volta e outra. Adiado não espera a volta inteira: tenta em minutos, assim que a causa passar."""
    fim = time.monotonic() + segundos
    while nome in _adiado and (falta := fim - time.monotonic()) > 0:
        await asyncio.sleep(min(TENTA_S, falta))
        if not await asyncio.to_thread(_segura, nome, espera, time.time()):
            return
    if (falta := fim - time.monotonic()) > 0:
        await asyncio.sleep(falta)


def o_que_fiz() -> str:
    """Para o aviso de processador: só quando foi por causa dele que o modo leve ligou."""
    return " Já entrei no modo leve: parei as animações e adiei o que podia esperar." if estado()["motivo"] == "pico" else ""


def reset_for_tests() -> None:
    _estado.update(em=0.0, leve="auto", motivo="", ocupado="", causas=[])
    _dispensados.update(de=None, causas={}, salvar=False)
    _anunciado["ativo"] = False
    _adiado.clear()
    _fila.update(livre=0.0, donos=set(), espera=[], n=0)
