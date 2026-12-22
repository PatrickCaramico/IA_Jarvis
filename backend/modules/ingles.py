"""V9.6.3 (treinador de inglês): as frases, a revisão espaçada e o desafio aberto. As skills ficam em skills/treinador_ingles.py.

Revisão: errou, volta em 2 dias com OUTRA frase do mesmo jeito de falar; acertou, volta em 5 e depois em 14 dias; três acertos
seguidos aposentam. Tudo fica em data/ingles.json, neste PC: sem ranking e sem comparar com ninguém.
"""
from __future__ import annotations

import logging
import random
import re
import threading
import time
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any, Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.ingles")
_PATH = settings.DATA_DIR / "ingles.json"
ABERTO_S = 180
ERROU_DIAS, ACERTOU_DIAS = 2, {1: 5, 2: 14}
APOSENTA = 3
MAX_MINHAS = 100
OFERECE_POR = timedelta(hours=4)  # passou disso do horário escolhido, fica para amanhã

# id: (assunto, [(em português, [jeitos aceitos em inglês]), ...]). As frases de um mesmo id usam a mesma construção.
FRASES: dict[str, tuple[str, list[tuple[str, list[str]]]]] = {
    "about_to": ("jogo", [("Estou quase zerando o jogo.", ["I'm about to beat the game", "I'm about to finish the game"]),
                          ("Estou prestes a enfrentar o chefe.", ["I'm about to fight the boss", "I'm about to face the boss"])]),
    "run_out": ("jogo", [("Fiquei sem munição.", ["I ran out of ammo", "I'm out of ammo"]),
                         ("Fiquei sem poções.", ["I ran out of potions", "I'm out of potions"])]),
    "watch_out": ("jogo", [("Cuidado, tem um atrás de você!", ["Watch out, there's one behind you", "Look out, there's one behind you"]),
                           ("Cuidado, tem dois na sua esquerda!", ["Watch out, there are two on your left", "Look out, there are two on your left"])]),
    "cover": ("jogo", [("Me dá cobertura enquanto eu recarrego.", ["Cover me while I reload"]),
                       ("Me dá cobertura enquanto eu me curo.", ["Cover me while I heal"])]),
    "stuck": ("jogo", [("Estou travado nessa fase.", ["I'm stuck on this level"]), ("Estou travado nesse chefe.", ["I'm stuck on this boss"])]),
    "one_more": ("jogo", [("Vamos jogar mais uma partida.", ["Let's play one more match", "Let's play one more game"]),
                          ("Vamos tentar mais uma vez.", ["Let's try one more time", "Let's try again"])]),
    "worth": ("filme", [("Esse filme vale a pena.", ["This movie is worth it", "This movie is worth watching"]),
                        ("Essa série vale a pena.", ["This show is worth it", "This show is worth watching", "This series is worth watching"])]),
    "spoil": ("filme", [("Não me dá spoiler do final.", ["Don't spoil the ending", "Don't spoil the ending for me"]),
                        ("Não me dá spoiler do filme.", ["Don't spoil the movie", "Don't spoil the movie for me"])]),
    "what_about": ("filme", [("Sobre o que é esse filme?", ["What is this movie about"]), ("Sobre o que é esse livro?", ["What is this book about"])]),
    "looking_forward": ("filme", [("Estou ansioso para ver esse filme.", ["I'm looking forward to seeing this movie", "I can't wait to see this movie"]),
                                  ("Estou ansioso para jogar isso.", ["I'm looking forward to playing this", "I can't wait to play this"])]),
    "used_to": ("filme", [("Eu costumava assistir isso quando era criança.", ["I used to watch this when I was a kid", "I used to watch this when I was a child"]),
                          ("Eu costumava jogar isso quando era criança.", ["I used to play this when I was a kid", "I used to play this when I was a child"])]),
    "how_much": ("compras", [("Quanto custa essa camiseta?", ["How much is this T-shirt", "How much does this T-shirt cost"]),
                             ("Quanto custam esses tênis?", ["How much are these sneakers", "How much do these sneakers cost"])]),
    "try_on": ("compras", [("Posso experimentar essa jaqueta?", ["Can I try on this jacket", "Can I try this jacket on"]),
                           ("Posso experimentar esse tênis?", ["Can I try on these sneakers", "Can I try these sneakers on"])]),
    "just_looking": ("compras", [("Só estou olhando, obrigado.", ["I'm just looking, thanks", "I'm just looking, thank you"]),
                                 ("Só estou esperando um amigo.", ["I'm just waiting for a friend"])]),
    "bigger": ("compras", [("Tem um tamanho maior?", ["Do you have a bigger size", "Do you have a larger size"]),
                           ("Tem uma cor mais clara?", ["Do you have a lighter color"])]),
    "by_card": ("compras", [("Posso pagar com cartão?", ["Can I pay by card", "Can I pay with a card"]),
                            ("Posso pagar em dinheiro?", ["Can I pay in cash", "Can I pay cash"])]),
    "need_to": ("rotina", [("Preciso acordar cedo amanhã.", ["I need to wake up early tomorrow", "I have to wake up early tomorrow"]),
                           ("Preciso dormir cedo hoje.", ["I need to go to bed early today", "I need to go to bed early tonight", "I need to sleep early today"])]),
    "on_my_way": ("rotina", [("Estou a caminho.", ["I'm on my way"]), ("Estou a caminho de casa.", ["I'm on my way home"])]),
    "running_late": ("rotina", [("Estou um pouco atrasado.", ["I'm running a little late", "I'm a little late", "I'm a bit late"]),
                                ("Vou me atrasar dez minutos.", ["I'll be ten minutes late", "I'm going to be ten minutes late"])]),
    "how_long": ("rotina", [("Quanto tempo leva para chegar lá?", ["How long does it take to get there"]),
                            ("Quanto tempo leva para cozinhar?", ["How long does it take to cook"])]),
    "feel_like": ("rotina", [("Estou com vontade de comer pizza.", ["I feel like eating pizza", "I feel like having pizza"]),
                             ("Estou com vontade de ficar em casa.", ["I feel like staying home", "I feel like staying at home"])]),
    "forgot": ("rotina", [("Esqueci de trancar a porta.", ["I forgot to lock the door"]), ("Esqueci de comprar leite.", ["I forgot to buy milk"])]),
}
_CONTRACOES = (("won't", "will not"), ("can't", "can not"), ("cannot", "can not"), ("let's", "let us"), ("n't", " not"), ("'re", " are"),
               ("'m", " am"), ("'ll", " will"), ("'ve", " have"), ("'d", " would"), ("'s", " is"))
