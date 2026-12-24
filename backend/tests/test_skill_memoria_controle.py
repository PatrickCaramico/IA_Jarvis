"""V9.6.3: camada de confiança, recurso 2 — memória única, com fonte, validade, correção e esquecimento de verdade."""
import asyncio
from datetime import date, datetime, timedelta

import pytest

from core import confirm, session
from core.skills import registry, router
from modules import access, acoes, memory, memory_index, perfil_vivo
from skills import memoria_controle as mc


@pytest.fixture(autouse=True)
def _limpo(real_skills):
    session.history.clear()
    yield
    session.history.clear()


_NOMES = ["memoria_fonte", "memoria_corrigir", "memoria_esquecer_isso", "memoria_apagar_assunto", "memoria_apagar_tudo",
          "memoria_sobre", "memoria_validade", "memoria_confirmar", "memoria_privada"]


def say(frase):
    r = asyncio.run(router.try_fast_path(frase))
    return r.speech if r else None


def textos():
    return [f["texto"] for f in perfil_vivo.facts()]


def vencer(f):
    ontem = (date.today() - timedelta(days=1)).isoformat()
    perfil_vivo.ajustar(f["id"], validade={"tipo": "ate", "data": ontem})


# ------------------------------------------------------------------ salvar e fonte
def test_salvar_guarda_todos_os_campos():
    say("anota que eu treino às 18h")
    f = perfil_vivo.facts()[0]
    assert f["tipo"] == "rotina" and f["validade"] == {"tipo": "permanente"} and f["privada"] is False
    assert f["origem"]["como"] == "dito" and f["origem"]["frase"] == "anota que eu treino às 18h"
    assert f["confirmado_em"] == date.today().isoformat()
    assert perfil_vivo.add("Combinei de ligar para o Beto")[0]["tipo"] == "combinado"


def test_lembre_que_e_o_perfil_sao_a_mesma_memoria():
    assert memory.handle_voice("lembre que o wifi da praia e praia2026", "lembre que o wifi da praia é Praia2026")
    assert textos() == ["O wifi da praia é Praia2026"] == memory.facts()
    assert "cofre" in memory.handle_voice("lembre que a senha do banco e 1234", "lembre que a senha do banco é 1234")
    assert len(textos()) == 1


def test_fonte_e_a_do_registro():
    say("anota que eu gosto de café sem açúcar")
    fala = say("de onde você tirou isso?")
    assert fala.startswith("O senhor me contou hoje: \"anota que eu gosto de café sem açúcar\".")
    assert say("como você sabe que eu gosto de café?").startswith("O senhor me contou hoje")
    f, _ = perfil_vivo.add("Mora em Campinas", how="conversa", phrase="aqui em Campinas chove muito")
    perfil_vivo.focar(f["id"])
    assert "Deduzi de uma conversa hoje" in say("por que você sabe disso?")


def test_fonte_desconhecida_nao_e_inventada():
    assert say("de onde você tirou isso?").startswith("Não sei dizer de onde tirei isso")
    memory._save({**memory._fresh(), "preferences": {"cidade": "Campinas"}})  # noqa: SLF001
    perfil_vivo.focar(perfil_vivo.facts()[0]["id"])
    fala = say("de onde você tirou isso?")
    assert fala.startswith("Não sei de onde isso veio.") and "isso ainda vale" in fala and "esquece isso" in fala


def test_isso_segue_a_ultima_resposta_da_ia_e_nao_uma_memoria_velha():
    say("anota que eu torço para o Palmeiras")
    perfil_vivo._foco["ts"] -= 100  # noqa: SLF001 - dito há um tempo; depois houve outra conversa
    memory.add_conversation("quanto é 2 mais 2?", "Quatro, senhor.")
    assert perfil_vivo.em_foco() is None
    perfil_vivo.prompt_context("qual o meu time?")
    memory.add_conversation("qual o meu time?", "O senhor torce para o Palmeiras.")
    assert perfil_vivo.em_foco()["texto"] == "Torce para o Palmeiras"


# ------------------------------------------------------------------ corrigir
@pytest.mark.parametrize("antigo,novo,fica", [
    ("O time é o Palmeiras", "é o Santos", "O time é o Santos"),
    ("Treina às 18h", "é às 19h", "Treina às 19h"),
    ("Treina às 18h na academia", "19h30", "Treina às 19h30 na academia"),
    ("Gosta de café", "eu prefiro chá", "Prefere chá"),
    ("Gosta de café", "é chá", None),
])
def test_texto_corrigido(antigo, novo, fica):
    assert mc.texto_corrigido(antigo, novo) == fica


