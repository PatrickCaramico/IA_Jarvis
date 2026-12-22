"""Fala do JARVIS: voz com estados da tela, avisos falados, saudação e volume noturno."""

import logging
import asyncio
from datetime import datetime
from config import settings
from modules import tools, prefs, reminders, focus, alarms
from modules import access, atencao, sentinel
from modules import tts as tts_module
from modules.tts import generate_and_play_speech
from core import runtime, session

log = logging.getLogger("jarvis.speech")


FILLERS = [
    "Senhor, essa informação exige uma análise mais aprofundada. Vou investigar os dados necessários e retorno com uma resposta precisa assim que concluir.",
    "Um instante, senhor, estou verificando as informações na rede.",
    "Estou processando a busca, senhor. Já volto com os resultados completos.",
]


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


async def speak(text: str, release_busy: bool = True, idle_after: bool = True) -> bool:
    """Sintetiza e toca a voz, mantendo o frontend informado sobre cada fase.

    idle_after=False (V4.3, briefing em etapas): não volta a tela para "em espera" entre uma parte e outra.
    V9.5.4: devolve False quando a voz falhou (o briefing segura o cartão em vez de pular para o próximo).
    """
    ok = True
    turn = session.turn_id
    current = asyncio.current_task()
    if release_busy and current is not None:
        _final_speech.add(current)
        current.add_done_callback(_final_speech.discard)
    if prefs.is_silent_mode():
        await runtime.manager.broadcast({"type": "step", "step": "tts", "status": "done"})
        if not canceled(turn):
            if release_busy:
                session.busy = False
            if idle_after:
                await runtime.manager.broadcast({"type": "state", "state": "idle"})
        return True

    await runtime.manager.broadcast({"type": "step", "step": "tts", "status": "active"})

    async def on_start() -> None:
        from core import turn_timing

        turn_timing.voice_started()  # V9.6.1: a primeira fala do turno entra na linha de latência
        await runtime.manager.broadcast({"type": "state", "state": "speaking"})

    from core import voice_route

    device = voice_route.current()
    session.speaking += 1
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
            await runtime.manager.broadcast({"type": "speak_on_device", "client_id": device, "text": text, "say_id": say_id})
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
    except asyncio.CancelledError:
        raise  # cancelado pelo usuário: o /api/cancel já cuidou do estado da tela
    except Exception:  # noqa: BLE001
        ok = False
        log.exception("Falha na síntese de voz")
        await runtime.manager.broadcast({"type": "step", "step": "tts", "status": "error"})
        # V7.4.2: mensagem em português (antes vinha o texto técnico da Microsoft, em inglês)
        await runtime.manager.broadcast({"type": "error", "message": "A voz falhou agora (o serviço de voz não respondeu). O texto ficou na tela; tente de novo em instantes."})
    finally:
        session.speaking = max(0, session.speaking - 1)
        if not canceled(turn):
            if release_busy:
                session.busy = False
            if idle_after:
                await runtime.manager.broadcast({"type": "state", "state": "idle"})
    return ok


async def speak_after(first: asyncio.Task, rest: str) -> None:
    """V9.0 (voz que começa antes): espera o começo já falado e fala o resto. É a fala FINAL do turno: um pedido
    novo pode cortá-la (como a de speak) e, no fim, solta o "ocupado" e volta a tela para "em espera"."""
    turn = session.turn_id
    me = asyncio.current_task()
    if me is not None:
        _final_speech.add(me)
        me.add_done_callback(_final_speech.discard)
    has_rest = bool(rest.strip()) and tts_module.speakable(rest)
    if has_rest and not prefs.is_silent_mode():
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


async def say_quietly(text: str, forcar: bool = False) -> bool:
    """Fala sem mexer em estados da tela (avisos, erros). forcar (V9.6.3): só para o aviso que o senhor marcou como
    "sempre me interrompe" durante a gravação, quando o silêncio é do próprio modo estúdio. Devolve se falou."""
    if prefs.is_silent_mode() and not forcar:
        return False
    try:
        await generate_and_play_speech(text)
        return True
    except Exception:  # noqa: BLE001
        log.exception("Falha ao falar aviso")
        return False


VOZ_FALHOU = "a voz não saiu, então ficou só na tela"


async def dizer_aviso(rid: str, text: str, forcar: bool = False) -> bool:
    """V9.6.3: fala um aviso; se a voz não sair, o registro da central de atenção não diz que falou."""
    falou = await (say_quietly(text, forcar=True) if forcar else say_quietly(text)) is not False
    if not falou:
        await asyncio.to_thread(atencao.corrigir_registro, rid, "tela", VOZ_FALHOU)
    return falou


LOCKED_ALERT = (
    "Senhor, um alarme ou lembrete que o senhor programou acabou de disparar. Libere a central para ver os detalhes."
)


