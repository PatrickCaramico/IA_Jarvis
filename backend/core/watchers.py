"""Laços de serviço: Modo Torcedor (dia de jogo, grito), lembrete de água e gatilhos condicionais."""

import asyncio
import time
import logging
from collections.abc import Callable
from datetime import datetime

from modules import access, atencao, event_log, fan_mode, notifications, prefs, profiles, routine, sports_provider, telao, triggers, tts, water
from core import confirm, runtime, session, speech

log = logging.getLogger("jarvis.watchers")


def _say(text: str) -> None:
    runtime.track(_dizer_torcedor(text))


async def _dizer_torcedor(text: str) -> None:
    """Fala avisos do Modo Torcedor (nada pessoal, então vale também com a central bloqueada).

    V9.6.3: no foco, na gravação e no silêncio pedido, o gol e o placar esperam o resumo (a tela já mostra o lance)."""
    d = await asyncio.to_thread(atencao.receber, "torcedor", text)
    if d["acao"] == "falar" and await speech.speak(text) is False:
        await asyncio.to_thread(atencao.corrigir_registro, d["id"], "tela", speech.VOZ_FALHOU)


def _score_line(match: dict, team: str = "Palmeiras") -> str:
    """'Palmeiras 2 a 0 Remo' (mandante primeiro, como se fala no Brasil)."""
    score = match.get("score") or {}
    h, a = score.get("home", 0), score.get("away", 0)
    if match.get("home_away") == "away":
        return f"{match.get('opponent', 'adversário')} {h} a {a} {team}"
    return f"{team} {h} a {a} {match.get('opponent', 'adversário')}"


def _minute_words(minute: str | None) -> str:
    digits = "".join(ch for ch in str(minute or "") if ch.isdigit() or ch == "+")
    return f", aos {digits.split('+')[0]} minutos" if digits and digits[0].isdigit() else ""


def _matchday_line(match: dict) -> str:
    """Aviso de ativação conforme o momento do jogo (antes, durante ou depois)."""
    status = match.get("status")
    if status == "live":
        if match.get("minute") == "Intervalo":
            return f"Intervalo: {_score_line(match)}."
        return f"Bola rolando: {_score_line(match)}{_minute_words(match.get('minute'))}."
    if status == "finished":
        return f"Hoje teve {_score_line(match)}."
    when = ""
    if match.get("time_known"):
        try:
            when = f" às {datetime.fromisoformat(match['date']):%H:%M}".replace(":00", "h")
        except (KeyError, ValueError):
            when = ""
    where = f", no {match['venue']}" if match.get("venue") and match.get("venue") not in {"A confirmar", "A definir"} else ""
    return f"Hoje tem Palmeiras contra o {match.get('opponent', 'adversário')}{when}{where}."


def _result_word(match: dict) -> str:
    ours, theirs = sports_provider.team_goals(match)
    return "Vitória do Verdão!" if ours > theirs else "Empate." if ours == theirs else "Não foi dessa vez. Bora pro próximo!"


