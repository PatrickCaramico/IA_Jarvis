"""V9.6.2: janela do Spotify com a playlist que está tocando (lista, fila, playlists, tocar no contexto) e as
Skills de voz. O Spotify é sempre FALSO (monkeypatch em `spotify._request`): nenhum teste vai à internet."""
import asyncio
import json
from types import SimpleNamespace as NS

import pytest
import requests

from core.skills import executor, router
from modules import spotify, spotify_lista

PL = "spotify:playlist:pl1"
CURRENT = {"uri": "spotify:track:t2", "name": "Evidências", "duration_ms": 280000,
           "artists": [{"name": "Chitãozinho & Xororó"}],
           "album": {"name": "Ao Vivo", "images": [{"url": "big", "width": 640}, {"url": "mid", "width": 300}]}}


def _track(n, name, artist="Banda"):
    return {"uri": f"spotify:track:t{n}", "name": name, "duration_ms": 200000 + n, "artists": [{"name": artist}],
            "album": {"name": "Disco", "images": [{"url": f"cover{n}", "width": 64}]}}


class FakeSpotify:
    """Responde como a Web API do Spotify, guardando cada chamada."""

    def __init__(self):
        self.calls = []
        self.player = {"is_playing": True, "progress_ms": 1000, "shuffle_state": True, "repeat_state": "context",
                       "device": {"name": "PC", "volume_percent": 55}, "context": {"type": "playlist", "uri": PL},
                       "item": CURRENT}
        self.items_status = 200  # 404 = caminho novo "/items" ainda não existe: usa o "/tracks"
        self.play_status = 204
        self.playlist_tracks = [{"track": _track(1, "Romaria")}, {"track": CURRENT}, {"track": _track(3, "Pais e Filhos")},
                                {"track": None}]  # faixa local/removida vem vazia

    def request(self, method, path, **kw):
        self.calls.append((method, path, kw))
        params = kw.get("params") or {}
        if path == "/me/player" and method == "GET":
            return NS(status_code=200 if self.player else 204, json=lambda: self.player)
        if path == "/me/player/queue":
            return NS(status_code=200, json=lambda: {"currently_playing": CURRENT,
                                                     "queue": [_track(3, "Pais e Filhos"), _track(9, "Tempo Perdido")]})
        if path == "/me/playlists":
            return NS(status_code=200, json=lambda: {"items": [
                {"uri": PL, "name": "Sertanejo", "owner": {"display_name": "Patrick"}, "images": [{"url": "p", "width": 300}],
                 "tracks": {"total": 3}}, None]})
        if path == "/playlists/pl1":
            return NS(status_code=200, json=lambda: {"name": "Sertanejo", "owner": {"display_name": "Patrick"},
                                                     "images": [{"url": "pl-cover", "width": 300}]})
        if path == "/playlists/pl1/items":
            if self.items_status != 200:
                raise requests.HTTPError(response=NS(status_code=self.items_status))
            return NS(status_code=200, json=lambda: {"items": self.playlist_tracks, "total": 4, "next": None})
        if path == "/playlists/pl1/tracks":
            return NS(status_code=200, json=lambda: {"items": self.playlist_tracks, "total": 4, "next": None})
        if path.startswith("/playlists/editorial"):
            raise requests.HTTPError(response=NS(status_code=404))
        if path == "/albums/al1":
            return NS(status_code=200, json=lambda: {"name": "Dois", "artists": [{"name": "Legião"}],
                                                     "images": [{"url": "al-cover", "width": 300}]})
        if path == "/albums/al1/tracks":
            off = params.get("offset", 0)
            items = [{"uri": f"spotify:track:a{off + i}", "name": f"Faixa {off + i}", "duration_ms": 1000,
                      "artists": [{"name": "Legião"}]} for i in range(50)]
            return NS(status_code=200, json=lambda: {"items": items, "total": 120, "next": "mais" if off < 100 else None})
        if path == "/me/player/devices":
            return NS(status_code=200, json=lambda: {"devices": [{"id": "pc1", "type": "Computer", "is_active": True}]})
        if path == "/me/player/play":
            if self.play_status >= 400:
                raise requests.HTTPError(response=NS(status_code=self.play_status))
            return NS(status_code=204, json=lambda: {})
        if method in ("PUT", "POST"):
            if self.play_status >= 400:
                raise requests.HTTPError(response=NS(status_code=self.play_status))
            return NS(status_code=204, json=lambda: {})
        raise AssertionError(f"chamada inesperada: {method} {path}")

    def paths(self, method=None):
        return [p for m, p, _ in self.calls if method is None or m == method]


