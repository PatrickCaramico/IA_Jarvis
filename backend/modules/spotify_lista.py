"""V9.6.2: a playlist que está tocando, como no app do Spotify.

A janela do Spotify da central (e a Skill `skills/spotify_playlist.py`) usam este módulo para:
- o estado do player (tocando, aleatório, repetir, volume, posição e o "contexto": playlist, álbum ou Curtidas);
- as faixas desse contexto (capa, nome, artista, duração), a fila ("a seguir") e as playlists do usuário;
- tocar uma faixa DENTRO do contexto (`context_uri` + `offset`), para a fila continuar a partir dela;
- aleatório, repetir e pular para um ponto da faixa.

Tudo é bloqueante (requests, com o prazo de 20 s do `spotify._request`): quem chama do event loop usa
`asyncio.to_thread`. As consultas têm cache curto em memória, para a janela aberta não martelar a API.
"""
from __future__ import annotations

import logging
import threading
import time
import unicodedata
from typing import Any, Callable

import requests

from modules import spotify

log = logging.getLogger("jarvis.spotify")

MAX_TRACKS = 300  # faixas listadas por contexto (3 páginas de 100); o resto fica no app do Spotify
QUEUE_SIZE = 20
TTL_PLAYER_S = 3.0
TTL_CONTEXT_S = 60.0
TTL_QUEUE_S = 8.0
TTL_PLAYLISTS_S = 120.0
REPEAT_MODES = ("off", "context", "track")

NOT_LISTABLE_MSG = "O Spotify não deixa listar as faixas desta seleção; a fila de a seguir continua aqui."
NOTHING_MSG = "Nada está tocando agora. Escolha uma das suas playlists para começar."

_cache: dict[str, tuple[float, Any]] = {}
_lock = threading.Lock()


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def _cached(key: str, ttl: float, fn: Callable[[], Any], clock: Callable[[], float] = time.monotonic) -> Any:
    now = clock()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    value = fn()
    with _lock:
        _cache[key] = (now, value)
    return value


def _forget(*prefixes: str) -> None:
    """Depois de mudar o player, o que estava no cache fica velho."""
    with _lock:
        for key in [k for k in _cache if k.startswith(prefixes)]:
            _cache.pop(key, None)


def _get(path: str, **params) -> dict:
    """GET na API com o motivo certo quando o Spotify recusa: falta de permissão vira "conecte de novo"."""
    try:
        response = spotify._request("GET", path, params=params or None)
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else 0
        if status == 403:
            raise spotify.SpotifyError("scope", spotify.RECONNECT_MSG) from exc
        if status == 404:
            raise spotify.SpotifyError("not_listable", NOT_LISTABLE_MSG) from exc
        raise
    if getattr(response, "status_code", 200) == 204:
        return {}
    return response.json() or {}


# ---------------------------------------------------------------- partes puras (testadas sem rede)

def _image(images: list | None, max_w: int = 320) -> str | None:
    """As capas vêm da maior para a menor: a primeira que caiba em max_w (senão a menor)."""
    images = images or []
    small = [img for img in images if (img.get("width") or 0) and (img.get("width") or 0) <= max_w]
    if small:
        return small[0].get("url")
    return images[-1].get("url") if images else None


def parse_track(item: dict | None, index: int = 0, fallback_image: str | None = None) -> dict | None:
    """Uma faixa (ou episódio) no formato da janela. None para itens vazios ou locais sem uri."""
    if not item or not item.get("uri"):
        return None
    album = item.get("album") or {}
    artists = item.get("artists") or []
    if not artists and item.get("show"):  # episódio de podcast
        artists = [{"name": (item.get("show") or {}).get("name", "")}]
    return {
        "uri": item["uri"],
        "index": index,
        "title": item.get("name") or "Faixa sem nome",
        "artist": ", ".join(a.get("name", "") for a in artists if a.get("name")),
        "album": album.get("name", ""),
        "image": _image(album.get("images") or item.get("images"), 128) or fallback_image,
        "duration_ms": int(item.get("duration_ms") or 0),
        "playable": item.get("is_playable", True) is not False,
    }


def parse_player(payload: dict | None) -> dict:
    """Estado do player (/me/player) para a janela. {"state": "idle"} quando nada está tocando."""
    if not payload or not payload.get("item"):
        device = (payload or {}).get("device") or {}
        return {"state": "idle", "volume": device.get("volume_percent"), "device": device.get("name") or ""}
    item = payload["item"]
    device = payload.get("device") or {}
    context = payload.get("context") or {}
    track = parse_track(item) or {}
    track["image"] = _image((item.get("album") or {}).get("images"), 640) or track.get("image")
    return {
        "state": "playing" if payload.get("is_playing") else "paused",
        "track": track,
        "progress_ms": int(payload.get("progress_ms") or 0),
        "duration_ms": int(item.get("duration_ms") or 0),
        "shuffle": bool(payload.get("shuffle_state")),
        "repeat": payload.get("repeat_state") if payload.get("repeat_state") in REPEAT_MODES else "off",
        "volume": device.get("volume_percent"),
        "device": device.get("name") or "",
        "context": {"type": context.get("type") or "", "uri": context.get("uri") or ""},
    }


