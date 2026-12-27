"""V9.6.3 (mobile, revisão dos PRs 255 a 257): nome sem sinal, rotina pedida de fora, 192 sem o dado de saúde, índice legado e "repete"."""
import asyncio
import sqlite3

import pytest

from core import runtime, session, speech, voice_route
from core.skills import SkillContext, executor
from modules import about, agents, cloud_sync, diario_saude, memory, memory_index, modo_fa, perfil_vivo, protocols, so_no_pc, tools, wellbeing
from skills import modo_fa as skill_fa
from tests.test_mobile_ajustes_privacidade_963 import _pede, telas  # noqa: F401 - fixtures
from tests.test_mobile_revisao2_privacidade_963 import _de_fora, voz  # noqa: F401 - fixtures
from tests.test_mobile_so_no_pc_963 import de_fora  # noqa: F401 - fixtures

NOMES = ["Bruno adora flores", "bruno adora flores", "Janta com o bruno às 20h", "Costuma ir ao sítio", "Treina na smartfit", "Gosta do bruno",
         "Adora a marina", "Prefere café do starbucks", "Costuma correr no ibirapuera", "Almoça no bigode às 12h", "Gosta de rock e da paula",
         "Gosta de santos", "Treina no palmeiras com o caio", "Torce para o bruno", "A voz da ana"]


# ------------------------------------------------------------------ 1. nome próprio em qualquer posição
@pytest.mark.parametrize("texto", NOMES)
@pytest.mark.parametrize("categoria", ["gostos", "rotina", None])
def test_nome_lugar_ou_empresa_fica_mesmo_em_minuscula(texto, categoria):
    assert not perfil_vivo.texto_pode_sair(texto, categoria)


@pytest.mark.parametrize("texto", ["Gosta de café sem açúcar", "Treina às 18h30", "Torço pelo São Paulo", "Gosto de rock dos anos 80", "Não gosta de cebola",
                                   "Prefere respostas curtas do Jarvis", "Acorda cedo de segunda a sexta", "Meu time é o Palmeiras"])
def test_o_comum_continua_saindo(texto):
    assert perfil_vivo.texto_pode_sair(texto) is (texto != "Meu time é o Palmeiras")  # fora de "torce", nome de time fica: pode ser gente


def test_sobre_mim_vai_para_a_nuvem_sem_nome_nenhum(monkeypatch):
    monkeypatch.setattr(about, "get_about", lambda: ". ".join([*NOMES, "Gosto de rock"]))
    assert cloud_sync._sobre() == "Gosto de rock"  # noqa: SLF001


# ------------------------------------------------------------------ 2. rotina pedida pelo celular
PASSOS = [{"action": "volume", "value": 30}, {"action": "open", "value": "https://segredo.exemplo"}, {"action": "weather_now", "value": None},
          {"action": "tomorrow", "value": None}, {"action": "shopping", "value": None}, {"action": "say", "value": "segredo da casa"},
          {"action": "command", "value": "frase segredo sem habilidade"}]


@pytest.fixture
def rotina(monkeypatch, real_skills):
    chamou = []

    async def roda(frase, *a, **k):
        chamou.append(frase)
        return "Certo, senhor."

    async def fala(acao):
        chamou.append(acao)
        return {"weather_now": "Lá fora, 22 graus.", "tomorrow": "Primeiro compromisso: segredo.", "shopping": "Falta segredo."}[acao]

    monkeypatch.setattr(tools, "run", roda)
    monkeypatch.setattr(agents, "handle", roda)
    monkeypatch.setattr(protocols, "_speak_step", fala)
    monkeypatch.setattr("modules.system_control._set_volume", lambda v: chamou.append(v))
    return chamou


def test_rotina_de_fora_roda_so_o_que_pode_e_nao_conta_o_resto(rotina, de_fora):  # noqa: F811
    r = asyncio.run(protocols.executar("casa", "Casa", PASSOS))
    assert rotina == [30, "weather_now"]
    assert "segredo" not in str(r)
    assert r["reply"] == "Lá fora, 22 graus. Rodei uma parte da rotina Casa, senhor. 4 passos só rodam no PC. 1 passo não deu certo."


