"""V9.6.3: a tela de bloqueio nova, pelo lado do PC: rosto sem ninguém, câmera com erro, PIN com limite e nada privado."""
import asyncio
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import main
from modules import access, espera_rosto, face, lock_pin, prefs, reminders, sentinel, tasks, tools


@pytest.fixture
def client(isolated_data, monkeypatch):
    async def nada(*_a, **_k):
        return 1

    monkeypatch.setattr(main.manager, "send_local", nada)
    monkeypatch.setattr(main.manager, "broadcast", nada)
    monkeypatch.setattr(face, "has_profile", lambda: True)
    monkeypatch.setattr(face, "get_name", lambda: "")
    espera_rosto._st.update(falhas=0, ate=0.0, sem_leitura=0.0)
    access.reset_for_tests(access.LOCKED)
    yield TestClient(main.app)
    espera_rosto.reset()


def _camera(monkeypatch, resultado):
    def ver(timeout=None, on_frame=None, refs=None, on_stage=None):
        if isinstance(resultado, Exception):
            raise resultado
        return resultado

    monkeypatch.setattr(face, "verify_against_profile", ver)


@pytest.mark.parametrize("viu", [True, False])
def test_a_resposta_diz_se_havia_um_rosto(client, monkeypatch, viu):
    _camera(monkeypatch, {"verified": False, "saw_face": viu, "score": 0.1 if viu else -1.0})
    d = client.post("/api/auth/verify", json={"trigger": "button"}).json()
    assert d["verified"] is False and d["saw_face"] is viu and access.get_state() == access.LOCKED


def test_camera_com_erro_nao_mostra_o_motivo_tecnico_e_espera(client, monkeypatch):
    _camera(monkeypatch, RuntimeError("cv2 VideoCapture(0) falhou em C:/Users/alguem"))
    r = client.post("/api/auth/verify", json={"trigger": "button"})
    assert r.status_code == 500 and r.json()["detail"] == "Não consegui usar a câmera agora."
    # a próxima tentativa que ninguém pediu nem liga a câmera
    monkeypatch.setattr(espera_rosto, "alguem_mexendo", lambda: True)
    assert client.post("/api/auth/verify", json={"trigger": "auto"}).json()["skipped"] is True


def test_quem_so_passa_nao_liga_a_camera(client, monkeypatch):
    _camera(monkeypatch, AssertionError("não era para olhar"))
    monkeypatch.setattr(espera_rosto, "alguem_mexendo", lambda: False)
    d = client.post("/api/auth/verify", json={"trigger": "auto"}).json()
    assert d["skipped"] is True and d["message"] == ""


def test_pin_continua_com_limite_de_tentativas(client):
    lock_pin.set_pin("4826")
    ultimo = None
    for _ in range(5):
        ultimo = client.post("/api/auth/pin", json={"pin": "1111"}).json()
        assert ultimo["verified"] is False
    assert ultimo["locked_until"]
    certo = client.post("/api/auth/pin", json={"pin": "4826"}).json()  # bloqueado: nem o certo entra
    assert certo["verified"] is False and access.get_state() == access.LOCKED


@pytest.mark.parametrize("metodo,rota", [
    ("GET", "/api/desk/lockface"), ("GET", "/api/lock/avatar"), ("GET", "/api/lock/background"), ("GET", "/api/lock/status"),
    ("GET", "/api/lock/public-info"), ("GET", "/api/water"), ("POST", "/api/lock/mic"), ("POST", "/api/fan/toggle"), ("POST", "/api/background"),
    ("GET", "/api/reminders"), ("GET", "/api/hoje"), ("GET", "/api/diario-saude"), ("GET", "/api/memory"),
])
def test_bloqueada_a_rota_recusa(metodo, rota):
    assert not access.is_allowed(metodo, rota, access.LOCKED)


def test_a_sentinela_nao_conta_tarefas_nem_lembretes(client):
    tasks.add_task("Ligar para o médico")
    reminders.add_reminder("Consulta", datetime.now() + timedelta(hours=1))
    for frase in ("jarvis, como está meu dia", "resumo do dia"):
        r = asyncio.run(sentinel.classify_and_answer(frase, "locked"))
        assert r["requires_unlock"] and not any(c.isdigit() for c in r["reply"]), frase


def test_o_timer_nao_conta_para_que_ele_e(monkeypatch):
    monkeypatch.setattr(tools, "_timers", {1: {"label": "remédio"}})
    norm = "quais os meus timers"
    fala = sentinel._sem_rotulo("Você tem 1 timer ativo: faltam 5 minutos para remédio.", norm)
    assert fala == "Você tem 1 timer ativo: faltam 5 minutos."
    # o que a própria pessoa disse pode ser repetido
    assert "remédio" in sentinel._sem_rotulo("Cancelei o timer de remédio.", "cancela o timer do remedio")


def test_a_frase_salva_nao_sai_e_nao_se_perde(client):
    prefs.update(lock_phrase="Frase minha", lock_avatar_enabled=True)
    assert "Frase minha" not in client.get("/api/prefs").text
    assert prefs.get_all()["lock_phrase"] == "Frase minha"