def test_correcao_substitui_a_antiga_em_todo_lugar():
    say("anota que eu treino às 18h")
    ident = perfil_vivo.facts()[0]["id"]
    assert say("isso mudou: agora é às 19h") == "Corrigido, senhor. Agora está: treina às 19h. A versão antiga saiu."
    assert textos() == ["Treina às 19h"] and perfil_vivo.facts()[0]["id"] == ident
    assert "19h" in perfil_vivo.prompt_context("treino") and "18h" not in perfil_vivo.prompt_context("treino")
    memory_index.refresh()
    achados = str(memory_index.search("treina", kinds=["memoria"]))
    assert "19h" in achados and "18h" not in achados
    assert "isso mudou" in say("de onde você tirou isso?")  # a fonte passa a ser a da correção
    assert say("desfaz a última coisa").startswith("Desfeito") and textos() == ["Treina às 18h"]


def test_correcao_sem_saber_qual_pergunta():
    perfil_vivo.add("Treina às 18h")
    perfil_vivo.focar("")
    assert say("isso mudou: agora é às 19h").startswith("Não sei a qual memória") and textos() == ["Treina às 18h"]


# ------------------------------------------------------------------ esquecer
def test_apagada_some_da_busca_das_conversas_e_do_historico():
    say("anota que eu gosto de café sem açúcar")
    memory.add_conversation("anota que eu gosto de café sem açúcar", "Anotado, senhor.")
    memory.add_conversation("que horas são?", "Dez horas, senhor.")
    session.history.append({"role": "user", "content": "anota que eu gosto de café sem açúcar"})
    assert memory_index.search("açúcar")
    fala = say("esquece esse assunto")
    assert fala == "Pronto, senhor. Esqueci: gosta de café sem açúcar."
    memory.add_conversation("esquece esse assunto", fala)  # o turno grava a troca depois da resposta
    assert textos() == [] and perfil_vivo.prompt_context("café sem açúcar") == ""
    memory_index.refresh()
    assert not memory_index.search("açúcar")
    assert "caf" not in str(memory._load()) and "Dez horas" in str(memory._load())  # noqa: SLF001
    assert "caf" not in str(session.history)
    # "de caf" e não "caf": o id sorteado de cada ação é hexadecimal e às vezes traz "caf" sozinho (falhou no CI em 23/12)
    assert "de caf" not in acoes._PATH.read_text(encoding="utf-8")  # noqa: SLF001
    assert say("o que você lembra sobre café?") == "Não tenho nenhuma memória sobre café, senhor."


def test_apagar_em_lote_mostra_e_espera_o_sim():
    for x in ("Trabalho fica no centro", "Trabalho começa às 9h", "Trabalho tem estacionamento", "Trabalho paga almoço"):
        perfil_vivo.add(x)
    n = len(textos())
    assert n == 4
    fala = say("esquece que o trabalho")
    assert fala.startswith("Isso apaga 4 memórias") and len(textos()) == 4
    assert asyncio.run(confirm.answer("sim")) == "Pronto, senhor. Apaguei 4 memórias sobre isso." and textos() == []


def test_apagar_tudo_avisa_e_nao_deixa_copia():
    say("anota que eu gosto de café sem açúcar")
    assert list(acoes.SNAP_DIR.glob("*.json"))
    fala = say("apaga todas as minhas memórias")
    assert "Isso não tem volta." in fala and len(textos()) == 1
    assert "backups" in asyncio.run(confirm.answer("sim"))
    assert textos() == [] and not list(acoes.SNAP_DIR.glob("*.json"))


# ------------------------------------------------------------------ validade
def test_vencida_pede_confirmacao_e_nao_afirma():
    f, _ = perfil_vivo.add("Está de dieta sem glúten")
    vencer(f)
    ctx = perfil_vivo.prompt_context("posso comer glúten na dieta?")
    assert ctx.startswith("Memórias VENCIDAS (não afirme") and "Perfil do usuário" not in ctx
    assert perfil_vivo.prompt_context("que horas são") == ""
    assert memory.facts() == []  # não vai para a nuvem como fato
    fala = say("o que você lembra sobre a dieta?")
    assert "Lembro que" not in fala and fala.endswith("Isso ainda vale, senhor?")
    assert "dieta" not in say("o que você sabe de mim?")
    assert say("isso ainda vale").startswith("Confirmado")
    assert not perfil_vivo.vencida(perfil_vivo.facts()[0])