async def _fan_auto_mode(all_prefs: dict, team_id: str, match: dict) -> None:
    """V4.4: liga o Modo Torcedor sozinho no dia do jogo e desliga no dia seguinte.

    Liga uma vez por dia: se você desligar na mão no dia do jogo, ele respeita.
    Só desliga sozinho o que ele mesmo ligou.
    """
    today = sports_provider._now_sp().date().isoformat()
    auto = sports_provider.auto_state()

    if (auto.get("activated_on_match_day") or auto.get("by_auto")) and auto.get("activated_on") != today:
        sports_provider.set_auto_state(by_auto=False, activated_on=today, activated_on_match_day=False)
        if all_prefs.get("fan_mode_enabled"):
            prefs.update({"fan_mode_enabled": False})
            next_match = next((s for s in sports_provider.get_schedule(team_id) if s["seconds_left"] > 0), None)
            if next_match:
                next_game = f"{next_match['opponent']}, {next_match['date_human']}"
            else:
                next_game = "ainda sem data confirmada"
            notice = f"Modo Torcedor desligado. Próximo jogo: {next_game}."
            log.info("Modo Torcedor desligado automaticamente após o dia de jogo.")
            await runtime.manager.broadcast({
                "type": "prefs_updated",
                "fan_mode_enabled": False,
                "notice": notice,
            })
            runtime.notify("fan", "Modo Torcedor desligado", notice)
            _say(notice)
        return

    if match.get("is_match_day") and all_prefs.get("fan_auto_on_match_day"):
        if auto.get("activated_on") == today or all_prefs.get("fan_mode_enabled"):
            return
        prefs.update({"fan_mode_enabled": True})
        sports_provider.set_auto_state(activated_on=today, by_auto=True, activated_on_match_day=True)
        line = _matchday_line(match)
        # V4.4: uma fala só. Se o jogo já começou, o aviso já leva o "Avante Palestra!", então o grito
        # de bola rolando, o intervalo e o fim (se já passaram) ficam marcados como ditos.
        spoken = f"{line} Modo Torcedor ativado."
        if match.get("status") in {"live", "finished"} and match.get("id"):
            sports_provider.mark_shout_fired(match["id"])
            already = ("half",) if match.get("minute") == "Intervalo" else ()
            if match.get("status") == "finished":
                already = ("half", "full")
            sports_provider.take_moments(team_id, mark=already)
            sports_provider.detect_score_change(team_id)  # registra o placar atual (sem comemorar gol antigo)
            spoken += " Avante Palestra!"
        log.info("Modo Torcedor ligado automaticamente: %s", line)
        await runtime.manager.broadcast({
            "type": "prefs_updated",
            "fan_mode_enabled": True,
            "fan_team": team_id,
            "is_match_day": True,
            "fan_auto": True,
            "notice": f"⚽ {line} Modo Torcedor ativado.",
        })
        runtime.notify("fan", "⚽ Dia de jogo", f"{line} Modo Torcedor ativado.")
        _say(spoken)
async def fan_watcher_loop() -> None:
    """Modo Torcedor: atualiza agenda/placar (ESPN + Google Notícias, sem IA), liga sozinho no dia
    de jogo, grita "Avante Palestra!" quando a bola rola e comemora os gols."""
    first = True
    while True:
        try:
            await asyncio.sleep(5 if first else 60)
            first = False
            all_prefs = prefs.get_all()
            team_id = all_prefs.get("fan_team", "palmeiras")
            await asyncio.to_thread(sports_provider.refresh, team_id)
            match_data = await asyncio.to_thread(sports_provider.get_current_or_next_match, team_id)

            # 1) Ativação/desativação automática no dia de jogo
            await _fan_auto_mode(all_prefs, team_id, match_data)
            all_prefs = prefs.get_all()
            if not all_prefs.get("fan_mode_enabled"):
                continue

            team_info = fan_mode.get_team_info(team_id) or {}

            # 2) Grito de torcida quando a bola começa a rolar
            if all_prefs.get("fan_shout_enabled") and await asyncio.to_thread(sports_provider.should_trigger_shout, team_id):
                shout_phrase = team_info.get("shout_phrase", "Avante Palestra!")
                await runtime.manager.broadcast({"type": "fan_shout", "text": shout_phrase, "team": team_id})
                _say(shout_phrase)

            # 3) Gol (placar ao vivo da ESPN), com o autor quando a ESPN já informou
            change = await asyncio.to_thread(sports_provider.detect_score_change, team_id)
            if change:
                m = change["match"]
                if change["kind"] == "goal":
                    scorer = sports_provider.last_goal(m, "ours")
                    who = f" {scorer['player']}{_minute_words(scorer.get('minute'))}." if scorer and scorer.get("player") else ""
                    text = f"{team_info.get('goal_phrase', 'GOL DO PALMEIRAS!')}{who} {_score_line(m)}."
                else:
                    behind = change["theirs"] > change["ours"]
                    tail = "Vamos virar, Verdão!" if behind else "Bora, Verdão!"
                    text = f"Gol do {m.get('opponent', 'adversário')}. {_score_line(m)}. {tail}"
                await runtime.manager.broadcast({
                    "type": "fan_goal",
                    "kind": change["kind"],
                    "text": text,
                    "team": team_id,
                    "match": change["match"],
                })
                runtime.notify("fan", "⚽ GOL DO PALMEIRAS!" if change["kind"] == "goal" else "⚽ Gol do adversário", text)
                if all_prefs.get("fan_shout_enabled"):
                    _say(text)

            # 4) Intervalo e fim de jogo, uma vez cada
            moments, m = await asyncio.to_thread(sports_provider.take_moments, team_id)
            for moment in moments:
                if moment == "half":
                    text = f"Intervalo: {_score_line(m)}."
                else:
                    text = f"Fim de jogo: {_score_line(m)}. {_result_word(m)}"
                await runtime.manager.broadcast({"type": "fan_moment", "kind": moment, "text": text, "match": m, "team": team_id})
                runtime.notify("fan", "⚽ Intervalo" if moment == "half" else "⚽ Fim de jogo", text)
                if all_prefs.get("fan_shout_enabled"):
                    _say(text)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            log.warning("Erro no fan_watcher_loop: %s", exc)
            await asyncio.sleep(30)


