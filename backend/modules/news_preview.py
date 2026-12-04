"""V9.6.2: prévia da página da notícia (a imagem `og:image` da matéria) para o cartão do briefing.

Antes o cartão de notícia do "bom dia" mostrava só o ícone do site e a manchete. Agora, como no vídeo de
referência, o cartão em foco mostra a imagem da página da matéria, com a manchete embaixo.

Como chega à matéria: o RSS do Google News (a fonte das notícias do briefing) dá um link do próprio Google, cuja
página tem só o logo do Google News. Então, para cada manchete, procura a mesma manchete no RSS público do Bing
Notícias (feito para leitores de RSS de uso pessoal), que traz o endereço direto da matéria; abre a página da
matéria e lê a `og:image` (ou `twitter:image`). Sem a página, vale a miniatura que o próprio RSS do Bing traz.
Link que já é da matéria (não do Google) é aberto direto.

Regras: tudo com prazo (por pedido e no total), cache em memória (a mesma manchete não é buscada de novo por 6 h),
só endereços http(s) públicos (nada de localhost nem IP de rede interna) e no máximo 512 KB lidos por página.
Falhou? O cartão fica como antes (ícone do site e manchete); o motivo vai para o log.
"""
from __future__ import annotations

import asyncio
import html
import ipaddress
import logging
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from urllib.parse import parse_qs, urljoin, urlparse

from services import http_client

log = logging.getLogger("jarvis.news_preview")

REQUEST_TIMEOUT_S = 4.0  # cada pedido (busca no Bing ou página da matéria)
TOTAL_BUDGET_S = 12.0  # todas as notícias do briefing juntas
MAX_PAGE_BYTES = 512 * 1024  # a og:image fica no <head>: não precisa da página inteira
CACHE_TTL_S = 6 * 3600
MAX_CARDS = 8
_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) JARVIS/9.6 (leitor pessoal de notícias)"}
_BING_RSS = "https://www.bing.com/news/search"
_GOOGLE_HOSTS = ("news.google.com", "news.url.google.com")

_cache: dict[str, tuple[float, dict]] = {}
ENABLED = True  # os testes desligam (tests/conftest.py): nenhum teste busca página de verdade


def reset_for_tests() -> None:
    _cache.clear()


def _norm(text: str) -> str:
    n = unicodedata.normalize("NFD", (text or "").lower())
    return "".join(c for c in n if unicodedata.category(c) != "Mn")


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{4,}", _norm(text)))


def same_headline(a: str, b: str) -> bool:
    """As duas manchetes falam do mesmo fato? (60% das palavras de 4+ letras em comum, no mínimo 3)"""
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return False
    common = len(wa & wb)
    return common >= max(3, int(0.6 * min(len(wa), len(wb))))


def safe_url(url: str) -> bool:
    """Só http(s) para um nome público: nada de localhost, IP interno ou endereço com usuário e senha."""
    try:
        p = urlparse((url or "").strip())
    except ValueError:
        return False
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
        return False
    host = p.hostname.lower()
    if host == "localhost" or host.endswith((".local", ".localhost", ".internal", ".lan")):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "." in host  # nome sem ponto (ex.: "roteador") é da rede interna
    return ip.is_global


def _is_google(url: str) -> bool:
    host = (urlparse(url or "").hostname or "").lower()
    return host in _GOOGLE_HOSTS


_META = re.compile(r"<meta\b[^>]*>", re.I)
_ATTR = re.compile(r"""([a-zA-Z:_-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""")


def page_image(page_html: str, base_url: str = "") -> str:
    """A imagem de prévia da página (og:image, depois twitter:image). "" se não houver."""
    found: dict[str, str] = {}
    for tag in _META.findall(page_html or ""):
        attrs = {m.group(1).lower(): (m.group(2) or m.group(3) or m.group(4) or "") for m in _ATTR.finditer(tag)}
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        if key in ("og:image:secure_url", "og:image", "og:image:url", "twitter:image", "twitter:image:src"):
            found.setdefault(key, html.unescape(attrs.get("content", "")).strip())
    for key in ("og:image:secure_url", "og:image", "og:image:url", "twitter:image", "twitter:image:src"):
        url = found.get(key, "")
        if url:
            full = urljoin(base_url, url) if base_url else url
            if safe_url(full) and not _is_google(full):
                return full
    return ""


