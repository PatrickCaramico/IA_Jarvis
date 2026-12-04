"""V9.6.2: panorama do mercado financeiro, falado item por item com o "palco do mercado" em volta do orbe.

"Como está o mercado?" → o JARVIS abre o painel "Panorama" e fala um item por vez (Ibovespa, dólar, exterior,
bitcoin e o ativo do usuário que mais se mexeu). A cada item a central troca o destaque: à esquerda o item
falado (rótulo, nome, frase curta e valor), atrás do orbe o gráfico do dia, à direita a coluna de cotações com
o item falado aceso. No fim o palco some e fica só o orbe.

Fontes públicas e gratuitas, sem chave (services/quotes.py): AwesomeAPI para o dólar e o bitcoin, o gráfico do
Yahoo Finance para índices, ações e FIIs. Cada consulta tem prazo e cache de 60 s. Nunca inventa número: o item
sem dado vira "não consegui a cotação de ... agora" na fala e some da tela. Nada de recomendação de investimento.

A lista de ativos do usuário fica em data/mercado.json ({"ativos": ["MXRF11", ...], "briefing": false}); ele
muda por voz ("acompanhe o MXRF11", "pare de acompanhar o MXRF11"). `briefing_line()` deixa pronta a linha
opcional de mercado do briefing da manhã (desligada por padrão: "briefing": true no mesmo arquivo).
"""
from __future__ import annotations

import asyncio
import logging
import re
import uuid
from pathlib import Path
from typing import Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, skill
from services import quotes

log = logging.getLogger("jarvis.skills.mercado")

_PATH: Path = settings.DATA_DIR / "mercado.json"
FETCH_TIMEOUT_S = 7.0  # prazo de cada consulta (as consultas correm em paralelo)
MAX_ASSETS = 12
STABLE_PCT = 0.005  # abaixo disso (em %), "fica estável"
TICKER_RE = re.compile(r"^[A-Z]{4}\d{1,2}$")  # ações e FIIs da B3 (PETR4, MXRF11)

# chave → (símbolo no Yahoo, nome na tela, nome falado, rótulo pequeno)
_INDEXES = {
    "ibov": ("^BVSP", "Ibovespa", "o Ibovespa", "BOLSA"),
    "sp500": ("^GSPC", "S&P 500", "o S e P 500", "EXTERIOR"),
    "nasdaq": ("^IXIC", "Nasdaq", "a Nasdaq", "EXTERIOR"),
}
_FOCUS = ("panorama", "ibovespa", "dolar", "exterior", "bitcoin", "ativos")
_FOCUS_WORDS = {
    "ibovespa": "ibovespa", "ibov": "ibovespa", "bolsa": "ibovespa", "dolar": "dolar", "bitcoin": "bitcoin",
    "btc": "bitcoin", "nasdaq": "exterior", "s p 500": "exterior", "s p": "exterior", "sp 500": "exterior",
    "bolsa americana": "exterior", "exterior": "exterior",
}


# ===================================================================== configuração (lista de ativos)
def load_config() -> dict:
    try:
        data = safe_io.read_json(_PATH) if _PATH.exists() else {}
    except Exception:  # noqa: BLE001 - arquivo ilegível: segue com a lista vazia, mas fica no log
        log.exception("Não consegui ler %s", _PATH)
        data = {}
    if not isinstance(data, dict):
        data = {}
    assets = [str(t).upper() for t in data.get("ativos") or [] if TICKER_RE.match(str(t).upper())]
    return {"ativos": assets[:MAX_ASSETS], "briefing": bool(data.get("briefing", False))}


def save_config(cfg: dict) -> None:
    safe_io.write_json(_PATH, {"ativos": cfg.get("ativos", [])[:MAX_ASSETS], "briefing": bool(cfg.get("briefing"))})


# ===================================================================== formatação (tela e fala)
def fmt_num(value: float, decimals: int = 2) -> str:
    """Número no jeito brasileiro: 176.573 / 5,5582 / 7.297,49."""
    return f"{value:,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def fmt_pct(pct: float) -> str:
    """Variação para a tela: +1,60% / −0,13%."""
    sign = "+" if pct > 0 else ("−" if pct < 0 else "")
    return f"{sign}{fmt_num(abs(pct), 2)}%"


