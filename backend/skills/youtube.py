"""V9.6.2: YouTube por voz. Abre o VÍDEO (não a página de busca) e entra no canal da pessoa, só pedindo.

Antes, "toca Coldplay no YouTube" abria a lista de resultados e o senhor ainda tinha que escolher e clicar. Agora:
- "toca Coldplay Yellow no YouTube" / "abre o vídeo de receita de pão no YouTube": abre o 1º vídeo da busca;
- "abre o canal do Casimiro no YouTube": abre o canal;
- "abre o último vídeo do Felipe Neto": entra no canal e abre o vídeo mais novo;
- "abre o vídeo de Minecraft do canal do Authentic": procura dentro do canal e abre o 1º.

Sem chave de API: lê a página pública do YouTube (o `ytInitialData` que vem nela), com prazo curto. Se o YouTube mudar
o formato e não der para escolher o vídeo, abre a busca e diz isso (nunca diz que abriu um vídeo que não abriu).
"Pesquisa/procura X no YouTube" continua abrindo a busca (agente de pesquisa, `modules/agents.py`).
"""
from __future__ import annotations

import json
import logging
import re
from typing import Iterator, Optional
from urllib.parse import quote_plus

from core.skills import Permission, SkillContext, SkillResult, skill

log = logging.getLogger("jarvis.youtube")

BASE = "https://www.youtube.com"
FETCH_TIMEOUT_S = 8.0
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/126.0 Safari/537.36"),
    "Accept-Language": "pt-BR,pt;q=0.9",
}
# sem isto, na Europa o YouTube devolve a página de consentimento de cookies no lugar dos resultados
COOKIES = {"CONSENT": "YES+cb", "SOCS": "CAI"}
ONLY_VIDEOS = "EgIQAQ%253D%253D"  # filtro "Vídeos" da busca
ONLY_CHANNELS = "EgIQAg%253D%253D"  # filtro "Canais"

_VIDEO_ID = re.compile(r"^[\w-]{11}$")
_INITIAL = re.compile(r"ytInitialData\s*=\s*(\{.+?\})\s*;\s*</script>", re.S)


# ------------------------------------------------------------------ leitura da página
def _fetch(url: str) -> str:
    import httpx

    r = httpx.get(url, headers=HEADERS, cookies=COOKIES, timeout=FETCH_TIMEOUT_S, follow_redirects=True)
    r.raise_for_status()
    return r.text


def initial_data(html: str) -> dict:
    m = _INITIAL.search(html or "")
    if not m:
        return {}
    try:
        return json.loads(m.group(1))
    except ValueError:
        return {}


def _walk(obj, key: str) -> Iterator[dict]:
    """Todos os dicionários pendurados na chave `key`, em ordem de aparição."""
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for k, v in reversed(list(cur.items())):
                if k == key and isinstance(v, dict):
                    yield v
                stack.append(v)
        elif isinstance(cur, list):
            stack.extend(reversed(cur))


def _text(node) -> str:
    if not isinstance(node, dict):
        return ""
    if node.get("simpleText"):
        return str(node["simpleText"])
    if node.get("content"):
        return str(node["content"])
    return "".join(str(r.get("text", "")) for r in node.get("runs", []) if isinstance(r, dict))


def videos_in(data: dict) -> list[dict]:
    """Vídeos da página (busca, aba Vídeos ou busca do canal), em ordem. Sem Shorts nem anúncios."""
    found: list[dict] = []
    seen: set[str] = set()

    def add(vid: str, title: str, channel: str = "") -> None:
        if _VIDEO_ID.match(vid or "") and vid not in seen:
            seen.add(vid)
            found.append({"id": vid, "title": title.strip(), "channel": channel.strip()})

    for key in ("videoRenderer", "gridVideoRenderer"):
        for v in _walk(data, key):
            add(str(v.get("videoId", "")), _text(v.get("title")), _text(v.get("ownerText") or v.get("longBylineText")))
    if not found:  # formato novo (lockupViewModel) da aba Vídeos
        for v in _walk(data, "lockupViewModel"):
            if "VIDEO" not in str(v.get("contentType", "LOCKUP_CONTENT_TYPE_VIDEO")):
                continue
            meta = (v.get("metadata") or {}).get("lockupMetadataViewModel") or {}
            add(str(v.get("contentId", "")), _text(meta.get("title")))
    return found


def channels_in(data: dict) -> list[dict]:
    out = []
    for c in _walk(data, "channelRenderer"):
        nav = ((c.get("navigationEndpoint") or {}).get("browseEndpoint") or {})
        path = nav.get("canonicalBaseUrl") or (f"/channel/{c['channelId']}" if c.get("channelId") else "")
        if path:
            counts = f"{_text(c.get('videoCountText'))} {_text(c.get('subscriberCountText'))}"
            out.append({"title": _text(c.get("title")), "url": BASE + path, "subs": subscribers(counts)})
    return out


