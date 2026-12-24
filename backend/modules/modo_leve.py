"""V9.6.3 (Mega Otimização): modo leve. Um lugar só decide se o JARVIS deve pesar menos agora.

Antes, "leve" existia só na tela (navegador na bateria): jogando ou gravando, a central animava, a nuvem sincronizava a cada
minuto e o backup ou a varredura podiam começar no meio da partida. Agora a escolha é a mesma de Personalizar (desk.json,
`desempenho.leve`: auto | sim | nao), e quem quer saber pergunta aqui:

- `estado()`: está leve? por quê? (a leitura fica guardada por alguns segundos);
- `ritmo(s)`: de quanto em quanto tempo uma tarefa que pode esperar deve rodar;
- `vez(nome, ...)`: a vez de um trabalho pesado. Um por minuto, e o adiável espera o jogo, a gravação ou o modo leve acabar.

Segurança, lembretes, alarmes e avisos não passam por aqui: não ficam mais lentos.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any

log = logging.getLogger("jarvis.modo_leve")

VALE_S = 8              # a leitura do contexto olha a janela da frente e o registro do Windows
FOLGA_S = 60            # entre o começo de um trabalho pesado e o do próximo
ESPERA_MAX_S = 24 * 3600  # leve por dias seguidos (ligado à mão, bateria): o backup e a atualização não somem
PICO_S = 60             # processador alto por tanto tempo já liga sozinho
MAIS_LENTO = 3
FRACO_NUCLEOS, FRACO_RAM_GB = 4, 6.0
MOTIVOS = {"manual": "o senhor pediu", "jogo": "há um jogo ou programa em tela cheia", "gravacao": "o senhor está gravando",
           "bateria": "o PC está na bateria", "pico": "o processador está no limite", "fraco": "este PC tem pouca memória ou poucos núcleos"}
OCUPADO = {"jogo", "gravacao"}  # nestes, nada pesado começa, nem depois de um dia de espera

_estado: dict[str, Any] = {"em": 0.0, "motivo": "", "ocupado": False}
_dispensado = {"motivo": ""}   # "desliga o modo leve" com ele ligado sozinho: não volta enquanto a causa for a mesma
_anunciado = {"ativo": False}
_adiado: dict[str, float] = {}
_fila = {"livre": 0.0}


def escolha() -> str:
    from modules import desk

    return desk._load()["desempenho"]["leve"]  # noqa: SLF001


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


def _causa(agora: float) -> tuple[str, bool]:
    """(por que ficar leve sozinho, está jogando ou gravando)."""
    from modules import atencao, consumo

    ctx = atencao.contexto()
    if ctx in consumo.CALADO:
        return ("gravacao" if ctx == "estudio" else "jogo"), True
    return "bateria" if _na_bateria() else "pico" if _em_pico(agora) else "fraco" if _pc_fraco() else "", False


def _ler(agora: float) -> None:
    motivo, ocupado = _causa(agora)
    if _dispensado["motivo"] and _dispensado["motivo"] != motivo:
        _dispensado["motivo"] = ""  # a causa passou: da próxima vez, liga sozinho de novo
    quer = escolha()
    if quer == "sim":
        motivo = "manual"
    elif quer == "nao" or motivo == _dispensado["motivo"]:
        motivo = ""
    _estado.update(em=agora, motivo=motivo, ocupado=ocupado)


def estado(novo: bool = False) -> dict[str, Any]:
    """{"leve": a escolha, "ativo": está leve agora, "motivo": chave de MOTIVOS ou ""}. Bloqueante só quando relê."""
    agora = time.time()
    if novo or not 0 <= agora - _estado["em"] < VALE_S:
        try:
            _ler(agora)
        except Exception:  # noqa: BLE001 - sem saber o contexto, vale a última leitura
            log.exception("Modo leve: não consegui ver a situação do PC")
            _estado["em"] = agora
    return {"leve": escolha(), "ativo": bool(_estado["motivo"]), "motivo": _estado["motivo"]}


def definir(ativo: bool) -> dict[str, Any]:
    """A voz. Ligar guarda a escolha de antes; desligar devolve a ela, e vale mesmo com uma causa automática presente."""
    from modules import desk

    if ativo:
        _dispensado["motivo"] = ""
        desk.update_config({"desempenho": {"leve": "sim"}})
        return estado(novo=True)
    if escolha() == "sim":
        desk.update_config({"desempenho": {"leve": desk._load()["desempenho"].get("antes") or "auto"}})  # noqa: SLF001
    e = estado(novo=True)
    if e["ativo"]:
        _dispensado["motivo"] = e["motivo"]
        e = {**estado(novo=True), "dispensei": e["motivo"]}
    return e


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
    e = estado()
    if not (_estado["ocupado"] or (espera == "leve" and e["ativo"])):
        return False
    desde = _adiado.setdefault(nome, agora)
    return _estado["ocupado"] or agora - desde < ESPERA_MAX_S


async def vez(nome: str, espera: str = "") -> bool:
    """A vez de um trabalho pesado. False = agora não: tente na próxima volta do laço.

    espera="" só entra na fila; "jogo" também não roda jogando ou gravando; "leve" também não roda no modo leve (até um dia)."""
    if espera and await asyncio.to_thread(_segura, nome, espera, time.time()):
        log.debug("Modo leve: %s fica para depois", nome)
        return False
    _adiado.pop(nome, None)
    agora = time.monotonic()
    quando = max(agora, _fila["livre"])
    _fila["livre"] = quando + FOLGA_S  # reserva antes de esperar: dois que chegam juntos não saem juntos
    if quando > agora:
        await asyncio.sleep(quando - agora)
    return True


def o_que_fiz() -> str:
    """Para o aviso de processador: só o que está valendo de verdade agora."""
    return " Já entrei no modo leve: parei as animações e adiei o que podia esperar." if estado()["ativo"] else ""


def reset_for_tests() -> None:
    _estado.update(em=0.0, motivo="", ocupado=False)
    _dispensado["motivo"] = ""
    _anunciado["ativo"] = False
    _adiado.clear()
    _fila["livre"] = 0.0
