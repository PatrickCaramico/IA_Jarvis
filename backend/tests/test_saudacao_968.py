"""V9.6.8: a saudação do desbloqueio: em toda entrada, curta, sem nome, sem repetir e sem segurar a abertura."""
import asyncio
import json
import time

import pytest
from fastapi.testclient import TestClient

import main
from core import session, speech
from modules import access, atencao, device_keys, entry_greeting, face, lock_pin, phrases, prefs
from modules import tts as tts_module

FRASES = phrases.POOLS["unlock_hello"]


@pytest.fixture
def porta(isolated_data, monkeypatch):
    ditas, eventos = [], []

    async def fala(texto, release_busy=True, idle_after=True):
        ditas.append((time.monotonic(), texto))
        session.busy = False

    async def avisa(evento):
        eventos.append(evento)
        return 1

    monkeypatch.setattr(speech, "speak", fala)
    monkeypatch.setattr(tts_module, "stop_playback", lambda: None)
    monkeypatch.setattr(main.manager, "broadcast", avisa)
    monkeypatch.setattr(main.manager, "send_local", avisa)
    monkeypatch.setattr(face, "has_profile", lambda: True)
    monkeypatch.setattr(face, "get_name", lambda: "Patrick")
    monkeypatch.setattr(face, "verify_against_profile",
                        lambda timeout=None, on_frame=None, refs=None, on_stage=None: {"verified": True, "saw_face": True, "score": 0.6})
    monkeypatch.setattr(entry_greeting, "entry_hint", lambda now=None: "")
    monkeypatch.setattr(atencao, "contexto", lambda: "livre")
    lock_pin.set_pin("4821")
    session.busy = False
    return ditas, eventos


def entrar(cliente, jeito):
    access.lock("test")
    session.busy = False
    if jeito == "rosto":
        return cliente.post("/api/auth/verify", json={"mode": "login"}).json()
    if jeito == "digital":
        return cliente.post("/api/auth/device/unlock", json={"secret": "do-aparelho"}).json()
    return cliente.post("/api/auth/pin", json={"pin": "4821"}).json()


@pytest.mark.parametrize("jeito", ["rosto", "pin", "digital"])
def test_cumprimenta_em_toda_entrada_sem_nome_e_sem_repetir(porta, monkeypatch, jeito):
    ditas, _ = porta
    monkeypatch.setattr(device_keys, "verify", lambda s: {"id": "a"} if s == "do-aparelho" else None)
    cliente = TestClient(main.app)
    for _ in range(6):
        resposta = entrar(cliente, jeito)
        assert resposta["verified"] and "Patrick" not in resposta["message"]
    textos = [t for _, t in ditas]
    assert len(textos) == 6 and all(t in FRASES for t in textos)
    assert all(a != b for a, b in zip(textos, textos[1:]))


def test_a_central_abre_antes_da_voz(porta, monkeypatch):
    """A resposta da entrada não espera a fala terminar."""
    cliente = TestClient(main.app)

    async def fala_lenta(texto, release_busy=True, idle_after=True):
        await asyncio.sleep(5)

    monkeypatch.setattr(speech, "speak", fala_lenta)
    inicio = time.monotonic()
    assert entrar(cliente, "pin")["verified"]
    assert time.monotonic() - inicio < 3


def test_desligada_entra_em_silencio(porta):
    ditas, _ = porta
    prefs.update(lock_unlock_greeting="off")
    resposta = entrar(TestClient(main.app), "rosto")
    assert resposta["verified"] and resposta["message"] == "Acesso liberado." and ditas == []


def test_frases_curtas_e_fixas():
    """Fixas para tocarem do cache; o senhor pediu curtas."""
    for f in FRASES:
        assert "{" not in f and len(f) <= 50 and "senhor" in f
        assert tts_module._clean_for_speech(f) in tts_module._preset_phrases


@pytest.mark.parametrize("antes, depois", [("sometimes", "always"), ("off", "off"), (None, "always")])
def test_quem_ja_usava_passa_a_ouvir_e_quem_desligou_nao(isolated_data, antes, depois):
    dados = {"lock_unlock_greeting": antes} if antes else {}
    prefs._SETTINGS_PATH.write_text(json.dumps(dados), encoding="utf-8")
    assert prefs.get_all()["lock_unlock_greeting"] == depois
    prefs.update(lock_unlock_greeting="sometimes")  # escolheu depois: vale a escolha
    assert prefs.get_all()["lock_unlock_greeting"] == "sometimes"


