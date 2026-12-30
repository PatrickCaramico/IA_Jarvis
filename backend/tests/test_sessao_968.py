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
    assert access.abertura() is None


def test_vencida_so_o_rosto_ou_o_pin_abre_de_novo(tela, monkeypatch):
    access.unlock("face")
    _entrou_ha(monkeypatch, 13 * HORA)
    assert not tela.post("/api/auth/pin", json={"pin": "0000"}).json()["verified"]
    assert access.get_state() == access.LOCKED
    assert tela.post("/api/auth/pin", json={"pin": "4821"}).json()["verified"]
    assert access.abertura()["como"] == "pin"


def test_central_fechada_por_mais_tempo_que_o_bloqueio_automatico_pede_o_rosto(tela, monkeypatch):
    access.unlock("face")
    access.central_abriu()
    access.central_fechou()
    monkeypatch.setattr(access, "_sem_central_desde", time.time() - 90)  # o bloqueio automático é de 1 min
    assert not tela.post("/api/access/retomar").json()["pode"]
    prefs.update({"lock_auto_relock_minutes": 0})  # sem bloqueio automático, só o prazo conta
    access.unlock("face")
    monkeypatch.setattr(access, "_sem_central_desde", time.time() - 90)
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
    assert access.abertura() is None
    assert not access.retomar(0)["pode"]


def test_pedido_de_visita_com_rosto_nao_abre_a_central(tela):
    access.enter_family()
    with access.pedido_com_rosto():
        access.unlock("face")
        assert not access.retomar(0)["pode"] and access.abertura() is None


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
    ab = access.abertura()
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


# ------------------------------------------------------------------ revisão da V9.6.8 (itens 11 a 16)
def test_passou_do_tempo_fechada_o_pc_bloqueia_na_hora(tela, monkeypatch):
    """Fechar além do limite, reabrir (não pode), fechar e reabrir depressa: antes a segunda vez entrava sem rosto."""
    access.unlock("face")
    access.central_abriu()
    access.central_fechou()
    monkeypatch.setattr(access, "_sem_central_desde", time.time() - 90)
    access.central_abriu()
    r = tela.post("/api/access/retomar").json()
    assert not r["pode"] and r["access"]["state"] == access.LOCKED  # sem depender do pedido da tela
    assert _ultimo() == ("auto", "lock")
    access.central_fechou()
    access.central_abriu()
    assert tela.post("/api/access/retomar").status_code == 403
    assert tela.post("/api/auth/pin", json={"pin": "4821"}).json()["verified"]
    assert tela.post("/api/access/retomar").json()["pode"]  # o tempo fechada de antes não pesa contra a entrada nova


def test_vence_com_a_central_aberta_e_parada_e_as_telas_sabem(tela, monkeypatch):
    import asyncio

    avisos = []

    async def avisa(msg, *_a, **_k):
        avisos.append(msg)

    monkeypatch.setattr(runtime.manager, "broadcast", avisa)
    monkeypatch.setattr(access, "PRAZO_OLHA_S", 0.01)
    access.unlock("face")

    async def roda():
        t = asyncio.create_task(access.vigiar_prazo())
        await asyncio.sleep(0.1)
        assert not avisos  # no prazo, não incomoda ninguém
        monkeypatch.setattr(access, "_prova", time.time() - 12 * HORA - 1)
        await asyncio.sleep(0.2)
        t.cancel()

    asyncio.run(roda())
    assert [(m["type"], m["state"]) for m in avisos] == [("access_state", access.LOCKED)]  # uma vez só
    assert _ultimo() == ("session", "lock")


def test_atrasar_o_relogio_do_windows_nao_estica_a_sessao(tela, monkeypatch):
    access.unlock("face")
    monkeypatch.setattr(access, "_prova", time.time() + 5 * HORA)  # o relógio voltou 5 horas
    monkeypatch.setattr(access, "_prova_mono", time.monotonic() - 12 * HORA - 1)
    assert access.get_state() == access.LOCKED


