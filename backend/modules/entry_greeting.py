"""V5.4: o que o JARVIS faz ao entrar na central, decidido NO PC (vale para site, PC e app juntos).

Antes, "já fiz o briefing hoje" ficava no navegador: o site, a central do PC e o app tinham cada um a sua
memória, então cada aparelho repetia o briefing inteiro, e toda reentrada perguntava de novo "quer que eu
repita?", junto com o "Em que posso ajudar?". Agora:

- 1ª entrada do dia (em qualquer aparelho): o briefing ("bom dia" ou, depois das 18h, "boa noite");
- 2ª entrada: pergunta UMA vez se repete o briefing ou pula;
- dali em diante: uma saudação curta, sempre diferente da última (ou nada no modo silencioso).
Pedir "bom dia" por voz também conta como briefing feito.

V9.6.2: desbloquear a central NÃO começa mais o briefing. Em 04/12, às 20:40, o usuário liberou a central pelo
rosto e, 28 s depois, o "boa noite" inteiro começou sozinho (e pausou a música dele). Agora o briefing completo só
começa quando ele pede ("bom dia", "boa noite"...) ou numa rotina que ele mesmo marcou. Na 1ª entrada do dia, a
saudação do desbloqueio ganha só uma frase curta lembrando que o resumo está à disposição (entry_hint).
"""
from __future__ import annotations

import logging
import random
import time
from datetime import datetime
from typing import Optional

from modules import prefs

QUICK_WELCOMES = [
    "Bem-vindo de volta, senhor.",
    "De volta à central, senhor. Ao seu dispor.",
    "Sistemas prontos, senhor. Em que posso ajudar?",
    "Tudo em ordem por aqui, senhor.",
    "Pronto quando o senhor estiver.",
]
# V6.1: o desbloqueio (rosto/PIN) já cumprimentou; a pergunta vem sem um segundo "bem-vindo"
ASK_TEXT = "Quer que eu repita o briefing de hoje ou prefere pular?"

# V5.6.2: duas telas entrando juntas (aba antiga que reconectou + aba nova do Iniciar-JARVIS.bat, ou PC e
# celular) recebiam cada uma a sua fala: a primeira o briefing, a segunda "quer que eu repita?". Agora, uma
# entrada nos últimos SAME_ENTRY_SECONDS conta como a MESMA entrada: a segunda tela entra em silêncio.
SAME_ENTRY_SECONDS = 120
GREET_AFTER_UNLOCK = False  # V6.1: a saudação curta extra saiu (o desbloqueio já cumprimenta)
_last_decision_at = 0.0


def _today(now: datetime) -> str:
    return now.strftime("%Y-%m-%d")


def _state(now: datetime) -> dict:
    st = prefs._load().get("briefing_entry") or {}
    if st.get("date") != _today(now):
        st = {"date": _today(now), "briefed": False, "asked": False, "last_welcome": st.get("last_welcome", -1)}
    return st


def _save(st: dict) -> None:
    prefs.update(briefing_entry=st)


def briefing_command(now: datetime) -> str:
    if now.hour >= 18 or now.hour < 4:
        return "boa noite"
    return "boa tarde" if now.hour >= 12 else "bom dia"  # V6.5: resumo da tarde


# V9.6.2: a frase curta da 1ª entrada do dia (no lugar do briefing que começava sozinho)
ENTRY_HINTS = {
    "bom dia": "Quando quiser o resumo do dia, é só dizer bom dia.",
    "boa tarde": "Quando quiser o resumo da tarde, é só dizer boa tarde.",
    "boa noite": "Quando quiser o fechamento do dia, é só dizer boa noite.",
}


def briefing_pending(now: Optional[datetime] = None) -> bool:
    """V6.1: a próxima entrada vai fazer o briefing? V9.6.2: nunca mais (a entrada não começa o briefing)."""
    return False


def entry_hint(now: Optional[datetime] = None) -> str:
    """V9.6.2: frase curta para a 1ª entrada do dia ("" = nada). Não fala se o briefing já rodou hoje, nem com o
    "Resumo do dia" desligado; com "Sempre", lembra em toda entrada até o briefing rodar."""
    now = now or datetime.now()
    mode = prefs._load().get("lock_daily_summary") or "first_login"
    if mode == "off":
        return ""
    st = _state(now)
    if st["briefed"] or (mode != "always" and st.get("hinted")):
        return ""
    st["hinted"] = True
    _save(st)
    return ENTRY_HINTS[briefing_command(now)]