def move_words(pct: float) -> str:
    """A variação em palavras, para a voz: "sobe 1,60 por cento" / "cai 0,13 por cento" / "fica estável"."""
    if abs(pct) < STABLE_PCT:
        return "fica estável"
    return f"{'sobe' if pct > 0 else 'cai'} {fmt_num(abs(pct), 2)} por cento"


def closed_words(pct: float) -> str:
    """O mesmo, para o pregão já encerrado: "com queda de 0,13 por cento"."""
    if abs(pct) < STABLE_PCT:
        return "estável"
    return f"com {'alta' if pct > 0 else 'queda'} de {fmt_num(abs(pct), 2)} por cento"


def _index_value(price: float) -> str:
    return fmt_num(price, 0) if price >= 10000 else fmt_num(price, 2)


def _short_series(series: list, limit: int = 60) -> list:
    """Até `limit` pontos (o gráfico atrás do orbe não precisa de mais)."""
    if len(series) <= limit:
        return list(series)
    step = len(series) / limit
    return [series[int(i * step)] for i in range(limit - 1)] + [series[-1]]


# ===================================================================== consultas
async def _fetch(fn, *args):
    return await asyncio.wait_for(asyncio.to_thread(fn, *args), timeout=FETCH_TIMEOUT_S)


async def _chart(symbol: str) -> Optional[dict]:
    try:
        return quotes.chart_summary(await _fetch(quotes.fetch_chart, symbol))
    except Exception:  # noqa: BLE001 - rede, prazo, 404 ou resposta torta: o item fica sem dado (e no log)
        log.warning("Cotação de %s indisponível", symbol, exc_info=True)
        return None


async def _rates() -> Optional[dict]:
    try:
        raw = await _fetch(quotes.fetch_rates)
        out = {}
        for key in ("USDBRL", "BTCBRL"):
            info = raw.get(key) or {}
            if "bid" in info and "pctChange" in info:
                out[key] = {"price": float(info["bid"]), "pct": float(info["pctChange"])}
        return out
    except Exception:  # noqa: BLE001
        log.warning("Câmbio indisponível (AwesomeAPI)", exc_info=True)
        return None


def _needs(focus: str, ticker: str = "") -> tuple[set, bool, bool]:
    """O que consultar para o foco: (chaves de índice, câmbio?, ativos do usuário?)."""
    if focus == "ibovespa":
        return {"ibov"}, False, False
    if focus == "exterior":
        return {"sp500", "nasdaq"}, False, False
    if focus in ("dolar", "bitcoin"):
        return set(), True, False
    if focus == "ativos" or ticker:
        return set(), False, True
    return {"ibov", "sp500", "nasdaq"}, True, True


async def collect(focus: str = "panorama", ticker: str = "") -> dict:
    """Busca tudo em paralelo. Devolve {"charts": {chave: resumo|None}, "rates": {...}|None, "assets": {...}}."""
    index_keys, want_rates, want_assets = _needs(focus, ticker)
    assets = [ticker] if ticker else (load_config()["ativos"] if want_assets else [])
    jobs: dict = {k: _chart(_INDEXES[k][0]) for k in index_keys}
    jobs.update({f"asset:{t}": _chart(f"{t}.SA") for t in assets})
    if want_rates:
        jobs["rates"] = _rates()
    values = await asyncio.gather(*jobs.values())
    got = dict(zip(jobs.keys(), values))
    return {
        "charts": {k: got.get(k) for k in index_keys},
        "rates": got.get("rates") if want_rates else None,
        "assets": {t: got.get(f"asset:{t}") for t in assets},
        "want_rates": want_rates,
    }


# ===================================================================== itens (o que a voz fala e a tela mostra)
def _item(key: str, **kw) -> dict:
    base = {"key": key, "ok": True, "tag": "", "name": "", "value": "", "unit": "", "pct": None, "pct_text": "",
            "sub": "", "series": [], "keys": [key], "say": ""}
    base.update(kw)
    return base


def _missing(key: str, name: str, tag: str, say: str) -> dict:
    return _item(key, ok=False, tag=tag, name=name, say=say)


