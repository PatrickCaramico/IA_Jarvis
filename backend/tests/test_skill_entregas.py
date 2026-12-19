"""V9.6.3: entregas — anotar o código dos Correios, listar, abrir o rastreio oficial, "chegou" e lembretes."""
import asyncio
from datetime import datetime, timedelta

import pytest

from core import safe_io
from core.skills import router
from skills import entregas as en

COD = "AA123456785BR"  # dígito verificador certo (5)


def say(phrase):
    return asyncio.run(router.try_fast_path(phrase))


@pytest.fixture
def clip(monkeypatch):
    from skills import clipboard_ai

    got = []
    monkeypatch.setattr(clipboard_ai, "write_clipboard", lambda t: got.append(t) or True)
    return got


@pytest.mark.parametrize("cod,ok", [(COD, True), ("AA123456786BR", False), ("AA12345678BR", False), ("1234", False)])
def test_digito_verificador(cod, ok):
    assert en.codigo_valido(cod) is ok


@pytest.mark.parametrize("frase,esperado", [
    ("rastreia o código AA123456785BR, é o fone", {"codigo": COD, "nome": "fone"}),
    ("anota a encomenda AA 123 456 785 BR do fone de ouvido", {"codigo": COD, "nome": "fone de ouvido"}),
    ("rastreia AA123456785BR", {"codigo": COD, "nome": ""}),
    ("minha encomenda do tênis é AA123456785BR", {"codigo": COD, "nome": "tênis"}),
])
def test_anotar_reconhece(frase, esperado):
    assert en.parse_anotar(router._norm(frase), frase) == esperado


def test_fluxo(real_skills, clip):
    r = say("rastreia o código AA123456785BR, é o fone")
    assert r.speech.startswith("Anotado, senhor: encomenda do fone.")
    assert say("rastreia o código AA123456785BR").speech.startswith("Já estou de olho nessa, senhor: fone.")
    r = say("minhas encomendas")
    assert r.speech == "A caminho: fone, há 0 dias."
    r = say("onde está o fone?")
    assert r.url == en.URL.format(codigo=COD) and clip == [COD]
    assert r.speech.startswith("Abrindo o rastreio dos Correios: fone")
    r = say("chegou o fone")
    assert r.speech == "Que bom, senhor. Marquei fone como entregue."
    assert say("minhas encomendas").speech.startswith("Nenhuma encomenda a caminho")


def test_codigo_errado_pela_voz(real_skills):
    r = say("rastreia o código AA123456786BR")
    assert r.ok is False and "não confere" in r.speech
    assert not safe_io.read_json(en._PATH)["itens"] if en._PATH.exists() else True


def test_nao_rouba_outras_frases(real_skills):
    say("rastreia o código AA123456785BR, é o fone")
    for frase in ("onde está o controle?", "chegou a hora", "cheguei", "recebi um email"):
        r = say(frase)
        assert r is None or "encomenda" not in r.speech.lower() and "Correios" not in r.speech


def test_esquecer_pergunta_antes(real_skills):
    say("rastreia o código AA123456785BR, é o fone")
    r = say("esquece a encomenda do fone")
    assert "Diga sim" in r.speech
    assert len(safe_io.read_json(en._PATH)["itens"]) == 1


def _item(dias, **extra):
    return {"codigo": COD, "nome": "fone", "avisados": [],
            "criado_em": (datetime(2026, 12, 18, 10) - timedelta(days=dias)).isoformat(timespec="minutes"), **extra}


@pytest.mark.parametrize("dias,marco", [(14, None), (15, "15"), (20, "15"), (30, "30")])
def test_lembrete_parada(dias, marco):
    got = en.avisos_devidos({"itens": [_item(dias)]}, datetime(2026, 12, 18, 10))
    assert [g[1] for g in got] == ([marco] if marco else [])


def test_lembrete_uma_vez_e_nao_de_noite():
    agora = datetime(2026, 12, 18, 10)
    assert en.avisos_devidos({"itens": [_item(16, avisados=["15"])]}, agora) == []
    assert en.avisos_devidos({"itens": [_item(16)]}, agora.replace(hour=22)) == []
    assert en.avisos_devidos({"itens": [_item(40, chegou_em="2026-12-10T10:00")]}, agora) == []


def test_entregue_some_depois_de_30_dias():
    velho = _item(60, chegou_em=(datetime.now() - timedelta(days=31)).isoformat(timespec="minutes"))
    novo = _item(5)
    en._save({"itens": [velho, novo]})
    assert len(safe_io.read_json(en._PATH)["itens"]) == 1


def test_servico(monkeypatch):
    from core import watchers

    monkeypatch.setattr(en, "AVISO_HORAS", (0, 24))
    item = _item(0)
    item["criado_em"] = (datetime.now() - timedelta(days=16)).isoformat(timespec="minutes")
    safe_io.write_json(en._PATH, {"itens": [item]})
    falas = []

    async def deliver(kind, text):
        falas.append(text)

    async def sleep(_s):
        raise asyncio.CancelledError

    monkeypatch.setattr(watchers, "deliver_alert", deliver)
    monkeypatch.setattr(en.asyncio, "sleep", sleep)
    for _ in range(2):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(en.lembretes_entregas())
    assert len(falas) == 1 and falas[0].startswith("Senhor, fone está a caminho há 16 dias.")
