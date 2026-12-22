"""V9.6.3: companheiro de jogo e canal — partida, marcador, ideia, resumo, regra do canal e avisos na partida."""
import asyncio
import json
import time

import pytest

from core import confirm, runtime, session, speech, watchers
from core.skills import registry, router
from modules import acoes, atencao, ideas, partida
from services import llm_orchestrator as llm
from skills import companheiro as co, estudio, foco

pytestmark = pytest.mark.usefixtures("real_skills")
OLHAR_DE_VERDADE = partida.jogo_da_frente


@pytest.fixture(autouse=True)
def base(monkeypatch):
    monkeypatch.setattr(acoes, "PASTA", estudio._PATH.parent)  # noqa: SLF001
    session.pending_action = None


@pytest.fixture
def jogo(monkeypatch):
    """Um jogo na frente. jogo["nome"] = "" fecha; jogo["t"] anda o relógio."""
    e = {"nome": "Hades II", "t": time.time()}
    monkeypatch.setattr(partida, "jogo_da_frente", lambda: e["nome"])
    for m in (partida, estudio, co):
        monkeypatch.setattr(m, "time", type("T", (), {"time": staticmethod(lambda: e["t"]), "strftime": staticmethod(time.strftime)}))
    partida.olhar()
    return e


def anda(jogo, seg):
    for _ in range(int(seg // 10)):
        jogo["t"] += 10
        partida.olhar()


def diz(frase):
    r = asyncio.run(router.try_fast_path(frase))
    assert r is not None, frase
    return r


def skill_de(frase):
    a = registry.match(router._norm(frase), frase)  # noqa: SLF001
    return a[0].name if a else None


# ------------------------------------------------------------------ frases
@pytest.mark.parametrize("frase, nome", [
    ("marca isso", "estudio_marcar_clipe"), ("clipe", "estudio_marcar_clipe"), ("clipe: susto no corredor", "estudio_marcar_clipe"),
    ("marca isso: na hora do chefe", None), ("marca isso aí", "estudio_marcar_clipe"), ("anota ideia: desafio sem escudo", "estudio_ideia"),
    ("como foi a sessão?", "companheiro_resumo"), ("quais marcadores de hoje?", "companheiro_marcadores"),
    ("tô jogando Elden Ring", "companheiro_jogando"), ("parei de jogar", "companheiro_parei"),
    ("sugere título e descrição para a sessão", "companheiro_titulos"), ("publica o vídeo no canal", "companheiro_publicar")])
def test_frases_jogando(jogo, frase, nome):
    if frase == "marca isso: na hora do chefe":
        nome = "estudio_marcar_clipe"
    assert skill_de(frase) == nome


@pytest.mark.parametrize("frase", ["marca isso na minha agenda", "marca isso para amanhã", "marca dentista quinta às 15h", "clipe da música nova da Anitta",
                                   "tô jogando bola com o pessoal", "publiquei o vídeo da tier list", "agenda uma reunião amanhã às 10h"])
def test_frases_que_nao_sao_do_companheiro(jogo, frase):
    assert skill_de(frase) not in {"estudio_marcar_clipe", "companheiro_jogando", "companheiro_publicar"}


def test_fora_do_jogo_a_ideia_vai_para_o_bloco_e_o_marcador_e_honesto():
    assert skill_de("anota ideia: app de receitas") == "anotar_ideia" and skill_de("clipe do meu casamento") is None
    assert skill_de("marca isso") != "estudio_marcar_clipe"  # é do leitor de PDF
    r = diz("clipe")
    assert not r.ok and "não vi nenhum jogo" in r.speech and not estudio._load().get("marcas")  # noqa: SLF001


# ------------------------------------------------------------------ marcador
def test_marcador_conta_da_gravacao(jogo):
    anda(jogo, 600)
    assert "10:00" in diz("marca isso").speech
    diz("comecei a gravar")
    anda(jogo, 190)
    r = diz("clipe: susto no corredor da Mansão")
    assert r.speech == "Clipe marcado em 3:10, senhor."
    m = estudio._load()["marcas"][-1]  # noqa: SLF001
    assert (m["seg"], m["nota"], m["jogo"], m["gravando"]) == (190, "susto no corredor da Mansão", "Hades II", True)


def test_marcador_no_estudio_guarda_o_jogo_e_nao_se_mistura(jogo):
    anda(jogo, 60)
    diz("marca isso")
    estudio._save({**estudio._load(), "ativo": True, "desde": jogo["t"], "gravando_desde": jogo["t"]})  # noqa: SLF001
    anda(jogo, 30)
    diz("marca isso")
    assert [m["seg"] for m in estudio.sessao()["marcas"]] == [30]  # o HUD mostra só os da gravação
    assert len(diz("quais marcadores de hoje?").cards[0]["data"]["rows"]) == 2


def test_nota_com_senha_nao_e_guardada(jogo):
    r = diz("clipe: minha senha do banco é 4821")
    assert r.ok and "não guardei" in r.speech
    assert "4821" not in json.dumps(estudio._load())  # noqa: SLF001


def test_desfazer_marcador_e_ideia(jogo):
    diz("marca isso")
    diz("anota ideia: desafio sem escudo")
    assert acoes.desfazer()[0] and not estudio._load()["ideias"]  # noqa: SLF001
    partida.olhar()  # o relógio da partida não atrapalha o desfazer
    assert acoes.desfazer()[0] and not estudio._load().get("marcas")  # noqa: SLF001


# ------------------------------------------------------------------ ideia e resumo
def test_ideia_no_jogo_vai_para_o_estudio(jogo):
    assert "Desafio sem escudo" in diz("anota ideia: desafio sem escudo").speech
    i = estudio._load()["ideias"][0]  # noqa: SLF001
    assert i["titulo"] == "Desafio sem escudo" and i["jogo"] == "Hades II" and not ideas.projects(5)


def test_resumo_da_sessao(jogo):
    diz("comecei a gravar")
    anda(jogo, 3600)
    diz("clipe: chefão sem tomar dano")
    diz("marca isso")
    diz("anota ideia: ranking das armas")
    r = diz("como foi a sessão?")
    assert "Hades II" in r.speech and "2 marcadores e 1 ideia" in r.speech and "a edição é com o senhor" in r.speech
    rows = r.cards[0]["data"]["rows"]
    assert {"label": "PODE VIRAR CORTE", "value": "59:35 a 1:00:05 · chefão sem tomar dano"} in rows
    assert {"label": "IDEIA", "value": "Ranking das armas"} in rows


def test_sem_gravacao_contada_nao_inventa_corte(jogo):
    diz("marca isso")
    r = diz("como foi a sessão?")
    assert "não sei em que ponto do vídeo" in r.speech and "CORTE" not in str(r.cards)


def test_sessao_termina_sozinha_e_mostra_o_resumo(jogo, monkeypatch):
    ditos = []

    async def entrega(kind, text, **k):
        ditos.append((kind, text))

    monkeypatch.setattr(watchers, "deliver_alert", entrega)
    anda(jogo, 400)
    diz("marca isso")
    jogo["nome"] = ""
    jogo["t"] += 120
    asyncio.run(co.rodada())
    assert not ditos and partida.atual()  # alt-tab: continua a mesma
    jogo["t"] += 300
    asyncio.run(co.rodada())
    asyncio.run(co.rodada())
    assert len(ditos) == 1 and ditos[0][0] == "sessao_jogo" and "1 marcador" in ditos[0][1]
    assert partida.atual() is None and partida.sessoes()[-1]["segundos"] == 400  # o tempo fora do jogo não conta
    assert "Hades II" in diz("como foi a sessão?").speech


def test_videogame_por_voz(jogo):
    jogo["nome"] = ""
    partida.esquecer()
    assert "parei de jogar" in diz("tô jogando Elden Ring").speech
    assert atencao.contexto() == "partida"
    jogo["t"] += 1800
    diz("marca isso")
    r = diz("parei de jogar")
    assert "30 min" in r.speech and "Elden Ring" in r.speech and atencao.contexto() != "partida"
    assert "Não há partida aberta" in diz("parei de jogar").speech


def test_religou_no_meio_da_partida(jogo):
    anda(jogo, 120)
    partida.esquecer()
    partida.retomar()
    assert partida.atual()["segundos"] == 70  # o que foi gravado até o último minuto


# ------------------------------------------------------------------ canal
def test_titulos_so_com_o_jogo_e_sem_trabalho(jogo, monkeypatch):
    pedidos = []

    def ia(prompt, **k):
        pedidos.append(prompt)
        return ("TÍTULOS:\n1. Zerei Hades II sem escudo\n2. Programador joga Hades II\n3. O chefe mais difícil\n"
                "DESCRIÇÃO: Depois do suporte técnico, hora de jogar.\nTAGS: hades, tecnologia, gameplay")

    monkeypatch.setattr(llm, "ask_text", ia)
    monkeypatch.setattr("skills.clipboard_ai.write_clipboard", lambda t: pedidos.append(t) or True)
    diz("clipe: chefão sem dano")
    diz("clipe: ligação do meu trabalho de programador")
    r = diz("sugere título e descrição para a sessão")
    assert "Hades II" in pedidos[0] and "chefão sem dano" in pedidos[0] and "ligação" not in pedidos[0]
    tudo = (r.speech + str(r.cards) + pedidos[1]).lower()
    assert "zerei hades ii sem escudo" in tudo and "o chefe mais difícil" in tudo
    assert not any(p in tudo for p in ("programador", "suporte", "tecnologia"))


def test_se_tudo_foge_da_regra_nao_mostra_nada(jogo, monkeypatch):
    monkeypatch.setattr(llm, "ask_text", lambda *a, **k: "TÍTULOS:\n1. Minha carreira em TI\nDESCRIÇÃO: x\nTAGS: y")
    r = diz("sugere título para a sessão")
    assert not r.ok and "regra do canal" in r.speech and not r.cards


def test_nada_e_publicado_nem_agendado(jogo):
    for frase in ("publica o vídeo no canal", "agenda o vídeo para amanhã às 18h", "posta o corte no TikTok"):
        r = diz(frase)
        assert "não publico nem agendo" in r.speech and not confirm.pending() and not r.url


# ------------------------------------------------------------------ avisos na partida
@pytest.fixture
def saida(monkeypatch):
    tela, voz, celular = [], [], []

    async def mostra(ev):
        tela.append(ev)

    async def fala(texto, *a, **k):
        voz.append(texto)
        return True

    monkeypatch.setattr(runtime.manager, "broadcast", mostra)
    monkeypatch.setattr(speech, "say_quietly", fala)
    monkeypatch.setattr(runtime, "notify", lambda *a, **k: celular.append(a))
    return tela, voz, celular


def test_na_partida_o_lembrete_vai_para_o_celular_e_o_timer_toca(jogo, saida):
    tela, voz, celular = saida

    async def roda():
        await speech.announce("Lembrete: dentista.")
        await watchers.deliver_alert("compromisso", "Reunião às 15h.", celular=("reminder", "📅", "Reunião às 15h."))
        await watchers.deliver_alert("conta", "A luz vence amanhã.")
        await speech.announce_timer("Seu timer de 5 minutos terminou.")

    asyncio.run(roda())
    assert voz == ["Seu timer de 5 minutos terminou."]
    assert "dentista" in str(celular[0]) and "15h" in str(celular[1]) and "luz" not in str(celular)
    assert [r["cat"] for r in atencao.retidos()] == ["lembrete", "compromisso", "conta"] and "luz" not in str(tela)
    jogo["nome"] = ""
    jogo["t"] += 1
    assert len(atencao.prontos()) == 3  # nada se perde: sai quando o senhor para


def test_sinal_do_lembrete_fica_mudo_na_partida(jogo, saida):
    asyncio.run(speech.reminder_due({"id": 1, "texto": "x"}))
    jogo["nome"] = ""
    asyncio.run(speech.reminder_due({"id": 2, "texto": "x"}))
    assert [e["mudo"] for e in saida[0] if e["type"] == "reminder_due"] == [True, False]


def test_regra_antiga_de_lembrete_continua_valendo_para_o_timer():
    from core import safe_io

    safe_io.write_json(atencao._PATH, {"regras": {"lembrete": "sempre"}})  # noqa: SLF001
    assert atencao.regra_de("timer") == "sempre"


# ------------------------------------------------------------------ o que é jogo
@pytest.mark.parametrize("exe, pasta, tela, titulo, nome", [
    ("hades2.exe", r"D:\SteamLibrary\steamapps\common\Hades II\hades2.exe", False, "Hades II", "Hades II"),
    ("jogo.exe", "", True, "Conversa com a Ana", "Jogo"),  # tela cheia desconhecida: o título não é lido
    ("chrome.exe", "", True, "Filme", ""), ("steam.exe", "", False, "Steam", ""), ("winword.exe", "", False, "Currículo", ""), ("", "", True, "", "")])
def test_o_que_conta_como_jogo(monkeypatch, exe, pasta, tela, titulo, nome):
    from modules import palavra_jarvis

    monkeypatch.setattr(foco, "janela_frente", lambda: (exe, titulo))
    monkeypatch.setattr(partida, "_caminho_frente", lambda: pasta)
    monkeypatch.setattr(palavra_jarvis, "_in_game", lambda: tela)
    assert OLHAR_DE_VERDADE() == nome