def _fetch_page(url: str) -> str:
    """Lê só o começo da página (até MAX_PAGE_BYTES), com prazo. Segue até 4 redirecionamentos, conferindo cada
    endereço ANTES de pedir (um redirecionamento para a rede interna nunca é seguido)."""
    for _hop in range(5):
        if not safe_url(url):
            raise ValueError(f"endereço não permitido: {url}")
        resp = http_client.request("GET", url, timeout=REQUEST_TIMEOUT_S, headers=_UA, stream=True, allow_redirects=False)
        if resp.is_redirect and resp.headers.get("location"):
            url = urljoin(url, resp.headers["location"])
            resp.close()
            continue
        break
    else:
        raise ValueError("redirecionamentos demais")
    try:
        resp.raise_for_status()
        if "html" not in (resp.headers.get("content-type") or "html").lower():
            return ""
        chunks, size = [], 0
        for chunk in resp.iter_content(16384):
            chunks.append(chunk)
            size += len(chunk)
            if size >= MAX_PAGE_BYTES:
                break
        raw = b"".join(chunks)
        return raw.decode(resp.encoding or "utf-8", errors="replace")
    finally:
        resp.close()


def bing_lookup(headline: str, source_host: str = "") -> dict:
    """Acha a manchete no RSS público do Bing Notícias: {url, thumb} da matéria ({} se não achar)."""
    content = http_client.get_bytes(_BING_RSS, params={"q": headline, "format": "rss", "cc": "br", "setlang": "pt-br"},
                                    headers=_UA, timeout=REQUEST_TIMEOUT_S, ttl=CACHE_TTL_S)
    root = ET.fromstring(content)
    best = {}
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        if not same_headline(title, headline):
            continue
        link = (item.findtext("link") or "").strip()
        target = (parse_qs(urlparse(link).query).get("url") or [""])[0] or link
        if not safe_url(target) or _is_google(target) or "bing.com" in (urlparse(target).hostname or ""):
            continue
        thumb = ""
        for child in item:
            if child.tag.endswith("Image") and (child.text or "").strip():
                thumb = child.text.strip().replace("http://", "https://", 1)
        found = {"url": target, "thumb": thumb if safe_url(thumb) else ""}
        host = (urlparse(target).hostname or "").lower()
        if source_host and (host == source_host or host.endswith("." + source_host) or source_host.endswith("." + host)):
            return found  # mesma manchete e mesmo site da fonte: é ela
        best = best or found
    return best


def preview(link: str, headline: str = "", source_host: str = "") -> dict:
    """{image, article_url} da matéria ({} sem prévia). Bloqueante: chame numa thread."""
    key = link or headline
    cached = _cache.get(key)
    if cached and time.monotonic() - cached[0] < CACHE_TTL_S:
        return cached[1]
    result: dict = {}
    article, thumb = "", ""
    if link and safe_url(link) and not _is_google(link):
        article = link
    elif headline:
        hit = bing_lookup(headline, source_host.lower().removeprefix("www."))
        article, thumb = hit.get("url", ""), hit.get("thumb", "")
    image = ""
    if article:
        try:
            image = page_image(_fetch_page(article), article)
        except Exception as exc:  # noqa: BLE001 - sem a página, tenta a miniatura do RSS
            log.info("Prévia da notícia: não abri a página %s (%s).", article, exc)
        result["article_url"] = article
    image = image or thumb
    if image:
        result["image"] = image
    _cache[key] = (time.monotonic(), result)
    return result


async def attach(cards: list[dict], budget: float = TOTAL_BUDGET_S) -> int:
    """Põe "image" (e "article_url") nos cartões de notícia de UMA manchete. Devolve quantos ganharam imagem.

    Roda em segundo plano enquanto o briefing já fala (clima, agenda e e-mails vêm antes das notícias): o cartão
    é o mesmo dicionário que o briefing_step envia depois, então a imagem chega junto quando for a vez dele.
    """
    targets = [c for c in cards if c.get("kind") == "news" and not c.get("items") and c.get("headline")][:MAX_CARDS]
    if not targets:
        return 0

    async def one(card: dict) -> bool:
        source_host = urlparse(card.get("source_url") or "").hostname or card.get("domain") or ""
        try:
            info = await asyncio.to_thread(preview, card.get("link", ""), card["headline"], source_host)
        except Exception as exc:  # noqa: BLE001 - uma notícia sem prévia não atrapalha as outras
            log.info("Prévia da notícia indisponível (%s): %s", card.get("headline", "")[:60], exc)
            return False
        if info.get("image"):
            card["image"] = info["image"]
            if info.get("article_url"):
                card["article_url"] = info["article_url"]
            return True
        return False

    try:
        done = await asyncio.wait_for(asyncio.gather(*(one(c) for c in targets)), timeout=budget)
    except asyncio.TimeoutError:
        log.warning("Prévia das notícias passou de %.0f s; seguem as que chegaram.", budget)
        return sum(1 for c in targets if c.get("image"))
    return sum(1 for ok in done if ok)
