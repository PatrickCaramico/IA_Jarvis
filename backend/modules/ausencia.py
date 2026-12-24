"""V9.6.3: o tempo em que o JARVIS não estava rodando, e o que já foi contado na volta.

Sem isso, "o que você fez enquanto a máquina estava desligada?" ia para a IA, que podia inventar, e o resumo da volta não
sabia que o PC tinha ficado desligado. O serviço de presença (skills/o_que_perdi.py) chama `bater()` a cada volta do
laço; ao subir, a distância entre a última batida e agora é o tempo parado. O PC suspenso aparece do mesmo jeito: uma
volta que devia levar 15 s levou horas. Grava só horários e uma impressão do que já foi contado, nunca o texto.

Revisão do PR #216: a impressão era um hash simples, e quem copiasse o arquivo podia adivinhar o conteúdo testando frases
("consulta", "exame"). Agora ela depende de uma chave cifrada pelo cofre, que só abre neste PC e neste usuário.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import math
import secrets
import threading
import time
from typing import Any, Callable, Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.ausencia")

_PATH = settings.DATA_DIR / "ausencia.json"
_lock = threading.RLock()
GRAVA_S = 60  # a batida vai para o disco no máximo uma vez por minuto
PARADO_S = 5 * 60  # menos que isso é uma religada comum (atualização), não uma ausência
GUARDA_DIAS = 7
_mem: dict[str, float] = {"batida": 0.0, "gravada": 0.0}
_chave: dict[str, Any] = {"cifrada": "", "valor": b""}
_contados_mem: dict[str, float] = {}  # o que o disco não aceitou: vale até o JARVIS reiniciar


def _num(v: Any) -> float:
    """Hora do arquivo; qualquer coisa que não seja um número de verdade vira 0 (antes, um campo estragado derrubava a volta)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return 0.0
    return float(v)


def _load() -> dict[str, Any]:
    try:
        d = safe_io.read_json(_PATH)
    except FileNotFoundError:
        d = {}
    except (OSError, ValueError):
        log.exception("Ausência: não consegui ler o arquivo")
        d = {}
    d = d if isinstance(d, dict) else {}
    p, contados, chave = d.get("parado"), d.get("contados"), d.get("chave")
    if isinstance(p, dict) and 0 < _num(p.get("inicio")) < _num(p.get("fim")):
        religou = _num(p.get("religou"))
        p = {"inicio": _num(p["inicio"]), "fim": _num(p["fim"]), "motivo": str(p.get("motivo") or ""), **({"religou": religou} if religou else {})}
    else:
        p = None
    # sem a chave, as impressões são da versão antiga (hash simples): saem do arquivo
    contados = {str(k): _num(v) for k, v in contados.items() if _num(v)} if isinstance(contados, dict) and chave else {}
    return {"batida": _num(d.get("batida")), "parado": p, "contados": contados, "chave": chave if isinstance(chave, str) else ""}


def bater(agora: Optional[float] = None, boot: Optional[float] = None) -> Optional[dict]:
    """Diz que o JARVIS está vivo. Devolve o período parado ({"inicio", "fim", "motivo"}) quando acabou de sair de um."""
    agora = agora or time.time()
    with _lock:
        ultima, subiu = _mem["batida"], not _mem["batida"]
        if subiu:
            ultima = _load()["batida"]
        _mem["batida"] = agora
        achado = None
        if ultima and agora - ultima >= PARADO_S:
            if subiu:
                from modules import ligar_desligar

                boot = boot if boot is not None else ligar_desligar.boot_time()
                motivo = "pc" if boot and boot > ultima else "jarvis"
            else:
                motivo = "suspenso"
            achado = {"inicio": ultima, "fim": agora, "motivo": motivo}
            if motivo == "pc" and agora - boot >= PARADO_S:
                achado["religou"] = boot  # o PC já estava ligado e eu não: não é tempo de PC desligado
        if achado or abs(agora - _mem["gravada"]) >= GRAVA_S:  # abs: o relógio pode voltar
            _mem["gravada"] = agora
            d = _load()
            safe_io.write_json(_PATH, {**d, "batida": agora, **({"parado": achado} if achado else {})})
    if achado:
        log.info("Ausência: fiquei parado %.0f min (%s)", (agora - ultima) / 60, achado["motivo"])
    return achado


def ultimo_parado() -> Optional[dict]:
    """O último período em que ele não rodou, se terminou nas últimas 24 horas."""
    p = _load()["parado"]
    return p if p and time.time() - p["fim"] < 86400 else None


# ------------------------------------------------------------------ o que já foi contado
def _abrir_chave(d: dict[str, Any]) -> bytes:
    """A chave das impressões. Sem ela (arquivo de outro PC ou estragado) nasce outra, e o que já foi contado é esquecido."""
    from config import cofre

    if d["chave"] and d["chave"] == _chave["cifrada"]:
        return _chave["valor"]
    if d["chave"]:
        try:
            _chave.update(cifrada=d["chave"], valor=cofre.decifrar(d["chave"]).encode("ascii"))
            return _chave["valor"]
        except (cofre.CofreErro, ValueError):
            log.warning("Ausência: a chave das impressões não abriu; começo outra")
    elif _chave["valor"]:  # ainda não foi para o arquivo (ou o cofre recusou): segue a que está na memória
        d["chave"] = _chave["cifrada"]
        return _chave["valor"]
    valor = secrets.token_hex(32)
    try:
        cifrada = cofre.cifrar(valor)
    except cofre.CofreErro:
        log.exception("Ausência: não consegui proteger a chave; o que contei só fica na memória")
        cifrada = ""
    _chave.update(cifrada=cifrada, valor=valor.encode("ascii"))
    d.update(chave=cifrada, contados={})
    return _chave["valor"]


def _marca(chave: bytes, ident: str) -> str:
    return hmac.new(chave, " ".join(str(ident).lower().split()).encode("utf-8"), hashlib.sha256).hexdigest()[:24]


def so_novo() -> Callable[[str], bool]:
    """Diz se um fato (pela identidade dele, ex.: "lembrete:3:2026-12-23 08:00") ainda não foi contado numa volta. Antes a
    comparação era pelo texto, e "3 avisos" que virava "4 avisos" contava os três de novo."""
    with _lock:
        d = _load()
        chave = _abrir_chave(d)
        contados = {**d["contados"], **_contados_mem}
    return lambda ident: _marca(chave, ident) not in contados


def contar(idents: list[str], agora: Optional[float] = None) -> None:
    """Anota o que foi contado. Chame só depois que o resumo chegou ao senhor (tela ou voz)."""
    if not idents:
        return
    agora = agora or time.time()
    with _lock:
        d = _load()
        chave = _abrir_chave(d)
        novas = {_marca(chave, i): agora for i in idents}
        vivos = {k: v for k, v in d["contados"].items() if agora - v < GUARDA_DIAS * 86400}
        try:
            if not d["chave"]:
                raise OSError("sem a chave protegida, a impressão não vai para o disco")
            safe_io.write_json(_PATH, {**d, "contados": {**vivos, **novas}})
        except OSError:
            log.exception("Ausência: não gravei o que já foi contado; vale até eu reiniciar")
            _contados_mem.update(novas)


def reset_for_tests() -> None:
    _mem.update(batida=0.0, gravada=0.0)
    _chave.update(cifrada="", valor=b"")
    _contados_mem.clear()