async def water_watcher_loop() -> None:
    """Verifica periodicamente a necessidade de hidratação do operador."""
    while True:
        try:
            await asyncio.sleep(120)
            if await asyncio.to_thread(water.should_remind_water):
                st = await asyncio.to_thread(water.get_status)
                text = f"Hora de um copo d'água, senhor. Hoje foram {st['total_ml']} de {st['goal_ml']} ml."
                # V6.8: no fim do dia, avisa se a ofensiva está em risco
                if st.get("streak_base", 0) > 0 and not st.get("streak_today_done") and datetime.now().hour >= 17:
                    left = st["goal_ml"] - st["total_ml"]
                    text += f" Faltam {left} ml para manter sua ofensiva de {st['streak_base']} dias."
                await deliver_alert("agua", text, evento=False, publico=True, celular=("water", "💧 Hora da água", ""))
        except asyncio.CancelledError:
            break
        except Exception as exc:
            log.warning("Erro em water_watcher_loop: %s", exc)
            await asyncio.sleep(60)


async def news_watcher_loop() -> None:
    """V6.5: manchetes novas dos temas do briefing viram aviso no celular (sem falar no PC)."""
    from modules import modo_leve, news_alerts

    await asyncio.sleep(120)
    while True:
        try:
            # V9.6.3: uma conferência pesada por minuto, e nenhuma jogando ou gravando
            async with modo_leve.trabalho("noticias", "jogo") as pode:
                found = await asyncio.to_thread(news_alerts.check_once) if pode else []
            for theme, item in found:
                title, body = news_alerts.notice_text(theme, item)
                runtime.notify("news", title, body)
            if found:
                log.info("Notícias novas para o celular: %d", len(found))
        except asyncio.CancelledError:
            break
        except Exception as exc:  # noqa: BLE001
            log.warning("Erro em news_watcher_loop: %s", exc)
        await modo_leve.descansar("noticias", news_alerts.EVERY_SECONDS, "jogo")


TRIGGER_LOCKED_TEXT = "Guardei um aviso, senhor. Mostro quando o senhor entrar."

# V9.6.2: os avisos que chegam com a central travada ficam guardados aqui e aparecem quando ela é liberada
# (skills/o_que_perdi.py). Antes, a tela dizia "libere a central para ver os detalhes" e, ao liberar, não vinha nada.
HELD_MAX = 10
_held: list[dict] = []


