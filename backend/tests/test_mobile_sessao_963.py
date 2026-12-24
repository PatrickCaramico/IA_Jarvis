"""V9.6.3 (mobile): acesso que vence, "sair de todos" de verdade e o resultado de cada comando feito fora de casa."""
import asyncio

import pytest
import requests

from core import runtime, safe_io
from modules import cloud_sync, device_access, tasks, water
from tests.test_security_76 import _pc, _phone, _setup


def _aparelho(nome="Celular"):
    token = _phone(runtime.ACCESS_TOKEN).post("/api/security/claim", json={"name": nome, "kind": "celular"}).json()["token"]
    return token, next(d for d in device_access.list_devices() if d["name"] == nome)


def test_trinta_dias_sem_usar_vence_e_usar_renova(monkeypatch):
    _setup(monkeypatch, migration=True)
    token, _ = _aparelho()
    agora = device_access._now()  # noqa: SLF001
    monkeypatch.setattr(device_access, "_now", lambda: agora + 29 * 86400)
    assert _phone(token).get("/api/tasks").status_code == 200  # usou: conta de novo
    monkeypatch.setattr(device_access, "_now", lambda: agora + 50 * 86400)
    assert _phone(token).get("/api/tasks").status_code == 200
    monkeypatch.setattr(device_access, "_now", lambda: agora + 81 * 86400)
    for _ in range(device_access.FAIL_LIMIT + 1):  # vencer não é tentativa suspeita: o celular não é bloqueado
        r = _phone(token).get("/api/tasks")
        assert (r.status_code, r.json()["code"]) == (401, "device_expired")
    assert device_access.list_devices()[0]["expired"] is True


def test_validade_aparece_na_lista(monkeypatch):
    _setup(monkeypatch, migration=True)
    token, _ = _aparelho()
    d = _phone(token).get("/api/security/devices").json()["devices"][0]
    assert d["this"] and d["expired"] is False and d["expires"] > d["last_seen"]


class _Tela:
    def __init__(self, host):
        self.client = type("C", (), {"host": host})()
        self.headers, self.fechada, self.recebeu = {}, False, []

    async def accept(self):
        pass

    async def send_json(self, ev):
        self.recebeu.append(ev)

    async def close(self, code=1000):
        self.fechada = True


def test_remover_fecha_a_tela_que_ja_estava_aberta():
    async def cenario():
        m = runtime.ConnectionManager()
        a, b, pc = _Tela("192.168.0.50"), _Tela("192.168.0.51"), _Tela("127.0.0.1")
        await m.connect(a, "dev-a")
        await m.connect(b, "dev-b")
        await m.connect(pc)
        assert await m.derruba("dev-a") == 1
        assert a.fechada and not b.fechada and not pc.fechada
        await m.broadcast({"type": "response", "text": "oi"})
        assert not a.recebeu and b.recebeu and pc.recebeu
        assert await m.derruba() == 1  # todos os de fora; a tela do PC fica
        assert b.fechada and not pc.fechada

    asyncio.run(cenario())


class _Nuvem:
    def __init__(self, ops=(), cai=()):
        self.ops, self.cai, self.pedidos = list(ops), set(cai), []

    def request(self, method, url, headers, timeout, json=None):
        rota = f"{method} {url.split('/api/cloud')[1]}"
        self.pedidos.append((rota, json))
        if rota in self.cai:
            raise requests.exceptions.ConnectionError("sem internet")
        r = requests.Response()
        r.status_code = 200
        r.json = lambda: {"ops": self.ops, "last_id": self.ops[-1]["id"] if self.ops else 0}
        return r


@pytest.fixture
def nuvem(monkeypatch):
    monkeypatch.setenv("JARVIS_NUVEM_CHAVE", "chave")
    monkeypatch.setattr(cloud_sync, "RETRY_DELAYS_S", ())
    n = _Nuvem()
    monkeypatch.setattr(cloud_sync, "_http", lambda: n)
    return n


def test_sair_de_todos_derruba_a_nuvem_e_insiste_se_ela_nao_responder(monkeypatch, nuvem):
    _setup(monkeypatch, migration=True)
    token, _ = _aparelho()
    assert _phone(token).post("/api/security/disconnect-all").status_code == 403  # celular perdido não derruba o dono
    nuvem.cai = {"POST /sync/logout-all"}
    assert _pc().post("/api/security/disconnect-all").json()["nuvem"] == "pendente"
    device_access.reset_for_tests()  # o JARVIS reiniciou: continua anotado
    assert device_access.nuvem_a_derrubar() is True
    nuvem.cai = set()
    assert cloud_sync.sair_de_todos() == "ok"
    assert device_access.nuvem_a_derrubar() is False


def test_sem_nuvem_nao_promete(monkeypatch):
    _setup(monkeypatch, migration=True)
    assert _pc().post("/api/security/disconnect-all").json()["nuvem"] == "desligada"


def test_pc_conta_o_resultado_de_cada_comando(monkeypatch, nuvem):
    monkeypatch.setattr(water, "add_intake", lambda *a: (_ for _ in ()).throw(RuntimeError("disco")))
    nuvem.ops = [{"id": 1, "at": "a", "op": "task_add", "texto": "pagar a luz"}, {"id": 2, "at": "a", "op": "task_done", "texto": "não existe"},
                 {"id": 3, "at": "a", "op": "water_add", "ml": 200}]
    assert cloud_sync.sync_once() == {"applied": 1, "ops": 3}
    corpo = nuvem.pedidos[-1][1]
    assert [(r["id"], r["ok"]) for r in corpo["results"]] == [(1, True), (2, False), (3, False)]
    assert corpo["results"][1]["motivo"] == "Essa tarefa não está mais aberta no PC."
    assert "disco" not in corpo["results"][2]["motivo"]  # o detalhe técnico fica no log


def test_resposta_perdida_nao_aplica_em_dobro(nuvem):
    nuvem.ops = [{"id": 1, "at": "a", "op": "task_add", "texto": "uma vez só"}]
    nuvem.cai = {"POST /sync"}
    with pytest.raises(requests.exceptions.ConnectionError):
        cloud_sync.sync_once()
    nuvem.cai = set()
    assert cloud_sync.sync_once()["applied"] == 0
    assert nuvem.pedidos[-1][1]["results"] == [{"id": 1, "ok": True, "motivo": ""}]
    assert [t["texto"] for t in tasks.get_tasks()] == ["uma vez só"]
    assert safe_io.read_json(cloud_sync._PATH) == {}  # noqa: SLF001
