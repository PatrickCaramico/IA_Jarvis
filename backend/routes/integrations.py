"""Rotas das integrações Google Agenda e Spotify."""

import logging
import asyncio
import time
from html import escape
from fastapi import HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel
import requests
from modules import google_calendar, spotify, spotify_lista
from fastapi import APIRouter


log = logging.getLogger("jarvis.integrations")
router = APIRouter()


class SpotifyControlRequest(BaseModel):
    action: str  # play | pause | next | previous


@router.post("/api/integrations/spotify/control")
async def spotify_control(req: SpotifyControlRequest) -> dict:
    """Controles simples de música (também liberados no modo visitante)."""
    actions = {
        "play": spotify.play,
        "pause": spotify.pause,
        "next": spotify.next_track,
        "previous": spotify.previous_track,
    }
    fn = actions.get(req.action)
    if fn is None:
        raise HTTPException(status_code=400, detail="Ação inválida. Use play, pause, next ou previous.")
    try:
        await asyncio.to_thread(fn)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.warning("Falha no controle do Spotify: %s", exc)
        raise HTTPException(status_code=502, detail="Não foi possível controlar o Spotify.") from exc
    return {"status": "ok"}


class SpotifyVolumeRequest(BaseModel):
    percent: int


@router.get("/api/integrations/spotify/volume")
async def spotify_volume_get() -> dict:
    """V8.15.1: volume da música agora (a barra do painel VOZ começa nele)."""
    from modules import prefs

    saved = prefs.get_all().get("music_volume", 60)
    try:
        vol = await asyncio.wait_for(asyncio.to_thread(spotify.current_volume), timeout=10)
    except Exception:  # noqa: BLE001 - sem Spotify agora: mostra o volume guardado
        vol = None
    return {"percent": vol if vol is not None else saved, "saved": saved, "live": vol is not None}


@router.post("/api/integrations/spotify/volume")
async def spotify_volume_set(req: SpotifyVolumeRequest) -> dict:
    """V8.15.1: a barra de volume da música (painel VOZ). Guarda a escolha (o fim do briefing sobe até ela)."""
    from modules import prefs

    percent = max(0, min(100, int(req.percent)))
    await asyncio.to_thread(prefs.update, music_volume=percent)
    try:
        await asyncio.wait_for(asyncio.to_thread(spotify.set_volume, percent), timeout=10)
    except spotify.SpotifyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.warning("Volume do Spotify: %s", exc)
        raise HTTPException(status_code=409, detail="Guardei o volume, mas o Spotify não deixou mudar agora (abra a música em algum aparelho).") from exc
    return {"percent": percent}


@router.get("/api/integrations/google-calendar/status")
async def google_calendar_status() -> dict:
    return {
        "configured": google_calendar.configured(),
        "connected": google_calendar.connected(),
    }


@router.get("/api/integrations/google-calendar/authorize")
async def google_calendar_authorize():
    try:
        return RedirectResponse(google_calendar.authorization_url())
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/api/integrations/google-calendar/callback")
async def google_calendar_callback(code: str | None = None, state: str | None = None, error: str | None = None):
    if error:
        return HTMLResponse(
            f"<h1>Google Calendar não conectado</h1><p>{error}</p><p>Você pode fechar esta janela.</p>",
            status_code=400,
        )
    if not code or not state:
        return HTMLResponse(
            "<h1>Resposta OAuth incompleta</h1><p>Você pode fechar esta janela.</p>",
            status_code=400,
        )
    try:
        await asyncio.to_thread(google_calendar.exchange_code, code, state)
    except Exception as exc:
        log.exception("Falha no callback do Google Calendar")
        return HTMLResponse(
            f"<h1>Falha ao conectar</h1><p>{exc}</p><p>Você pode fechar esta janela.</p>",
            status_code=500,
        )
    return HTMLResponse("<h1>Google Calendar conectado</h1><p>Volte ao JARVIS. Você pode fechar esta janela.</p>")


@router.delete("/api/integrations/google-calendar")
async def google_calendar_disconnect() -> dict:
    google_calendar.disconnect()
    return {"status": "ok"}


