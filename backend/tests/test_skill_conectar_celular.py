"""V9.6.5: ajuda para conectar o aplicativo: passo a passo com fatos medidos, sem vazar a chave."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from core import runtime
from core.skills import SkillContext, executor, registry
from modules import access, conectar_celular, device_access
from modules.quick_replies import _norm
from routes import mobile, system
from tests.test_security_76 import _pc, _phone, _setup


@pytest.fixture(autouse=True)
def pc(monkeypatch):
    from config import settings
    from routes import system

    monkeypatch.setattr(settings, "NETWORK_MODE", True)
    monkeypatch.setattr(system, "local_ip", lambda: "192.168.0.10")
    monkeypatch.setattr(system, "tailscale_ip", lambda: "")
    monkeypatch.setattr(mobile, "apk_available", lambda: True)
    monkeypatch.setattr(mobile, "apk_version", lambda: "9.6.4")
    monkeypatch.setattr(device_access, "pending_requests", lambda: [])


@pytest.mark.parametrize("frase", ["como conecto no aplicativo mobile?", "Jarvis, como eu conecto o celular", "como faço para conectar o app no celular",
                                   "quero conectar meu celular", "me ajuda a parear o celular", "meu celular não conecta", "como atualizo o aplicativo?",
                                   "como instalo o app no celular"])
def test_frases(real_skills, frase):
    assert registry.match(_norm(frase), frase)[0].name == "ajuda_conectar_celular"


@pytest.mark.parametrize("frase", ["manda isso pro celular", "conecta o spotify", "ligar o modo leve", "quero ligar para a Ana", "meu celular", "atualiza o jarvis",
                                   "como conecto o fone de ouvido"])
def test_frases_de_outros(real_skills, frase):
    achou = registry.match(_norm(frase), frase)
    assert achou is None or achou[0].name != "ajuda_conectar_celular"


def _pedir(remote=False):
    eventos = []
    ctx = SkillContext(remote=remote, device="cel-1" if remote else None)

    async def broadcast(e):
        eventos.append(e)

    ctx.broadcast = broadcast
    return asyncio.run(executor.execute("ajuda_conectar_celular", {}, ctx)).speech, eventos


def _cel(**k):
    return {"id": "a1", "name": "Celular", "kind": "celular", "last_seen": datetime.now().isoformat(timespec="seconds"), "app": "", "pedido_ts": None, **k}


def test_no_pc_abre_a_tela_e_fala_curto(real_skills):
    fala, eventos = _pedir()
    assert eventos == [{"type": "open_panel", "panel": "celular", "client_id": None}]
    assert "código quando ele aparecer" in fala and len(fala) < 220  # não afirma que o código já está na tela


def test_pelo_celular_nao_abre_nao_mede_e_nao_afirma(real_skills, monkeypatch):
    monkeypatch.setattr(conectar_celular, "situacao", lambda *a: pytest.fail("mediu à toa"))
    fala, eventos = _pedir(remote=True)
    assert eventos == [] and "conectado" not in fala and "só aparece no PC" in fala


@pytest.mark.parametrize("remote", [False, True])
def test_com_visita_nao_abre_nem_no_pedido_liberado_pelo_rosto(real_skills, monkeypatch, remote):
    monkeypatch.setattr(access, "familia", lambda: "pausada")
    monkeypatch.setattr(conectar_celular, "situacao", lambda *a: pytest.fail("mediu com visita"))
    fala, eventos = _pedir(remote)
    assert eventos == [] and "visita" in fala


def test_a_ajuda_abre_mesmo_sem_as_medidas(real_skills, monkeypatch):
    monkeypatch.setattr(conectar_celular, "situacao", lambda *a: 1 / 0)
    fala, eventos = _pedir()
    assert eventos and "Os passos estão na central" in fala


def test_uma_medida_que_falha_nao_derruba_as_outras(monkeypatch):
    from routes import system

    monkeypatch.setattr(system, "local_ip", lambda: 1 / 0)
    monkeypatch.setattr(device_access, "celulares", lambda: 1 / 0)
    s = conectar_celular.situacao()
    assert s["rede"] is None and s["celulares"] is None and s["app_no_pc"] == "9.6.4" and s["pedidos"] == 0


def test_diz_o_que_falta(monkeypatch, real_skills):
    monkeypatch.setattr(mobile, "apk_available", lambda: False)
    assert "Gerar App Android" in _pedir()[0]
    from config import settings

    monkeypatch.setattr(settings, "NETWORK_MODE", False)
    assert "Iniciar JARVIS Rede" in _pedir()[0]


@pytest.mark.parametrize("celular,atualizar", [("9.6.3", True), ("9.6.4", False), ("9.10.0", False), ("", None)])
def test_versao_e_de_cada_aparelho(monkeypatch, celular, atualizar):
    monkeypatch.setitem(mobile.LAST_APP_VERSION, "value", "1.0.0")  # a última informada por qualquer um não conta
    monkeypatch.setattr(device_access, "celulares", lambda: [_cel(app=celular), _cel(id="b2", name="Tablet", app="9.6.4")])
    s = conectar_celular.situacao()
    assert [c["atualizar"] for c in s["celulares"]] == [atualizar, False]
    assert ("por cima" in conectar_celular.resumo(s)) is bool(atualizar)


def test_idade_com_fuso_e_com_data_no_futuro():
    ha = conectar_celular._ha  # noqa: SLF001
    agora = datetime.now()
    assert 115 <= ha((agora - timedelta(minutes=2)).isoformat()) <= 125
    assert 115 <= ha((datetime.now(timezone(timedelta(hours=5))) - timedelta(minutes=2)).isoformat()) <= 125
    assert ha((agora + timedelta(seconds=20)).isoformat()) == 0  # diferença pequena de relógio
    assert ha((agora + timedelta(hours=1)).isoformat()) is None and ha(None) is None and ha("ontem") is None


def test_rota_no_pc_traz_os_aparelhos_e_de_fora_nao(monkeypatch):
    _setup(monkeypatch, migration=True)
    token = _phone(runtime.ACCESS_TOKEN).post("/api/security/claim", json={"name": "Celular da Ana", "kind": "celular"}).json()["token"]
    fone = _phone(token)
    r = fone.get("/api/mobile/ajuda", headers={"user-agent": "Mozilla/5.0 JarvisApp/9.6.3"})
    assert r.status_code == 200 and r.json()["celulares"] is None and "Ana" not in r.text and runtime.ACCESS_TOKEN not in r.text
    r = _pc().get("/api/mobile/ajuda")
    cel = r.json()["celulares"][0]
    assert (cel["nome"], cel["app"], cel["atualizar"], cel["pediu_s"]) == ("Celular da Ana", "9.6.3", True, None)
    assert runtime.ACCESS_TOKEN not in r.text and "192.168" not in r.text
    fone.get("/api/tasks")  # navegar não é pedido; e o navegador, sem versão, não apaga a que o app disse
    assert _pc().get("/api/mobile/ajuda").json()["celulares"][0] | {"ha_s": 0} == cel | {"ha_s": 0}
    monkeypatch.setattr(system.turns, "handle_turn", _responde)
    assert fone.post("/api/chat", json={"message": "que horas são?"}).status_code == 200
    assert _pc().get("/api/mobile/ajuda").json()["celulares"][0]["pediu_s"] in (0, 1, 2)


async def _responde(*a, **k):
    return {"reply": "São dez horas."}


def test_rota_recusa_bloqueada_com_visita_e_no_modo_familia(monkeypatch):
    _setup(monkeypatch, migration=True)
    assert _pc().get("/api/mobile/ajuda").status_code == 200
    from modules import lock_pin

    lock_pin.set_pin("4821")
    access.lock("test")
    for caminho in ("/api/mobile/ajuda", "/api/network-access"):
        r = _pc().get(caminho)
        assert r.status_code == 403 and r.json()["code"] == "locked" and runtime.ACCESS_TOKEN not in r.text
    access.enter_family()
    for caminho in ("/api/mobile/ajuda", "/api/network-access"):
        r = _pc().get(caminho)
        assert r.status_code == 403 and r.json()["code"] == "guest" and runtime.ACCESS_TOKEN not in r.text


def test_rota_tem_trava_propria_mesmo_se_a_lista_de_rotas_abrir(monkeypatch):
    _setup(monkeypatch, migration=True)
    monkeypatch.setattr(access, "is_allowed", lambda *a, **k: True)
    monkeypatch.setattr(access, "familia", lambda: "pausada")
    r = _pc().get("/api/mobile/ajuda")
    assert r.status_code == 403 and r.json()["code"] == "guest"