def item_ibov(chart: Optional[dict]) -> dict:
    if not chart:
        return _missing("ibov", "Ibovespa", "BOLSA", "Não consegui a cotação do Ibovespa agora.")
    value, pct = _index_value(chart["price"]), chart["pct"]
    if chart["open"]:
        say = f"O Ibovespa está em {value} pontos e {move_words(pct)} no dia."
        sub = "Pregão aberto · variação do dia"
    else:
        say = f"O Ibovespa fechou em {value} pontos, {closed_words(pct)}."
        sub = "Fechamento disponível · variação do dia"
    return _item("ibov", tag="BOLSA", name="Ibovespa", value=value, unit="pontos", pct=pct, pct_text=fmt_pct(pct),
                 sub=sub, series=_short_series(chart["series"]), say=say)


def item_dolar(rates: Optional[dict]) -> dict:
    info = (rates or {}).get("USDBRL")
    if not info:
        return _missing("dolar", "Dólar", "CÂMBIO", "Não consegui a cotação do dólar agora.")
    price, pct = info["price"], info["pct"]
    say = f"O dólar está em {fmt_num(price, 2)} reais e {move_words(pct)}."
    return _item("dolar", tag="CÂMBIO", name="Dólar", value=f"R$ {fmt_num(price, 4)}", pct=pct, pct_text=fmt_pct(pct),
                 sub="Dólar comercial · últimas 24 horas", say=say)


def item_exterior(sp: Optional[dict], nq: Optional[dict]) -> dict:
    if not sp and not nq:
        return _missing("exterior", "S&P 500 · Nasdaq", "EXTERIOR", "Não consegui as bolsas americanas agora.")
    parts, keys = [], []
    if sp:
        parts.append(f"o S e P 500 {move_words(sp['pct'])}")
        keys.append("sp500")
    if nq:
        parts.append(f"a Nasdaq {move_words(nq['pct'])}")
        keys.append("nasdaq")
    say = "No exterior, " + (", enquanto ".join(parts)) + "."
    if not sp:
        say += " Não consegui o S e P 500 agora."
    if not nq:
        say += " Não consegui a Nasdaq agora."
    main = sp or nq
    other = nq if sp else None
    sub = f"Nasdaq {_index_value(other['price'])} · {fmt_pct(other['pct'])}" if other else "Bolsas americanas"
    return _item("exterior", tag="EXTERIOR", name="S&P 500 · Nasdaq" if sp and nq else ("S&P 500" if sp else "Nasdaq"),
                 value=_index_value(main["price"]), unit="pontos", pct=main["pct"], pct_text=fmt_pct(main["pct"]),
                 sub=sub, series=_short_series(main["series"]), keys=keys, say=say)


def item_bitcoin(rates: Optional[dict]) -> dict:
    info = (rates or {}).get("BTCBRL")
    if not info:
        return _missing("btc", "Bitcoin", "CRIPTO", "Não consegui a cotação do bitcoin agora.")
    price, pct = info["price"], info["pct"]
    say = f"O bitcoin está em {fmt_num(price, 0)} reais e {move_words(pct)} em 24 horas."
    return _item("btc", tag="CRIPTO", name="Bitcoin", value=f"R$ {fmt_num(price, 0)}", pct=pct, pct_text=fmt_pct(pct),
                 sub="Em reais · últimas 24 horas", say=say)


def _asset_value(chart: dict) -> str:
    return f"R$ {fmt_num(chart['price'], 2)}" if chart.get("currency", "BRL") == "BRL" else fmt_num(chart["price"], 2)


def item_top_asset(assets: dict) -> Optional[dict]:
    """O ativo do usuário que mais se mexeu (como no vídeo: "o movimento mais relevante")."""
    if not assets:
        return None
    good = {t: c for t, c in assets.items() if c}
    if not good:
        return _missing("ativos", "Seus ativos", "SEUS ATIVOS", "Não consegui a cotação dos seus ativos agora.")
    ticker, chart = max(good.items(), key=lambda kv: abs(kv[1]["pct"]))
    pct = chart["pct"]
    if abs(pct) < STABLE_PCT:
        say = "Os seus ativos estão estáveis no dia."
    else:
        say = f"Entre os seus ativos, {ticker} é o movimento mais relevante: {move_words(pct)}, a {fmt_num(chart['price'], 2)} reais."
    missing = [t for t, c in assets.items() if not c]
    if missing:
        say += f" Não consegui {', '.join(missing)} agora."
    return _item(ticker, tag="SEUS ATIVOS", name=ticker, value=_asset_value(chart), pct=pct, pct_text=fmt_pct(pct),
                 sub="Maior variação entre os seus ativos", series=_short_series(chart["series"]), say=say)


