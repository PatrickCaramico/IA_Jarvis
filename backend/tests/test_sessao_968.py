# V9.6.8: por que a central abriu, e o prazo da sessão contado no PC. Antes, F5 ou janela nova entravam direto por até 12 horas,
# contadas só no navegador e recomeçadas a cada F5; nada disso ficava no histórico.
import json
import time

import pytest

pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from core import runtime  # noqa: E402
from modules import access, lock_log, lock_pin, prefs, profiles  # noqa: E402

HORA = 3600


@pytest.fixture
def tela(isolated_data, monkeypatch):
    monkeypatch.setattr(profiles, "REGISTRY_PATH", isolated_data / "profiles.json", raising=False)
    monkeypatch.setattr(runtime, "is_local_conn", lambda _c: True)
    lock_pin.set_pin("4821")
    prefs.update({"lock_auto_relock_minutes": 1})
    access.reset_for_tests(access.LOCKED)
    lock_log.clear()
    yield TestClient(main.app)
    access.reset_for_tests(access.LOCKED)


def _entrou_ha(monkeypatch, segundos):
    monkeypatch.setattr(access, "_prova", time.time() - segundos)


def _ultimo():
    e = lock_log.list_entries()[0]
    return e["method"], e["result"]


def test_f5_com_a_sessao_valida_abre_diz_por_que_e_fica_no_historico(tela, monkeypatch):
    access.unlock("face", sozinho=True)
    _entrou_ha(monkeypatch, 2 * HORA)
    r = tela.post("/api/access/retomar").json()
    ab = r["access"]["abertura"]
    assert r["pode"] and ab["como"] == "face" and ab["sozinho"] is True
    assert abs(time.time() - ab["em"] - 2 * HORA) < 5 and ab["ate"] - ab["em"] == 12 * HORA
    assert _ultimo() == ("session", "resume")
    assert set(lock_log.list_entries()[0]) == {"at", "method", "result"}  # nem nome, nem perfil, nem nota do rosto


def test_reabrir_nao_estica_a_sessao(tela, monkeypatch):
    access.unlock("pin")
    _entrou_ha(monkeypatch, 11 * HORA)
    antes = access._prova
    for _ in range(3):
        assert tela.post("/api/access/retomar").json()["pode"]
    assert access._prova == antes


def test_sessao_vencida_nao_abre_por_nenhum_caminho(tela, monkeypatch):
    for caminho in (lambda: tela.post("/api/access/retomar"), lambda: tela.get("/api/tasks"), lambda: tela.get("/api/memory")):
        access.unlock("face")
        _entrou_ha(monkeypatch, 12 * HORA + 1)
        r = caminho()
        assert r.status_code == 403 and r.json()["code"] == "locked"
        assert _ultimo() == ("session", "lock")
    for le in (access.get_state, access.effective_state, lambda: access.snapshot()["state"], lambda: tela.get("/api/profile").json()["access"]["state"],
               lambda: tela.get("/api/access").json()["effective"]):
        access.unlock("face")
        _entrou_ha(monkeypatch, 12 * HORA + 1)
        assert le() == access.LOCKED
    access.unlock("face")
    _entrou_ha(monkeypatch, 12 * HORA + 1)
    assert not access.remember_for_restart()  # nem pela volta da atualização
    assert access.snapshot()["abertura"] is None


def test_vencida_so_o_rosto_ou_o_pin_abre_de_novo(tela, monkeypatch):
    access.unlock("face")
    _entrou_ha(monkeypatch, 13 * HORA)
    assert not tela.post("/api/auth/pin", json={"pin": "0000"}).json()["verified"]
    assert access.get_state() == access.LOCKED
    assert tela.post("/api/auth/pin", json={"pin": "4821"}).json()["verified"]
    assert access.snapshot()["abertura"]["como"] == "pin"


def test_central_fechada_por_mais_tempo_que_o_bloqueio_automatico_pede_o_rosto(tela, monkeypatch):
    access.unlock("face")
    access.central_abriu()
    access.central_fechou()
    monkeypatch.setattr(access, "_sem_central_desde", time.time() - 90)  # o bloqueio automático é de 1 min
    assert not tela.post("/api/access/retomar").json()["pode"]
    access.central_abriu()  # a tela nova conectou antes de perguntar: não vale como se nunca tivesse fechado
    assert not tela.post("/api/access/retomar").json()["pode"]
    prefs.update({"lock_auto_relock_minutes": 0})  # sem bloqueio automático, só o prazo conta
    assert tela.post("/api/access/retomar").json()["pode"]


def test_a_conexao_ao_vivo_conta_quando_a_central_fecha(tela):
    access.unlock("face")
    with tela.websocket_connect("/ws"):
        assert access._sem_central_desde is None
        with tela.websocket_connect("/ws"):
            pass
        assert access._sem_central_desde is None  # ainda há uma aberta
    for _ in range(50):
        if access._sem_central_desde is not None:
            break
        time.sleep(0.02)
    assert access._sem_central_desde is not None
    assert tela.post("/api/access/retomar").json()["pode"]  # F5: fechou e abriu na hora


@pytest.mark.parametrize("entra", [access.enter_guest, access.enter_family])
def test_visita_nunca_retoma(tela, entra):
    access.unlock("face")
    entra()
    r = tela.post("/api/access/retomar")
    assert r.status_code == 403 or not r.json()["pode"]
    assert access.snapshot()["abertura"] is None
    assert not access.retomar(0)["pode"]


def test_pedido_de_visita_com_rosto_nao_abre_a_central(tela):
    access.enter_family()
    with access.pedido_com_rosto():
        access.unlock("face")
        assert not access.retomar(0)["pode"] and access.snapshot()["abertura"] is None


def test_atualizacao_volta_para_a_mesma_pessoa_e_com_a_mesma_hora(tela, monkeypatch):
    lara = profiles.create("Lara")
    profiles.activate(lara)
    access.unlock("pin")
    _entrou_ha(monkeypatch, 3 * HORA)
    antes = access._prova
    assert access.remember_for_restart()
    access.reset_for_tests(access.LOCKED)
    assert profiles.active_id() == profiles.OWNER_ID
    assert access.resume_after_restart()
    assert profiles.active_id() == lara  # antes voltava com tudo do dono aberto
    ab = access.snapshot()["abertura"]
    assert ab["em"] == antes and ab["como"] == "pin" and ab["atualizou"]
    assert _ultimo() == ("update", "resume")


def test_atualizacao_com_perfil_que_nao_existe_ou_desconhecido_volta_bloqueada(tela):
    profiles.create("Lara")
    agora = time.time()
    for extra in ({"perfil": "sumiu", "prova": agora}, {}):  # a marca antiga não dizia de quem era
        access._RESUME_PATH.write_text(json.dumps({"at": agora, "method": "face", **extra}), encoding="utf-8")
        assert not access.resume_after_restart()
        assert access.get_state() == access.LOCKED


def test_atualizacao_com_a_central_fechada_nao_zera_o_tempo_fechada(tela, monkeypatch):
    access.unlock("face")
    monkeypatch.setattr(access, "_sem_central_desde", time.time() - HORA)
    assert access.remember_for_restart()
    access.reset_for_tests(access.LOCKED)
    assert access.resume_after_restart()
    assert not access.retomar(1)["pode"]


def test_cada_jeito_de_entrar_fica_com_o_proprio_nome():
    for m in ("device", "profile", "camera", "away", "face_auto"):  # antes, todos viravam "face"
        assert lock_log.add(m, "ok")["method"] == m
