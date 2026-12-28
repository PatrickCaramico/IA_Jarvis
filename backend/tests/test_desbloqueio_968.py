"""V9.6.8: a tela que abre já bloqueada no meio de um jogo fica sabendo que o PC está leve, sem saber por quê."""
from fastapi.testclient import TestClient


def _mensagens(client, n):
    with client.websocket_connect("/ws") as ws:
        return [ws.receive_json() for _ in range(n)]


def test_conexao_conta_que_o_pc_esta_leve_sem_o_motivo(monkeypatch):
    from core import runtime
    from main import app
    from modules import modo_leve

    monkeypatch.setattr(runtime, "is_local_conn", lambda ws: True)
    monkeypatch.setattr(modo_leve, "estado", lambda novo=False: {"leve": "auto", "ativo": True, "motivo": "jogo"})
    msgs = [m for m in _mensagens(TestClient(app), 4) if m["type"] == "desempenho"]
    assert msgs == [{"type": "desempenho", "data": {"leve": "auto", "ativo": True}}]
