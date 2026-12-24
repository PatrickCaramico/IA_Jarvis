"""V9.6.3 (mobile, revisão dos PRs 252 a 254): privacidade por lista do que pode, marca com começo e fim, e o 192 sempre."""
import asyncio

import pytest
from fastapi.testclient import TestClient

import main
from core import runtime, session, speech, turns, voice_route
from core.skills import SkillContext, executor
from modules import (about, cloud_sync, countdowns, diario_saude, memory, memory_index, memory_learn, modo_gamer, perfil_vivo, prefs, protocols,
                     so_no_pc, wellbeing)
from tests.test_mobile_ajustes_privacidade_963 import _pede, telas  # noqa: F401 - fixtures
from tests.test_mobile_so_no_pc_963 import celular, de_fora  # noqa: F401 - fixtures


# ------------------------------------------------------------------ 1. memória: só o aprovado sai
@pytest.mark.parametrize("texto,categoria", [
    ("Torce para o Palmeiras", "gostos"), ("Gosta de café sem açúcar", "gostos"), ("Treina às 18h", "rotina"),
    ("Prefere respostas curtas do Jarvis", "jarvis")])
def test_gosto_rotina_e_jeito_do_jarvis_saem(texto, categoria):
    assert perfil_vivo.pode_sair({"texto": texto, "categoria": categoria})


@pytest.mark.parametrize("texto,categoria", [
    ("Ana adora flores amarelas", "pessoas"), ("Costuma ir ao sítio", "lugares"), ("Entrega o relatório cedo", "trabalho"),
    ("Tem um carro azul", "outros"), ("Tem um carro azul", None),
    ("Janta com a irmã aos sábados", "rotina"), ("Janta com o Bruno às 20h", "rotina"), ("Gosta do primo", "gostos"),  # família e gente
    ("Reúne na Acme às 9h", "rotina"), ("Gosta do cargo de analista", "gostos"), ("Costuma almoçar com o chefe", "rotina"),  # empresa e cargo
    ("Costuma ligar para 11 98765-4321", "rotina"), ("Prefere contato em ana@exemplo.com", "gostos"),  # contato
    ("Costuma voltar para a Rua das Flores", "rotina"), ("Gosta da avenida perto de casa", "gostos"),  # endereço
    ("Adora o aniversário dia 12/03", "gostos"), ("Ama maio, quando faz anos em 12/05", "gostos"),
    ("Prefere a senha 1234", "gostos"), ("Costuma levar o RG no bolso", "rotina"), ("Costuma tomar remédio às 8h", "rotina"),
])
def test_gente_lugar_trabalho_e_dado_pessoal_nao_saem(texto, categoria):
    assert not perfil_vivo.pode_sair({"texto": texto, "categoria": categoria})


def test_vencido_e_privado_nao_saem(monkeypatch):
    f = {"texto": "Gosta de café", "categoria": "gostos"}
    assert not perfil_vivo.pode_sair({**f, "privada": True})
    monkeypatch.setattr(perfil_vivo, "vencida", lambda _f: True)
    assert not perfil_vivo.pode_sair(f)


def test_a_foto_que_vai_para_a_nuvem_segue_a_mesma_regra(monkeypatch):
    monkeypatch.setattr(about, "get_about", lambda: "Gosto de rock. Trabalho na Acme. Moro na Rua das Flores, 120! A Ana faz anos em maio. "
                                                    "Tenho um carro azul.\nTreino de manhã")
    for texto, cat in (("Gosta de rock", "gostos"), ("Reúne na Acme às 9h", "rotina"), ("Tem um carro azul", "outros")):
        perfil_vivo.add(texto, category=cat)
    p = cloud_sync.snapshot()["perfil"]
    assert p["memorias"] == ["Gosta de rock"]
    assert "rock" in str(p) and "Treino de manhã" in str(p)
    assert not any(x in str(p) for x in ("Acme", "Flores", "Ana", "carro"))