def context_kind(uri: str) -> tuple[str, str]:
    """('playlist', id) | ('album', id) | ('collection', '') | ('artist', id) | ('', '')."""
    parts = (uri or "").split(":")
    if len(parts) >= 3 and parts[0] == "spotify":
        if parts[-1] == "collection":
            return "collection", ""
        if parts[1] in ("playlist", "album", "artist", "show"):
            return parts[1], parts[2]
    return "", ""


def parse_queue(payload: dict | None, limit: int = QUEUE_SIZE) -> list[dict]:
    items = (payload or {}).get("queue") or []
    out = []
    for i, item in enumerate(items[:limit]):
        track = parse_track(item, i)
        if track:
            out.append(track)
    return out


def parse_playlists(payload: dict | None) -> list[dict]:
    out = []
    for p in (payload or {}).get("items") or []:
        if not p or not p.get("uri"):
            continue
        tracks = p.get("tracks") or p.get("items") or {}
        out.append({
            "uri": p["uri"],
            "name": p.get("name") or "Playlist sem nome",
            "owner": (p.get("owner") or {}).get("display_name") or "",
            "image": _image(p.get("images"), 320),
            "total": int(tracks.get("total") or 0) if isinstance(tracks, dict) else 0,
        })
    return out


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", (text or "").lower())
    return " ".join("".join(c for c in text if not unicodedata.combining(c) and (c.isalnum() or c.isspace())).split())


def filter_tracks(tracks: list[dict], query: str) -> list[dict]:
    """Busca dentro da lista (nome, artista ou álbum), sem acento e sem maiúscula. Mesma regra da central."""
    q = _norm(query)
    if not q:
        return list(tracks)
    return [t for t in tracks if q in _norm(f"{t.get('title', '')} {t.get('artist', '')} {t.get('album', '')}")]


def find_track(tracks: list[dict], query: str) -> dict | None:
    """A faixa da lista que melhor bate com o que o usuário falou ("toca Evidências dessa playlist").
    Nome igual > nome começando com > nome contendo > todas as palavras em nome+artista."""
    q = _norm(query)
    if not q:
        return None
    titles = [(t, _norm(t.get("title", ""))) for t in tracks if t.get("playable", True)]
    for test in (lambda n: n == q, lambda n: n.startswith(q), lambda n: q in n):
        found = next((t for t, n in titles if test(n)), None)
        if found:
            return found
    words = q.split()
    for t, n in titles:
        full = f"{n} {_norm(t.get('artist', ''))}"
        if all(w in full.split() or w in full for w in words):
            return t
    return None


# ---------------------------------------------------------------- consultas (com cache curto)

def player() -> dict:
    return _cached("player", TTL_PLAYER_S, lambda: parse_player(_get("/me/player", additional_types="track,episode")))


def queue() -> list[dict]:
    return _cached("queue", TTL_QUEUE_S, lambda: parse_queue(_get("/me/player/queue")))


def playlists() -> list[dict]:
    return _cached("playlists", TTL_PLAYLISTS_S, lambda: parse_playlists(_get("/me/playlists", limit=50)))


def _pages(path: str, page: int, key_item: str | None, fallback_image: str | None = None, **params) -> tuple[list[dict], int]:
    """Lê até MAX_TRACKS faixas, página por página. key_item: o campo que guarda a faixa ("track" nas playlists e
    nas Curtidas; None nos álbuns, onde o item já é a faixa)."""
    tracks: list[dict] = []
    offset, total = 0, 0
    while offset < MAX_TRACKS:
        data = _get(path, limit=page, offset=offset, **params)
        items = data.get("items") or []
        total = int(data.get("total") or len(items))
        for raw in items:
            item = (raw.get(key_item) or raw.get("item")) if key_item else raw
            track = parse_track(item, len(tracks), fallback_image)
            if track:
                tracks.append(track)
        offset += page
        if not data.get("next") or not items:
            break
    return tracks, total


def _playlist(pid: str) -> dict:
    meta = _get(f"/playlists/{pid}", fields="name,uri,images,owner(display_name)")
    try:
        # V9.6.2: em 2026 o Spotify passou a chamar as faixas da playlist de "items"; o caminho antigo fica de reserva
        tracks, total = _pages(f"/playlists/{pid}/items", 100, "track")
    except spotify.SpotifyError as exc:
        if exc.code != "not_listable":
            raise
        tracks, total = _pages(f"/playlists/{pid}/tracks", 100, "track")
    return {"type": "playlist", "name": meta.get("name") or "Playlist", "owner": (meta.get("owner") or {}).get("display_name") or "",
            "image": _image(meta.get("images"), 320), "tracks": tracks, "total": total}