def item_asset_list(assets: dict) -> dict:
    """"Como estão meus fundos?": cada ativo numa frase curta (até 4 na voz; todos na coluna)."""
    good = [(t, c) for t, c in assets.items() if c]
    if not good:
        return _missing("ativos", "Seus ativos", "SEUS ATIVOS", "Não consegui a cotação dos seus ativos agora.")
    good.sort(key=lambda kv: abs(kv[1]["pct"]), reverse=True)
    spoken = [f"{t} {move_words(c['pct'])}" for t, c in good[:4]]
    say = "Os seus ativos: " + "; ".join(spoken) + "."
    if len(good) > 4:
        say += f" E mais {len(good) - 4} na tela."
    missing = [t for t, c in assets.items() if not c]
    if missing:
        say += f" Não consegui {', '.join(missing)} agora."
    ticker, chart = good[0]
    return _item("ativos", tag="SEUS ATIVOS", name=ticker, value=_asset_value(chart), pct=chart["pct"],
                 pct_text=fmt_pct(chart["pct"]), sub=f"{len(good)} ativo(s) acompanhados",
                 series=_short_series(chart["series"]), keys=[t for t, _ in good], say=say)


def item_single_asset(ticker: str, chart: Optional[dict]) -> dict:
    if not chart:
        return _missing(ticker, ticker, "ATIVO", f"Não consegui a cotação de {ticker} agora.")
    pct = chart["pct"]
    if chart["open"]:
        say = f"{ticker} está em {fmt_num(chart['price'], 2)} reais e {move_words(pct)} no dia."
    else:
        say = f"{ticker} fechou em {fmt_num(chart['price'], 2)} reais, {closed_words(pct)}."
    return _item(ticker, tag="ATIVO", name=ticker, value=_asset_value(chart), pct=pct, pct_text=fmt_pct(pct),
                 sub="Variação do dia", series=_short_series(chart["series"]), say=say)


def column_rows(data: dict) -> list[dict]:
    """A coluna de cotações à direita (só o que veio da fonte)."""
    rows = []
    charts, rates = data["charts"], data.get("rates") or {}
    for key in ("ibov", "dolar", "sp500", "nasdaq", "btc"):
        if key in ("dolar", "btc"):
            info = rates.get("USDBRL" if key == "dolar" else "BTCBRL")
            if info:
                value = f"R$ {fmt_num(info['price'], 4 if key == 'dolar' else 0)}"
                rows.append({"key": key, "label": "Dólar" if key == "dolar" else "Bitcoin", "value": value,
                             "pct": info["pct"], "pct_text": fmt_pct(info["pct"])})
            continue
        chart = charts.get(key)
        if chart:
            rows.append({"key": key, "label": _INDEXES[key][1], "value": _index_value(chart["price"]),
                         "pct": chart["pct"], "pct_text": fmt_pct(chart["pct"])})
    for ticker, chart in data["assets"].items():
        if chart:
            rows.append({"key": ticker, "label": ticker, "value": _asset_value(chart), "pct": chart["pct"],
                         "pct_text": fmt_pct(chart["pct"])})
    return rows


