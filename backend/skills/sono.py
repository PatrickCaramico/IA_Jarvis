"""Sono (V9.6.3, Fase B do roadmap de 17/12). Sem diagnóstico e sem julgamento.

- "que horas devo dormir?"  -> pega a hora de acordar (despertador de amanhã; sem ele, o primeiro compromisso menos
  1h30; sem nada, a hora de costume) e desconta as horas de sono desejadas e 15 min para pegar no sono.
- "quero dormir 7 horas por noite" / "eu costumo acordar às 7h"
- "liga o lembrete de dormir" / "desliga o lembrete de dormir": 30 min antes do horário-alvo, se o PC estiver em
  uso, um aviso só por noite. O "boa noite guiado" é o protocolo que já existia: "vou dormir".
- "dormi bem" / "dormi mal, energia 2" / "minha energia hoje é 4"   -> registro do dia
- "como foi meu sono essa semana?"                                   -> a semana, na tela do diário
V9.6.5: como ele dormiu é dado de saúde: vai para o diário cifrado (modules/diario_saude.py), a voz não repete e nada vai para IA,
log ou conversa. Em data/sono.json ficam só os ajustes (horas, hora de acordar e lembrete).
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import date, datetime, timedelta
from typing import Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, service, skill

log = logging.getLogger("jarvis.skills.sono")
_PATH = settings.DATA_DIR / "sono.json"
DEFAULT = {"horas": 8.0, "acordar": "07:00", "lembrete": False, "avisado": ""}
PEGAR_NO_SONO_MIN = 15
PREPARO_MIN = 90          # do acordar ao primeiro compromisso
LEMBRETE_ANTES_MIN = 30
IDLE_MAX_S = 10 * 60      # só lembra com o PC em uso


# ------------------------------------------------------------------ dados
def _load() -> dict:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError):
        log.exception("Sono: não consegui ler %s", _PATH.name)
        data = {}
    if not isinstance(data, dict):
        data = {}
    out = {**DEFAULT, **data}
    antigos = out.pop("registros", None)
    if isinstance(antigos, dict) and antigos:  # de antes da V9.6.5, em texto puro: vão para o diário cifrado, e só então saem daqui
        from modules import acoes, diario_saude

        try:
            ficam = diario_saude.trazer_sono(antigos)
        except Exception:  # noqa: BLE001 - diário fechado: ficam onde estão e tento na próxima leitura
            log.exception("Sono: não consegui levar os registros para o diário")
            out["registros"] = antigos
        else:
            if ficam:  # revisão do #266: o que não deu para trazer não é apagado
                out["registros"] = ficam
                if ficam != antigos:
                    log.warning("Sono: %d registro(s) antigo(s) ficaram no arquivo porque não consegui ler.", len(ficam))
            if ficam != antigos:
                _save(out)
                acoes.esquecer_copias({_PATH.name})
    return out


def _save(data: dict) -> None:
    safe_io.write_json(_PATH, data)


def _hora_fala(hhmm: str) -> str:
    h, m = hhmm.split(":")
    return f"{int(h)}h" + (m if m != "00" else "")


def _horas_fala(h: float) -> str:
    inteiro = int(h)
    return f"{inteiro} horas" + (" e meia" if h - inteiro >= 0.5 else "")


# ------------------------------------------------------------------ horário-alvo
def _dia_alvo(agora: datetime) -> date:
    """De madrugada (antes das 5h), "amanhã" ainda é hoje."""
    return agora.date() if agora.hour < 5 else agora.date() + timedelta(days=1)


def acordar_em(agora: datetime, padrao: str) -> tuple[str, str]:
    """(HH:MM, motivo) da hora de acordar no próximo dia: despertador, primeiro compromisso ou a hora de costume."""
    dia = _dia_alvo(agora).isoformat()
    try:
        from modules import alarms

        alarm = next((a for a in alarms.list_alarms() if str(a.get("proximo", "")).startswith(dia)), None)
        if alarm and re.fullmatch(r"\d{2}:\d{2}", str(alarm.get("hora", ""))):
            return alarm["hora"], "o despertador"
    except Exception:  # noqa: BLE001
        log.exception("Sono: não consegui ler os despertadores")
    primeiro = None
    try:
        from modules import calendar_hub

        if calendar_hub.connected():
            evs = [e for e in calendar_hub.upcoming_events(days=2, limit=15)
                   if (e.get("start") or "").startswith(dia) and len(e.get("start") or "") >= 16]
            if evs:
                primeiro = (evs[0]["start"][11:16], evs[0].get("title") or "compromisso")
    except Exception:  # noqa: BLE001
        log.exception("Sono: não consegui ler a agenda")
    if not primeiro:
        try:
            from modules import reminders

            rs = sorted((r for r in reminders.get_reminders(only_pending=True)
                         if str(r.get("data_hora", "")).startswith(dia)), key=lambda r: r["data_hora"])
            if rs:
                primeiro = (rs[0]["data_hora"][11:16], rs[0].get("texto") or "lembrete")
        except Exception:  # noqa: BLE001
            log.exception("Sono: não consegui ler os lembretes")
    if primeiro:
        h, m = (int(x) for x in primeiro[0].split(":"))
        t = datetime(2000, 1, 1, h, m) - timedelta(minutes=PREPARO_MIN)
        cedo = min(t.strftime("%H:%M"), padrao) if t.day == 1 else padrao
        if cedo != padrao:
            return cedo, f"{primeiro[1]} às {_hora_fala(primeiro[0])}"
    return padrao, "a hora de costume"


def horario_alvo(acordar: str, horas: float) -> str:
    h, m = (int(x) for x in acordar.split(":"))
    t = datetime(2000, 1, 2, h, m) - timedelta(hours=horas, minutes=PEGAR_NO_SONO_MIN)
    return t.strftime("%H:%M")


def _falta(alvo: str, agora: datetime) -> Optional[int]:
    """Minutos até o horário-alvo (None se já passou mais de 3 h)."""
    h, m = (int(x) for x in alvo.split(":"))
    t = agora.replace(hour=h, minute=m, second=0, microsecond=0)
    if t < agora - timedelta(hours=3):
        t += timedelta(days=1)
    diff = int((t - agora).total_seconds() // 60)
    return diff if diff > -180 else None


@skill(
    name="sono_horario",
    title="calcular a hora de dormir",
    description="Calcula a hora ideal de deitar hoje pela hora de acordar amanhã (despertador ou primeiro compromisso) "
                "e as horas de sono que o senhor quer.",
    permission=Permission.READ,
    timeout=12,
    triggers=[r"^(?:jarvis\s+)?(?:que\s+horas|a\s+que\s+horas|quando)\s+(?:eu\s+)?(?:devo|tenho\s+que|preciso|deveria)\s+"
              r"(?:ir\s+)?(?:dormir|deitar)(?:\s+hoje)?$",
              r"^(?:jarvis\s+)?(?:qual\s+)?(?:e\s+)?(?:o\s+)?(?:meu\s+)?horario\s+(?:ideal\s+)?(?:de|pra|para)\s+"
              r"(?:eu\s+)?(?:dormir|deitar)(?:\s+hoje)?$"],
    examples=["que horas devo dormir?", "qual o horário ideal pra dormir hoje?"],
)
def sono_horario(ctx: SkillContext) -> SkillResult:
    agora = datetime.now()
    data = _load()
    acordar, motivo = acordar_em(agora, data["acordar"])
    alvo = horario_alvo(acordar, float(data["horas"]))
    falta = _falta(alvo, agora)
    quando = ""
    if falta is not None and 0 < falta <= 120:
        quando = f" Faltam uns {falta} minutos."
    elif falta is not None and falta <= 0:
        quando = " Já passou um pouco; quanto antes, melhor."
    fala = (f"Para acordar às {_hora_fala(acordar)}, por causa de {motivo}, com {_horas_fala(float(data['horas']))} "
            f"de sono, o ideal é deitar às {_hora_fala(alvo)}, senhor.{quando}")
    card = {"type": "skill", "data": {"tag": "SONO", "source": "horário-alvo", "rows": [
        {"label": "Deitar", "value": alvo}, {"label": "Acordar", "value": f"{acordar} ({motivo})"},
        {"label": "Sono", "value": _horas_fala(float(data["horas"]))}]}}
    return SkillResult(speech=fala, cards=[card])


# ------------------------------------------------------------------ preferências
def _parse_config(norm: str, original: str) -> Optional[dict]:
    m = re.match(r"^(?:jarvis\s+)?(?:eu\s+)?(?:quero|preciso|gosto\s+de)\s+dormir\s+(?P<h>\d{1,2})(?:\s+(?:horas?|h))?"
                 r"(?P<meia>\s+e\s+meia)?(?:\s+por\s+noite)?$", norm)
    if m:
        h = int(m.group("h")) + (0.5 if m.group("meia") else 0)
        return {"horas": h} if 4 <= h <= 12 else None
    m = re.match(r"^(?:jarvis\s+)?(?:eu\s+)?(?:costumo\s+acordar|acordo(?:\s+sempre)?|normalmente\s+acordo)\s+as\s+"
                 r"(?P<h>\d{1,2})(?:\s*(?:h|horas?))?(?:\s*(?P<m>\d{2}))?$", norm)
    if m:
        h, mi = int(m.group("h")), int(m.group("m") or 0)
        return {"acordar": f"{h:02d}:{mi:02d}"} if h <= 23 and mi <= 59 else None
    m = re.match(r"^(?:jarvis\s+)?(?P<acao>liga|ligue|ativa|ative|desliga|desligue|desativa|desative)\s+o\s+"
                 r"lembrete\s+(?:de|pra|para)\s+dormir$", norm)
    if m:
        return {"lembrete": not m.group("acao").startswith("des")}
    return None


@skill(
    name="sono_config",
    title="ajustar o sono",
    description="Ajusta as horas de sono desejadas, a hora de acordar de costume e o lembrete de ir dormir.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_config,
    params={"type": "object", "properties": {
        "horas": {"type": "number", "minimum": 4, "maximum": 12},
        "acordar": {"type": "string", "pattern": r"^\d{2}:\d{2}$"},
        "lembrete": {"type": "boolean"}}},
    examples=["quero dormir 7 horas por noite", "eu costumo acordar às 7h", "liga o lembrete de dormir"],
)
def sono_config(ctx: SkillContext, horas: Optional[float] = None, acordar: str = "",
                lembrete: Optional[bool] = None) -> SkillResult:
    data = _load()
    if horas is not None:
        data["horas"] = float(horas)
        fala = f"Combinado, senhor: {_horas_fala(float(horas))} de sono por noite."
    elif acordar:
        data["acordar"] = acordar
        fala = f"Anotado, senhor: quando não houver despertador nem compromisso cedo, conto com o acordar às {_hora_fala(acordar)}."
    elif lembrete is not None:
        data["lembrete"] = bool(lembrete)
        fala = (f"Lembrete de dormir ligado, senhor. Aviso {LEMBRETE_ANTES_MIN} minutos antes do horário ideal, se "
                "o PC estiver em uso." if lembrete else "Lembrete de dormir desligado, senhor.")
    else:
        return SkillResult(ok=False, speech="Não entendi o que ajustar no sono, senhor.")
    _save(data)
    return SkillResult(speech=fala)


# ------------------------------------------------------------------ registro ao acordar (V9.6.5: no diário cifrado)
def _parse_registro(norm: str, original: str) -> Optional[dict]:
    from modules import diario_saude as ds

    achou = ds.sono_na_frase(original, solto=True)
    if not (achou or ds.fala_de_sono(original)) or ds.checkin_aberto() in {"sono", "ontem", "confirmar"}:
        return None  # com a pergunta da manhã aberta, a resposta é dela
    return {} if "?" in original else achou  # com "?", não tenho certeza de que ele quer anotar: fica privado e digo como anotar


@skill(
    name="sono_registro",
    title="registrar como dormiu",
    description="Registra como o senhor dormiu (bem, mal, mais ou menos) e a energia de 1 a 5 do dia.",
    permission=Permission.ACTION,
    timeout=8,
    llm=False,
    sensivel=True,
    parse=_parse_registro,
    params={"type": "object", "properties": {
        "sono": {"type": "string", "enum": ["muito bem", "bem", "mais ou menos", "mal", "muito mal"]},
        "energia": {"type": "integer", "minimum": 1, "maximum": 5}}},
    examples=["dormi bem", "dormi mal, energia 2", "minha energia hoje é 4"],
)
async def sono_registro(ctx: SkillContext, sono: str = "", energia: Optional[int] = None) -> SkillResult:
    from modules import diario_saude as ds
    from skills import diario_saude as diario

    if ds.com_visita():
        return SkillResult(ok=False, speech=diario.SO_SEU)
    if not sono and energia is None:
        return SkillResult(ok=False, speech="Isso fica só entre nós, senhor. Para anotar a noite, diga, por exemplo: dormi bem, energia 4.")
    await asyncio.to_thread(ds.anotar_sono, sono, energia)
    await diario.avisar_tela()
    if ds.sobrou(ctx.message):  # 2ª revisão do #270: "anotado" fazia parecer que o resto da frase também entrou
        o_que = " e ".join([*(["a noite"] if sono else []), *(["a energia"] if energia is not None else [])])
        return SkillResult(speech=f"Anotei só {o_que}, senhor. Para guardar o resto, diga: abre o check-in.")
    return SkillResult(speech="Anotado no seu diário, senhor.")


@skill(
    name="sono_semana",
    title="ver como foi o sono",
    description="Mostra na tela do diário como o senhor dormiu na semana.",
    permission=Permission.READ,
    timeout=5,
    llm=False,
    sensivel=True,
    triggers=[r"^(?:jarvis\s+)?como\s+(?:foi|esta|anda)\s+(?:o\s+)?meu\s+sono(?:\s+(?:essa|esta|na)\s+semana)?$",
              r"^(?:jarvis\s+)?como\s+(?:eu\s+)?(?:estou|ando|tenho)\s+dormi(?:ndo|do)$",
              r"^(?:jarvis\s+)?(?:resumo|historico)\s+do\s+(?:meu\s+)?sono$"],
    examples=["como foi meu sono essa semana?", "como eu estou dormindo?"],
)
async def sono_semana(ctx: SkillContext) -> SkillResult:
    from modules import diario_saude as ds
    from skills import diario_saude as diario

    if ds.com_visita():
        return SkillResult(ok=False, speech=diario.SO_SEU)
    await diario.avisar_tela("semana")
    return SkillResult(speech="Está na tela, senhor.")


# ------------------------------------------------------------------ lembrete de dormir
def lembrete_devido(data: dict, agora: datetime, alvo: str, acordar: str) -> Optional[str]:
    if not data.get("lembrete"):
        return None
    noite = (agora - timedelta(hours=12)).date().isoformat()  # a "noite" vai do meio-dia ao meio-dia
    if data.get("avisado") == noite:
        return None
    falta = _falta(alvo, agora)
    if falta is None or not 0 <= falta <= LEMBRETE_ANTES_MIN:
        return None
    return (f"Senhor, para acordar às {_hora_fala(acordar)} com {_horas_fala(float(data['horas']))} de sono, o ideal "
            f"é deitar às {_hora_fala(alvo)}. Quando for, diga \"vou dormir\".")


@service("lembrete_dormir")
async def lembrete_dormir() -> None:
    from core import watchers
    from skills.tempo_de_tela import idle_seconds

    while True:
        try:
            data = await asyncio.to_thread(_load)
            if data.get("lembrete"):
                agora = datetime.now()
                acordar, _motivo = await asyncio.to_thread(acordar_em, agora, data["acordar"])
                alvo = horario_alvo(acordar, float(data["horas"]))
                texto = lembrete_devido(data, agora, alvo, acordar)
                if texto and await asyncio.to_thread(idle_seconds) < IDLE_MAX_S:
                    data["avisado"] = (agora - timedelta(hours=12)).date().isoformat()
                    await asyncio.to_thread(_save, data)
                    await watchers.deliver_alert("sono", texto)
        except Exception:  # noqa: BLE001
            log.exception("Sono: o laço do lembrete falhou")
        await asyncio.sleep(300)