_COMUNS = set("i you he she it we they my your his her this that these those the an is are am was were be been have has had does did will would "
              "can could should not to of in on at for with from about and or but what when where who how why there here one more time want need "
              "like go get let us just some any please thanks thank".split())

_lock = threading.RLock()
_aberto: dict[str, Any] = {}


def norma(texto: str) -> str:
    """Para comparar respostas em inglês: sem maiúsculas, sem pontuação e com as contrações abertas."""
    t = unicodedata.normalize("NFKD", (texto or "").replace("’", "'")).encode("ascii", "ignore").decode().lower()
    for a, b in _CONTRACOES:
        t = t.replace(a, b)
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", t.replace("t-shirt", "tshirt").replace("t shirt", "tshirt")).split())


# ------------------------------------------------------------------ dados
def ler() -> dict[str, Any]:
    try:
        d = safe_io.read_json(_PATH)
    except FileNotFoundError:
        d = {}
    except (OSError, ValueError):
        log.exception("Inglês: não consegui ler %s", _PATH.name)
        d = {}
    d = dict(d) if isinstance(d, dict) else {}
    d["horario"] = d.get("horario") or ""
    d["itens"] = d["itens"] if isinstance(d.get("itens"), dict) else {}
    d["minhas"] = [m for m in d.get("minhas") or [] if isinstance(m, dict) and m.get("id") and m.get("frases")]
    d["dia"] = d["dia"] if isinstance(d.get("dia"), dict) else {}
    return d


def _gravar(d: dict[str, Any]) -> None:
    safe_io.write_json(_PATH, d)


def _banco(d: dict[str, Any]) -> dict[str, tuple[str, list]]:
    return {**FRASES, **{m["id"]: ("minhas", m["frases"]) for m in d["minhas"]}}


def _hoje() -> date:
    return date.today()


# ------------------------------------------------------------------ escolher e abrir
def escolher(d: dict[str, Any]) -> tuple[str, int]:
    """(id, qual frase). Primeiro a revisão vencida, depois uma nova de outro assunto; aposentada só se não sobrar nada."""
    banco, itens, hoje = _banco(d), d["itens"], _hoje().isoformat()
    vivos = {k: v for k, v in itens.items() if k in banco and not v.get("aposentada")}
    vencidas = sorted((v["volta"], k) for k, v in vivos.items() if v.get("volta", "") <= hoje)
    if vencidas:
        k = vencidas[0][1]
        return k, int(itens[k].get("frase", 0)) % len(banco[k][1])
    novas = [k for k in banco if k not in itens]
    if novas:
        minhas = [k for k in novas if banco[k][0] == "minhas"]
        outras = [k for k in novas if banco[k][0] != d.get("assunto")]
        return random.choice(minhas or outras or novas), 0  # noqa: S311 - sorteio de frase
    if vivos:
        k = min(vivos, key=lambda x: vivos[x].get("volta", ""))
    else:
        k = min((x for x in itens if x in banco), key=lambda x: itens[x].get("aposentada") or "")
    return k, int(itens[k].get("frase", 0)) % len(banco[k][1])