@pytest.fixture
def fake(monkeypatch):
    f = FakeSpotify()
    spotify_lista.clear_cache()
    monkeypatch.setattr(spotify, "_request", f.request)
    monkeypatch.setattr(spotify, "configured", lambda: True)
    monkeypatch.setattr(spotify, "connected", lambda: True)
    monkeypatch.setattr(spotify, "_launch_app", lambda: False)
    yield f
    spotify_lista.clear_cache()


# ---------------------------------------------------------------- módulo

def test_player_state_has_shuffle_repeat_volume_and_context(fake):
    p = spotify_lista.player()
    assert p["state"] == "playing" and p["shuffle"] is True and p["repeat"] == "context"
    assert p["volume"] == 55 and p["context"] == {"type": "playlist", "uri": PL}
    assert p["track"]["title"] == "Evidências" and p["track"]["image"] == "big"  # capa grande no modo expandido


def test_player_idle_when_nothing_plays(fake):
    fake.player = None
    assert spotify_lista.player()["state"] == "idle"
    data = spotify_lista.current_list()
    assert data["context"]["listable"] is False and data["context"]["message"] == spotify_lista.NOTHING_MSG


def test_current_list_marks_the_current_track(fake):
    data = spotify_lista.current_list()
    ctx = data["context"]
    assert ctx["name"] == "Sertanejo" and ctx["listable"] and ctx["total"] == 4
    assert [t["title"] for t in ctx["tracks"]] == ["Romaria", "Evidências", "Pais e Filhos"]  # a vazia saiu
    assert data["current_uri"] == "spotify:track:t2" and data["current_index"] == 1
    t = ctx["tracks"][0]
    assert t["artist"] == "Banda" and t["duration_ms"] == 200001 and t["image"] == "cover1"


def test_playlist_falls_back_to_old_tracks_path(fake):
    fake.items_status = 404
    ctx = spotify_lista.context_tracks(PL)
    assert ctx["listable"] and len(ctx["tracks"]) == 3
    assert "/playlists/pl1/tracks" in fake.paths()


def test_editorial_playlist_is_not_listable_but_does_not_fail(fake):
    ctx = spotify_lista.context_tracks("spotify:playlist:editorial")
    assert ctx["listable"] is False and ctx["message"] == spotify_lista.NOT_LISTABLE_MSG


def test_album_pages_until_the_limit_with_album_cover(fake, monkeypatch):
    monkeypatch.setattr(spotify_lista, "MAX_TRACKS", 100)
    ctx = spotify_lista.context_tracks("spotify:album:al1")
    assert ctx["type"] == "album" and ctx["owner"] == "Legião" and ctx["total"] == 120
    assert len(ctx["tracks"]) == 100 and ctx["tracks"][99]["index"] == 99
    assert all(t["image"] == "al-cover" and t["album"] == "Dois" for t in ctx["tracks"])


def test_context_is_cached(fake):
    spotify_lista.context_tracks(PL)
    spotify_lista.context_tracks(PL)
    assert fake.paths().count("/playlists/pl1") == 1


def test_cache_expires():
    clock = iter([0.0, 1.0, 100.0])
    calls = []
    for _ in range(3):
        spotify_lista._cached("x-test", 10, lambda: calls.append(1) or len(calls), clock=lambda: next(clock))
    assert len(calls) == 2
    spotify_lista.clear_cache()


