"""V9.6.1: intenção solta vira oferta.

No meio da conversa, o senhor comenta: "preciso ligar pro dentista essa semana". O JARVIS responde:
"Quer que eu crie um lembrete para quinta-feira às 09:00, senhor?" e SÓ cria depois do "sim" (core/confirm.py),
então nunca age por conta própria. No máximo uma oferta a cada 30 minutos, para não ficar chato.

Reconhece só frases com uma TAREFA (verbo de uma lista: ligar, pagar, marcar, comprar...) e um PRAZO no fim
(hoje, amanhã, essa semana, semana que vem, na sexta, até quinta...). Assim não pega:
  - "preciso ir pra casa" / "preciso ir ao mercado amanhã" (rotas, modules/agents.py: nenhum "ir");
  - desabafos e frases de bem-estar (modules/wellbeing.py): só verbos de tarefa;
  - "me lembra de ligar amanhã às 9" (lembretes: ali o pedido já é direto);
  - "o que tenho que fazer hoje" (tarefas: a frase não começa com "preciso/tenho que").
"""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill

log = logging.getLogger("jarvis.skills.intencao")

COOLDOWN_S = 30 * 60
DEFAULT_HOUR = 9
_last_offer = {"at": 0.0}

_VERBS = ("ligar|pagar|marcar|desmarcar|comprar|mandar|enviar|levar|buscar|pegar|resolver|renovar|agendar|entregar|"
          "devolver|responder|cancelar|lavar|consertar|trocar|estudar|terminar|imprimir|assinar|declarar|transferir|"
          "depositar|sacar|falar com|conversar com|visitar|limpar|arrumar|separar|preparar|revisar|ler|escrever|"
          "agradecer|parabenizar|retirar|tirar|fazer")
_DAYS = "segunda|terca|quarta|quinta|sexta|sabado|domingo"
_WEEKDAY = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6}
_WHEN = (rf"(?P<quando>hoje(?:\s+a\s+(?:tarde|noite))?|amanha|depois\s+de\s+amanha|(?:n?essa|n?esta)\s+semana|"
         rf"semana\s+que\s+vem|(?:na\s+)?proxima\s+semana|ate\s+(?:a\s+|o\s+)?(?:{_DAYS})(?:\s+feira)?|"
         rf"(?:n[oa]\s+)?(?:{_DAYS})(?:\s+feira)?(?:\s+que\s+vem)?)")
_INTENT = re.compile(
    r"^(?:jarvis\s+)?(?:eu\s+)?(?:preciso|tenho\s+que|tenho\s+de|nao\s+posso\s+(?:me\s+)?esquecer\s+de|devia|deveria|"
    rf"tenho\s+uma\s+coisa\s+pra|vou\s+ter\s+que)\s+(?P<acao>(?:{_VERBS})\b.*?)\s+{_WHEN}$")


def _now() -> datetime:
    return datetime.now()


def suggest(quando: str, now: Optional[datetime] = None) -> datetime:
    """O melhor horário para o lembrete, a partir do prazo dito (sempre no futuro)."""
    now = now or _now()
    at9 = lambda d: (now + timedelta(days=d)).replace(hour=DEFAULT_HOUR, minute=0, second=0, microsecond=0)  # noqa: E731
    q = quando.strip()
    if q.startswith("hoje"):
        target = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=2)
        if "noite" in q:
            target = max(target, now.replace(hour=19, minute=0, second=0, microsecond=0))
        return target
    if q == "amanha":
        return at9(1)
    if q.startswith("depois"):
        return at9(2)
    if "semana que vem" in q or "proxima semana" in q:
        return at9(7 - now.weekday())  # a próxima segunda
    if "semana" in q:  # "essa semana": quinta, ou o dia seguinte se já passou de quarta
        return at9(3 - now.weekday()) if now.weekday() <= 2 else at9(1)
    m = re.search(rf"\b({_DAYS})\b", q)
    if m:
        wd = _WEEKDAY[m.group(1)]
        ahead = (wd - now.weekday()) % 7 or 7
        if q.startswith("ate"):
            ahead = max(1, ahead - 1)  # "até sexta": avisa um dia antes
        return at9(ahead)
    return at9(1)