@pytest.mark.parametrize("marca, volta", [({"prova": 6 * HORA}, False), ({"prova": -13 * HORA}, False), ({"prova": -11 * HORA}, True), ({}, True)])
def test_marca_da_atualizacao_nunca_renova_o_prazo(tela, marca, volta):
    agora = time.time()
    d = {"at": agora - 60, "method": "face", "perfil": profiles.OWNER_ID, **{k: agora + v for k, v in marca.items()}}
    access._RESUME_PATH.write_text(json.dumps(d), encoding="utf-8")
    assert access.resume_after_restart() is volta
    if volta:
        assert access.abertura()["em"] == d.get("prova", d["at"])  # sem a hora da entrada, vale a da marca, não a de agora


def test_entrada_nova_no_meio_da_conta_nao_e_derrubada(tela, monkeypatch):
    access.unlock("face")
    _entrou_ha(monkeypatch, 13 * HORA)
    trava = access._lock

    class NoMeio:
        """Alguém mostra o rosto entre a primeira conta e a trava."""

        def __enter__(self):
            monkeypatch.setattr(access, "_lock", trava)
            access.unlock("pin")
            return trava.__enter__()

        def __exit__(self, *a):
            return trava.__exit__(*a)

    monkeypatch.setattr(access, "_lock", NoMeio())
    assert access.get_state() == access.UNLOCKED
    assert access.abertura()["como"] == "pin"


def test_o_motivo_da_abertura_nao_sai_em_rota_publica_nem_no_aviso_ao_vivo(tela):
    access.unlock("face", sozinho=True)
    for rota in ("/api/access", "/api/profile", "/api/prefs"):
        assert "abertura" not in json.dumps(tela.get(rota).json()), rota
    assert "abertura" not in access.snapshot()
    assert tela.get("/api/access/abertura").json()["abertura"]["como"] == "face"
    access.lock()
    assert tela.get("/api/access/abertura").status_code == 403
    access.enter_guest()
    assert tela.get("/api/access/abertura").status_code == 403


def test_f5_atras_de_f5_e_uma_linha_so_no_historico(tela, monkeypatch):
    from routes import access as rota

    access.unlock("pin")
    for _ in range(5):
        assert tela.post("/api/access/retomar").json()["pode"]
    assert [e["result"] for e in lock_log.list_entries()].count("resume") == 1
    monkeypatch.setattr(rota, "_volta_anotada", (rota._volta_anotada[0], time.monotonic() - rota.VOLTA_DE_NOVO_S - 1))
    tela.post("/api/access/retomar")
    assert [e["result"] for e in lock_log.list_entries()].count("resume") == 2


def test_rosto_para_um_pedido_da_visita_nao_vale_depois_da_atualizacao(tela):
    access.enter_family()
    access._RESUME_PATH.write_text("{}", encoding="utf-8")
    with access.pedido_com_rosto():
        access.unlock("face")
        assert access.get_state() == access.UNLOCKED  # dentro do pedido, sim
        assert not access.remember_for_restart()
    assert not access._RESUME_PATH.exists()


# ------------------------------------------------------------------ segunda revisão (itens 45 a 49)
class _NoMeio:
    """Faz algo entre a primeira conta e a trava."""

    def __init__(self, monkeypatch, faz):
        self.mp, self.trava, self.faz = monkeypatch, access._lock, faz
        monkeypatch.setattr(access, "_lock", self)

    def __enter__(self):
        self.mp.setattr(access, "_lock", self.trava)
        self.faz()
        return self.trava.__enter__()

    def __exit__(self, *a):
        return self.trava.__exit__(*a)