def abrir() -> dict[str, Any]:
    with _lock:
        d = ler()
        k, n = escolher(d)
        assunto, frases = _banco(d)[k]
        pt, en = frases[n]
        d["assunto"], d["dia"] = assunto, {"data": _hoje().isoformat(), "estado": "feito"}
        _gravar(d)
        _aberto.clear()
        _aberto.update(id=k, frase=n, pt=pt, en=list(en), ate=time.time() + ABERTO_S)
        return dict(_aberto)


def aberto() -> Optional[dict[str, Any]]:
    with _lock:
        if _aberto and time.time() > _aberto["ate"]:
            _aberto.clear()  # não respondeu: sem cobrança, e a frase não conta como erro
        return dict(_aberto) or None


def fechar() -> None:
    with _lock:
        _aberto.clear()


def parece_resposta(texto: str) -> bool:
    """A frase é inglês? "Que horas são" no meio do desafio continua sendo um pedido normal."""
    a = aberto()
    palavras = norma(texto).split()
    if not a or not palavras:
        return False
    alvo = _COMUNS | {p for e in a["en"] for p in norma(e).split()} - {"a", "me", "do", "no", "as"}
    return sum(p in alvo for p in palavras) / len(palavras) >= 0.4


def certa(resposta: str, aceitas: list[str]) -> bool:
    return norma(resposta) in {norma(e) for e in aceitas}


def registrar(k: str, frase: int, acertou: Optional[bool]) -> dict[str, Any]:
    """Anota o resultado e quando a frase volta. None = não deu para conferir: volta em 2 dias, sem contar como erro."""
    with _lock:
        d = ler()
        banco = _banco(d)
        i = d["itens"].setdefault(k, {"acertos": 0, "vezes": 0})
        i["vezes"] = int(i.get("vezes") or 0) + 1
        i["acertos"] = int(i.get("acertos") or 0) + 1 if acertou else 0 if acertou is False else int(i.get("acertos") or 0)
        i["frase"] = (frase + 1) % len(banco[k][1]) if k in banco else 0  # volta disfarçada: outra frase do mesmo jeito
        if i["acertos"] >= APOSENTA:
            i["aposentada"] = _hoje().isoformat()
        else:
            i.pop("aposentada", None)
            i["volta"] = (_hoje() + timedelta(days=ACERTOU_DIAS[i["acertos"]] if acertou else ERROU_DIAS)).isoformat()
        _gravar(d)
        return dict(i)


def guardar_frase(frases: list[tuple[str, list[str]]]) -> bool:
    """Uma frase que o senhor quis saber entra nos próximos desafios."""
    with _lock:
        d = ler()
        chave = "minha_" + re.sub(r"\W+", "_", norma(frases[0][1][0]))[:60]
        if any(m["id"] == chave for m in d["minhas"]):
            return False
        d["minhas"] = [*d["minhas"], {"id": chave, "frases": [[pt, list(en)] for pt, en in frases]}][-MAX_MINHAS:]
        _gravar(d)
        return True


# ------------------------------------------------------------------ sugestão do dia
def definir_horario(hhmm: str) -> None:
    with _lock:
        _gravar({**ler(), "horario": hhmm})


def _estado_do_dia(d: dict[str, Any]) -> str:
    return d["dia"].get("estado", "") if d["dia"].get("data") == _hoje().isoformat() else ""


def marcar_dia(estado: str) -> None:
    with _lock:
        _gravar({**ler(), "dia": {"data": _hoje().isoformat(), "estado": estado}})


def adiar() -> str:
    fechar()
    marcar_dia("adiado")
    return "Sem problema, senhor. Hoje não toco mais no assunto."


def oferecido_hoje() -> bool:
    return _estado_do_dia(ler()) == "oferecido"


def hora_de_oferecer(agora: datetime) -> bool:
    """É o horário escolhido, e hoje ainda não teve sugestão, desafio nem "hoje não"?"""
    d = ler()
    if not d["horario"] or _estado_do_dia(d):
        return False
    h, m = map(int, d["horario"].split(":"))
    inicio = agora.replace(hour=h, minute=m, second=0, microsecond=0)
    return inicio <= agora < inicio + OFERECE_POR


def progresso() -> dict[str, int]:
    itens = ler()["itens"].values()
    apos = sum(1 for i in itens if i.get("aposentada"))
    return {"praticadas": len(itens), "aposentadas": apos, "voltam": len(itens) - apos}