def hold(kind: str, text: str, card: dict | None = None) -> None:
    """Guarda um aviso para mostrar quando a central for liberada (o mais antigo sai depois de HELD_MAX)."""
    _held.append({"kind": kind, "text": text, "card": card, "at": time.time()})
    del _held[:-HELD_MAX]


def take_held() -> list[dict]:
    """Os avisos guardados (do mais antigo ao mais novo), e esvazia a lista."""
    out = list(_held)
    _held.clear()
    return out


def devolver_held(itens: list[dict]) -> None:
    """V9.6.3: a entrega falhou (nenhuma tela, voz muda): voltam para a frente da fila, na ordem em que chegaram."""
    _held[:0] = itens
    del _held[:-HELD_MAX]


async def triggers_watcher_loop() -> None:
    """Gatilhos condicionais (4.2): chuva amanhã, jogo em breve, processador alto, água atrasada."""
    while True:
        try:
            await asyncio.sleep(60)
            p = await asyncio.to_thread(prefs.get_all)
            alerts = await asyncio.to_thread(
                triggers.check_all, p.get("triggers"), bool(p.get("fan_mode_enabled")), p.get("fan_team", "palmeiras")
            )
            await _maybe_suggest_routine(p)
            for alert in alerts:
                await deliver_alert(alert["kind"], alert["text"])
        except asyncio.CancelledError:
            break
        except Exception as exc:  # noqa: BLE001
            log.warning("Erro em triggers_watcher_loop: %s", exc)
            await asyncio.sleep(60)


AGRUPA_VOZ_S = 25  # avisos não críticos que chegam logo depois de outro são ditos juntos, numa fala só
_voz: dict = {"ultima": 0.0, "fila": [], "tarefa": None}


async def _falar_aviso(kind: str, text: str, forcar: bool = False, rid: str = "", inteiro: str = "",
                      ao_falar: Callable[[bool], None] | None = None) -> None:
    """V9.6.3: o primeiro aviso sai na hora; os que chegam em seguida se juntam (antes, um falava por cima do outro).
    text é a fala (genérica com a central travada); inteiro é o aviso, para o caso de ele ir para o resumo."""
    c = atencao.info(kind)
    if forcar:
        runtime.track(_dizer_e_contar(rid, text, ao_falar, True))
    elif c.urgencia == "critica" or c.marcado or time.monotonic() - _voz["ultima"] >= AGRUPA_VOZ_S or not _voz["ultima"]:
        _voz["ultima"] = time.monotonic()
        runtime.track(_dizer_e_contar(rid, text, ao_falar))
    else:
        _voz["fila"].append({"kind": kind, "fala": text, "texto": inteiro or text, "id": rid, "ao_falar": ao_falar})
        if _voz["tarefa"] is None or _voz["tarefa"].done():
            _voz["tarefa"] = runtime.track(_falar_agrupados())


async def _dizer_e_contar(rid: str, text: str, ao_falar: Callable[[bool], None] | None, forcar: bool = False) -> None:
    saiu = False
    try:
        saiu = await (speech.dizer_aviso(rid, text, True) if forcar else speech.dizer_aviso(rid, text)) is not False
    finally:
        if ao_falar:
            ao_falar(saiu)


def _contar(avisos: list[dict], saiu: bool) -> None:
    """V9.6.3: quem espera saber se a voz saiu (ao_falar) também fica sabendo quando o aviso foi agrupado."""
    for a in avisos:
        contar = a.pop("ao_falar", None)  # sai da lista: cada um é avisado uma vez só
        if contar:
            try:
                contar(saiu)
            except Exception:  # noqa: BLE001 - quem falhou não impede os outros de saber
                log.exception("Aviso agrupado: quem esperava a voz falhou ao ser avisado")


async def _falar_agrupados() -> None:
    await asyncio.sleep(max(0.0, AGRUPA_VOZ_S - (time.monotonic() - _voz["ultima"])))
    fila, _voz["fila"] = _voz["fila"], []
    try:
        await _falar_fila(fila)
    finally:
        _contar(fila, False)  # V9.6.3 (revisão do #227): se algo falhou no meio, ninguém fica esperando para sempre


