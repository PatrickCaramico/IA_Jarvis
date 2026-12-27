"""Protocolos (4.2, funcionalidade 3 do backlog): um comando dispara várias ações.

"Jarvis, protocolo gravação" executa, em ordem, os passos salvos para "gravação".
Os protocolos ficam em prefs["protocols"] (editáveis em Configurações > Protocolos); se o usuário
ainda não criou nenhum, valem os exemplos de DEFAULT_PROTOCOLS.

Só existem ações seguras e reversíveis (nada apaga arquivos nem envia mensagens):
  open       abre um programa ou site (mesma regra do "abre o ..." por voz)
  focus      inicia o modo foco por N minutos
  focus_stop encerra o modo foco
  silent     liga/desliga o modo silencioso do JARVIS
  volume     ajusta o volume do Windows (0 a 100)
  playlist   toca uma playlist do Spotify (link ou URI)
  say        frase dita ao terminar
V6.0 (rotinas em 1 comando):
  pause_music  pausa o Spotify
  lock_pc      bloqueia a tela do Windows (Win+L)
  tomorrow     fala o despertador, o clima e o primeiro compromisso de amanhã
  weather_now  fala o clima de agora
  shopping     lê o que falta na lista de compras
Também valem frases naturais: "modo dormir", "vou dormir", "estou saindo" (campo "aliases").
V9.6.2 (rotinas por voz, skills/rotinas.py):
  command      qualquer pedido que o JARVIS já entende ("toca lofi no youtube", "timer de 25 minutos",
               "organiza as janelas lado a lado"): passa pelas Skills, pelos agentes e pelas funções locais.
               Skills CRÍTICAS (que pedem "sim") não rodam dentro de rotina; rotina não chama outra rotina.
  "schedule": {"days": [0..6], "time": "HH:MM"} no protocolo = roda sozinho nesse horário (0 = segunda).
  "when": {"app": "vs code"} | {"fone": true} | {"agenda": "reuniao"} = roda sozinho quando o contexto acontece
               (abriu o programa, conectou o fone, começou um compromisso com a palavra; "" = qualquer um).
"""
from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
import uuid
from typing import Any, Optional

log = logging.getLogger("jarvis.protocols")

ACTIONS = ("open", "focus", "focus_stop", "silent", "volume", "playlist", "say",
           "pause_music", "lock_pc", "tomorrow", "weather_now", "shopping", "command")
# Ações que só falam algo (o texto entra na resposta, na ordem)
SPEAKING_ACTIONS = ("tomorrow", "weather_now", "shopping")
MAX_PROTOCOLS = 12
MAX_STEPS = 10

DEFAULT_PROTOCOLS: dict[str, dict[str, Any]] = {
    "trabalho": {
        "label": "Trabalho",
        "steps": [
            {"action": "volume", "value": 30},
            {"action": "focus", "value": 50},
            {"action": "say", "value": "Protocolo trabalho ativo: volume em 30% e foco de 50 minutos."},
        ],
    },
    "gravacao": {
        "label": "Gravação",
        "steps": [
            {"action": "open", "value": "obs"},
            {"action": "volume", "value": 40},
            {"action": "say", "value": "Protocolo gravação ativo. Vou ficar em silêncio até o senhor desligar o modo silencioso."},
            {"action": "silent", "value": True},
        ],
    },
    "dormir": {
        "label": "Dormir",
        "aliases": ["vou dormir", "hora de dormir", "boa noite jarvis vou dormir"],
        "steps": [
            {"action": "pause_music", "value": None},
            {"action": "focus_stop", "value": None},
            {"action": "volume", "value": 15},
            {"action": "tomorrow", "value": None},
            {"action": "say", "value": "Bom descanso, senhor."},
        ],
    },
    "saindo": {
        "label": "Saindo de casa",
        "aliases": ["estou saindo", "to saindo", "vou sair", "saindo de casa"],
        "steps": [
            {"action": "weather_now", "value": None},
            {"action": "shopping", "value": None},
            {"action": "pause_music", "value": None},
            {"action": "lock_pc", "value": None},
            {"action": "say", "value": "Bloqueei o computador. Até mais, senhor."},
        ],
    },
    "descanso": {
        "label": "Descanso",
        "steps": [
            {"action": "focus_stop", "value": None},
            {"action": "silent", "value": False},
            {"action": "volume", "value": 50},
            {"action": "say", "value": "Protocolo descanso ativo. Bom descanso, senhor."},
        ],
    },
}


def slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def validate(value: Any) -> Optional[str]:
    """Valida prefs["protocols"]. Devolve a mensagem de erro ou None."""
    if not isinstance(value, dict):
        return "protocols deve ser um objeto."
    if len(value) > MAX_PROTOCOLS:
        return f"No máximo {MAX_PROTOCOLS} protocolos."
    for key, proto in value.items():
        if not isinstance(key, str) or not slug(key) or len(key) > 40:
            return "Cada protocolo precisa de um nome curto."
        if not isinstance(proto, dict) or not isinstance(proto.get("steps"), list):
            return f"Protocolo {key}: informe a lista de passos."
        label = proto.get("label", key)
        if not isinstance(label, str) or len(label) > 40:
            return f"Protocolo {key}: nome muito longo."
        steps = proto["steps"]
        if not 1 <= len(steps) <= MAX_STEPS:
            return f"Protocolo {key}: de 1 a {MAX_STEPS} passos."
        for step in steps:
            err = _validate_step(step)
            if err:
                return f"Protocolo {label}: {err}"
        if "schedule" in proto and proto["schedule"] is not None:
            err = validate_schedule(proto["schedule"])
            if err:
                return f"Protocolo {label}: {err}"
        if "when" in proto and proto["when"] is not None:
            err = validate_when(proto["when"])
            if err:
                return f"Protocolo {label}: {err}"
        aliases = proto.get("aliases", [])
        if not isinstance(aliases, list) or len(aliases) > 6 or any(not isinstance(a, str) or len(a) > 60 for a in aliases):
            return f"Protocolo {label}: até 6 frases curtas para chamar."
    return None


def validate_when(when: Any) -> Optional[str]:
    """V9.6.2: um gatilho por rotina: {"app": nome} | {"fone": True} | {"agenda": palavra ou ""}."""
    if not isinstance(when, dict) or len(when) != 1:
        return "gatilho inválido."
    kind, value = next(iter(when.items()))
    if kind == "app" and isinstance(value, str) and 2 <= len(value.strip()) <= 40:
        return None
    if kind == "fone" and value is True:
        return None
    if kind == "agenda" and isinstance(value, str) and len(value) <= 40:
        return None
    return "gatilho inválido (programa, fone ou agenda)."


