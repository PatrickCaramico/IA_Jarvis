"""V8.4.0 (ideia 10): modo leve, voz pela Groq, brincadeiras do avatar e piscar liga/desliga."""
import pytest
from fastapi.testclient import TestClient

from modules import access, desk


@pytest.fixture
def client():
    import main

    access.reset_for_tests(access.UNLOCKED)
    return TestClient(main.app)


def test_desk_config_new_options():
    cfg = desk.config()
    assert cfg["desempenho"] == {"leve": "auto"}
    assert cfg["avatar"]["piscar"] is True and cfg["avatar"]["brincadeiras"] is True
    cfg = desk.update_config({"desempenho": {"leve": "sim"}, "avatar": {"piscar": False, "brincadeiras": False}})
    assert cfg["desempenho"]["leve"] == "sim" and cfg["avatar"]["piscar"] is False and cfg["avatar"]["brincadeiras"] is False
    cfg = desk.update_config({"desempenho": {"leve": "turbo"}, "avatar": {"piscar": "sim"}})  # inválidos: ignorados
    assert cfg["desempenho"]["leve"] == "sim" and cfg["avatar"]["piscar"] is False


def test_island_route_carries_lite_mode(client):
    desk.update_config({"desempenho": {"leve": "nao"}})
    assert client.get("/api/desk/island").json()["desempenho"] == {"leve": "nao"}


def test_no_route_sends_audio_out(client):
    """V9.6.3: o 🎙 do PC transcreve no próprio PC; a rota que mandava o áudio para a Groq saiu."""
    assert client.post("/api/voice/transcribe", content=b"x" * 2000).status_code in (401, 403, 404, 405)
