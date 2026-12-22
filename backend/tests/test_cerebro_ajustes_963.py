"""V9.6.3: ajustes da revisão do segundo cérebro (nota antiga com dado de acesso, apagar só o que foi confirmado)."""
import asyncio

import pytest

from core import confirm, safe_io
from core.skills import router
from modules import anotacoes, memory_index
from services import llm_orchestrator

ANTIGA = {"id": 1, "texto": "senha do banco para a viagem é 9988", "quando": "02/03 às 10:00"}
NORMAL = {"id": 2, "texto": "Comprar adaptador para a viagem", "quando": "03/03 às 10:00"}


@pytest.fixture(autouse=True)
def _notas(real_skills):
    safe_io.write_json(anotacoes._PATH, [ANTIGA, NORMAL])  # noqa: SLF001


def pedir(frase):
    return asyncio.run(router.try_fast_path(frase))


def test_nota_antiga_com_acesso_fora_da_busca():
    assert memory_index.search("9988") == [] and memory_index.search("senha banco") == []
    assert [r["title"] for r in memory_index.search("viagem", kinds=["nota"])] == [NORMAL["texto"]]


def test_indice_que_ja_tinha_a_nota_e_refeito():
    memory_index.refresh()
    con = memory_index._connect()  # noqa: SLF001
    con.execute("INSERT INTO docs (kind, title, body, at) VALUES ('nota', 'x', ?, '')", (ANTIGA["texto"],))
    con.execute("UPDATE sources SET stamp = ? WHERE kind = 'nota'", (memory_index._stamp(anotacoes._PATH),))  # noqa: SLF001
    con.commit()
    con.close()
    assert memory_index.search("9988") == []


def test_o_que_eu_sei_nao_mostra_e_avisa():
    r = pedir("o que eu sei sobre a viagem?")
    assert "adaptador" in r.speech and "1 nota antiga com dado de acesso" in r.speech and "9988" not in r.speech + str(r.cards)
    r = pedir("o que eu sei sobre o banco?")
    assert "não tenho o que mostrar" in r.speech and "9988" not in r.speech + str(r.cards)


def test_nem_na_ia_nem_nas_ligacoes(monkeypatch):
    pedidos = []
    monkeypatch.setattr(llm_orchestrator, "ask_text", lambda p, **k: pedidos.append(p) or "Resumo.")
    pedir("resume o que eu sei sobre a viagem")
    assert len(pedidos) == 1 and "9988" not in pedidos[0]
    r = pedir("anota no assunto viagem: levar dinheiro do banco na viagem")
    assert "9988" not in r.speech + str(r.cards)
    assert len(anotacoes.listar()) == 3  # a antiga continua no bloco: quem apaga é o senhor


def test_nota_criada_entre_a_pergunta_e_o_sim_fica():
    assert "Apago todas as suas 2 anotações" in pedir("apaga todas as anotações").speech
    nova = anotacoes.adicionar("Levar casaco")
    assert "Apaguei 2 anotações" in asyncio.run(confirm.answer("sim"))
    assert [n["id"] for n in anotacoes.listar()] == [nova["id"]]
