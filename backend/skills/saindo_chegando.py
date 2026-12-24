"""V9.6.2: saindo de casa / chegando (roadmap, Fase A dos itens do dia a dia).

"Jarvis, tô saindo": o checklist de saída (chaves, carteira, celular; o guarda-chuva entra sozinho quando a chance de
chuva passa de 40%), o próximo compromisso de hoje, a lista de compras e o clima no cartão; pausa a música (guardando
o ponto) e bloqueia o computador. "Cheguei": o resumo do que aconteceu enquanto o senhor esteve fora (o mesmo do "o
que eu perdi?") e, se havia música tocando na saída, pergunta se volta a tocar ("sim" retoma do mesmo ponto).

Antes, "estou saindo" era só o protocolo antigo (clima, lista de compras, pausar e bloquear), sem checklist, sem o
próximo compromisso e sem nada na volta. Se o senhor personalizou o protocolo "saindo" em Configurações, ele continua
valendo: esta skill sai da frente.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime
from typing import Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, skill

log = logging.getLogger("jarvis.skills.saindo_chegando")

_PATH = settings.DATA_DIR / "saida.json"
CHECKLIST_PADRAO = ["chaves", "carteira", "celular"]
MAX_ITENS = 10
CHUVA_MIN = 40  # % de chance de chuva para lembrar o guarda-chuva
VOLTA_MAX_H = 24  # depois disso, a saída é antiga demais para contar como "enquanto esteve fora"
TRAVA_ATRASO_S = 9  # bloqueia o computador depois da fala começar


# ------------------------------------------------------------------ estado
def _load() -> dict:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict) -> None:
    safe_io.write_json(_PATH, data)


def checklist() -> list[str]:
    items = _load().get("checklist")
    if not isinstance(items, list):
        return list(CHECKLIST_PADRAO)
    return [str(i) for i in items if str(i).strip()][:MAX_ITENS]


def _join(items: list[str]) -> str:
    if not items:
        return ""
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " e " + items[-1]


# ------------------------------------------------------------------ peças da saída
def _chuva_hoje() -> Optional[int]:
    from modules import tools

    res = tools._fetch_weather(settings.WEATHER_CITY)  # noqa: SLF001 - mesmo clima do briefing e do protocolo
    if not res:
        return None
    rain = ((res.get("data") or {}).get("daily") or {}).get("precipitation_probability_max") or [None]
    return int(rain[0]) if rain[0] is not None else None


def _agora() -> datetime:
    return datetime.now()


def proximo_compromisso(now: Optional[datetime] = None) -> Optional[tuple[datetime, str]]:
    """O próximo compromisso de hoje (agenda ou lembrete), do agora até a meia-noite."""
    from modules import calendar_hub, reminders

    now = now or _agora()
    fim = now.replace(hour=23, minute=59, second=59)
    found: list[tuple[datetime, str]] = []
    try:
        if calendar_hub.connected():
            for e in calendar_hub.upcoming_events(days=1, limit=8):
                if e.get("all_day"):
                    continue
                try:
                    start = datetime.fromisoformat((e.get("start") or "")[:19])
                except ValueError:
                    continue
                if now <= start <= fim:
                    found.append((start, e.get("title") or "compromisso"))
    except Exception:  # noqa: BLE001 - a agenda fora do ar não impede a saída
        log.warning("Agenda indisponível para a saída", exc_info=True)
    for r in reminders.get_reminders(only_pending=True):
        try:
            when = datetime.fromisoformat(r.get("data_hora", "")[:19])
        except ValueError:
            continue
        if now <= when <= fim:
            found.append((when, r.get("texto") or "lembrete"))
    return min(found) if found else None


def _pausa_musica() -> Optional[dict]:
    """Pausa o Spotify se estiver tocando e devolve o ponto, para retomar na volta."""
    from modules import spotify

    if not spotify.connected():
        return None
    snap = spotify.playback_snapshot()
    if snap:
        spotify.pause()
    return snap


async def _trava_depois(delay: float) -> None:
    from modules import system_control

    await asyncio.sleep(delay)
    try:
        await asyncio.to_thread(system_control._lock_screen)  # noqa: SLF001 - o mesmo bloqueio do protocolo
    except Exception:  # noqa: BLE001
        log.exception("Não consegui bloquear o computador na saída")


def _protocolo_personalizado() -> bool:
    """O senhor mudou o protocolo "saindo" em Configurações? Então ele vale, e esta skill não captura a frase."""
    from modules import prefs, protocols

    user = (prefs.get_all().get("protocols") or {}).get("saindo")
    return bool(user) and user.get("steps") != protocols.DEFAULT_PROTOCOLS["saindo"]["steps"]


# ------------------------------------------------------------------ voz: saindo
_SAINDO = re.compile(
    r"^(?:(?:ei|ok)\s+)?(?:jarvis\s+)?(?:(?:(?:eu\s+)?(?:to|tou|estou|ja\s+(?:to|estou))\s+saindo)"
    r"|(?:(?:eu\s+)?(?:vou|ja\s+vou)\s+sair)|saindo)(?:\s+de\s+casa)?(?:\s+agora)?(?:\s+jarvis)?$")


def _parse_saindo(norm: str, _original: str = "") -> Optional[dict]:
    if not _SAINDO.match((norm or "").strip()):
        return None
    return None if _protocolo_personalizado() else {}


@skill(
    name="saindo_de_casa",
    title="preparar a saída",
    description=("O usuário está saindo de casa: lembra o checklist (chaves, carteira, celular e guarda-chuva se for "
                 "chover), o próximo compromisso de hoje, pausa a música e bloqueia o computador."),
    permission=Permission.ACTION,
    timeout=15,
    parse=_parse_saindo,
    params={"type": "object", "properties": {}},
    examples=["tô saindo", "estou saindo de casa", "vou sair"],
)
async def saindo_de_casa(ctx: SkillContext) -> SkillResult:
    from modules import atencao, protocols

    itens = checklist()
    chuva = await _seguro(asyncio.to_thread(_chuva_hoje), "chuva")
    if chuva is not None and chuva >= CHUVA_MIN and "guarda-chuva" not in [i.lower() for i in itens]:
        itens = itens + ["guarda-chuva"]
    prox = await _seguro(asyncio.to_thread(proximo_compromisso), "agenda")
    clima = await _seguro(protocols._speak_step("weather_now"), "clima")  # noqa: SLF001
    compras = await _seguro(protocols._speak_step("shopping"), "compras")  # noqa: SLF001
    snap = await _seguro(asyncio.to_thread(_pausa_musica), "música")

    data = _load()
    data.update({"saiu_em": time.time(), "musica": snap or None})
    await asyncio.to_thread(_save, data)
    await asyncio.to_thread(atencao.marcar_fora, True)  # V9.6.3: os avisos vão para o celular e para o resumo

    falas = []
    if itens:
        levar = _join(itens)
        if "guarda-chuva" in itens and chuva is not None:
            levar += f", a chance de chuva hoje é de {chuva}%"
        falas.append(f"Antes de sair, senhor: {levar}.")
    if prox:
        falas.append(f"Próximo compromisso: {prox[1]}, às {prox[0].strftime('%H:%M')}.")
    falas.append(("Pausei a música e vou" if snap else "Vou") + " bloquear o computador. Até mais.")

    rows = [{"label": "🎒 Levar", "value": _join(itens) or "nada na lista"}]
    if clima:
        rows.append({"label": "🌦 Clima", "value": clima})
    if prox:
        rows.append({"label": "📅 A seguir", "value": f"{prox[1]}, às {prox[0].strftime('%H:%M')}"})
    if compras:
        rows.append({"label": "🛒 Compras", "value": compras.removeprefix("Na lista de compras: ").rstrip(".")})
    if snap:
        rows.append({"label": "⏸ Música", "value": f"{snap.get('title') or 'pausada'}: volto de onde parou"})
    card = {"type": "skill", "data": {"tag": "SAINDO DE CASA", "source": "checklist de saída", "rows": rows}}

    from core import runtime

    runtime.track(_trava_depois(TRAVA_ATRASO_S))
    return SkillResult(speech=" ".join(falas), cards=[card])


async def _seguro(coro, nome: str):
    """Uma peça que falha (clima, agenda, Spotify) não impede a saída: fica de fora e vai para o log."""
    try:
        return await coro
    except Exception:  # noqa: BLE001
        log.exception("Saída: não consegui %s", nome)
        return None


# ------------------------------------------------------------------ voz: chegando
_CHEGUEI = re.compile(
    r"^(?:(?:ei|ok)\s+)?(?:jarvis\s+)?(?:(?:ja\s+)?cheguei(?:\s+em\s+casa)?|(?:to|tou|estou|ja\s+(?:to|estou))\s+em\s+casa"
    r"|voltei(?:\s+(?:pra|para)\s+casa)?|(?:ja\s+)?estou\s+de\s+volta)(?:\s+jarvis)?$")


@skill(
    name="cheguei_em_casa",
    title="resumo da chegada",
    description=("O usuário chegou em casa: resume o que aconteceu enquanto esteve fora (timers, lembretes, avisos, "
                 "notificações e o próximo compromisso) e oferece voltar a música pausada na saída."),
    permission=Permission.READ,
    timeout=10,
    triggers=[_CHEGUEI.pattern],
    params={"type": "object", "properties": {}},
    examples=["cheguei", "cheguei em casa", "voltei", "tô em casa"],
)
def cheguei_em_casa(ctx: SkillContext) -> SkillResult:
    from modules import atencao
    from skills import o_que_perdi

    atencao.marcar_fora(False)  # V9.6.3: a central de atenção entrega em seguida o que segurou
    data = _load()
    now = time.time()
    saiu = data.get("saiu_em")
    if isinstance(saiu, (int, float)) and 0 < now - saiu <= VOLTA_MAX_H * 3600:
        since, fonte = saiu, f"fora por {o_que_perdi._fmt_minutes(now - saiu)}"  # noqa: SLF001
    else:
        since, fonte = o_que_perdi.window(now)
    # o histórico é do dono: no perfil de outra pessoa, só as boas-vindas
    d = {"items": [], "speech": ""} if not o_que_perdi._so_ele() else o_que_perdi.contar_agora(since)  # V9.6.3: inclui o tempo desligado, e a volta automática não repete
    falas = ["Bem-vindo de volta, senhor."]
    falas.append(d["speech"] or "Nada importante aconteceu enquanto esteve fora.")
    snap = data.get("musica")
    if snap and not ctx.remote:
        from core import confirm

        if confirm.pending() is None:
            confirm.offer("skill", {"name": "voltar_musica_da_saida", "args": {}, "origin": "chegada",
                                    "message": ctx.message})
            falas.append("Quer que eu volte a música de onde parou?")
    data.pop("saiu_em", None)
    _save(data)
    card = {"type": "skill", "data": {"tag": "BEM-VINDO DE VOLTA", "source": fonte, "rows": o_que_perdi.linhas(d["items"])}}
    return SkillResult(speech=" ".join(falas), cards=[card])


@skill(
    name="voltar_musica_da_saida",
    title="voltar a música",
    description="Volta a tocar, do mesmo ponto, a música que foi pausada quando o usuário saiu de casa.",
    permission=Permission.ACTION,
    timeout=10,
    llm=False,
    params={"type": "object", "properties": {}},
)
def voltar_musica_da_saida(ctx: SkillContext) -> SkillResult:
    from modules import spotify

    data = _load()
    snap = data.get("musica")
    if not snap:
        return SkillResult(speech="Não havia música pausada na saída, senhor.")
    if not spotify.connected():
        return SkillResult(speech="O Spotify não está conectado, senhor. Conecte em Configurações para eu retomar.")
    spotify.resume_snapshot(snap)
    data["musica"] = None
    _save(data)
    return SkillResult(speech="Pronto, senhor. A música voltou de onde parou.")


# ------------------------------------------------------------------ voz: o checklist
_CHECK = re.compile(
    r"^(?:jarvis\s+)?(?P<acao>adiciona|adicione|coloca|coloque|poe|ponha|inclui|inclua|tira|tire|remove|remova|"
    r"apaga|apague)\s+(?:o\s+|a\s+|os\s+|as\s+)?(?P<item>.+?)\s+(?:no|do|na|da)\s+(?:meu\s+)?checklist\s+"
    r"(?:de|da)\s+saida$")
_CHECK_VER = re.compile(r"^(?:jarvis\s+)?(?:qual|quais|o\s+que\s+tem)\s+(?:e\s+|sao\s+)?(?:no\s+)?(?:o\s+)?(?:meu\s+)?"
                        r"(?:checklist|itens?\s+do\s+checklist)\s+(?:de|da)\s+saida$")


def _parse_checklist(norm: str, _original: str = "") -> Optional[dict]:
    text = (norm or "").strip()
    if _CHECK_VER.match(text):
        return {"acao": "ver"}
    m = _CHECK.match(text)
    if not m:
        return None
    acao = "tirar" if m.group("acao").startswith(("tir", "rem", "apag")) else "adicionar"
    return {"acao": acao, "item": m.group("item").strip()}


@skill(
    name="checklist_de_saida",
    title="mudar o checklist de saída",
    description=("Mostra, adiciona ou tira itens do checklist de saída de casa (o que o JARVIS lembra de levar "
                 "quando o usuário diz que está saindo)."),
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_checklist,
    params={"type": "object",
            "properties": {"acao": {"type": "string", "enum": ["ver", "adicionar", "tirar"]},
                           "item": {"type": "string", "description": "O item (ex.: fone, crachá)."}},
            "required": ["acao"]},
    examples=["adiciona o fone no checklist de saída", "tira a carteira do checklist de saída",
              "qual é o meu checklist de saída"],
)
def checklist_de_saida(ctx: SkillContext, acao: str, item: str = "") -> SkillResult:
    itens = checklist()
    item = re.sub(r"\s+", " ", (item or "").strip(" .!?"))[:40]
    if acao == "ver" or not item:
        texto = _join(itens) or "nada"
        return SkillResult(speech=f"No checklist de saída: {texto}.", data={"itens": itens})
    data = _load()
    if acao == "adicionar":
        if item.lower() in [i.lower() for i in itens]:
            return SkillResult(speech=f"{item.capitalize()} já está no checklist de saída, senhor.")
        if len(itens) >= MAX_ITENS:
            return SkillResult(speech=f"O checklist já tem {MAX_ITENS} itens, senhor. Tire um antes de pôr outro.")
        data["checklist"] = itens + [item]
        _save(data)
        return SkillResult(speech=f"Pronto, senhor. {item.capitalize()} entrou no checklist de saída.")
    restantes = [i for i in itens if i.lower() != item.lower()]
    if len(restantes) == len(itens):
        return SkillResult(speech=f"{item.capitalize()} não está no checklist de saída, senhor.")
    data["checklist"] = restantes
    _save(data)
    return SkillResult(speech=f"Pronto, senhor. Tirei {item} do checklist de saída.")


def reset_for_tests() -> None:
    _PATH.unlink(missing_ok=True)