def subscribers(text: str) -> int:
    """V9.6.2: "42,1 mi de inscritos" -> 42100000, "257 mil inscritos" -> 257000, "1.2M subscribers" -> 1200000."""
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(mil|mi|bi|[mkb])?\w*\s+(?:de\s+)?(?:inscritos|subscribers)", text or "", re.I)
    if not m:
        return 0
    mult = {"mil": 1e3, "k": 1e3, "mi": 1e6, "m": 1e6, "bi": 1e9, "b": 1e9}.get((m.group(2) or "").lower(), 1)
    return int(float(m.group(1).replace(",", ".")) * mult)


def search_videos(query: str) -> list[dict]:
    return videos_in(initial_data(_fetch(f"{BASE}/results?search_query={quote_plus(query)}&sp={ONLY_VIDEOS}")))


def _plain(text: str) -> str:
    import unicodedata

    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def _sound(text: str) -> str:
    """V9.6.2: o nome como soa, sem espaço: a voz escreve "Casé TV" e o canal é "CazéTV" (z/s, ss, k/c, ph/f)."""
    t = _plain(text).replace(" ", "")
    for a, b in (("ss", "s"), ("z", "s"), ("ph", "f"), ("k", "c"), ("qu", "c"), ("y", "i"), ("w", "v"), ("h", "")):
        t = t.replace(a, b)
    return t


def best_channel(name: str, found: list[dict]) -> Optional[dict]:
    """O canal cujo nome bate com o pedido ("casimiro" -> "Casimiro", não "Cortes do Casimito").

    V9.6.2: nome igual também pelo som ("case tv" = "CazéTV"); empate = o canal com mais inscritos (antes era o 1º da
    busca, e "case tv" abria um canal pequeno chamado "Case TV" em vez da CazéTV) e, sem número, o 1º da busca."""
    want = _plain(name)

    def score(ch: dict) -> int:
        title, handle = _plain(ch["title"]), _plain(ch["url"].rsplit("/@", 1)[-1] if "/@" in ch["url"] else "")
        if want in (title, handle.replace(" ", "")) or title.replace(" ", "") == want.replace(" ", "")                 or _sound(want) in (_sound(title), _sound(handle)):
            return 3
        if title.startswith(want) or handle.startswith(want.replace(" ", "")):
            return 2
        return 1 if want in title else 0

    return max(found, key=lambda ch: (score(ch), ch.get("subs", 0))) if found else None  # max: 1º entre empatados


def find_channel(name: str) -> Optional[dict]:
    found = channels_in(initial_data(_fetch(f"{BASE}/results?search_query={quote_plus(name)}&sp={ONLY_CHANNELS}")))
    return best_channel(name, found)


def channel_videos(channel_url: str, query: str = "") -> list[dict]:
    url = f"{channel_url}/search?query={quote_plus(query)}" if query else f"{channel_url}/videos"
    return videos_in(initial_data(_fetch(url)))


def watch_url(video_id: str) -> str:
    return f"{BASE}/watch?v={video_id}"


def search_url(query: str) -> str:
    return f"{BASE}/results?search_query={quote_plus(query)}"