def build_board(focus: str, data: dict, ticker: str = "") -> dict:
    """Os itens na ordem da fala, a coluna e a frase de abertura."""
    charts, rates = data["charts"], data.get("rates")
    items: list[dict] = []
    if ticker:
        items.append(item_single_asset(ticker, data["assets"].get(ticker)))
    elif focus == "ibovespa":
        items.append(item_ibov(charts.get("ibov")))
    elif focus == "dolar":
        items.append(item_dolar(rates))
    elif focus == "bitcoin":
        items.append(item_bitcoin(rates))
    elif focus == "exterior":
        items.append(item_exterior(charts.get("sp500"), charts.get("nasdaq")))
    elif focus == "ativos":
        items.append(item_asset_list(data["assets"]))
    else:
        items += [item_ibov(charts.get("ibov")), item_dolar(rates),
                  item_exterior(charts.get("sp500"), charts.get("nasdaq")), item_bitcoin(rates)]
        top = item_top_asset(data["assets"])
        if top:
            items.append(top)
    ibov = charts.get("ibov")
    return {
        "id": uuid.uuid4().hex[:10],
        "focus": focus,
        "title": "Panorama" if focus == "panorama" else (items[0]["name"] if items else "Mercado"),
        "intro": "Panorama do mercado, senhor." if focus == "panorama" else "",
        "items": items,
        "column": column_rows(data),
        "series": _short_series(ibov["series"]) if ibov else [],
        "any_ok": any(it["ok"] for it in items),
    }


def stage_event(board: dict, mode: str) -> dict:
    """O evento que abre o palco na central. `id` separa um palco do outro: o fim de uma narração cortada não
    fecha o palco do pedido seguinte."""
    shown = [dict(it) for it in board["items"]]
    return {"type": "market_stage", "phase": "start", "id": board["id"], "mode": mode, "title": board["title"],
            "has_intro": bool(board["intro"]), "items": shown, "column": board["column"], "series": board["series"]}


def full_speech(board: dict) -> str:
    return " ".join(p for p in [board["intro"], *[it["say"] for it in board["items"]]] if p).strip()


# ===================================================================== narração sincronizada com o palco
async def narrate(board: dict, turn: int) -> None:
    """Fala a abertura e cada item na sua vez, avisando a central antes de cada fala (o palco troca junto).

    Cada parte é "fala final" (speech.speak com release_busy): um pedido novo corta a narração na hora.
    """
    from core import runtime, session, speech
    from core import voice_route
    from modules import prefs

    parts = ([(-1, board["intro"])] if board["intro"] else []) + [(i, it["say"]) for i, it in enumerate(board["items"])]
    try:
        for n, (index, text) in enumerate(parts):
            if speech.canceled(turn):
                return
            await runtime.manager.broadcast({"type": "market_stage", "phase": "step", "id": board["id"],
                                                 "index": index})
            last = n == len(parts) - 1
            if prefs.is_silent_mode():
                # sem voz, o palco ainda passa item por item no ritmo da leitura
                await asyncio.sleep(min(8.0, voice_route.estimate_seconds(text)))
            await speech.speak(text, release_busy=True, idle_after=last)
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - a narração nunca deixa o JARVIS preso em "ocupado"
        log.exception("Falha na narração do panorama do mercado")
        session.busy = False
        await runtime.manager.broadcast({"type": "state", "state": "idle"})
    finally:
        runtime.track(runtime.manager.broadcast({"type": "market_stage", "phase": "end", "id": board["id"]}))


# ===================================================================== frases → foco
_PANORAMA_RES = (
    re.compile(r"\b(?:panorama|resumo|giro|analise|analisa|analisar)\s+(?:geral\s+)?(?:do|de|o)\s+mercado(?:\s+financeiro)?\b"),
    re.compile(r"\bcomo\s+(?:esta|anda|ta|fechou|abriu|foi)\s+(?:o\s+)?mercado(?:\s+financeiro)?(?:\s+(?:hoje|agora|ontem))?$"),
    re.compile(r"\bcomo\s+(?:esta|anda|ta|fechou|abriu|foi)\s+(?:o\s+)?mercado\s+financeiro\b"),
)
_SINGLE_RE = re.compile(
    r"\bcomo\s+(?:esta|anda|ta|fechou|abriu|foi)\s+(?:o\s+|a\s+)?"
    r"(?P<alvo>ibovespa|ibov|bolsa americana|bolsa|dolar|bitcoin|btc|nasdaq|s p 500|sp 500|s p|[a-z]{4}\d{1,2})"
    r"(?:\s+(?:hoje|agora|ontem))?$")