def test_reabrir_nao_derruba_quem_acabou_de_mostrar_o_rosto(tela, monkeypatch):
    access.unlock("face")
    monkeypatch.setattr(access, "_sem_central_desde", time.time() - 90)
    _NoMeio(monkeypatch, lambda: access.unlock("pin"))
    r = access.retomar(1)
    assert r["pode"] and r["access"]["abertura"]["como"] == "pin" and access.get_state() == access.UNLOCKED


def test_bloqueou_enquanto_a_resposta_era_montada_nao_e_um_sim(tela, monkeypatch):
    access.unlock("face")
    _NoMeio(monkeypatch, lambda: access.lock())
    assert not access.retomar(0)["pode"]
    access.unlock("face")
    foto = access.snapshot

    def bloqueia_antes():
        monkeypatch.setattr(access, "snapshot", foto)
        access.lock()
        return foto()

    monkeypatch.setattr(access, "snapshot", bloqueia_antes)
    r = tela.post("/api/access/retomar")
    assert r.status_code == 200 and not r.json()["pode"] and "abertura" not in r.json()["access"]


def test_aviso_de_vencimento_que_falha_e_repetido(tela, monkeypatch):
    import asyncio

    from core import speech

    vezes = []

    async def avisa():
        vezes.append(1)
        if len(vezes) == 1:
            raise RuntimeError("sem rede")

    monkeypatch.setattr(speech, "broadcast_access", avisa)
    monkeypatch.setattr(access, "PRAZO_OLHA_S", 0.01)
    access.unlock("face")
    _entrou_ha(monkeypatch, 13 * HORA)

    async def roda():
        t = asyncio.create_task(access.vigiar_prazo())
        await asyncio.sleep(0.3)
        t.cancel()

    asyncio.run(roda())
    assert len(vezes) == 2 and not access._avisar_telas


def test_vale_ate_e_a_hora_em_que_vence_de_verdade(tela, monkeypatch):
    access.unlock("face")
    assert access.abertura()["ate"] == access._prova + 12 * HORA
    monkeypatch.setattr(access, "_prova", time.time() + 5 * HORA)  # atrasaram o relógio; já se passaram 2 h da entrada
    monkeypatch.setattr(access, "_prova_mono", time.monotonic() - 2 * HORA)
    assert abs(access.abertura()["ate"] - (time.time() + 10 * HORA)) < 5


def test_celular_so_retoma_se_alguem_entrou_nele(tela, monkeypatch):
    from config import settings
    from modules import device_access

    device_access.reset_for_tests()
    monkeypatch.setattr(settings, "NETWORK_MODE", True)
    monkeypatch.setattr(runtime, "is_local_conn", lambda _c: False)
    chaves = [device_access._new_device(n, "celular", "192.168.0.9")[1] for n in ("A", "B")]
    a, b = ({"X-Jarvis-Token": k} for k in chaves)
    access.unlock("face")  # no PC
    assert not tela.post("/api/access/retomar", headers=a).json()["pode"]
    assert access.get_state() == access.UNLOCKED  # e o não dele não tranca o PC
    assert tela.post("/api/auth/pin", json={"pin": "4821"}, headers=a).json()["verified"]
    assert tela.post("/api/access/retomar", headers=a).json()["pode"]
    assert not tela.post("/api/access/retomar", headers=b).json()["pode"]
    monkeypatch.setattr(device_access, "_state", None)  # o JARVIS religou
    assert tela.post("/api/access/retomar", headers=a).json()["pode"]
    device_access._load()["devices"][device_access.classify(chaves[0])[1]["id"]]["entrou_ts"] -= 13 * HORA
    assert not tela.post("/api/access/retomar", headers=a).json()["pode"]
    device_access.reset_for_tests()


def test_celular_que_chega_como_localhost_nao_e_este_pc(tela):
    access.unlock("face")
    ua = "Mozilla/5.0 (Linux; Android 14; SM-A546E) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36"
    assert not tela.post("/api/access/retomar", headers={"user-agent": ua}).json()["pode"]
    assert tela.post("/api/access/retomar").json()["pode"]
