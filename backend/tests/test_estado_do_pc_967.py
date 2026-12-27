"""V9.6.7: o celular dizia "PC desligado" com o PC ligado.

O https da rede de casa foi ligado em 14/11 às 11:18:06; a última consulta do celular foi às 11:17:28. Desde então o PC respondia
"use https" e o app contava isso como fora do ar. Aqui: as respostas de verdade do PC são as que o app sabe ler
(Regras.leitura, testada em mobile/testes/RegrasTeste.java), e o app mede antes de falar.
"""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from config import settings
from core import runtime
from modules import cloud_sync, tls
from version import VERSION

JAVA = Path(__file__).resolve().parents[2] / "mobile" / "android" / "src" / "com" / "patrick" / "jarvis"


def _java(nome: str) -> str:
    return (JAVA / nome).read_text(encoding="utf-8").replace("\r\n", "\n")


def _metodo(nome: str, comeco: str) -> str:
    fonte = _java(nome)
    i = fonte.index(comeco)
    return fonte[i:fonte.index("\n    }\n", i)]


@pytest.fixture
def da_rede(isolated_data, monkeypatch):
    monkeypatch.setattr(settings, "NETWORK_MODE", True)
    monkeypatch.setattr(runtime, "is_local_conn", lambda *_: False)
    return monkeypatch


def _health(base: str, chave: str):
    return TestClient(main.app, base_url=base, client=("192.168.15.3", 5000)).get("/api/health", headers={"X-Jarvis-Token": chave})


def test_pc_que_pede_https_responde_com_o_codigo_que_o_app_le(da_rede):
    da_rede.setattr(tls, "enabled", lambda *_: True)
    r = _health("http://192.168.15.6:8000", runtime.ACCESS_TOKEN)
    assert r.status_code == 403 and r.json()["code"] == "https_required" and "json" in r.headers["content-type"]


def test_chave_trocada_e_central_ligada_sao_respostas_do_pc(da_rede):
    da_rede.setattr(tls, "enabled", lambda *_: False)
    r = _health("http://192.168.15.6:8000", "chave-antiga")
    assert r.status_code == 401 and r.json()["code"]
    r = _health("http://192.168.15.6:8000", runtime.ACCESS_TOKEN)
    assert r.status_code == 200 and r.json()["boot_id"] and r.json()["version"] == VERSION


def test_a_nuvem_recebe_a_versao_do_pc(isolated_data):
    assert cloud_sync.snapshot()["perfil"]["versao"] == VERSION


def test_app_mede_antes_de_consultar_a_nuvem_e_de_notificar():
    conferir = _metodo("NotifyService.java", "private static void conferir(")
    assert conferir.index("EstadoPc.casa(ctx)") < conferir.index("consultarPc(") < conferir.index("EstadoPc.concluir(") < conferir.index("consultarNuvem(")


def test_nenhum_texto_do_app_afirma_pc_desligado():
    fontes = "".join(l for p in JAVA.glob("*.java") for l in p.read_text(encoding="utf-8").splitlines(True) if not l.strip().startswith(("*", "//", "/**")))
    assert '"PC desligado' not in fontes and "notebook desligado" not in fontes


def test_a_chave_nao_vai_na_pergunta_que_segue_um_certificado_recusado():
    trecho = _metodo("EstadoPc.java", "private static Resposta perguntar(")
    assert 'perguntar("http://" + host + ":8000", null)' in trecho


def test_central_que_nao_abriria_nao_e_aberta():
    """https ou chave recusada: antes o app entrava na central, esperava 15 s, voltava à nuvem e repetia."""
    trecho = _metodo("MainActivity.java", "private boolean pcAnswers(")
    assert "casa.respondeu() && frontAnswers(savedUri())" in trecho