async def _falar_fila(fila: list[dict]) -> None:
    if not fila:
        return
    vao = []
    for a in fila:  # o contexto pode ter mudado enquanto esperavam: cada um é decidido de novo, e o registro acompanha
        acao, motivo, ctx = await asyncio.to_thread(atencao.rever, a["kind"])
        if acao == "falar":
            vao.append(a)
            continue
        if acao in {"resumo", "windows"}:
            await asyncio.to_thread(atencao.reter, a["kind"], a["texto"], ctx)
        await asyncio.to_thread(atencao.corrigir_registro, a["id"], acao, motivo)
        _contar([a], False)
    if not vao:
        return
    _voz["ultima"] = time.monotonic()
    if access.is_restricted():  # V9.6.3: travou enquanto esperavam: já estão na tela
        for a in vao:
            await asyncio.to_thread(atencao.corrigir_registro, a["id"], "tela", "a central travou antes da minha vez de falar")
        _contar(vao, False)
        return
    textos = list(dict.fromkeys(a["fala"] for a in vao))
    resto = f" E mais {len(textos) - 3} na tela." if len(textos) > 3 else ""
    saiu = await speech.say_quietly(" ".join(textos[:3]) + resto) is not False
    ditos = set(textos[:3])
    _contar([a for a in vao if a["fala"] in ditos], saiu)
    _contar([a for a in vao if a["fala"] not in ditos], False)  # "e mais 2 na tela" não disse o que era
    if not saiu:
        for a in vao:
            await asyncio.to_thread(atencao.corrigir_registro, a["id"], "tela", speech.VOZ_FALHOU)


async def _perguntar(rid: str, text: str, forcar: bool, data: dict, ao_perguntar: Callable[[], None] | None = None,
                     ao_falar: Callable[[bool], None] | None = None) -> None:
    saiu = False
    try:
        saiu = bool(await speech.dizer_aviso(rid, text, forcar))
        if not saiu:
            confirm.cancel(data)
        elif ao_perguntar:
            await asyncio.to_thread(ao_perguntar)
    finally:
        if ao_falar:
            ao_falar(saiu)