_ASSETS_RE = re.compile(
    r"\bcomo\s+(?:estao|andam|vao|tao|esta|anda|ta|vai)\s+(?:os\s+|a\s+)?(?:meus|minha|minhas)\s+"
    r"(?:fundos|fiis|ativos|investimentos|acoes|carteira|fundos imobiliarios)\b")


def parse_focus(norm: str, original: str = "") -> Optional[dict]:
    if _ASSETS_RE.search(norm):
        return {"foco": "ativos"}
    for rx in _PANORAMA_RES:
        if rx.search(norm):
            return {"foco": "panorama"}
    m = _SINGLE_RE.search(norm)
    if m:
        alvo = m.group("alvo")
        if alvo in _FOCUS_WORDS:
            return {"foco": _FOCUS_WORDS[alvo]}
        return {"foco": alvo.upper()}  # código de ação/FII (PETR4, MXRF11)
    return None


# ===================================================================== a skill
@skill(
    name="panorama_mercado",
    title="consultar o mercado",
    description=("Panorama do mercado financeiro com cotações reais: Ibovespa, dólar, S&P 500, Nasdaq, bitcoin e os "
                 "ativos (ações e FIIs) que o usuário acompanha. Use para 'como está o mercado', 'como está o "
                 "Ibovespa/dólar/bitcoin' e 'como estão meus fundos'. Só informa números; nunca recomenda investimento."),
    permission=Permission.READ,
    timeout=20,
    parse=parse_focus,
    params={
        "type": "object",
        "properties": {
            "foco": {"type": "string",
                     "description": ("panorama (tudo), ibovespa, dolar, exterior, bitcoin, ativos (os do usuário) ou o "
                                     "código de uma ação/FII da B3, como PETR4 ou MXRF11.")},
        },
    },
    examples=["como está o mercado", "panorama do mercado", "como está o dólar", "como estão meus fundos"],
)
async def panorama_mercado(ctx: SkillContext, foco: str = "panorama") -> SkillResult:
    from core import runtime, session
    from modules import event_log

    raw = (foco or "panorama").strip()
    focus, ticker = raw.lower(), ""
    if focus not in _FOCUS:
        focus = _FOCUS_WORDS.get(focus, "")
        if not focus:
            ticker = raw.upper().removesuffix(".SA")
            if not TICKER_RE.match(ticker):
                return SkillResult(ok=False, speech="Não reconheci esse ativo, senhor. Diga o código, como PETR4.")
            focus = "ativo"
    if focus == "ativos" and not load_config()["ativos"]:
        return SkillResult(speech="O senhor ainda não tem ativos na lista. Diga, por exemplo: acompanhe o MXRF11.")

    data = await collect(focus, ticker)
    board = build_board(focus, data, ticker)
    if not board["any_ok"]:
        event_log.add("error", "Panorama do mercado sem dados", "nenhuma fonte de cotação respondeu")
        return SkillResult(ok=False, speech="Não consegui consultar o mercado agora, senhor. Tente de novo em instantes.")

    text = full_speech(board)
    rows = [{"label": it["name"], "value": f"{it['value']} {it['pct_text']}".strip()} for it in board["items"] if it["ok"]]
    card = {"type": "skill", "data": {"tag": "MERCADO", "source": "AwesomeAPI e Yahoo Finance", "rows": rows}}
    summary = {"itens": [{"nome": it["name"], "valor": it["value"], "variacao": it["pct_text"], "frase": it["say"]}
                         for it in board["items"]],
               "aviso": "Só números de fontes públicas; não é recomendação de investimento."}

    if ctx.origin == "llm":
        # a IA monta a fala com `data`; o palco passa sozinho enquanto ela fala
        await ctx.broadcast(stage_event(board, "auto"))
        return SkillResult(speech="", data=summary, cards=[card])

    await ctx.broadcast(stage_event(board, "narrate"))
    runtime.track(narrate(board, session.turn_id))
    return SkillResult(speech=text, cards=[card], data=summary, spoken=True)