def test_anotar_pelo_celular_em_turno_real_nao_devolve_a_memoria(telas):  # noqa: F811
    _, fone = telas
    perfil_vivo.add("Gosta de café sem açúcar")
    token = voice_route.set_remote(True)
    try:
        r = _pede("anota que eu gosto de café sem açúcar")
    finally:
        voice_route.reset_remote(token)
    assert r["response"] == "Anotado, senhor."
    assert "já sabia" not in fone.textos() and "café" not in fone.textos() and "café" not in runtime.ISLAND["resposta"]


# ------------------------------------------------------------------ 2. rotas do bloqueio
@pytest.mark.parametrize("metodo", ["GET", "DELETE"])
@pytest.mark.parametrize("rota", ["/api/lock/log", "/api/lock/background"])
def test_registro_e_foto_do_bloqueio_so_no_pc(celular, metodo, rota):  # noqa: F811
    assert celular.request(metodo, rota).status_code == 403
    if metodo == "GET":
        assert TestClient(main.app).get(rota).status_code != 403


def test_o_celular_desenha_o_bloqueio_sem_a_foto():
    fora = so_no_pc.prefs_para_fora({"lock_background": "foto", "lock_phrase": "Força no tratamento, senhor", "lock_accent": "azul"})
    assert fora == {"lock_background": "padrao", "lock_phrase": "", "lock_accent": "azul"}
    assert so_no_pc.prefs_para_fora({"lock_phrase": "Bem-vindo de volta", "lock_background": "grade"}) == {
        "lock_phrase": "Bem-vindo de volta", "lock_background": "grade"}


# ------------------------------------------------------------------ 3. a marca começa e acaba
def test_marca_fora_de_um_pedido_nao_vaza_para_os_avisos_seguintes(telas):  # noqa: F811
    _, fone = telas
    perfil_vivo.add("Gosta de café sem açúcar")

    async def laco():  # como uma tarefa de fundo: o mesmo contexto o dia inteiro
        r = await executor.execute("o_que_sabe_de_mim", {}, SkillContext(origin="rotina"))
        assert "café" in r.speech and not runtime.so_neste_pc()
        runtime.marcar_so_neste_pc()  # sem pedido nem trecho próprio: não faz nada
        assert not runtime.so_neste_pc()
        await runtime.manager.broadcast({"type": "alert", "text": "O pacote chegou."})
        with runtime.turno_proprio():
            await executor.execute("o_que_sabe_de_mim", {}, SkillContext(origin="rotina"))
            await runtime.manager.broadcast({"type": "response", "text": "Gosta de café"})
        await runtime.manager.broadcast({"type": "alert", "text": "Chuva às 18h."})

    asyncio.run(laco())
    assert "pacote" in fone.textos() and "Chuva" in fone.textos() and "café" not in fone.textos()


def test_missao_com_passo_do_pc_fica_no_pc_ate_o_fim(telas, monkeypatch):  # noqa: F811
    from core.missions import runner

    _, fone = telas
    monkeypatch.setattr(runner.state, "save", lambda m: None)
    m = {"id": "x", "titulo": "Preparar", "passos": [], "status": "rodando"}

    async def go():
        runner._um_turno_so(m)  # noqa: SLF001
        await runner._persist(m)  # noqa: SLF001
        antes = len(fone.recebeu)
        runtime.marcar_so_neste_pc()
        await runner._persist(m)  # noqa: SLF001
        assert antes and len(fone.recebeu) == antes and m["so_pc"] is True

    asyncio.run(go())

    async def depois():  # religou: a marca foi guardada com a missão
        runner._um_turno_so(m)  # noqa: SLF001
        assert runtime.so_neste_pc()

    asyncio.run(depois())


@pytest.fixture
def voz(monkeypatch):
    saiu = []

    async def toca(texto, **k):
        saiu.append(texto)

    monkeypatch.setattr(speech, "generate_and_play_speech", toca)
    yield saiu
    speech._ultima.update(texto="", marca="", fim=0.0)  # noqa: SLF001


def _de_fora():
    token = voice_route.set_remote(True)
    try:
        return speech.ultima_fala()
    finally:
        voice_route.reset_remote(token)


def test_aviso_pessoal_fora_de_um_pedido_nao_e_repetido_no_celular(voz):
    asyncio.run(speech.say_quietly("Senhor, hora do remédio da pressão."))
    assert _de_fora() == "" and "remédio" in speech.ultima_fala()
    asyncio.run(speech.say_quietly("Senhor, o pacote chegou."))
    assert "pacote" in _de_fora()


