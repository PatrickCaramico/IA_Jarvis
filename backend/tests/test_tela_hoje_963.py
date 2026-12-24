"""Tela Hoje (V9.6.3): poucos cartões, em ordem de importância, e nada pessoal em visita ou no modo família."""
from __future__ import annotations

import asyncio
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from core.skills import registry
from modules import access, atencao, familia, hoje, hud, reminders
from modules.quick_replies import _norm
from skills import contas

CLIMA = {"temp": 24, "texto": "nublado", "icone": "", "min": 18, "max": 27}


@pytest.fixture
def dia(real_skills, monkeypatch):
    """Um dia cheio: consulta em 2 h, uma conta que vence amanhã, um lembrete e o clima."""
    em = time.time() + 7200
    monkeypatch.setattr(hud, "_bloco", lambda nome: dict(CLIMA) if nome == "clima" else None)
    monkeypatch.setattr(hud, "_compromisso_bloco", lambda titulo: {"titulo": "Consulta da Ana", "em": em})
    monkeypatch.setattr(hud, "pedir_dados", lambda quais: None)
    monkeypatch.setattr(hud, "lido_em", lambda nome: 0.0)
    monkeypatch.setattr(atencao, "contexto", lambda: "livre")
    monkeypatch.setattr(contas, "_load", lambda: {"contas": [{"id": "1", "nome": "luz"}]})
    monkeypatch.setattr(contas, "_proximo", lambda c, h: ("2026-12", h + timedelta(days=1)))
    monkeypatch.setattr(reminders, "get_reminders", lambda only_pending=True: [
        {"texto": "Ligar para a mãe", "data_hora": datetime.now().replace(hour=21, minute=0).isoformat()},
        {"texto": "Dentista da semana que vem", "data_hora": (datetime.now() + timedelta(days=7)).isoformat()}])
    return monkeypatch


def ids(d):
    return [c["id"] for c in d["cartoes"]]


def test_mostra_o_que_importa_agora(dia):
    d = hoje.montar()
    assert d["acesso"] == "aberto" and ids(d) == ["compromisso", "pendencia", "lembretes", "clima"]
    assert d["cartoes"][0]["valor"] == "Consulta da Ana" and d["cartoes"][1]["detalhe"] == "vence amanhã"
    assert "semana que vem" not in str(d)  # só o que é de hoje
    assert 2 <= len(d["atalhos"]) <= 4


def test_o_que_ja_venceu_vem_primeiro(dia):
    dia.setattr(contas, "_proximo", lambda c, h: ("2026-12", h - timedelta(days=2)))
    d = hoje.montar()
    assert ids(d)[0] == "pendencia" and d["cartoes"][0]["urgente"] and d["cartoes"][0]["detalhe"] == "venceu há 2 dias"


def test_nunca_passa_de_cinco_e_o_foco_abre_a_fila(dia):
    dia.setattr(hud, "_foco", lambda titulo: {"tarefa": "relatório", "pausa": False, "resta": 1500})
    dia.setattr(atencao, "contexto", lambda: "foco")
    d = hoje.montar()
    assert len(d["cartoes"]) == hoje.MAX_CARTOES and ids(d)[0] == "agora" and d["modo"]["rotulo"] == "Modo Foco"


@pytest.mark.parametrize("estado", [access.GUEST, access.LOCKED])
def test_visita_e_central_travada_so_veem_o_clima(dia, credentials, estado):
    access.reset_for_tests(estado)
    d = hoje.montar()
    assert ids(d) == ["clima"] and not d["atalhos"]
    assert not any(p in str(d) for p in ("Ana", "luz", "mãe"))


def test_modo_familia_mostra_a_casa_sem_nada_pessoal(dia):
    dia.setattr(access, "familia", lambda: "ligada")
    dia.setattr(familia, "para_hud", lambda: {"tipo": "casa", "n": 2, "plano": "pizza · sábado"})
    d = hoje.montar()
    assert ids(d) == ["casa", "clima"] and d["cartoes"][0]["valor"] == "2 na lista"
    assert not any(p in str(d) for p in ("Ana", "luz", "mãe"))


def test_uma_fonte_fora_do_ar_tira_so_o_cartao_dela(dia):
    def cai():
        raise RuntimeError("arquivo com problema")
    dia.setattr(contas, "_load", cai)
    assert ids(hoje.montar()) == ["compromisso", "lembretes", "clima"]