@router.get("/api/integrations/google-calendar/events")
async def google_calendar_events() -> dict:
    try:
        events = await asyncio.to_thread(google_calendar.upcoming_events)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        log.exception("Falha ao carregar eventos do Google Calendar")
        raise HTTPException(status_code=502, detail="Não foi possível carregar o Google Calendar.") from exc
    return {"events": events}


@router.get("/api/integrations/spotify/status")
async def spotify_status() -> dict:
    # V9.6.2: missing_scopes/needs_reconnect: a janela pede para conectar de novo quando falta permissão nova
    missing = await asyncio.to_thread(spotify.missing_scopes) if spotify.connected() else []
    out = {"configured": spotify.configured(), "connected": spotify.connected(),
           "missing_scopes": missing, "needs_reconnect": bool(missing)}
    # V9.6.2: estado claro da conexão (conectado / sem aparelho ativo / conecte de novo / sem resposta), com prazo:
    # a janela mostra a frase e volta a perguntar sozinha. O nome do aparelho só vai com a central liberada.
    from modules import access

    try:
        state = await asyncio.wait_for(asyncio.to_thread(spotify.connection_state), timeout=10)
    except asyncio.TimeoutError:
        log.warning("Spotify: conferir a conexão passou do prazo")
        state = {"state": "offline", "text": spotify.OFFLINE_MSG}
    except Exception:  # noqa: BLE001 - o status nunca derruba a janela
        log.exception("Falha ao conferir a conexão do Spotify")
        state = {"state": "offline", "text": spotify.OFFLINE_MSG}
    if access.is_restricted():
        state.pop("device", None)
        if state.get("state") == "connected":
            state["text"] = spotify.STATE_TEXT["connected"]
    out.update(state=state.get("state"), state_text=state.get("text", ""), device=state.get("device"),
               premium=state.get("premium"), needs_reconnect=bool(missing) or state.get("state") in ("reconnect", "scope"))
    return out


# ---------------------------------------------------------------- V9.6.2: janela do Spotify (playlist tocando)
_SPOTIFY_FAIL = "O Spotify não respondeu agora. Tente de novo em instantes."


async def _spotify_call(fn, *args, timeout: float = 25):
    """Roda uma chamada do Spotify numa thread, com prazo, e devolve (resultado, None) ou (None, JSONResponse).

    A resposta de erro leva `code` (scope | premium | no_device | not_connected | timeout | error) e uma frase
    calma em `detail`, que a janela mostra como está. O detalhe técnico vai para o log."""
    if not spotify.configured() or not spotify.connected():
        return None, JSONResponse(status_code=409, content={"code": "not_connected", "detail": "Conecte o Spotify primeiro."})
    try:
        return await asyncio.wait_for(asyncio.to_thread(fn, *args), timeout=timeout), None
    except asyncio.TimeoutError:
        log.warning("Spotify passou do prazo (%s s) em %s", timeout, getattr(fn, "__name__", fn))
        return None, JSONResponse(status_code=504, content={"code": "timeout", "detail": "O Spotify demorou demais para responder. Tente de novo."})
    except spotify.SpotifyError as exc:
        log.info("Spotify recusou (%s): %s", exc.code, exc)
        return None, JSONResponse(status_code=409, content={"code": exc.code, "detail": str(exc)})
    except ValueError as exc:
        return None, JSONResponse(status_code=400, content={"code": "invalid", "detail": str(exc)})
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else 0
        log.warning("Spotify respondeu %s em %s", status, getattr(fn, "__name__", fn))
        if status == 403:
            return None, JSONResponse(status_code=409, content={"code": "premium", "detail": spotify.PREMIUM_MSG})
        if status == 404:
            return None, JSONResponse(status_code=409, content={"code": "no_device", "detail": spotify.NO_DEVICE_MSG})
        return None, JSONResponse(status_code=502, content={"code": "error", "detail": _SPOTIFY_FAIL})
    except RuntimeError as exc:  # token expirado / sem conexão (a frase já é para a tela)
        log.warning("Spotify: %s", exc)
        return None, JSONResponse(status_code=409, content={"code": "not_connected", "detail": str(exc)})
    except Exception:  # noqa: BLE001 - sem internet etc.: frase calma, detalhe no log
        log.exception("Falha na janela do Spotify (%s)", getattr(fn, "__name__", fn))
        return None, JSONResponse(status_code=502, content={"code": "error", "detail": _SPOTIFY_FAIL})


