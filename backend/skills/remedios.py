"""Corpo em dia (V9.6.3, Fase B do roadmap de 17/12): remédios com "já tomei" e pausas de tela. Sem diagnóstico.

Remédios:
- "tomo losartana todo dia às 8h" / "remédio vitamina D todo dia às 9 e às 21" / "me lembra de tomar ômega 3 todo dia às 13h"
- na hora: "Senhor, hora do remédio: losartana." e, se não marcar, mais um lembrete 30 minutos depois
- "já tomei" / "já tomei a losartana"   -> marca a dose mais próxima de agora
- "já tomei a losartana hoje?" / "tomei o remédio hoje?"
- "quais remédios eu tomo?"
- "para de lembrar da losartana"        -> pergunta antes
Pausas de tela (desligadas até o senhor pedir): "liga as pausas de tela" / "desliga as pausas". Com o PC em uso há
50 minutos seguidos (o teclado e o mouse sem parar mais que 5 min), sugere 5 minutos de pausa; uma vez por bloco.
Dado de saúde: fica só neste PC (data/remedios.json) e, com a central bloqueada, o aviso diz só que há um aviso.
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

log = logging.getLogger("jarvis.skills.remedios")
_PATH = settings.DATA_DIR / "remedios.json"
MAX_REMEDIOS = 20
REPETE_MIN = 30           # segundo lembrete, se não marcou
JANELA_MIN = 20           # o lembrete da hora vale até 20 min depois (PC dormindo, etc.)
TOMEI_JANELA_H = 4        # "já tomei" vale para a dose de até 4 h antes ou depois
PAUSA_USO_MIN = 50
PAUSA_IDLE_MIN = 5
_HISTORICO_DIAS = 60


def _norm(text: str) -> str:
    from modules.quick_replies import _norm as n

    return n(text or "")


# ------------------------------------------------------------------ dados
def _load() -> dict:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError):
        log.exception("Remédios: não consegui ler %s", _PATH.name)
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("remedios", [])
    data.setdefault("tomados", {})      # {"AAAA-MM-DD": ["<nome>|HH:MM", ...]}
    data.setdefault("avisados", {})     # {"AAAA-MM-DD": ["<nome>|HH:MM|1", ...]}
    data.setdefault("pausas", False)
    data["remedios"] = [r for r in data["remedios"] if isinstance(r, dict) and r.get("nome") and r.get("horas")]
    return data


def _save(data: dict) -> None:
    corte = (date.today() - timedelta(days=_HISTORICO_DIAS)).isoformat()
    for k in ("tomados", "avisados"):
        data[k] = {d: v for d, v in (data.get(k) or {}).items() if d >= corte}
    safe_io.write_json(_PATH, data)


def _find(data: dict, nome: str) -> Optional[dict]:
    want = re.sub(r"^(?:o|a|os|as|meu|minha)\s+", "", _norm(nome))
    want = re.sub(r"^(?:remedio|remedios|comprimido|capsula)\s+(?:d[oae]s?\s+)?", "", want).strip()
    if not want:
        return data["remedios"][0] if len(data["remedios"]) == 1 else None
    for r in data["remedios"]:
        if _norm(r["nome"]) == want:
            return r
    hits = [r for r in data["remedios"] if want in _norm(r["nome"]) or _norm(r["nome"]) in want]
    return hits[0] if len(hits) == 1 else None


def _junta(partes: list[str]) -> str:
    return partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " e " + partes[-1]


def _hora_fala(hhmm: str) -> str:
    h, m = hhmm.split(":")
    return f"{int(h)}h" + (m if m != "00" else "")


# ------------------------------------------------------------------ cadastro


def parse_horas(texto: str) -> list[str]:
    """'às 8h e às 20h', 'as 9 e as 21', 'às 8 30', '8h30' -> ['08:00', '20:00'] (ordenado, sem repetir)."""
    out = []
    for m in re.finditer(r"\bas\s+(\d{1,2})(?:\s*(?:h|horas?))?(?:\s*(\d{2})\b)?(?:\s+e\s+(\d{2})\b(?!\s*h))?", texto):
        h = int(m.group(1))
        mi = int(m.group(2) or m.group(3) or 0)
        if 0 <= h <= 23 and 0 <= mi <= 59:
            out.append(f"{h:02d}:{mi:02d}")
    return sorted(set(out))


_CAD = re.compile(r"^(?:jarvis\s+)?(?:(?:eu\s+)?tomo|tomar|(?:me\s+)?lembra(?:r)?\s+de\s+tomar|(?:me\s+)?lembre\s+de\s+tomar|"
                  r"(?:cadastra|anota|adiciona)\s+(?:o\s+)?remedio|remedio)\s+(?:o\s+|a\s+)?(?P<nome>.+?)\s+"
                  r"(?:todo\s+dia|todos\s+os\s+dias|diariamente)\s+(?P<horas>as\s+.+)$")


def parse_cadastro(norm: str, original: str) -> Optional[dict]:
    m = _CAD.match(norm)
    if not m:
        return None
    horas = parse_horas(m.group("horas"))
    if not horas:
        return None
    nome = _com_acento(m.group("nome"), original)
    return {"nome": nome[:40], "horas": horas[:6]}


def _com_acento(nome_norm: str, original: str) -> str:
    alvo = nome_norm.split()
    toks = re.findall(r"[\wÀ-ÿ]+", original or "")
    for i in range(len(toks)):
        if alvo and [_norm(t) for t in toks[i:i + len(alvo)]] == alvo:
            return " ".join(toks[i:i + len(alvo)])
    return nome_norm


@skill(
    name="remedio_cadastrar",
    title="cadastrar um remédio",
    description="Anota um remédio de uso diário com os horários, para lembrar na hora e registrar o 'já tomei'.",
    permission=Permission.ACTION,
    timeout=5,
    parse=parse_cadastro,
    params={"type": "object", "properties": {
        "nome": {"type": "string", "maxLength": 40},
        "horas": {"type": "array", "items": {"type": "string", "pattern": r"^\d{2}:\d{2}$"}, "minItems": 1, "maxItems": 6}},
        "required": ["nome", "horas"]},
    examples=["tomo losartana todo dia às 8h", "me lembra de tomar vitamina D todo dia às 9 e às 21"],
)
def remedio_cadastrar(ctx: SkillContext, nome: str, horas: list) -> SkillResult:
    data = _load()
    r = _find(data, nome)
    if r is None:
        if len(data["remedios"]) >= MAX_REMEDIOS:
            return SkillResult(ok=False, speech="Já tenho muitos remédios anotados, senhor.")
        r = {"nome": nome, "desde": date.today().isoformat()}
        data["remedios"].append(r)
    r["horas"] = sorted(set(horas))
    _save(data)
    return SkillResult(speech=f"Anotado, senhor: {r['nome']}, todo dia às {_junta([_hora_fala(h) for h in r['horas']])}. "
                              "Eu lembro na hora; quando tomar, diga \"já tomei\".", cards=[_card(data)])


# ------------------------------------------------------------------ doses
def doses_do_dia(data: dict, dia: date) -> list[tuple[dict, str]]:
    return sorted(((r, h) for r in data["remedios"] for h in r["horas"]), key=lambda x: x[1])


def _chave(r: dict, h: str) -> str:
    return f"{_norm(r['nome'])}|{h}"


def tomada(data: dict, dia: date, r: dict, h: str) -> bool:
    return _chave(r, h) in (data["tomados"].get(dia.isoformat()) or [])


def _card(data: dict, agora: Optional[datetime] = None) -> dict:
    agora = agora or datetime.now()
    rows = []
    for r, h in doses_do_dia(data, agora.date()):
        if tomada(data, agora.date(), r, h):
            st = "tomado ✓"
        elif h <= agora.strftime("%H:%M"):
            st = "pendente"
        else:
            st = "mais tarde"
        rows.append({"label": f"{h} · {r['nome']}", "value": st})
    return {"type": "skill", "data": {"tag": "REMÉDIOS DE HOJE", "source": f"{len(data['remedios'])} remédio(s)",
                                      "rows": rows or [{"label": "", "value": "Nenhum remédio anotado."}]}}


def _dose_para_marcar(data: dict, r: Optional[dict], agora: datetime) -> Optional[tuple[dict, str]]:
    """A dose ainda não tomada mais perto de agora (até 4 h antes ou depois)."""
    hoje = agora.date()
    melhor = None
    for rem, h in doses_do_dia(data, hoje):
        if r is not None and rem is not r:
            continue
        if tomada(data, hoje, rem, h):
            continue
        hh, mm = (int(x) for x in h.split(":"))
        diff = abs((agora - agora.replace(hour=hh, minute=mm, second=0, microsecond=0)).total_seconds())
        if diff <= TOMEI_JANELA_H * 3600 and (melhor is None or diff < melhor[0]):
            melhor = (diff, rem, h)
    return (melhor[1], melhor[2]) if melhor else None


def _parse_tomei(norm: str, original: str) -> Optional[dict]:
    m = re.match(r"^(?:jarvis\s+)?(?:ja\s+)?tomei(?:\s+(?:o\s+|a\s+|os\s+|as\s+|meu\s+|minha\s+)?(?P<nome>.+?))?$", norm)
    if not m:
        return None
    nome = (m.group("nome") or "").strip()
    if re.search(r"\bhoje\b", nome) or nome.endswith(" hoje"):
        return None  # "tomei o remédio hoje?" é pergunta (remedio_consultar)
    if re.match(r"^(?:agua|cafe|banho|cha|um\s+banho|sol|susto|chuva|uma\s+decisao)\b", nome):
        return None  # "tomei água" fica com a hidratação
    data = _load()
    if not data["remedios"]:
        return None
    if nome and not _find(data, nome):
        return None
    return {"nome": nome}


@skill(
    name="remedio_tomei",
    title="marcar remédio tomado",
    description="Marca como tomada a dose de remédio mais próxima de agora (ou a do remédio dito).",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_tomei,
    params={"type": "object", "properties": {"nome": {"type": "string"}}},
    examples=["já tomei", "já tomei a losartana"],
)
def remedio_tomei(ctx: SkillContext, nome: str = "") -> SkillResult:
    agora = datetime.now()
    data = _load()
    r = _find(data, nome) if nome else None
    if nome and r is None:
        return SkillResult(ok=False, speech=f"Não tenho {nome} anotado, senhor.")
    dose = _dose_para_marcar(data, r, agora)
    if not dose:
        alvo = f" de {r['nome']}" if r else ""
        return SkillResult(speech=f"Não há dose{alvo} pendente perto deste horário, senhor.", cards=[_card(data, agora)])
    rem, h = dose
    data["tomados"].setdefault(agora.date().isoformat(), []).append(_chave(rem, h))
    _save(data)
    return SkillResult(speech=f"Anotado, senhor: {rem['nome']} das {_hora_fala(h)} tomado.", cards=[_card(data, agora)])


@skill(
    name="remedio_consultar",
    title="consultar os remédios",
    description="Diz se o senhor já tomou os remédios de hoje e quais remédios estão anotados.",
    permission=Permission.READ,
    timeout=5,
    triggers=[r"^(?:jarvis\s+)?(?:eu\s+)?(?:ja\s+)?tomei\s+(?:o\s+|a\s+|os\s+|meu\s+|minha\s+|meus\s+)?(?P<nome>.*?)\s*hoje$",
              r"^(?:jarvis\s+)?(?:quais|que)\s+remedios\s+(?:eu\s+)?(?:tomo|tenho|estao\s+anotados)$",
              r"^(?:jarvis\s+)?(?:meus\s+remedios|remedios\s+de\s+hoje)$"],
    params={"type": "object", "properties": {"nome": {"type": "string"}}},
    examples=["já tomei a losartana hoje?", "quais remédios eu tomo?"],
)
def remedio_consultar(ctx: SkillContext, nome: str = "") -> SkillResult:
    agora = datetime.now()
    data = _load()
    card = _card(data, agora)
    if not data["remedios"]:
        return SkillResult(speech="Não tenho remédios anotados, senhor. Diga, por exemplo: "
                                  "\"tomo losartana todo dia às 8h\".", cards=[card])
    norm = _norm(ctx.message or "")
    if "hoje" not in norm:
        return SkillResult(speech="Anotados: " + _junta([f"{r['nome']} às {_junta([_hora_fala(h) for h in r['horas']])}"
                                                         for r in data["remedios"]]) + ".", cards=[card])
    nome = re.sub(r"^(?:remedio|remedios)$", "", _norm(nome))
    r = _find(data, nome) if nome else None
    hoje = agora.date()
    doses = [(rem, h) for rem, h in doses_do_dia(data, hoje) if (r is None or rem is r) and h <= agora.strftime("%H:%M")]
    if not doses:
        return SkillResult(speech="Ainda não chegou a hora de nenhuma dose hoje, senhor.", cards=[card])
    faltam = [f"{rem['nome']} das {_hora_fala(h)}" for rem, h in doses if not tomada(data, hoje, rem, h)]
    if not faltam:
        return SkillResult(speech="Sim, senhor. Tudo tomado até agora.", cards=[card])
    return SkillResult(speech=f"Ainda não marquei: {_junta(faltam)}.", cards=[card])


# ------------------------------------------------------------------ parar
def _parse_parar(norm: str, original: str) -> Optional[dict]:
    m = re.match(r"^(?:jarvis\s+)?(?:para\s+de\s+lembrar|pare\s+de\s+lembrar|nao\s+me\s+lembra\s+mais|apaga|apague|"
                 r"remove|remova|esquece)\s+(?:d[oae]s?\s+|o\s+|a\s+)?(?:remedio\s+)?(?P<nome>.+)$", norm)
    if not m or not _find(_load(), m.group("nome")):
        return None
    return {"nome": m.group("nome")}


@skill(
    name="remedio_parar",
    title="parar de lembrar um remédio",
    description="Para de lembrar um remédio anotado. Pergunta antes.",
    permission=Permission.CRITICAL,
    timeout=5,
    confirm_text=lambda args: f"Paro de lembrar de {args.get('nome', 'esse remédio')}, senhor? Diga sim para confirmar.",
    parse=_parse_parar,
    params={"type": "object", "properties": {"nome": {"type": "string"}}, "required": ["nome"]},
    llm=False,
    examples=["para de lembrar da losartana"],
)
def remedio_parar(ctx: SkillContext, nome: str) -> SkillResult:
    data = _load()
    r = _find(data, nome)
    if not r:
        return SkillResult(ok=False, speech=f"Não tenho {nome} anotado, senhor.")
    data["remedios"] = [x for x in data["remedios"] if x is not r]
    _save(data)
    return SkillResult(speech=f"Pronto, senhor. Não lembro mais de {r['nome']}.")


# ------------------------------------------------------------------ pausas
@skill(
    name="pausas_tela",
    title="ligar ou desligar as pausas de tela",
    description="Liga ou desliga a sugestão de 5 minutos de pausa depois de 50 minutos seguidos no PC.",
    permission=Permission.ACTION,
    timeout=3,
    triggers=[r"^(?:jarvis\s+)?(?P<acao>liga|ligue|ativa|ative|desliga|desligue|desativa|desative)\s+(?:as\s+)?"
              r"(?:pausas?|lembretes?\s+de\s+pausa)(?:\s+de\s+tela)?$"],
    params={"type": "object", "properties": {"acao": {"type": "string"}}, "required": ["acao"]},
    examples=["liga as pausas de tela", "desliga as pausas"],
)
def pausas_tela(ctx: SkillContext, acao: str) -> SkillResult:
    data = _load()
    ligar = not acao.startswith("des")
    data["pausas"] = ligar
    _save(data)
    if ligar:
        return SkillResult(speech=f"Pausas ligadas, senhor. A cada {PAUSA_USO_MIN} minutos seguidos no PC, eu sugiro "
                                  "5 minutos para esticar as pernas e descansar a vista.")
    return SkillResult(speech="Pausas desligadas, senhor.")


# ------------------------------------------------------------------ avisos
def avisos_devidos(data: dict, agora: datetime) -> list[tuple[str, str]]:
    """[(chave, texto)] dos lembretes de remédio a dar agora: na hora (até 20 min depois) e 30 min depois. Não grava."""
    hoje = agora.date()
    ja = set(data["avisados"].get(hoje.isoformat()) or [])
    out = []
    for r, h in doses_do_dia(data, hoje):
        if tomada(data, hoje, r, h):
            continue
        hh, mm = (int(x) for x in h.split(":"))
        atraso = (agora - agora.replace(hour=hh, minute=mm, second=0, microsecond=0)).total_seconds() / 60
        if 0 <= atraso <= JANELA_MIN and f"{_chave(r, h)}|1" not in ja:
            out.append((f"{_chave(r, h)}|1", f"Senhor, hora do remédio: {r['nome']}. Quando tomar, diga \"já tomei\"."))
        elif REPETE_MIN <= atraso <= REPETE_MIN + JANELA_MIN and f"{_chave(r, h)}|2" not in ja and f"{_chave(r, h)}|1" in ja:
            out.append((f"{_chave(r, h)}|2", f"Senhor, ainda não marquei o {r['nome']} das {_hora_fala(h)}. "
                                              "Se já tomou, diga \"já tomei\"."))
    return out


class _Uso:
    """Minutos seguidos de uso do PC (pausa de mais de 5 min zera). Fica na memória do backend."""

    def __init__(self) -> None:
        self.inicio: Optional[float] = None
        self.avisado = False

    def passo(self, agora: float, idle: float) -> bool:
        """Devolve True quando é hora de sugerir a pausa (uma vez por bloco de uso)."""
        if idle >= PAUSA_IDLE_MIN * 60:
            self.inicio, self.avisado = None, False
            return False
        if self.inicio is None:
            self.inicio = agora - idle
        if not self.avisado and agora - self.inicio >= PAUSA_USO_MIN * 60:
            self.avisado = True
            return True
        return False


_uso = _Uso()


@service("lembretes_remedios")
async def lembretes_remedios() -> None:
    from core import watchers
    from skills.tempo_de_tela import idle_seconds

    while True:
        try:
            agora = datetime.now()
            data = await asyncio.to_thread(_load)
            devidos = avisos_devidos(data, agora)
            if devidos:
                dia = data["avisados"].setdefault(agora.date().isoformat(), [])
                dia.extend(k for k, _t in devidos)
                await asyncio.to_thread(_save, data)
                for _k, texto in devidos:
                    await watchers.deliver_alert("remedio", texto)
            if data.get("pausas"):
                idle = await asyncio.to_thread(idle_seconds)
                if _uso.passo(agora.timestamp(), idle):
                    await watchers.deliver_alert("pausa", f"Senhor, {PAUSA_USO_MIN} minutos seguidos de tela. Que tal "
                                                          "5 minutos de pausa? Levante, beba água e olhe para longe.")
        except Exception:  # noqa: BLE001
            log.exception("Remédios: o laço dos lembretes falhou")
        await asyncio.sleep(60)
