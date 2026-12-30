"""Fala do JARVIS: voz com estados da tela, avisos falados, saudação e volume noturno."""

import logging
import asyncio
import re
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Iterator
from config import settings
from modules import tools, prefs, reminders, focus, alarms
from modules import access, atencao, diario_saude, festas, modo_gamer, phrases, profiles, rota_ia, sentinel
from modules import tts as tts_module
from modules.tts import generate_and_play_speech
from core import confirm, runtime, session, voice_route

log = logging.getLogger("jarvis.speech")


ESPERA = "Um momento, senhor."  # V9.6.3: uma vez só por pedido (antes repetia, com frases longas)


def canceled(turn: int) -> bool:
    return turn != session.turn_id


def time_greeting() -> str:
    hour = datetime.now().hour
    if 5 <= hour < 12:
        return "Bom dia"
    if 12 <= hour < 18:
        return "Boa tarde"
    return "Boa noite"


# V8.10.0: falas que ENCERRAM um pedido (release_busy=True). Enquanto só uma delas toca, o JARVIS já terminou de
# pensar: um pedido novo corta a fala e é atendido na hora (antes ele respondia "ocupado" e o comando se perdia).
_final_speech: set = set()


def only_speaking() -> bool:
    """O JARVIS está "ocupado" só porque está falando a resposta final (já dá para interromper)?"""
    return any(not t.done() for t in _final_speech)


# V9.6.3 (interromper falando): o que está sendo falado agora, para o "Jarvis" cortar e para "repete a última coisa".
_falando: list[dict] = []
# "marca" diz até onde ela pode ser repetida: "" (qualquer aparelho), "pc" (só aqui), "avulsa" (aviso fora de um pedido: fora daqui só
# sem dado pessoal) ou "nunca" (saúde: nem aqui).
_ultima: dict = {"texto": "", "fim": 0.0, "inicio": 0.0, "marca": ""}
ECO_S = 2.5  # na voz do celular: o microfone do PC ainda pode estar devolvendo o fim da fala
_NOME = re.compile(r"\b(?:jarvis|jarbas)\b", re.I)


@contextmanager
def _dizendo(texto: str, turno: bool, aparelho: bool = False, privada: bool = False) -> Iterator[None]:
    fala = {"texto": texto, "turno": turno, "aparelho": aparelho}
    _falando.append(fala)
    _ultima["inicio"] = time.monotonic()
    confirm.falando(texto)
    try:
        yield
    finally:
        _falando.remove(fala)
        if texto != ESPERA:
            marca = ("nunca" if privada else "pc" if runtime.so_neste_pc()
                     else "" if turno and runtime.em_pedido() else "avulsa")
            _ultima.update(texto=texto, fim=time.monotonic(), aparelho=aparelho, marca=marca)


def ultima_fala() -> str:
    # V9.6.3 (mobile): "repete" pelo celular não conta o que foi dito só no PC, nem o lembrete do remédio que tocou sozinho
    marca, fora = _ultima.get("marca"), voice_route.is_remote()
    fixa = diario_saude.orientacao(_ultima["texto"])
    if fixa and (fora or marca == "nunca"):  # "anotei a dor na lombar" + 192: só a orientação se repete
        return fixa
    if marca == "nunca" or (fora and (marca == "pc" or (marca == "avulsa" and rota_ia.tem_dado_pessoal(_ultima["texto"])))):
        return ""
    return _ultima["texto"]


def ultima_proibida() -> bool:
    """Houve uma última fala, mas quem pediu não pode ouvi-la de novo? (vazio sozinho é "ainda não falei nada")"""
    return bool(_ultima["texto"]) and not ultima_fala()


def ultima_marca() -> str:
    return _ultima.get("marca") or ""


def _eco() -> bool:
    """O "Jarvis" ouvido pode ser a própria voz dele? Só perto do instante em que o nome sai da caixa de som. Na voz que
    toca no celular o PC não sabe em que ponto ela está: aí vale a fala inteira."""
    if tts_module.nome_no_ar() or any(f["aparelho"] and _NOME.search(f["texto"]) for f in _falando):
        return True
    return bool(_ultima.get("aparelho") and _NOME.search(_ultima["texto"])) and time.monotonic() - _ultima["fim"] < ECO_S