def test_fala_do_diario_nao_se_repete_nem_no_pc(real_skills, voz):
    asyncio.run(speech.say_quietly("Anotei a dor na lombar.", privada=True))
    assert speech.ultima_fala() == "" == _de_fora()
    r = asyncio.run(executor.execute("voz_repetir", {}, SkillContext()))
    assert "lombar" not in r.speech and "não repito" in r.speech


@pytest.mark.parametrize("texto", [diario_saude.EMERGENCIA, wellbeing.CRISIS_REPLY])
def test_a_orientacao_de_ajuda_fala_no_silencioso_e_no_modo_gamer(voz, monkeypatch, texto):
    monkeypatch.setattr(prefs, "is_silent_mode", lambda: True)
    monkeypatch.setattr(modo_gamer, "ligado", lambda: True)
    monkeypatch.setattr(modo_gamer, "cala_resposta", lambda *a: True)
    asyncio.run(speech.speak(texto))
    asyncio.run(speech.say_quietly(texto, privada=True))
    asyncio.run(speech.speak("São dez horas"))
    assert voz == [texto, texto]


def test_o_192_chega_ao_celular_e_pode_ser_repetido_la(real_skills, telas, voz):  # noqa: F811
    _, fone = telas
    _pede("estou com dor no peito")
    assert "192" in fone.textos() and "192" in _de_fora()
    token = voice_route.set_remote(True)
    try:
        assert "192" in _pede("repete a última coisa")["response"]
    finally:
        voice_route.reset_remote(token)
    fora = so_no_pc.para_fora({"type": "response", "text": f"Anotei a dor na lombar. {diario_saude.EMERGENCIA}", "so_pc": True, "cards": [1]})
    assert fora["text"] == diario_saude.EMERGENCIA and fora["cards"] == [] and "so_pc" not in fora


def test_emergencia_pedida_no_celular_toca_no_celular(voz, monkeypatch):
    enviados = []

    async def envia(e):
        enviados.append(e)

    monkeypatch.setattr(runtime.manager, "broadcast", envia)
    monkeypatch.setattr(voice_route, "current", lambda: "fone-1")
    monkeypatch.setattr(voice_route, "estimate_seconds", lambda _t: 0)
    monkeypatch.setattr(voice_route, "ACK_SLACK_SECONDS", 0.01)
    monkeypatch.setattr(prefs, "is_silent_mode", lambda: True)
    asyncio.run(speech.falar_socorro(diario_saude.EMERGENCIA))
    assert voz == [] and any(e["type"] == "speak_on_device" and "192" in e["text"] and e["alto"] for e in enviados)


# ------------------------------------------------------------------ 4. preferências com coisas dentro
@pytest.mark.parametrize("corpo", [{"triggers": {}}, {"protocols": {"x": {"label": "x", "steps": []}}}, {"modo_gamer": {"guias": ["https://a.b"]}}])
def test_o_celular_nao_grava_o_que_o_pc_abre_ou_roda(celular, corpo):  # noqa: F811
    assert celular.patch("/api/prefs", json=corpo).status_code == 403
    assert celular.post("/api/shortcuts", json={"name": "x", "apps": [], "urls": ["https://a.b"]}).status_code == 403


def test_o_celular_le_o_nome_e_nao_o_conteudo(celular):  # noqa: F811
    prefs.save_shortcut("trabalho", ["code"], ["https://painel.exemplo/?chave=segredo"])
    prefs.update(protocols={"x": {"label": "Manhã", "steps": [{"action": "say", "value": "segredo da casa"}]}},
                 modo_gamer={"ativo": True, "guias": ["https://segredo.exemplo"]})
    for rota in ("/api/shortcuts", "/api/protocols", "/api/prefs"):
        dados = celular.get(rota).json()
        assert "segredo" not in str(dados), rota
    assert celular.get("/api/shortcuts").json()["shortcuts"] == {"trabalho": {"apps": [], "urls": []}}
    assert celular.get("/api/protocols").json()["protocols"]["x"] == {"label": "Manhã", "steps": [{"action": "say"}]}
    assert celular.get("/api/prefs").json()["modo_gamer"] == {"ativo": True}
    assert "segredo" in str(TestClient(main.app).get("/api/protocols").json())


