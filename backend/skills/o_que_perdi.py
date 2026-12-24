"""V9.6.2: "O que eu perdi?". Antes, quem saía do PC voltava sem saber o que tinha acontecido: o timer que acabou, o
lembrete que tocou, o aviso que o JARVIS deu e as notificações ficavam espalhados (ou só no histórico).

- Serviço `presenca`: percebe a ausência (5 min sem mexer no teclado/mouse ou a central bloqueada) e, na volta depois
  de 10 min ou mais, mostra o cartão "ENQUANTO O SENHOR ESTEVE FORA" e fala o resumo em até 3 frases (fora do modo
  silencioso, do horário de silêncio e do foco). Sem nada para contar, fica calado.
- Voz: "o que eu perdi?", "o que aconteceu enquanto eu estava fora?", "me põe a par" (a última ausência ou as últimas
  2 horas). "Desliga o resumo da volta" / "liga o resumo da volta".

V9.6.3: conta também o tempo em que o JARVIS não rodou (modules/ausencia.py): o que venceu, as contas, o e-mail importante e
o backup que não saiu. O resumo automático sai uma vez por volta e só com o que ainda não foi contado; em jogo, gravação,
partida, foco, silêncio, noite e visita ele espera, e só conta como dito depois de chegar à tela ou à voz. "O que você fez enquanto estava desligado?" responde a verdade: nada.

As fontes são o histórico (`event_log`: avisos, timers, lembretes, rotinas, falhas), as notificações do Windows (se a
central de notificações estiver ligada) e o próximo compromisso das próximas 2 horas.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import Counter
from datetime import datetime, timedelta
from typing import Callable, Iterable, Optional

from core.skills import Permission, SkillContext, SkillResult, service, skill

log = logging.getLogger("jarvis.o_que_perdi")

IDLE_AWAY_S = 300  # 5 min parado = ausente
BACK_IDLE_S = 30  # mexeu nos últimos 30 s = voltou
MIN_AWAY_S = 600  # resumo automático só depois de 10 min fora
INTERVAL_S = 15
DEFAULT_WINDOW_H = 2

ESPERAM = {"gamer", "estudio", "jogo", "partida"}  # nem os avisos guardados aparecem
CALADOS = {"foco", "silencio", "noite"}  # os avisos guardados aparecem sem voz; o resumo da volta espera poder falar
ESPERA_MAX_S = 6 * 3600  # depois disso, em vez do resumo inteiro, só um aviso de que ele ficou guardado
GUARDADO_S = 24 * 3600  # por quanto tempo "o que eu perdi?" ainda alcança esse resumo
TENTA_DE_NOVO_S = 60

# last_away = (início, fim) em epoch; esperando = a volta que ainda não foi contada; guardado = a que venceu a espera e só
# foi avisada; tentar = quando tentar de novo uma entrega que falhou
_state: dict = {"away_since": None, "last_away": None, "esperando": None, "guardado": None, "tentar": 0.0}


def reset_for_tests() -> None:
    _state.update(away_since=None, last_away=None, esperando=None, guardado=None, tentar=0.0)


Novo = Callable[[str], bool]


def _tudo(_ident: str) -> bool:
    return True


def _so_ele() -> bool:
    """Central liberada e no perfil do dono: o histórico, as contas e o e-mail são dele."""
    from modules import access, profiles

    return not access.is_restricted() and profiles.is_owner_active()


# ------------------------------------------------------------------ resumo
def _fmt_minutes(seconds: float) -> str:
    m = max(1, round(seconds / 60))
    if m < 60:
        return "1 minuto" if m == 1 else f"{m} minutos"
    h, rest = divmod(m, 60)
    text = "1 hora" if h == 1 else f"{h} horas"
    return text + (f" e {rest} minutos" if rest >= 5 else "")


def _join(items: list[str]) -> str:
    items = [i for i in items if i]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " e " + items[-1]


def _events_since(since: datetime) -> list[dict]:
    from modules import event_log

    out = []
    for e in event_log.list_events(200):
        try:
            at = datetime.fromisoformat(e.get("at", ""))
        except ValueError:
            continue
        if at >= since:
            out.append({**e, "_at": at})
    out.sort(key=lambda e: e["_at"])
    return out


def _ident(e: dict) -> str:
    return e.get("ref") or f"{e.get('kind')}:{e.get('at')}:{e.get('message')}:{e.get('detail')}"


def _notifications_since(since: datetime, novo: Novo, ids: list[str]) -> Counter:
    from modules import notifications, prefs

    if not prefs.get_all().get("notifications_enabled"):
        return Counter()
    counts: Counter = Counter()
    for n in notifications.items():
        try:
            ident = f"notificacao:{n.get('app')}:{n.get('received')}:{n.get('id') or n.get('title')}"
            if datetime.fromisoformat(n.get("received", "")) >= since and novo(ident):
                ids.append(ident)
                counts[n.get("app") or "aplicativo"] += 1
        except ValueError:
            continue
    return counts


def _next_commitment(now: datetime) -> Optional[str]:
    """O próximo compromisso nas próximas 2 horas (agenda ou lembrete)."""
    from modules import calendar_hub, reminders

    limit = now + timedelta(hours=2)
    found: list[tuple[datetime, str]] = []
    try:
        if calendar_hub.connected():
            for e in calendar_hub.upcoming_events(days=1, limit=5):
                try:
                    start = datetime.fromisoformat((e.get("start") or "")[:19])
                except ValueError:
                    continue
                if now <= start <= limit:
                    found.append((start, e.get("title") or "compromisso"))
    except Exception:  # noqa: BLE001 - a agenda fora do ar não impede o resumo
        log.warning("Agenda indisponível para o resumo da volta", exc_info=True)
    for r in reminders.get_reminders(only_pending=True):
        try:
            when = datetime.fromisoformat(r.get("data_hora", "")[:19])
        except ValueError:
            continue
        if now <= when <= limit:
            found.append((when, r.get("texto") or "lembrete"))
    if not found:
        return None
    when, title = min(found)
    return f"{title}, às {when.strftime('%H:%M')}"


def digest(since: datetime, now: Optional[datetime] = None, novo: Novo = _tudo) -> dict:
    """{"items": [{"label", "value"}], "speech": str, "count": int, "ids"} do que aconteceu desde `since`. novo(ident) deixa
    de fora o que já foi contado; a contagem e a frase saem só do que sobrou."""
    now = now or datetime.now()
    events = [e for e in _events_since(since) if novo(_ident(e))]
    rows: list[dict] = []
    phrases: list[str] = []

    timers = [e["message"] for e in events if e.get("kind") == "timer"]
    rems = [e["message"] for e in events if e.get("kind") == "reminder"]
    avisos = [(e.get("message"), e.get("detail") or e.get("message")) for e in events if e.get("kind") == "trigger"]
    alerts = [texto for _tipo, texto in avisos]
    routines = [re.sub(r"^(?:Protocolo|Rotina)\s+", "", e.get("message", "")) for e in events if e.get("kind") == "protocol"]
    errors = [e for e in events if e.get("kind") == "error"]
    ids = [_ident(e) for e in events if e.get("kind") in {"timer", "reminder", "trigger", "protocol", "error"}]
    notes = _notifications_since(since, novo, ids)

    for t in timers:
        rows.append({"label": "⏱ Timer", "value": f"{t} terminou"})
    for r in rems:
        rows.append({"label": "⏰ Lembrete", "value": r})
    for tipo, a in avisos:
        rows.append({"label": "✉ E-mail" if str(tipo).startswith("email") else "🔔 Aviso", "value": a})
    for r in routines:
        rows.append({"label": "🔁 Rotina", "value": r})
    if notes:
        rows.append({"label": "💬 Notificações", "value": ", ".join(f"{c} do {app}" for app, c in notes.most_common(4))})
    if errors:
        rows.append({"label": "⚠ Falhas", "value": f"{len(errors)} (detalhes na aba Saúde)"})

    happened: list[str] = []
    if timers:
        happened.append(f"o {timers[0]} terminou" if len(timers) == 1 else f"{len(timers)} timers terminaram")
    if rems:
        happened.append(f"o lembrete {rems[0]} tocou" if len(rems) == 1 else f"{len(rems)} lembretes tocaram")
    if alerts:
        happened.append("1 aviso" if len(alerts) == 1 else f"{len(alerts)} avisos")
    if routines:
        happened.append(f"a rotina {routines[0]} rodou" if len(routines) == 1 else f"{len(routines)} rotinas rodaram")
    if notes:
        total = sum(notes.values())
        top = notes.most_common(1)[0][0]
        happened.append(f"{total} notificações, a maioria do {top}" if total > 1 else f"1 notificação do {top}")
    if happened:
        text = _join(happened)
        phrases.append(text[:1].upper() + text[1:] + ".")  # capitalize() baixaria "WhatsApp"
    if alerts and len(alerts) == 1:
        phrases.append(alerts[0].rstrip(".") + ".")
    if errors:
        phrases.append("Houve uma falha, já registrada." if len(errors) == 1 else f"Houve {len(errors)} falhas, já registradas.")
    nxt = _next_commitment(now)
    if nxt:
        rows.append({"label": "📅 A seguir", "value": nxt})
        phrases.append(f"A seguir: {nxt}.")
    count = len(timers) + len(rems) + len(alerts) + len(routines) + sum(notes.values()) + len(errors)
    return {"items": rows, "count": count, "speech": " ".join(phrases[:3]), "ids": ids}


def _quando(ts: float) -> str:
    d = datetime.fromtimestamp(ts)
    dias = (datetime.now().date() - d.date()).days
    return f"{d:%H:%M}" if dias == 0 else f"ontem, às {d:%H:%M}" if dias == 1 else f"{d:%d/%m}, às {d:%H:%M}"


def _maiuscula(t: str) -> str:
    return t[:1].upper() + t[1:]


def pendente(desde: float, ate: float, novo: Novo = _tudo) -> dict:
    """O que ficou esperando enquanto ele não rodava: {"items", "speech", "count", "ids"}. Só dados guardados neste PC: o
    e-mail é o que a caixa de entrada já conferiu, sem abrir a internet aqui.

    Venceu ou chegou naquele tempo, ou é coisa de agora? Antes as duas se misturavam, e a conta de amanhã parecia ter
    acontecido com o PC desligado. O que é de agora vem com "conferi agora"."""
    from modules import atencao, caixa_entrada, reminders
    from skills import contas, guardiao_dados

    rows: list[dict] = []
    ids: list[str] = []
    la: list[str] = []  # frases do que houve naquele tempo
    agora_: list[str] = []  # frases do que está valendo agora

    def fonte(fn) -> None:
        try:
            fn()
        except Exception:  # noqa: BLE001 - uma fonte com problema não derruba o resumo
            log.exception("Resumo da volta: a fonte %s falhou", fn.__name__)

    def lembretes() -> None:
        venc = []
        for r in reminders.get_reminders(only_pending=False):
            # o que se repete (ou foi adiado) já está com a data nova; venceu_em é a data em que ele venceu
            for quando in dict.fromkeys(str(r.get(c) or "")[:16] for c in ("venceu_em", "data_hora")):
                try:
                    em = datetime.fromisoformat(quando).timestamp()
                except ValueError:
                    continue
                ident = reminders.identidade(r.get("id"), quando.replace("T", " "))
                if desde <= em <= ate and novo(ident):
                    ids.append(ident)
                    venc.append((em, r.get("texto") or "Lembrete"))
        for em, texto in sorted(venc):
            rows.append({"label": "⏰ Venceu", "value": f"{texto} ({_quando(em)})"})
        if venc:
            la.append(f"venceu o lembrete {min(venc)[1]}" if len(venc) == 1 else f"venceram {len(venc)} lembretes")

    def contas_() -> None:
        hoje = datetime.now().date()
        de = min(datetime.fromtimestamp(desde).date(), hoje - timedelta(days=5))
        antes, valendo = [], []
        for c in contas._load()["contas"]:  # noqa: SLF001
            for ym, venc in contas.em_aberto(c, de, hoje + timedelta(days=1)):
                n = (venc - hoje).days
                estado = "venceu" if n < 0 else "vence hoje" if n == 0 else "vence amanhã"
                ident = f"conta:{c['nome']}:{ym}:{estado}"
                if novo(ident):
                    ids.append(ident)
                    (antes if n < 0 and venc >= datetime.fromtimestamp(desde).date() else valendo).append((venc, str(c["nome"]), estado))
        for lista, rotulo, frases in ((antes, "🧾 Conta", la), (valendo, "🧾 Conta, conferi agora", agora_)):
            for venc, nome, estado in sorted(lista):
                rows.append({"label": rotulo, "value": f"{nome}: {estado} ({venc:%d/%m})"})
            if lista:
                _v, nome, estado = min(lista)
                frases.append(f"a conta {nome} {estado}" if len(lista) == 1 else f"{len(lista)} contas {'venceram' if lista is antes else 'pedem atenção'}")

    def email() -> None:
        chegou = [i for i in caixa_entrada.estado().get("importantes") or []
                  if desde <= float(i["ts"]) <= ate and novo(f"email:{i['uid']}")]
        if chegou:
            n = len(chegou)
            ids.extend(f"email:{i['uid']}" for i in chegou)
            texto = "1 e-mail importante" if n == 1 else f"{n} e-mails importantes"
            rows.append({"label": "✉ E-mail", "value": f"{texto}. Pergunte o que pede sua atenção no e-mail"})
            la.append(f"{'chegou' if n == 1 else 'chegaram'} {texto}")

    def guardados() -> None:
        novos = [i for i in (f"guardado:{r['id']}" for r in atencao.retidos()) if novo(i)]
        n = len(novos)
        if n:
            ids.extend(novos)
            rows.append({"label": "🔔 Guardados, conferi agora", "value": f"{n} {'aviso' if n == 1 else 'avisos'}. Diga: o que você segurou para mim?"})
            agora_.append("tenho 1 aviso guardado" if n == 1 else f"tenho {n} avisos guardados")

    def backup() -> None:
        d = guardiao_dados._load()  # noqa: SLF001
        if d.get("falhou_em"):  # antes, a falha de hoje escondia o atraso, e sem nenhum backup feito ninguém avisava
            ident, valor, frase = f"backup:falhou:{d['falhou_em']}", "o último automático falhou. Diga: faz um backup", "o backup automático falhou"
        elif d.get("ultimo") and guardiao_dados.backup_devido(d, datetime.now()):
            ident, valor, frase = f"backup:{d.get('ultimo_auto') or d['ultimo']}", "não saiu no horário; faço agora que voltei", "o backup atrasou"
        else:
            return
        if novo(ident):
            ids.append(ident)
            rows.append({"label": "💾 Backup, conferi agora", "value": valor})
            agora_.append(frase)

    for fn in (lembretes, contas_, email, guardados, backup):
        fonte(fn)
    frases = [_maiuscula(_join(la)) + "."] if la else []
    if agora_:
        frases.append(f"Conferi agora: {_join(agora_)}.")
    return {"items": rows, "count": len(rows), "speech": " ".join(frases), "ids": ids}


def _card(title_source: str, d: dict) -> dict:
    return {"type": "skill", "data": {"tag": "ENQUANTO O SENHOR ESTEVE FORA", "source": title_source, "rows": linhas(d["items"])}}


def linhas(items: list[dict], maximo: int = 8) -> list[dict]:
    """O que não cabe no cartão é dito em número: antes sumia sem aviso."""
    if len(items) <= maximo:
        return items or [{"label": "✓", "value": "nada importante"}]
    return items[:maximo - 1] + [{"label": "＋", "value": f"mais {len(items) - maximo + 1} no histórico"}]


def window(now_ts: Optional[float] = None) -> tuple[float, str]:
    """Desde quando contar: o resumo que ficou guardado, a ausência em curso, a última (se acabou há menos de 30 min) ou as
    últimas 2 horas."""
    now_ts = now_ts or time.time()
    g = _state["esperando"] or _state["guardado"]
    if g and now_ts - g[1] <= GUARDADO_S:
        return g[0], f"desde {_quando(g[0])}"
    if _state["away_since"]:
        return _state["away_since"], f"fora há {_fmt_minutes(now_ts - _state['away_since'])}"
    last = _state["last_away"]
    if last and now_ts - last[1] <= 1800:
        return last[0], f"{_fmt_minutes(last[1] - last[0])} fora"
    return now_ts - DEFAULT_WINDOW_H * 3600, f"últimas {DEFAULT_WINDOW_H} horas"


# ------------------------------------------------------------------ o tempo desligado
_SONHA = re.compile(r"^(?:jarvis\s+)?(?:e\s+)?(?:voce|vc)\s+(?:sonha|sonhou|dorme|dormiu)\b(?!.*\b(?:bem|tarde|cedo)\b)")
_DESLIGADO = re.compile(
    r"^(?:jarvis\s+)?(?:e\s+)?o\s+que\s+(?:(?:voce|vc)\s+)?(?:fez|faz|ficou\s+fazendo|andou\s+fazendo|aconteceu|rolou)\s+(?:enquanto|quando)\s+"
    r"(?:(?:eu\s+)?(?:te\s+)?desligo|(?:(?:a\s+maquina|o\s+pc|o\s+computador|voce|vc)\s+)?(?:estava|tava|esteve|ficou|fica|esta|ta)\s+(?:desligad[oa]|parad[oa]|suspens[oa]|dormindo))")


def _parse_desligado(norm: str, _o: str = "") -> Optional[dict]:
    n = (norm or "").strip()
    if _SONHA.match(n):
        return {"sonho": True}
    return {} if _DESLIGADO.match(n) else None


def _periodo(p: dict) -> str:
    """V9.6.3: "O PC ficou desligado" só até ele ligar; se o JARVIS só subiu depois, isso é dito à parte."""
    fim = p.get("religou") or p["fim"]
    causa = {"pc": "O PC ficou desligado", "suspenso": "O PC ficou suspenso"}.get(p["motivo"], "Fiquei fora do ar")
    texto = f"{causa} por {_fmt_minutes(fim - p['inicio'])}, até {_quando(fim)}"
    if p.get("religou"):
        texto += f", e eu só voltei a funcionar {_fmt_minutes(p['fim'] - fim)} depois"
    return texto


SO_DELE = "Isso eu só conto com a central liberada no perfil do dono, senhor."


@skill(
    name="enquanto_desligado",
    title="contar o que houve enquanto estava desligado",
    description=("Responde o que o JARVIS fez enquanto o PC estava desligado ou suspenso, e se ele sonha. A resposta é honesta: "
                 "desligado ele não faz nada; ao religar, confere o que ficou pendente."),
    permission=Permission.READ,
    timeout=10,
    parse=_parse_desligado,
    params={"type": "object", "properties": {"sonho": {"type": "boolean"}}},
    examples=["o que você fez enquanto a máquina estava desligada?", "você sonha quando eu desligo?"],
)
def enquanto_desligado(ctx: SkillContext, sonho: bool = False) -> SkillResult:
    from modules import ausencia

    if not _so_ele():  # o motor já barra visita e Modo Família; o perfil de outra pessoa passava
        return SkillResult(ok=False, speech=SO_DELE)
    nada = ("Não, senhor. Desligado eu não sonho nem trabalho; o máximo que conto são os bits que ficaram no lugar." if sonho
            else "Nada, senhor. Desligado eu não ouço, não vigio e não aviso.")
    p = ausencia.ultimo_parado()
    if not p:
        return SkillResult(speech=nada + ("" if sonho else " E não fiquei desligado nas últimas 24 horas."))
    d = pendente(p["inicio"], p["fim"])
    depois = d["speech"] or "Ao voltar, conferi e não ficou nada pendente."
    return SkillResult(speech=f"{nada} {_periodo(p)}. {depois}", cards=[_card(_periodo(p), d)], data={"count": d["count"]})


# ------------------------------------------------------------------ voz
@skill(
    name="o_que_perdi",
    title="o que eu perdi",
    description=("Resume o que aconteceu enquanto o usuário esteve longe do PC (ou nas últimas 2 horas): timers que "
                 "terminaram, lembretes, avisos, rotinas, notificações e o próximo compromisso."),
    permission=Permission.READ,
    timeout=10,
    triggers=[r"^(?:jarvis\s+)?o que (?:eu )?perdi\b",
              r"^(?:jarvis\s+)?o que (?:aconteceu|rolou) (?:enquanto|quando) eu (?:estava|tava|tive|fiquei|sai)",
              r"^(?:jarvis\s+)?(?:me )?(?:poe|ponha|deixa) (?:a par|por dentro)\b",
              r"^(?:jarvis\s+)?(?:alguma|teve alguma) novidade (?:enquanto|quando) eu"],
    params={"type": "object", "properties": {}},
    examples=["o que eu perdi?", "o que aconteceu enquanto eu estava fora?"],
)
def o_que_perdi(ctx: SkillContext) -> SkillResult:
    if not _so_ele():
        return SkillResult(ok=False, speech=SO_DELE)
    since_ts, label = window()
    try:
        d = contar_agora(since_ts)
    except Exception:  # noqa: BLE001
        log.exception("Falha ao montar o resumo do que o senhor perdeu")
        return SkillResult(ok=False, speech="Não consegui montar o resumo agora, senhor. Tento de novo em instantes.")
    speech = d["speech"] or "Nada importante enquanto o senhor esteve fora, senhor."
    return SkillResult(speech=speech, cards=[_card(label, d)], data={"count": d["count"]})


def _parse_toggle(norm: str, _o: str = "") -> Optional[dict]:
    m = re.match(r"^(?:jarvis\s+)?(liga|ligue|ativa|ative|desliga|desligue|desativa|desative)\s+o\s+resumo\s+"
                 r"(?:da volta|de quando eu volto|do que eu perdi)$", (norm or "").strip())
    if not m:
        return None
    return {"ligar": not m.group(1).startswith("des")}


@skill(
    name="resumo_da_volta",
    title="o resumo da volta",
    description="Liga ou desliga o resumo automático que o JARVIS fala quando o usuário volta ao PC.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_toggle,
    params={"type": "object", "properties": {"ligar": {"type": "boolean"}}, "required": ["ligar"]},
    examples=["desliga o resumo da volta"],
)
def resumo_da_volta(ctx: SkillContext, ligar: bool) -> SkillResult:
    from modules import prefs

    prefs.update({"o_que_perdi_auto": bool(ligar)})
    return SkillResult(speech="Certo, senhor. Quando o senhor voltar, eu conto o que aconteceu." if ligar
                       else "Certo, senhor. Não falo mais o resumo quando o senhor volta; é só perguntar o que perdeu.")


# ------------------------------------------------------------------ serviço: perceber a ausência
def _idle_seconds() -> float:
    from skills.tempo_de_tela import idle_seconds

    return idle_seconds()


def step(now_ts: float, idle_s: float, locked: bool) -> Optional[tuple[float, float]]:
    """Atualiza o estado. Devolve (início, fim) quando o senhor volta depois de MIN_AWAY_S, senão None."""
    if _state["away_since"] is None:
        if locked:
            _state["away_since"] = now_ts
        elif idle_s >= IDLE_AWAY_S:
            _state["away_since"] = now_ts - idle_s
        return None
    if locked or idle_s > BACK_IDLE_S:
        return None
    start = _state["away_since"]
    end = now_ts - idle_s
    _state["away_since"] = None
    _state["last_away"] = (start, end)
    return (start, end) if end - start >= MIN_AWAY_S else None


def merge_held(d: dict, held: list[dict]) -> dict:
    """V9.6.2: junta ao resumo os avisos guardados com a central travada que ele ainda não tem (a escalação, por
    exemplo, não é "trigger"). Sem resumo (volta curta), o resultado é só com eles."""
    known = {r["value"] for r in d["items"]}
    extra = [h for h in held if h["text"] not in known]
    if not extra:
        return d
    rows = [{"label": "🔔 Aviso", "value": h["text"]} for h in extra] + d["items"]
    first = extra[-1]["text"].rstrip(".") + "."  # o mais novo
    if len(extra) > 1:
        first = f"{len(extra)} avisos. O último: {first}"
    speech = " ".join(x for x in (first, d["speech"]) if x)
    return {**d, "items": rows, "count": d["count"] + len(extra), "speech": speech,
            "cards": [h["card"] for h in extra if h.get("card")]}


def montar(desde: float, novo: Novo = _tudo, held: Iterable[dict] = ()) -> dict:
    """V9.6.3: o resumo inteiro. Se o JARVIS ficou parado no período, começa pelo que ficou esperando e diz que não
    acompanhou; o lembrete que venceu nesse tempo não aparece de novo como "tocou"."""
    from modules import ausencia

    p = ausencia.ultimo_parado()
    if not p or p["fim"] < desde:
        return merge_held(digest(datetime.fromtimestamp(desde), novo=novo), list(held))
    extra = pendente(p["inicio"], p["fim"], novo)
    ditos = set(extra["ids"])
    d = merge_held(digest(datetime.fromtimestamp(desde), novo=lambda i: i not in ditos and novo(i)), list(held))
    parado = {"label": "⏻ Parado", "value": _periodo(p) + ". Não acompanhei nada nesse tempo."}
    speech = " ".join(x for x in (_periodo(p) + ".", extra["speech"], d["speech"]) if x)
    return {**d, "items": [parado, *extra["items"], *d["items"]], "count": d["count"] + extra["count"], "speech": speech,
            "ids": extra["ids"] + d["ids"]}


def contar_agora(desde: float) -> dict:
    """O senhor perguntou (ou disse "cheguei"): conta tudo, e a volta que esperava não repete."""
    from modules import ausencia

    d = montar(desde)
    ausencia.contar(d["ids"])
    _state.update(esperando=None, guardado=None)
    return d


async def _entregar(evento: dict, fala: str) -> bool:
    """Tela e voz. True se chegou a pelo menos uma das duas: só então o resumo conta como dito."""
    from core import runtime, speech
    from modules import access

    telas = await runtime.manager.broadcast(evento)
    await asyncio.sleep(3)  # deixa terminar o "acesso liberado"
    if access.is_restricted():  # travou nesses segundos: nada pessoal em voz
        return telas != 0
    return await speech.say_quietly(fala) is not False or telas != 0


async def _welcome_back(start: float, end: float, held: Optional[list[dict]] = None) -> bool:
    """Conta a volta. False = não era hora ou não chegou a ninguém: quem chamou guarda e tenta de novo."""
    from core import session
    from modules import atencao, ausencia

    if not _so_ele() or session.busy or await asyncio.to_thread(atencao.contexto) in ESPERAM | CALADOS:
        return False
    novo = await asyncio.to_thread(ausencia.so_novo)
    d = await asyncio.to_thread(montar, start, novo, held or [])
    if not d["count"]:
        log.info("Volta depois de %s: nada para contar.", _fmt_minutes(end - start))
        return True
    if time.time() - end > ESPERA_MAX_S and not held:
        # antes, o resumo que esperou demais era jogado fora sem o senhor saber
        n = d["count"]
        texto = (f"Senhor, guardei o resumo de quando o senhor esteve fora: {n} {'novidade' if n == 1 else 'novidades'}. "
                 "Para ouvir, pergunte o que eu perdi.")
        if not await _entregar({"type": "response", "text": texto, "local": True}, texto):
            return False
        _state["guardado"] = (start, end)
        return True
    if not await _entregar({"type": "response", "text": d["speech"], "local": True,
                            "cards": [_card(f"{_fmt_minutes(end - start)} fora", d)] + d.get("cards", [])},
                           f"Bem-vindo de volta, senhor. {d['speech']}"):
        return False
    await asyncio.to_thread(ausencia.contar, d["ids"])
    return True


def _contar_held(held: list[dict]) -> None:
    """Os avisos já mostrados não voltam no resumo que ainda está esperando."""
    from modules import ausencia

    textos = {h["text"] for h in held}
    ausencia.contar([_ident(e) for e in _events_since(datetime.now() - timedelta(days=1))
                     if e.get("kind") == "trigger" and e.get("detail") in textos])


async def _show_held(held: list[dict]) -> bool:
    """Os avisos guardados com a central travada, ao liberar: cartão na tela e uma frase (fora do silêncio)."""
    from core import runtime, speech
    from modules import atencao, prefs, triggers

    d = merge_held({"items": [], "count": 0, "speech": ""}, held)
    if not d["count"]:
        return True
    telas = await runtime.manager.broadcast({"type": "response", "text": d["speech"], "local": True, "cards": [
        {"type": "skill", "data": {"tag": "ENQUANTO A CENTRAL ESTAVA TRAVADA", "source": "avisos", "rows": linhas(d["items"])}}]
        + d.get("cards", [])})
    if telas != 0:
        await asyncio.to_thread(_contar_held, held)
    if (prefs.is_silent_mode() or triggers.is_quiet(datetime.now(triggers.SP_TZ))
            or await asyncio.to_thread(atencao.contexto) in CALADOS):
        return telas != 0
    await asyncio.sleep(3)  # deixa terminar o "acesso liberado"
    if telas == 0:  # sem tela, só conta se a voz sair
        if await speech.say_quietly(f"Senhor, enquanto a central estava travada: {d['speech']}") is False:
            return False
        await asyncio.to_thread(_contar_held, held)
        return True
    runtime.track(speech.say_quietly(f"Senhor, enquanto a central estava travada: {d['speech']}"))
    return True


async def _voltou_a_rodar(parado: Optional[dict]) -> None:
    """O JARVIS ficou desligado (ou o PC suspenso) tempo bastante: a próxima volta do senhor conta isso, uma vez."""
    if parado and parado["fim"] - parado["inicio"] >= MIN_AWAY_S:
        antes = _state["esperando"]
        _state["esperando"] = (min(parado["inicio"], antes[0]) if antes else parado["inicio"], parado["fim"])


@service("presenca")
async def presenca_loop() -> None:
    from core import session, watchers
    from modules import access, atencao, ausencia, modo_gamer, prefs

    try:
        await _voltou_a_rodar(await asyncio.to_thread(ausencia.bater))
    except Exception:  # noqa: BLE001 - sem o horário anterior, o resto funciona
        log.exception("Não consegui ver quanto tempo fiquei desligado")
    while True:
        await asyncio.sleep(INTERVAL_S)
        try:
            await _voltou_a_rodar(await asyncio.to_thread(ausencia.bater))
            gamer = await asyncio.to_thread(modo_gamer.ligado)
            # V9.6.3: com controle, o Windows acha que o PC está parado: no Modo Gamer ele conta como presente
            idle = 0 if gamer else await asyncio.to_thread(_idle_seconds)
            locked = access.is_restricted()
            back = step(time.time(), idle, locked and not gamer)
            # V9.6.3: no jogo ou gravando, o resumo e os avisos guardados esperam a hora boa; no foco, no silêncio e à
            # noite, só o resumo espera (ele é falado), e os avisos guardados aparecem na tela
            ctx = await asyncio.to_thread(atencao.contexto)
            espera = locked or gamer or ctx in ESPERAM
            guardada = _state["esperando"]
            if guardada and back:
                back = (min(guardada[0], back[0]), back[1])
            volta = back or guardada
            if not (await asyncio.to_thread(prefs.get_all)).get("o_que_perdi_auto", True):
                volta = None
            _state["esperando"] = volta
            if espera or time.time() < _state["tentar"]:  # a última entrega falhou: tudo espera um minuto
                continue
            pronta = (volta and (back or idle <= BACK_IDLE_S) and ctx not in CALADOS and not session.busy
                      and _so_ele())
            held = watchers.take_held()  # V9.6.2: avisos que chegaram com a central travada
            if held and not back and pronta and time.time() - volta[1] > ESPERA_MAX_S:
                pronta = False  # primeiro os avisos; o recado do resumo velho sai na próxima rodada
            if pronta:
                if await _welcome_back(*volta, held=held) is False:
                    _state["tentar"] = time.time() + TENTA_DE_NOVO_S
                    watchers.devolver_held(held)
                else:
                    _state["esperando"] = None
            elif held and await _show_held(held) is False:  # volta curta (ou resumo desligado ou esperando)
                _state["tentar"] = time.time() + TENTA_DE_NOVO_S
                watchers.devolver_held(held)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Erro no laço de presença (o que eu perdi)")
