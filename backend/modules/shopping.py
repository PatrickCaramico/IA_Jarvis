"""V6.0: lista de compras por voz, com caixinhas no celular e na central.

"Jarvis, coloca leite na lista"             -> adiciona (vários de uma vez: "leite, pão e ovos")
"Jarvis, adiciona café na lista de compras"
"Jarvis, comprei o leite"                   -> marca como comprado
"Jarvis, tira o pão da lista"               -> remove
"Jarvis, o que tem na lista de compras?"    -> lê o que falta comprar
"Jarvis, limpa a lista de compras"          -> apaga o que já foi comprado (ou tudo: "limpa a lista inteira")

Um arquivo por pessoa (modules/profiles.py). As telas recebem o evento "shopping" quando a lista muda.

V9.6.3 (lista inteligente, Fase A do roadmap):
"Jarvis, coloca 2 litros de leite na lista"  -> guarda a quantidade ("2 litros") à parte do item
"Jarvis, o que falta comprar?"               -> com mais de 4 itens, lê agrupado por setor (hortifruti, frios…)
"Jarvis, o que está acabando?"               -> itens que o senhor compra com frequência e já passaram do intervalo
Cada item ganha um setor (dicionário simples, sem IA) e cada "comprei" entra no histórico (compras_historico.json),
de onde sai a sugestão de recorrentes. A tela agrupa por setor; o celular usa a mesma central.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Optional

from config import settings
from core import safe_io
from modules.quick_replies import _norm

log = logging.getLogger("jarvis.shopping")
_PATH = settings.DATA_DIR / "compras.json"
HIST_PATH = settings.DATA_DIR / "compras_historico.json"  # V9.6.3: quando cada item foi comprado
MAX_ITEMS = 80
HIST_MAX = 12          # últimas compras guardadas por item
RECORRENTE_MIN = 3     # compras para virar "recorrente"
SUGESTOES_MAX = 4

# V9.6.3: setor de cada item, na ordem de um mercado. Palavras sem acento; vale a primeira que aparecer no nome.
SETORES: list[tuple[str, tuple[str, ...]]] = [
    ("Hortifruti", ("banana", "maca", "laranja", "limao", "tomate", "alface", "cebola", "alho", "batata", "cenoura",
                    "fruta", "verdura", "legume", "abacate", "mamao", "uva", "morango", "abobrinha", "pepino",
                    "pimentao", "brocolis", "couve", "cheiro verde", "salsinha", "melancia", "abacaxi", "manga")),
    ("Padaria", ("pao", "paes", "bisnaguinha", "bolo", "torrada", "croissant", "rosca")),
    ("Frios e laticínios", ("leite", "queijo", "presunto", "iogurte", "manteiga", "requeijao", "mortadela",
                            "peito de peru", "margarina", "creme de leite", "nata", "salame")),
    ("Carnes e ovos", ("carne", "frango", "peixe", "linguica", "bacon", "ovo", "patinho", "alcatra", "picanha",
                       "costela", "file", "hamburguer", "salsicha", "camarao", "atum")),
    ("Mercearia", ("arroz", "feijao", "macarrao", "acucar", "cafe", "farinha", "oleo", "azeite", "sal", "molho",
                   "biscoito", "bolacha", "cereal", "aveia", "achocolatado", "tempero", "milho", "ervilha",
                   "extrato", "maionese", "ketchup", "mostarda", "chocolate", "pipoca", "granola", "fuba", "vinagre")),
    ("Bebidas", ("agua", "refrigerante", "suco", "cerveja", "vinho", "energetico", "cha", "coca", "guarana")),
    ("Congelados", ("sorvete", "pizza", "lasanha", "congelado", "nuggets", "polpa", "gelo")),
    ("Limpeza", ("detergente", "sabao", "amaciante", "desinfetante", "agua sanitaria", "esponja", "alvejante",
                 "limpador", "multiuso", "saco de lixo", "vassoura", "pano", "lustra")),
    ("Higiene", ("papel higienico", "sabonete", "shampoo", "xampu", "condicionador", "pasta de dente", "creme dental",
                 "escova", "desodorante", "fio dental", "absorvente", "algodao", "cotonete", "barbear", "fralda")),
    ("Pet", ("racao", "areia", "petisco")),
]
OUTROS = "Outros"
ORDEM_SETORES = [nome for nome, _ in SETORES] + [OUTROS]

# "2 litros de leite", "1kg de carne", "3 pacotes de café", "uma dúzia de ovos", "2 leites"
_NUM = r"(?:\d+(?:[.,]\d+)?|um|uma|dois|duas|tres|três|quatro|cinco|seis|meia|meio)"
_UNID = (r"(?:kg|quilos?|kilos?|g|gramas?|l|litros?|ml|pacotes?|caixas?|latas?|garrafas?|duzias?|dúzias?|unidades?"
         r"|potes?|sacos?|fardos?|rolos?|bandejas?|vidros?|maços?|macos?)")
_QTD_RX = re.compile(rf"^(?P<q>{_NUM}\s*{_UNID}|meia\s+duzia|meia\s+dúzia)\s+(?:de\s+)?(?P<t>.+)$", re.I)
_QTD_SO_NUM = re.compile(r"^(?P<q>\d+)\s+(?P<t>.+)$")

_broadcast = None  # injetado em core/speech.py (avisa as telas)


def configure(broadcast=None) -> None:
    global _broadcast
    _broadcast = broadcast


def _load() -> list[dict]:
    # V9.6.3: safe_io (gravação atômica e cópia do arquivo estragado), no lugar do read_text/write_text direto
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        log.exception("Lista de compras: não consegui ler %s", _PATH.name)
        return []
    return [i for i in data if isinstance(i, dict) and i.get("texto")] if isinstance(data, list) else []


def _save(items: list[dict]) -> None:
    safe_io.write_json(_PATH, items)


def setor_de(texto: str) -> str:
    """V9.6.3: setor do mercado pelo nome do item ("Detergente" -> "Limpeza"). Sem palavra conhecida: "Outros"."""
    n = f" {_norm(texto)} "
    for nome, palavras in SETORES:
        for w in palavras:
            if re.search(rf"\b{re.escape(w)}s?\b", n):
                return nome
    return OUTROS


def split_qtd(texto: str) -> tuple[str, str]:
    """V9.6.3: "2 litros de leite" -> ("Leite", "2 litros"); "2 leites" -> ("Leites", "2"); "leite" -> ("Leite", "")."""
    t = _clean(texto)
    m = _QTD_RX.match(t) or _QTD_SO_NUM.match(t)
    if m and m.group("t").strip():
        q, t = m.group("q").strip(), _clean(m.group("t"))
    else:
        q = ""
    return (t[:1].upper() + t[1:]) if t else "", q[:20]


def _with_sector(item: dict) -> dict:
    """Itens antigos (antes da V9.6.3) não tinham setor: calcula na leitura, sem regravar o arquivo."""
    if not item.get("setor"):
        item = {**item, "setor": setor_de(item.get("texto", ""))}
    item.setdefault("qtd", "")
    return item


def list_items() -> list[dict]:
    """Primeiro o que falta comprar (na ordem em que entrou), depois o que já foi comprado."""
    items = [_with_sector(i) for i in _load()]
    return sorted(items, key=lambda i: (bool(i.get("comprado")), i.get("id", 0)))


# ---- V9.6.3: histórico e recorrentes ----

def _hist() -> dict:
    try:
        data = safe_io.read_json(HIST_PATH)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.exception("Lista de compras: não consegui ler o histórico")
        return {}
    return data if isinstance(data, dict) else {}


def _record_bought(items: list[dict], when: Optional[datetime] = None) -> None:
    """Anota a data da compra de cada item (máx. HIST_MAX por item). Falha aqui não pode estragar o "comprei"."""
    try:
        hist = _hist()
        dia = (when or datetime.now()).strftime("%Y-%m-%d")
        for it in items:
            key = _norm(it.get("texto", ""))
            if not key:
                continue
            ent = hist.get(key) if isinstance(hist.get(key), dict) else {"texto": it.get("texto", ""), "datas": []}
            datas = [d for d in ent.get("datas", []) if isinstance(d, str)]
            if not datas or datas[-1] != dia:   # duas vezes no mesmo dia contam como uma compra
                datas.append(dia)
            ent["datas"] = datas[-HIST_MAX:]
            ent["texto"] = it.get("texto", ent.get("texto", ""))
            hist[key] = ent
        safe_io.write_json(HIST_PATH, hist)
    except Exception:  # noqa: BLE001
        log.exception("Lista de compras: não consegui gravar o histórico")


def acabando(now: Optional[datetime] = None) -> list[dict]:
    """Itens comprados pelo menos RECORRENTE_MIN vezes cujo intervalo médio já passou desde a última compra
    e que não estão na lista agora. Ordem: o mais atrasado primeiro."""
    now = now or datetime.now()
    pendentes = {_norm(i["texto"]) for i in _load() if not i.get("comprado")}
    out = []
    for key, ent in _hist().items():
        if _norm(key) in pendentes or not isinstance(ent, dict):
            continue
        try:
            datas = sorted(datetime.strptime(d, "%Y-%m-%d") for d in ent.get("datas", []))
        except (TypeError, ValueError):
            continue
        if len(datas) < RECORRENTE_MIN:
            continue
        gaps = [(b - a).days for a, b in zip(datas, datas[1:]) if (b - a).days > 0]
        if not gaps:
            continue
        media = sum(gaps) / len(gaps)
        passou = (now - datas[-1]).days
        if passou >= max(1, round(media)):
            out.append({"texto": ent.get("texto") or key, "media_dias": round(media), "dias": passou,
                        "atraso": passou / media})
    out.sort(key=lambda x: -x["atraso"])
    return out[:SUGESTOES_MAX]


def _clean(text: str) -> str:
    text = re.sub(r"\s+", " ", (text or "").strip(" .,!?;:"))
    return text[:60]


def add(texts: list[str]) -> list[dict]:
    items = _load()
    added = []
    pending_norms = {_norm(i["texto"]) for i in items if not i.get("comprado")}
    for raw in texts:
        text, qtd = split_qtd(raw)  # V9.6.3: "2 litros de leite" -> "Leite" + "2 litros"
        if not text:
            continue
        if _norm(text) in pending_norms:
            if qtd:  # já estava na lista: só atualiza a quantidade
                for i in items:
                    if not i.get("comprado") and _norm(i["texto"]) == _norm(text):
                        i["qtd"] = qtd
                        added.append(i)
            continue
        # se já estava comprado, volta para a lista
        again = next((i for i in items if _norm(i["texto"]) == _norm(text)), None)
        if again:
            again["comprado"] = False
            again["qtd"] = qtd
            again.setdefault("setor", setor_de(again["texto"]))
            added.append(again)
        else:
            if len(items) >= MAX_ITEMS:
                break
            new = {"id": max((i.get("id", 0) for i in items), default=0) + 1, "texto": text,
                   "qtd": qtd, "setor": setor_de(text),
                   "comprado": False, "criado_em": datetime.now().strftime("%Y-%m-%d %H:%M")}
            items.append(new)
            added.append(new)
        pending_norms.add(_norm(text))
    _save(items)
    return added


def _find(items: list[dict], text: str) -> Optional[dict]:
    want = _norm(_clean(text))
    if not want:
        return None
    exact = next((i for i in items if _norm(i["texto"]) == want), None)
    return exact or next((i for i in items if want in _norm(i["texto"]) or _norm(i["texto"]) in want), None)


def set_bought(item_id: int, bought: bool = True) -> Optional[dict]:
    items = _load()
    for i in items:
        if i.get("id") == item_id:
            novo = bool(bought) and not i.get("comprado")
            i["comprado"] = bool(bought)
            _save(items)
            if novo:
                _record_bought([i])  # V9.6.3: a caixinha da tela também alimenta os recorrentes
            return i
    return None


def remove(item_id: int) -> bool:
    items = _load()
    left = [i for i in items if i.get("id") != item_id]
    if len(left) == len(items):
        return False
    _save(left)
    return True


def clear(only_bought: bool = True) -> int:
    items = _load()
    left = [i for i in items if not i.get("comprado")] if only_bought else []
    _save(left)
    return len(items) - len(left)


async def announce() -> None:
    if _broadcast:
        try:
            await _broadcast({"type": "shopping", "items": list_items()})
        except Exception as exc:  # noqa: BLE001
            log.debug("Não consegui avisar as telas da lista: %s", exc)


def _split(text: str) -> list[str]:
    """ "leite, pão e ovos" -> ["leite", "pão", "ovos"] """
    parts = re.split(r",|\s+e\s+", text)
    return [p for p in (_clean(re.sub(r"^(?:o|a|os|as|um|uma|uns|umas|de|do|da)\s+", "", p.strip())) for p in parts) if p]


def _spoken(items: list[dict]) -> str:
    names = [(f"{i['qtd']} de {i['texto'].lower()}" if i.get("qtd") and not str(i["qtd"]).isdigit()
              else f"{i['qtd']} {i['texto'].lower()}" if i.get("qtd") else i["texto"].lower()) for i in items]
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " e " + names[-1]


def _spoken_pending(pending: list[dict]) -> str:
    """V9.6.3: até 4 itens, numa frase só; mais que isso, por setor (na ordem do mercado), para dar para seguir."""
    if len(pending) <= 4:
        return f"Na lista de compras: {_spoken(pending)}."
    grupos: dict[str, list[dict]] = {}
    for it in pending:
        grupos.setdefault(it.get("setor") or setor_de(it["texto"]), []).append(it)
    partes = [f"{nome.lower()}: {_spoken(grupos[nome])}" for nome in ORDEM_SETORES if nome in grupos]
    return f"Na lista de compras, {len(pending)} itens. " + ". ".join(p[:1].upper() + p[1:] for p in partes) + "."


def _spoken_acabando(sug: list[dict]) -> str:
    return _spoken([{"texto": s["texto"]} for s in sug])


async def handle_voice(message: str) -> Optional[str]:
    t = _norm(message)  # sem acento e sem pontuação: para reconhecer o pedido
    t = re.sub(r"^(?:jarvis|ei jarvis)[,\s]+", "", t)
    # o texto original (com acento e vírgula) é de onde saem os nomes dos itens
    low = re.sub(r"^\s*(?:ei\s+)?jarvis[,\s]+", "", (message or "").lower()).strip(" .!?")
    # V9.6.3: "o que falta comprar?" e "o que está acabando?" (sem a palavra "lista")
    if re.search(r"^(?:o\s+)?(?:que|oque|o que)\s+(?:(?:eu\s+)?(?:falta|preciso|tenho que)\s+comprar|(?:ta|esta)\s+(?:acabando|faltando)"
                 r"(?:\s+(?:em\s+)?casa)?)\b", t) or re.search(r"\b(?:sugere|sugira|sugestao de|sugestoes de)\s+compras?\b", t):
        if "acabando" in t or "faltando" in t or "sugest" in t or "suger" in t:
            sug = acabando()
            if not sug:
                return "Ainda não vi nada acabando, senhor. Conforme o senhor marca o que comprou, eu aprendo o ritmo."
            return (f"Pelo seu ritmo, devem estar acabando: {_spoken_acabando(sug)}. "
                    "Quer algum? Diga, por exemplo, \"coloca " + sug[0]["texto"].lower() + " na lista\".")
        t = "o que falta na lista"
    if "lista" not in t and not re.match(r"^(?:ja\s+)?comprei\b", t):
        return None
    if "lista de tarefa" in t:
        return None  # é a lista de tarefas (modules/tasks.py)

    # o que tem na lista?
    if re.search(r"\b(?:o que|oque|que)\s+(?:tem|falta|ta|esta)\b.*\blista\b|\b(?:le|ler|mostra|mostrar|ver)\s+(?:a\s+)?lista de compras\b|^lista de compras\??$", t):
        pending = [i for i in list_items() if not i.get("comprado")]
        sug = acabando()
        extra = f" Talvez esteja acabando também: {_spoken_acabando(sug[:2])}." if sug else ""
        if not pending:
            return "A lista de compras está vazia, senhor." + extra
        return _spoken_pending(pending) + extra

    # limpar
    m = re.search(r"\b(?:limpa|limpe|apaga|apague|zera|zere)\s+(?:a\s+)?lista(?: de compras)?(\s+inteira| toda|\s+tudo)?\b", t)
    if m:
        n = clear(only_bought=not m.group(1))
        await announce()
        return (f"Pronto: tirei {n} {'item' if n == 1 else 'itens'} da lista." if n
                else "Não havia nada comprado para tirar da lista.")

    # comprei X
    m = re.match(r"^(?:j[aá]\s+)?comprei\s+(.+)$", low)
    if m:
        items = _load()
        done = []
        for name in _split(m.group(1)):
            it = _find([i for i in items if not i.get("comprado")], name)
            if it:
                it["comprado"] = True
                done.append(it)
        if not done:
            return None if "lista" not in t else "Não achei isso na lista de compras."
        _save(items)
        _record_bought(done)
        await announce()
        return f"Marquei {_spoken(done)} como comprado."

    # tira X da lista
    m = re.search(r"\b(?:tira|tire|remove|remova|apaga|apague)\s+(.+?)\s+da\s+lista(?: de compras)?\b", low)
    if m:
        items = _load()
        gone = []
        for name in _split(m.group(1)):
            it = _find(items, name)
            if it:
                items = [i for i in items if i is not it]
                gone.append(it)
        if not gone:
            return "Não achei isso na lista de compras."
        _save(items)
        await announce()
        return f"Tirei {_spoken(gone)} da lista."

    # coloca X na lista (de compras)
    m = re.search(r"\b(?:coloca|coloque|bota|bote|p[oõ]e|ponha|adiciona|adicione|inclui|inclua|anota|anote)\s+(.+?)\s+(?:na|à|a)\s+lista(?: de compras| do mercado)?\s*$", low) \
        or re.search(r"^lista de compras[:,]?\s+(.+)$", low)
    if m:
        names = _split(m.group(1))
        if not names:
            return None
        added = add(names)
        await announce()
        if not added:
            return f"{_spoken([{'texto': n} for n in names]).capitalize()} já está na lista."
        return f"Coloquei {_spoken(added)} na lista de compras."
    return None