def test_contagem_pessoal_nao_sai(celular):  # noqa: F811
    from datetime import datetime, timedelta

    for t in ("Cirurgia", "Viagem"):
        countdowns.add(t, datetime.now() + timedelta(days=9), True)
    for dados in (celular.get("/api/countdowns").json(), celular.get("/api/prefs").json()["countdowns"],
                  so_no_pc.para_fora({"type": "countdowns", "items": countdowns.list_countdowns()})):
        assert "Viagem" in str(dados) and "Cirurgia" not in str(dados)
    assert "Cirurgia" in str(TestClient(main.app).get("/api/countdowns").json())


def test_marcar_um_item_do_modo_fa_pelo_celular_nao_apaga_o_cinema(celular):  # noqa: F811
    from modules import modo_fa

    prefs.update(modo_fa={**modo_fa.normalize({}), "ativo": True, "cinema": "Cine Centro", "assento": "F12"})
    visto = celular.get("/api/prefs").json()["modo_fa"]
    assert "Cine Centro" not in str(visto) and "F12" not in str(visto)
    item = next(iter(visto["checklist"]))
    r = celular.patch("/api/prefs", json={"modo_fa": {**visto, "checklist": {**visto["checklist"], item: True}}})
    assert r.status_code == 200 and "Cine Centro" not in str(r.json())
    st = modo_fa.get()
    assert st["checklist"][item] and st["cinema"] == "Cine Centro" and st["assento"] == "F12"


def test_rotina_pedida_pelo_celular_nao_abre_o_que_e_so_do_pc(real_skills, de_fora):  # noqa: F811
    perfil_vivo.add("Gosta de café sem açúcar")
    problema = asyncio.run(protocols._run_command("o que você sabe sobre mim?"))  # noqa: SLF001
    assert problema and "só no seu PC" in problema and "café" not in problema


# ------------------------------------------------------------------ 5. busca e aprendizado
def test_a_busca_leva_a_marca_e_nao_a_passa_para_outra_linha():
    memory.add_conversation("onde fica o cofre", "No armário azul", so_pc=True)
    memory.add_conversation("onde fica o parque", "No bairro azul")
    assert len(memory_index.search("azul")) == 2
    token = voice_route.set_remote(True)
    try:
        achados = memory_index.search("azul")
        assert len(achados) == 1 and "parque" in achados[0]["title"]
        assert memory_index.search("azul", kinds=["memoria"]) == []
    finally:
        voice_route.reset_remote(token)
    memory_index.esquecer([{"id": "1", "texto": "cofre fica armário azul"}])
    with memory_index._lock:  # noqa: SLF001
        con = memory_index._connect()  # noqa: SLF001
        assert con.execute("SELECT count(*) FROM so_pc").fetchone()[0] == 0
        con.close()


@pytest.mark.parametrize("so_pc", [True, False])
def test_nao_aprende_com_o_pedido_que_so_o_pc_responde(telas, monkeypatch, so_pc):  # noqa: F811
    aprendeu = []

    async def aprende(m):
        aprendeu.append(m)

    async def ia(*a, **k):
        if so_pc:
            runtime.marcar_so_neste_pc()
        return "Certo, senhor."

    monkeypatch.setattr(memory_learn, "learn_from", aprende)
    monkeypatch.setattr(turns, "generate_jarvis_response", ia)
    _pede("me explica com calma por que eu gosto tanto de xadrez")
    assert bool(aprendeu) is not so_pc
    assert session.history and bool(memory.last_exchange().get("so_pc")) is so_pc


# ------------------------------------------------------------------ a ilha, por um pedido de verdade
def test_a_ilha_no_celular_nao_mostra_a_resposta_do_pc_em_turno_real(telas, celular):  # noqa: F811
    perfil_vivo.add("Gosta de café sem açúcar")
    _pede("o que você sabe sobre mim?")
    assert celular.get("/api/desk/island").json()["resposta"] == ""
    assert "café" in TestClient(main.app).get("/api/desk/island").json()["resposta"]