def test_rotina_de_fora_so_com_passos_do_pc_nao_diz_que_executou(rotina, de_fora):  # noqa: F811
    r = asyncio.run(protocols.executar("casa", "Casa", PASSOS[1:2]))
    assert rotina == [] and r["reply"] == "Nada da rotina Casa rodou daqui, senhor. 1 passo só roda no PC."


def test_a_mesma_rotina_no_pc_faz_tudo_e_o_que_ela_diz_nao_vai_ao_celular(rotina):
    async def go():
        with runtime.turno_proprio():
            r = await protocols.executar("casa", "Casa", PASSOS)
            return r, runtime.so_neste_pc()

    r, so_pc = asyncio.run(go())
    assert rotina == [30, "abrir https://segredo.exemplo", "weather_now", "tomorrow", "shopping", "frase segredo sem habilidade"]
    assert r["ok"] and "segredo da casa" in r["reply"] and so_pc


def test_a_previa_da_rotina_nao_e_lida_de_fora(rotina, de_fora):  # noqa: F811
    r = asyncio.run(protocols.pedir("casa", {"label": "Casa", "steps": PASSOS, "previa": True}))
    assert "no PC" in r and "segredo" not in r and rotina == [] and session.pending_action is None
    r = asyncio.run(executor.execute("ver_rotina", {"nome": "trabalho"}, SkillContext(remote=True)))
    assert "volume" not in r.speech and "só no seu PC" in r.speech


# ------------------------------------------------------------------ 3. a orientação de ajuda sem o dado que veio junto
@pytest.mark.parametrize("fixa", [diario_saude.EMERGENCIA, wellbeing.CRISIS_REPLY])
def test_fala_combinada_so_repete_a_orientacao(real_skills, voz, fixa):  # noqa: F811
    fala = f"Anotei a dor na lombar. {fixa}"
    for falar in (speech.speak, speech.say_quietly):
        asyncio.run(falar(fala, privada=True))
        assert voz[-1] == fala  # no PC sai inteira
        assert _de_fora() == fixa == speech.ultima_fala()
    r = asyncio.run(executor.execute("voz_repetir", {}, SkillContext()))
    assert "lombar" not in r.speech and fixa in r.speech


@pytest.mark.parametrize("fixa", [diario_saude.EMERGENCIA, wellbeing.CRISIS_REPLY])
def test_o_celular_recebe_so_a_orientacao(voz, monkeypatch, fixa):  # noqa: F811
    fala = f"Anotei a dor na lombar. {fixa}"
    fora = so_no_pc.para_fora({"type": "response", "text": fala, "so_pc": True, "cards": [1]})
    assert fora["text"] == fixa and fora["cards"] == []
    enviados = []

    async def envia(e):
        enviados.append(e)

    monkeypatch.setattr(runtime.manager, "broadcast", envia)
    monkeypatch.setattr(voice_route, "current", lambda: "fone-1")
    monkeypatch.setattr(voice_route, "estimate_seconds", lambda _t: 0)
    monkeypatch.setattr(voice_route, "ACK_SLACK_SECONDS", 0.01)
    asyncio.run(speech.speak(fala, privada=True))
    assert [e["text"] for e in enviados if e["type"] == "speak_on_device"] == [fixa] and voz == []


# ------------------------------------------------------------------ 4. a busca de antes da marca
def test_conversa_de_antes_da_marca_fica_no_pc():
    con = sqlite3.connect(str(memory_index._DB_PATH))  # noqa: SLF001 - o arquivo como a versão antiga deixou
    con.execute("CREATE VIRTUAL TABLE docs USING fts5(kind UNINDEXED, title, body, at UNINDEXED, tokenize = 'unicode61 remove_diacritics 2')")
    con.execute("CREATE TABLE sources (kind TEXT PRIMARY KEY, stamp TEXT)")
    con.execute("INSERT INTO docs VALUES ('conversa', 'cofre', 'o cofre fica no armario azul', '2026-12-01')")
    con.commit()
    con.close()
    memory.add_conversation("onde fica o parque", "No bairro azul")
    assert len(memory_index.search("azul")) == 2  # nada foi apagado: no PC continua
    token = voice_route.set_remote(True)
    try:
        assert ["parque" in a["title"] for a in memory_index.search("azul")] == [True]
    finally:
        voice_route.reset_remote(token)


