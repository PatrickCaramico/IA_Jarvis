"""Integração Spotify Web API via OAuth 2.0, com tokens armazenados localmente."""
import logging
import os
import secrets
import threading
import time
from urllib.parse import urlencode

import requests

from config import settings
from core import safe_io

_TOKEN_PATH = settings.DATA_DIR / "spotify_token.json"
_states: set[str] = set()
_AUTH_URL = "https://accounts.spotify.com/authorize"
_TOKEN_URL = "https://accounts.spotify.com/api/token"
_API_URL = "https://api.spotify.com/v1"
log = logging.getLogger("jarvis.spotify")
DEVICE_WAIT_S = 12  # V8.13.2: tempo para o app do Spotify aparecer depois de aberto pelo JARVIS


class SpotifyError(RuntimeError):
    """V8.13.2: falha de tocar com o motivo certo (a mensagem já é a frase para a tela)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


NO_DEVICE_MSG = "Não achei o Spotify aberto em nenhum aparelho. Abra o Spotify (no PC ou no celular) e tente de novo."
PREMIUM_MSG = "O Spotify só deixa o JARVIS escolher a música com uma conta Premium."
# V9.6.2: + playlist-read-private/collaborative e user-library-read para a janela mostrar as playlists do usuário e
# as faixas da playlist (ou das Curtidas) que está tocando. Quem conectou antes precisa conectar de novo: o
# `missing_scopes()` compara o que o Spotify concedeu (campo "scope" do token) com esta lista.
_SCOPES = ("user-modify-playback-state user-read-playback-state user-read-currently-playing "
           "playlist-read-private playlist-read-collaborative user-library-read")
RECONNECT_MSG = "Para ver as playlists aqui, conecte o Spotify de novo: ele vai pedir uma permissão nova."


def missing_scopes() -> list[str]:
    """V9.6.2: permissões da lista acima que o token guardado não tem ([] = está tudo certo ou não dá para saber)."""
    data = _load_token()
    if not data:
        return []
    granted = data.get("scope")
    if not isinstance(granted, str):
        return []  # token antigo sem o campo: a falta aparece no primeiro 403 de permissão
    have = set(granted.split())
    return [s for s in _SCOPES.split() if s not in have]


def configured() -> bool:
    return bool(settings.SPOTIFY_CLIENT_ID and settings.SPOTIFY_CLIENT_SECRET)


def connected() -> bool:
    return _TOKEN_PATH.exists()


def authorization_url() -> str:
    if not configured():
        raise RuntimeError("Spotify não configurado. Preencha SPOTIFY_CLIENT_ID e SPOTIFY_CLIENT_SECRET.")
    state = secrets.token_urlsafe(32)
    _states.add(state)
    return f"{_AUTH_URL}?{urlencode({'client_id': settings.SPOTIFY_CLIENT_ID, 'response_type': 'code', 'redirect_uri': settings.SPOTIFY_REDIRECT_URI, 'scope': _SCOPES, 'state': state})}"


def exchange_code(code: str, state: str) -> None:
    if state not in _states:
        raise ValueError("Estado OAuth do Spotify inválido ou expirado.")
    _states.discard(state)
    response = requests.post(
        _TOKEN_URL,
        data={"grant_type": "authorization_code", "code": code, "redirect_uri": settings.SPOTIFY_REDIRECT_URI},
        auth=(settings.SPOTIFY_CLIENT_ID, settings.SPOTIFY_CLIENT_SECRET),
        timeout=20,
    )
    response.raise_for_status()
    token = response.json()
    token["created_at"] = time.time()
    _save_token(token)  # V9.6.2: conectou de novo: some o "conecte de novo" (o token novo não tem "revoked")
    _health.update(auth_lost=False, last_error="", premium=None)


def disconnect() -> None:
    if _TOKEN_PATH.exists():
        _TOKEN_PATH.unlink()
    safe_io.forget_json_cache()


# ---------------------------------------------------------------- V9.6.2: conexão robusta
# O que o log do PC mostrou (logs/jarvis.log, 12/11 a 06/12):
# - 04/12 20:42: a música da manhã falhou por uma queda de SSL passageira (SSLEOFError em /me/player/devices e
#   depois em /me/player/volume). Ninguém tentava de novo: um soluço da rede derrubava o pedido inteiro.
# - 12/11: "pausar" com o Spotify parado havia um tempo deu 404 (nenhum aparelho ativo) e o protocolo falhou.
# - o token era renovado só no último minuto, dentro do pedido; uma renovação que falhasse (rede) virava "autorize
#   novamente", e um 401 também, mesmo quando bastava renovar. Dois pedidos juntos renovavam duas vezes.
# Agora: o token é renovado antes (5 min de folga, e o serviço de fundo em skills/spotify_conexao.py renova sozinho),
# com trava; falha passageira (rede, SSL, 429, 5xx) tenta de novo com espera curta e prazo total; 401 renova uma vez
# e repete; só um refresh_token recusado pelo Spotify ("invalid_grant") vira "conecte de novo".
REFRESH_MARGIN_S = 300       # renova quando faltam 5 min (o token dura 1 h)
REQUEST_TIMEOUT = (4, 10)    # conectar / esperar resposta (antes: 20 s numa coisa só)
RETRIES = 2                  # novas tentativas numa falha passageira
RETRY_BUDGET_S = 14.0        # nunca passa disso tentando (as rotas têm prazo de 15 a 35 s)
MAX_RETRY_AFTER_S = 3.0      # 429: espera o que o Spotify pedir, até 3 s; mais que isso, desiste agora
_TRANSIENT_STATUS = {429, 500, 502, 503, 504}
_IDEMPOTENT = {"GET", "PUT", "DELETE"}  # POST (próxima/anterior) só repete se o pedido nem saiu daqui
_token_lock = threading.Lock()
_health: dict = {"auth_lost": False, "premium": None, "last_error": "", "last_ok": 0.0}
RECONNECT_AUTH_MSG = "A conexão com o Spotify foi desfeita. Toque em CONECTAR DE NOVO para autorizar outra vez."
OFFLINE_MSG = "O Spotify não respondeu agora (internet ou o próprio Spotify). Eu tento de novo sozinho."


def _sleep(seconds: float) -> None:  # trocado nos testes
    time.sleep(seconds)


def _http(method: str, url: str, **kwargs) -> requests.Response:  # trocado nos testes (sem internet)
    return requests.request(method, url, **kwargs)


def _load_token() -> dict:
    """O token guardado ({} se não há ou está ilegível). Lido pelo safe_io (cache por data/tamanho)."""
    if not _TOKEN_PATH.exists():
        return {}
    try:
        data = safe_io.read_json(_TOKEN_PATH)
    except (OSError, ValueError):
        log.exception("Token do Spotify ilegível")
        return {}
    return data if isinstance(data, dict) else {}


def _save_token(data: dict) -> None:
    safe_io.write_json(_TOKEN_PATH, data, indent=None)


def token_seconds_left(data: dict | None = None, now: float | None = None) -> float:
    data = _load_token() if data is None else data
    if not data:
        return 0.0
    now = time.time() if now is None else now
    return float(data.get("created_at", 0)) + float(data.get("expires_in", 0)) - now


def auth_lost() -> bool:
    """O Spotify recusou a renovação (acesso revogado ou senha trocada): só conectando de novo."""
    return bool(_health.get("auth_lost")) or bool(_load_token().get("revoked"))


def _transient(exc: Exception) -> bool:
    return isinstance(exc, (requests.ConnectionError, requests.Timeout))


def refresh_token(force: bool = False) -> str:
    """Renova o token (com trava: dois pedidos juntos não renovam duas vezes) e devolve o access_token.

    Sem force, só renova quando faltam menos de REFRESH_MARGIN_S. Falha passageira: tenta de novo e, se não der,
    levanta a exceção da rede (o token velho continua guardado e vale até expirar). Refresh recusado
    (400/401 invalid_grant): marca "revoked" e levanta SpotifyError("reconnect")."""
    with _token_lock:
        data = _load_token()
        if not data:
            raise RuntimeError("Spotify ainda não está conectado. Autorize a integração primeiro.")
        if data.get("revoked"):
            raise SpotifyError("reconnect", RECONNECT_AUTH_MSG)
        if not force and token_seconds_left(data) > REFRESH_MARGIN_S:
            return data["access_token"]
        if not data.get("refresh_token"):
            raise SpotifyError("reconnect", RECONNECT_AUTH_MSG)
        started = time.monotonic()
        for attempt in range(RETRIES + 1):
            try:
                response = requests.post(
                    _TOKEN_URL,
                    data={"grant_type": "refresh_token", "refresh_token": data["refresh_token"]},
                    auth=(settings.SPOTIFY_CLIENT_ID, settings.SPOTIFY_CLIENT_SECRET),
                    timeout=REQUEST_TIMEOUT,
                )
            except (requests.ConnectionError, requests.Timeout) as exc:
                if attempt < RETRIES and time.monotonic() - started < RETRY_BUDGET_S:
                    log.info("Spotify: renovação do token falhou na rede (%s); tentando de novo", type(exc).__name__)
                    _sleep(0.6 * (attempt + 1))
                    continue
                _health["last_error"] = "offline"
                raise
            if response.status_code in (400, 401):
                body = _json_or_empty(response)
                log.warning("Spotify recusou a renovação do token (%s): %s", response.status_code, body.get("error"))
                if body.get("error") in ("invalid_grant", "invalid_client") or response.status_code == 401:
                    _save_token({**data, "revoked": True})
                    _health["auth_lost"] = True
                    raise SpotifyError("reconnect", RECONNECT_AUTH_MSG)
            if response.status_code in _TRANSIENT_STATUS and attempt < RETRIES and time.monotonic() - started < RETRY_BUDGET_S:
                _sleep(_retry_wait(response, attempt))
                continue
            response.raise_for_status()
            # o Spotify às vezes devolve um refresh_token novo; sem ele, o antigo continua valendo
            refreshed = {**data, **response.json(), "created_at": time.time()}
            refreshed.pop("revoked", None)
            _save_token(refreshed)
            _health.update(auth_lost=False, last_ok=time.time())
            log.info("Spotify: token renovado (vale por %s s)", refreshed.get("expires_in"))
            return refreshed["access_token"]
    raise RuntimeError("Não consegui renovar o token do Spotify.")  # pragma: no cover - o laço sempre sai antes


def _access_token() -> str:
    data = _load_token()
    if not data:
        raise RuntimeError("Spotify ainda não está conectado. Autorize a integração primeiro.")
    if data.get("revoked"):
        raise SpotifyError("reconnect", RECONNECT_AUTH_MSG)
    if token_seconds_left(data) > 60:
        return data["access_token"]
    return refresh_token(force=True)


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_access_token()}"}


def _json_or_empty(response) -> dict:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _retry_wait(response, attempt: int) -> float:
    """429: o Retry-After do Spotify (até MAX_RETRY_AFTER_S); 5xx: espera curta crescente."""
    if getattr(response, "status_code", 0) == 429:
        try:
            return min(MAX_RETRY_AFTER_S, max(0.2, float(response.headers.get("Retry-After", 1))))
        except (TypeError, ValueError):
            return 1.0
    return 0.5 * (attempt + 1)


def _reason(response) -> str:
    return str((_json_or_empty(response).get("error") or {}).get("reason") or "") if response is not None else ""


def _request(method: str, path: str, **kwargs) -> requests.Response:
    """Um pedido à API, com a conexão robusta da V9.6.2 (ver acima). Devolve a resposta 200/202/204; outros
    status levantam requests.HTTPError (como antes), e uma autorização perdida levanta SpotifyError("reconnect")."""
    method = method.upper()
    url = f"{_API_URL}{path}"
    started = time.monotonic()
    renewed = False
    attempt = 0
    while True:
        try:
            response = _http(method, url, headers=_headers(), timeout=REQUEST_TIMEOUT, **kwargs)
        except (requests.ConnectionError, requests.Timeout) as exc:
            # SSL/conexão caiu antes de mandar: pode repetir sempre; resposta que não veio: só o que é idempotente
            sent = isinstance(exc, requests.ReadTimeout)
            if attempt < RETRIES and time.monotonic() - started < RETRY_BUDGET_S and (not sent or method in _IDEMPOTENT):
                attempt += 1
                log.info("Spotify: %s %s falhou na rede (%s); tentativa %s", method, path, type(exc).__name__, attempt + 1)
                _sleep(0.5 * attempt)
                continue
            _health["last_error"] = "offline"
            raise
        status = response.status_code
        if status == 401 and not renewed:
            renewed = True  # token recusado antes da hora (revogado e devolvido, relógio): renova uma vez e repete
            refresh_token(force=True)
            continue
        if status == 401:
            _health["auth_lost"] = True
            raise SpotifyError("reconnect", RECONNECT_AUTH_MSG)
        if status in _TRANSIENT_STATUS and attempt < RETRIES and time.monotonic() - started < RETRY_BUDGET_S \
                and (status == 429 or method in _IDEMPOTENT):
            wait = _retry_wait(response, attempt)
            if status == 429 and float(response.headers.get("Retry-After", 0) or 0) > MAX_RETRY_AFTER_S:
                log.warning("Spotify pediu para esperar %s s (429); não insisto agora", response.headers.get("Retry-After"))
            else:
                attempt += 1
                _sleep(wait)
                continue
        if status == 403 and _reason(response) == "PREMIUM_REQUIRED":
            _health["premium"] = False
        if status not in (200, 202, 204):
            _health["last_error"] = f"http_{status}"
            response.raise_for_status()
        _health.update(last_error="", last_ok=time.time())
        return response


def devices() -> list[dict]:
    """V8.13.2: aparelhos com o Spotify aberto nesta conta (PC, celular, caixa de som)."""
    return list(_request("GET", "/me/player/devices").json().get("devices") or [])


def pick_device(items: list[dict]) -> dict | None:
    """O que está tocando/ativo; senão o computador; senão o primeiro. Aparelho restrito não aceita controle."""
    usable = [d for d in items if d.get("id") and not d.get("is_restricted")]
    for test in (lambda d: d.get("is_active"), lambda d: (d.get("type") or "").lower() == "computer", lambda d: True):
        found = next((d for d in usable if test(d)), None)
        if found:
            return found
    return None


def _launch_app() -> bool:
    """Abre o app do Spotify no PC (Windows), sem esperar. Devolve se conseguiu pedir."""
    if os.name != "nt":
        return False
    try:
        os.startfile("spotify:")  # type: ignore[attr-defined]  # noqa: S606 - protocolo fixo, nada vindo de fora
        return True
    except OSError:
        log.exception("Não consegui abrir o app do Spotify")
        return False


def _computer(items: list[dict]) -> dict | None:
    """O Spotify deste PC (tipo "Computer"), se estiver aberto."""
    return next((d for d in items if d.get("id") and not d.get("is_restricted")
                 and (d.get("type") or "").lower() == "computer"), None)


def ensure_device(launch: bool = True, wait_s: float = DEVICE_WAIT_S, sleep=time.sleep, prefer_computer: bool = False) -> str:
    """V8.13.2: id do aparelho onde tocar. Antes o JARVIS mandava tocar "em lugar nenhum" e o Spotify recusava
    (404, sem aparelho ativo) quando o app estava fechado ou parado havia um tempo. Agora escolhe um aparelho e,
    sem nenhum, abre o Spotify do PC e espera ele aparecer.

    V9.5.5 (prefer_computer, música da manhã): com o Spotify do celular aberto, o JARVIS escolhia o celular e nem
    abria o programa no PC (a música do "bom dia" não tocava aqui). Agora abre o do PC e espera por ele; só se ele
    não aparecer a tempo usa outro aparelho."""
    items = devices()
    if prefer_computer:
        pc = _computer(items)
        if pc:
            return pc["id"]
        if launch and _launch_app():
            deadline = time.monotonic() + wait_s
            while time.monotonic() < deadline:
                sleep(1.0)
                items = devices()
                pc = _computer(items)
                if pc:
                    return pc["id"]
            log.warning("O Spotify do PC não apareceu em %.0f s; uso outro aparelho, se houver.", wait_s)
        found = pick_device(items)
        if found:
            return found["id"]
        raise SpotifyError("no_device", NO_DEVICE_MSG)
    found = pick_device(items)
    if found:
        return found["id"]
    if launch and _launch_app():
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            sleep(1.0)
            found = pick_device(devices())
            if found:
                return found["id"]
    raise SpotifyError("no_device", NO_DEVICE_MSG)


def _play(body: dict | None = None, launch: bool = True, device_id: str | None = None) -> None:
    """Toca no aparelho escolhido, com o motivo certo quando o Spotify recusa.

    V9.6.2: conta sem Premium (o Spotify já disse PREMIUM_REQUIRED nesta execução) não abre o app à toa; e se o
    aparelho escolhido sumiu entre a escolha e o "toca" (404), escolhe outro uma vez antes de desistir."""
    if _health.get("premium") is False:
        launch = False
    device_id = device_id or ensure_device(launch=launch)
    for retry in (False, True):
        try:
            _request("PUT", "/me/player/play", params={"device_id": device_id}, json=body or None)
            _health["premium"] = True
            return
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else 0
            if status == 403:
                raise SpotifyError("premium", PREMIUM_MSG) from exc
            if status == 404 and not retry:
                other = pick_device([d for d in devices() if d.get("id") != device_id])
                if other:
                    log.info("Spotify: o aparelho sumiu; tocando em %s", other.get("name"))
                    device_id = other["id"]
                    continue
            if status == 404:
                raise SpotifyError("no_device", NO_DEVICE_MSG) from exc
            raise


def play() -> None:
    _play()


def _player_command(method: str, path: str, quiet_without_device: bool = False) -> None:
    """V9.6.2: pausar/próxima/anterior sem aparelho ATIVO (404): antes falhava ("pausar" no protocolo de 12/11).
    Agora manda para um aparelho do usuário que esteja aberto; sem nenhum, pausar não tem o que fazer (fica
    quieto) e próxima/anterior dizem para abrir o Spotify."""
    try:
        _request(method, path)
        return
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else 0
        if status == 403 and _health.get("premium") is False:
            raise SpotifyError("premium", PREMIUM_MSG) from exc
        if status != 404:
            raise
    found = pick_device(devices())
    if not found:
        if quiet_without_device:
            log.info("Spotify: %s sem nenhum aparelho aberto; nada a fazer", path)
            return
        raise SpotifyError("no_device", NO_DEVICE_MSG)
    try:
        _request(method, path, params={"device_id": found["id"]})
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else 0
        if status == 404 and quiet_without_device:
            return
        if status == 404:
            raise SpotifyError("no_device", NO_DEVICE_MSG) from exc
        if status == 403:
            raise SpotifyError("premium", PREMIUM_MSG) from exc
        raise


def pause() -> None:
    _player_command("PUT", "/me/player/pause", quiet_without_device=True)


def next_track() -> None:
    _player_command("POST", "/me/player/next")


def previous_track() -> None:
    _player_command("POST", "/me/player/previous")


def current_track() -> str:
    response = _request("GET", "/me/player/currently-playing")
    if response.status_code == 204:
        return "Nenhuma música está tocando no momento."
    item = response.json().get("item") or {}
    artists = ", ".join(artist.get("name", "") for artist in item.get("artists", []))
    return f"Está tocando {item.get('name', 'uma faixa desconhecida')} de {artists}."


def parse_now_playing(status_code: int, payload: dict | None) -> dict:
    """V4.2.2: faixa atual em partes para o cartão "Tocando agora". Função pura (testada)."""
    if status_code == 204 or not payload or not payload.get("item"):
        return {"state": "idle"}
    item = payload["item"]
    images = (item.get("album") or {}).get("images") or []
    # As capas vêm da maior para a menor: a de ~300 px basta para a miniatura
    image = next((img["url"] for img in images if (img.get("width") or 0) <= 320), images[-1]["url"] if images else None)
    return {
        "state": "playing" if payload.get("is_playing") else "paused",
        "title": item.get("name") or "Faixa desconhecida",
        "artist": ", ".join(a.get("name", "") for a in item.get("artists", []) if a.get("name")),
        "album": (item.get("album") or {}).get("name", ""),
        "image": image,
        "progress_ms": payload.get("progress_ms") or 0,
        "duration_ms": item.get("duration_ms") or 0,
    }


def now_playing() -> dict:
    response = _request("GET", "/me/player/currently-playing")
    return parse_now_playing(response.status_code, response.json() if response.status_code != 204 else None)


def playback_snapshot() -> dict | None:
    """V9.6.1: o que está tocando, para retomar depois ("guarda meu trabalho"): faixa, playlist/álbum e posição.
    None quando nada está tocando."""
    response = _request("GET", "/me/player")
    if response.status_code == 204:
        return None
    data = response.json() or {}
    item = data.get("item") or {}
    if not data.get("is_playing") or not item.get("uri"):
        return None
    return {"track_uri": item["uri"], "context_uri": (data.get("context") or {}).get("uri") or "",
            "position_ms": int(data.get("progress_ms") or 0), "title": item.get("name") or "",
            "artist": ", ".join(a.get("name", "") for a in item.get("artists", []) if a.get("name"))}


def resume_snapshot(snap: dict) -> None:
    """V9.6.1: volta a tocar o que o playback_snapshot guardou, do mesmo ponto."""
    body: dict = {"position_ms": int(snap.get("position_ms") or 0)}
    if snap.get("context_uri"):
        body.update(context_uri=snap["context_uri"], offset={"uri": snap["track_uri"]})
    else:
        body["uris"] = [snap["track_uri"]]
    _play(body)


def find_track(query: str) -> dict | None:
    """V8.14.1: a primeira faixa da busca (ou None)."""
    response = _request("GET", "/search", params={"q": query.strip(), "type": "track", "limit": 1})
    items = response.json().get("tracks", {}).get("items", [])
    return items[0] if items else None


def search_and_play(query: str, playlist: bool = False) -> str:
    query = query.strip()
    if not query:
        raise ValueError("Informe o nome da música ou playlist.")
    item_type = "playlist" if playlist else "track"
    response = _request("GET", "/search", params={"q": query, "type": item_type, "limit": 1})
    items = response.json().get(f"{item_type}s", {}).get("items", [])
    if not items:
        return f"Não encontrei {item_type} com o nome '{query}'."
    item = items[0]
    if playlist:
        _play({"context_uri": item["uri"]})  # V8.13.2: num aparelho de verdade (abre o Spotify se precisar)
        return f"Iniciando a playlist {item.get('name', query)}, senhor."
    _play({"uris": [item["uri"]]})
    artists = ", ".join(artist.get("name", "") for artist in item.get("artists", []))
    return f"Tocando {item.get('name', query)} de {artists}, senhor."


def playlist_uri(value: str) -> str:
    """Aceita 'spotify:playlist:ID' ou 'https://open.spotify.com/playlist/ID?si=...'."""
    value = (value or "").strip()
    if value.startswith("spotify:playlist:"):
        return value
    marker = "open.spotify.com/playlist/"
    if marker in value:
        pid = value.split(marker, 1)[1].split("?", 1)[0].split("/", 1)[0]
        if pid:
            return f"spotify:playlist:{pid}"
    raise ValueError("Link de playlist do Spotify inválido.")


def current_volume() -> int | None:
    """V8.15.1: volume do aparelho que está com o Spotify agora (None: nenhum aparelho ou ele não informa)."""
    response = _request("GET", "/me/player")
    if response.status_code == 204:
        return None
    vol = ((response.json() or {}).get("device") or {}).get("volume_percent")
    return int(vol) if isinstance(vol, (int, float)) else None


def set_volume(percent: int, device_id: str | None = None) -> None:
    params = {"volume_percent": max(0, min(100, int(percent)))}
    if device_id:  # V8.14.1: volume de um aparelho que ainda não está tocando (antes de começar a música)
        params["device_id"] = device_id
    _request("PUT", "/me/player/volume", params=params)


def play_playlist(uri: str, ramp: bool = True, target_volume: int = 60) -> str:
    """Toca uma playlist (exige Spotify Premium e um dispositivo ativo).

    Com ramp=True o volume sobe aos poucos até target_volume. Se o dispositivo não aceitar
    controle de volume, a música toca mesmo assim.
    """
    context = playlist_uri(uri)
    if ramp:
        try:
            set_volume(10)
        except Exception:  # noqa: BLE001 - alguns dispositivos não permitem volume remoto
            ramp = False
    _play({"context_uri": context})
    if ramp:
        for vol in range(20, target_volume + 1, 10):
            time.sleep(0.8)
            try:
                set_volume(vol)
            except Exception:  # noqa: BLE001
                break
    return "Playlist de abertura iniciada."


# ---------------------------------------------------------------- V9.6.2: estado da conexão para a janela
STATE_TEXT = {
    "not_configured": "O Spotify não está configurado neste PC.",
    "not_connected": "Conecte o Spotify para controlar a música por aqui.",
    "reconnect": RECONNECT_AUTH_MSG,
    "scope": RECONNECT_MSG,
    "offline": OFFLINE_MSG,
    "no_device": "Sem aparelho ativo: abra o Spotify no PC ou no celular.",
    "connected": "Conectado.",
}
_STATE_CACHE: dict = {"at": 0.0, "data": None}
STATE_TTL_S = 15.0
_STATE_LOCK = threading.Lock()


def connection_state(check: bool = True, now: float | None = None) -> dict:
    """Um estado claro para a janela: connected | no_device | reconnect | scope | offline | not_connected |
    not_configured, com a frase (`text`) e, quando conectado, o aparelho que vai tocar.

    check=False só olha o que está guardado (sem rede). Com check, pergunta os aparelhos ao Spotify (no máximo
    a cada STATE_TTL_S; renova o token sozinho se precisar). Bloqueante: quem chama do event loop usa to_thread."""
    if not configured():
        return {"state": "not_configured", "text": STATE_TEXT["not_configured"]}
    if not connected():
        return {"state": "not_connected", "text": STATE_TEXT["not_connected"]}
    if auth_lost():
        return {"state": "reconnect", "text": STATE_TEXT["reconnect"]}
    missing = missing_scopes()
    base = {"premium": _health.get("premium"), "missing_scopes": missing}
    if missing:
        return {**base, "state": "scope", "text": STATE_TEXT["scope"]}
    if not check:
        return {**base, "state": "connected", "text": STATE_TEXT["connected"], "checked": False}
    now = time.monotonic() if now is None else now
    with _STATE_LOCK:
        cached = _STATE_CACHE["data"]
        if cached is not None and now - _STATE_CACHE["at"] < STATE_TTL_S:
            return {**cached, "premium": _health.get("premium"), "missing_scopes": missing}
    try:
        items = devices()
    except SpotifyError as exc:
        data = {"state": exc.code if exc.code in STATE_TEXT else "reconnect", "text": str(exc)}
    except (requests.ConnectionError, requests.Timeout):
        log.info("Spotify: sem resposta ao conferir a conexão", exc_info=True)
        data = {"state": "offline", "text": STATE_TEXT["offline"]}
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else 0
        log.warning("Spotify respondeu %s ao conferir os aparelhos", status)
        data = {"state": "offline", "text": STATE_TEXT["offline"]}
    except RuntimeError as exc:
        data = {"state": "reconnect", "text": str(exc)}
    else:
        found = pick_device(items)
        if not found:
            data = {"state": "no_device", "text": STATE_TEXT["no_device"]}
        else:
            name = found.get("name") or "aparelho"
            active = bool(found.get("is_active"))
            data = {"state": "connected", "device": {"name": name, "type": (found.get("type") or "").lower(), "active": active},
                    "text": f"Conectado · tocando em {name}." if active else f"Conectado · pronto no {name}."}
    data["checked"] = True
    with _STATE_LOCK:
        _STATE_CACHE.update(at=now, data=data)
    return {**data, "premium": _health.get("premium"), "missing_scopes": missing}


def forget_state() -> None:
    with _STATE_LOCK:
        _STATE_CACHE.update(at=0.0, data=None)


def keep_alive() -> str:
    """V9.6.2: o que o serviço de fundo faz a cada rodada: renova o token antes de expirar. Devolve o que houve:
    off | lost | fresh | renewed | offline."""
    if not configured() or not connected():
        return "off"
    if auth_lost():
        return "lost"
    if token_seconds_left() > REFRESH_MARGIN_S:
        return "fresh"
    try:
        refresh_token()
    except SpotifyError:
        forget_state()
        return "lost"
    except (requests.ConnectionError, requests.Timeout, requests.HTTPError):
        log.info("Spotify: não deu para renovar o token agora; tento na próxima rodada", exc_info=True)
        return "offline"
    forget_state()
    return "renewed"
