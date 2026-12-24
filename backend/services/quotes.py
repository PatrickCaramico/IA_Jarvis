"""Cotações de moedas (AwesomeAPI, sem chave) num só lugar (refatoração 4.2).

Antes havia três buscas separadas (resposta por voz, cartão reativo e widget de finanças).
Agora todas usam `fetch_rates()`, com cache de 60 s: perguntas seguidas não repetem a consulta.
"""

from __future__ import annotations

from modules import servicos
from services import http_client

API_URL = "https://economia.awesomeapi.com.br/json/last/"
DEFAULT_PAIRS = ("USD-BRL", "EUR-BRL", "BTC-BRL")
CACHE_SECONDS = 60


@servicos.anotado("cotacoes")
def fetch_rates(pairs: tuple[str, ...] = DEFAULT_PAIRS, timeout: float = 6) -> dict:
    """Resposta bruta da AwesomeAPI: {"USDBRL": {"bid": "5.4", "name": ..., ...}, ...}."""
    return http_client.get_json(API_URL + ",".join(pairs), timeout=timeout, ttl=CACHE_SECONDS)


def get_rate(key: str) -> float:
    """Valor de compra (bid) de um par, ex.: get_rate("USDBRL")."""
    pair = f"{key[:3]}-{key[3:]}"
    pairs = DEFAULT_PAIRS if pair in DEFAULT_PAIRS else (pair,)
    return float(fetch_rates(pairs)[key]["bid"])


def summarize(raw: dict) -> list[dict]:
    """Lista normalizada usada pelos cartões e pelo widget (números já convertidos)."""
    rates = []
    for pair, info in raw.items():
        rates.append(
            {
                "pair": pair,
                "code": info.get("code"),
                "name": info.get("name"),
                "bid": float(info.get("bid", 0)),
                "pctChange": float(info.get("pctChange", 0)),
                "high": float(info.get("high", 0)),
                "low": float(info.get("low", 0)),
            }
        )
    return rates


# ===================================================================== V9.6.2: panorama do mercado
# Índices, ações e FIIs vêm do gráfico público do Yahoo Finance (sem chave). Uma consulta por símbolo traz o
# preço, o fechamento anterior e a série do dia (para o gráfico atrás do orbe). Cache de 60 s, como o câmbio.
CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/"


def fetch_chart(symbol: str, timeout: float = 6) -> dict:
    """Resposta bruta do gráfico do dia de um símbolo (ex.: "^BVSP", "^GSPC", "MXRF11.SA")."""
    return http_client.get_json(CHART_URL + symbol, params={"range": "1d", "interval": "15m"},
                                timeout=timeout, ttl=CACHE_SECONDS)


def chart_summary(raw: dict) -> dict:
    """Preço, variação do dia, série e se o pregão está aberto. ValueError quando a fonte não trouxe o dado.

    Nunca inventa número: sem preço ou sem fechamento anterior, é erro (a fala diz que não conseguiu o item).
    """
    try:
        result = (raw.get("chart") or {}).get("result") or []
        node = result[0]
        meta = node["meta"]
        price = float(meta["regularMarketPrice"])
        prev = meta.get("chartPreviousClose") or meta.get("previousClose")
        pct = meta.get("regularMarketChangePercent")
        if pct is None:
            pct = (price - float(prev)) / float(prev) * 100 if prev else None
        if pct is None:
            raise ValueError("sem variação")
        closes = ((node.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
        series = [round(float(v), 4) for v in closes if v is not None]
        period = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
        at = int(meta.get("regularMarketTime") or 0)
        open_now = bool(period) and int(period.get("start", 0)) <= at < int(period.get("end", 0))
        return {
            "symbol": meta.get("symbol", ""),
            "price": price,
            "pct": float(pct),
            "prev": float(prev) if prev else None,
            "series": series,
            "open": open_now,
            "at": at,
            "currency": meta.get("currency", ""),
        }
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError(f"resposta do gráfico sem os campos esperados: {exc}") from exc
