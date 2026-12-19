"""V9.6.2: conexão robusta com o Spotify (pedido "melhorar a conexão com o Spotify").

O log do PC mostrou: queda de SSL passageira derrubando a música da manhã (04/12), "pausar" sem aparelho ativo
dando 404 (12/11) e o token renovado só no último minuto. Aqui o Spotify é SEMPRE falso (`spotify._http` e
`requests.post` trocados): nenhum teste vai à internet."""
import time

import pytest
import requests
from fastapi.testclient import TestClient

from config import settings
from core import safe_io
from modules import access, spotify


class Resp:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code = status
        self._body = body if body is not None else {}
        self.headers = headers or {}

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code}", response=self)


class FakeHttp:
    """Responde na ordem da fila; cada item é uma Resp ou uma exceção."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, method, url, **kwargs):
        self.calls.append((method, url.replace(spotify._API_URL, ""), kwargs))
        item = self.answers.pop(0) if self.answers else Resp(204)
        if isinstance(item, Exception):
            raise item
        return item


def _token(seconds_left=3000, **extra):
    data = {"access_token": "A1", "refresh_token": "R1", "expires_in": 3600,
            "created_at": time.time() - 3600 + seconds_left,
            "scope": spotify._SCOPES, **extra}
    safe_io.write_json(spotify._TOKEN_PATH, data, indent=None)
    return data


@pytest.fixture
def sp(monkeypatch, isolated_data):
    monkeypatch.setattr(settings, "SPOTIFY_CLIENT_ID", "id", raising=False)
    monkeypatch.setattr(settings, "SPOTIFY_CLIENT_SECRET", "segredo", raising=False)
    slept = []
    monkeypatch.setattr(spotify, "_sleep", slept.append)
    monkeypatch.setattr(spotify, "_launch_app", lambda: False)
    spotify._health.update(auth_lost=False, premium=None, last_error="", last_ok=0.0)
    spotify.forget_state()
    _token()
    yield slept
    spotify._health.update(auth_lost=False, premium=None, last_error="", last_ok=0.0)
    spotify.forget_state()


def _refresh_ok(monkeypatch, posts, token="A2"):
    def post(url, data=None, auth=None, timeout=None):
        posts.append(data)
        return Resp(200, {"access_token": token, "expires_in": 3600})
    monkeypatch.setattr(spotify.requests, "post", post)


# ---------------------------------------------------------------- falha passageira: tenta de novo

def test_queda_de_ssl_tenta_de_novo_e_funciona(monkeypatch, sp):
    ssl = requests.exceptions.SSLError("UNEXPECTED_EOF_WHILE_READING")
    fake = FakeHttp(ssl, Resp(200, {"devices": [{"id": "pc", "type": "Computer"}]}))
    monkeypatch.setattr(spotify, "_http", fake)
    assert spotify.devices() == [{"id": "pc", "type": "Computer"}]
    assert len(fake.calls) == 2 and sp == [0.5]  # uma espera curta entre as tentativas


def test_rede_fora_desiste_depois_das_tentativas(monkeypatch, sp):
    err = requests.ConnectionError("sem rede")
    monkeypatch.setattr(spotify, "_http", FakeHttp(err, err, err, err))
    with pytest.raises(requests.ConnectionError):
        spotify.devices()
    assert spotify._health["last_error"] == "offline"


def test_proxima_faixa_nao_repete_se_o_pedido_ja_saiu(monkeypatch, sp):
    """ReadTimeout num POST (próxima): o Spotify pode ter pulado; repetir pularia duas músicas."""
    fake = FakeHttp(requests.ReadTimeout("lento"))
    monkeypatch.setattr(spotify, "_http", fake)
    with pytest.raises(requests.ReadTimeout):
        spotify.next_track()
    assert len(fake.calls) == 1


def test_429_espera_o_que_o_spotify_pede(monkeypatch, sp):
    fake = FakeHttp(Resp(429, headers={"Retry-After": "1"}), Resp(200, {"devices": []}))
    monkeypatch.setattr(spotify, "_http", fake)
    assert spotify.devices() == []
    assert sp == [1.0]


def test_429_com_espera_longa_nao_trava_o_pedido(monkeypatch, sp):
    monkeypatch.setattr(spotify, "_http", FakeHttp(Resp(429, headers={"Retry-After": "40"})))
    with pytest.raises(requests.HTTPError):
        spotify.devices()
    assert sp == []


def test_erro_5xx_tenta_de_novo_no_get(monkeypatch, sp):
    fake = FakeHttp(Resp(503), Resp(200, {"devices": []}))
    monkeypatch.setattr(spotify, "_http", fake)
    assert spotify.devices() == []
    assert len(fake.calls) == 2


# ---------------------------------------------------------------- token: renova antes e sozinho

def test_token_e_renovado_com_folga_antes_de_expirar(monkeypatch, sp):
    _token(seconds_left=200)  # menos que os 5 min de folga
    posts = []
    _refresh_ok(monkeypatch, posts)
    assert spotify.keep_alive() == "renewed"
    assert posts and posts[0]["grant_type"] == "refresh_token"
    saved = spotify._load_token()
    assert saved["access_token"] == "A2" and saved["refresh_token"] == "R1"  # o refresh antigo continua
    assert spotify.keep_alive() == "fresh"  # agora tem quase 1 h: nada a fazer
    assert len(posts) == 1


def test_401_renova_uma_vez_e_repete(monkeypatch, sp):
    posts = []
    _refresh_ok(monkeypatch, posts)
    fake = FakeHttp(Resp(401), Resp(200, {"devices": []}))
    monkeypatch.setattr(spotify, "_http", fake)
    assert spotify.devices() == []
    assert len(posts) == 1
    assert fake.calls[1][2]["headers"]["Authorization"] == "Bearer A2"


def test_401_de_novo_pede_para_conectar_de_novo(monkeypatch, sp):
    _refresh_ok(monkeypatch, [])
    monkeypatch.setattr(spotify, "_http", FakeHttp(Resp(401), Resp(401)))
    with pytest.raises(spotify.SpotifyError) as exc:
        spotify.devices()
    assert exc.value.code == "reconnect"


def test_renovacao_recusada_vira_conecte_de_novo_e_fica_guardado(monkeypatch, sp):
    _token(seconds_left=10)
    monkeypatch.setattr(spotify.requests, "post", lambda *a, **k: Resp(400, {"error": "invalid_grant"}))
    with pytest.raises(spotify.SpotifyError) as exc:
        spotify.devices()
    assert exc.value.code == "reconnect"
    assert spotify._load_token()["revoked"] is True
    spotify._health["auth_lost"] = False  # mesmo depois de religar o JARVIS, o arquivo lembra
    assert spotify.auth_lost()
    assert spotify.connection_state()["state"] == "reconnect"
    assert spotify.keep_alive() == "lost"


def test_renovacao_com_rede_soluçando_tenta_de_novo(monkeypatch, sp):
    _token(seconds_left=10)
    answers = [requests.ConnectionError("ssl"), Resp(200, {"access_token": "A3", "expires_in": 3600})]

    def post(*a, **k):
        item = answers.pop(0)
        if isinstance(item, Exception):
            raise item
        return item
    monkeypatch.setattr(spotify.requests, "post", post)
    assert spotify.refresh_token() == "A3"


def test_renovacao_sem_rede_mantem_o_token_e_tenta_depois(monkeypatch, sp):
    _token(seconds_left=200)

    def post(*a, **k):
        raise requests.ConnectionError("sem rede")
    monkeypatch.setattr(spotify.requests, "post", post)
    assert spotify.keep_alive() == "offline"
    assert spotify._load_token()["access_token"] == "A1" and not spotify.auth_lost()


def test_conectar_de_novo_limpa_o_aviso(monkeypatch, sp):
    _token(revoked=True)
    spotify._states.add("st")
    monkeypatch.setattr(spotify.requests, "post", lambda *a, **k: Resp(200, {"access_token": "N", "refresh_token": "R9", "expires_in": 3600}))
    spotify.exchange_code("codigo", "st")
    assert not spotify.auth_lost()
    assert spotify._load_token()["access_token"] == "N"


# ---------------------------------------------------------------- aparelho: escolhe sozinho (regra do Premium)

def test_pausar_sem_aparelho_ativo_manda_para_um_aparelho_aberto(monkeypatch, sp):
    fake = FakeHttp(Resp(404), Resp(200, {"devices": [{"id": "cel", "type": "Smartphone"}, {"id": "pc", "type": "Computer"}]}), Resp(204))
    monkeypatch.setattr(spotify, "_http", fake)
    spotify.pause()
    assert fake.calls[-1][1] == "/me/player/pause" and fake.calls[-1][2]["params"] == {"device_id": "pc"}


def test_pausar_sem_nenhum_aparelho_fica_quieto(monkeypatch, sp):
    monkeypatch.setattr(spotify, "_http", FakeHttp(Resp(404), Resp(200, {"devices": []})))
    spotify.pause()  # nada tocando em lugar nenhum: não é erro


def test_proxima_sem_nenhum_aparelho_pede_para_abrir_o_spotify(monkeypatch, sp):
    monkeypatch.setattr(spotify, "_http", FakeHttp(Resp(404), Resp(200, {"devices": []})))
    with pytest.raises(spotify.SpotifyError) as exc:
        spotify.next_track()
    assert exc.value.code == "no_device"


def test_tocar_quando_o_aparelho_some_escolhe_outro(monkeypatch, sp):
    devs = Resp(200, {"devices": [{"id": "pc", "type": "Computer"}, {"id": "cel", "type": "Smartphone"}]})
    fake = FakeHttp(devs, Resp(404), Resp(200, {"devices": [{"id": "cel", "type": "Smartphone"}]}), Resp(204))
    monkeypatch.setattr(spotify, "_http", fake)
    spotify.play()
    assert fake.calls[-1][2]["params"] == {"device_id": "cel"}
    assert spotify._health["premium"] is True


def test_sem_premium_nao_abre_o_app_a_toa(monkeypatch, sp):
    premium = Resp(403, {"error": {"status": 403, "reason": "PREMIUM_REQUIRED"}})
    fake = FakeHttp(Resp(200, {"devices": [{"id": "pc", "type": "Computer"}]}), premium)
    monkeypatch.setattr(spotify, "_http", fake)
    with pytest.raises(spotify.SpotifyError) as exc:
        spotify.play()
    assert exc.value.code == "premium" and spotify._health["premium"] is False
    opened = []
    monkeypatch.setattr(spotify, "_launch_app", lambda: opened.append(1) or True)
    monkeypatch.setattr(spotify, "_http", FakeHttp(Resp(200, {"devices": []})))
    with pytest.raises(spotify.SpotifyError):
        spotify.play()
    assert opened == []  # conta sem Premium: o JARVIS não pode escolher a música, então não abre o Spotify


# ---------------------------------------------------------------- estado claro para a janela

@pytest.mark.parametrize("devices,state,text", [
    ([], "no_device", "abra o Spotify"),
    ([{"id": "pc", "name": "PC-SALA", "type": "Computer", "is_active": False}], "connected", "pronto no PC-SALA"),
    ([{"id": "cel", "name": "Celular", "type": "Smartphone", "is_active": True}], "connected", "tocando em Celular"),
])
def test_estado_da_conexao(monkeypatch, sp, devices, state, text):
    monkeypatch.setattr(spotify, "_http", FakeHttp(Resp(200, {"devices": devices})))
    st = spotify.connection_state()
    assert st["state"] == state and text in st["text"]


def test_estado_sem_resposta_e_cache(monkeypatch, sp):
    fake = FakeHttp(requests.ConnectionError("x"), requests.ConnectionError("x"), requests.ConnectionError("x"))
    monkeypatch.setattr(spotify, "_http", fake)
    assert spotify.connection_state(now=100.0)["state"] == "offline"
    assert spotify.connection_state(now=105.0)["state"] == "offline"  # dentro de 15 s não pergunta de novo
    assert len(fake.calls) == 3


def test_estado_sem_conta(monkeypatch, sp):
    spotify.disconnect()
    assert spotify.connection_state()["state"] == "not_connected"
    monkeypatch.setattr(settings, "SPOTIFY_CLIENT_ID", "", raising=False)
    assert spotify.connection_state()["state"] == "not_configured"


def test_rota_status_mostra_o_estado_e_esconde_o_aparelho_no_bloqueio(monkeypatch, sp):
    import main

    monkeypatch.setattr(spotify, "_http", FakeHttp(*[Resp(200, {"devices": [{"id": "pc", "name": "PC-SALA", "type": "Computer"}]})] * 3))
    access.reset_for_tests(access.UNLOCKED)
    c = TestClient(main.app)
    body = c.get("/api/integrations/spotify/status").json()
    assert body["state"] == "connected" and body["device"]["name"] == "PC-SALA" and "PC-SALA" in body["state_text"]
    spotify.forget_state()
    monkeypatch.setattr(access, "is_restricted", lambda: True)
    body = c.get("/api/integrations/spotify/status").json()
    assert body["state"] == "connected" and body["device"] is None and "PC-SALA" not in body["state_text"]


def test_rota_status_pede_conectar_de_novo(monkeypatch, sp):
    import main

    _token(revoked=True)
    access.reset_for_tests(access.UNLOCKED)
    body = TestClient(main.app).get("/api/integrations/spotify/status").json()
    assert body["state"] == "reconnect" and body["needs_reconnect"] is True


# ---------------------------------------------------------------- serviço de fundo

def test_servico_avisa_uma_vez_quando_a_conexao_cai(monkeypatch, sp):
    import asyncio

    from modules import event_log
    from skills import spotify_conexao

    avisos = []
    monkeypatch.setattr(event_log, "add", lambda kind, msg, detail="": avisos.append((kind, msg)))
    monkeypatch.setattr(spotify, "keep_alive", lambda: "lost")
    spotify_conexao._warned["lost"] = False
    assert asyncio.run(spotify_conexao.check_once()) == "lost"
    assert asyncio.run(spotify_conexao.check_once()) == "lost"
    assert len(avisos) == 1 and avisos[0][0] == "error"
    monkeypatch.setattr(spotify, "keep_alive", lambda: "renewed")
    asyncio.run(spotify_conexao.check_once())
    assert spotify_conexao._warned["lost"] is False


def test_abrir_o_spotify_ja_aberto_nao_e_falha_e_tem_prazo(monkeypatch, pretend_windows):
    """03/12: o Windows não deixou trazer a janela para a frente e o JARVIS disse que não conseguiu abrir."""
    from modules import tools

    chamadas = []
    pretend_windows(tools)  # V9.6.3: antes trocava o os.name do Python inteiro (quebrava o Linux do CI)
    monkeypatch.setattr(tools.subprocess, "run", lambda args, **kw: chamadas.append((args, kw)))
    tools._open_spotify_desktop()
    args, kw = chamadas[0]
    assert kw.get("timeout") and "exit 1" not in args[-1]
