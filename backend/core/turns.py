"""Motor de conversa: processa cada turno (comandos locais, LLM, busca) e o modo restrito."""

import logging
import asyncio
import re
import time
from datetime import datetime
from fastapi import HTTPException
from modules import (
    face,
    quick_replies,
    tools,
    prefs,
    briefing,
    memory,
    event_log,
    deep_search_quota,
    fan_mode,
    sports_provider,
    water,
    alarms,
)
from modules import access, acoes, diario_saude, lock_log, modo_gamer, phrases, rede, rota_ia, sentinel, so_no_pc
from services.llm_orchestrator import (
    generate_jarvis_response,
    get_quota_cooldown,
    set_quota_cooldown,
    is_quota_error,
    LLMTimeout,
    friendly_error,
    take_skill_cards,
)
from core import briefing_flow, confirm, fala_curta, runtime, session, speech, reactive_cards, turn_queue, turn_timing, voice_route
from core.early_voice import EarlyVoice
from core.skills import executor as skills_executor
from core.skills import router as skills_router
from services import grounding  # V8.12: IA com os pés no chão

log = logging.getLogger("jarvis.turns")

# V7.2: quanto a resposta espera os cartões (clima, notícias…) antes de aparecer; o resto chega depois
CARDS_WAIT_SECONDS = 0.6


MAX_HISTORY = 12  # mensagens lembradas na conversa


JARVIS_LOCK_CMD = re.compile(
    r"^(?:jarvis\s+)?(?:(?:pode\s+)?(?:bloquear|bloqueie|bloqueia|trancar|tranque|tranca)(?:\s+(?:o|a)?\s*(?:jarvis|central|sistema|sessao))?"
    # V6.5.7: "ativa o modo bloqueio", "entra no modo de bloqueio", "liga o modo sentinela"...
    r"|(?:(?:pode\s+)?(?:ativar|ativa|ative|entrar|entra|entre|ligar|liga|ligue|coloca|coloque|colocar|vai|ir|vamos)"
    r"(?:\s+(?:o|a|em|no|na|pro|pra|para|para\s+o))*\s+)?modo\s+(?:de\s+)?(?:sentinela|bloqueio|bloqueado)"
    # "volta pra tela de bloqueio", "tela de bloqueio"
    r"|(?:(?:volta|voltar|volte|vai|ir|vamos)(?:\s+(?:pra|para|a|na|pro))*\s+)?(?:a\s+)?tela\s+de\s+bloqueio)$"
)


async def handle_restricted_turn(message: str) -> dict:
    """Central bloqueada (Sentinela) ou modo visitante: só pedidos públicos são executados.

    Não usa a IA, não grava histórico nem memória. Pedidos protegidos devolvem
    requires_unlock=True para a tela pedir o escaneamento facial (o pedido fica pendente no frontend).
    """
    # V9.5.1: ainda falando a resposta anterior: corta e atende (como com a central aberta). Antes devolvia 409 e o
    # pedido do bloqueio sumia em silêncio ("abre o clima" logo depois de outra resposta não fazia nada).
    # V9.6.2: "sim"/"não" à pergunta "Quer que eu confira seu rosto?" (pedido pessoal feito pela voz no bloqueio)
    from modules import palavra_jarvis

    face_turn = await palavra_jarvis.restricted_reply(message, quick_replies._norm(message))
    if face_turn is not None:
        return face_turn
    if session.busy and speech.only_speaking():
        await speech.interrupt()
    if session.busy or access.em_pedido():  # V9.6.3: o pedido de quem mostrou o rosto termina antes do de outra pessoa
        # ocupado de verdade (escaneando o rosto, outro pedido): espera um pouco antes de desistir
        for _ in range(12):
            await asyncio.sleep(0.25)
            if not session.busy and not access.em_pedido():
                break
    if session.busy or access.em_pedido():
        reply = "Um instante, senhor. Ainda estou terminando o pedido anterior."
        await runtime.manager.broadcast({"type": "sentinel_reply", "text": reply,
                                         "requires_unlock": False, "access": access.effective_state()})
        return {"status": "busy", "response": reply, "cards": [], "source": "sentinel", "public": True,
                "requires_unlock": False, "action": None}
    state = access.effective_state()
    session.busy = True
    try:
        wake_words = prefs.get_all().get("sentinel_wake_words") or None
        ai_name = quick_replies._norm(prefs.get_ai_name() or "")
        if wake_words is not None and ai_name and ai_name not in wake_words:
            wake_words = [*wake_words, ai_name]
        result = await sentinel.classify_and_answer(message, state, wake_words)
        # V9.6.2: pedido pessoal pela voz (palavra "Jarvis"): pergunta se confere o rosto em vez de ligar a câmera
        result = palavra_jarvis.adapt_locked_result(message, result)
    except Exception:  # noqa: BLE001
        session.busy = False
        log.exception("Falha ao responder no modo bloqueado")
        raise HTTPException(status_code=500, detail="Não consegui responder agora.")
    reply = result["reply"]
    event_log.add(
        "command",
        "[bloqueado] pedido " + ("público" if result["public"] else "protegido"),
    )
    await runtime.manager.broadcast(
        {
            "type": "sentinel_reply",
            "text": reply,
            # V9.6.3: nem a pergunta nem um cartão vão para as telas: bloqueada, o que a pessoa disse não aparece
            "requires_unlock": result["requires_unlock"],
            "access": state,
        }
    )
    if result.get("action") == "face_now":  # V9.6.2: "Jarvis, desbloqueia" pela voz: escaneia já
        async def scan_now() -> None:
            await speech.speak(reply)
            await palavra_jarvis.check_face_and_resume(None)

        runtime.track(scan_now())
    else:
        runtime.track(speech.speak(reply))
    return {
        "status": "ok",
        "response": reply,
        "cards": [],
        "source": "sentinel",
        "access": state,
        "public": result["public"],
        "requires_unlock": result["requires_unlock"],
        "action": result.get("action"),
    }