# ------------------------------------------------------------------ frases
_PLAY = r"(?:abre|abra|abrir|toca|toque|tocar|coloca|coloque|colocar|poe|ponha|bota|bote|passa|mostra|mostre|reproduz|reproduza)"
_YT = r"(?:\s+(?:no|do|pelo)\s+youtube)?"
_OF = r"(?:do|da|de|dos|das)"
_RULES = [
    # "abre o último vídeo do Felipe Neto" / "toca o vídeo mais recente do canal do Casimiro"
    ("ultimo", re.compile(rf"^{_PLAY}\s+(?:o\s+)?(?:ultimo|mais novo|novo)\s+video\s+{_OF}\s+(?:canal\s+(?:{_OF}\s+)?)?"
                          rf"(?P<canal>.+?){_YT}$")),
    ("ultimo", re.compile(rf"^{_PLAY}\s+(?:o\s+)?video\s+mais\s+(?:recente|novo)\s+{_OF}\s+(?:canal\s+(?:{_OF}\s+)?)?"
                          rf"(?P<canal>.+?){_YT}$")),
    # "abre o vídeo de Minecraft do canal do Authentic"
    ("video_canal", re.compile(rf"^{_PLAY}\s+(?:o\s+|um\s+)?video\s+(?:de\s+|do\s+|da\s+|sobre\s+)?(?P<busca>.+?)\s+"
                               rf"(?:no|do)\s+canal\s+(?:{_OF}\s+)?(?P<canal>.+?){_YT}$")),
    # "abre o canal do Casimiro no YouTube" / "entra no canal da Nath Finanças"
    # V9.6.2: também "me mostra / pesquisa / procura / busca o canal da Casé TV" (antes iam para o agente de pesquisa,
    # que só respondia "Pesquisando…" sem abrir) e "abre o YouTube no canal da Casé TV"
    ("canal", re.compile(rf"^(?:me\s+)?(?:{_PLAY}|entra|entre|vai|pesquisa|pesquise|procura|procure|busca|busque|acha|ache)\s+"
                         rf"(?:no\s+|o\s+|pelo\s+)?canal\s+(?:{_OF}\s+)?(?P<canal>.+?){_YT}$")),
    ("canal", re.compile(rf"^(?:abre|abra|entra|entre|vai)\s+(?:no\s+|o\s+)?youtube\s+(?:e\s+(?:entra|entre|abre|abra|vai)\s+)?"
                         rf"(?:no|o)\s+canal\s+(?:{_OF}\s+)?(?P<canal>.+)$")),
    # "abre o vídeo de receita de pão no YouTube" / "toca Coldplay Yellow no YouTube"
    ("video", re.compile(rf"^{_PLAY}\s+(?:o\s+|um\s+)?video\s+(?:de\s+|do\s+|da\s+|sobre\s+)?(?P<busca>.+?)\s+(?:no|pelo)\s+youtube$")),
    ("video", re.compile(r"^(?:toca|toque|coloca|coloque|poe|ponha|bota|bote|passa|reproduz|reproduza)\s+(?P<busca>.+?)"
                         r"\s+(?:no|pelo)\s+youtube$")),
    # "abre o YouTube e toca Coldplay" / "abre o YouTube e coloca o vídeo do Casimiro"
    # V9.6.2: "abre a Casé TV no YouTube" (sem dizer vídeo nem canal): canal se o nome bater, senão o 1º vídeo
    ("abrir", re.compile(r"^(?:me\s+)?(?:abre|abra|mostra|mostre)\s+(?:o\s+|a\s+|os\s+|as\s+)?(?P<busca>(?!youtube).+?)"
                         r"\s+(?:no|do)\s+youtube$")),
    ("video", re.compile(r"^(?:abre|abra|abrir|entra|entre|vai)\s+(?:no\s+|o\s+)?youtube\s+e\s+"
                         r"(?:toca|toque|coloca|coloque|poe|ponha|bota|bote|passa|abre|abra)\s+(?:o\s+|um\s+)?"
                         r"(?:video\s+(?:de\s+|do\s+|da\s+|sobre\s+)?)?(?P<busca>.+)$")),
]
_LEAD = re.compile(r"^(?:(?:ei|oi|ok)\s+)?(?:jarvis|jarbas)\s+")
_TAIL_NOISE = re.compile(r"\s+(?:pra mim|para mim|por favor|ai)$")


def parse(norm: str, _original: str = "") -> Optional[dict]:
    """Frase normalizada -> {"acao", "busca", "canal"} ou None (segue para o agente de pesquisa, o legado e a IA)."""
    text = re.sub(r"[^\w\s]", " ", norm or "")
    text = _LEAD.sub("", " ".join(text.split()))
    text = _TAIL_NOISE.sub("", text)
    if not text or re.search(r"\bna\s+tela\b", text):  # "... na tela" é da segunda tela (skills/tela_jarvis)
        return None
    for kind, rx in _RULES:
        m = rx.match(text)
        if not m:
            continue
        groups = {k: (v or "").strip() for k, v in m.groupdict().items()}
        if groups.get("busca") in ("", "o youtube", "youtube") and kind != "ultimo":
            return None
        return {"acao": kind, "busca": groups.get("busca", ""), "canal": groups.get("canal", "")}
    return None


# ------------------------------------------------------------------ execução
def _card(tag: str, rows: list[tuple[str, str]], source: str) -> dict:
    return {"type": "skill", "data": {"tag": tag, "source": source,
                                      "rows": [{"label": k, "value": v} for k, v in rows if v]}}


