"""V9.6.3 (Mega Otimização): cada tarefa de fundo cai, trava e volta sozinha, sem derrubar o JARVIS inteiro.

Antes, só as tarefas das skills religavam quando caíam. As outras (lembretes, notícias, nuvem...) morriam em silêncio até o
próximo reinício, e uma tarefa travada não aparecia em lugar nenhum. A regra combinada com o senhor é "religar o que dá":

- caiu (ou foi cancelada sem ninguém pedir): religa sozinha (5 s, 10 s... até 5 min entre tentativas);
- parou num ponto que não anda: se é espera do próprio JARVIS, encerra só ela e liga de novo; se é um trabalho numa thread (o Python
  não consegue matar uma), ela fica parada, o resto continua, e o aviso oferece reiniciar o JARVIS. Trabalho comprido que está andando
  (backup, varredura, caixa de entrada grande) não é travamento; esperar com prazo vale até o prazo;
- pesou demais (metade de um núcleo por 5 min, no laço ou em threads): religa; se pesar de novo na mesma hora, descansa 30 min;
- o ouvido do microfone é um programa à parte: com a espera ligada e sem pausa, se parou de dar notícia ou pesou demais, é religado, no
  máximo 3 vezes por hora. Com a espera desligada, fica como o senhor deixou.

Cada parte avisa uma vez por dia, e só diz "religuei" depois de ver que ela ficou de pé. Lembretes, alarmes, remédios e segurança nunca
descansam por peso. Limite: o que a tarefa manda para outras tarefas, threads próprias ou outros programas não entra no peso dela.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import os
import subprocess
import threading
import time
import types
from pathlib import Path
from typing import Any, Callable, Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.recuperacao")

RAIZ = Path(__file__).resolve().parents[2]
_trava = threading.Lock()
_PATH = settings.DATA_DIR / "recuperacao.json"  # só quando cada parte foi avisada (nome da parte e horário)
CONFERE_S = 30
BURACO_S = 180          # sem conferir por tanto tempo, o PC ficou suspenso: ninguém travou, foi o tempo que pulou
TRAVOU_S = 15 * 60
SINAL_S = 3600          # esperar um sinal sem prazo próprio: passou disso, ele não vem mais
FOLGA_PRAZO_S = 5 * 60  # além do prazo que a própria espera diz ter
TRABALHO_S = (3600, TRAVOU_S)  # trabalho numa thread: (limite total, limite sem andar nada)
TRABALHO_LONGO = {"guardiao_dados": (3 * 3600, 1800), "otimizacao_diaria": (2 * 3600, 1800), "caixa_de_entrada": (3600, 1800)}
CONFIRMA_S = 10         # religada de pé por tanto tempo = voltou de verdade; só então eu conto
NAO_VOLTOU = 5          # quedas seguidas sem parar de pé
SAIR_S = 5
THREAD_S = 1.0          # de quanto em quanto tempo olho se a thread de quem saiu já acabou
PESO_NUCLEO = 50.0      # % de um núcleo
PESO_S = 5 * 60
DE_NOVO_S = 3600
DESCANSO_S = 30 * 60
AVISA_DE_NOVO_S = 24 * 3600
SEM_OUVIDO_S = 45
PAUSA_CALA_S = 15 * 60  # ouvido parado numa pausa: até aqui espero a pausa acabar; depois, o aviso sai
OUVIDO_POR_HORA = 3
ESSENCIAIS = {"reminder_worker_loop", "worker_loop", "lembretes_remedios", "vigia_camera", "vigia_usb", "servico", "recuperacao", "vigiar_prazo"}
ESPERAS = {"sleep": "delay", "wait_for": "timeout", "wait": "timeout", "get": "", "acquire": ""}  # função -> onde ela guarda o prazo
NOMES = {"reminder_worker_loop": "os lembretes", "worker_loop": "os alarmes", "fan_watcher_loop": "o placar do time", "water_watcher_loop": "o aviso de água",
         "triggers_watcher_loop": "os gatilhos", "notifications_watcher_loop": "as notificações do Windows", "news_watcher_loop": "as notícias",
         "sync_loop": "o modo nuvem", "alerts_loop": "os alertas de contas e da região", "habits_loop": "os hábitos", "clipboard_loop": "os copiados", "servico": "o estado do microfone",
         "vigiar_prazo": "o prazo da sessão", "auto_update_loop": "a atualização automática", "always_on_loop": "o início com o Windows", "vigia_camera": "o vigia da câmera",
         "lembretes_remedios": "os lembretes de remédio", "caixa_de_entrada": "o e-mail", "guardiao_dados": "o backup automático", "vigia_sistema": "o vigia do sistema"}

_servicos: dict[str, dict[str, Any]] = {}
_relogio: dict[str, float] = {"conferiu": 0.0}
_ouvido: dict[str, Any] = {}


def nome_de(servico: str) -> str:
    return NOMES.get(servico) or f"a tarefa “{servico.replace('_', ' ')}”"


# ------------------------------------------------------------------ cada tarefa com o seu supervisor
@types.coroutine
def _passos(coro: Any, chave: str, parte: str):
    """Anda a tarefa passo a passo, medindo o processador que ela gasta no laço principal (fora das threads)."""
    from modules import consumo

    valor, erro = None, None
    while True:
        ini = time.thread_time()
        try:
            pedido = coro.send(valor) if erro is None else coro.throw(erro)
        except StopIteration as fim:
            return fim.value
        finally:
            gasto = time.thread_time() - ini
            consumo.creditar(parte, gasto)
            consumo.creditar_servico(chave, gasto)
        valor, erro = None, None
        try:
            valor = yield pedido
        except GeneratorExit:
            coro.close()
            raise
        except BaseException as exc:  # noqa: BLE001 - quem trata (ou não) é a própria tarefa
            erro = exc


async def _medida(coro: Any, chave: str, parte: str) -> Any:
    return await _passos(coro, chave, parte)


async def vigiar(nome: str, fn: Callable[[], Any]) -> None:
    """Roda a tarefa numa caixa própria e religa. Termina só quando ela termina de propósito ou o JARVIS está desligando."""
    from modules import consumo

    chave, n = nome, 2
    while chave in _servicos and _servicos[chave]["estado"] != "terminou":  # contas e região têm a mesma função "alerts_loop"
        chave, n = f"{nome}#{n}", n + 1
    s = _servicos[chave] = {"nome": nome, "tarefa": None, "coro": None, "estado": "ok", "motivo": "", "contar": "", "alvo": None, "desde": 0.0,
                            "marca": None, "andou": 0.0, "quedas": 0, "pesado": None, "religou_peso": -1e12, "segundos": 0.0}
    parte = consumo.parte_do_servico(nome)
    consumo.marcar(parte, chave)
    espera = 5.0
    while True:
        await _esperar_a_thread(chave, s)
        ini, coro = time.monotonic(), fn()
        t = asyncio.create_task(_medida(coro, chave, parte))
        s.update(tarefa=t, coro=coro, alvo=None, pesado=None)
        try:
            if s["contar"]:  # antes eu dizia "religuei" sem saber se ela tinha ficado de pé
                await asyncio.wait({t}, timeout=CONFIRMA_S)
                if not t.done():
                    texto = s["contar"]
                    s.update(contar="", estado="ok", quedas=0)
                    await _avisar(chave, texto)
            await asyncio.wait({t})
        except asyncio.CancelledError:
            t.cancel()
            await asyncio.wait({t}, timeout=SAIR_S)  # deixa ela fechar o que abriu
            raise
        motivo, s["motivo"] = s["motivo"], ""
        exc = None if t.cancelled() else t.exception()
        if not motivo and exc is None and not t.cancelled():
            s["estado"] = "terminou"
            return
        if motivo == "descanso":
            s["estado"] = "descansando"
            texto, s["contar"] = s["contar"], ""
            await _avisar(chave, texto)
            await asyncio.sleep(DESCANSO_S)
            s["estado"] = "ok"
            continue
        s["estado"] = "religando"
        if motivo:
            continue
        espera = 5.0 if time.monotonic() - ini > 300 else espera
        s["quedas"] += 1
        log.error("A tarefa %s caiu%s; religando em %.0f s.", nome, " (cancelada sem ninguém pedir)" if t.cancelled() else "", espera, exc_info=exc)
        s["contar"] = f"Senhor, {nome_de(nome)}: tive uma falha nessa parte e a religuei sozinho. O resto não parou."
        if s["quedas"] == NAO_VOLTOU:
            await _avisar(chave, f"Senhor, {nome_de(nome)}: essa parte falhou e ainda não voltou. Continuo tentando; o resto funciona.")
        await asyncio.sleep(espera)
        espera = min(300.0, espera * 2)


def _pode_avisar(chave: str) -> bool:
    """Um aviso por parte por dia, mesmo que o JARVIS reinicie no meio. Anota antes de entregar: falha na entrega não vira repetição."""
    agora = time.time()
    with _trava:
        try:
            d = safe_io.read_json(_PATH) if _PATH.exists() else {}
        except (OSError, ValueError):
            log.exception("Recuperação: não consegui ler o que já avisei")
            d = {}
        d = {k: v for k, v in (d.items() if isinstance(d, dict) else ()) if isinstance(v, (int, float)) and 0 <= agora - v < AVISA_DE_NOVO_S}
        if chave in d:
            return False
        safe_io.write_json(_PATH, {**d, chave: agora})
        return True


async def _avisar(chave: str, texto: str, reiniciar: bool = False) -> None:
    try:
        if not await asyncio.to_thread(_pode_avisar, chave):
            return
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
def onde_espera(coro: Any, tarefa: Any = None) -> tuple[tuple[Any, ...], list[str], Optional[float]]:
    """(o que a tarefa está esperando, as funções no caminho, o prazo que ela mesma deu). Os mesmos objetos por muito tempo = não andou.

    Com a tarefa em mãos, segue também para dentro das filhas (await de outra tarefa, gather): basta uma andar para o conjunto ter
    andado, e vale o maior prazo. Limite: o asyncio.shield esconde a de dentro; ali, o que mostra vida é a thread dela ou consumo.batida()."""
    o, nomes, prazo = coro, [], None
    while True:
        if inspect.iscoroutine(o):
            nome = o.cr_code.co_name
            nomes.append(nome)
            valor = o.cr_frame.f_locals.get(ESPERAS.get(nome) or "") if o.cr_frame else None
            if isinstance(valor, (int, float)):
                prazo = valor if prazo is None else min(prazo, valor)
        prox = getattr(o, "cr_await", None) or getattr(o, "gi_yieldfrom", None) or getattr(o, "ag_await", None)
        if prox is None:
            break
        o = prox
    espera = getattr(tarefa, "_fut_waiter", None)
    filhas = [f for f in (getattr(espera, "_children", None) or [espera]) if isinstance(f, asyncio.Task) and not f.done()]
    if not filhas or set(ESPERAS) & set(nomes):
        return (o,), nomes, prazo
    alvos, prazos = [], []
    for f in filhas:
        alvo, dela, dura = onde_espera(f.get_coro(), f)
        alvos.extend(alvo)
        nomes.extend(dela)
        prazos.append(dura)
    return tuple(alvos), nomes, None if None in prazos else max(prazos)


def _parada(s: dict[str, Any], chave: str, agora: float) -> str:
    """"" = está bem; "thread" ou "espera" = parada no mesmo ponto além do que devia."""
    from modules import consumo

    alvo, nomes, prazo = onde_espera(s["coro"], s["tarefa"])
    if alvo != s["alvo"]:
        s.update(alvo=alvo, desde=agora, marca=None, andou=agora)
        return ""
    # um trabalho dela numa thread vale como thread mesmo quando ela o espera por outra tarefa: religar abriria outro por cima
    j = consumo.trabalho(chave)
    ha, thread = agora - s["desde"], j is not None or "to_thread" in nomes
    marca = (j and round(j["cpu"], 2), consumo.batidas(chave))
    if marca != s["marca"]:
        s.update(marca=marca, andou=agora)
    if set(ESPERAS) & set(nomes):  # dormir ou esperar um sinal não é travar, enquanto durar o que ela disse que ia durar
        return "" if ha < (SINAL_S if prazo is None else prazo + FOLGA_PRAZO_S) else "thread" if thread else "espera"
    # trabalho comprido (backup, varredura, caixa grande) não é travamento enquanto anda: o processador da thread mexeu ou ele deu notícia
    if not thread:
        return "" if agora - s["andou"] < TRAVOU_S and ha < TRABALHO_LONGO.get(s["nome"], TRABALHO_S)[0] else "espera"
    total, sem_andar = TRABALHO_LONGO.get(s["nome"], TRABALHO_S)
    return "thread" if ha >= total or agora - s["andou"] >= sem_andar else ""


def _pesou(s: dict[str, Any], chave: str, agora: float, passou: float) -> bool:
    from modules import consumo

    total = consumo.segundos_do_servico(chave)
    nucleo, s["segundos"] = (total - s["segundos"]) / max(1.0, passou) * 100, total
    s["pesado"] = (s["pesado"] or agora) if nucleo >= PESO_NUCLEO else None
    if s["pesado"] is None or agora - s["pesado"] < PESO_S:
        return False
    j = consumo.trabalho(chave)  # um trabalho comprido no meio: cortar não o para (é uma thread), só perderia o que ele já fez
    return j is None or time.monotonic() - j["desde"] < CONFERE_S  # o curto pode ser cortado: o vigiar espera a thread acabar antes de religar


async def _esperar_a_thread(chave: str, s: dict[str, Any]) -> None:
    """Cancelar a tarefa não para a thread que ela abriu. Religar antes de ela acabar deixaria duas fazendo o mesmo (dois backups, dois
    e-mails lidos juntos). Se ela não acaba, a parte fica parada e o aviso oferece reiniciar."""
    from modules import consumo

    ini = time.monotonic()
    while consumo.trabalho(chave) is not None:
        if s["estado"] != "parada" and time.monotonic() - ini >= TRAVOU_S:
            s["estado"] = "parada"
            log.error("A tarefa %s saiu, mas o trabalho dela numa thread não termina; não religo por cima.", chave)
            await _avisar(chave, f"Senhor, {nome_de(s['nome'])}: essa parte travou e eu não consigo encerrar só ela. O resto continua funcionando.", True)
        await asyncio.sleep(THREAD_S)
    if s["estado"] == "parada":
        s["estado"] = "ok"


def _religar(s: dict[str, Any], motivo: str, texto: str) -> None:
    s.update(motivo=motivo, contar=texto)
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
        if s["tarefa"] is None or s["tarefa"].done() or s["coro"].cr_running:
            continue
        if s["motivo"]:  # já pedi para sair e ela não saiu
            s["tarefa"].cancel()
            continue
        parada, nome = _parada(s, chave, agora), nome_de(s["nome"])
        if not parada and s["estado"] == "parada":
            s["estado"] = "ok"
            log.info("A tarefa %s voltou a andar sozinha.", chave)
        if parada == "thread":
            if s["estado"] != "parada":
                s["estado"] = "parada"
                log.error("A tarefa %s está presa num trabalho há %.0f min e não dá para encerrar só ela.", chave, (agora - s["desde"]) / 60)
                await _avisar(chave, f"Senhor, {nome}: essa parte travou e eu não consigo encerrar só ela. O resto continua funcionando.", True)
            continue
        if parada:
            log.error("A tarefa %s não andava há %.0f min; religando.", chave, (agora - s["desde"]) / 60)
            _religar(s, "travou", f"Senhor, {nome}: essa parte tinha travado e a religuei sozinho. O resto não parou.")
        elif _pesou(s, chave, agora, passou):
            de_novo = agora - s["religou_peso"] < DE_NOVO_S
            if de_novo and s["nome"] in ESSENCIAIS:  # religar não resolveu, e ela não pode parar: segue trabalhando
                s["pesado"] = None
                continue
            s.update(religou_peso=agora, pesado=None)
            log.warning("A tarefa %s passou de %.0f%% de um núcleo por %d min; %s.", chave, PESO_NUCLEO, PESO_S // 60, "descansa" if de_novo else "religando")
            if de_novo:
                _religar(s, "descanso", f"Senhor, {nome}: essa parte continuou pesando no processador, então a pausei por meia hora.")
            else:
                _religar(s, "peso", f"Senhor, {nome}: essa parte estava pesando no processador e a religuei sozinho.")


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


def _ouvidos_vivos() -> Optional[list[Any]]:
    """Todos os ouvidos desta pasta, e não só o do ouvido.pid (que pode ser velho). None = não deu para ver."""
    import psutil

    from modules import consumo

    try:
        f = consumo.foto()
        donos = consumo.do_jarvis(f)
        vivos = []
        for pid in (p for p, parte in donos.items() if parte == "voz"):
            try:
                vivos.append(psutil.Process(pid))
            except psutil.NoSuchProcess:
                continue
        return vivos
    except Exception:  # noqa: BLE001
        log.exception("Recuperação: não consegui ver se já há um ouvido aberto")
        return None


def _abrir_ouvido() -> None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    subprocess.Popen([str(RAIZ / "backend" / "venv" / "Scripts" / "pythonw.exe"), "voice_listener.py"],  # noqa: S603 - lista fixa
                     cwd=str(RAIZ / "scripts"), creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _ouvido_liberado() -> bool:
    """A espera está ligada e sem pausa AGORA? Pergunta de novo, sem o cache do estado: um jogo pode ter acabado de abrir."""
    from modules import palavra_jarvis, prefs

    return palavra_jarvis.mode() == "palavra" and not palavra_jarvis.pause_check(prefs.get_all())[0]


def _trocar_ouvido() -> Optional[bool]:
    """Encerra os que houver e abre um, como o Iniciar-JARVIS.bat faz. False = não abri: na dúvida, nunca dois ouvidos.
    None = desligou ou pausou neste meio-tempo; não é uma tentativa que falhou."""
    import psutil

    if not _ouvido_liberado():
        return None
    vivos = _ouvidos_vivos()
    if vivos is None:
        return False
    for p in vivos:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            continue
        except psutil.Error:
            log.exception("Recuperação: não consegui encerrar o ouvido antigo")
    if psutil.wait_procs(vivos, timeout=5)[1]:
        log.error("O ouvido antigo não encerrou; não abro outro por cima.")
        return False
    if not _ouvido_liberado():  # encerrar leva segundos. Quando a pausa acabar, ele é aberto como qualquer ouvido parado
        return None
    try:
        _abrir_ouvido()
    except OSError:
        log.exception("Recuperação: não consegui abrir o ouvido")
        return False
    return True


def cuidando_do_ouvido() -> bool:
    """O aviso "não estou ouvindo" espera a tentativa de religar: só sai se ela não resolver."""
    pausa = _ouvido["pausa"]  # na pausa ninguém tenta religar: sem este prazo, uma pausa longa calava o aviso para sempre
    if pausa is not None and time.monotonic() - pausa >= PAUSA_CALA_S:
        return False
    return not _ouvido["desistiu"] and _pode_ligar_ouvido()


async def conferir_ouvido(agora: Optional[float] = None) -> None:
    from modules import microfone, palavra_jarvis

    agora = time.monotonic() if agora is None else agora
    s = microfone.situacao(agora=agora)
    if s["ouvido"]:
        _ouvido.update(visto=True, fora=None, desistiu=False)
        if _ouvido["contar"] and microfone.ultima_noticia() > _ouvido["religou"]:  # deu notícia depois de religado: voltou mesmo
            texto, _ouvido["contar"] = _ouvido["contar"], ""
            await _avisar("ouvido", texto)
    pausado = bool((await palavra_jarvis.state()).get("paused"))
    _ouvido["pausa"] = (_ouvido["pausa"] or agora) if pausado and s["espera_ligada"] and not s["ouvido"] else None
    if not s["espera_ligada"] or pausado:  # desligada ou pausada: o microfone fica como o senhor deixou
        _ouvido.update(fora=None, pesado=None)
        return
    if s["ouvido"]:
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
        await _avisar("ouvido", "Senhor, o ouvido do microfone continua pesando mesmo depois de religado. Se incomodar, desligue a espera e use o botão de falar.")
        return
    if len(_ouvido["religadas"]) >= OUVIDO_POR_HORA:
        if not _ouvido["desistiu"]:
            _ouvido["desistiu"] = True
            log.error("O ouvido parou %d vezes na última hora; não religo mais por enquanto.", OUVIDO_POR_HORA)
        return
    _ouvido["religadas"].append(agora)
    _ouvido.update(fora=None, pesado=None)
    log.warning("Religando o ouvido do microfone (%s).", "pesava demais" if motivo == "peso" else "parou de dar notícia")
    trocou = await asyncio.to_thread(_trocar_ouvido)
    if trocou is None:
        _ouvido["religadas"].remove(agora)
    elif trocou:
        _ouvido.update(religou=agora, contar="Senhor, o ouvido do microfone " + ("estava pesando" if motivo == "peso" else "tinha parado") + " e o religuei sozinho.")


def estado() -> dict[str, list[str]]:
    """Para o autodiagnóstico: {"parada": [...], "religando": [...], "descansando": [...], "ok": [...]}."""
    out: dict[str, list[str]] = {"parada": [], "religando": [], "descansando": [], "ok": []}
    for s in _servicos.values():
        if s["estado"] in out:
            out[s["estado"]].append(nome_de(s["nome"]))
    return out


def _ouvido_novo() -> dict[str, Any]:
    return {"visto": False, "fora": None, "pesado": None, "religadas": [], "desistiu": False, "subiu": time.monotonic(), "religou": 0.0, "contar": "", "pausa": None}


def reset_for_tests() -> None:
    _servicos.clear()
    _relogio["conferiu"] = 0.0
    _ouvido.clear()
    _ouvido.update(_ouvido_novo(), subiu=0.0)


_ouvido.update(_ouvido_novo())