async def deliver_alert(kind: str, text: str, *, fala: str | None = None, evento: bool = True, publico: bool = False,
                        celular: tuple[str, str, str] | None = ("trigger", "Aviso do JARVIS", ""), extra: dict | None = None,
                        travado: str | None = None, so_celular_travado: bool = False, falar: bool = True,
                        pergunta: tuple[str, dict] | None = None, ao_perguntar: Callable[[], None] | None = None,
                        ao_falar: Callable[[bool], None] | None = None) -> str:
    """Entrega um aviso: registro, tela, celular e voz (fora do modo silencioso e do horário de silêncio).

    V9.6: saiu do triggers_watcher_loop para os vigias do "me avisa quando" (skills/me_avisa.py) usarem o mesmo
    caminho. Com a central bloqueada, a tela e a voz dizem só que há um aviso (TRIGGER_LOCKED_TEXT).

    V9.6.3 (central de atenção): TODO aviso automático entra por aqui, e modules/atencao.py decide se fala, só mostra,
    segura para o resumo ou ignora. Os 9 lugares que avisavam por conta própria passaram a usar os parâmetros:
    fala (texto da voz, se diferente), publico (sem dado pessoal: aparece mesmo travada), celular (tipo, título, corpo;
    None quando quem chama já avisou o celular), extra (campos do broadcast), travado (frase genérica própria),
    so_celular_travado (travada, nem o genérico aparece) e falar=False (nunca em voz). Devolve a ação tomada.

    pergunta=(tipo, dados) é o que o "sim" executa (core/confirm). Só é oferecida se a pergunta (em fala) for mesmo
    falada: antes, no modo silencioso ou segurada, o "sim" ficava valendo para algo que o senhor não ouviu.
    ao_perguntar roda só depois que a pergunta foi dita (o contexto pode mudar entre a decisão e a voz).
    ao_falar(saiu) roda quando a voz termina ou falha, também na pergunta e no aviso agrupado (o resumo de segurança e o
    check-in só contam como ditos aí). Só é chamado quando a ação devolvida é "falar"."""
    de_quem = profiles.origem()  # V9.6.3: antes de qualquer espera: o perfil pode trocar no meio
    d = await asyncio.to_thread(atencao.receber, kind, text)
    acao = d["acao"]
    if acao == "repetido":
        return acao
    if evento:
        await asyncio.to_thread(event_log.add, "trigger", kind, text)
    para_celular = celular and (celular[0], celular[1], celular[2] or text)
    if acao in {"resumo", "descartar", "windows"}:  # V9.6.3: "windows" já saiu pela notificação do Windows (Modo Gamer)
        if para_celular and atencao.so_no_celular(kind, d):
            runtime.notify(*para_celular, perfil=de_quem, categoria=kind)
        return acao
    if para_celular and not d.get("limitado"):  # V9.6.3: o limite por hora só calava a voz; o celular recebia todos
        runtime.notify(*para_celular, perfil=de_quem, categoria=kind)
    locked = access.is_restricted() and not publico
    if locked and so_celular_travado:
        return "celular"
    if locked:
        hold(kind, text)
    vai_falar = acao == "falar" and falar
    if vai_falar and access.is_restricted() and not d["forcar"]:
        # V9.6.3: travada ou com visita, só o crítico e o que tem hora marcada falam. Antes, a sala vazia ouvia "tenho um
        # aviso, libere a central", e ao liberar era só o aviso
        c = atencao.info(kind)
        vai_falar = c.urgencia == "critica" or c.marcado
    alto = tts.falar_alto(atencao.fura_sussurro(kind))  # V9.6.3: o sussurro da noite não abaixa a emergência
    try:
        return await _mostrar_e_falar(kind, text, d, locked, vai_falar, fala, travado, extra, pergunta, ao_perguntar, ao_falar)
    finally:
        tts.reset_alto(alto)


async def _mostrar_e_falar(kind, text, d, locked, vai_falar, fala, travado, extra, pergunta, ao_perguntar, ao_falar=None) -> str:
    acao = d["acao"]
    perguntar = bool(pergunta) and vai_falar and not locked
    shown = (travado or TRIGGER_LOCKED_TEXT) if locked else (fala or text) if perguntar else text
    await runtime.manager.broadcast({"type": "alert", "text": shown, "trigger": kind, **(extra or {})})
    if not locked:
        runtime.track(telao.novidade(kind, shown))  # V9.6.8: a importante aparece também na segunda tela
    if perguntar:
        confirm.offer(*pergunta)
        confirm.registrar(fala or text)
        _voz["ultima"] = time.monotonic()
        runtime.track(_perguntar(d["id"], fala or text, d["forcar"], pergunta[1],
                                 _sugerida(pergunta, ao_perguntar) if kind == "sugestao" else ao_perguntar, ao_falar))
    elif vai_falar:
        await _falar_aviso(kind, shown if locked else (fala or text), d["forcar"], d["id"], text, ao_falar)
    elif acao == "falar":
        await asyncio.to_thread(atencao.corrigir_registro, d["id"], "tela", "não era hora de falar, então só mostrei")
        return "tela"
    return acao


async def _maybe_suggest_routine(p: dict) -> None:
    """Sugestão pela rotina (4.2): só com a central liberada, o JARVIS livre e nada pendente."""
    if not p.get("routine_suggestions_enabled", True) or access.is_restricted() or session.busy or confirm.pending():
        return
    if not await asyncio.to_thread(atencao.pode_oferecer, "sugestao"):
        return  # V9.6.3: uma pergunta segurada chegaria quando o "sim" já não vale mais
    habit = await asyncio.to_thread(routine.due_suggestion)
    if not habit:
        return
    await deliver_alert("sugestao", habit["text"], evento=False, celular=None, extra={"suggestion": habit["key"]},
                        pergunta=("routine", habit))


