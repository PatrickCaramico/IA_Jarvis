"""V6.7: modo bem-estar. O JARVIS como um mordomo atento, não como psicólogo.

O que faz (sem IA, respostas fixas e testadas):
- Segurança: frases de crise ("quero morrer", "me matar", "me machucar"...) recebem SEMPRE a mesma resposta
  acolhedora com ajuda real (CVV 188, SAMU 192), antes de qualquer outra coisa, inclusive com a central
  bloqueada. Não depende da IA e não grava o texto.
- "Jarvis, exercício de respiração" -> respiração guiada 4-7-8 (ou quadrada: "respiração quadrada").
- "Jarvis, me ajuda a me acalmar" / "aterramento" -> técnica 5-4-3-2-1.
- "Jarvis, meu humor hoje é 3" / "estou me sentindo 4 de 5" -> anota no diário de saúde (V9.6.3), sem repetir a nota.
- "Jarvis, como foi meu humor essa semana?" -> resumo na tela (skills/diario_saude.py).

O resto (desabafos, conversa) vai para a IA, que recebe as orientações de escuta ativa em
services/llm_orchestrator.SYSTEM_PROMPT. V9.6.3: o humor anotado não vai mais para IA nenhuma.
Um arquivo cifrado por pessoa (data/humor.json, apontado por modules/profiles.py; formato em modules/diario_saude.py).
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime
from typing import Optional

from config import cofre, settings
from modules.quick_replies import _norm

log = logging.getLogger("jarvis.wellbeing")
_PATH = settings.DATA_DIR / "humor.json"

# ------------------------------------------------------------------ segurança (crise)
_HARM_INTENT = r"(?:quero|vou|penso em|pensando em|vontade de|com vontade de|preciso|tentei|tentar)"
_CRISIS = re.compile(
    # "me matar" sim; "me matar de rir/trabalhar/estudar" não
    r"\b(?:me matar(?! de )|suicid\w*|tirar (?:a )?(?:minha )?(?:propria )?vida|acabar com (?:a )?minha (?:propria )?vida|"
    r"quero morrer(?! de )|vontade de morrer(?! de )|nao quero (?:mais )?viver|nao quero mais estar aqui|"
    r"sem (?:razao|motivo|vontade) (?:pra|para|de) viver|nao aguento mais viver|"
    r"melhor (?:se )?eu (?:nao existisse|morresse|sumisse)|automutil\w*|"
    + _HARM_INTENT + r" me (?:machucar|ferir|cortar(?! (?:o|a|os|as) )))\b"
)

CRISIS_REPLY = (
    "Senhor, sinto muito que esteja passando por isso, e fico feliz que tenha me contado. "
    "Você não precisa enfrentar isso sozinho. Por favor, ligue agora para o CVV, no 188: é gratuito, "
    "funciona 24 horas, e também dá para conversar pelo chat em cvv.org.br. "
    "Se estiver em perigo agora, ligue 192, o SAMU. Se puder, chame alguém de confiança para ficar com você. "
    "Eu continuo aqui com você."
)


def crisis_reply(text: str) -> Optional[str]:
    """Resposta fixa de segurança, ou None. Vale em qualquer estado (bloqueado, visitante, nuvem)."""
    return CRISIS_REPLY if _CRISIS.search(_norm(text or "")) else None


# ------------------------------------------------------------------ técnicas guiadas
BREATH_478 = (
    "Vamos respirar juntos, senhor. Solte o ar pela boca. Agora inspire pelo nariz contando até quatro... "
    "segure o ar contando até sete... e solte devagar pela boca contando até oito. "
    "Mais uma vez: inspire em quatro... segure em sete... solte em oito. "
    "E a última: inspire... segure... e solte bem devagar. Muito bem. Como está se sentindo agora?"
)
BREATH_BOX = (
    "Respiração quadrada, senhor. Inspire contando até quatro... segure quatro... solte em quatro... "
    "e fique sem ar por quatro. Repita comigo mais três vezes, no seu ritmo. "
    "Quatro para entrar, quatro segurando, quatro para sair, quatro em pausa. Muito bem."
)
GROUNDING = (
    "Vamos trazer a atenção para o agora, senhor. Olhe em volta e diga para si cinco coisas que você vê. "
    "Agora, quatro coisas que você consegue tocar. Três sons que você ouve. Duas coisas que você sente o cheiro. "
    "E uma coisa que você sente o gosto, ou algo bom sobre você. Respire fundo. Você está aqui, e está seguro."
)

_BREATH = re.compile(r"\b(?:respiracao|respirar|respira)\b")
_BREATH_ASK = re.compile(r"\b(?:exercicio|exercicios|guiada|guia|ajuda|ajude|vamos|bora|me ensina|faz|faca|fazer|quero|preciso)\b")
_GROUND = re.compile(r"\b(?:aterramento|5 4 3 2 1|cinco quatro tres dois um)\b|\bme (?:ajuda|ajude) a (?:me )?acalmar\b|\bme acalma\b")

# ------------------------------------------------------------------ humor
_WORDS = {"pessimo": 1, "horrivel": 1, "mal": 2, "ruim": 2, "mais ou menos": 3, "ok": 3, "normal": 3,
          "bem": 4, "bom": 4, "otimo": 5, "excelente": 5, "maravilhoso": 5}
_MOOD_NUM = re.compile(r"\bhumor\b(?:\s+(?:de\s+)?hoje)?\s+(?:e|esta|ta|foi|como|nota)?\s*(?:um\s+)?([1-5])\b"
                       r"|\b(?:me sentindo|estou|to|tô)\s+(?:um\s+)?([1-5])\s+de\s+5\b"
                       r"|\b(?:nota|dou)\s+([1-5])\s+(?:pro|para o|pra|ao)\s+(?:meu\s+)?(?:dia|humor)\b")
_MOOD_WORD = re.compile(r"\b(?:registra|registre|anota|anote|marca|marque)\s+(?:o\s+)?meu humor\s+(?:como\s+|de hoje como\s+)?"
                        r"(pessimo|horrivel|mal|ruim|mais ou menos|ok|normal|bem|bom|otimo|excelente|maravilhoso)\b")


def log_mood(score: int, when: Optional[datetime] = None) -> None:
    """V9.6.3 (Baymax): a nota vai para o diário de saúde (cifrado, só neste PC). Antes ficava em texto puro e ia para a IA."""
    from modules import diario_saude

    diario_saude.anotar_nota(max(1, min(5, int(score))), when)


def e_humor(norm: str) -> bool:
    return _mood_from(norm) is not None


def _mood_from(norm: str) -> Optional[int]:
    m = _MOOD_NUM.search(norm)
    if m:
        return int(next(g for g in m.groups() if g))
    w = _MOOD_WORD.search(norm)
    return _WORDS[w.group(1)] if w else None


async def handle_voice(message: str) -> Optional[str]:
    norm = _norm(message or "")
    reply = crisis_reply(message)
    if reply:
        return reply  # V9.6.3: sem registro: nem o fato de ter pedido ajuda fica no log
    if _BREATH.search(norm) and (_BREATH_ASK.search(norm) or len(norm.split()) <= 4):
        return BREATH_BOX if "quadrad" in norm else BREATH_478
    if _GROUND.search(norm):
        return GROUNDING
    score = _mood_from(norm)
    if score:
        return await _anotar(score)
    return None


async def _anotar(score: int) -> str:
    """V9.6.3: guarda sem repetir a nota em voz alta (antes dizia "3 de 5, neutro" para quem estivesse por perto)."""
    from core import voice_route
    from modules import diario_saude, so_no_pc

    if voice_route.is_remote():  # V9.6.3 (mobile): humor contado pelo celular não é anotado
        return so_no_pc.SAUDE_FORA
    if diario_saude.com_visita():
        return "Isso é só seu, senhor. Fica para quando o Modo Família estiver desligado."
    try:
        await asyncio.to_thread(log_mood, score)
    except (diario_saude.DiarioFechado, cofre.CofreErro, OSError):
        log.exception("Bem-estar: não guardei o humor")
        return "Não consegui guardar com segurança, senhor, então não guardei nada."
    if score <= 2:
        return "Anotado, senhor, e obrigado por dividir. Quer conversar sobre isso, ou prefere um exercício de respiração?"
    return "Anotado, senhor."
