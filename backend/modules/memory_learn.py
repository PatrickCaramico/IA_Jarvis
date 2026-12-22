"""V6.7.3: memória que aprende sozinha com as conversas.

Depois de cada resposta da IA, se a frase do usuário fala dele mesmo ("eu", "meu", "gosto", "trabalho"...),
o JARVIS pede à IA, em segundo plano, até 3 FATOS DURADOUROS sobre o usuário (gostos, rotina, pessoas,
metas, trabalho, lugares) e guarda em modules/memory (fonte "auto"), sem repetir o que já sabe.

Fica de fora: coisas passageiras ("hoje estou cansado"), dados sensíveis (senhas, documentos, banco,
detalhes de saúde) e qualquer coisa sobre outras pessoas que não seja a relação delas com o usuário.

Comandos: "pare de aprender sobre mim" / "pode voltar a aprender sobre mim"
(o que já aprendeu: "o que você sabe de mim?"; apagar: "esquece que eu ...", em skills/perfil.py).

V9.6.2 (perfil vivo): os fatos vão para modules/perfil_vivo.py (antes, frases soltas em memoria.json), cada um com
a categoria, a frase de origem, a data e a confiança. A IA nunca guarda assunto sensível (saúde, religião,
política, finanças detalhadas): esses só entram se o senhor disser "anota que eu ...". O que o senhor mandou
"não guardar mais" não volta. E a frase "preciso ligar pro dentista" vira uma pendência, para a memória proativa
lembrar se ela não virar lembrete nem tarefa.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Optional

from modules import memory, prefs, rota_ia
from modules.quick_replies import _norm

log = logging.getLogger("jarvis.memory_learn")

MAX_PER_TURN = 3
_ABOUT_ME = re.compile(
    r"\b(?:eu|meu|minha|meus|minhas|comigo|gosto|prefiro|adoro|amo|odeio|detesto|trabalho|moro|estudo|"
    r"sou|tenho|treino|costumo|sempre|nunca|quero|pretendo|meta|sonho)\b"
)
_SENSITIVE = re.compile(r"\b(?:senha|cpf|rg|cartao|conta bancaria|agencia|pix|token|codigo de seguranca|cvv)\b")
_STOP = re.compile(r"\b(?:pare|para|parar|nao)\s+(?:de\s+)?(?:aprender|guardar|memorizar)\b.*\b(?:mim|eu|minhas? coisas)\b")
_START = re.compile(r"\b(?:pode|volte a|voltar a|volta a)\s+(?:voltar a\s+)?(?:aprender|guardar|memorizar)\b.*\b(?:mim|eu)\b")

PROMPT = (
    "Tarefa interna (não é uma conversa): leia a frase do usuário e extraia FATOS DURADOUROS sobre ele "
    "(gostos e preferências, rotina, pessoas próximas e a relação com ele, metas, trabalho ou estudo, lugares, "
    "time do coração, hobbies). Escreva cada fato curto, em terceira pessoa, começando com verbo ou substantivo "
    "(ex.: \"Gosta de café sem açúcar\", \"Treina às 18h de segunda a sexta\", \"A esposa se chama Ana\"). "
    "NÃO inclua: coisas passageiras do momento (\"está cansado hoje\"), senhas, documentos, dados bancários, "
    "saúde, religião, política, finanças, nem fatos que já estão na lista de memórias. Só o que o usuário disse "
    "de si mesmo, sem deduzir. Se não houver nada duradouro, devolva []. "
    "Responda APENAS com um array JSON, no máximo 3 itens, sem nenhum texto fora dele. Cada item é um objeto "
    "{{\"fato\": texto, \"categoria\": gostos|rotina|pessoas|lugares|trabalho|jarvis|outros, \"confianca\": 0 a 1}} "
    "(jarvis = como ele quer que o JARVIS se comporte).\n\n"
    "Memórias que você já tem:\n{known}\n\nFrase do usuário: \"{message}\""
)


def enabled() -> bool:
    try:
        return bool(prefs._load().get("memory_auto_learn", True))  # noqa: SLF001
    except Exception:  # noqa: BLE001
        return True


def worth_trying(message: str) -> bool:
    norm = _norm(message or "")
    if len(norm.split()) < 4 or _SENSITIVE.search(norm):
        return False
    return bool(_ABOUT_ME.search(norm))


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"\w{3,}", _norm(text)) if w not in {"que", "com", "para", "dos", "das", "uma", "ele", "ela"}}


def is_duplicate(fact: str, known: list[str]) -> bool:
    new = _tokens(fact)
    if not new:
        return True
    for old in known:
        o = _tokens(old)
        if o and len(new & o) / min(len(new), len(o)) >= 0.75:
            return True
    return False


def parse_items(raw: str) -> list[dict]:
    """V9.6.2: [{fato, categoria, confianca}] (aceita também a resposta antiga, um array de textos)."""
    text = (raw or "").strip()
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        return []
    try:
        items = json.loads(text[start:end + 1])
    except ValueError:
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        cat, conf = None, 0.7
        if isinstance(it, dict):
            cat = it.get("categoria") if isinstance(it.get("categoria"), str) else None
            try:
                conf = float(it.get("confianca", 0.7))
            except (TypeError, ValueError):
                conf = 0.7
            it = it.get("fato")
        if not isinstance(it, str):
            continue
        fact = re.sub(r"\s+", " ", it).strip().rstrip(".")
        if 5 <= len(fact) <= 140 and not _SENSITIVE.search(_norm(fact)):
            # a IA nunca tem a última palavra: o teto é 0,9 (1 = o senhor confirmou)
            out.append({"fato": fact[:1].upper() + fact[1:], "categoria": cat, "confianca": max(0.3, min(conf, 0.9))})
    return out[:MAX_PER_TURN]


def parse_facts(raw: str) -> list[str]:
    return [i["fato"] for i in parse_items(raw)]


def _ask_llm(prompt: str) -> str:
    from services import llm_orchestrator

    return llm_orchestrator._call_llm(prompt, None, [], False)  # noqa: SLF001


async def learn_from(message: str) -> list[str]:
    """Roda em segundo plano depois da resposta. Devolve os fatos novos guardados."""
    from modules import perfil_vivo

    if not enabled():  # "pare de aprender sobre mim" vale também para as pendências
        return []
    try:  # V9.6.2: "preciso ligar pro dentista" vira pendência (a memória proativa lembra se não virar lembrete)
        await asyncio.to_thread(perfil_vivo.capture_pending, message or "")
    except Exception:  # noqa: BLE001 - a pendência é um extra; a resposta já foi dada
        log.exception("Não consegui anotar a pendência da frase")
    if not worth_trying(message):
        return []
    known = perfil_vivo.texts(60) + memory.facts(20)
    # V9.6.3: frase pessoal só vai para o Claude; nas outras, o que já sei de pessoal não acompanha
    rota = rota_ia.Decisao("privada" if rota_ia.privado(message) else "rapida")
    mostra = known if rota.rota == "privada" else [k for k in known if not rota_ia.tem_dado_pessoal(k)]
    prompt = PROMPT.format(known="\n".join(f"- {k}" for k in mostra) or "(nenhuma)", message=message.strip()[:600])
    token = rota_ia.usar(rota)
    try:
        raw = await asyncio.to_thread(_ask_llm, prompt)
    except Exception as exc:  # noqa: BLE001 - sem IA agora: tenta na próxima
        log.debug("Aprendizado da memória pulado: %s", exc)
        return []
    finally:
        rota_ia.largar(token)
    added = []
    for item in parse_items(raw):
        fact = item["fato"]
        if is_duplicate(fact, known + added):
            continue
        _saved, status = await asyncio.to_thread(perfil_vivo.add, fact, category=item["categoria"],
                                                 phrase=message.strip(), how="conversa", confidence=item["confianca"])
        if status == "novo":
            added.append(fact)
    if added:
        log.info("Memória: aprendi %d fato(s) novo(s).", len(added))
    return added


def handle_voice(norm: str) -> Optional[str]:
    """Liga/desliga o aprendizado sozinho."""
    if _STOP.search(norm):
        prefs.update(memory_auto_learn=False)
        return ("Certo, senhor. Paro de aprender sozinho sobre o senhor. O que já sei continua guardado; "
                "para ver, pergunte o que eu sei do senhor, e para apagar, diga esqueça e o assunto.")
    if _START.search(norm):
        prefs.update(memory_auto_learn=True)
        return "Pode deixar, senhor. Volto a guardar o que for importante nas nossas conversas."
    return None