def test_nada_pendente_nao_inventa(dia):
    dia.setattr(hud, "_compromisso_bloco", lambda titulo: None)
    dia.setattr(contas, "_load", lambda: {"contas": []})
    dia.setattr(reminders, "get_reminders", lambda only_pending=True: [])
    assert ids(hoje.montar()) == ["clima"]


def test_a_tela_nao_espera_a_internet(dia):
    pedidos = []
    dia.setattr(hud, "pedir_dados", pedidos.append)
    assert asyncio.run(hoje.para_tela())["acesso"] == "aberto" and pedidos == [{"clima", "compromisso"}]


def test_rota_responde_na_visita_e_nao_com_a_central_travada(isolated_data, credentials):
    from fastapi.testclient import TestClient

    import main

    client = TestClient(main.app)
    access.reset_for_tests(access.GUEST)
    assert client.get("/api/hoje").json()["acesso"] == "visita"
    access.reset_for_tests(access.LOCKED)
    assert client.get("/api/hoje").status_code in {401, 403, 423}


def _frases():
    """Tudo o que a tela Hoje e o menu mandam ao tocar."""
    menu = (Path(__file__).parents[2] / "frontend/src/utils/menu.js").read_text(encoding="utf-8")
    controles = (Path(__file__).parents[2] / "frontend/src/utils/controls.js").read_text(encoding="utf-8")
    fonte = Path(hoje.__file__).read_text(encoding="utf-8")
    todas = [p for itens in (*hoje.ATALHOS.values(), hoje.LIVRE, hoje.CASA, hoje.FA) for _r, p in itens]
    todas += [p.format(time="Palmeiras") for _r, p in hoje.TORCEDOR] + re.findall(r'pedir="([^"]+)"', fonte)
    todas += re.findall(r'"(quais [^"]+\?)"', fonte) + re.findall(r'send\("([^"]+)"\)', menu) + re.findall(r'cmd: "([^"]+)"', controles)
    return sorted(set(todas))


def _motor_antigo(frase):
    """A frase é de uma função anterior às skills? Reconhece sem executar: quem mexe no PC foi trocado no teste."""
    from core import turns
    from modules import briefing_topics, tools, water

    n = _norm(frase)
    return bool(turns.JARVIS_LOCK_CMD.fullmatch(n) or briefing_topics.match(n) or water.parse_water_command(frase)
                or n in {"resumo", "timer de 5 minutos"} or asyncio.run(tools.run(frase)))


def test_toda_frase_dos_atalhos_e_do_menu_existe(real_skills, monkeypatch):
    """Nenhum botão pode cair na IA sem querer: ou é uma habilidade, ou uma função local, ou está na lista do fim."""
    from modules import protocols, spotify, system_control

    async def pedir(*a, **k):
        return "rotina"
    monkeypatch.setattr(protocols, "pedir", pedir)
    for nome in ("play", "pause", "next_track", "search_and_play"):
        monkeypatch.setattr(spotify, nome, lambda *a, **k: "ok")
    for nome in ("_set_mute", "_set_volume", "_set_brightness"):
        monkeypatch.setattr(system_control, nome, lambda *a, **k: True)
    monkeypatch.setattr(system_control, "_get_volume", lambda: 50)
    monkeypatch.setattr("modules.tools._fetch_weather", lambda cidade: None)
    frases = _frases()
    assert len(frases) > 30
    soltas = [f for f in frases if not registry.match(_norm(f), f) and not _motor_antigo(f)]
    # "marca isso" só vale com a partida em andamento, que é quando o botão aparece; as indicações são da IA de propósito
    assert soltas == ["marca isso", "me indica um filme para hoje", "me indica uma série boa"]


def test_lembrete_vencido_de_outro_dia_diz_a_data(dia):
    agora = datetime.now()
    ontem, antes = (agora - timedelta(days=1)).replace(hour=21, minute=0), (agora - timedelta(days=5)).replace(hour=9, minute=30)
    lista = [{"texto": "Regar", "data_hora": ontem.isoformat()}, {"texto": "Pagar", "data_hora": antes.isoformat()}]
    dia.setattr(reminders, "get_reminders", lambda only_pending=True: lista)
    c = next(c for c in hoje.montar()["cartoes"] if c["id"] == "lembretes")
    assert c["titulo"] == "Lembrete vencido" and c["valor"] == "Regar" and c["detalhe"] == "venceu ontem, às 21:00 · e mais 1"
    assert c["linhas"][1] == f"Venceu {antes:%d/%m}, às 09:30 · Pagar"
    lista.append({"texto": "Ligar", "data_hora": agora.replace(hour=23, minute=0).isoformat()})
    c = next(c for c in hoje.montar()["cartoes"] if c["id"] == "lembretes")
    assert (c["titulo"], c["valor"], c["detalhe"]) == ("Lembretes de hoje", "Ligar", "às 23:00 · 2 vencidos")


