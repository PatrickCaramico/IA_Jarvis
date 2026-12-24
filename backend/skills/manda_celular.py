"""V9.6: "Me manda isso no celular" — passa a última resposta do JARVIS do PC para o celular, como notificação.

  - "manda isso pro celular" / "me manda no celular" / "joga isso no meu celular" / "envia essa resposta pro celular"
  - vai o texto da ÚLTIMA resposta antes deste pedido (memory.last_exchange: o turno só grava a troca no fim),
    sem markdown, cortado em ~1500 caracteres, com o link no fim se a resposta abriu um (url do SkillResult);
  - título: "Sobre: <começo do pedido original>";
  - entrega por runtime.notify(kind="handoff"); o app Android mostra kinds desconhecidos como notificação comum
    (só "news" tem ação própria), com o texto inteiro ao expandir (BigTextStyle).

Frases que NÃO são desta skill: "manda mensagem pro João" / "manda no WhatsApp para…" (WhatsApp), "manda o
Chrome pro monitor 2" (workspace) e o pareamento ("parear o celular").
"""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, executor, skill

log = logging.getLogger("jarvis.skills.manda_celular")

MAX_CHARS = 1500
MAX_AGE_S = 2 * 3600
TITLE_CHARS = 48
PHONE_KINDS = {"celular", "tablet"}

_TRIGGER = (r"^(?:jarvis\s+)?(?:me\s+)?(?:manda|mande|envia|envie|joga|jogue|passa|passe|transfere|transfira)(?:\s+me)?"
            r"(?:\s+(?:isso|isto|essa\s+resposta|esta\s+resposta|a\s+resposta|o\s+resultado|essa\s+informacao|tudo\s+isso))?"
            r"(?:\s+(?:pro|pra|para\s+o|para|no|ao))?\s+(?:meu\s+)?(?:celular|telefone|smartphone)(?:\s+por\s+favor)?$")

# Último link aberto por uma skill (url do SkillResult): o executor avisa os observadores (V9.6)
_last_url: dict = {"url": "", "at": 0.0}


@executor.observe
def _on_event(event: dict) -> None:
    if event.get("kind") == "skill" and event.get("url"):
        _last_url.update(url=str(event["url"]), at=time.time())


def reset_for_tests() -> None:
    _last_url.update(url="", at=0.0)


# ------------------------------------------------------------------ texto
def plain(text: str) -> str:
    """Tira o markdown (negrito, títulos, listas, código, links) e sobra só o texto."""
    t = str(text or "")
    t = re.sub(r"```[a-zA-Z]*\n?", "", t)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 (\2)", t)
    t = re.sub(r"(\*\*|__|`)", "", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)([^*\n]+)(?<!\s)\*(?![\w*])", r"\1", t)
    t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"^\s*[-*+]\s+", "• ", t, flags=re.M)
    t = re.sub(r"^\s*>\s?", "", t, flags=re.M)
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def cut(text: str, limit: int = MAX_CHARS) -> str:
    if len(text) <= limit:
        return text
    head = text[: limit - 1]
    space = head.rfind(" ")
    return (head[:space] if space > limit * 0.8 else head).rstrip(" ,.;:") + "…"


def _title(user: str) -> str:
    t = " ".join(plain(user).split())
    t = re.sub(r"^(?:jarvis[\s,]+)", "", t, flags=re.I)
    return "Sobre: " + cut(t[:1].upper() + t[1:], TITLE_CHARS) if t else "Resposta do JARVIS"


def _age_s(at: str) -> Optional[float]:
    try:
        return (datetime.now() - datetime.fromisoformat(str(at))).total_seconds()
    except ValueError:
        return None


def _has_phone() -> bool:
    from modules import device_access

    for dev in device_access.list_devices():
        name = str(dev.get("name") or "").lower()
        if dev.get("kind") in PHONE_KINDS or any(w in name for w in ("celular", "android", "iphone", "phone")):
            return True
    return False


# ------------------------------------------------------------------ skill
@skill(
    name="manda_pro_celular",
    title="mandar para o celular",
    description="Manda a última resposta do JARVIS para o celular do usuário, como notificação.",
    permission=Permission.ACTION,
    timeout=8,
    triggers=[_TRIGGER],
    # V9.6.2: texto/titulo opcionais — a Missão "pesquisa com resumo no celular" manda o dossiê do passo anterior.
    # Antes só ia a última troca da conversa, que dentro de uma missão é o "Missão ...: começando".
    params={"type": "object", "properties": {
        "texto": {"type": "string", "description": "Texto a enviar. Sem ele, vai a última resposta do JARVIS."},
        "titulo": {"type": "string", "description": "Título da notificação (opcional)."}}},
    examples=["manda isso pro celular", "me manda no celular"],
)
def manda_pro_celular(ctx: SkillContext, texto: str = "", titulo: str = "") -> SkillResult:
    from core import voice_route

    if ctx.remote or ctx.device or voice_route.is_remote():
        return SkillResult(speech="O senhor já está com a resposta no celular.")
    texto = plain(texto or "")
    if texto:
        if not _has_phone():
            return SkillResult(ok=False, speech="Não encontrei um celular pareado, senhor. Dá para parear em Configurações.")
        title = cut(plain(titulo), TITLE_CHARS) if (titulo or "").strip() else "Resposta do JARVIS"
        return _send(title, cut(texto))
    from modules import memory

    last = memory.last_exchange()
    if (last or {}).get("so_pc"):  # V9.6.3 (mobile)
        return SkillResult(ok=False, speech="Essa resposta fica só no seu PC, senhor. Não mandei para o celular.")
    age = _age_s((last or {}).get("at", ""))
    answer = plain((last or {}).get("assistant", ""))
    if not last or not answer or age is None or age > MAX_AGE_S:
        return SkillResult(speech="Ainda não tenho uma resposta recente para enviar, senhor.")
    if not _has_phone():
        return SkillResult(ok=False, speech="Não encontrei um celular pareado, senhor. Dá para parear em Configurações.")

    body = answer
    url = _last_url.get("url") or ""
    # o link vale se foi aberto no turno da última resposta (a troca é gravada logo depois da skill)
    exchange_ts = time.time() - age
    if url and -5 <= exchange_ts - _last_url.get("at", 0) <= 120 and url not in body:
        body = cut(body, MAX_CHARS - len(url) - 2) + "\n\n" + url
    else:
        body = cut(body)
    return _send(_title(last.get("user", "")), body)


def _send(title: str, body: str) -> SkillResult:
    from core import runtime
    from modules import profiles

    if not profiles.is_owner_active():  # V9.6.3: o celular pareado é do dono da casa
        return SkillResult(ok=False, speech="O celular pareado é do dono da casa, então não mandei. A resposta continua aqui na tela.")
    try:
        runtime.notify("handoff", title, body)
    except Exception:  # noqa: BLE001 - nunca dizer "enviado" se não saiu
        log.exception("Não consegui mandar a resposta para o celular")
        from modules import event_log

        event_log.add("error", "Manda pro celular: o envio falhou.")
        return SkillResult(ok=False, speech="Não consegui enviar para o celular agora, senhor. Tente de novo daqui a pouco.")
    return SkillResult(speech="Enviado para o seu celular, senhor.")