def run(acao: str, busca: str = "", canal: str = "") -> SkillResult:
    """Escolhe o vídeo/canal e devolve a url para abrir no aparelho que pediu."""
    query = " ".join(x for x in (busca, canal) if x).strip()
    try:
        if acao == "abrir":  # V9.6.2: é um canal? (nome igual, também pelo som); senão, o 1º vídeo da busca
            ch = find_channel(busca)
            handle = ch["url"].rsplit("/@", 1)[-1] if ch and "/@" in ch["url"] else ""
            if ch and _sound(busca) in (_sound(ch["title"]), _sound(handle)):
                return SkillResult(speech=f"Abrindo o canal {ch['title'] or busca}, senhor.", url=ch["url"],
                                   cards=[_card("YOUTUBE", [("Canal", ch["title"])], "canal")])
            acao = "video"
        if acao in ("canal", "ultimo", "video_canal"):
            ch = find_channel(canal)
            if not ch:
                return SkillResult(speech=f"Não encontrei o canal {canal} no YouTube, senhor. Abri a busca.",
                                   url=search_url(canal), ok=False)
            if acao == "canal":
                return SkillResult(speech=f"Abrindo o canal {ch['title'] or canal}, senhor.", url=ch["url"],
                                   cards=[_card("YOUTUBE", [("Canal", ch["title"])], "canal")])
            vids = channel_videos(ch["url"], busca if acao == "video_canal" else "")
            if not vids:
                return SkillResult(speech=f"Não achei esse vídeo no canal {ch['title'] or canal}, senhor. Abri o canal.",
                                   url=ch["url"], ok=False)
            v = vids[0]
            what = "o vídeo mais recente" if acao == "ultimo" else "o vídeo"
            return SkillResult(speech=f"Abrindo {what} de {ch['title'] or canal}: {v['title']}, senhor.",
                               url=watch_url(v["id"]),
                               cards=[_card("YOUTUBE", [("Vídeo", v["title"]), ("Canal", ch["title"])], "vídeo")],
                               data={"video": v, "canal": ch})
        vids = search_videos(busca)
        if not vids:
            return SkillResult(speech="Não consegui escolher o vídeo, senhor. Abri a busca no YouTube.",
                               url=search_url(busca), ok=False)
        v = vids[0]
        by = f", de {v['channel']}" if v["channel"] else ""
        return SkillResult(speech=f"Abrindo {v['title']}{by}, senhor.", url=watch_url(v["id"]),
                           cards=[_card("YOUTUBE", [("Vídeo", v["title"]), ("Canal", v["channel"])], "vídeo")],
                           data={"video": v})
    except Exception:  # noqa: BLE001 - rede/formato: abre a busca e avisa, o detalhe fica no log
        log.exception("YouTube: não consegui ler a página (%s %r)", acao, query)
        return SkillResult(speech="O YouTube não respondeu como eu esperava, senhor. Abri a busca para o senhor escolher.",
                           url=search_url(query or "youtube"), ok=False)


@skill(
    name="youtube_video",
    title="abrir vídeo do YouTube",
    description=("Abre DIRETO um vídeo do YouTube no aparelho que pediu (não só a busca): o 1º vídeo da busca, o vídeo "
                 "mais recente de um canal ('ultimo') ou um vídeo procurado dentro de um canal. Use quando o usuário "
                 "pedir para tocar, colocar ou abrir um vídeo."),
    permission=Permission.ACTION,
    timeout=20,
    parse=lambda norm, original: (lambda p: {k: v for k, v in p.items() if v} if p and p["acao"] != "canal" else None)(
        parse(norm, original)),
    params={
        "type": "object",
        "properties": {
            "acao": {"type": "string", "enum": ["video", "ultimo", "video_canal", "abrir"],
                     "description": "video = 1º da busca; ultimo = mais recente do canal; video_canal = busca no canal; "
                                    "abrir = canal se o nome bater, senão o 1º vídeo."},
            "busca": {"type": "string", "description": "O que procurar (assunto, música, título)."},
            "canal": {"type": "string", "description": "Nome do canal (para ultimo e video_canal)."},
        },
        "required": ["acao"],
    },
    examples=["toca Coldplay Yellow no YouTube", "abre o último vídeo do Felipe Neto",
              "abre o vídeo de Minecraft do canal do Authentic"],
)
def youtube_video(ctx: SkillContext, acao: str, busca: str = "", canal: str = "") -> SkillResult:
    if acao == "video" and not busca:
        return SkillResult(ok=False, speech="Qual vídeo o senhor quer que eu abra?")
    if acao in ("ultimo", "video_canal") and not canal:
        return SkillResult(ok=False, speech="De qual canal, senhor?")
    return run(acao, busca, canal)


@skill(
    name="youtube_canal",
    title="abrir canal do YouTube",
    description="Abre o canal de uma pessoa ou marca no YouTube, no aparelho que pediu.",
    permission=Permission.ACTION,
    timeout=15,
    parse=lambda norm, original: (lambda p: {"canal": p["canal"]} if p and p["acao"] == "canal" else None)(
        parse(norm, original)),
    params={"type": "object", "properties": {"canal": {"type": "string", "description": "Nome do canal."}},
            "required": ["canal"]},
    examples=["abre o canal do Casimiro no YouTube", "entra no canal da Nath Finanças"],
)
def youtube_canal(ctx: SkillContext, canal: str) -> SkillResult:
    return run("canal", canal=canal)
