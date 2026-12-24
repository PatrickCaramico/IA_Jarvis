"""V9.6.3: o estado do microfone do PC, como ele está de verdade, e o "falar sem chamar".

Quem abre o microfone é sempre o ouvido (`scripts/voice_listener.py`), que transcreve no próprio PC. Ele conta aqui o que
está fazendo (`relatar`), e as telas mostram isso, não o que a preferência diz. Antes a tela dizia "em espera" com o
ouvido parado, e o 🎙 usava o navegador ou a Groq, que mandam o áudio para fora do PC.

- O microfone começa FECHADO a cada entrada no Windows (`ao_subir`); a espera pelo nome só liga quando o senhor pede.
- "Falar" (🎙, espaço ou a tecla do app) abre o microfone para UM pedido. O texto volta só para a tela que pediu
  (`eventos`, com um número secreto) e fica na memória só até ela ler: não passa por aviso às telas, log nem arquivo.
- Só este PC pode mandar abrir o microfone (routes/microfone.py): um celular na rede não escuta a casa de longe.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
from typing import Any, Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.microfone")

_PATH = settings.DATA_DIR / "microfone.json"  # só a última entrada no Windows (nada de áudio nem de texto)
SEM_NOTICIA_S = 25.0  # o ouvido conta o estado a cada 10 s; passou disso, ele não está rodando
SAUDAVEL_S = 60.0  # só depois disso funcionando um erro novo vira aviso de novo
PESADO_PCT = 40.0  # % de UM núcleo, na média de um minuto
FALA_MAX_S = 40.0
ESTADOS_DO_OUVIDO = ("fechado", "espera", "ouvindo", "pausado", "erro")

ROTULOS = {"desligado": "Microfone desligado", "espera": "Esperando “Jarvis”", "ouvindo": "Ouvindo",
           "pausado": "Espera pausada", "erro": "Erro no microfone"}
# Só o que se sabe; "nao_sei" diz que não se sabe.
MOTIVOS = {
    "parado": ("o ouvido do JARVIS não está rodando", "Feche e abra o JARVIS pelo Iniciar-JARVIS."),
    "desconectado": ("não encontrei nenhum microfone ligado ao PC", "Confira o cabo do microfone."),
    "escolhido": ("não achei o microfone escolhido nas configurações", "Confira o cabo ou escolha outro em Voz."),
    "ocupado": ("o Windows disse que ele está em uso por outro programa", "Feche o programa que está usando o microfone."),
    "sem_audio": ("ele parou de mandar som", "Confira se o microfone foi desconectado."),
    "mudo": ("ele está aberto, mas só chega silêncio total: pode estar no mudo",
             "Confira o mudo no Windows e no próprio microfone, e a permissão em Privacidade."),
    "nao_sei": ("não consegui abrir, e não sei o motivo",
                "Confira a permissão em Configurações do Windows, Privacidade, Microfone."),
}
PAUSAS = {"reuniao": "em reunião", "jogo": "durante o jogo", "gravacao": "durante a gravação"}

_ouvido: dict[str, Any] = {}
_ordem: dict[str, Any] = {}
_fala: dict[str, Any] = {}
_aviso: dict[str, Any] = {}
_ultimo: dict[str, Any] = {}


def reset_for_tests() -> None:
    _ouvido.clear()
    _ouvido.update(at=None, estado="fechado", motivo="", nome="", cpu=None, amostras=[])
    _ordem.clear()
    _ordem.update(n=0, tipo="", id="", mudou=None)
    _fala.clear()
    _fala.update(id="", desde=0.0, eventos=[], fim=True, mudou=None)
    _aviso.clear()
    _aviso.update(dado=False, bem_desde=None, parado_desde=None)
    _ultimo.clear()


reset_for_tests()


# ------------------------------------------------------------------ o que o ouvido conta
def _vivo(agora: float) -> bool:
    return _ouvido["at"] is not None and agora - _ouvido["at"] <= SEM_NOTICIA_S


def relatar(estado: str, motivo: str = "", cpu: Optional[float] = None, nome: str = "", agora: Optional[float] = None) -> dict:
    agora = agora if agora is not None else time.monotonic()
    if estado not in ESTADOS_DO_OUVIDO:
        raise ValueError("estado do ouvido inválido")
    _ouvido.update(at=agora, estado=estado, motivo=motivo if motivo in MOTIVOS or motivo in PAUSAS else ("nao_sei" if estado == "erro" else ""),
                   nome=str(nome or "")[:80])
    if cpu is not None:
        _ouvido["amostras"] = [a for a in _ouvido["amostras"] if agora - a[0] <= 60] + [(agora, max(0.0, float(cpu)))]
    return situacao(agora=agora)


def ultima_noticia() -> float:
    """Quando o ouvido falou pela última vez (relógio), ou 0."""
    return _ouvido["at"] or 0.0


def peso(agora: Optional[float] = None) -> Optional[float]:
    """% de um núcleo do processador que o ouvido usa (média do último minuto). None = ainda não medi."""
    agora = agora if agora is not None else time.monotonic()
    v = [c for at, c in _ouvido["amostras"] if agora - at <= 75]
    return round(sum(v) / len(v), 1) if v else None


def situacao(modo: Optional[str] = None, agora: Optional[float] = None) -> dict:
    """{"estado", "rotulo", "motivo", "acao", "peso", "pesado", "nome"}: o que as telas e o autodiagnóstico mostram."""
    from modules import palavra_jarvis

    agora = agora if agora is not None else time.monotonic()
    espera = (modo or palavra_jarvis.mode()) == "palavra" or palavra_jarvis.test_active(agora)
    estado, motivo = _ouvido["estado"], _ouvido["motivo"]
    if not _vivo(agora):
        # sem o ouvido ninguém abre o microfone: com a espera desligada isso é "desligado" mesmo
        estado, motivo = ("erro", "parado") if espera else ("desligado", "")
    elif estado == "fechado" or (estado in ("espera", "pausado") and not espera):
        estado, motivo = "desligado", ""
    texto, acao = MOTIVOS.get(motivo, ("", "")) if estado == "erro" else (PAUSAS.get(motivo, ""), "")
    p = peso(agora)
    return {"estado": estado, "rotulo": ROTULOS[estado], "motivo": texto, "acao": acao, "espera_ligada": espera,
            "ouvido": _vivo(agora), "peso": p, "pesado": bool(p is not None and p >= PESADO_PCT and len(_ouvido["amostras"]) >= 3),
            "nome": _ouvido["nome"] if _vivo(agora) else ""}


def para_fora(s: dict) -> dict:
    """V9.6.3 (mobile): o que outro aparelho lê do microfone do PC: só o estado. Nome do aparelho, motivo e peso ficam aqui."""
    return {k: s.get(k) for k in ("estado", "rotulo", "espera_ligada", "ouvido")}


async def avisar_telas(forcar: bool = False) -> dict:
    """Manda o estado para as telas quando muda, e avisa UMA vez quando a espera para de funcionar."""
    from core import runtime

    agora = time.monotonic()
    s = situacao(agora=agora)
    chave = (s["estado"], s["motivo"], s["espera_ligada"], s["ouvido"])
    if forcar or chave != _ultimo.get("chave"):
        _ultimo["chave"] = chave
        await runtime.manager.broadcast({"type": "microfone", **s})
    if s["estado"] == "erro" and s["espera_ligada"]:
        _aviso["bem_desde"] = None
        if s["ouvido"]:
            _aviso["parado_desde"] = None
        elif _aviso["parado_desde"] is None:
            _aviso["parado_desde"] = agora
        # sem notícia: espera um pouco. Ao ligar (ou religar) o JARVIS, o ouvido ainda vai contar que está ali
        from modules import recuperacao

        # V9.6.3: parado, ele é religado sozinho primeiro; o aviso só sai se isso não resolver
        if not _aviso["dado"] and (s["ouvido"] or (agora - _aviso["parado_desde"] >= SEM_NOTICIA_S and not recuperacao.cuidando_do_ouvido())):
            _aviso["dado"] = True  # antes de entregar: uma falha na entrega não vira repetição
            from core import watchers

            await watchers.deliver_alert("microfone", f"Não estou ouvindo o seu chamado, senhor: {s['motivo']}. {s['acao']}",
                                         publico=True, celular=None)
        return s
    _aviso["parado_desde"] = None
    if _aviso["dado"]:
        _aviso["bem_desde"] = _aviso["bem_desde"] or agora
        if agora - _aviso["bem_desde"] >= SAUDAVEL_S:
            _aviso.update(dado=False, bem_desde=None)
    return s


# ------------------------------------------------------------------ ordens para o ouvido (espera longa, sem ficar perguntando)
def _sinal(d: dict) -> asyncio.Event:
    d["mudou"] = d["mudou"] or asyncio.Event()
    return d["mudou"]


def _acorda(d: dict) -> None:
    if d["mudou"] is not None:
        d["mudou"].set()
        d["mudou"] = None


def _ordenar(tipo: str, fala: str = "") -> None:
    _ordem.update(n=_ordem["n"] + 1, tipo=tipo, id=fala)
    _acorda(_ordem)


def reconferir() -> None:
    """O modo mudou: o ouvido relê já (desligar fecha o microfone na hora, não na próxima consulta)."""
    _ordenar("modo")


async def ordem(depois: int, espera_s: float = 20.0) -> dict:
    if _ordem["n"] == depois:
        try:
            await asyncio.wait_for(_sinal(_ordem).wait(), timeout=espera_s)
        except asyncio.TimeoutError:
            pass
    velha = _ordem["tipo"] == "falar" and (_fala["fim"] or _fala["id"] != _ordem["id"])
    return {"n": _ordem["n"], "tipo": "" if velha or _ordem["n"] == depois else _ordem["tipo"],
            "id": "" if velha else _ordem["id"]}


# ------------------------------------------------------------------ falar sem chamar
def falar(agora: Optional[float] = None) -> str:
    """Abre o microfone para um pedido. Devolve o número secreto da fala. RuntimeError = o ouvido não está rodando."""
    agora = agora if agora is not None else time.monotonic()
    if not _vivo(agora):
        raise RuntimeError("O ouvido do JARVIS não está rodando neste PC. " + MOTIVOS["parado"][1])
    if not _fala["fim"]:
        evento(_fala["id"], "fim")  # outra tela pediu agora: a anterior fecha sem pedido
    _acorda(_fala)
    _fala.update(id=secrets.token_urlsafe(12), desde=agora, eventos=[], fim=False)
    _ordenar("falar", _fala["id"])
    return _fala["id"]


def parar(fala: str, descartar: bool = False) -> bool:
    if fala != _fala["id"] or _fala["fim"]:
        return False
    if descartar:
        evento(fala, "fim")
    _ordenar("descartar" if descartar else "parar", fala)
    return True


def evento(fala: str, tipo: str, texto: str = "", conf: Optional[float] = None) -> bool:
    """O ouvido conta o andamento: "ouvindo", "parcial", "texto", "erro" (o motivo) e "fim"."""
    if fala != _fala["id"] or _fala["fim"]:
        return False  # fala cancelada: o que ainda chegar é jogado fora
    if tipo == "erro":
        motivo, acao = MOTIVOS.get(texto, MOTIVOS["nao_sei"])
        texto = f"Não consegui ouvir: {motivo}. {acao}"
    if tipo == "parcial":  # só o último pedaço interessa
        _fala["eventos"] = [e for e in _fala["eventos"] if e["tipo"] != "parcial"]
    n = (_fala["eventos"][-1]["n"] if _fala["eventos"] else _fala.get("lidos", 0)) + 1
    _fala["eventos"].append({"n": n, "tipo": tipo, "texto": texto[:1000], "conf": conf})
    _fala["fim"] = tipo in ("fim", "erro")
    _acorda(_fala)
    return True


async def eventos(fala: str, espera_s: float = 20.0) -> dict:
    """O que aconteceu desde a última leitura. Lido, sai da memória."""
    if fala != _fala["id"]:
        return {"eventos": [], "fim": True}
    if not _fala["eventos"] and not _fala["fim"]:
        if time.monotonic() - _fala["desde"] > FALA_MAX_S:
            evento(fala, "erro", "parado")
        else:
            try:
                await asyncio.wait_for(_sinal(_fala).wait(), timeout=espera_s)
            except asyncio.TimeoutError:
                pass
        if fala != _fala["id"]:
            return {"eventos": [], "fim": True}
    prontos = _fala["eventos"]
    if prontos:
        _fala.update(eventos=[], lidos=prontos[-1]["n"])
    return {"eventos": prontos, "fim": _fala["fim"]}


# ------------------------------------------------------------------ liga e desliga a espera
async def mudar_modo(modo: str) -> dict:
    """Pela voz ou pelo botão: salva, o ouvido abre/fecha já e todas as telas mudam."""
    from core import runtime
    from modules import palavra_jarvis, prefs

    patch = palavra_jarvis.sync_patch({"mic_mode": modo})
    await asyncio.to_thread(prefs.update, patch)
    reconferir()
    await runtime.manager.broadcast({"type": "prefs_updated", "mic_push_to_talk": True, "mic_mode": modo})
    return await avisar_telas(forcar=True)


# ------------------------------------------------------------------ começa fechado
async def ao_subir() -> bool:
    """Entrou no Windows de novo (ou primeira vez nesta versão): a espera volta desligada. O JARVIS religado no meio do dia
    (atualização, guardião) mantém o que o senhor escolheu. Devolve se desligou."""
    from modules import ligar_desligar, palavra_jarvis, prefs

    marca = await asyncio.to_thread(ligar_desligar.ler_marca)
    chave = str((marca or {}).get("chave") or "")
    try:
        antes = await asyncio.to_thread(safe_io.read_json, _PATH)
    except Exception:  # noqa: BLE001 - sem arquivo ou estragado: na dúvida, fechado
        antes = None
    if isinstance(antes, dict) and str(antes.get("entrada")) == chave:
        return False
    await asyncio.to_thread(prefs.update, palavra_jarvis.sync_patch({"mic_mode": "botao"}))
    await asyncio.to_thread(safe_io.write_json, _PATH, {"entrada": chave})
    log.info("Entrada nova no Windows: o microfone começa fechado.")
    return True


async def servico() -> None:
    """Confere a cada 5 s (o ouvido pode ter parado sem avisar)."""
    try:
        await ao_subir()
    except Exception:  # noqa: BLE001
        log.exception("Não consegui deixar o microfone fechado ao entrar")
    while True:
        try:
            await avisar_telas()
        except Exception:  # noqa: BLE001
            log.exception("Falha ao conferir o microfone")
        await asyncio.sleep(5)