async def handle_turn(message: str, routine: bool, force_deep: bool = False) -> dict:
    from modules import consumo

    consumo.marcar("ia")  # V9.6.3: o que este pedido gastar entra em "pedidos e IA"
    parada = session.current_stop
    timing = turn_timing.start(session.turn_id)  # V9.6.1: latência por etapa, uma linha por turno no log
    try:
        result = await _handle_turn(message, routine, force_deep)
    finally:
        if session.current_stop is not None and session.current_stop is not parada:
            session.current_stop.set()  # V9.6.3: acabou (por qualquer caminho): o "um momento" não sai depois
        turn_timing.finish()
        turn_timing.reset(timing)
    # V8.11.1: pedido cancelado no meio devolve a tela para "em espera". Antes, se o cancelar chegava logo no
    # começo do turno, o "processando" do turno saía DEPOIS do "em espera" do /api/cancel e a central ficava
    # presa em PROCESSANDO/OCUPADO. Só quando nenhum pedido novo começou nesse meio tempo (session.busy).
    if isinstance(result, dict) and result.get("status") == "canceled" and not session.busy:
        await runtime.manager.broadcast({"type": "state", "state": "idle"})
    return result


async def _handle_turn(message: str, routine: bool, force_deep: bool = False) -> dict:
    message = message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="Mensagem vazia.")
    runtime.comecar_turno()  # V9.6.3 (mobile)
    # V5.1: alarme tocando: "parar" / "soneca" valem até com a central bloqueada
    if alarms.is_ringing():
        alarm_reply = await alarms.handle_ringing_voice(quick_replies._norm(message))
        if alarm_reply:
            await runtime.manager.broadcast({"type": "response", "text": alarm_reply, "cards": [], "local": True})
            runtime.track(speech.speak(alarm_reply))
            return {"status": "ok", "response": alarm_reply, "cards": [], "source": "alarm"}
    if access.is_restricted():
        return await handle_restricted_turn(message)
    # V9.6.3 (Baymax): dor no peito, falta de ar... A orientação sai na hora, sem fila, sem IA e sem guardar a frase
    socorro = diario_saude.emergencia(message)
    if socorro:
        em_briefing = briefing_flow.active()
        await briefing_flow.socorro()
        if not em_briefing and session.busy and speech.only_speaking():
            await speech.interrupt()
        await runtime.manager.broadcast({"type": "response", "text": socorro, "cards": [], "local": True})
        runtime.track(speech.falar_socorro(socorro))
        return {"status": "ok", "response": socorro, "cards": [], "source": "emergencia"}
    em_voz = False
    if modo_gamer.ligado():  # V9.6.3: calado, a não ser que o senhor peça "... em voz alta"
        message, em_voz = modo_gamer.separar_voz(message)
    event_log.add("command", await asyncio.to_thread(diario_saude.para_registro, message))
    # V8.10.0: ainda falando a resposta anterior: corta e atende. V9.0: só se ninguém está na fila (quem chegou
    # antes ouve a resposta e é atendido primeiro).
    if session.busy and briefing_flow.active():
        await briefing_flow.chegou_pedido(routine)  # V9.6.8: atende na hora; o briefing volta sozinho depois da resposta
    elif session.busy and not turn_queue.waiting() and speech.only_speaking():
        await speech.interrupt()
    if session.busy or turn_queue.waiting():
        # V9.0: antes era erro 409 na hora e o pedido se perdia; agora espera a vez numa fila curta
        outcome = await turn_queue.wait_turn(message)
        if outcome == "canceled":
            return {"status": "canceled"}
        if outcome != "ok":
            raise HTTPException(status_code=409, detail="O JARVIS já está ocupado com outra solicitação.")
    session.busy = True
    session.doing = ""
    turn = session.turn_id
    if em_voz:
        modo_gamer.pedir_voz(turn)
    name = face.get_name()
    pendencia = confirm.pending()
    detalhar = False  # V9.6.3: pediu detalhe: a voz fala a resposta inteira
    # V9.6.3: "Um momento, senhor." (uma vez) também quando quem demora é uma habilidade, não só a IA
    stop = asyncio.Event()
    session.current_stop = stop
    runtime.track(speech.filler_loop(stop))

    def so_pc() -> dict:
        return {"so_pc": True} if runtime.so_neste_pc() else {}

    def marca() -> dict:  # V9.6.3 (mobile): a troca fica guardada, mas marcada: não volta num pedido de outro aparelho
        # "em" e "detalhada" dizem ao "mais detalhes" o que ainda vale aprofundar (session.ultima_curta)
        return {"em": time.time(), **({"detalhada": True} if detalhar else {}), **so_pc()}

    async def finish_local(reply: str, extra_cards: list | None = None, speak: bool = True, guardar: str = "",
                           privado: bool = False) -> dict:
        """Resposta pronta (sem IA): mostra, guarda no histórico e fala.

        V9.6.2: speak=False quando quem respondeu (uma Skill com `spoken`) já está falando por conta própria.
        """

        stop.set()
        if not privado:  # V9.6.5: "Feito, senhor." não sai igual toda vez; aqui, a voz e o texto recebem a mesma frase
            reply = await asyncio.to_thread(phrases.variar, reply)
        confirm.registrar(reply, pendencia)  # V9.6.3: a pergunta feita por uma função antiga também fica registrada

        def merge(found: list) -> list:
            if not extra_cards:
                return list(found)
            # O cartão explícito da ação (ex.: água com open_panel) substitui o detectado automaticamente
            extra_types = {c.get("type") for c in extra_cards}
            return [c for c in found if c.get("type") not in extra_types] + list(extra_cards)

        # V8.12.4: a resposta local não espera mais os cartões da internet. Antes, uma frase com "tempo" ou
        # "notícia" buscava o clima/as manchetes ANTES de aparecer no chat. Agora espera no máximo
        # CARDS_WAIT_SECONDS (como a resposta da IA) e o resto chega depois, em "response_cards".
        if privado:  # V9.6.3: dado de saúde: responde, mas a troca não entra na conversa, na busca nem no contexto da IA
            if not voice_route.is_remote():
                runtime.marcar_so_neste_pc()
            await runtime.manager.broadcast({"type": "reset"})
            await runtime.manager.broadcast({"type": "response", "text": reply, "cards": merge([]), "local": True,
                                             "so_pc": not voice_route.is_remote()})
            if speak:
                runtime.track(speech.speak(reply, privada=True))
            return {"status": "ok", "response": reply, "cards": merge([]), "source": "local"}
        cards_task = asyncio.create_task(reactive_cards.detect_reactive_cards(message, reply))
        try:
            cards = merge(await asyncio.wait_for(asyncio.shield(cards_task), timeout=CARDS_WAIT_SECONDS))
        except asyncio.TimeoutError:
            cards = merge([])

            async def late_local_cards() -> None:
                try:
                    found = await cards_task
                except Exception:  # noqa: BLE001
                    log.debug("Cartões da resposta local falharam", exc_info=True)
                    return
                if found and not speech.canceled(turn):
                    await runtime.manager.broadcast({"type": "response_cards", "text": reply, "cards": merge(found)})

            runtime.track(late_local_cards())
        except Exception:  # noqa: BLE001
            log.debug("Cartões da resposta local falharam", exc_info=True)
            cards = merge([])
        session.history.extend(
            [
                {"role": "user", "content": message, **marca()},
                {"role": "assistant", "content": guardar or reply, **marca()},
            ]
        )
        memory.add_conversation(message, guardar or reply, **so_pc())
        del session.history[:-MAX_HISTORY]
        await runtime.manager.broadcast({"type": "reset"})
        await runtime.manager.broadcast({"type": "response", "text": reply, "cards": cards, "local": True})
        if speak:
            runtime.track(speech.speak(reply))
        return {"status": "ok", "response": reply, "cards": cards, "source": "local"}

    # V9.6.3: "usa o modo caprichado nisso" / "responde rápido": muda só a rota da IA; o resto do turno é o mesmo
    rota_ia.comecar_turno()
    message, resposta_rota = rota_ia.pedido_forcado(message)
    if resposta_rota:
        return await finish_local(resposta_rota)

    # V9.6.3 (Baymax): o "sim"/"não" a uma pergunta do diário de saúde vem antes de tudo e não entra na conversa
    fora_do_pc = voice_route.is_remote()  # V9.6.3 (mobile): o diário não abre nem anota de outro aparelho
    if ((confirm.pending() or {}).get("data") or {}).get("saude"):
        if fora_do_pc and quick_replies._norm(message) in confirm.YES | confirm.NO:
            return await finish_local(so_no_pc.SAUDE_FORA, privado=True)  # a pergunta continua valendo no PC
        saude_reply = await confirm.answer(quick_replies._norm(message))
        if saude_reply:
            return await finish_local(saude_reply, privado=True)

    # V6.7: bem-estar. A resposta de segurança (crise) vem antes de tudo; depois respiração, aterramento e humor.
    from modules import wellbeing

    wb_reply = await wellbeing.handle_voice(message)
    if wb_reply:
        return await finish_local(wb_reply, privado=diario_saude.privada(message))
    # V9.6.3 (Baymax): relato de dor e resposta do check-in vão direto para a skill. Seguindo a ordem comum, "estou bem"
    # caía nas respostas rápidas e a frase ficava na conversa, que vai para a IA e para a busca.
    # um "sim" ou "não" com outra pergunta no ar é daquela pergunta, não do check-in
    de_outra = confirm.pending() and quick_replies._norm(message) in confirm.YES | confirm.NO
    if not de_outra and await asyncio.to_thread(diario_saude.privada, message):
        if fora_do_pc:
            return await finish_local(so_no_pc.SAUDE_FORA, privado=True)
        saude_result = await skills_router.try_fast_path(message, name)
        fala = saude_result.speech if saude_result else "O diário de saúde está desligado nas Habilidades, senhor. Não anotei nada."
        return await finish_local(fala, privado=True)

    # V6.7.1: "avisa em todos os aparelhos que..."
    from modules import announce

    ann_reply = await announce.handle_voice(message)
    if ann_reply:
        return await finish_local(ann_reply)

    # V6.8: sub-agentes (rotas no Google Maps, pesquisa no YouTube), abrindo no aparelho que pediu
    from modules import agents

    agent_reply = await agents.handle(message)
    if agent_reply:
        return await finish_local(agent_reply)

    # V6.5.11: resposta a "Em qual navegador, senhor?"
    from modules import browser_choice

    if browser_choice.pending():
        picked, remember = browser_choice.parse(message)
        if picked:
            reply = await asyncio.to_thread(browser_choice.choose, picked, remember)
            await runtime.manager.broadcast({"type": "browser_choice_done"})
            return await finish_local(reply)
        browser_choice.clear()  # falou de outra coisa: esquece o pedido e segue
        await runtime.manager.broadcast({"type": "browser_choice_done"})

    # 4.2: resposta a uma ação pendente (sugestão da rotina, organizar pasta)
    if confirm.pending():
        confirm_reply = await confirm.answer(quick_replies._norm(message))
        if confirm_reply:
            return await finish_local(confirm_reply)

    # Resposta a confirmação pendente de pesquisa profunda
    norm_clean = re.sub(r"[^\w\s]", "", message.lower()).strip()
    if session.pending_deep_search_query:
        if norm_clean in {
            "sim",
            "pode liberar",
            "libere",
            "pode usar",
            "confirmo",
            "positivo",
            "claro",
            "com certeza",
            "pode",
            "autorizo",
        }:
            target_query = session.pending_deep_search_query
            session.pending_deep_search_query = None
            can_run, reason = deep_search_quota.can_consume()
            if not can_run:
                return await finish_local(reason)
            deep_search_quota.consume()
            force_deep = True
            message = f"pesquisa profunda sobre {target_query}"
        elif norm_clean in {
            "nao",
            "não",
            "cancela",
            "cancelar",
            "deixa",
            "deixa pra la",
            "negativo",
            "recuso",
        }:
            session.pending_deep_search_query = None
            return await finish_local("Pesquisa profunda cancelada, senhor.")

    # Comandos de sistema: modo silencioso, repita e mais detalhes
    norm_cmd = quick_replies._norm(message)

    # Modo Sentinela: "Jarvis, bloquear" volta para a tela de bloqueio (não confundir com
    # "bloquear a tela", que bloqueia o Windows em system_control).
    if JARVIS_LOCK_CMD.fullmatch(norm_cmd) and access.enforcement_active():
        access.lock("voice")
        lock_log.add("voice", "lock")
        await speech.broadcast_access()
        if "sentinela" in norm_cmd:
            return await finish_local("Bloqueando, senhor. Modo sentinela ativo.")
        return await finish_local("Bloqueando a central, senhor. Até logo.")
    if norm_cmd in {
        "modo silencioso",
        "ativar modo silencioso",
        "ative o modo silencioso",
        "silencio",
        "entrar em modo silencioso",
    }:
        prefs.set_silent_mode(True)
        return await finish_local("Modo silencioso ativado, senhor. As respostas por voz estão silenciadas.")
    if norm_cmd in {
        "desativar modo silencioso",
        "desative o modo silencioso",
        "sair do modo silencioso",
        "desativar silencio",
        "modo normal",
    }:
        prefs.set_silent_mode(False)
        return await finish_local("Modo silencioso desativado, senhor. Respostas em áudio reativadas.")

    if norm_cmd in {
        "modo torcedor",
        "ativar modo torcedor",
        "ative o modo torcedor",
        "ligar modo torcedor",
        "modo palmeiras",
    }:
        prefs.update({"fan_mode_enabled": True})
        team_id = prefs.get_all().get("fan_team", "palmeiras")
        fan_news_items = await asyncio.to_thread(fan_mode.fetch_fan_news, team_id, 5)
        await asyncio.to_thread(sports_provider.refresh, team_id)
        match_info = sports_provider.get_current_or_next_match(team_id)
        sports_provider.record_manual_activation(True, team_id, match_info)

        extra_cards = []
        if fan_news_items:
            extra_cards.append(
                {
                    "type": "fan_news",
                    "data": {
                        "team": fan_mode.get_team_info(team_id),
                        "items": fan_news_items,
                    },
                }
            )
        if match_info:
            extra_cards.append(
                {
                    "type": "fan_score",
                    "data": {
                        "team": fan_mode.get_team_info(team_id),
                        "match": match_info,
                    },
                }
            )

        # Monta a narração falada das 3 primeiras notícias
        news_titles = [it.get("title", "").strip() for it in fan_news_items[:3] if it.get("title")]
        news_speech = ""
        if news_titles:
            ordinals = ["Primeira", "Segunda", "Terceira"]
            parts = [f"{ordinals[i]}: {t}" for i, t in enumerate(news_titles)]
            news_speech = " As três primeiras notícias do Verdão são: " + ". ".join(parts) + "."

        if match_info and match_info.get("is_match_day"):
            hora_str = ""
            if match_info.get("time_known", True):
                try:
                    hora_str = " às " + datetime.fromisoformat(match_info.get("date", "")).strftime("%H:%M")
                except Exception:
                    hora_str = ""
            reply = f"Avante Palestra! Hoje tem jogo do Palmeiras contra o {match_info.get('opponent')}{hora_str}!{news_speech} Bora Palmeiras!"
        else:
            reply = f"Modo torcedor ativado, senhor.{news_speech} Bora Palmeiras!"

        await runtime.manager.broadcast(
            {
                "type": "prefs_updated",
                "fan_mode_enabled": True,
                "fan_team": team_id,
                "is_match_day": match_info.get("is_match_day", False) if match_info else False,
            }
        )
        return await finish_local(reply, extra_cards=extra_cards)

    if norm_cmd in {
        "desativar modo torcedor",
        "desative o modo torcedor",
        "sair do modo torcedor",
        "desligar modo torcedor",
    }:
        prefs.update({"fan_mode_enabled": False})
        sports_provider.record_manual_activation(False, prefs.get_all().get("fan_team", "palmeiras"))
        await runtime.manager.broadcast({"type": "prefs_updated", "fan_mode_enabled": False})
        return await finish_local("Modo torcedor desativado, senhor. Retornando ao layout padrão.")

    if any(
        q in norm_cmd
        for q in (
            "noticias do palmeiras",
            "noticia do palmeiras",
            "noticias do verdao",
            "noticias do verdão",
            "ultimas do palmeiras",
            "ultimas noticias do palmeiras",
            "radar do palmeiras",
            "noticias do time",
            "novidades do palmeiras",
            "verdao noticias",
            "verdão noticias",
            "noticias palmeiras",
        )
    ):
        team_id = prefs.get_all().get("fan_team", "palmeiras")
        fan_news_items = await asyncio.to_thread(fan_mode.fetch_fan_news, team_id, 5)
        extra_cards = [
            {
                "type": "fan_news",
                "data": {
                    "team": fan_mode.get_team_info(team_id),
                    "items": fan_news_items,
                },
            }
        ]
        news_titles = [it.get("title", "").strip() for it in fan_news_items[:3] if it.get("title")]
        if news_titles:
            ordinals = ["Primeira", "Segunda", "Terceira"]
            parts = [f"{ordinals[i]}: {t}" for i, t in enumerate(news_titles)]
            speech_body = ". ".join(parts)
            reply = f"Aqui estão as notícias recentes do Palmeiras no GE, senhor: {speech_body}. Bora Palmeiras!"
        else:
            reply = "Aqui estão as notícias recentes do Palmeiras no GE, senhor. Bora Palmeiras!"
        return await finish_local(reply, extra_cards=extra_cards)

    if any(
        q in norm_cmd
        for q in (
            "agendar jogo",
            "lembrar do jogo",
            "lembrete do jogo",
            "agendar jogo do palmeiras",
            "lembrar jogo do palmeiras",
            "calendario de jogos",
            "agenda de jogos",
            "proximos jogos do palmeiras",
            "proximos jogos",
        )
    ):
        team_id = prefs.get_all().get("fan_team", "palmeiras")
        await asyncio.to_thread(sports_provider.refresh, team_id)
        sched = sports_provider.get_schedule(team_id)
        rem_res = sports_provider.create_match_reminder(None)
        extra_cards = [
            {
                "type": "fan_score",
                "data": {
                    "team": fan_mode.get_team_info(team_id),
                    "match": sports_provider.get_current_or_next_match(team_id),
                    "schedule": sched,
                },
            }
        ]
        if rem_res.get("status") != "ok":
            reply = rem_res.get("message", "Ainda não tenho a agenda dos próximos jogos, senhor.")
        else:
            m = rem_res["match"]
            reply = (
                f"Lembrete agendado para {m['opponent']}, {m.get('competition', '')}, em {m.get('date_human', '')}. "
                "Também deixei o link do Google Agenda no card. Bora Palmeiras!"
            )
        return await finish_local(reply, extra_cards=extra_cards)

    # V8.10.0 (ideia 13): "meu note está lento": varredura com cartão (as correções só pelos botões, com confirmação)
    from modules import pc_scan
    if pc_scan.is_slow_request(message):
        await runtime.manager.broadcast({"type": "response", "text": "Rodando uma varredura no PC, senhor…", "cards": [], "local": True})
        result = await asyncio.to_thread(pc_scan.scan)
        return await finish_local(result["speech"], extra_cards=[{"type": "pc_scan", "data": result, "open_panel": True}])

    # Comandos de Hidratação / Água (Fase W)
    water_cmd = water.parse_water_command(message)
    if water_cmd:
        action, value = water_cmd
        if action == "streak":  # V6.8: ofensiva da água
            st = water.get_status()
            reply = water.streak_sentence(water.streak(), st)
            return await finish_local(reply, extra_cards=[{"type": "water", "data": st, "open_panel": True}])
        if action == "query":
            st = water.get_status()
            reply = water.status_sentence(st)
            return await finish_local(reply, extra_cards=[{"type": "water", "data": st, "open_panel": True}])
        if action == "add":
            st = water.add_intake(value)
            reply = f"Registrado: +{value} ml de água! " + water.status_sentence(st)
            if st["goal_reached"] and st["total_ml"] - value < st["goal_ml"]:
                reply += " Meta de água do dia batida, senhor. Bom trabalho."
                if st.get("streak", 0) > 1:
                    reply += f" Ofensiva de {st['streak']} dias!"
            await runtime.manager.broadcast({"type": "water_updated", "data": st, "added_ml": value})
            return await finish_local(reply, extra_cards=[{"type": "water", "data": st, "open_panel": True}])
        if action == "set_goal":
            st = water.set_goal(value)
            await runtime.manager.broadcast({"type": "water_updated", "data": st})
            return await finish_local(
                f"Meta diária de hidratação atualizada para {value} ml.",
                extra_cards=[{"type": "water", "data": st}],
            )

    if norm_cmd in {
        "mais detalhes",
        "detalha",  # V9.6.3
        "detalhe",
        "pode detalhar",
        "detalha isso",
        "explica melhor",
        "me explica melhor",
        "quero detalhes",
        "detalhe mais",
        "me de mais detalhes",
        "explique melhor",
        "explique mais",
        "quero mais detalhes",
        "aprofundar",
    }:
        last_assistant_turn = session.ultima_curta()
        if last_assistant_turn:
            detalhar = True
            message = (
                f"Por favor, detalhe com mais profundidade e explique melhor o seguinte ponto: {last_assistant_turn}"
            )
        else:
            return await finish_local("Sobre qual assunto deseja mais detalhes, senhor?")

    # V4.3: "bom dia" (ou a rotina do botão) dispara o briefing em etapas, um card por assunto;
    # "boa noite" dispara o fechamento do dia no mesmo formato.
    # Vem antes das respostas instantâneas; frases longas ("bom dia, abre o spotify") seguem o fluxo normal.
    mode = briefing.routine_mode() if routine else (briefing.request_mode(norm_cmd) if len(norm_cmd.split()) <= 6 else None)
    if mode and not force_deep and not mode.startswith("topic:") and await asyncio.to_thread(diario_saude.com_visita):
        # V9.6.5: pedido com o rosto no Modo Família: a sala ouve. Vale para o "bom dia", que não pede nada privado. Decisão: quem
        # mostrou o rosto e pergunta da agenda ("o que eu tenho amanhã?", curto ou longo) recebe a resposta; é para isso que ele o mostrou
        return await finish_local(await briefing.para_visita(mode))
    if mode and not force_deep:
        await runtime.manager.broadcast({"type": "reset"})
        await runtime.manager.broadcast({"type": "state", "state": "processing"})
        try:
            return await briefing_flow.start(message, turn, MAX_HISTORY, mode)
        except Exception:  # noqa: BLE001
            log.exception("Falha ao montar o briefing em etapas")
            if mode.startswith("topic:"):
                return await finish_local("Não consegui montar essa tela agora, senhor.")
            return await finish_local(await briefing.text_for(mode)())

    # 1) Respostas instantâneas (cumprimentos, "quem te criou?", hora...)
    quick = quick_replies.match(message, name)
    if quick and not force_deep:
        return await finish_local(quick)

    await runtime.manager.broadcast({"type": "reset"})
    await runtime.manager.broadcast({"type": "state", "state": "processing"})

    # Verificação de solicitação explícita de pesquisa profunda
    is_deep_req, deep_q = tools.extract_deep_search_request(message)
    if is_deep_req and not force_deep:
        target_theme = deep_q or session.last_search_query
        if not target_theme:
            return await finish_local("Sobre qual tema deseja realizar a pesquisa profunda, senhor?")
        all_prefs = prefs.get_all()
        if not all_prefs.get("deep_search_allowed", False):
            session.pending_deep_search_query = target_theme
            return await finish_local("A pesquisa profunda está desligada, senhor. Quer liberar só desta vez?")
        can_run, reason = deep_search_quota.can_consume()
        if not can_run:
            return await finish_local(reason)
        deep_search_quota.consume()
        force_deep = True
        message = f"pesquisa profunda sobre {target_theme}"

    web_search = False  # modo automático: a IA pesquisa no Google antes de responder
    # 3) Funções locais (só executa se não for force_deep)
    if not force_deep:
        # V8.11: Skills plug-and-play (backend/skills/): gatilho reconhecido = resposta na hora, sem IA
        skill_result = await skills_router.try_fast_path(message, name)
        turn_timing.mark("skill")
        if skill_result is not None:
            turn_timing.mark("skill_ok")
            if speech.canceled(turn):
                return {"status": "canceled"}
            return await finish_local(skill_result.speech or "Pronto, senhor.", extra_cards=skill_result.cards or None,
                                      speak=not skill_result.spoken, guardar=skill_result.guardar, privado=skill_result.privado)
        try:
            await runtime.doing("cuidando do pedido")
            antes_legado = await asyncio.to_thread(acoes.foto)  # V9.6.3: histórico de ações (e o desfazer)
            marca_legado = acoes.vigiar_registro()
            timers_antes = set(tools._timers)  # noqa: SLF001
            tool_reply = await tools.run(message, name)
            turn_timing.mark("legado")
        except Exception as exc:  # noqa: BLE001
            session.busy = False
            log.exception("Falha ao executar ferramenta local")
            await _registrar_legado(message, "", antes_legado, falhou=True)
            event_log.add(
                "error",
                "Falha ao executar ação local",
                f"Comando: {message}\nDetalhes: {exc}",
            )
            await runtime.manager.broadcast({"type": "error", "message": str(exc)})
            await runtime.manager.broadcast({"type": "state", "state": "idle"})
            runtime.track(
                speech.say_quietly("Senhor, encontrei um problema ao executar essa ação. O erro foi registrado.")
            )
            raise HTTPException(status_code=500, detail="Não foi possível executar essa ação.") from exc
        if speech.canceled(turn):
            return {"status": "canceled"}
        if tool_reply and browser_choice.take_new():
            # V6.5.11: o pedido ia abrir um site: antes, pergunta em qual navegador (a lista aparece na tela)
            await runtime.manager.broadcast({"type": "browser_choice", "browsers": browser_choice.installed()})
            return await finish_local(browser_choice.question())
        if tool_reply:
            if not marca_legado["feito"]:  # a rotina já registrou os próprios passos
                await _registrar_legado(message, tool_reply, antes_legado)
            # V9.4: o modo gravar guarda a frase. V9.6.3: com o que ela fez, para a correção desfazer exatamente isso
            skills_executor.notify({"kind": "phrase", "message": message, "acao": marca_legado.get("id"),
                                    "timers": sorted(set(tools._timers) - timers_antes)})  # noqa: SLF001
            if "Não consegui ler os resultados, senhor. Quer que eu use a pesquisa profunda?" in tool_reply:
                session.pending_deep_search_query = tools.extract_search_query(message) or message
            return await finish_local(tool_reply)

        current_search_mode = prefs.get_search_mode()

        # 4a) Modo automático (como a Alexa): pergunta factual vai para a IA com busca no Google,
        # sem abrir o navegador, sem perguntar e sem gastar a cota da pesquisa profunda.
        # V8.12: também o que depende de fato atual (notícias, preços, cargos, "hoje", "último"): antes só um
        # punhado de frases fixas pesquisava e o resto a IA respondia de memória, às vezes inventando.
        if current_search_mode == "auto" and (tools.is_factual_query(message) or grounding.needs_fresh_facts(message)):
            web_search = True
            session.last_search_query = re.sub(
                r"^(?:jarvis[\s,]+)?(?:por favor[\s,]+)?", "", message, flags=re.I
            ).strip(" .!?") or message

        # 4) Pergunta factual direcionada ao navegador por padrão (sem gastar cota de API)
        if current_search_mode == "browser" and tools.is_factual_query(message):
            clean_q = re.sub(r"^(?:jarvis[\s,]+)?(?:por favor[\s,]+)?", "", message, flags=re.I).strip(" .!?")
            if clean_q:
                session.last_search_query = clean_q
                browser_reply = await tools.execute_browser_search(clean_q)
                if "Não consegui ler os resultados, senhor. Quer que eu use a pesquisa profunda?" in browser_reply:
                    session.pending_deep_search_query = clean_q
                return await finish_local(browser_reply)

        # 2.1) Pergunta de modo de busca se o modo for "ask" e a mensagem for pesquisa explícita ou factual
        search_query = tools.extract_search_query(message)
        if not search_query and tools.is_factual_query(message):
            search_query = re.sub(r"^(?:jarvis[\s,]+)?(?:por favor[\s,]+)?", "", message, flags=re.I).strip(" .!?")

        if search_query and current_search_mode == "ask":  # no "auto" a pesquisa segue direto para a IA
            prompt_reply = "Como prefere realizar esta pesquisa, senhor? Pela API do Gemini ou no navegador local?"
            prompt_cards = [
                {
                    "type": "search_mode_prompt",
                    "data": {
                        "query": search_query,
                        "message": message,
                        "default_mode": prefs.get_default_search_mode(),
                        "timeout_seconds": 10,
                    },
                }
            ]
            session.history.extend(
                [
                    {"role": "user", "content": message},
                    {"role": "assistant", "content": prompt_reply},
                ]
            )
            memory.add_conversation(message, prompt_reply)
            del session.history[:-MAX_HISTORY]
            await runtime.manager.broadcast({"type": "reset"})
            await runtime.manager.broadcast({"type": "response", "text": prompt_reply, "cards": prompt_cards})
            runtime.track(speech.speak(prompt_reply))
            return {
                "status": "ok",
                "response": prompt_reply,
                "cards": prompt_cards,
                "action": "ask_search_mode",
            }

    # 3) IA
    async def on_step(step: str, status: str) -> None:
        await runtime.manager.broadcast({"type": "step", "step": step, "status": status})

    # Verifica se a IA está em período de cooldown (erro 429) antes de chamar a API
    in_cooldown, remaining = get_quota_cooldown()
    if in_cooldown and rota_ia.decidir(message, session.conversa()).rota == "rapida":  # V9.6.3: a pausa é da IA gratuita
        session.busy = False
        cooldown_msg = (
            f"Senhor, a API da inteligência artificial ainda está em resfriamento temporário. "
            f"Restam cerca de {remaining} segundos. Os comandos locais continuam funcionando normalmente."
        )
        return await finish_local(cooldown_msg)

    if await asyncio.to_thread(rede.sem_internet):  # V9.6.3: diz o motivo já, sem esperar cada IA falhar
        return await finish_local(rede.RECUSA)
    early = EarlyVoice()
    # V9.1.2: a central diz com o que está demorando
    await runtime.doing("fazendo a pesquisa profunda" if force_deep else
                        "pesquisando na internet com a IA" if web_search else "pensando com a inteligência artificial")
    started_ai = time.monotonic()

    try:
        def on_stream(event: dict) -> None:
            # V8.13: o texto aparece no chat enquanto a IA escreve; o primeiro pedaço já cala o "só um minutinho"
            stop.set()
            turn_timing.mark("ia_1o_token")
            if not speech.canceled(turn):
                runtime.track(runtime.manager.broadcast(event))
                early.feed(event)  # V9.0: as primeiras frases completas já vão para a voz

        text = await generate_jarvis_response(
            message,
            on_step,
            history=session.conversa(),
            routine=routine,
            deep=force_deep,
            web=web_search,
            on_stream=on_stream,
        )
    except Exception as exc:  # noqa: BLE001
        stop.set()
        early.cancel()  # a resposta falhou: o começo que já ia ser falado não vale mais
        if force_deep:
            deep_search_quota.refund()
        if speech.canceled(turn):
            return {"status": "canceled"}
        session.busy = False

        if is_quota_error(exc):
            set_quota_cooldown(60)
            log.warning("Cota da API atingida (429/ResourceExhausted). Cooldown de 60s ativado.")
            quota_msg = (
                "Senhor, a cota da API da inteligência artificial foi atingida temporariamente. "
                "Por favor, aguarde cerca de um minuto antes de fazer uma nova pergunta complexa. "
                + rota_ia.CONTINUA
            )
            event_log.add(
                "warning",
                "Cota de API Atingida (429)",
                f"Cooldown de 60s ativado. Detalhes: {exc}",
            )
            return await finish_local(quota_msg)

        if isinstance(exc, LLMTimeout):  # V8.11: a IA travou; avisa e libera (antes o turno ficava preso)
            event_log.add("warning", "A IA demorou demais", str(exc))
            return await finish_local(
                "Senhor, a inteligência artificial demorou demais para responder. Tente de novo em instantes; "
                "os comandos locais continuam funcionando."
            )

        log.exception("Falha ao gerar resposta")
        event_log.add(
            "error",
            "Falha ao processar solicitação",
            f"Comando: {message}\nDetalhes: {exc}",
        )
        # V8.11 (Q7): frase honesta do motivo (sem chave, sem internet, recusa...), falada e na conversa.
        # Antes: o texto técnico da biblioteca na tela, "tive um problema" falado e erro 500.
        return await finish_local(friendly_error(exc))

    stop.set()
    if speech.canceled(turn):  # o usuário cancelou enquanto a IA respondia: descarta a resposta
        early.cancel()
        return {"status": "canceled"}
    turn_timing.mark("ia")
    log.info("Resposta da IA em %.1f s", time.monotonic() - started_ai)

    # V7.2: a voz começa a ser gerada JÁ; os cartões (clima, notícias, cotações) vêm em paralelo.
    # Antes a resposta esperava esses dados da internet antes de aparecer e de ser falada.
    cards_task = asyncio.create_task(reactive_cards.detect_reactive_cards(message, text))
    falado = text  # V9.6.3: resposta longa: a voz fala o principal e o resto fica na tela
    if (prefs.get_all().get("resposta_curta", True) and not confirm.pending() and not detalhar
            and not fala_curta.pede_detalhe(quick_replies._norm(message))):
        falado = fala_curta.resumir(text, na_tela=bool(runtime.manager.devices()))
    if early.task is not None:  # V9.0: o começo já está sendo falado; fala só o resto, em seguida
        runtime.track(speech.speak_after(early.task, early.rest(falado)))
    else:
        runtime.track(speech.speak(falado))
    try:
        cards = await asyncio.wait_for(asyncio.shield(cards_task), timeout=CARDS_WAIT_SECONDS)
    except asyncio.TimeoutError:
        cards = []

        async def late_cards() -> None:
            try:
                extra = await cards_task
            except Exception:  # noqa: BLE001
                log.debug("Cartões da resposta falharam", exc_info=True)
                return
            if extra and not speech.canceled(turn):
                await runtime.manager.broadcast({"type": "response_cards", "text": text, "cards": extra})

        runtime.track(late_cards())
    except Exception:  # noqa: BLE001
        log.debug("Cartões da resposta falharam", exc_info=True)
        cards = []
    cards = list(cards) + take_skill_cards()  # V8.11: cartões das Skills que a IA chamou
    session.history.extend([{"role": "user", "content": message, **marca()}, {"role": "assistant", "content": text, **marca()}])
    memory.add_conversation(message, text, **so_pc())
    del session.history[:-MAX_HISTORY]
    # V6.7.3: aprende sozinho fatos duradouros da frase (em segundo plano, não atrasa a resposta)
    from modules import memory_learn

    if not runtime.so_neste_pc():  # V9.6.3 (mobile): o pedido que só este PC responde não vira fato novo da memória
        runtime.track(memory_learn.learn_from(message))

    await runtime.manager.broadcast({"type": "response", "text": text, "cards": cards})
    return {"status": "ok", "response": text, "cards": cards}


async def _registrar_legado(message: str, reply: str, antes, falhou: bool = False) -> None:
    """V9.6.3: o que as funções antigas (modules/tools.py) fizeram também entra no histórico de ações."""
    try:
        alteracoes = await asyncio.to_thread(acoes.mudancas, antes)
        nivel = acoes.nivel_da_frase(message, alteracoes)
        resultado = "falha" if falhou else acoes.resultado_da_fala(reply)
        titulo = acoes.frase_segura(re.sub(r"^(?:jarvis[\s,]+)", "", message.strip(), flags=re.I))[:60] or "pedido"
        await asyncio.to_thread(lambda: acoes.registrar(titulo=titulo, nivel=nivel, resultado=resultado,
                                                        frase=message, alteracoes=alteracoes))
    except Exception:  # noqa: BLE001 - o histórico nunca atrapalha o pedido
        log.exception("Histórico: não registrei a frase atendida pelas funções antigas")