def test_queue_and_playlists(fake):
    assert [t["title"] for t in spotify_lista.queue()] == ["Pais e Filhos", "Tempo Perdido"]
    pls = spotify_lista.playlists()
    assert pls == [{"uri": PL, "name": "Sertanejo", "owner": "Patrick", "image": "p", "total": 3}]


def test_missing_scope_becomes_reconnect(fake, monkeypatch):
    def forbidden(method, path, **kw):
        raise requests.HTTPError(response=NS(status_code=403))

    monkeypatch.setattr(spotify, "_request", forbidden)
    with pytest.raises(spotify.SpotifyError) as err:
        spotify_lista.playlists()
    assert err.value.code == "scope"


def test_missing_scopes_reads_the_token(monkeypatch, tmp_path):
    path = tmp_path / "spotify_token.json"
    monkeypatch.setattr(spotify, "_TOKEN_PATH", path)
    assert spotify.missing_scopes() == []  # sem token
    path.write_text(json.dumps({"access_token": "x", "scope": "user-read-playback-state user-modify-playback-state"}))
    missing = spotify.missing_scopes()
    assert "playlist-read-private" in missing and "user-read-playback-state" not in missing
    path.write_text(json.dumps({"access_token": "x", "scope": spotify._SCOPES}))
    assert spotify.missing_scopes() == []
    path.write_text(json.dumps({"access_token": "x"}))  # token antigo sem o campo: não dá para saber
    assert spotify.missing_scopes() == []
    assert "playlist-read-private" in spotify._SCOPES and "user-library-read" in spotify._SCOPES


def test_play_in_context_uses_offset(fake):
    spotify_lista.play_in_context(PL, "spotify:track:t3")
    method, path, kw = fake.calls[-1]
    assert (method, path) == ("PUT", "/me/player/play")
    assert kw["json"] == {"context_uri": PL, "offset": {"uri": "spotify:track:t3"}}
    spotify_lista.play_in_context("spotify:album:al1", position=4)
    assert fake.calls[-1][2]["json"] == {"context_uri": "spotify:album:al1", "offset": {"position": 4}}
    with pytest.raises(ValueError):
        spotify_lista.play_in_context("qualquer coisa")


def test_play_without_premium_says_so(fake):
    fake.play_status = 403
    with pytest.raises(spotify.SpotifyError) as err:
        spotify_lista.play_in_context(PL, "spotify:track:t3")
    assert err.value.code == "premium"
    with pytest.raises(spotify.SpotifyError) as err:
        spotify_lista.set_shuffle(False)
    assert err.value.code == "premium"


def test_modes_and_seek(fake):
    spotify_lista.set_shuffle(False)
    spotify_lista.set_repeat("track")
    spotify_lista.seek(-5)
    puts = [(p, kw["params"]) for m, p, kw in fake.calls if m == "PUT"]
    assert puts == [("/me/player/shuffle", {"state": "false"}), ("/me/player/repeat", {"state": "track"}),
                    ("/me/player/seek", {"position_ms": 0})]
    with pytest.raises(ValueError):
        spotify_lista.set_repeat("sempre")


def test_find_and_filter_tracks():
    tracks = [{"title": "Romaria", "artist": "Elis", "album": "A"}, {"title": "Evidências", "artist": "Chitãozinho"},
              {"title": "Evidências (Ao Vivo)", "artist": "Outro"}, {"title": "Tempo Perdido", "artist": "Legião Urbana"}]
    assert spotify_lista.find_track(tracks, "evidencias")["artist"] == "Chitãozinho"  # nome igual ganha
    assert spotify_lista.find_track(tracks, "tempo")["title"] == "Tempo Perdido"
    assert spotify_lista.find_track(tracks, "perdido legiao")["title"] == "Tempo Perdido"
    assert spotify_lista.find_track(tracks, "xyz") is None
    assert [t["title"] for t in spotify_lista.filter_tracks(tracks, "LEGIÃO")] == ["Tempo Perdido"]
    assert len(spotify_lista.filter_tracks(tracks, "  ")) == 4