async def cortar_por_voz() -> dict:
    """V9.6.3: o senhor disse "Jarvis" no meio da fala: ele se cala na hora e escuta. Não executa nem confirma nada: a
    pergunta cortada no meio volta a ser feita se o "sim" vier depois (core/confirm.py)."""
    if _eco():
        return {"cortou": False, "eco": True}
    from core import briefing_flow

    briefing = briefing_flow.active()  # V9.6.8: entre uma parte e outra não há fala, mas é ele quem está com a palavra
    if not _falando and not briefing:
        return {"cortou": False, "eco": False}
    briefing_flow.marcar_interrupcao("voz")  # pausa e volta depois, em vez de acabar calado
    falas = list(_falando)
    tts_module.cortar_fala()
    for f in falas:
        confirm.marcar_cortada(f["texto"])
    if briefing or any(f["turno"] for f in falas):  # um aviso cortado não cancela o pedido que ele está resolvendo
        session.turn_id += 1
        tts_module.clear_prefetch()
        if session.current_stop is not None:
            session.current_stop.set()
        for task in list(_final_speech):
            if not task.done():
                task.cancel()
        session.busy = False
    if voice_route.playing_on_device:
        voice_route.mark_played(voice_route.playing_on_device)
    await runtime.manager.broadcast({"type": "speech_stop"})
    log.info("Fala cortada pela palavra \"Jarvis\".")
    return {"cortou": True, "eco": False}


async def interrupt() -> None:
    """Corta a fala da resposta anterior para atender um pedido novo (não mexe em timers, lembretes nem avisos)."""
    session.turn_id += 1  # a fala cortada não devolve a tela para "em espera" por cima do pedido novo
    tts_module.stop_playback()
    tts_module.clear_prefetch()
    me = asyncio.current_task()
    for task in list(_final_speech):
        if task is not me and not task.done():
            task.cancel()
    session.busy = False
    await runtime.manager.broadcast({"type": "speech_stop"})
    log.info("Fala interrompida por um pedido novo.")


async def speak(text: str, release_busy: bool = True, idle_after: bool = True, privada: bool = False) -> bool | None:
    """Fala a resposta. V9.6.3: a orientação de emergência sai alta mesmo no silencioso, no sussurro e no Modo Gamer; privada =
    dado de saúde, que "repete" não diz de novo."""
    if not diario_saude.e_socorro(text):
        return await _speak(text, release_busy, idle_after, privada=privada)
    alto = tts_module.falar_alto(True)
    try:
        return await _speak(text, release_busy, idle_after, privada=privada, socorro=True)
    finally:
        tts_module.reset_alto(alto)