@router.get("/api/integrations/spotify/player")
async def spotify_player():
    """Tocando agora + aleatório, repetir, volume e o contexto (playlist/álbum)."""
    data, err = await _spotify_call(spotify_lista.player, timeout=15)
    return err or data


@router.get("/api/integrations/spotify/current-list")
async def spotify_current_list():
    """A playlist (ou álbum) que está tocando, com as faixas e a faixa atual marcada."""
    data, err = await _spotify_call(spotify_lista.current_list, timeout=30)
    return err or data


@router.get("/api/integrations/spotify/context")
async def spotify_context(uri: str):
    """As faixas de uma playlist/álbum escolhido na janela (para ver antes de tocar)."""
    data, err = await _spotify_call(spotify_lista.context_tracks, uri, timeout=30)
    return err or data


@router.get("/api/integrations/spotify/queue")
async def spotify_queue():
    data, err = await _spotify_call(spotify_lista.queue, timeout=15)
    return err or {"queue": data}


@router.get("/api/integrations/spotify/playlists")
async def spotify_playlists():
    data, err = await _spotify_call(spotify_lista.playlists, timeout=15)
    return err or {"playlists": data}


class SpotifyPlayContextRequest(BaseModel):
    context_uri: str = ""
    track_uri: str | None = None
    position: int | None = None
    uris: list[str] | None = None  # sem contexto (fila avulsa): toca estas a partir de `position`


@router.post("/api/integrations/spotify/play-context")
async def spotify_play_context(req: SpotifyPlayContextRequest):
    """Toca uma faixa dentro da playlist/álbum (a lista continua dali), ou uma playlist do começo."""
    if req.context_uri:
        _, err = await _spotify_call(spotify_lista.play_in_context, req.context_uri, req.track_uri, req.position, timeout=35)
    else:
        _, err = await _spotify_call(spotify_lista.play_uris, req.uris or [], req.position or 0, timeout=35)
    return err or {"status": "ok"}


class SpotifyModeRequest(BaseModel):
    shuffle: bool | None = None
    repeat: str | None = None  # off | context | track
    position_ms: int | None = None  # pular para este ponto da faixa (barra de progresso)


@router.post("/api/integrations/spotify/mode")
async def spotify_mode(req: SpotifyModeRequest):
    """Aleatório, repetir e a barra de progresso clicável."""
    for fn, value in ((spotify_lista.set_shuffle, req.shuffle), (spotify_lista.set_repeat, req.repeat),
                      (spotify_lista.seek, req.position_ms)):
        if value is None:
            continue
        _, err = await _spotify_call(fn, value, timeout=12)
        if err:
            return err
    return {"status": "ok"}


_TRACK_CACHE: dict = {"at": 0.0, "data": None}


@router.get("/api/integrations/spotify/track")
async def spotify_track() -> dict:
    """Faixa atual em partes para o cartão "Tocando agora" (bloqueado: só com o cartão Spotify ligado).

    V4.2.2. Com a central bloqueada, a rota confere o cartão em Configurações > Bloqueio.
    """
    from modules import access, prefs

    if access.is_restricted() and "spotify" not in (prefs.get_all().get("lock_cards") or []):
        raise HTTPException(status_code=403, detail={"code": "locked", "message": "Cartão do Spotify desligado no bloqueio."})
    if not spotify.configured() or not spotify.connected():
        return {"state": "off"}
    now = time.monotonic()
    if _TRACK_CACHE["data"] is not None and now - _TRACK_CACHE["at"] < 5:
        return _TRACK_CACHE["data"]
    try:
        data = await asyncio.to_thread(spotify.now_playing)
    except Exception as exc:  # noqa: BLE001 - sem internet ou token expirado: o cartão some
        log.debug("Spotify sem faixa atual: %s", exc)
        data = {"state": "error"}
    _TRACK_CACHE.update(at=now, data=data)
    return data


