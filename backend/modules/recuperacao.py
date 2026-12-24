"""V9.6.3 (Mega Otimização): cada tarefa de fundo cai, trava e volta sozinha, sem derrubar o JARVIS inteiro.

Antes, só as tarefas das skills religavam quando caíam. As outras (lembretes, notícias, nuvem...) morriam em silêncio até o
próximo reinício, e uma tarefa travada não aparecia em lugar nenhum. A regra combinada com o senhor é "religar o que dá":

- caiu: religa sozinha (5 s, 10 s... até 5 min entre tentativas);
- parou num ponto que não anda há 15 min: se é espera do próprio JARVIS, encerra só ela e liga de novo; se é um trabalho numa
  thread (o Python não consegue matar uma), ela fica parada, o resto continua, e o aviso oferece reiniciar o JARVIS;
- pesou demais (metade de um núcleo por 5 min): religa; se pesar de novo na mesma hora, descansa 30 min;
- o ouvido do microfone é um programa à parte: parou de dar notícia ou pesou demais, é religado, no máximo 3 vezes por hora.

Cada problema avisa uma vez por dia. Lembretes, alarmes, remédios e segurança nunca descansam por peso.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import os
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Optional

log = logging.getLogger("jarvis.recuperacao")

RAIZ = Path(__file__).resolve().parents[2]
CONFERE_S = 30
BURACO_S = 180          # sem conferir por tanto tempo, o PC ficou suspenso: ninguém travou, foi o tempo que pulou
TRAVOU_S = 15 * 60
PESO_NUCLEO = 50.0      # % de um núcleo
PESO_S = 5 * 60
DE_NOVO_S = 3600
DESCANSO_S = 30 * 60
AVISA_DE_NOVO_S = 24 * 3600
SEM_OUVIDO_S = 45
OUVIDO_POR_HORA = 3
ESSENCIAIS = {"reminder_worker_loop", "worker_loop", "lembretes_remedios", "vigia_camera", "vigia_usb", "servico", "recuperacao"}
ESPERAS = {"sleep", "wait", "get", "wait_for", "acquire"}  # dormir, esperar um sinal ou ter prazo próprio não é travar
NOMES = {"reminder_worker_loop": "os lembretes", "worker_loop": "os alarmes", "fan_watcher_loop": "o placar do time", "water_watcher_loop": "o aviso de água",
         "triggers_watcher_loop": "os gatilhos", "notifications_watcher_loop": "as notificações do Windows", "news_watcher_loop": "as notícias",
         "sync_loop": "o modo nuvem", "alerts_loop": "os alertas de contas e da região", "habits_loop": "os hábitos", "clipboard_loop": "os copiados", "servico": "o estado do microfone",
         "auto_update_loop": "a atualização automática", "always_on_loop": "o início com o Windows", "vigia_camera": "o vigia da câmera",
         "lembretes_remedios": "os lembretes de remédio", "caixa_de_entrada": "o e-mail", "guardiao_dados": "o backup automático", "vigia_sistema": "o vigia do sistema"}

_servicos: dict[str, dict[str, Any]] = {}
_avisados: dict[str, float] = {}
_relogio: dict[str, float] = {"conferiu": 0.0}
_ouvido: dict[str, Any] = {"visto": False, "fora": None, "pesado": None, "religadas": [], "desistiu": False, "subiu": time.monotonic()}


def nome_de(servico: str) -> str:
    return NOMES.get(servico) or f"a tarefa “{servico.replace('_', ' ')}”"


# ------------------------------------------------------------------ cada tarefa com o seu supervisor
async def vigiar(nome: str, fn: Callable[[], Any]) -> None:
    """Roda a tarefa numa caixa própria e religa. Termina só quando ela termina de propósito ou o JARVIS está desligando."""
    chave, n = nome, 2
    while chave in _servicos and _servicos[chave]["estado"] != "terminou":  # contas e região têm a mesma função "alerts_loop"
        chave, n = f"{nome}#{n}", n + 1
    s = _servicos[chave] = {"nome": nome, "tarefa": None, "estado": "ok", "motivo": "", "alvo": None, "desde": 0.0,
                            "quedas": 0, "pesado": None, "religou_peso": -1e12, "segundos": 0.0}
    from modules import consumo

    consumo.marcar(consumo.parte_do_servico(nome), chave)
    espera = 5.0
    while True:
        ini = time.monotonic()
        s.update(tarefa=asyncio.create_task(fn()), alvo=None, pesado=None)
        try:
            await asyncio.wait({s["tarefa"]})
        except asyncio.CancelledError:
            s["tarefa"].cancel()
            raise
        t, motivo = s["tarefa"], s["motivo"]
        s["motivo"] = ""
        exc = None if t.cancelled() else t.exception()
        if not motivo and exc is None:
            s["estado"] = "terminou"
            return
        if motivo == "descanso":
            await asyncio.sleep(DESCANSO_S)
        elif not motivo:
            espera = 5.0 if time.monotonic() - ini > 300 else espera
            s.update(quedas=s["quedas"] + 1, estado="religando")
            log.error("A tarefa %s caiu; religando em %.0f s.", nome, espera, exc_info=exc)
            await _avisar(f"caiu:{chave}", f"Senhor, {nome_de(nome)}: tive uma falha nessa parte e a religuei sozinho. O resto não parou.")
            await asyncio.sleep(espera)
            espera = min(300.0, espera * 2)
        s["estado"] = "ok"


async def _avisar(chave: str, texto: str, reiniciar: bool = False) -> None:
    agora = time.time()
    if agora - _avisados.get(chave, 0) < AVISA_DE_NOVO_S:
        return
    _avisados[chave] = agora  # antes de entregar: uma falha na entrega não vira repetição
    try:
        from core import confirm, session, watchers

        if not reiniciar:
            await watchers.deliver_alert("saude", texto, publico=True, celular=None, falar=False)
            return
        pergunta = fala = None
        if confirm.pending() is None and not session.busy:
            pergunta = ("skill", {"name": "reiniciar_jarvis", "args": {}, "origin": "recuperacao", "message": ""})
            fala = texto + " Quer que eu reinicie agora?"
        await watchers.deliver_alert("falha", texto + " Para resolver, diga: reinicia o JARVIS.", publico=True, celular=None, fala=fala, pergunta=pergunta)
    except Exception:  # noqa: BLE001 - sem aviso, a tarefa ainda precisa religar
        log.exception("Recuperação: não consegui avisar")


# ------------------------------------------------------------------ travou? pesou?
def onde_espera(tarefa: asyncio.Task) -> tuple[Any, list[str]]:
    """(o que a tarefa está esperando, as funções no caminho). O mesmo objeto por muito tempo = não andou."""
    o, nomes = tarefa.get_coro(), []
    while True:
        if inspect.iscoroutine(o):
            nomes.append(o.cr_code.co_name)
        prox = getattr(o, "cr_await", None) or getattr(o, "gi_yieldfrom", None) or getattr(o, "ag_await", None)
        if prox is None:
            return o, nomes
        o = prox


def _andou(s: dict[str, Any], agora: float) -> str:
    """"" = está bem; "thread" ou "espera" = parada no mesmo ponto há tempo demais."""
    alvo, nomes = onde_espera(s["tarefa"])
    if alvo is not s["alvo"] or ESPERAS & set(nomes):
        s.update(alvo=alvo, desde=agora)
        return ""
    return "" if agora - s["desde"] < TRAVOU_S else "thread" if "to_thread" in nomes else "espera"


def _pesou(s: dict[str, Any], chave: str, agora: float, passou: float) -> bool:
    from modules import consumo

    total = consumo.segundos_do_servico(chave)
    nucleo, s["segundos"] = (total - s["segundos"]) / max(1.0, passou) * 100, total
    s["pesado"] = (s["pesado"] or agora) if nucleo >= PESO_NUCLEO else None
    return s["pesado"] is not None and agora - s["pesado"] >= PESO_S


def _religar(s: dict[str, Any], motivo: str) -> None:
    s["motivo"] = motivo
    s["tarefa"].cancel()


async def conferir(agora: Optional[float] = None) -> None:
    agora = time.monotonic() if agora is None else agora
    passou, _relogio["conferiu"] = agora - _relogio["conferiu"], agora
    if passou > BURACO_S:  # primeira volta, ou o PC ficou suspenso
        for chave, s in _servicos.items():
            s.update(alvo=None, pesado=None)
            _pesou(s, chave, agora, passou)
            s["pesado"] = None
        return
    for chave, s in list(_servicos.items()):
        if s["tarefa"] is None or s["tarefa"].done() or s["tarefa"].get_coro().cr_running:
            continue
        parada, nome = _andou(s, agora), nome_de(s["nome"])
        if not parada and s["estado"] == "parada":
            s["estado"] = "ok"
            log.info("A tarefa %s voltou a andar sozinha.", chave)
        if parada == "thread":
            if s["estado"] != "parada":
                s["estado"] = "parada"
                log.error("A tarefa %s está presa num trabalho há %d min e não dá para encerrar só ela.", chave, TRAVOU_S // 60)
                await _avisar(f"travou:{chave}", f"Senhor, {nome}: essa parte travou e eu não consigo encerrar só ela. O resto continua funcionando.", True)
            continue
        if parada:
            log.error("A tarefa %s não andava há %d min; religando.", chave, TRAVOU_S // 60)
            _religar(s, "travou")
            await _avisar(f"travou:{chave}", f"Senhor, {nome}: essa parte tinha travado e a religuei sozinho. O resto não parou.")
        elif _pesou(s, chave, agora, passou):
            de_novo = agora - s["religou_peso"] < DE_NOVO_S
            if de_novo and s["nome"] in ESSENCIAIS:  # religar não resolveu, e ela não pode parar: segue trabalhando
                s["pesado"] = None
                continue
            s.update(religou_peso=agora, pesado=None)
            log.warning("A tarefa %s passou de %.0f%% de um núcleo por %d min; %s.", chave, PESO_NUCLEO, PESO_S // 60, "descansa" if de_novo else "religando")
            if de_novo:
                s["estado"] = "descansando"
                _religar(s, "descanso")
                await _avisar(f"descanso:{chave}", f"Senhor, {nome}: essa parte continuou pesando no processador, então a pausei por meia hora.")
            else:
                _religar(s, "peso")
                await _avisar(f"peso:{chave}", f"Senhor, {nome}: essa parte estava pesando no processador e a religuei sozinho.")


# ------------------------------------------------------------------ o ouvido do microfone (outro programa)
def _pode_ligar_ouvido() -> bool:
    return (os.name == "nt" and (RAIZ / "backend" / "venv" / "Scripts" / "pythonw.exe").exists()
            and (Path.home() / ".jarvis-voice" / "vosk-model-small-pt-0.3").exists())


def _subindo_ou_desligando() -> bool:
    import sys

    sys.path.insert(0, str(RAIZ / "scripts"))
    try:
        import ligar_jarvis
    finally:
        sys.path.pop(0)
    return ligar_jarvis.starting_now() or ligar_jarvis.pc_desligando()


def _trocar_ouvido() -> None:
    """Encerra o antigo (só se o número for mesmo o do ouvido desta pasta) e abre outro, como o Iniciar-JARVIS.bat faz."""
    import psutil

    try:
        velho = psutil.Process(int((RAIZ / "logs" / "ouvido.pid").read_text(encoding="ascii").strip()))
        if any(a.endswith("voice_listener.py") for a in velho.cmdline()) and Path(velho.cwd()).resolve() == (RAIZ / "scripts").resolve():
            velho.kill()
            velho.wait(5)
    except (OSError, ValueError, psutil.Error):
        log.debug("Recuperação: não havia ouvido antigo para encerrar", exc_info=True)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    subprocess.Popen([str(RAIZ / "backend" / "venv" / "Scripts" / "pythonw.exe"), "voice_listener.py"],  # noqa: S603 - lista fixa
                     cwd=str(RAIZ / "scripts"), creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def cuidando_do_ouvido() -> bool:
    """O aviso "não estou ouvindo" espera a tentativa de religar: só sai se ela não resolver."""
    return not _ouvido["desistiu"] and _pode_ligar_ouvido()


async def conferir_ouvido(agora: Optional[float] = None) -> None:
    from modules import microfone

    agora = time.monotonic() if agora is None else agora
    s = microfone.situacao(agora=agora)
    if s["ouvido"]:
        _ouvido.update(visto=True, fora=None, desistiu=False)
        _ouvido["pesado"] = (_ouvido["pesado"] or agora) if s["pesado"] else None
        if _ouvido["pesado"] is None or agora - _ouvido["pesado"] < PESO_S:
            return
        motivo = "peso"
    else:
        _ouvido["pesado"] = None
        _ouvido["fora"] = _ouvido["fora"] or agora
        # ao ligar o JARVIS, quem abre o ouvido é o Iniciar-JARVIS.bat, depois do backend
        if agora - _ouvido["fora"] < SEM_OUVIDO_S or not (_ouvido["visto"] or agora - _ouvido["subiu"] > 180):
            return
        motivo = "parou"
    if not await asyncio.to_thread(_pode_ligar_ouvido) or await asyncio.to_thread(_subindo_ou_desligando):
        return
    _ouvido["religadas"] = [t for t in _ouvido["religadas"] if agora - t < 3600]
    if motivo == "peso" and _ouvido["religadas"]:  # religar não resolveu: não fica cortando o microfone do senhor
        _ouvido["pesado"] = None
        await _avisar("ouvido:peso", "Senhor, o ouvido do microfone continua pesando mesmo depois de religado. Se incomodar, desligue a espera e use o botão de falar.")
        return
    if len(_ouvido["religadas"]) >= OUVIDO_POR_HORA:
        if not _ouvido["desistiu"]:
            _ouvido["desistiu"] = True
            log.error("O ouvido parou %d vezes na última hora; não religo mais por enquanto.", OUVIDO_POR_HORA)
        return
    _ouvido["religadas"].append(agora)
    _ouvido.update(fora=None, pesado=None)
    log.warning("Religando o ouvido do microfone (%s).", "pesava demais" if motivo == "peso" else "parou de dar notícia")
    await asyncio.to_thread(_trocar_ouvido)
    await _avisar("ouvido", "Senhor, o ouvido do microfone " + ("estava pesando" if motivo == "peso" else "tinha parado") + " e o religuei sozinho.")


def estado() -> dict[str, list[str]]:
    """Para o autodiagnóstico: {"parada": [...], "religando": [...], "descansando": [...], "ok": [...]}."""
    out: dict[str, list[str]] = {"parada": [], "religando": [], "descansando": [], "ok": []}
    for s in _servicos.values():
        if s["estado"] in out:
            out[s["estado"]].append(nome_de(s["nome"]))
    return out


def reset_for_tests() -> None:
    _servicos.clear()
    _avisados.clear()
    _relogio["conferiu"] = 0.0
    _ouvido.update(visto=False, fora=None, pesado=None, religadas=[], desistiu=False, subiu=0.0)
