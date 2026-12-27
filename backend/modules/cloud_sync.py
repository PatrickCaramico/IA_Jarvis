"""V6.6: sincronização com o MODO NUVEM (funções do Netlify, ver netlify/nuvem/core.mjs).

Com o notebook desligado, o celular usa a nuvem: compras, tarefas, lembretes, alarmes e água ficam lá.
Quando o JARVIS do PC está ligado, a cada minuto este módulo:
  1) busca as mudanças feitas na nuvem (GET /api/cloud/sync) e aplica nas listas do PC;
  2) manda a foto das listas do PC (POST /api/cloud/sync), que vira o que a nuvem mostra.

Precisa de JARVIS_NUVEM_CHAVE no .env (a mesma variável do Netlify). Sem ela, não faz nada.
Só sincroniza o perfil principal (os perfis de outras pessoas ficam só no PC).
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from datetime import date, datetime, timedelta
from typing import Any

import requests

from config import settings
from core import safe_io
from modules import about, alarms, profiles, reminders, shopping, tasks, water
from modules.quick_replies import _norm
from version import VERSION

log = logging.getLogger("jarvis.cloud_sync")

INTERVAL_S = 60
# V6.6.2: preferências que a tela da nuvem usa (nada de câmera, PIN, atalhos ou chaves)
CLOUD_PREF_KEYS = (
    "ai_name", "color_theme", "theme_colors", "background_style", "personality_mode", "silent_mode",
    "a11y_text_scale", "a11y_high_contrast", "a11y_reduce_motion", "briefing_news_themes", "water_quick_ml",
    "sfx_mode", "sfx_volume",
    "festas",  # V9.6.4: o tema de Natal e Ano Novo também no celular com o PC desligado (só datas)
    "voz_baixa", "voz_normal_ate",  # V9.6.3: o sussurro vale também na voz do celular com o PC desligado
)
STATE: dict[str, Any] = {"last_ok": None, "last_error": "", "applied": 0}


def _key() -> str:
    return os.getenv("JARVIS_NUVEM_CHAVE", "").strip()


def _base() -> str:
    url = os.getenv("JARVIS_NUVEM_URL", "").strip() or settings.SITE_ORIGIN
    return url.rstrip("/") + "/api/cloud/sync"


def enabled() -> bool:
    return bool(_key() and (os.getenv("JARVIS_NUVEM_URL", "").strip() or settings.SITE_ORIGIN))


# ---------------------------------------------------------------- aplicar as mudanças da nuvem no PC
_PATH = settings.DATA_DIR / "nuvem_aplicadas.json"

# V9.6.3 (mobile): por que não coube, em palavras do usuário (o celular mostra ao lado do comando)
_NAO_COUBE = {
    "water_add": "Era a água de outro dia: o PC só conta a de hoje.",
    "shopping_set": "Esse item não está mais na lista do PC.",
    "shopping_remove": "Esse item não está mais na lista do PC.",
    "task_done": "Essa tarefa não está mais aberta no PC.",
    "task_remove": "Essa tarefa não está mais no PC.",
    "reminder_remove": "Esse lembrete não está mais no PC.",
    "alarm_remove": "Esse alarme não está mais no PC.",
    "habit_toggle": "Esse hábito não existe mais no PC.",
    "mission_done": "Essa missão já não é a de hoje.",
}


def aplicar(op: dict) -> dict:
    """Aplica e conta como foi: {"id", "ok", "motivo"}. Uma operação ruim não trava as outras."""
    try:
        ok, motivo = apply_op(op), ""
        if not ok:
            motivo = _NAO_COUBE.get(str(op.get("op")), "O PC não conseguiu aplicar.")
    except Exception:  # noqa: BLE001
        log.exception("Operação da nuvem falhou (%s)", op.get("op"))
        ok, motivo = False, "Deu erro no PC ao aplicar."
    return {"id": op.get("id"), "ok": bool(ok), "motivo": motivo}


def _aplicar_novas(ops: list[dict]) -> tuple[list[dict], int]:
    """V9.6.3 (mobile): o que já foi aplicado e a nuvem ainda não confirmou fica anotado. Antes, se a resposta se perdia no
    caminho, a rodada seguinte aplicava tudo de novo (tarefa e copo d'água em dobro)."""
    feitas = safe_io.read_json(_PATH) if _PATH.exists() else {}
    feitas = dict(feitas) if isinstance(feitas, dict) else {}
    resultados, novas = [], 0
    for op in ops:
        chave = f"{op.get('id')}|{op.get('at')}"
        if chave not in feitas:
            feitas[chave] = aplicar(op)
            safe_io.write_json(_PATH, feitas)
            novas += int(feitas[chave]["ok"])
        resultados.append(feitas[chave])
    return resultados, novas


_sair = {"falhas": 0, "depois_de": 0.0}


def derrubar_pendente(agora: float | None = None) -> bool:
    """V9.6.3 (mobile): insiste no "sair de todos" que ficou pendente, com espera crescente (1 min até 1 h). Antes tentava a cada
    rodada, para sempre, com três tentativas cada."""
    agora = time.monotonic() if agora is None else agora
    if agora < _sair["depois_de"]:
        return False
    if sair_de_todos() == "pendente":
        _sair["falhas"] += 1
        _sair["depois_de"] = agora + min(3600, 60 * 2 ** (_sair["falhas"] - 1))
    else:
        _sair.update(falhas=0, depois_de=0.0)
    return True


def sair_de_todos() -> str:
    """Derruba quem entrou pela nuvem: "ok", "pendente" (tenta de novo sozinho) ou "desligada"."""
    from modules import device_access

    if not enabled():
        return "desligada"
    device_access.nuvem_a_derrubar(True)
    try:
        r = _request("POST", "/logout-all", headers={"X-Jarvis-Nuvem": _key(), "Content-Type": "application/json"}, json={})
        r.raise_for_status()
    except Exception as exc:  # noqa: BLE001 - sem internet, ou site numa versão antiga
        log.warning("Modo nuvem: não consegui desconectar os aparelhos da nuvem agora (%s). Tento de novo.", exc)
        return "pendente"
    device_access.nuvem_a_derrubar(False)
    return "ok"


def _find(items: list[dict], field: str, text: str) -> dict | None:
    want = _norm(text or "")
    if not want:
        return None
    return next((i for i in items if _norm(i.get(field, "")) == want), None)


def apply_op(op: dict) -> bool:
    """Aplica uma operação da nuvem nas listas do PC. Devolve False se não coube (item já sumiu etc.)."""
    kind = op.get("op")
    if kind == "shopping_add":
        shopping.add([str(t) for t in op.get("itens") or []])
        return True
    if kind == "habit_toggle":  # V8.0: hábito marcado no celular fora de casa
        from modules import desk

        try:
            desk.habit_toggle(str(op.get("item") or ""), bool(op.get("feito", True)))
        except ValueError:
            return False
        return True
    if kind == "mission_done":  # V8.1: missão de bem-estar marcada no celular fora de casa
        from modules import desk_missions

        try:
            desk_missions.mark_done(str(op.get("item") or ""))
        except (KeyError, ValueError):
            return False
        return True
    if kind == "holo_save":  # V7.14: apresentação salva no celular fora de casa
        from modules import holo_extra

        try:
            holo_extra.save(op.get("data") or {}, op.get("query") or "", str(op.get("item") or "")[:16] or None)
        except ValueError:
            return False
        return True
    if kind == "holo_delete":
        from modules import holo_extra

        holo_extra.delete(str(op.get("item") or ""))
        return True
    if kind == "fin_action":  # V7.10: anotação financeira feita no celular fora de casa
        from modules import agent_chat

        action = agent_chat.clean_action("financas", op.get("acao") or {})
        if not action or action["tipo"] in ("plano",):
            return False
        agent_chat.run_action(action)
        return True
    if kind == "shopping_set":
        item = _find(shopping.list_items(), "texto", op.get("texto", ""))
        return bool(item and shopping.set_bought(item["id"], bool(op.get("comprado"))))
    if kind == "shopping_remove":
        item = _find(shopping.list_items(), "texto", op.get("texto", ""))
        return bool(item and shopping.remove(item["id"]))
    if kind == "shopping_clear":
        shopping.clear(only_bought=not op.get("tudo"))
        return True
    if kind == "task_add":
        tasks.add_task(str(op.get("texto", ""))[:140])
        return True
    if kind == "task_done":
        item = _find(tasks.get_tasks(), "texto", op.get("texto", ""))
        return bool(item and tasks.complete_task(str(item["id"])))
    if kind == "task_remove":
        item = _find(tasks.get_tasks(include_completed=True), "texto", op.get("texto", ""))
        return bool(item and tasks.delete_task(item["id"]))
    if kind == "reminder_add":
        try:
            when = datetime.strptime(op.get("data_hora", ""), "%Y-%m-%d %H:%M")
        except ValueError:
            return False
        reminders.add_reminder(str(op.get("texto", ""))[:140], when)
        return True
    if kind == "reminder_remove":
        rem = next((r for r in reminders.get_reminders(only_pending=False)
                    if _norm(r.get("texto", "")) == _norm(op.get("texto", ""))
                    and (not op.get("data_hora") or r.get("data_hora") == op.get("data_hora"))), None)
        return bool(rem and reminders.delete_reminder(rem["id"]))
    if kind == "alarm_add":
        try:
            hh, mm = (int(x) for x in str(op.get("hora", "")).split(":"))
        except ValueError:
            return False
        dias = [int(d) for d in op.get("dias") or [] if 0 <= int(d) <= 6]
        now = datetime.now()
        at = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        for _ in range(8):
            if at > now and (not dias or at.weekday() in dias):
                break
            at += timedelta(days=1)
        try:
            alarms.add_alarm(at, dias, str(op.get("rotulo", "")))
        except ValueError:
            return False
        return True
    if kind == "alarm_remove":
        alarm = next((a for a in alarms.list_alarms() if a.get("hora") == op.get("hora")
                      and _norm(a.get("rotulo", "")) == _norm(op.get("rotulo", ""))), None)
        return bool(alarm and alarms.delete_alarm(alarm["id"]))
    if kind == "water_add":
        if op.get("date") and op["date"] != water.get_status()["date"]:
            return False  # registro de outro dia: o PC só conta o dia de hoje
        try:
            water.add_intake(int(op.get("ml", 0)), "copo de água (celular)")
        except ValueError:
            return False
        return True
    if kind == "water_undo":
        water.undo_last()
        return True
    if kind == "place_set":  # V6.8: lugar salvo fora de casa (agente de rotas)
        from modules import agents

        nome, endereco = str(op.get("nome") or "").strip()[:40], str(op.get("endereco") or "").strip()[:160]
        if not nome or not endereco:
            return False
        agents.save_place(nome, endereco)
        return True
    # V9.6.3 (mobile): "mood_set" saiu. A nuvem já não anota humor, e o PC ainda aceitaria uma nota vinda dela
    if kind == "water_goal":
        try:
            water.set_goal(int(op.get("goal_ml", 0)))
        except ValueError:
            return False
        return True
    return False


# ---------------------------------------------------------------- foto das listas do PC
def _desk() -> dict:
    try:
        from modules import desk

        return desk.cloud_summary()
    except Exception:  # noqa: BLE001
        return {}


def _holo_saved() -> list:
    try:
        from modules import holo_extra

        return holo_extra.cloud_list()
    except Exception:  # noqa: BLE001
        return []


def _sobre() -> str:
    """V9.6.3 (mobile): do texto "sobre mim", só as frases de gosto e rotina (a mesma regra da memória). Antes ia inteiro."""
    from modules import perfil_vivo

    frases = re.split(r"(?<=[.!?;])\s+|\n+", about.get_about() or "")
    return " ".join(f for f in frases if f.strip() and perfil_vivo.texto_pode_sair(f))[:600]


def _memorias() -> list[str]:
    """V9.6.3 (mobile): só gostos e rotina. Antes iam os 30 últimos fatos, com remédio, dívida e família no meio, para uma IA gratuita."""
    from modules import perfil_vivo

    return [f["texto"] for f in perfil_vivo.facts() if perfil_vivo.pode_sair(f)][-30:]


def snapshot() -> dict:
    from modules import celular

    st = water.get_status()
    try:
        name = profiles._name(profiles.OWNER_ID, {})  # noqa: SLF001
    except Exception:  # noqa: BLE001
        name = settings.USER_NAME
    try:
        from modules import prefs

        assistant = prefs.get_ai_name()
        all_prefs = prefs.get_all()
    except Exception:  # noqa: BLE001
        assistant, all_prefs = "JARVIS", {}
    # V6.6.2: as configurações da central valem também no modo nuvem (só as de aparência, voz e IA)
    shared = {k: all_prefs[k] for k in CLOUD_PREF_KEYS if k in all_prefs}
    try:  # V6.6.9: a mesma voz do PC (estilo escolhido em Ajustes: nome, velocidade e tom) na nuvem
        from modules import tts

        voz, rate, pitch = tts.voice_params()  # V9.6.5: era `name`, e a nuvem recebia o nome da voz no lugar do nome do dono
        shared["voice"] = {"name": voz, "rate": rate, "pitch": pitch}
    except Exception:  # noqa: BLE001
        pass
    try:  # temas de notícias do "bom dia" (os seus ou os padrões) viram atalhos na aba NOTÍCIAS da nuvem
        from modules import briefing

        shared["briefing_news_themes"] = [{"title": t["title"], "q": t.get("query") or t.get("topic")} for t in briefing.news_themes()]
    except Exception:  # noqa: BLE001
        shared.pop("briefing_news_themes", None)
    return {
        "compras": shopping.list_items(),
        "tarefas": tasks.get_tasks(include_completed=True)[-120:],
        "lembretes": [r for r in reminders.get_reminders(only_pending=True)][:120],
        "alarmes": alarms.list_alarms(),
        "removidos": celular.removidos(),  # V9.6.3 (mobile): a prova do que foi apagado aqui também chega ao celular pela nuvem
        "familia": _com_visita(),  # fora de casa, a tela de avisos segue a mesma regra
        "agua": {"goal_ml": st["goal_ml"], "today": {"date": st["date"], "total_ml": st["total_ml"], "logs": st["logs"]},
                 # V6.8: ofensiva até ontem (a nuvem continua a contagem fora de casa)
                 "streak": {"date": st["date"], "base": st.get("streak_base", 0), "best": st.get("streak_best", 0)}},
        "perfil": {
            "nome": name if name not in {"Principal", ""} else settings.USER_NAME,
            "assistente": assistant,
            "versao": VERSION,  # V9.6.7: a tela de estado do celular mostra a versão do PC também fora de casa
            "cidade": settings.WEATHER_CITY,
            "sobre": _sobre(),
            "prefs": shared,
            "memorias": _memorias(),  # V6.7.3: o JARVIS da nuvem também conhece o senhor
            "agenda": _agenda(),  # V6.7.4: "o que tenho amanhã?" também fora de casa
            "agenda_cobre": _agenda_cache.get("cobre"),  # V9.6.5: de quando a quando li; None = agenda desconectada ou nunca lida
            "lugares": _places(),  # V6.8: o agente de rotas também funciona fora de casa
        },
        "financas": _finance(),
        "atencao": _atencao(),
        "holo_salvos": _holo_saved(),
        "tocando": _now_playing(),  # V8.12.2: o cartão do Spotify da central no site (antes: sempre "sem sinal")
        "desk": _desk(),  # V8.0: Modo Desk fora de casa (aparência, nível e hábitos; os Copiados ficam no PC)  # V7.14: para rever as apresentações salvas fora de casa  # V7.10: só o resumo (os detalhes ficam no PC)
    }


def _com_visita() -> bool:
    """Há outra pessoa na central? Família, modo visitante ou o perfil de alguém fecham os avisos também na nuvem.
    Diferença de propósito para a foto de segurança (diario_saude.com_visita): a central só BLOQUEADA não conta. É assim que o PC
    fica quando o senhor sai de casa, e o celular na sua mão perderia os avisos justamente fora."""
    from modules import access

    return access.get_state() == access.GUEST or bool(access.familia()) or not profiles.is_owner_active()


def _atencao() -> dict | None:
    """V9.6.3 (mobile): quantos avisos esperam, para a tela Hoje fora de casa. O que é de saúde não entra nem na conta; o tipo só
    sai se for dos que o celular já mostra por extenso."""
    try:
        from modules import atencao, celular, diario_saude

        if diario_saude.com_visita():
            return {"n": 0, "titulo": ""}
        itens = [r for r in atencao.retidos() if not atencao.venceu(r) and r["cat"] not in {"remedio", "sono", "checkin"}]
        cats = {r["cat"] for r in itens}
        titulo = atencao.info(cats.copy().pop()).rotulo if len(cats) == 1 and cats <= celular.TEXTO_ABERTO else ""
        return {"n": len(itens), "titulo": titulo}
    except Exception:  # noqa: BLE001 - sem a fila, a nuvem fica com a última conta, e a tela diz de quando ela é
        log.exception("Não li a central de atenção para a nuvem")
        return None  # zero seria mentira: "nada guardado"


def _now_playing() -> dict:
    """V8.12.2: a música do PC para a central aberta no site (título, artista, capa e se toca ou está pausada)."""
    try:
        from modules import spotify

        if not spotify.configured() or not spotify.connected():
            return {"state": "off", "at": int(time.time())}
        data = spotify.now_playing()
    except Exception:  # noqa: BLE001 - sem internet ou login expirado: a nuvem mostra "sem sinal"
        log.debug("Spotify indisponível para a nuvem", exc_info=True)
        return {"state": "error", "at": int(time.time())}
    keep = ("state", "title", "artist", "album", "image", "progress_ms", "duration_ms")
    return {**{k: data[k] for k in keep if k in data}, "at": int(time.time())}


def _finance() -> dict:
    try:
        from modules import fin_control

        return fin_control.cloud_summary()
    except Exception:  # noqa: BLE001
        log.debug("Resumo financeiro indisponível", exc_info=True)
        return {}


_AGENDA_TTL = 10 * 60
_agenda_cache: dict = {"at": 0.0, "items": []}


AGENDA_MAX = 25


def _acaba(e: dict) -> str:
    """Quando o compromisso termina, para comparar como texto. Meia-noite em ponto é o fim do dia "ate" (24:00), não o começo."""
    if e.get("instante"):
        return f"{e['de']}T{e['inicio']}"
    # sem hora de fim não sei quando acaba: vale até o fim do dia (revisão do #271; antes saía da nuvem assim que começava)
    return f"{e['ate']}T{'24:00' if e['fim'] in {'', '00:00'} else e['fim']}"


def _agenda() -> list[dict]:
    """V6.7.4: compromissos dos próximos 7 dias (Google Agenda ou iCal) para a nuvem. Atualiza a cada 10 min.

    A nuvem nunca recebe a chave do Google: só os compromissos (título, começo, fim e local).
    """
    import time

    now = time.time()
    if now - _agenda_cache["at"] < _AGENDA_TTL:
        return _agenda_cache["items"]
    items: list[dict] = []
    cobre = None
    try:
        from modules import calendar_hub

        if calendar_hub.connected():
            # Revisão do #269: a mesma leitura do calendário da tela. A de antes só dizia o começo: no segundo dia da viagem, o celular
            # afirmava "nenhum compromisso", e o que atravessa a noite sumia depois da meia-noite
            hoje = datetime.fromtimestamp(now).date()
            lido = calendar_hub.periodo(hoje, hoje + timedelta(days=6))
            if lido["erro"] or not lido["em"]:
                raise RuntimeError(lido["erro"] or "agenda não lida")
            em = datetime.fromtimestamp(lido["em"]).strftime("%Y-%m-%dT%H:%M")
            faltam = [e for e in lido["eventos"] if _acaba(e) >= em]
            ate = min(filter(None, [(hoje + timedelta(days=6)).isoformat(), lido["cobre_ate"]]))
            if len(faltam) > AGENDA_MAX:  # não cabe tudo: o dia do primeiro que ficou de fora está pela metade
                ate = min(ate, (date.fromisoformat(faltam[AGENDA_MAX]["de"]) - timedelta(days=1)).isoformat())
            for e in faltam[:AGENDA_MAX]:
                items.append({"titulo": e["titulo"][:120], "inicio": e["de"] + (f"T{e['inicio']}:00" if e["inicio"] else ""),
                              "local": e["local"][:80], "ate": e["ate"], "fim": "" if e.get("instante") else e["fim"]})
            cobre = {"em": em, "ate": ate, "so": "google" if calendar_hub.google_calendar.connected() else "ical"}
    except Exception as exc:  # noqa: BLE001 - agenda fora do ar: manda o que tinha
        log.debug("Agenda indisponível para a nuvem: %s", exc)
        return _agenda_cache["items"]
    _agenda_cache.update(at=now, items=items, cobre=cobre)
    return items


def _places() -> dict:
    try:
        from modules import agents

        return dict(list(agents.load_places().items())[:30])
    except Exception:  # noqa: BLE001
        return {}


# V8.3.2: no PC do Patrick a conexão segura com o Netlify às vezes é cortada no meio ("SSL EOF", o antivírus
# olhando a conexão). Agora a sincronização usa uma conexão reaproveitada e tenta de novo (até 3 vezes, com
# uma pausa curta) antes de desistir da rodada. A rodada é segura de repetir: o PC só confirma o que aplicou.
RETRY_DELAYS_S = (1.5, 4.0)
_session: requests.Session | None = None


def _http() -> requests.Session:
    global _session
    if _session is None:
        _session = requests.Session()
    return _session


def _request(method: str, path: str = "", sleep=time.sleep, **kwargs) -> requests.Response:
    """GET/POST na nuvem com nova tentativa quando a conexão cai (SSL cortado, reset, tempo esgotado)."""
    global _session
    for attempt in range(len(RETRY_DELAYS_S) + 1):
        try:
            return _http().request(method, _base() + path, timeout=15, **kwargs)
        except (requests.exceptions.SSLError, requests.exceptions.ConnectionError, requests.exceptions.Timeout):
            _session = None  # conexão estragada: abre outra
            if attempt == len(RETRY_DELAYS_S):
                raise
            sleep(RETRY_DELAYS_S[attempt])
    raise RuntimeError("inalcançável")


def sync_once() -> dict:
    """Uma rodada completa (bloqueante: roda numa thread)."""
    headers = {"X-Jarvis-Nuvem": _key(), "Content-Type": "application/json"}
    r = _request("GET", headers=headers)
    r.raise_for_status()
    data = r.json()
    resultados, applied = _aplicar_novas(data.get("ops", []))
    r = _request("POST", headers=headers, json={"ack": data.get("last_id", 0), "snapshot": snapshot(), "results": resultados})
    r.raise_for_status()
    if resultados:
        safe_io.write_json(_PATH, {})  # a nuvem confirmou
    if applied:
        log.info("Modo nuvem: %d mudança(s) do celular aplicada(s) no PC.", applied)
    return {"applied": applied, "ops": len(data.get("ops", []))}


async def _announce_changes() -> None:
    try:
        await shopping.announce()
    except Exception:  # noqa: BLE001
        pass
    # V9.6.2: água registrada no celular fora de casa aparece na hora nas telas do PC (antes só na próxima busca)
    try:
        from core import runtime

        await runtime.manager.broadcast({"type": "water_updated", "data": water.get_status()})
    except Exception:  # noqa: BLE001
        log.exception("Modo nuvem: não consegui avisar as telas da água nova")


async def sync_loop() -> None:
    if not enabled():
        log.info("Modo nuvem: sem JARVIS_NUVEM_CHAVE no .env, sincronização desligada.")
        return
    await asyncio.sleep(8)  # deixa o JARVIS terminar de subir
    from modules import device_access

    while True:
        if device_access.nuvem_a_derrubar():
            await asyncio.to_thread(derrubar_pendente)
        if profiles.is_owner_active():
            try:
                res = await asyncio.to_thread(sync_once)
                STATE.update(last_ok=datetime.now().strftime("%Y-%m-%d %H:%M"), last_error="", applied=STATE["applied"] + res["applied"])
                if res["applied"]:
                    await _announce_changes()
            except Exception as exc:  # noqa: BLE001 - sem internet, Netlify fora etc.
                if STATE["last_error"] != str(exc):
                    log.warning("Modo nuvem: não consegui sincronizar (%s).", exc)
                STATE["last_error"] = str(exc)
        from modules import modo_leve

        await asyncio.sleep(modo_leve.ritmo(INTERVAL_S))  # V9.6.3