def test_validade_por_voz():
    say("anota que eu prefiro acordar cedo")
    assert say("isso vale só até 30 de dezembro").startswith("Certo, senhor. Considero isso só até 30/12.")
    assert perfil_vivo.facts()[0]["validade"]["data"].endswith("-12-30")
    assert "30 dias" in say("reconfirma isso a cada 30 dias")
    f = perfil_vivo.facts()[0]
    assert not perfil_vivo.vencida(f) and perfil_vivo.vencida(f, date.today() + timedelta(days=31))
    say("isso vale para sempre")
    assert perfil_vivo.facts()[0]["validade"] == {"tipo": "permanente"}
    assert say("isso vale só até o dia que eu quiser").startswith("Não entendi até quando")


@pytest.mark.parametrize("texto", ["sexta", "amanha", "30 12", "fim do mes", "dia 5"])
def test_data_limite_nunca_no_passado(texto):
    assert mc._data_limite(texto) >= date.today()  # noqa: SLF001


def test_aniversario_vencido_nao_e_avisado():
    amanha = date.today() + timedelta(days=1)
    f, _ = perfil_vivo.add(f"Aniversário da Ana: {amanha.day}/{amanha.month:02d}")
    assert perfil_vivo.upcoming_birthdays()
    vencer(f)
    assert perfil_vivo.upcoming_birthdays() == []


# ------------------------------------------------------------------ privada e modo visitante
def test_privada_so_quando_perguntam_e_nunca_na_nuvem():
    say("anota que eu tenho alergia a camarão")  # saúde: privada por padrão
    assert perfil_vivo.facts()[0]["privada"] is True
    assert perfil_vivo.prompt_context("bom dia") == "" and memory.facts() == []
    assert "camarão" not in perfil_vivo.prompt_context("tem camarão no jantar")  # uma palavra só não basta
    assert "camarão" in perfil_vivo.prompt_context("e a minha alergia a camarão?")
    assert "camarão" not in say("o que você sabe de mim?")
    assert "camarão" in say("o que você lembra sobre camarão?")
    say("isso não é mais privado")
    assert perfil_vivo.facts()[0]["privada"] is False


@pytest.mark.parametrize("estado", [access.LOCKED, access.GUEST])
def test_bloqueado_ou_visitante_nao_fala_memoria(estado, credentials):
    perfil_vivo.add("Gosta de café sem açúcar")
    access.reset_for_tests(estado)
    for frase in ("o que você lembra sobre café?", "de onde você tirou isso?", "o que você sabe de mim?"):
        assert "açúcar" not in (say(frase) or "")
    assert perfil_vivo.prompt_context("café") == ""


# ------------------------------------------------------------------ frases que não são daqui e rotas
@pytest.mark.parametrize("frase", ["o que você sabe sobre buracos negros?", "como você sabe que a terra é redonda?",
                                   "esquece o alarme", "isso é muito legal"])
def test_frases_que_nao_captura(frase):
    norm = router._norm(frase)  # noqa: SLF001
    minhas = [registry.get(n) for n in _NOMES]
    assert len(minhas) == 9 and all(minhas)
    for sk in minhas:
        assert not any(t.search(norm) for t in sk.triggers), sk.name
        assert sk.parse is None or sk.parse(norm, frase) is None, sk.name


def test_rotas(credentials):
    from fastapi import HTTPException

    from routes import perfil as rotas

    f, _ = perfil_vivo.add("Gosta de café")
    run = asyncio.run
    r = run(rotas.ajustar_fact(f["id"], rotas.AjusteIn(validade={"tipo": "ate", "data": "2020-01-01"}, privada=True)))
    assert r["grupos"][0]["fatos"][0]["vencida"] is True and r["fato"]["privada"] is True
    with pytest.raises(HTTPException):
        run(rotas.ajustar_fact(f["id"], rotas.AjusteIn(validade={"tipo": "ate", "data": "amanhã"})))
    assert run(rotas.exportar())["memorias"][0]["texto"] == "Gosta de café"
    with pytest.raises(HTTPException):
        run(rotas.apagar_tudo(rotas.ApagarTudoIn(confirmar="sim")))
    assert textos() == ["Gosta de café"]
    assert run(rotas.apagar_tudo(rotas.ApagarTudoIn(confirmar="APAGAR TUDO")))["apagadas"] == 1


def test_editar_na_tela_troca_a_fonte():
    f, _ = perfil_vivo.add("Gosta de café", phrase="anota que eu gosto de café")
    novo = perfil_vivo.update(f["id"], text="Gosta de chá")
    assert novo["origem"]["como"] == "tela" and novo["origem"]["frase"] == ""
    assert datetime.fromisoformat(novo["origem"]["data"])