async def _speak(text: str, release_busy: bool, idle_after: bool, privada: bool = False, socorro: bool = False) -> bool | None:
    """Sintetiza e toca a voz, mantendo o frontend informado sobre cada fase.

    idle_after=False (V4.3, briefing em etapas): não volta a tela para "em espera" entre uma parte e outra.
    V9.5.4: devolve False quando a voz falhou (o briefing segura o cartão em vez de pular para o próximo). V9.6.5: None = calada
    de propósito (silencioso, Modo Gamer) ou cancelada no meio; True só quando a voz saiu.
    """
    ok = True
    turn = session.turn_id
    current = asyncio.current_task()
    if release_busy and current is not None:
        _final_speech.add(current)
        current.add_done_callback(_final_speech.discard)
    gamer = not socorro and modo_gamer.cala_resposta(turn, bool(voice_route.current()))
    if (prefs.is_silent_mode() and not socorro) or gamer:
        if gamer and release_busy:
            if confirm.pending():  # a pergunta que espera o "sim" não foi ouvida: avisa que existe, sem dizer qual
                if await asyncio.to_thread(modo_gamer.central_na_frente):
                    confirm.marcar_vista(text)
                else:
                    runtime.track(asyncio.to_thread(modo_gamer.notificar, "confirmação pendente", modo_gamer.COMO_OUVIR))
            runtime.track(asyncio.to_thread(modo_gamer.toque))  # V9.6.3: a confirmação mínima, se o senhor escolheu
        await runtime.manager.broadcast({"type": "step", "step": "tts", "status": "done"})
        if not canceled(turn):
            if release_busy:
                session.busy = False
            if idle_after:
                await runtime.manager.broadcast({"type": "state", "state": "idle"})
        return None

    await runtime.manager.broadcast({"type": "step", "step": "tts", "status": "active"})

    async def on_start() -> None:
        from core import turn_timing

        turn_timing.voice_started()  # V9.6.1: a primeira fala do turno entra na linha de latência
        await runtime.manager.broadcast({"type": "state", "state": "speaking"})

    device = voice_route.current()
    if device and (privada or runtime.so_neste_pc()):  # V9.6.3 (mobile): no outro aparelho toca a orientação, sem o dado que veio junto
        text = diario_saude.orientacao(text) or text
    session.speaking += 1
    dizendo = _dizendo(text, turno=True, aparelho=bool(device), privada=privada)
    dizendo.__enter__()
    try:
        if device:
            # V5.7: pedido do celular: a voz toca SÓ nele (ele busca o MP3 em /api/tts); o PC fica quieto.
            # Espera o tempo aproximado da fala para o briefing em etapas manter o ritmo.
            # V6.5.1: espera o aparelho avisar que terminou (com folga para baixar a voz pela rede);
            # aparelho que não avisa (versão antiga) cai no tempo estimado + a folga.
            await on_start()
            say_id = voice_route.new_say_id()
            done = voice_route.expect(say_id)
            voice_route.playing_on_device = say_id
            await runtime.manager.broadcast({"type": "speak_on_device", "client_id": device, "text": text, "say_id": say_id,
                                             "alto": tts_module.alto()})
            try:
                await asyncio.wait_for(done.wait(), timeout=voice_route.estimate_seconds(text) * 1.5 + voice_route.ACK_SLACK_SECONDS)
            except asyncio.TimeoutError:
                log.info("O aparelho não confirmou o fim da fala; seguindo pelo tempo estimado.")
            finally:
                voice_route.forget(say_id)
                if voice_route.playing_on_device == say_id:
                    voice_route.playing_on_device = None
        else:
            await generate_and_play_speech(text, on_playback_start=on_start)
        await runtime.manager.broadcast({"type": "step", "step": "tts", "status": "done"})
        if not canceled(turn) and festas.e_a_abertura(text):  # V9.6.5: "Feliz Natal" só se gasta depois de falado
            try:  # espera gravar: solto em segundo plano, fechar o JARVIS logo depois repetia a saudação
                await asyncio.to_thread(festas.marcar_saudacao, text)
            except Exception:  # noqa: BLE001 - a fala saiu; no pior caso, a saudação se repete
                log.exception("Não anotei a saudação de festa")
    except asyncio.CancelledError:
        raise  # cancelado pelo usuário: o /api/cancel já cuidou do estado da tela
    except Exception:  # noqa: BLE001
        ok = False
        if modo_gamer.ligado():
            confirm.nao_saiu(text)
        log.exception("Falha na síntese de voz")
        await runtime.manager.broadcast({"type": "step", "step": "tts", "status": "error"})
        # V7.4.2: mensagem em português (antes vinha o texto técnico da Microsoft, em inglês)
        await runtime.manager.broadcast({"type": "error", "message": "A voz falhou agora (o serviço de voz não respondeu). O texto ficou na tela; tente de novo em instantes."})
    finally:
        dizendo.__exit__(None, None, None)
        session.speaking = max(0, session.speaking - 1)
        if not canceled(turn):
            if release_busy:
                session.busy = False
            if idle_after:
                await runtime.manager.broadcast({"type": "state", "state": "idle"})
    return None if ok and canceled(turn) else ok


