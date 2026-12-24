"""V9.6.3 (revisão da tela de bloqueio): o que o PC responde bloqueado não diz nada do dono. Confere o conteúdo das
respostas e das mensagens ao vivo, não só se a rota é permitida."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

import main
from core import safe_io, session, speech, turns
from modules import access, face, health_check, lock_pin, prefs, profiles, sentinel, spotify, tools

FOTO = "data:image/jpeg;base64,AAAA"


@pytest.fixture
def client(isolated_data, monkeypatch):
    async def nada(*_a, **_k):
        return 1

    monkeypatch.setattr(main.manager, "send_local", nada)
    monkeypatch.setattr(main.manager, "broadcast", nada)
    monkeypatch.setattr(face, "has_profile", lambda: True)
    monkeypatch.setattr(tools, "_timers", {})
    access.reset_for_tests(access.LOCKED)
    yield TestClient(main.app)
    access.reset_for_tests(access.LOCKED)


CLIMA = {"place": "Guarulhos, São Paulo", "data": {
    "latitude": -23.46, "longitude": -46.53,
    "current": {"temperature_2m": 21.4, "apparent_temperature": 22, "weather_code": 2, "relative_humidity_2m": 60},
    "daily": {"time": ["2026-12-24", "2026-12-25"], "temperature_2m_max": [27, 28], "temperature_2m_min": [18, 19], "weather_code": [2, 3],
              "precipitation_probability_max": [10, 20], "sunrise": ["2026-12-24T05:20", ""], "sunset": ["2026-12-24T18:50", ""]}}}


# ------------------------------------------------------------------ rotas (item 4)
def test_timers_bloqueados_vem_sem_o_rotulo(client, monkeypatch):
    monkeypatch.setattr(tools, "get_active_timers_list", lambda: [
        {"id": 1, "seconds_left": 60, "total_seconds": 300, "label": "remédio da pressão", "paused": False, "perfil": "dono"}])
    r = client.get("/api/timers")
    assert r.json() == {"timers": [{"id": 1, "seconds_left": 60, "total_seconds": 300, "paused": False, "label": ""}]}
    access.reset_for_tests(access.UNLOCKED)
    assert client.get("/api/timers").json()["timers"][0]["label"] == "remédio da pressão"


def test_clima_bloqueado_nao_diz_a_cidade_nem_onde_fica(client, monkeypatch):
    pedidas = []
    monkeypatch.setattr(tools, "_fetch_weather", lambda c: pedidas.append(c) or CLIMA)
    r = client.get("/api/weather?city=Recife")
    assert r.json() == {"temperature": 21, "code": 2, "description": r.json()["description"]}
    assert "Recife" not in pedidas  # bloqueada, ninguém consulta cidade pela tela
    access.reset_for_tests(access.UNLOCKED)
    assert client.get("/api/weather").json()["place"] == CLIMA["place"]


def test_clima_bloqueado_com_erro_nao_diz_a_cidade(client, monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "WEATHER_CITY", "Guarulhos")
    monkeypatch.setattr(tools, "_fetch_weather", lambda _c: None)
    r = client.get("/api/weather")
    assert r.status_code == 502 and "Guarulhos" not in r.text


@pytest.mark.parametrize("metodo,rota", [("GET", "/api/fan/match"), ("GET", "/api/fan/logo/ours"), ("GET", "/api/audio"),
                                         ("POST", "/api/audio"), ("POST", "/api/audio/test")])
def test_time_e_aparelhos_de_som_ficam_fechados(client, metodo, rota):
    r = client.request(metodo, rota, json={} if metodo == "POST" else None)
    assert r.status_code == 403 and set(r.json()) == {"detail", "code"}


def test_preferencias_bloqueadas_nao_dizem_o_time_nem_os_aparelhos(client):
    prefs.update({"fan_mode_enabled": True, "fan_team": "corinthians", "audio_output_device": "Caixa da Ana", "voice_input_device": "Fone da Ana"})
    r = client.get("/api/prefs")
    assert r.status_code == 200 and r.json()["fan_mode_enabled"] is True
    assert not {"fan_team", "fan_team_info", "audio_output_device", "voice_input_device"} & set(r.json())
    assert "corinthians" not in r.text.lower() and "Ana" not in r.text
    access.reset_for_tests(access.UNLOCKED)
    assert client.get("/api/prefs").json()["voice_input_device"] == "Fone da Ana"


def test_o_aviso_ao_vivo_bloqueado_nao_diz_o_time(client):
    evento = {"type": "prefs_updated", "fan_mode_enabled": True, "fan_team": "corinthians", "notice": "Hoje tem Corinthians"}
    access.reset_for_tests(access.LOCKED)
    assert prefs.evento_publico(evento) == {"type": "prefs_updated", "fan_mode_enabled": True}
    assert prefs.evento_publico({"type": "alarm"}) == {"type": "alarm"}
    access.reset_for_tests(access.UNLOCKED)
    assert prefs.evento_publico(evento) == evento


def test_o_ouvido_deste_pc_continua_sabendo_o_microfone(client, monkeypatch):
    from core import runtime

    prefs.update({"voice_input_device": "Fone da Ana"})
    monkeypatch.setattr(runtime, "is_local_conn", lambda *_a: True)
    assert client.post("/api/voice/mic/ouvido", json={"estado": "fechado"}).json()["aparelho"] == "Fone da Ana"
    monkeypatch.setattr(runtime, "is_local_conn", lambda *_a: False)
    r = client.post("/api/voice/mic/ouvido", json={"estado": "fechado"})
    assert r.status_code == 403 and "Ana" not in r.text


def test_a_musica_bloqueada_nao_sai_nem_com_o_cartao_antigo(client, monkeypatch):
    prefs.update({"lock_cards": ["clock", "weather", "spotify"]})
    monkeypatch.setattr(spotify, "configured", lambda: True)
    monkeypatch.setattr(spotify, "connected", lambda: True)
    monkeypatch.setattr(spotify, "now_playing", lambda: {"state": "playing", "title": "Musica Privada", "artist": "Artista Privado"})
    monkeypatch.setattr("routes.integrations._TRACK_CACHE", {"at": 0.0, "data": None})
    r = client.get("/api/integrations/spotify/track")
    assert r.status_code == 403 and "Privad" not in r.text
    access.reset_for_tests(access.GUEST)  # a visita, que o dono liberou, controla a música e vê o nome
    assert client.get("/api/integrations/spotify/track").json()["title"] == "Musica Privada"


# ------------------------------------------------------------------ ⚙ Mais (item 3)
def test_diagnostico_bloqueado_so_da_a_situacao(client, monkeypatch):
    async def run():
        return {"version": "x", "took_ms": 1, "at": "hoje", "items": [
            {"id": "errors", "label": "Erros", "status": "fail", "detail": "Último: falha no lembrete Consulta da Ana", "fix": "abra o C:/x", "ms": None},
            {"id": "data", "label": "Dados", "status": "fail", "detail": "humor.json", "fix": "", "ms": None, "arquivos": ["humor.json"]},
            {"id": "security", "label": "Segurança", "status": "ok", "detail": "Celular da Ana", "fix": "", "ms": None}]}

    monkeypatch.setattr(health_check, "run", run)
    monkeypatch.setattr("modules.device_access.rate_ok", lambda *_a: True)
    d = client.get("/api/system/health-check").json()
    texto = json.dumps(d, ensure_ascii=False)
    assert [i["status"] for i in d["items"]] == ["fail", "fail", "ok"]
    for privado in ("Ana", "Consulta", "humor", "C:/x"):
        assert privado not in texto
    access.reset_for_tests(access.UNLOCKED)
    assert "Consulta da Ana" in client.get("/api/system/health-check").text


@pytest.mark.parametrize("com_pin", [True, False])
def test_bloqueada_ninguem_troca_a_foto_do_rosto(client, monkeypatch, com_pin):
    if com_pin:
        lock_pin.set_pin("4826")
    monkeypatch.setattr(face, "save_profile", lambda *_a: pytest.fail("não era para gravar"))
    assert client.post("/api/profile", json={"name": "Outro", "photo": FOTO}).status_code == 403


def test_pessoa_nova_sem_pin_do_dono_nao_entra_pela_tela(client, monkeypatch):
    monkeypatch.setattr(profiles, "create", lambda *_a: pytest.fail("não era para criar"))
    r = client.post("/api/profiles", json={"name": "Outro", "photo": FOTO})
    assert r.status_code == 403 and "desbloqueie" in r.json()["detail"]
    assert client.get("/api/profiles/lock-info").json()["can_create"] is False
    lock_pin.set_pin("4826")
    assert client.post("/api/profiles", json={"name": "Outro", "photo": FOTO, "owner_pin": "1111"}).status_code == 403
    assert access.get_state() == access.LOCKED


@pytest.mark.parametrize("rota,corpo", [("/api/system/power-off", None), ("/api/system/update", {"confirm": True})])
def test_desligar_e_atualizar_so_no_proprio_pc(client, monkeypatch, rota, corpo):
    from core import runtime
    from modules import desligar_tudo, self_update

    monkeypatch.setattr(runtime, "is_local_conn", lambda *_a: False)
    monkeypatch.setattr(desligar_tudo, "stop_all", lambda: pytest.fail("não era para desligar"))
    monkeypatch.setattr(self_update, "pull", lambda: pytest.fail("não era para atualizar"))
    assert client.post(rota, json=corpo).status_code == 403


@pytest.mark.parametrize("rota", ["/api/system/update", "/api/system/power-off"])
def test_desligar_e_atualizar_pedem_confirmacao_e_a_tela_do_jarvis(client, monkeypatch, rota):
    from core import runtime
    from modules import desligar_tudo, self_update

    monkeypatch.setattr(runtime, "is_local_conn", lambda *_a: True)
    monkeypatch.setattr(desligar_tudo, "stop_all", lambda: pytest.fail("não era para desligar"))
    monkeypatch.setattr(self_update, "pull", lambda: pytest.fail("não era para atualizar"))
    assert client.post(rota, json={}).status_code == 400
    assert client.post(rota, json={"confirm": True}, headers={"Origin": "https://site.exemplo"}).status_code == 403
    assert client.post(rota, content='{"confirm": true}', headers={"content-type": "text/plain"}).status_code in (400, 422)
    assert client.post(rota).status_code in (400, 422)


# ------------------------------------------------------------------ pedidos falados (item 5)
@pytest.mark.parametrize("frase", ["jarvis, que horas são", "jarvis, quais são minhas tarefas?", "jarvis, quanto é 7 vezes 8"])
def test_nem_a_pergunta_nem_um_cartao_vao_para_a_tela(client, monkeypatch, frase):
    enviados = []

    async def manda(msg, *_a, **_k):
        enviados.append(msg)
        return 1

    async def cala(*_a, **_k):
        return None

    monkeypatch.setattr(main.manager, "broadcast", manda)
    monkeypatch.setattr(speech, "speak", cala)
    session.busy = False
    r = client.post("/api/chat", json={"message": frase}).json()
    session.busy = False
    respostas = [m for m in enviados if m.get("type") == "sentinel_reply"]
    assert len(respostas) == 1 and respostas[0]["text"] == r["response"]
    for d in (*respostas, r):
        assert not {"question", "card"} & set(d)
    assert frase not in json.dumps(respostas, ensure_ascii=False)
    assert turns.sentinel is sentinel


def _timer(rotulo):
    return {"label": rotulo, "total_seconds": 300}


def test_o_timer_cancelado_nao_conta_para_que_era(client, monkeypatch):
    monkeypatch.setattr(tools, "_timers", {1: _timer("remédio da pressão")})
    monkeypatch.setattr(tools, "_cancel_timer", lambda tid: tools._timers.pop(tid))
    r = asyncio.run(sentinel.classify_and_answer("jarvis, cancela o timer do remédio", "locked"))
    assert not tools._timers and r["reply"] == "Cancelei o timer."


@pytest.mark.parametrize("rotulo,frase,sai", [
    ("chá", "cancela o timer da chamada", False),   # pedaço de palavra não libera
    ("Ana", "cancela o timer da semana", False),
    ("chá", "cancela o timer do cha", True),
    ("pão de queijo", "cancela o timer do pao de queijo", True),
])
def test_o_rotulo_so_volta_se_foi_dito_inteiro(monkeypatch, rotulo, frase, sai):
    monkeypatch.setattr(tools, "_timers", {})
    fala = sentinel._sem_rotulo(f"Cancelei o timer de {rotulo}.", frase, {rotulo})
    assert (rotulo in fala) is sai


@pytest.mark.parametrize("dito,esperado", [
    ("Tocando Back in Black de AC/DC, senhor.", "Tocando, senhor."),
    ("Iniciando a playlist Para a Ana, senhor.", "Tocando, senhor."),
    ("Não encontrei faixa com o nome 'x'.", "Não encontrei essa música, senhor."),
    ("Nenhum aparelho ativo: Celular da Ana", "Não consegui falar com o Spotify agora, senhor."),
])
def test_musica_obedece_sem_dizer_o_nome(client, monkeypatch, dito, esperado):
    monkeypatch.setattr(spotify, "search_and_play", lambda *_a: dito)
    assert asyncio.run(sentinel.classify_and_answer("toca uma música no spotify", "locked"))["reply"] == esperado


@pytest.mark.parametrize("frase", ["como está o clima", "previsão do tempo amanhã"])
def test_o_clima_falado_nao_diz_a_cidade_de_casa(client, monkeypatch, frase):
    monkeypatch.setattr(tools, "_fetch_weather", lambda _c: CLIMA)
    fala = asyncio.run(sentinel.classify_and_answer(frase, "locked"))["reply"]
    assert "Guarulhos" not in fala and "São Paulo" not in fala and "graus" in fala and fala[0].isupper()


def test_a_cidade_dita_no_pedido_pode_ser_repetida(client, monkeypatch):
    monkeypatch.setattr(tools, "_fetch_weather", lambda _c: CLIMA)
    assert "Guarulhos" in asyncio.run(sentinel.classify_and_answer("clima em guarulhos", "locked"))["reply"]


@pytest.mark.parametrize("cidade,frase,sai", [
    ("Lima", "como esta o clima", False),            # "clima" termina em "lima"
    ("Lima", "clima em lima", True),
    ("Pará", "previsao do tempo para amanha", False),  # "para" é preposição
    ("Pará", "como esta o tempo no para", True),
])
def test_pedaco_de_palavra_nao_libera_a_cidade(cidade, frase, sai):
    fala = sentinel._clima_sem_cidade(f"Em {cidade}, agora faz 21 graus.", frase)
    assert (cidade in fala) is sai and "21 graus" in fala
    erro = sentinel._clima_sem_cidade(f"Não encontrei a cidade {cidade}.", frase)
    assert (cidade in erro) is sai


# ------------------------------------------------------------------ preferência antiga do relógio (item 9)
@pytest.mark.parametrize("antes,relogio", [
    ({"sentinel_enabled": True, "sentinel_show_clock": False}, "escondido"),
    ({"sentinel_enabled": True, "sentinel_show_clock": False, "lock_clock_style": "compacto"}, "compacto"),
    ({"sentinel_enabled": False, "sentinel_show_clock": False}, "grande"),
    ({"sentinel_enabled": True}, "grande"),
])
def test_quem_escondia_o_relogio_continua_sem_ele(isolated_data, antes, relogio):
    safe_io.write_json(prefs._SETTINGS_PATH, antes)
    assert prefs.get_all()["lock_clock_style"] == relogio
    prefs.update(lock_clock_style="grande")  # e a escolha nova vale dali em diante
    assert prefs.get_all()["lock_clock_style"] == "grande"
