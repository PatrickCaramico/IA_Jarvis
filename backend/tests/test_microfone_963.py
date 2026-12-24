"""V9.6.3: o microfone começa fechado, só abre para o nome ou o botão, e a tela mostra o estado de verdade."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from core import confirm, runtime, watchers
from core.skills import registry, router
from modules import access, autodiagnostico, ligar_desligar, microfone, modo_gamer, palavra_jarvis, prefs


@pytest.fixture
def telas(monkeypatch):
    enviados, avisos = [], []

    async def broadcast(ev):
        enviados.append(ev)

    async def alerta(tipo, texto, **k):
        avisos.append((tipo, texto))
        return "tela"

    monkeypatch.setattr(runtime.manager, "broadcast", broadcast)
    monkeypatch.setattr(watchers, "deliver_alert", alerta)
    return {"enviados": enviados, "avisos": avisos}


# ------------------------------------------------------------------ estado honesto
def test_estado_segue_o_ouvido_e_nao_a_preferencia():
    assert microfone.situacao("botao", 0)["estado"] == "desligado"
    assert microfone.situacao("palavra", 0)["estado"] == "erro"  # espera ligada e ninguém ouvindo: não diz "em espera"
    microfone.relatar("espera", agora=10)
    assert microfone.situacao("palavra", 11)["estado"] == "espera"
    assert microfone.situacao("botao", 11)["estado"] == "desligado"
    microfone.relatar("ouvindo", agora=12)
    assert microfone.situacao("botao", 13)["estado"] == "ouvindo"  # pelo botão, com a espera desligada
    microfone.relatar("fechado", agora=14)
    assert microfone.situacao("palavra", 15)["estado"] == "desligado"
    microfone.relatar("pausado", "jogo", agora=16)
    s = microfone.situacao("palavra", 17)
    assert s["estado"] == "pausado" and s["motivo"] == "durante o jogo"
    assert microfone.situacao("palavra", 100)["estado"] == "erro"  # parou de dar notícia


def test_erro_sem_motivo_conhecido_diz_que_nao_sabe():
    microfone.relatar("erro", "qualquer coisa", agora=1)
    assert "não sei o motivo" in microfone.situacao("palavra", 2)["motivo"]


def test_avisa_uma_vez_por_problema(telas, monkeypatch):
    prefs.update(mic_mode="palavra")
    relogio = {"t": 1000.0}
    monkeypatch.setattr(microfone.time, "monotonic", lambda: relogio["t"])

    def passo(estado, motivo="", s=5):
        relogio["t"] += s
        microfone.relatar(estado, motivo)
        asyncio.run(microfone.avisar_telas())

    for _ in range(10):
        passo("erro", "desconectado")
    for _ in range(3):  # vai e volta: ainda é o mesmo problema
        passo("espera")
        passo("erro", "desconectado")
    assert len(telas["avisos"]) == 1 and telas["avisos"][0][0] == "microfone"
    for _ in range(15):
        passo("espera")
    passo("erro", "ocupado")
    assert len(telas["avisos"]) == 2


def test_microfone_desligado_nao_gera_aviso(telas):
    prefs.update(mic_mode="botao")
    asyncio.run(microfone.avisar_telas())
    assert not telas["avisos"] and telas["enviados"][0]["estado"] == "desligado"


def test_autodiagnostico_diz_estado_e_peso():
    prefs.update(mic_mode="palavra")
    for t in range(4):
        microfone.relatar("espera", cpu=3.0, agora=microfone.time.monotonic() - 4 + t)
    item = asyncio.run(autodiagnostico.ver_escuta(False))
    assert item["status"] == autodiagnostico.OK and "3%" in item["detalhe"]
    for t in range(4):
        microfone.relatar("espera", cpu=95.0, agora=microfone.time.monotonic() - 4 + t)
    item = asyncio.run(autodiagnostico.ver_escuta(False))
    assert item["status"] == autodiagnostico.ATENCAO and "pesado" in item["detalhe"]
    microfone.relatar("erro", "ocupado")
    assert "em uso" in asyncio.run(autodiagnostico.ver_escuta(False))["detalhe"]


# ------------------------------------------------------------------ começa fechado e não volta sozinho
def test_entrada_nova_no_windows_fecha_e_religar_no_meio_do_dia_nao(monkeypatch):
    monkeypatch.setattr(ligar_desligar, "ler_marca", lambda: {"chave": "dia1"})
    prefs.update(mic_mode="palavra")
    assert asyncio.run(microfone.ao_subir()) and palavra_jarvis.mode() == "botao"
    prefs.update(mic_mode="palavra")
    assert not asyncio.run(microfone.ao_subir()) and palavra_jarvis.mode() == "palavra"
    monkeypatch.setattr(ligar_desligar, "ler_marca", lambda: {"chave": "dia2"})
    assert asyncio.run(microfone.ao_subir()) and palavra_jarvis.mode() == "botao"


@pytest.mark.parametrize("frase, skill", [
    ("jarvis desliga o microfone", "parar_de_ouvir"), ("para de ouvir", "parar_de_ouvir"), ("para de me ouvir", "parar_de_ouvir"),
    ("desliga o microfone por favor", "parar_de_ouvir"), ("liga o microfone", "modo_microfone"), ("me espera chamar", "modo_microfone"),
    ("so me ouca quando eu chamar jarvis", "modo_microfone"), ("como esta o microfone", "estado_microfone"),
    ("testa o microfone", "testar_microfone"), ("microfone ta ligado", "testar_microfone"),
])
def test_frases(real_skills, frase, skill):
    assert registry.match(frase, frase)[0].name == skill


@pytest.mark.parametrize("frase", ["para de ouvir musica", "desliga a luz", "liga a musica", "espera um pouco"])
def test_frases_que_nao_sao_do_microfone(real_skills, frase):
    achou = registry.match(frase, frase)
    assert achou is None or achou[0].name not in ("parar_de_ouvir", "modo_microfone", "estado_microfone")


def test_desligar_e_ligar_por_pedido(real_skills, telas):
    prefs.update(mic_mode="palavra")
    r = asyncio.run(router.try_fast_path("Jarvis, desliga o microfone"))
    assert "desligado" in r.speech and palavra_jarvis.mode() == "botao"
    assert microfone._ordem["tipo"] == "modo"  # o ouvido fecha já
    r = asyncio.run(router.try_fast_path("liga o microfone"))
    assert palavra_jarvis.mode() == "palavra" and "ainda não ouço" in r.speech  # o ouvido não está rodando: não finge


# ------------------------------------------------------------------ falar pelo botão
def test_falar_com_a_espera_desligada_entrega_so_para_quem_pediu(telas):
    async def cena():
        microfone.relatar("fechado")
        fala = microfone.falar()
        o = await microfone.ordem(0, 0.1)
        assert o["tipo"] == "falar" and o["id"] == fala
        microfone.evento(fala, "ouvindo")
        microfone.evento(fala, "parcial", "que")
        microfone.evento(fala, "parcial", "que horas")
        microfone.evento(fala, "texto", "que horas são", 0.9)
        microfone.evento(fala, "fim")
        assert (await microfone.eventos("outro numero", 0.1))["eventos"] == []
        r = await microfone.eventos(fala, 0.1)
        assert [e["tipo"] for e in r["eventos"]] == ["ouvindo", "parcial", "texto", "fim"] and r["fim"]
        assert microfone._fala["eventos"] == []  # lido, sai da memória

    asyncio.run(cena())
    assert not telas["enviados"]


def test_cancelar_joga_fora_o_que_chegar_depois():
    microfone.relatar("fechado")
    fala = microfone.falar()
    assert microfone.parar(fala, descartar=True)
    assert not microfone.evento(fala, "texto", "conversa da sala")
    assert not any(e["texto"] for e in microfone._fala["eventos"])


def test_sem_ouvido_o_botao_explica_e_nao_usa_outro_servico():
    with pytest.raises(RuntimeError, match="não está rodando"):
        microfone.falar()


def test_espera_longa_acorda_na_hora():
    async def cena():
        microfone.relatar("fechado")
        t = asyncio.create_task(microfone.ordem(0, 5))
        await asyncio.sleep(0.02)
        microfone.reconferir()
        return await asyncio.wait_for(t, 1)

    assert asyncio.run(cena())["tipo"] == "modo"


def test_so_este_pc_abre_o_microfone(monkeypatch):
    import main

    with_proxy = {"x-forwarded-for": "8.8.8.8", "X-Jarvis-Token": runtime.ACCESS_TOKEN}
    client = TestClient(main.app)
    for metodo, rota in (("post", "falar"), ("get", "ordem"), ("get", "eventos?id=x")):
        assert getattr(client, metodo)(f"/api/voice/mic/{rota}", headers=with_proxy).status_code in (401, 403)
    for metodo, rota in (("GET", "/api/voice/mic"), ("POST", "/api/voice/mic/falar"), ("POST", "/api/voice/mic/ouvido")):
        assert access.is_allowed(metodo, rota, access.LOCKED)


# ------------------------------------------------------------------ chamado falso, confirmação e Modo Gamer
def test_chamado_falso_fecha_calado_e_nao_confirma_nada(telas):
    confirm.offer("skill", {"name": "x", "args": {}, "message": "apagar"})
    asyncio.run(palavra_jarvis.on_wake(False, 0.9))
    asyncio.run(palavra_jarvis.on_end("silencio"))
    assert confirm.pending()
    assert "text" not in json.dumps(telas["enviados"]) and not telas["avisos"]


def test_sim_mal_ouvido_pelo_botao_nao_confirma():
    acao = {"kind": "skill", "pergunta": "Apago?", "dita": True, "expires": 0}
    for conf, vale in ((0.3, False), (None, False), (0.95, True)):
        marca = palavra_jarvis.VOZ.set({"nome": True, "conf": conf, "som": False})
        try:
            assert (confirm._duvida(dict(acao)) is None) is vale
        finally:
            palavra_jarvis.VOZ.reset(marca)
    assert confirm._duvida(dict(acao)) is None  # digitado ou no botão: como antes


def test_modo_gamer_sem_bipe(monkeypatch):
    monkeypatch.setattr(modo_gamer, "ligado", lambda: True)
    assert asyncio.run(palavra_jarvis.state())["discreto"] is True


# ------------------------------------------------------------------ teste guiado
def test_teste_guiado_conta_e_sugere_sem_guardar_texto(telas, monkeypatch):
    relogio = {"t": 500.0}
    monkeypatch.setattr(palavra_jarvis.time, "monotonic", lambda: relogio["t"])
    prefs.update(mic_mode="botao")
    palavra_jarvis.start_test()
    st = palavra_jarvis.test_status()
    assert st["ativo"] and st["passo"] is None  # preparando: o microfone ainda não abriu
    assert asyncio.run(palavra_jarvis.state())["mode"] == "palavra"
    microfone.relatar("espera")
    for passo in range(5):
        assert palavra_jarvis.test_status()["passo"] == passo
        if passo in (0, 1, 2, 3):
            assert asyncio.run(palavra_jarvis.on_wake(False, 0.8))["test"]
        relogio["t"] += palavra_jarvis.PASSO_S
        microfone.relatar("espera")
    st = palavra_jarvis.test_status()
    assert not st["ativo"] and [r["ouvi"] for r in st["resultados"]] == [True, True, True, True, False]
    assert st["sugestao"] == "baixa"
    assert asyncio.run(palavra_jarvis.state())["mode"] == "botao"  # acabou: volta a fechar
    assert not telas["enviados"]


def test_teste_guiado_sem_microfone_diz_o_motivo(monkeypatch):
    relogio = {"t": 500.0}
    monkeypatch.setattr(palavra_jarvis.time, "monotonic", lambda: relogio["t"])
    palavra_jarvis.start_test()
    relogio["t"] += palavra_jarvis.PREPARO_S + 1
    st = palavra_jarvis.test_status()
    assert not st["ativo"] and "não está rodando" in st["erro"]


# ------------------------------------------------------------------ botão das telas
def test_botao_da_tela_liga_e_desliga(telas, monkeypatch):
    import main

    cli = TestClient(main.app)
    access.reset_for_tests(access.UNLOCKED)
    assert cli.post("/api/voice/mic/espera", json={"ligada": True}).status_code == 200
    assert prefs.get_all()["mic_mode"] == "palavra" and prefs.get_all()["voice_listener_enabled"] is True
    assert cli.post("/api/voice/mic/espera", json={"ligada": False}).json()["estado"] == "desligado"
    assert prefs.get_all()["mic_mode"] == "botao"
    # central bloqueada: desligar vale, ligar não
    monkeypatch.setattr(access, "effective_state", lambda: access.LOCKED)
    assert cli.post("/api/voice/mic/espera", json={"ligada": False}).status_code == 200
    assert cli.post("/api/voice/mic/espera", json={"ligada": True}).status_code == 403
    assert prefs.get_all()["mic_mode"] == "botao"


def test_hud_e_ilha_levam_o_mesmo_estado():
    import main

    access.reset_for_tests(access.UNLOCKED)
    cli = TestClient(main.app)
    prefs.update(mic_mode="palavra")
    microfone.relatar("espera")
    assert cli.get("/api/desk/island").json()["microfone"]["estado"] == "espera"
    assert cli.get("/api/voice/mic").json()["estado"] == "espera"
    prefs.update(hud_mode="agora")
    assert cli.get("/api/hud").json()["microfone"]["estado"] == "espera"


def test_microfone_e_seguranca_nao_se_misturam(telas):
    """Desligar o microfone não toca em nada da câmera/segurança."""
    prefs.update(mic_mode="botao")
    antes = {k: v for k, v in prefs.get_all().items() if not k.startswith(("mic_", "voice_", "_"))}
    asyncio.run(microfone.mudar_modo("palavra"))
    asyncio.run(microfone.mudar_modo("botao"))
    assert {k: v for k, v in prefs.get_all().items() if not k.startswith(("mic_", "voice_", "_"))} == antes


def test_ao_ligar_nao_avisa_antes_de_o_ouvido_dar_noticia(telas, monkeypatch):
    """O JARVIS religado com a espera ligada: o ouvido leva alguns segundos para falar com ele."""
    prefs.update(mic_mode="palavra")
    relogio = {"t": 5.0}  # PC recém-ligado: o relógio começa pequeno
    monkeypatch.setattr(microfone.time, "monotonic", lambda: relogio["t"])
    asyncio.run(microfone.avisar_telas())
    relogio["t"] += 10
    asyncio.run(microfone.avisar_telas())
    assert telas["avisos"] == []
    relogio["t"] += 20  # continua sem notícia: aí sim, uma vez
    asyncio.run(microfone.avisar_telas())
    asyncio.run(microfone.avisar_telas())
    assert len(telas["avisos"]) == 1 and "não está rodando" in telas["avisos"][0][1]