def test_grava_as_frases_antes_da_primeira_entrada(monkeypatch, tmp_path):
    monkeypatch.setattr(tts_module, "CACHE_DIR", tmp_path)
    pedidas = []

    async def falsa(texto, caminho, volume):
        pedidas.append(texto)
        with open(caminho, "wb") as f:
            f.write(b"mp3")

    monkeypatch.setattr(tts_module, "_synthesize_remote", falsa)
    monkeypatch.setattr("modules.rede.fora_recente", lambda: False)
    monkeypatch.setattr(tts_module, "_memory_cache", {})
    assert asyncio.run(tts_module.adiantar(FRASES, espera=0)) == len(FRASES)
    assert asyncio.run(tts_module.adiantar(FRASES, espera=0)) == 0  # já estão no disco
    assert len(pedidas) == len(FRASES)


@pytest.mark.parametrize("onde", ["gamer", "estudio", "silencio", "foco", "partida", "jogo", "visita"])
def test_fora_de_hora_so_o_aviso_de_seguranca_e_dito(porta, monkeypatch, onde):
    from routes import access as rota

    ditas, eventos = porta
    monkeypatch.setattr(atencao, "contexto", lambda: onde if onde != "visita" else "livre")
    if onde == "visita":
        monkeypatch.setattr("modules.diario_saude.com_visita", lambda: True)
    entrar(TestClient(main.app), "pin")
    assert ditas == [] and not session.busy and eventos[-1] == {"type": "state", "state": "idle"}
    monkeypatch.setattr(rota, "_resumo_da_volta", lambda: " Houve 1 tentativa.")
    entrar(TestClient(main.app), "pin")
    assert [t for _, t in ditas] == ["Houve 1 tentativa."]


def test_reverificacao_tambem_nao_diz_o_nome(porta):
    ditas, _ = porta
    cliente = TestClient(main.app)
    entrar(cliente, "pin")
    ditas.clear()
    r = cliente.post("/api/auth/verify", json={"mode": "recheck"}).json()
    assert r["verified"] and r["message"] == "Identidade confirmada." and "Patrick" not in "".join(t for _, t in ditas)


def test_uma_falha_de_rede_nao_impede_as_outras_e_vale_dia_e_noite(monkeypatch, tmp_path):
    monkeypatch.setattr(tts_module, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(tts_module, "ADIANTAR_DE_NOVO_S", (0.0,))
    pedidas = []

    async def falsa(texto, caminho, volume):
        pedidas.append((texto, volume))
        if len(pedidas) == 2:
            raise OSError("sem rede")
        with open(caminho, "wb") as f:
            f.write(b"mp3")

    monkeypatch.setattr(tts_module, "_synthesize_remote", falsa)
    volumes = speech.volumes_da_saudacao()
    total = len(FRASES) * len(volumes)
    assert asyncio.run(tts_module.adiantar(FRASES, espera=0, volumes=volumes)) == total
    assert len(pedidas) == total + 1 and pedidas[-1] == pedidas[1]  # só a que falhou, de novo
    assert speech.SUSSURRO in volumes and total < tts_module.CACHE_MAX_FILES


@pytest.mark.parametrize("saudacao,falas", [(True, []), (False, ["Não reconheci você. Quer tentar de novo?"])])
def test_fora_de_hora_so_o_cumprimento_cala(monkeypatch, saudacao, falas):
    """A resposta a quem clicou para entrar não é cortesia: com a central travada ela também precisa sair."""
    import asyncio

    from core import speech
    from modules import entry_greeting
    from routes import access as rota

    ditas = []

    async def fala(texto, **_k):
        ditas.append(texto)
        return True

    monkeypatch.setattr(speech, "speak", fala)
    monkeypatch.setattr(entry_greeting, "cabe_saudar", lambda: False)
    asyncio.run(rota._falar_entrada("Não reconheci você. Quer tentar de novo?", saudacao=saudacao))
    assert ditas == falas