def mark_briefed(now: Optional[datetime] = None) -> None:
    """Chamado quando um briefing completo roda (pela entrada ou pedido por voz)."""
    now = now or datetime.now()
    st = _state(now)
    st["briefed"] = True
    _save(st)


def decide(now: Optional[datetime] = None, rng: Optional[random.Random] = None) -> dict:
    """{"action": "greet"|"none", "text"?} e já registra a decisão (V9.6.2: nunca "briefing" nem "ask")."""
    global _last_decision_at
    now = now or datetime.now()
    st = _state(now)

    tick = time.monotonic()
    if _last_decision_at and tick - _last_decision_at < SAME_ENTRY_SECONDS:
        return {"action": "none"}  # outra tela acabou de entrar: esta fica em silêncio
    _last_decision_at = tick

    # V9.6.2: antes, a 1ª entrada do dia devolvia "briefing" (o briefing inteiro começava sozinho) e a 2ª,
    # "ask" ("quer que eu repita?"). Agora a entrada nunca começa nem oferece o briefing: a lembrança curta vai
    # junto com a saudação do desbloqueio (unlock_speech + entry_hint).
    # V6.1: já fez o briefing e já perguntou hoje: o desbloqueio já cumprimentou, então a entrada fica em
    # silêncio (antes vinha "Bem-vindo de volta" logo depois do "Olá... tudo bem?": duas saudações)
    if not GREET_AFTER_UNLOCK:
        return {"action": "none"}
    rng = rng or random.Random()
    choices = [i for i in range(len(QUICK_WELCOMES)) if i != st.get("last_welcome", -1)]
    pick = rng.choice(choices)
    st["last_welcome"] = pick
    _save(st)
    return {"action": "greet", "text": QUICK_WELCOMES[pick]}


# --------------------------------------------------------------------------- V7.2: saudação "só às vezes"
# Antes, TODO desbloqueio (rosto, PIN, digital) falava "Boa tarde, Patrick. Tudo pronto por aqui".
# Agora, no padrão ("sometimes"), ele cumprimenta na 1ª entrada do dia e depois só se passou um tempo
# (GREET_GAP_HOURS); nas outras, entra em silêncio. V9.6.8: o senhor pediu o cumprimento em toda entrada: o padrão
# passou a "always", com frases mais curtas e sem nome. O aviso de tentativas não reconhecidas continua sendo falado.
GREET_GAP_HOURS = 3


log = logging.getLogger("jarvis.entry_greeting")
SEM_SAUDAR = {"gamer", "estudio", "silencio", "foco", "partida", "jogo"}


def cabe_saudar() -> bool:
    """V9.6.8: a saudação é cortesia: com visita, jogo, gravação, foco ou silêncio ela não sai. (Pode olhar as janelas: use numa thread.)"""
    from modules import atencao, diario_saude

    try:
        return not diario_saude.com_visita() and atencao.contexto() not in SEM_SAUDAR
    except Exception:  # noqa: BLE001 - na dúvida, calado: o que importa (a nota de segurança) é dito de qualquer jeito
        log.exception("Não consegui ver se cabe a saudação")
        return False


def unlock_speech(hello: str, confirm: str, note: str = "", now: Optional[datetime] = None) -> str:
    """O que falar ao desbloquear ("" = silêncio). hello/confirm já vêm sorteados das frases."""
    now = now or datetime.now()
    mode = prefs._load().get("lock_unlock_greeting") or "always"
    if mode == "off":  # V9.6.8: "Nunca" é nunca: antes, a 1ª entrada do dia cumprimentava mesmo assim
        return note.strip()
    hint = entry_hint(now)
    if hint:  # V9.6.2: 1ª entrada do dia: saudação + lembrança curta (antes: "confirmado" e o briefing inteiro)
        prefs.update(unlock_greeting={"at": now.isoformat(timespec="seconds")})
        return f"{hello} {hint}{note}"
    if mode == "always":
        return hello + note
    st = prefs._load().get("unlock_greeting") or {}
    last = st.get("at")
    try:
        gap = (now - datetime.fromisoformat(last)).total_seconds() / 3600 if last else None
    except ValueError:
        gap = None
    if gap is None or gap >= GREET_GAP_HOURS or datetime.fromisoformat(last).date() != now.date():
        prefs.update(unlock_greeting={"at": now.isoformat(timespec="seconds")})
        return hello + note
    return note.strip()