def test_context_kind():
    assert spotify_lista.context_kind(PL) == ("playlist", "pl1")
    assert spotify_lista.context_kind("spotify:user:abc:collection") == ("collection", "")
    assert spotify_lista.context_kind("spotify:album:x") == ("album", "x")
    assert spotify_lista.context_kind("") == ("", "")


# ---------------------------------------------------------------- rotas

@pytest.fixture
def client(fake, isolated_data):
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    import main
    from modules import access

    access.reset_for_tests(access.UNLOCKED)
    yield TestClient(main.app)
    access.reset_for_tests(access.LOCKED)


def test_routes_list_queue_playlists(client, fake):
    data = client.get("/api/integrations/spotify/current-list").json()
    assert data["context"]["name"] == "Sertanejo" and data["current_index"] == 1
    assert len(client.get("/api/integrations/spotify/queue").json()["queue"]) == 2
    assert client.get("/api/integrations/spotify/playlists").json()["playlists"][0]["name"] == "Sertanejo"
    assert client.get("/api/integrations/spotify/player").json()["shuffle"] is True
    assert client.get("/api/integrations/spotify/context", params={"uri": PL}).json()["total"] == 4


def test_route_play_context_and_mode(client, fake):
    r = client.post("/api/integrations/spotify/play-context", json={"context_uri": PL, "track_uri": "spotify:track:t1"})
    assert r.status_code == 200 and fake.calls[-1][2]["json"]["offset"] == {"uri": "spotify:track:t1"}
    r = client.post("/api/integrations/spotify/play-context", json={"uris": ["spotify:track:t3", "spotify:track:t9"], "position": 1})
    assert r.status_code == 200 and fake.calls[-1][2]["json"] == {"uris": ["spotify:track:t3", "spotify:track:t9"], "offset": {"position": 1}}
    r = client.post("/api/integrations/spotify/mode", json={"shuffle": True, "repeat": "off", "position_ms": 5000})
    assert r.status_code == 200
    assert [p for m, p, _ in fake.calls[-3:]] == ["/me/player/shuffle", "/me/player/repeat", "/me/player/seek"]


def test_route_errors_have_code_and_calm_message(client, fake, monkeypatch):
    fake.play_status = 403
    r = client.post("/api/integrations/spotify/play-context", json={"context_uri": PL, "position": 0})
    assert r.status_code == 409 and r.json() == {"code": "premium", "detail": spotify.PREMIUM_MSG}
    fake.play_status = 204
    monkeypatch.setattr(spotify, "devices", lambda: [])
    r = client.post("/api/integrations/spotify/play-context", json={"context_uri": PL, "position": 0})
    assert r.json()["code"] == "no_device"
    r = client.post("/api/integrations/spotify/mode", json={"repeat": "sempre"})
    assert r.status_code == 400

    def offline(method, path, **kw):
        raise requests.ConnectionError("sem internet")

    monkeypatch.setattr(spotify, "_request", offline)
    spotify_lista.clear_cache()
    r = client.get("/api/integrations/spotify/playlists")
    assert r.status_code == 502 and r.json()["code"] == "error" and "sem internet" not in r.text


def test_route_not_connected(client, monkeypatch):
    monkeypatch.setattr(spotify, "connected", lambda: False)
    r = client.get("/api/integrations/spotify/current-list")
    assert r.status_code == 409 and r.json()["code"] == "not_connected"


def test_status_reports_reconnect(client, monkeypatch):
    monkeypatch.setattr(spotify, "missing_scopes", lambda: ["playlist-read-private"])
    data = client.get("/api/integrations/spotify/status").json()
    assert data["needs_reconnect"] is True and data["missing_scopes"] == ["playlist-read-private"]