async def speak_after(first: asyncio.Task, rest: str) -> None:
    """V9.0 (voz que começa antes): espera o começo já falado e fala o resto. É a fala FINAL do turno: um pedido
    novo pode cortá-la (como a de speak) e, no fim, solta o "ocupado" e volta a tela para "em espera"."""
    turn = session.turn_id
    me = asyncio.current_task()
    if me is not None:
        _final_speech.add(me)
        me.add_done_callback(_final_speech.discard)
    has_rest = bool(rest.strip()) and tts_module.speakable(rest)
    if has_rest and not prefs.is_silent_mode() and not modo_gamer.cala_resposta(turn, bool(voice_route.current())):
        tts_module.prefetch([rest])  # o resto já vai sendo sintetizado enquanto o começo toca
    try:
        await asyncio.gather(first, return_exceptions=True)
    except asyncio.CancelledError:
        first.cancel()
        raise
    if canceled(turn):
        return
    if has_rest:
        await speak(rest)
        return
    session.busy = False
    await runtime.manager.broadcast({"type": "state", "state": "idle"})


async def say_quietly(text: str, forcar: bool = False, privada: bool = False) -> bool:
    """Fala sem mexer em estados da tela (avisos, erros). forcar (V9.6.3): só para o aviso que o senhor marcou como
    "sempre me interrompe" durante a gravação, quando o silêncio é do próprio modo estúdio. Devolve se falou."""
    if diario_saude.e_socorro(text):
        return await falar_socorro(text, privada)
    if (prefs.is_silent_mode() and not forcar) or modo_gamer.ligado():  # V9.6.3: no Modo Gamer nem o alarme fala
        return False
    try:
        with _dizendo(text, turno=False, privada=privada):
            await generate_and_play_speech(text)
        return True
    except Exception:  # noqa: BLE001
        log.exception("Falha ao falar aviso")
        return False


async def falar_socorro(text: str, privada: bool = False) -> bool:
    """V9.6.3 (Baymax): a orientação de emergência sai mesmo no modo silencioso, no sussurro e no Modo Gamer."""
    if voice_route.current():  # pedida pelo celular: toca nele (antes saía na caixa de som do PC, longe de quem precisa)
        return await speak(text, release_busy=False, privada=privada)
    alto = tts_module.falar_alto(True)
    try:
        with _dizendo(text, turno=False, privada=privada):
            await generate_and_play_speech(text)
        return True
    except Exception:  # noqa: BLE001
        log.exception("Falha ao falar a orientação de emergência")
        return False
    finally:
        tts_module.reset_alto(alto)


VOZ_FALHOU = "a voz não saiu, então ficou só na tela"


async def dizer_aviso(rid: str, text: str, forcar: bool = False) -> bool:
    """V9.6.3: fala um aviso; se a voz não sair, o registro da central de atenção não diz que falou."""
    falou = await (say_quietly(text, forcar=True) if forcar else say_quietly(text)) is not False
    if not falou:
        await asyncio.to_thread(atencao.corrigir_registro, rid, "tela", VOZ_FALHOU)
    return falou


LOCKED_ALERT = (
    "Senhor, um alarme ou lembrete que o senhor programou acabou de disparar."
)


async def falar_alarme(text: str) -> bool:
    """V9.6.3: o alarme acorda: sai no volume normal mesmo com o JARVIS falando baixo, e fala até no modo silencioso
    (o senhor programou a hora; antes só tocava o bipe)."""
    token = tts_module.falar_alto()
    try:
        return await say_quietly(text, forcar=True)
    finally:
        tts_module.reset_alto(token)