def _original_words(norm: str, original: str, start: int, end: int) -> str:
    first, count = len(norm[:start].split()), len(norm[start:end].split())
    tokens = re.findall(r"[^\W_]+", str(original or ""))
    if len(tokens) != len(norm.split()):
        return norm[start:end]
    return " ".join(tokens[first:first + count])


def _parse(norm: str, original: str) -> Optional[dict]:
    m = _INTENT.match(norm.strip())
    if not m:
        return None
    if time.time() - _last_offer["at"] < COOLDOWN_S:
        return None  # uma oferta por conversa: a frase segue para a IA
    acao = _original_words(norm.strip(), original, m.start("acao"), m.end("acao"))
    return {"acao": acao, "quando": m.group("quando")}


def reset_for_tests() -> None:
    _last_offer["at"] = 0.0


def _speak_when(at: datetime) -> str:
    from modules import when

    return when.describe(at, now=_now())


@skill(
    name="intencao_oferta",
    title="oferecer um lembrete",
    description="Quando o usuário comenta algo que precisa fazer com um prazo, oferece criar um lembrete (só cria depois do sim).",
    permission=Permission.READ,
    timeout=5,
    parse=_parse,
    llm=False,
    params={"type": "object", "properties": {"acao": {"type": "string"}, "quando": {"type": "string"}},
            "required": ["acao", "quando"]},
    examples=["preciso ligar pro dentista essa semana"],
)
def intencao_oferta(ctx: SkillContext, acao: str, quando: str) -> SkillResult:
    from core import confirm

    at = suggest(quando)
    texto = acao[:1].upper() + acao[1:]
    _last_offer["at"] = time.time()
    try:  # V9.6.2: a memória proativa sabe que esta já foi oferecida na hora (e não insiste depois)
        from modules import perfil_vivo

        perfil_vivo.record_pending(acao, ctx.message, quando, offered=True)
    except Exception:  # noqa: BLE001 - a oferta segue mesmo sem anotar a pendência
        log.exception("Não consegui anotar a pendência oferecida")
    confirm.offer("skill", {"name": "criar_lembrete_oferta", "args": {"texto": texto, "quando": at.isoformat(timespec="minutes")},
                            "message": ctx.message})
    return SkillResult(speech=f"Quer que eu crie um lembrete para {_speak_when(at)}, senhor?", pending=True)


@skill(
    name="criar_lembrete_oferta",
    title="criar o lembrete oferecido",
    description="Cria o lembrete que o JARVIS ofereceu (só roda depois do sim do usuário).",
    permission=Permission.ACTION,
    timeout=8,
    llm=False,
    params={"type": "object", "properties": {"texto": {"type": "string"}, "quando": {"type": "string"}},
            "required": ["texto", "quando"]},
)
def criar_lembrete_oferta(ctx: SkillContext, texto: str, quando: str) -> SkillResult:
    from modules import reminders

    try:
        at = datetime.fromisoformat(quando)
    except ValueError:
        return SkillResult(ok=False, speech="Não entendi o horário, senhor. Pode pedir o lembrete de novo?")
    try:
        reminders.add_reminder(texto, at)
    except Exception:  # noqa: BLE001 - nunca dizer "criado" sem ter gravado
        log.exception("Não consegui criar o lembrete oferecido")
        return SkillResult(ok=False, speech="Não consegui criar o lembrete agora, senhor. Tente de novo daqui a pouco.")
    return SkillResult(speech=f"Lembrete criado para {_speak_when(at)}, senhor: {texto[:1].lower() + texto[1:]}.")