@skill(
    name="acompanhar_ativo",
    title="mudar a lista de ativos",
    description=("Adiciona ou tira uma ação ou FII da B3 (ex.: MXRF11, PETR4) da lista de ativos que o JARVIS "
                 "acompanha no panorama do mercado."),
    permission=Permission.ACTION,
    timeout=12,
    triggers=[
        r"\b(?P<acao>acompanhe|acompanha|adiciona|adicione|inclui|inclua|coloca|coloque)\s+(?:o\s+|a\s+)?"
        r"(?P<ticker>[a-z]{4}\d{1,2})\b",
        r"\b(?P<acao>para de acompanhar|pare de acompanhar|parar de acompanhar|tira|tire|remove|remova)\s+(?:o\s+|a\s+)?"
        r"(?P<ticker>[a-z]{4}\d{1,2})\b",
    ],
    params={
        "type": "object",
        "properties": {
            "ticker": {"type": "string", "description": "Código da ação ou FII na B3, ex.: MXRF11."},
            "acao": {"type": "string", "description": "adicionar ou remover"},
        },
        "required": ["ticker", "acao"],
    },
    examples=["acompanhe o MXRF11", "pare de acompanhar o MXRF11"],
)
async def acompanhar_ativo(ctx: SkillContext, ticker: str, acao: str) -> SkillResult:
    ticker = ticker.strip().upper().removesuffix(".SA")
    if not TICKER_RE.match(ticker):
        return SkillResult(ok=False, speech="Não reconheci esse código, senhor. Diga, por exemplo, MXRF11.")
    verb = acao.strip().lower()
    remove = verb in ("remover", "tira", "tire", "remove", "remova") or verb.startswith("par")
    cfg = load_config()
    if remove:
        if ticker not in cfg["ativos"]:
            return SkillResult(speech=f"{ticker} não estava na sua lista, senhor.")
        cfg["ativos"] = [t for t in cfg["ativos"] if t != ticker]
        save_config(cfg)
        return SkillResult(speech=f"Pronto, deixei de acompanhar {ticker}.")
    if ticker in cfg["ativos"]:
        return SkillResult(speech=f"{ticker} já está na sua lista, senhor.")
    if len(cfg["ativos"]) >= MAX_ASSETS:
        return SkillResult(ok=False, speech=f"A lista já tem {MAX_ASSETS} ativos, senhor. Tire um antes de colocar outro.")
    try:
        quotes.chart_summary(await _fetch(quotes.fetch_chart, f"{ticker}.SA"))
    except ValueError:
        return SkillResult(ok=False, speech=f"Não encontrei {ticker} na bolsa, senhor. Confira o código.")
    except Exception as exc:  # noqa: BLE001 - 404 do Yahoo = código inexistente; o resto é falha de rede
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status == 404:
            return SkillResult(ok=False, speech=f"Não encontrei {ticker} na bolsa, senhor. Confira o código.")
        log.warning("Não consegui conferir %s", ticker, exc_info=True)
        return SkillResult(ok=False, speech=f"Não consegui conferir {ticker} agora, senhor. Tente de novo em instantes.")
    cfg["ativos"].append(ticker)
    save_config(cfg)
    return SkillResult(speech=f"Pronto, senhor. {ticker} entrou na sua lista de ativos.")


# ===================================================================== briefing da manhã (opcional)
async def briefing_line() -> Optional[str]:
    """Uma frase de mercado para o briefing da manhã, ou None (desligada por padrão; sem dado, fica de fora).

    Pronta para o briefing usar; ligue com "briefing": true em data/mercado.json.
    """
    if not load_config()["briefing"]:
        return None
    try:
        data = await collect("panorama")
    except Exception:  # noqa: BLE001
        log.exception("Linha de mercado do briefing falhou")
        return None
    parts = []
    ibov = data["charts"].get("ibov")
    if ibov and ibov["open"]:
        parts.append(f"o Ibovespa está em {_index_value(ibov['price'])} pontos e {move_words(ibov['pct'])}")
    elif ibov:
        parts.append(f"o Ibovespa fechou em {_index_value(ibov['price'])} pontos, {closed_words(ibov['pct'])}")
    usd = (data.get("rates") or {}).get("USDBRL")
    if usd:
        parts.append(f"o dólar está em {fmt_num(usd['price'], 2)} reais")
    if not parts:
        return None
    return "No mercado, " + " e ".join(parts) + "."