async def announce(text: str, kind: str = "lembrete") -> None:
    """Aviso de timer/lembrete: aparece na tela e é falado.

    Com a central bloqueada (ou no modo visitante), o aviso é genérico: o conteúdo pode ser pessoal.
    O celular pareado (V4.5) recebe o texto completo: ele é do dono e pede a chave de pareamento.
    """
    # V9.6.3: a central de atenção decide. Timer e lembrete são críticos e com hora marcada: passam no foco e à noite,
    # e na gravação aparecem sem voz. Hábito, finanças e alertas da região (kind) esperam o resumo.
    de_quem = profiles.origem()  # antes de qualquer espera: o perfil pode trocar no meio
    d = await asyncio.to_thread(atencao.receber, kind, text)
    if d["acao"] in {"repetido", "descartar", "windows"}:
        return
    if (d["acao"] != "resumo" and not d.get("limitado")) or atencao.so_no_celular(kind, d):
        runtime.notify("reminder", "Lembrete do JARVIS", text, perfil=de_quem, categoria=kind)
    if d["acao"] == "resumo":
        return
    if access.is_restricted():
        text = LOCKED_ALERT
    await runtime.manager.broadcast({"type": "alert", "text": text})
    if d["acao"] != "falar":
        return
    # V6.7.1: os celulares com a central aberta também falam (o timer pedido na cozinha toca lá)
    await runtime.manager.broadcast({"type": "speak_everywhere", "text": text, "alto": atencao.fura_sussurro(kind)})
    token = tts_module.falar_alto(atencao.fura_sussurro(kind))
    try:
        await dizer_aviso(d["id"], text, d["forcar"])
    finally:
        tts_module.reset_alto(token)


async def announce_timer(text: str) -> None:
    """V9.6.3: o timer que o senhor ligou toca até na partida; o lembrete agendado vai para o celular."""
    await announce(text, "timer")


async def announce_focus(text: str) -> None:
    """V9.6.3: as falas do próprio Modo Foco (fim da sessão e da pausa)."""
    await announce(text, "foco")


async def announce_everywhere(text: str) -> None:
    """V6.7.1: "avisa em todos os aparelhos que...": tela e voz no PC e nos celulares, e notificação no app."""
    runtime.notify("announce", "Aviso do JARVIS", text)
    await runtime.manager.broadcast({"type": "alert", "text": text})
    await runtime.manager.broadcast({"type": "speak_everywhere", "text": text})
    await say_quietly(text)


async def broadcast_access() -> None:
    await runtime.manager.broadcast({"type": "access_state", **access.snapshot()})


def night_volume() -> str:
    """Modo noturno da Sentinela: voz mais baixa entre 22h e 7h com a central bloqueada."""
    hour = datetime.now().hour
    if not (hour >= 22 or hour < 7) or not access.is_restricted():
        return "+0%"
    p = prefs.get_all()
    return "-35%" if p.get("sentinel_enabled") and p.get("sentinel_night_dim", True) else "+0%"


SUSSURRO = "-50%"


def sussurro_ativo() -> bool:
    """V9.6.3: "fala baixo", ou sozinho no horário de noite da central de atenção ("volta ao normal" vale até de manhã)."""
    p = prefs.get_all()
    modo = p.get("voz_baixa") or "auto"
    if modo != "auto":
        return modo == "sempre"
    if not atencao._noite():  # noqa: SLF001
        return False
    ate = str(p.get("voz_normal_ate") or "")
    return not (ate and atencao._agora_sp().replace(tzinfo=None).isoformat() < ate)  # noqa: SLF001


def fim_da_noite() -> str:
    """A próxima hora em que a noite acaba (ISO, sem fuso)."""
    from modules import triggers

    agora = atencao._agora_sp().replace(tzinfo=None)  # noqa: SLF001
    fim = agora.replace(hour=triggers.QUIET_END, minute=0, second=0, microsecond=0)
    return (fim if agora < fim else fim + timedelta(days=1)).isoformat()


def volumes_da_saudacao() -> tuple[str, ...]:
    """V9.6.8: em que volumes a saudação do desbloqueio pode sair: a faixa muda à noite, e a gravação é outra."""
    return ("+0%", SUSSURRO, "-35%")


def volume_da_fala() -> str:
    if tts_module.alto():
        return "+0%"
    return SUSSURRO if sussurro_ativo() else night_volume()


tts_module.volume_provider = volume_da_fala


tools.set_announcer(announce_timer)


reminders.set_announcer(announce)