def test_fonte_que_parou_de_responder_diz_de_quando_e(dia):
    dia.setattr(hud, "lido_em", lambda nome: datetime(2025, 12, 23, 14, 32).timestamp() if nome == "clima" else 0.0)
    velhos = {c["id"]: c["velho"] for c in hoje.montar()["cartoes"]}
    assert velhos["clima"] == "Não atualizou desde 23/12 14:32" and not velhos["compromisso"]  # outro dia: diz a data
    agora = datetime.now().replace(second=0, microsecond=0)
    dia.setattr(hud, "lido_em", lambda nome: agora.timestamp() if nome == "clima" else 0.0)
    assert {c["id"]: c["velho"] for c in hoje.montar()["cartoes"]}["clima"] == f"Não atualizou desde {agora:%H:%M}"


def test_lido_em_so_acusa_depois_do_prazo(monkeypatch):
    monkeypatch.setattr(hud, "_cache", {"clima": {"ts": time.time() - 60}, "compromisso": {"ts": time.time() - 600}, "placar": {"ts": 0.0}})
    assert not hud.lido_em("clima") and hud.lido_em("compromisso") and not hud.lido_em("placar") and not hud.lido_em("nada")


def test_atalhos_do_modo_fa_e_do_torcedor(dia, isolated_data):
    from modules import prefs

    prefs.update(fan_mode_enabled=True, fan_team="palmeiras")
    assert hoje.montar()["atalhos"][0]["pedir"] == "escalação do Palmeiras"
    prefs.update(modo_fa={"ativo": True})
    assert [a["pedir"] for a in hoje.montar()["atalhos"]][:2] == ["quanto falta para a sessão?", "checklist da sessão"]
    dia.setattr(atencao, "contexto", lambda: "gamer")
    assert hoje.montar()["atalhos"][0]["pedir"] == "sai do modo gamer"  # o que está em andamento vem antes


def test_outro_perfil_liberado_nao_ve_nada_do_dono(real_skills, isolated_data, monkeypatch):
    """Com os arquivos de verdade (temporários): conta, lembrete, agenda, foco e timer do dono somem na troca."""
    from modules import focus, profiles, tools

    em = datetime.now() + timedelta(hours=1)
    contas._save({"contas": [{"id": "1", "nome": "luz do dono", "dia": em.day, "valor": 10, "pagas": []}]})
    monkeypatch.setattr(contas, "_proximo", lambda c, h: ("2026-12", h))
    reminders.add_reminder("Exame do dono", em.replace(hour=23, minute=59))
    hud._cache["compromisso"] = {"ts": time.time(), "tentou": time.time(), "valor": {"titulo": "Consulta do dono", "em": em.timestamp()}}  # noqa: SLF001
    monkeypatch.setattr(focus.session, "active", True)
    monkeypatch.setattr(focus.session, "tarefa", "relatório do dono")
    monkeypatch.setattr(focus.session, "perfil", profiles.OWNER_ID)
    monkeypatch.setattr(tools, "get_active_timers_list", lambda: [{"seconds_left": 60, "label": "remédio do dono", "perfil": "dono", "paused": False}])
    access.reset_for_tests(access.UNLOCKED)
    assert str(hoje.montar()).count("do dono") >= 4
    profiles._save({"profiles": {"dono": {"name": ""}, "lara": {"name": "Lara"}}})  # noqa: SLF001
    (profiles.PROFILES_DIR / "lara").mkdir(parents=True)
    try:
        assert profiles.activate("lara") == "lara"
        assert "do dono" not in str(hoje.montar())
        monkeypatch.setattr(focus.session, "active", False)
        assert "do dono" not in str(hoje.montar())  # sem o foco, o timer
    finally:
        profiles.activate_owner()


def test_dia_do_vencimento():
    h = date(2026, 12, 23)
    assert [hoje._dia(h + timedelta(days=n), h) for n in (-1, 0, 1, 3)] == ["venceu ontem", "vence hoje", "vence amanhã", "vence em 3 dias"]  # noqa: SLF001