def test_new_routes_need_the_central_unlocked(client):
    from modules import access, lock_pin

    lock_pin.set_pin("4821")
    access.lock("test")
    assert client.get("/api/integrations/spotify/current-list").status_code in (401, 403)
    assert client.get("/api/integrations/spotify/playlists").status_code in (401, 403)


# ---------------------------------------------------------------- Skills de voz

def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def voice(real_skills, fake, monkeypatch):
    from core import runtime

    sent = []

    async def fake_broadcast(e):
        sent.append(e)

    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    return sent


@pytest.mark.parametrize("phrase, name, args", [
    ("jarvis mostra a playlist", "mostrar_playlist", {}),
    ("mostra a playlist que esta tocando", "mostrar_playlist", {}),
    ("mostra minhas playlists", "mostrar_playlist", {}),
    ("toca a proxima da lista", "proxima_da_lista", {}),
    ("proxima da playlist", "proxima_da_lista", {}),
    ("toca a musica evidencias dessa playlist", "tocar_da_playlist", {"musica": "evidencias"}),
    ("toca tempo perdido da lista", "tocar_da_playlist", {"musica": "tempo perdido"}),
])
def test_phrases_reach_the_skill(real_skills, phrase, name, args):
    from core.skills import registry

    match = registry.match(phrase, phrase)
    assert match is not None, phrase
    sk, found = match
    assert sk.name == name and found == args


@pytest.mark.parametrize("phrase", ["toca a playlist rock no spotify", "proxima musica", "abre o spotify",
                                    "toca evidencias no spotify", "mostra a agenda"])
def test_legacy_phrases_are_not_captured(real_skills, phrase):
    from core.skills import registry

    match = registry.match(phrase, phrase)
    assert match is None or match[0].module != "skills.spotify_playlist", phrase


def test_show_playlist_opens_the_window_expanded(voice, fake):
    result = run(router.try_fast_path("Jarvis, mostra a playlist"))
    assert "Sertanejo" in result.speech and "4 faixas" in result.speech and "Evidências" in result.speech
    assert {"type": "open_panel", "panel": "spotify", "view": "expanded", "client_id": None} in voice
    assert "*" not in result.speech


def test_show_playlist_asks_to_reconnect_without_scope(voice, fake, monkeypatch):
    def forbidden(method, path, **kw):
        raise requests.HTTPError(response=NS(status_code=403))

    monkeypatch.setattr(spotify, "_request", forbidden)
    result = run(router.try_fast_path("mostra a playlist"))
    assert "conecte o Spotify de novo" in result.speech
    assert any(e.get("panel") == "spotify" for e in voice)


def test_show_playlist_not_connected(voice, monkeypatch):
    monkeypatch.setattr(spotify, "connected", lambda: False)
    result = run(router.try_fast_path("mostra a playlist"))
    assert "não está conectado" in result.speech and voice


def test_next_in_list_says_the_track(voice, fake):
    result = run(router.try_fast_path("toca a próxima da lista"))
    assert "Pais e Filhos" in result.speech
    assert ("POST", "/me/player/next") in [(m, p) for m, p, _ in fake.calls]


def test_play_track_from_playlist(voice, fake):
    result = run(router.try_fast_path("toca a música Romaria dessa playlist"))
    assert "Romaria" in result.speech
    body = [kw for m, p, kw in fake.calls if p == "/me/player/play"][-1]["json"]
    assert body == {"context_uri": PL, "offset": {"uri": "spotify:track:t1"}}


def test_play_track_not_found_and_premium(voice, fake):
    assert "Não achei" in run(executor.execute("tocar_da_playlist", {"musica": "macarena"})).speech
    fake.play_status = 403
    assert "Premium" in run(executor.execute("tocar_da_playlist", {"musica": "romaria"})).speech


def test_play_track_without_listable_context(voice, fake):
    fake.player["context"] = {"type": "artist", "uri": "spotify:artist:x"}
    speech = run(executor.execute("tocar_da_playlist", {"musica": "romaria"})).speech
    assert "não há uma playlist" in speech