async def reminder_due(info: dict) -> None:
    """V9.5.6: o aviso "⏰ LEMBRETE" na central (fica até o senhor tocar em OK ou ADIAR) e a faixa atualiza.
    Com a central bloqueada, o aviso não mostra o texto (pode ser pessoal)."""
    private = access.is_restricted()
    from modules import event_log  # V9.6.2: fica no histórico para o "o que eu perdi?"

    await asyncio.to_thread(event_log.add, "reminder", str(info.get("texto") or "lembrete"), str(info.get("hora") or ""),
                            reminders.identidade(info.get("id"), info["venceu"]) if info.get("venceu") else "")
    await runtime.manager.broadcast({"type": "reminder_due", "id": info.get("id"), "hora": info.get("hora"),
                                     "atrasado": info.get("atrasado", False),
                                     # V9.6.3: o sinal tocava no meio da partida e da gravação
                                     "mudo": await asyncio.to_thread(atencao.contexto) in {"partida", "estudio"},
                                     "texto": None if private else info.get("texto")})
    await runtime.manager.broadcast({"type": "reminders_updated"})


reminders.set_due_hook(reminder_due)


# V5.1: alarmes avisam a tela e falam a hora; com a central bloqueada, sem o rótulo
async def alarme_calado(a: dict) -> bool:
    """V9.6.3: com o Modo Gamer ligado e o senhor no PC, o alarme vira notificação do Windows. Longe do PC, ele toca."""
    if not modo_gamer.ligado() or not await asyncio.to_thread(modo_gamer.no_pc):
        return False
    rotulo = f": {a['rotulo']}" if a.get("rotulo") else ""
    try:
        await asyncio.to_thread(atencao.receber, "timer", f"Alarme das {a['hora']}{rotulo}.")
    except Exception:  # noqa: BLE001
        log.exception("Modo Gamer: o alarme não entrou na central de atenção")
    # antes, só calava se "timers" estivesse na lista de avisos: fora dela, os bipes tocavam em cima da partida.
    # Agora fora da lista ele espera o resumo da saída, como os outros
    return True


alarms.configure(broadcast=runtime.manager.broadcast, speak=falar_alarme, is_restricted=access.is_restricted,
                 calado=alarme_calado)

# V5.6: contagens regressivas avisam as telas (widget) quando mudam
from modules import countdowns as _countdowns  # noqa: E402

_countdowns.configure(broadcast=runtime.manager.broadcast)

# V6.0: lista de compras avisa as telas quando muda
from modules import shopping as _shopping  # noqa: E402

_shopping.configure(broadcast=runtime.manager.broadcast)


focus.set_focus_announcer(announce_focus)


focus.set_ws_broadcaster(runtime.manager.broadcast)
# frases fixas tocam do cache de voz, sem esperar nova síntese (otimização 4.2)
tts_module.register_phrases([*phrases.POOLS["espera"], *phrases.POOLS["unlock_hello"], LOCKED_ALERT, *sentinel.AWAKE_REPLIES])
# V9.6.2: a resposta ao "Jarvis" sai na hora (cache), sem esperar a síntese
from modules import palavra_jarvis as _palavra  # noqa: E402

tts_module.register_phrases([*_palavra.GREETINGS, _palavra.LOCKED_PERSONAL_REPLY, _palavra.FACE_LOOK_REPLY])


async def filler_loop(stop: asyncio.Event) -> None:
    """Pedido demorado: avisa "Um momento, senhor." uma vez só (V9.6.3: antes repetia de 20 em 20 s)."""
    if settings.FILLER_FIRST_DELAY <= 0:
        return
    comecou = time.monotonic()
    try:
        await asyncio.wait_for(stop.wait(), timeout=settings.FILLER_FIRST_DELAY)
        return
    except asyncio.TimeoutError:
        pass
    if _ultima["inicio"] >= comecou or _falando:  # a habilidade já está falando por conta própria (teste do microfone…)
        return
    from core import turn_timing

    turn_timing.avisou_demora()
    # V7.2: se a resposta chegar no meio do aviso, o aviso é cortado (antes a resposta esperava ele terminar)
    filler = asyncio.create_task(say_quietly(await asyncio.to_thread(phrases.frase, "espera")))
    stopper = asyncio.create_task(stop.wait())
    done, _ = await asyncio.wait({filler, stopper}, return_when=asyncio.FIRST_COMPLETED)
    if stopper in done and not filler.done():
        tts_module.stop_playback()
        await asyncio.gather(filler, return_exceptions=True)
        return
    stopper.cancel()