async def announce(text: str, kind: str = "lembrete") -> None:
    """Aviso de timer/lembrete: aparece na tela e é falado.

    Com a central bloqueada (ou no modo visitante), o aviso é genérico: o conteúdo pode ser pessoal.
    O celular pareado (V4.5) recebe o texto completo: ele é do dono e pede a chave de pareamento.
    """
    # V9.6.3: a central de atenção decide. Timer e lembrete são críticos e com hora marcada: passam no foco e à noite,
    # e na gravação aparecem sem voz. Hábito, finanças e alertas da região (kind) esperam o resumo.
    d = await asyncio.to_thread(atencao.receber, kind, text)
    if d["acao"] in {"repetido", "descartar"}:
        return
    if d["acao"] != "resumo" or (d["ctx"] == "fora" and d["regra"] != "resumo"):
        runtime.notify("reminder", "Lembrete do JARVIS", text)
    if d["acao"] == "resumo":
        return
    if access.is_restricted():
        text = LOCKED_ALERT
    await runtime.manager.broadcast({"type": "alert", "text": text})
    if d["acao"] != "falar":
        return
    # V6.7.1: os celulares com a central aberta também falam (o timer pedido na cozinha toca lá)
    await runtime.manager.broadcast({"type": "speak_everywhere", "text": text})
    await dizer_aviso(d["id"], text, d["forcar"])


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


tts_module.volume_provider = night_volume


tools.set_announcer(announce)


reminders.set_announcer(announce)


async def reminder_due(info: dict) -> None:
    """V9.5.6: o aviso "⏰ LEMBRETE" na central (fica até o senhor tocar em OK ou ADIAR) e a faixa atualiza.
    Com a central bloqueada, o aviso não mostra o texto (pode ser pessoal)."""
    private = access.is_restricted()
    from modules import event_log  # V9.6.2: fica no histórico para o "o que eu perdi?"

    await asyncio.to_thread(event_log.add, "reminder", str(info.get("texto") or "lembrete"), str(info.get("hora") or ""))
    await runtime.manager.broadcast({"type": "reminder_due", "id": info.get("id"), "hora": info.get("hora"),
                                     "atrasado": info.get("atrasado", False),
                                     "texto": None if private else info.get("texto")})
    await runtime.manager.broadcast({"type": "reminders_updated"})


reminders.set_due_hook(reminder_due)


# V5.1: alarmes avisam a tela e falam a hora; com a central bloqueada, sem o rótulo
alarms.configure(broadcast=runtime.manager.broadcast, speak=say_quietly, is_restricted=access.is_restricted)

# V5.6: contagens regressivas avisam as telas (widget) quando mudam
from modules import countdowns as _countdowns  # noqa: E402

_countdowns.configure(broadcast=runtime.manager.broadcast)

# V6.0: lista de compras avisa as telas quando muda
from modules import shopping as _shopping  # noqa: E402

_shopping.configure(broadcast=runtime.manager.broadcast)


focus.set_focus_announcer(announce_focus)


focus.set_ws_broadcaster(runtime.manager.broadcast)
# frases fixas tocam do cache de voz, sem esperar nova síntese (otimização 4.2)
tts_module.register_phrases([*FILLERS, LOCKED_ALERT, *sentinel.AWAKE_REPLIES])
# V9.6.2: a resposta ao "Jarvis" sai na hora (cache), sem esperar a síntese
from modules import palavra_jarvis as _palavra  # noqa: E402

tts_module.register_phrases([*_palavra.GREETINGS, _palavra.LOCKED_PERSONAL_REPLY, _palavra.FACE_LOOK_REPLY])


async def filler_loop(stop: asyncio.Event) -> None:
    """Enquanto a IA processa, avisa por voz: 'só um minutinho...' de tempos em tempos."""
    if settings.FILLER_FIRST_DELAY <= 0:
        return
    wait, n = settings.FILLER_FIRST_DELAY, 0
    while True:
        try:
            await asyncio.wait_for(stop.wait(), timeout=wait)
            return
        except asyncio.TimeoutError:
            pass
        # V7.2: se a resposta chegar no meio do aviso, o aviso é cortado (antes a resposta esperava ele terminar)
        filler = asyncio.create_task(say_quietly(FILLERS[n % len(FILLERS)]))
        stopper = asyncio.create_task(stop.wait())
        done, _ = await asyncio.wait({filler, stopper}, return_when=asyncio.FIRST_COMPLETED)
        if stopper in done and not filler.done():
            from modules import tts

            tts.stop_playback()
            await asyncio.gather(filler, return_exceptions=True)
            return
        stopper.cancel()
        if stop.is_set():
            return
        n += 1
        wait = max(settings.FILLER_INTERVAL, 5)