@router.get("/api/integrations/spotify/now-playing")
async def spotify_now_playing() -> dict:
    try:
        return {"track": await asyncio.to_thread(spotify.current_track)}
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        log.exception("Falha ao consultar a faixa atual do Spotify")
        raise HTTPException(status_code=502, detail="Não foi possível consultar o Spotify.") from exc


class SpotifyPlayRequest(BaseModel):
    query: str
    playlist: bool = False


@router.post("/api/integrations/spotify/play")
async def spotify_play_search(req: SpotifyPlayRequest) -> dict:
    try:
        # V8.13.2: pode abrir o app do Spotify e esperar ele aparecer (até ~12 s); teto de 35 s
        response = await asyncio.wait_for(asyncio.to_thread(spotify.search_and_play, req.query, req.playlist), timeout=35)
        return {"response": response}
    except asyncio.TimeoutError as exc:
        raise HTTPException(status_code=504, detail="O Spotify demorou demais para responder. Tente de novo.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        log.exception("Falha ao buscar reprodução no Spotify")
        raise HTTPException(status_code=502, detail="Não foi possível buscar no Spotify.") from exc


def _spotify_page(title: str, text: str, ok: bool, status_code: int = 200) -> HTMLResponse:
    """V9.6.2: página da janelinha do Spotify. Antes era só um título solto, e a central não ficava sabendo que
    a conta tinha sido conectada: a janela do Spotify seguia pedindo "CONECTAR DE NOVO". Agora a página avisa a
    central (postMessage) e fecha sozinha quando deu certo."""
    color = "#1ed760" if ok else "#ffb454"
    notify = ("<script>try{window.opener&&window.opener.postMessage({type:'jarvis-spotify',connected:true},'*')}"
              "catch(e){};setTimeout(function(){window.close()},2500)</script>") if ok else ""
    body = (f"<!doctype html><html lang=\"pt-BR\"><meta charset=\"utf-8\"><title>JARVIS · Spotify</title>"
            f"<body style=\"margin:0;display:grid;place-items:center;height:100vh;background:#04101f;color:#e6f6ff;"
            f"font-family:system-ui,sans-serif;text-align:center\"><div><div style=\"font-size:44px;color:{color}\">"
            f"{'✓' if ok else '!'}</div><h1 style=\"font-size:22px;margin:8px 0\">{escape(title)}</h1>"
            f"<p style=\"opacity:.8\">{escape(text)}</p></div>{notify}</body></html>")
    return HTMLResponse(body, status_code=status_code)


@router.get("/api/integrations/spotify/authorize")
async def spotify_authorize(force: bool = False):
    # V9.6.2: já conectado e com todas as permissões: não manda o usuário para o login do Spotify à toa
    if not force and spotify.connected() and not await asyncio.to_thread(spotify.missing_scopes):
        return _spotify_page("O Spotify já está conectado", "Pode continuar no JARVIS. Esta janela fecha sozinha.",
                             ok=True)
    try:
        return RedirectResponse(spotify.authorization_url())
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/api/integrations/spotify/callback")
async def spotify_callback(code: str | None = None, state: str | None = None, error: str | None = None):
    if error:
        return _spotify_page("Spotify não conectado", f"{error}. Você pode fechar esta janela.", ok=False,
                             status_code=400)
    if not code or not state:
        return _spotify_page("Resposta do Spotify incompleta", "Tente conectar de novo pelo JARVIS.", ok=False,
                             status_code=400)
    try:
        await asyncio.to_thread(spotify.exchange_code, code, state)
        spotify_lista.clear_cache()  # V9.6.2: com a permissão nova, a lista volta a carregar na hora
    except Exception:  # noqa: BLE001 - o detalhe vai para o log; a página fica calma
        log.exception("Falha no callback do Spotify")
        return _spotify_page("Não consegui conectar o Spotify", "Tente de novo pelo JARVIS em instantes.", ok=False,
                             status_code=500)
    return _spotify_page("Spotify conectado", "Pode continuar no JARVIS. Esta janela fecha sozinha.", ok=True)


@router.delete("/api/integrations/spotify")
async def spotify_disconnect() -> dict:
    spotify.disconnect()
    return {"status": "ok"}