def validate_schedule(sched: Any) -> Optional[str]:
    """V9.6.2: {"days": [0..6] (0 = segunda), "time": "HH:MM"}."""
    if not isinstance(sched, dict):
        return "horário inválido."
    days, hhmm = sched.get("days"), sched.get("time")
    if not isinstance(days, list) or not days or any(isinstance(d, bool) or not isinstance(d, int) or not 0 <= d <= 6 for d in days):
        return "dias inválidos (0 = segunda a 6 = domingo)."
    if not isinstance(hhmm, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", hhmm):
        return "hora inválida (use HH:MM)."
    return None


def _validate_step(step: Any) -> Optional[str]:
    if not isinstance(step, dict) or step.get("action") not in ACTIONS:
        return f"ação inválida (use {', '.join(ACTIONS)})."
    action, value = step["action"], step.get("value")
    if action in ("open", "playlist", "say", "command"):
        if not isinstance(value, str) or not value.strip() or len(value) > 200:
            return f"'{action}' precisa de um texto curto."
        if action == "playlist" and not (value.startswith("spotify:playlist:") or "open.spotify.com/playlist/" in value):
            return "'playlist' precisa de um link ou URI de playlist do Spotify."
    elif action == "focus":
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 180:
            return "'focus' precisa de 1 a 180 minutos."
    elif action == "volume":
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
            return "'volume' precisa de 0 a 100."
    elif action == "silent":
        if not isinstance(value, bool):
            return "'silent' precisa de verdadeiro ou falso."
    return None  # pause_music, lock_pc, tomorrow, weather_now, shopping: sem valor


def all_protocols(user: Optional[dict] = None) -> dict[str, dict[str, Any]]:
    """Protocolos do usuário; sem nenhum salvo, os exemplos padrão."""
    if user is None:
        from modules import prefs

        user = prefs.get_all().get("protocols") or {}
    return user or DEFAULT_PROTOCOLS


def find(name: str, protos: dict[str, dict[str, Any]]) -> Optional[tuple[str, dict[str, Any]]]:
    wanted = slug(name)
    for key, proto in protos.items():
        if wanted in (slug(key), slug(proto.get("label", key))) or wanted in {slug(a) for a in proto.get("aliases", [])}:
            return key, proto
    for key, proto in protos.items():  # começo do nome ("protocolo grava")
        if len(wanted) >= 3 and (slug(key).startswith(wanted) or slug(proto.get("label", key)).startswith(wanted)):
            return key, proto
    return None


# V9.6.3 (mobile): pedida de outro aparelho, a rotina não abre programa ou site no PC nem conta o que os passos dizem
FALA_SO_PC = ("say", "tomorrow", "shopping")
SO_PC = ("open", *FALA_SO_PC)


def _fala_de_fora(label: str, falados: list[str], fez: int, ficou: int, falhou: int) -> str:
    """A resposta para outro aparelho: quantos passos, nunca quais (a frase de um passo já é conteúdo da rotina)."""
    if not fez and not falados:
        inicio = f"Nada da rotina {label} rodou daqui, senhor."
    elif ficou or falhou:
        inicio = f"Rodei uma parte da rotina {label}, senhor."
    else:
        inicio = f"Protocolo {label} executado, senhor."
    partes = [*falados, inicio]
    if ficou:
        partes.append(f"{ficou} {'passo só roda' if ficou == 1 else 'passos só rodam'} no PC.")
    if falhou:
        partes.append(f"{falhou} {'passo não deu' if falhou == 1 else 'passos não deram'} certo.")
    return " ".join(partes)


async def _run_step(step: dict) -> Optional[str]:
    """Executa um passo. Devolve um problema (texto) ou None se deu certo."""
    from modules import focus, prefs, spotify, system_control, tools

    action, value = step["action"], step.get("value")
    try:
        if action == "open":
            reply = await tools.run(f"abrir {value}")
            if reply and reply.startswith(("Não encontrei", "Não consegui")):
                return f"não abri {value}"
        elif action == "focus":
            # V9.6.3: direto no laço (é rápido, e é ele que cria a tarefa da sessão). Numa thread dava "no running event
            # loop": o foco não começava e a sessão ficava marcada como ativa.
            focus.start_focus(int(value))
        elif action == "focus_stop":
            focus.stop_focus()
        elif action == "silent":
            await asyncio.to_thread(prefs.set_silent_mode, bool(value))
        elif action == "volume":
            await asyncio.to_thread(system_control._set_volume, int(value))
        elif action == "playlist":
            await asyncio.to_thread(spotify.play_playlist, str(value), True)
        elif action == "pause_music":
            if spotify.connected():
                await asyncio.to_thread(spotify.pause)
        elif action == "lock_pc":
            await asyncio.to_thread(system_control._lock_screen)
        elif action == "command":
            return await _run_command(str(value))
    except Exception as exc:  # noqa: BLE001 - um passo com problema não impede os outros
        log.warning("Passo %s do protocolo falhou: %s", action, exc)
        labels = {"open": f"não abri {value}", "playlist": "a playlist não tocou", "volume": "o volume não mudou",
                  "pause_music": "a música não pausou", "lock_pc": "o computador não bloqueou",
                  "focus": "o foco não iniciou", "focus_stop": "o foco não parou", "silent": "o modo silencioso não mudou"}
        return labels.get(action, f"{action} falhou")
    return None




async def _run_command(phrase: str) -> Optional[str]:
    """V9.6.2: um pedido comum como passo de rotina. Devolve o problema (texto) ou None."""
    from core import confirm, voice_route
    from core.skills import Permission, executor, registry
    from core.skills.base import SkillContext
    from modules import agents, tools
    from modules.quick_replies import _norm

    norm = _norm(phrase)
    if _MODE_RE.match(norm) or _RUN_RE.match(norm):
        return f"rotina não chama outra rotina ({phrase})"
    hit = registry.match(norm, phrase)
    if hit is not None:
        sk, args = hit
        if sk.permission == Permission.CRITICAL:
            return f"{phrase} pede confirmação: diga sozinho"
        # depth=1: quem registra o passo no histórico é a rotina (com o motivo certo), não cada skill
        # V9.6.3 (mobile): pedida pelo celular, a rotina não abre o que só este PC abre (o passo rodava como se fosse daqui)
        result = await executor.execute(sk.name, args, SkillContext(message=phrase, norm=norm, origin="rotina", depth=1,
                                                                    remote=voice_route.is_remote()))
        if result.pending:
            return f"{phrase} ficou esperando o seu sim"
        return None if result.ok else f"{phrase}: {result.speech or 'não deu certo'}"
    if voice_route.is_remote():  # agentes e funções antigas não sabem de que aparelho veio o pedido
        return f"{phrase} só roda no PC"
    reply = await agents.handle(phrase)
    if reply:
        return None
    espera = confirm.pending()
    reply = await tools.run(phrase)
    if not reply:
        return f"não entendi {phrase}"
    if confirm.pending() is not espera:  # V9.6.3: só perguntou; antes contava como feito
        return f"{phrase} ficou esperando o seu sim"
    if reply.startswith(("Não encontrei", "Não consegui", "Não entendi")):
        return f"{phrase}: {reply.rstrip('.')}"
    return None


async def _speak_step(action: str) -> str:
    """V6.0: passos que viram fala (amanhã, clima agora, lista de compras). Falha vira texto vazio."""
    from datetime import datetime, timedelta

    try:
        if action == "shopping":
            from modules import shopping

            pending = [i["texto"].lower() for i in shopping.list_items() if not i.get("comprado")]
            if not pending:
                return ""
            return "Na lista de compras: " + (pending[0] if len(pending) == 1 else ", ".join(pending[:-1]) + " e " + pending[-1]) + "."
        if action == "weather_now":
            from config import settings
            from modules import tools

            res = await asyncio.to_thread(tools._fetch_weather, settings.WEATHER_CITY)
            if not res:
                return ""
            from modules.briefing import weather_tip

            cur, daily = res["data"].get("current", {}), res["data"].get("daily", {})
            desc = tools._WMO.get(cur.get("weather_code"), "tempo variável")
            rain = (daily.get("precipitation_probability_max") or [None])[0]
            tip = weather_tip((daily.get("temperature_2m_min") or [None])[0], (daily.get("temperature_2m_max") or [None])[0], rain, cur.get("weather_code"))
            return f"Lá fora, {round(cur.get('temperature_2m', 0))} graus e {desc}." + (f" {tip}" if tip else "")
        if action == "tomorrow":
            from config import settings
            from modules import alarms, calendar_hub, reminders, tools

            tomorrow = datetime.now() + timedelta(days=1)
            day = tomorrow.strftime("%Y-%m-%d")
            parts = []
            alarm = next((a for a in alarms.list_alarms() if a.get("proximo", "").startswith(day)), None)
            parts.append(f"Seu despertador toca às {alarm['hora']}." if alarm else "Não há despertador para amanhã.")
            first = None
            try:
                evs = [e for e in calendar_hub.upcoming_events(days=2, limit=15) if (e.get("start") or "").startswith(day)] if calendar_hub.connected() else []
                if evs:
                    first = (evs[0].get("start", "")[11:16] or "dia todo", evs[0].get("title", "compromisso"))
            except Exception:  # noqa: BLE001
                first = None
            if not first:
                rs = [r for r in reminders.get_reminders(only_pending=True) if r.get("data_hora", "").startswith(day)]
                if rs:
                    rs.sort(key=lambda r: r["data_hora"])
                    first = (rs[0]["data_hora"][11:16], rs[0].get("texto", "lembrete"))
            if first:
                parts.append(f"O primeiro compromisso é {first[1]}, às {first[0]}.")
            res = await asyncio.to_thread(tools._fetch_weather, settings.WEATHER_CITY)
            if res:
                daily = res["data"].get("daily", {})
                try:
                    tmin, tmax = round(daily["temperature_2m_min"][1]), round(daily["temperature_2m_max"][1])
                    desc = tools._WMO.get((daily.get("weather_code") or [None, None])[1], "tempo variável")
                    parts.append(f"Amanhã: {desc}, entre {tmin} e {tmax} graus.")
                except (KeyError, IndexError, TypeError):
                    pass
            return " ".join(parts)
    except Exception as exc:  # noqa: BLE001
        log.warning("Passo %s da rotina falhou: %s", action, exc)
    return ""


async def run(name: str, user: Optional[dict] = None, record: bool = True) -> dict[str, Any]:
    """Executa o protocolo. Devolve {"ok", "label", "reply", "problems"}.

    record=False (botão "testar" das Configurações) não conta para as sugestões pela rotina.
    """
    protos = all_protocols(user)
    hit = find(name, protos)
    if hit is None:
        names = ", ".join(p.get("label", k) for k, p in protos.items())
        return {"ok": False, "label": name, "problems": [],
                "reply": f"Não encontrei o protocolo {name}, senhor. Disponíveis: {names}."}
    key, proto = hit
    return await executar(key, proto.get("label", key), proto["steps"], record)


def _volume() -> int:
    from modules import system_control

    return system_control._get_volume()  # noqa: SLF001


def _estado() -> dict[str, Any]:
    """O que o desfazer da rotina consegue devolver: volume, silêncio e foco."""
    from modules import focus, prefs

    out: dict[str, Any] = {"silent": prefs.is_silent_mode(), "focus": focus.session.active}
    try:
        out["volume"] = _volume()
    except Exception:  # noqa: BLE001 - sem caixa de som: o volume só não volta
        log.warning("Rotina: não li o volume de antes", exc_info=True)
    return out


def _para_voltar(antes: dict[str, Any], feitos: list[dict], ids: dict[str, str]) -> list[dict]:
    """[{action, antes, depois, sid}] só do que os passos feitos mudaram. sid = o silêncio e a sessão de foco DESTA vez."""
    out = []
    for a in ("volume", "silent", "focus"):
        ultimo = next((s for s in reversed(feitos) if s["action"] == a), None)
        if ultimo is None or a not in antes:
            continue
        depois = True if a == "focus" else ultimo["value"]
        if antes[a] != depois:
            out.append({"action": a, "antes": antes[a], "depois": depois, "sid": ids.get(a, "")})
    return out


def voltar(itens: list[dict]) -> bool:
    """Desfaz volume, silêncio e foco de uma rotina. O que o senhor já mudou depois fica como está: um foco novo, ou o
    silêncio religado, têm o mesmo valor mas não são os da rotina (revisão do PR #199)."""
    from modules import focus, prefs, system_control

    ok = True
    for i in itens:
        try:
            if i["action"] == "volume" and abs(_volume() - int(i["depois"])) <= 1:
                system_control._set_volume(int(i["antes"]))  # noqa: SLF001
            elif i["action"] == "silent" and i.get("sid"):
                if i["sid"] in _silencio_a_caminho:
                    _silencio_a_caminho.discard(i["sid"])  # ainda ia ligar, depois da fala: não liga mais
                elif prefs.silent_por() == i["sid"]:
                    prefs.set_silent_mode(bool(i["antes"]))
            elif i["action"] == "focus" and i.get("sid") and focus.session.active and focus.session.sid == i["sid"]:
                focus.stop_focus()
            elif i["action"] == "email":  # V9.6.3: a limpeza da caixa de entrada
                from modules import caixa_entrada

                ok = caixa_entrada.devolver(i) and ok
        except Exception:  # noqa: BLE001 - os outros ainda voltam; quem chamou diz que não foi por completo
            log.exception("Rotina: não consegui voltar %s", i["action"])
            ok = False
    return ok


async def _registrar(label: str, feitos: list[dict], falhas: list[tuple[dict, str]], antes, estado: dict,
                     ids: dict[str, str]) -> None:
    """V9.6.3: cada passo e a rotina inteira no histórico. O desfazer fica na rotina: volta tudo de uma vez."""
    from modules import acoes, rotina_previa

    def gravar() -> None:
        from skills import rotinas

        motivo = acoes.motivo_atual() or f"rotina {label}"
        with acoes.motivo(motivo):
            for s in feitos:
                acoes.registrar(titulo=rotinas.describe(s)[:80], nivel="acao", resultado="sucesso", reversivel=False)
            for s, _porque in falhas:
                acoes.registrar(titulo=rotinas.describe(s)[:80], nivel="acao", resultado="falha")
        nao_volta = any(not rotina_previa.analisar(s)["volta"] for s in feitos)
        acoes.registrar(titulo=f"rotina {label}", nivel="acao", alteracoes=acoes.mudancas(antes),
                        resultado="sucesso" if not falhas else "parcial" if feitos else "falha",
                        volta=_para_voltar(estado, feitos, ids),
                        resta="O que ela abriu ou fechou ficou como está." if nao_volta else "")

    try:
        await asyncio.to_thread(gravar)
    except Exception:  # noqa: BLE001 - o histórico nunca atrapalha a rotina
        log.exception("Histórico: não registrei a rotina %s", label)
    acoes.ja_registrei()


async def executar(key: str, label: str, steps: list[dict], record: bool = True) -> dict[str, Any]:
    """Roda exatamente estes passos (os da rotina salva ou os de uma prévia aprovada)."""
    from core import runtime, voice_route
    from modules import acoes, focus, prefs

    fora = voice_route.is_remote()
    total = len(steps)
    if fora:
        steps = [s for s in steps if s["action"] not in SO_PC]
    elif any(s["action"] in FALA_SO_PC for s in steps) and runtime.em_turno():
        runtime.marcar_so_neste_pc()  # rodada aqui, o que ela diz não aparece no celular
    ficou = total - len(steps)
    ids = {"silent": uuid.uuid4().hex[:10]}
    antes, estado = await asyncio.gather(asyncio.to_thread(acoes.foto), asyncio.to_thread(_estado))
    feitos: list[dict] = []
    falhas: list[tuple[dict, str]] = []
    problems: list[str] = []
    say_parts: list[str] = []
    silence_after = False
    for step in steps:
        if step["action"] == "say":
            say_parts.append(str(step["value"]))
            continue
        if step["action"] in SPEAKING_ACTIONS:
            text = await _speak_step(step["action"])
            if text:
                say_parts.append(text)
            continue
        if step["action"] == "silent" and step.get("value") is True:
            silence_after = True  # liga depois da fala, senão a confirmação não seria ouvida
            feitos.append(step)
            continue
        problem = await _run_step(step)
        if problem:
            problems.append(problem)
            falhas.append((step, problem))
        else:
            feitos.append(step)
            if step["action"] == "focus":
                ids["focus"] = focus.session.sid
            elif step["action"] == "silent":
                await asyncio.to_thread(prefs.set_silent_mode, False, ids["silent"])
    if silence_after:
        _silencio_a_caminho.add(ids["silent"])
    await _registrar(label, feitos, falhas, antes, estado, ids)
    reply = " ".join(say_parts) or f"Protocolo {label} executado, senhor."
    if fora:
        if problems:
            log.info("Rotina %s pedida de outro aparelho: %s", label, "; ".join(problems))
        reply = _fala_de_fora(label, say_parts, len(feitos), ficou, len(problems))
        problems = ["um passo não deu certo"] * len(problems)
    elif problems:
        reply += " Atenção: " + "; ".join(problems) + "."
    if silence_after:
        asyncio.get_running_loop().create_task(_silence_later(min(15.0, 2.0 + len(reply) / 14), ids["silent"]))
    from modules import event_log, routine

    event_log.add("protocol", f"Protocolo {label}", "; ".join(problems) or "ok")
    if record:
        routine.record(f"protocol:{key}", label, "protocol", key)
    return {"ok": not problems, "label": label, "reply": reply, "problems": problems}


_silencio_a_caminho: set[str] = set()


async def _silence_later(delay: float, sid: str) -> None:
    from modules import prefs

    await asyncio.sleep(delay)
    if sid in _silencio_a_caminho:  # desfeita nesse meio tempo: não silencia
        _silencio_a_caminho.discard(sid)
        await asyncio.to_thread(prefs.set_silent_mode, True, sid)


_RUN_RE = re.compile(r"^(?:jarvis\s+)?(?:(?:ativar|ativa|ative|iniciar|inicia|inicie|executar|executa|execute|rodar|roda)\s+)?(?:o\s+)?protocolo\s+(.+)$")
_LIST_RE = re.compile(r"^(?:jarvis\s+)?(?:quais|que|lista(?:r)?|mostra(?:r)?)\s+(?:sao\s+)?(?:os\s+)?(?:meus\s+)?protocolos")


_MODE_RE = re.compile(r"^(?:jarvis\s+)?(?:(?:ativar|ativa|ative|liga|ligar)\s+(?:o\s+)?)?(?:modo|rotina)\s+(.+)$")


async def handle_natural(norm: str) -> Optional[str]:
    """V6.0: "modo dormir", "rotina saindo", "vou dormir", "estou saindo" (só se bater com um protocolo)."""
    text = re.sub(r"^(?:ei\s+)?jarvis\s+", "", norm).strip()
    protos = all_protocols()
    m = _MODE_RE.match(text)
    candidate = m.group(1).strip() if m else text
    hit = find(candidate, protos) if m else None
    if hit is None:
        for key, proto in protos.items():
            if text in {slug(a) for a in proto.get("aliases", [])}:
                hit = (key, proto)
                break
    if hit is None:
        return None
    return await pedir(*hit)


async def pedir(key: str, proto: dict, sem: str = "", previa: bool = False) -> str:
    """V9.6.3: o senhor pediu esta rotina. Roda direto, ou mostra a prévia e espera o "sim" (modules/rotina_previa.py)."""
    from modules import acoes, rotina_previa

    if not (sem or previa or await asyncio.to_thread(rotina_previa.precisa, proto)):
        return (await run(key))["reply"]
    acoes.ja_registrei()  # só perguntou: não é uma ação feita
    from core import runtime, voice_route

    if voice_route.is_remote():  # V9.6.3 (mobile): a prévia lê os passos um a um
        return f"A rotina {proto.get('label', key)} precisa da prévia e do seu sim no PC, senhor. Não executei nada."
    if runtime.em_turno():
        runtime.marcar_so_neste_pc()
    token = rotina_previa.previa_da_rotina(key, proto, sem)
    if token is None:
        return f"Não achei {sem} na rotina {proto.get('label', key)}, senhor. Não executei nada."
    return rotina_previa.oferecer(token)[0]


async def handle_voice(norm: str) -> Optional[str]:
    """Comando de voz já normalizado (sem acentos, minúsculo). Devolve a resposta ou None."""
    if _LIST_RE.match(norm):
        protos = all_protocols()
        names = ", ".join(p.get("label", k) for k, p in protos.items())
        return f"Protocolos disponíveis: {names}. Diga 'protocolo' e o nome para ativar."
    m = _RUN_RE.match(norm)
    if not m:
        return None
    hit = find(m.group(1).strip(), all_protocols())
    if hit:
        return await pedir(*hit)
    return (await run(m.group(1).strip()))["reply"]
