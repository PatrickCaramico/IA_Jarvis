"""V9.6.5: ajuda para conectar o aplicativo: passo a passo com fatos medidos, sem vazar a chave."""
import asyncio
from datetime import datetime, timedelta

import pytest

from core.skills import SkillContext, executor, registry
from modules import access, conectar_celular, device_access
from modules.quick_replies import _norm
from routes import mobile


@pytest.fixture(autouse=True)
def pc(monkeypatch):
    from config import settings
    from routes import system

    monkeypatch.setattr(settings, "NETWORK_MODE", True)
    monkeypatch.setattr(system, "local_ip", lambda: "192.168.0.10")
    monkeypatch.setattr(system, "tailscale_ip", lambda: "")
    monkeypatch.setattr(mobile, "apk_available", lambda: True)
    monkeypatch.setattr(mobile, "apk_version", lambda: "9.6.4")
    monkeypatch.setitem(mobile.LAST_APP_VERSION, "value", "")
    monkeypatch.setattr(device_access, "list_devices", lambda: [])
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


def test_no_pc_abre_a_tela_e_fala_curto(real_skills):
    fala, eventos = _pedir()
    assert eventos == [{"type": "open_panel", "panel": "celular", "client_id": None}]
    assert "código na tela" in fala and len(fala) < 220


def test_pelo_celular_nao_abre_o_codigo(real_skills):
    fala, eventos = _pedir(remote=True)
    assert eventos == [] and "já está conectado" in fala


def test_diz_o_que_falta(monkeypatch, real_skills):
    monkeypatch.setattr(mobile, "apk_available", lambda: False)
    assert "Gerar App Android" in _pedir()[0]
    from config import settings

    monkeypatch.setattr(settings, "NETWORK_MODE", False)
    assert "Iniciar JARVIS Rede" in _pedir()[0]


@pytest.mark.parametrize("celular,atualizar", [("9.6.3", True), ("9.6.4", False), ("9.10.0", False), ("", None)])
def test_versoes(monkeypatch, celular, atualizar):
    monkeypatch.setitem(mobile.LAST_APP_VERSION, "value", celular)
    s = conectar_celular.situacao()
    assert s["atualizar"] is atualizar and ("por cima" in conectar_celular.resumo(s)) is bool(atualizar)


def test_situacao_so_com_o_que_mediu(monkeypatch):
    from modules import cloud_sync

    visto = (datetime.now() - timedelta(minutes=3)).isoformat(timespec="seconds")
    monkeypatch.setattr(device_access, "list_devices", lambda: [{"name": "Celular", "kind": "celular", "last_seen": visto, "expired": False, "ip": "192.168.0.7"},
                                                               {"name": "TV", "kind": "tv", "last_seen": visto, "expired": False},
                                                               {"name": "Velho", "kind": "celular", "last_seen": visto, "expired": True}])
    monkeypatch.setitem(cloud_sync.STATE, "last_ok", (datetime.now() - timedelta(minutes=2)).strftime("%Y-%m-%d %H:%M"))
    s = conectar_celular.situacao()
    assert [c["nome"] for c in s["celulares"]] == ["Celular"] and 175 <= s["celulares"][0]["ha_s"] <= 190
    assert 100 <= s["nuvem"]["ha_s"] <= 200
    from core import runtime

    assert runtime.ACCESS_TOKEN not in str(s) and "192.168" not in str(s)


def test_rota_fecha_bloqueada_e_com_visita():
    for estado in (access.LOCKED, access.GUEST):
        assert not access.is_allowed("GET", "/api/mobile/ajuda", estado)