def test_de_fora_a_busca_nao_traz_pesquisa_nem_assunto_pessoal(de_fora):  # noqa: F811
    memory_index.add("pesquisa", "sintomas azuis", "azul")
    memory_index.add("conversa", "hora do remédio azul", "remédio azul")
    memory_index.add("conversa", "a parede azul", "parede azul")
    assert [a["title"] for a in memory_index.search("azul")] == ["parede azul"]


def test_conversa_recente_sem_marca_nao_entra_no_pedido_do_celular(de_fora, monkeypatch):  # noqa: F811
    monkeypatch.setattr(memory, "_BOOT", "2099-01-01T00:00:00")
    monkeypatch.setattr(memory, "_load", lambda: {"conversation": [
        {"user": "antiga", "assistant": "segredo", "at": "2026-12-01"}, {"user": "nova", "assistant": "parque", "at": "2026-12-24", "so_pc": False}]})
    texto = memory.prompt_context()
    assert "parque" in texto and "segredo" not in texto


# ------------------------------------------------------------------ 5. "repete" não conta outra coisa no lugar
def test_repete_de_fora_recusa_em_vez_de_repetir_a_anterior(real_skills, voz):  # noqa: F811
    session.history[:] = [{"role": "user", "content": "que horas são"}, {"role": "assistant", "content": "São dez horas"}]
    asyncio.run(speech.say_quietly("Senhor, hora do remédio da pressão."))
    r = asyncio.run(executor.execute("voz_repetir", {}, SkillContext(remote=True)))
    token = voice_route.set_remote(True)
    try:
        r = asyncio.run(executor.execute("voz_repetir", {}, SkillContext(remote=True)))
    finally:
        voice_route.reset_remote(token)
        session.history.clear()
    assert r.speech == "A última coisa que eu disse fica só no seu PC, senhor."


# ------------------------------------------------------------------ 6. Modo Fã: a hora sai, o lugar não
FA = {"ativo": True, "titulo": "Filme", "sessao": "2099-12-19T10:15", "cinema": "Cine Centro", "sala": "5", "assento": "F12"}


def test_modo_fa_de_fora_tem_a_hora_e_nao_o_lugar(real_skills, monkeypatch):
    monkeypatch.setattr(modo_fa, "get", lambda: modo_fa.normalize(FA))
    fora = asyncio.run(executor.execute("modo_fa_status", {}, SkillContext(remote=True)))
    aqui = asyncio.run(executor.execute("modo_fa_status", {}, SkillContext()))
    assert "10:15" in str(fora.cards) and "Cine Centro" not in str(fora) and "F12" not in str(fora)
    assert "Cine Centro" in str(aqui.cards) and "F12" in str(aqui.cards)
    assert so_no_pc.prefs_para_fora({"modo_fa": FA})["modo_fa"] == {"ativo": True, "titulo": "Filme", "sessao": FA["sessao"]}
    publico = modo_fa.public(FA)  # o bloqueio já mostra a contagem
    assert publico["alvo"].startswith("2099-12-19T10:15") and "Cine Centro" not in str(publico) and "F12" not in str(publico)


def test_a_resposta_do_pc_com_o_cinema_nao_aparece_no_celular(telas, monkeypatch):  # noqa: F811
    pc, fone = telas
    monkeypatch.setattr(modo_fa, "get", lambda: modo_fa.normalize(FA))
    _pede("status do modo fã")
    assert "Cine Centro" in pc.textos() and "Cine Centro" not in fone.textos() and "F12" not in fone.textos()


def test_o_aviso_de_sair_vai_sem_o_cinema(monkeypatch):
    from core import watchers

    avisos = []

    async def entrega(tipo, texto, *a, **k):
        avisos.append(texto)
        raise asyncio.CancelledError

    async def salva(st):
        return st

    monkeypatch.setattr(modo_fa, "get", lambda: modo_fa.normalize(FA))
    monkeypatch.setattr(modo_fa, "due_marcos", lambda st: ["sair"])
    monkeypatch.setattr(skill_fa, "_save", salva)
    monkeypatch.setattr(watchers, "deliver_alert", entrega)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(skill_fa.modo_fa_marcos())
    assert "10:15" in avisos[0] and "Cine Centro" not in avisos[0]