_sugestao: dict = {"pergunta": None, "em": 0.0}  # a última sugestão perguntada ("não sugere isso de novo")
SUGESTAO_VALE_S = 30 * 60


def _sugerida(pergunta: tuple[str, dict], ao_perguntar: Callable[[], None] | None) -> Callable[[], None]:
    """"Isso" é a última sugestão que o senhor OUVIU: antes valia desde a decisão, mesmo se a voz não saísse."""
    def dita() -> None:
        if ao_perguntar:
            ao_perguntar()
        _sugestao.update(pergunta=pergunta, em=time.time())
    return dita


def quando_a_ultima() -> float:
    return _sugestao["em"]


def recusar_ultima_sugestao() -> str:
    """V9.6.3: recusa de vez a última sugestão, qualquer que seja a origem. "" = nenhuma nos últimos 30 minutos.

    Antes, a que não era reconhecida aqui passava adiante, e quem respondia era a origem seguinte: "não sugere isso de
    novo" sobre um remetente do e-mail desligava uma rotina sugerida antes."""
    pergunta, em = _sugestao["pergunta"], _sugestao["em"]
    if not pergunta or time.time() - em > SUGESTAO_VALE_S:
        return ""
    tipo, dados = pergunta
    confirm.cancel(dados)
    if tipo == "routine":
        routine.dismiss(dados["key"], forever=True)
        fala = f"Entendido, senhor. Não sugiro mais {dados['label']}."
    elif dados.get("origin") == "atencao":
        fala = atencao.nunca_sugerir(dados["args"]["categoria"])
    elif dados.get("rotina_sugerida"):
        from modules import rotinas_sugeridas

        fala = rotinas_sugeridas.recusar(dados["rotina_sugerida"], sempre=True)
    elif dados.get("proativo"):
        from modules import perfil_vivo
        from skills.memoria_proativa import KINDS

        perfil_vivo.never(dados["proativo"])
        fala = f"Entendido, senhor. Não sugiro mais {KINDS.get(dados['proativo'], 'isso')}."
    else:
        fala = "Certo, senhor, deixo como está. Essa não tem como desligar de vez por voz; não mexi em mais nada."
    _sugestao["pergunta"] = None
    return fala


NOTIFICACAO_TEXT = "Chegaram notificações no Windows. Elas estão no painel."


async def notifications_watcher_loop() -> None:
    """Central de notificações (4.2, experimental): só roda com a opção ligada."""
    while True:
        try:
            await asyncio.sleep(20)
            p = await asyncio.to_thread(prefs.get_all)
            if not p.get("notifications_enabled"):
                continue
            new = await notifications.poll()
            if not new or access.is_restricted():
                continue  # bloqueado: nada pessoal na tela nem em voz
            await runtime.manager.broadcast({"type": "notifications", "items": notifications.items()[:5],
                                             "new": len(new)})
            # V9.6.3: a central de atenção decide a voz e registra o motivo ("por que você me avisou isso?"). O texto da
            # notificação não vai para o registro nem para a fila: ele já está no painel e pode ser de outras pessoas.
            text = notifications.spoken_summary(new, bool(p.get("notifications_read_content")))
            if text and not session.busy:
                d = await asyncio.to_thread(atencao.receber, "notificacao", NOTIFICACAO_TEXT, False)
                if d["acao"] == "falar":
                    runtime.track(speech.dizer_aviso(d["id"], text, d["forcar"]))
        except asyncio.CancelledError:
            break
        except Exception as exc:  # noqa: BLE001
            log.warning("Erro em notifications_watcher_loop: %s", exc)
            await asyncio.sleep(60)
