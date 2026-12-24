"""V9.6.3: páginas Memória e Fontes de dados: estado de verdade, impacto claro, apagar com prévia e nada privado para quem não é dono."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import main
from modules import access, email_triage, fontes, google_calendar, perfil_vivo, profiles, servicos, spotify
from modules import autodiagnostico as ad

run = asyncio.run
SEGREDO = "HTTPSConnectionPool(host='x'): 401 Unauthorized token=abc123"


@pytest.fixture
def cliente(isolated_data):
    access.reset_for_tests(access.UNLOCKED)
    servicos.ESTADO.clear()
    yield TestClient(main.app)
    servicos.ESTADO.clear()
    access.reset_for_tests(access.UNLOCKED)


@pytest.fixture
def pecas(monkeypatch, cliente):
    """As peças do autodiagnóstico, sem tocar a rede. pecas["agenda"] = None: não conectada."""
    estado = {i: ad.item(i, i, ad.OK, "respondendo") for i in ("internet", "ia", "voz", "agenda", "spotify", "nuvem", "backup")}
    for i in estado:
        async def ver(_ativo, i=i):
            return estado[i]
        monkeypatch.setattr(ad, f"ver_{i}", ver)
    monkeypatch.setattr(email_triage, "conectado", lambda: True)
    return estado


def fonte(ident, ativo=False):
    return next((f for f in run(fontes.listar(ativo)) if f["id"] == ident), None)


# ------------------------------------------------------------------ fontes
def test_nada_e_dito_conectado_sem_ter_respondido(pecas):
    f = fonte("clima")
    assert f["estado"] == ad.NAO_SEI and "ainda não usei" in f["detalhe"] and f["conferido"] == ""
    servicos.anotar("clima")
    assert fonte("clima")["estado"] == ad.OK and fonte("clima")["conferido"]


def test_fonte_caida_diz_o_impacto_sem_erro_tecnico(pecas):
    servicos.anotar("email", RuntimeError(SEGREDO))
    f = fonte("email")
    assert f["estado"] == ad.FORA and f["detalhe"] == "o acesso foi recusado"
    assert f["impacto"].startswith("Sem ele eu não aviso de e-mail importante")
    assert "abc123" not in json.dumps(run(fontes.listar())) and "HTTPS" not in json.dumps(run(fontes.listar()))


def test_causa_desconhecida_e_dita_assim(pecas):
    servicos.anotar("noticias", RuntimeError("xyz"))
    assert "não sei o motivo" in fonte("noticias")["detalhe"]


def test_sem_internet_a_causa_e_uma_so(pecas):
    pecas["internet"] = ad.item("internet", "Internet", ad.FORA, "sem conexão")
    pecas["ia"] = ad.item("ia", "IA", ad.FORA, "não consegui conectar")
    assert fonte("ia")["detalhe"] == "o PC está sem internet"
    lista = run(fontes.listar())
    assert lista[0]["estado"] == ad.FORA and fontes.resumo(lista).startswith("2 fontes precisam de atenção")


def test_toda_fonte_explica_uso_e_impacto(pecas):
    for f in run(fontes.listar()):
        assert f["uso"] and f["impacto"].startswith("Sem ") and f["grupo"] in {"Base", "Seus dados", "Mundo"}


def test_nao_conectada_oferece_conectar(pecas):
    pecas["agenda"] = None
    f = fonte("agenda")
    assert f["estado"] == fontes.DESLIGADA and f["conectar"] == "agenda"
    assert fonte("spotify")["conectar"] == ""  # já responde


def test_conferir_agora_testa_de_verdade(pecas, monkeypatch):
    def cai():
        raise TimeoutError("timed out")
    for nome in ("_clima", "_noticias", "_cotacoes"):
        monkeypatch.setattr(fontes, nome, lambda: None)
    monkeypatch.setattr(fontes, "_entrar_no_email", cai)
    assert fonte("clima", True)["estado"] == ad.OK
    assert fonte("email", True)["detalhe"] == "demorou demais para responder"


def test_o_uso_de_verdade_anota(monkeypatch, cliente):
    from services import http_client, quotes

    monkeypatch.setattr(http_client, "get_json", lambda *a, **k: {"USDBRL": {}})
    quotes.fetch_rates()
    assert servicos.ultimo("cotacoes", 60)["funcionou"]

    def recusa(*a, **k):
        raise OSError("getaddrinfo failed")
    monkeypatch.setattr(email_triage.imaplib, "IMAP4_SSL", recusa)
    with pytest.raises(OSError), email_triage.conectar():
        pass
    assert servicos.ultimo("email", 60)["motivo"] == "não consegui conectar"


def test_erro_depois_de_entrar_nao_culpa_a_conexao(monkeypatch, cliente):
    monkeypatch.setattr(email_triage.imaplib, "IMAP4_SSL", lambda *a, **k: SimpleNamespace(login=lambda *a: None, logout=lambda: None))
    with pytest.raises(ValueError), email_triage.conectar():
        raise ValueError("cabeçalho estranho")
    assert servicos.ultimo("email", 60)["funcionou"]


def test_outro_perfil_nao_ve_as_fontes_do_dono(pecas, monkeypatch):
    monkeypatch.setattr(profiles, "is_owner_active", lambda: False)
    ids = {f["id"] for f in run(fontes.listar())}
    assert not ids & {"email", "nuvem", "backup"} and "clima" in ids


def test_rota_das_fontes(pecas, cliente):
    d = cliente.get("/api/datasources").json()
    assert d["resumo"] and {"agenda", "email", "spotify", "backup", "ia"} <= {f["id"] for f in d["sources"]}


# ------------------------------------------------------------------ memória
def guarda(texto, privada=False):
    fato, _ = perfil_vivo.add(texto, how="tela")
    if privada:
        perfil_vivo.ajustar(fato["id"], privada=True)
    return fato["id"]


def fatos(d):
    return [f for g in d["grupos"] for f in g["fatos"]]


def test_a_pagina_mostra_fonte_validade_e_sensibilidade(cliente):
    i = guarda("Prefere café sem açúcar")
    cliente.patch(f"/api/perfil/{i}/ajustes", json={"validade": {"tipo": "ate", "data": "2020-01-01"}})
    f = fatos(cliente.get("/api/perfil").json())[0]
    assert f["origem"]["como"] == "tela" and f["vencida"] is True and "privada" in f


def test_corrigir_pela_tela(cliente):
    i = guarda("Treina às 19h")
    d = cliente.patch(f"/api/perfil/{i}", json={"texto": "Treina às 20h"}).json()
    assert [f["texto"] for f in fatos(d)] == ["Treina às 20h"]


def test_apaga_exatamente_o_que_a_previa_mostrou(cliente):
    a, b, _c = guarda("Gosta de sushi"), guarda("Torce para o Palmeiras"), guarda("Mora em São Paulo")
    d = cliente.post("/api/perfil/apagar-lote", json={"ids": [a, b], "confirmar": 2}).json()
    assert d["apagadas"] == 2 and [f["texto"] for f in fatos(d)] == ["Mora em São Paulo"]


@pytest.mark.parametrize("confirmar,extra,codigo", [(0, [], 400), (3, [], 400), (2, ["sumiu"], 409)])
def test_sem_confirmar_ou_com_a_lista_mudada_nada_sai(cliente, confirmar, extra, codigo):
    ids = [guarda("Gosta de sushi"), *(extra or [guarda("Torce para o Palmeiras")])]
    antes = len(perfil_vivo.facts())
    assert cliente.post("/api/perfil/apagar-lote", json={"ids": ids, "confirmar": confirmar}).status_code == codigo
    assert len(perfil_vivo.facts()) == antes


def test_privada_nao_vai_para_o_widget(cliente):
    guarda("Prefere café sem açúcar")
    guarda("Faz terapia na quinta", privada=True)
    texto = cliente.get("/api/memory").text
    assert "café" in texto and "terapia" not in texto
    assert "terapia" not in cliente.post("/api/memory", json={"text": "Gosta de sushi"}).text


@pytest.mark.parametrize("estado", [access.GUEST, access.LOCKED])
def test_visita_e_central_travada_nao_abrem_nada(cliente, credentials, estado):
    i = guarda("Faz terapia na quinta", privada=True)
    access.reset_for_tests(estado)
    for r in (cliente.get("/api/perfil"), cliente.get("/api/memory"), cliente.get("/api/datasources"),
              cliente.post("/api/perfil/apagar-lote", json={"ids": [i], "confirmar": 1})):
        assert r.status_code in (401, 403) and "terapia" not in r.text
    assert perfil_vivo.facts()


def test_cada_perfil_so_ve_a_propria_memoria():
    assert ("perfil_vivo", "_PATH", "perfil_vivo.json") in profiles.PERSONAL_FILES
    assert google_calendar and spotify  # os tokens também são por pessoa
    assert {"google_calendar", "spotify"} <= {m for m, *_ in profiles.PERSONAL_FILES}


@pytest.mark.parametrize("erro,motivo", [("SSLError", "não consegui conectar"), ("ReadTimeout", "demorou demais para responder")])
def test_endereco_secreto_da_agenda_nao_vai_para_o_registro(monkeypatch, erro, motivo):
    import traceback

    import requests
    from modules import calendar_hub

    url = "https://calendar.example/ical/private-SEGREDO/basic.ics"

    def cai(*a, **k):
        raise getattr(requests.exceptions, erro)(f"Max retries exceeded with url: {url}")
    monkeypatch.setattr(calendar_hub.requests, "get", cai)
    with pytest.raises(requests.RequestException) as e:
        calendar_hub._fetch(url, force=True)
    assert "SEGREDO" not in "".join(traceback.format_exception(e.value)) and servicos.classificar(e.value)[0] == motivo
