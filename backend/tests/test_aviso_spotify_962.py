"""V9.6.2: a janelinha do Spotify mostra que já está conectado (e não manda de novo para o login), e a página de
conclusão avisa a central e fecha sozinha. Antes, conectar não dava retorno na central."""
from fastapi.testclient import TestClient

from modules import access, spotify


def _client(monkeypatch):
    import main

    access.reset_for_tests(access.UNLOCKED)
    monkeypatch.setattr(spotify, "authorization_url", lambda: "https://accounts.spotify.com/authorize?x=1")
    return TestClient(main.app)


def test_ja_conectado_nao_pede_login_de_novo(monkeypatch, isolated_data):
    c = _client(monkeypatch)
    monkeypatch.setattr(spotify, "connected", lambda: True)
    monkeypatch.setattr(spotify, "missing_scopes", lambda: [])
    r = c.get("/api/integrations/spotify/authorize", follow_redirects=False)
    assert r.status_code == 200 and "já está conectado" in r.text
    assert "jarvis-spotify" in r.text and "window.close" in r.text  # avisa a central e fecha


def test_faltando_permissao_vai_para_o_login(monkeypatch, isolated_data):
    c = _client(monkeypatch)
    monkeypatch.setattr(spotify, "connected", lambda: True)
    monkeypatch.setattr(spotify, "missing_scopes", lambda: ["playlist-read-private"])
    r = c.get("/api/integrations/spotify/authorize", follow_redirects=False)
    assert r.status_code in (302, 307) and "accounts.spotify.com" in r.headers["location"]


def test_sem_conexao_ou_forcado_vai_para_o_login(monkeypatch, isolated_data):
    c = _client(monkeypatch)
    monkeypatch.setattr(spotify, "connected", lambda: False)
    assert c.get("/api/integrations/spotify/authorize", follow_redirects=False).status_code in (302, 307)
    monkeypatch.setattr(spotify, "connected", lambda: True)
    monkeypatch.setattr(spotify, "missing_scopes", lambda: [])
    r = c.get("/api/integrations/spotify/authorize?force=1", follow_redirects=False)
    assert r.status_code in (302, 307)


def test_conclusao_avisa_a_central(monkeypatch, isolated_data):
    c = _client(monkeypatch)
    monkeypatch.setattr(spotify, "exchange_code", lambda code, state: None)
    r = c.get("/api/integrations/spotify/callback?code=abc&state=xyz")
    assert r.status_code == 200 and "Spotify conectado" in r.text and "jarvis-spotify" in r.text


def test_erro_do_spotify_e_escapado_e_calmo(monkeypatch, isolated_data):
    c = _client(monkeypatch)
    r = c.get("/api/integrations/spotify/callback?error=<script>alert(1)</script>")
    assert r.status_code == 400 and "<script>alert(1)</script>" not in r.text
    assert "jarvis-spotify" not in r.text  # não diz que conectou

    def boom(code, state):
        raise RuntimeError("detalhe técnico interno")

    monkeypatch.setattr(spotify, "exchange_code", boom)
    r = c.get("/api/integrations/spotify/callback?code=abc&state=xyz")
    assert r.status_code == 500 and "detalhe técnico interno" not in r.text  # o detalhe fica no log