def _album(aid: str) -> dict:
    meta = _get(f"/albums/{aid}")
    image = _image(meta.get("images"), 320)
    tracks, total = _pages(f"/albums/{aid}/tracks", 50, None, image)
    for t in tracks:
        t["album"] = t["album"] or meta.get("name", "")
    return {"type": "album", "name": meta.get("name") or "Álbum",
            "owner": ", ".join(a.get("name", "") for a in meta.get("artists") or [] if a.get("name")),
            "image": image, "tracks": tracks, "total": total}


def _collection() -> dict:
    tracks, total = _pages("/me/tracks", 50, "track")
    return {"type": "collection", "name": "Músicas Curtidas", "owner": "", "image": None, "tracks": tracks, "total": total}


def context_tracks(uri: str) -> dict:
    """As faixas de uma playlist, álbum ou das Curtidas. Outros contextos (artista, rádio): lista vazia + aviso."""
    kind, cid = context_kind(uri)

    def load() -> dict:
        if kind == "playlist":
            data = _playlist(cid)
        elif kind == "album":
            data = _album(cid)
        elif kind == "collection":
            data = _collection()
        else:
            return {"type": kind or "", "uri": uri, "name": "", "owner": "", "image": None, "tracks": [], "total": 0,
                    "listable": False, "message": NOT_LISTABLE_MSG if uri else NOTHING_MSG}
        return {**data, "uri": uri, "listable": True, "message": ""}

    try:
        return _cached(f"context:{uri}", TTL_CONTEXT_S, load)
    except spotify.SpotifyError as exc:
        if exc.code != "not_listable":
            raise
        # V9.6.2: playlists feitas pelo próprio Spotify (Daily Mix, Descobertas) não abrem para apps de fora
        log.info("Contexto do Spotify sem lista disponível: %s", uri)
        return {"type": kind, "uri": uri, "name": "", "owner": "", "image": None, "tracks": [], "total": 0,
                "listable": False, "message": NOT_LISTABLE_MSG}


def current_list() -> dict:
    """Player + faixas do contexto atual + fila, tudo de uma vez (é o que a janela expandida mostra)."""
    state = player()
    uri = (state.get("context") or {}).get("uri") or ""
    ctx = context_tracks(uri) if uri else {"type": "", "uri": "", "name": "", "owner": "", "image": None, "tracks": [],
                                          "total": 0, "listable": False,
                                          "message": NOTHING_MSG if state.get("state") == "idle" else NOT_LISTABLE_MSG}
    current = ((state.get("track") or {}).get("uri")) or ""
    return {"player": state, "context": ctx, "current_uri": current,
            "current_index": next((t["index"] for t in ctx["tracks"] if t["uri"] == current), -1)}


# ---------------------------------------------------------------- ações (exigem Premium e um aparelho)

def play_in_context(context_uri: str, track_uri: str | None = None, position: int | None = None) -> None:
    """Toca a playlist/álbum a partir de uma faixa (o resto da lista vem depois, como no app)."""
    kind, _ = context_kind(context_uri)
    if not kind:
        raise ValueError("Seleção do Spotify inválida.")
    body: dict = {"context_uri": context_uri}
    if track_uri:
        body["offset"] = {"uri": track_uri}
    elif position is not None:
        body["offset"] = {"position": max(0, int(position))}
    spotify._play(body)
    _forget("player", "queue")


def play_uris(uris: list[str], start: int = 0) -> None:
    """Sem contexto (rádio, faixa avulsa): toca a partir de uma faixa da fila."""
    uris = [u for u in uris if isinstance(u, str) and u.startswith("spotify:")][:100]
    if not uris:
        raise ValueError("Nenhuma faixa para tocar.")
    spotify._play({"uris": uris, "offset": {"position": max(0, min(int(start), len(uris) - 1))}})
    _forget("player", "queue")


def _player_put(path: str, **params) -> None:
    try:
        spotify._request("PUT", path, params=params)
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else 0
        if status == 403:
            raise spotify.SpotifyError("premium", spotify.PREMIUM_MSG) from exc
        if status == 404:
            raise spotify.SpotifyError("no_device", spotify.NO_DEVICE_MSG) from exc
        raise
    _forget("player", "queue")


def set_shuffle(state: bool) -> None:
    _player_put("/me/player/shuffle", state="true" if state else "false")


def set_repeat(mode: str) -> None:
    if mode not in REPEAT_MODES:
        raise ValueError("Repetir: use off, context ou track.")
    _player_put("/me/player/repeat", state=mode)


def seek(position_ms: int) -> None:
    _player_put("/me/player/seek", position_ms=max(0, int(position_ms)))


def next_in_list() -> dict | None:
    """Avança e devolve a faixa que deve tocar agora (a primeira da fila), para o JARVIS dizer o nome."""
    upcoming = None
    try:
        q = queue()
        upcoming = q[0] if q else None
    except (spotify.SpotifyError, RuntimeError, requests.RequestException):
        log.info("Fila do Spotify indisponível antes de avançar", exc_info=True)
    spotify.next_track()
    _forget("player", "queue")
    return upcoming
