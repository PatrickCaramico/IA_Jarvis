"""V9.6.3: lista de compras inteligente — setores, quantidade, "o que falta comprar?" e recorrentes."""
import asyncio
from datetime import datetime, timedelta

import pytest

from core import safe_io
from core.skills import router
from modules import shopping


def say(text):
    return asyncio.run(shopping.handle_voice(text))


@pytest.mark.parametrize("item,setor", [
    ("Banana", "Hortifruti"), ("Pão francês", "Padaria"), ("Leite", "Frios e laticínios"),
    ("Ovos", "Carnes e ovos"), ("Café", "Mercearia"), ("Detergente", "Limpeza"),
    ("Papel higiênico", "Higiene"), ("Ração", "Pet"), ("Pilha", "Outros"), ("Coca zero", "Bebidas"),
])
def test_setor(item, setor):
    assert shopping.setor_de(item) == setor


@pytest.mark.parametrize("raw,esperado", [
    ("2 litros de leite", ("Leite", "2 litros")), ("1kg de carne", ("Carne", "1kg")),
    ("3 pacotes de café", ("Café", "3 pacotes")), ("meia dúzia de ovos", ("Ovos", "meia dúzia")),
    ("2 sabonetes", ("Sabonetes", "2")), ("leite", ("Leite", "")),
])
def test_quantidade(raw, esperado):
    assert shopping.split_qtd(raw) == esperado


def test_adiciona_com_quantidade_e_setor():
    assert say("coloca 2 litros de leite e detergente na lista") == \
        "Coloquei 2 litros de leite e detergente na lista de compras."
    itens = shopping.list_items()
    assert [(i["texto"], i["qtd"], i["setor"]) for i in itens] == [
        ("Leite", "2 litros", "Frios e laticínios"), ("Detergente", "", "Limpeza")]
    say("coloca 3 litros de leite na lista")  # já estava: só muda a quantidade
    assert shopping.list_items()[0]["qtd"] == "3 litros"


def test_o_que_falta_comprar_agrupa_por_setor():
    assert say("o que falta comprar?") == "A lista de compras está vazia, senhor."
    say("coloca banana, pão, leite, detergente e arroz na lista")
    assert say("Jarvis, o que falta comprar?") == (
        "Na lista de compras, 5 itens. Hortifruti: banana. Padaria: pão. Frios e laticínios: leite. "
        "Mercearia: arroz. Limpeza: detergente.")


def test_itens_antigos_ganham_setor_na_leitura():
    safe_io.write_json(shopping._PATH, [{"id": 1, "texto": "Sabonete", "comprado": False}])
    assert shopping.list_items()[0]["setor"] == "Higiene"


def _historico(texto, dias_atras):
    hoje = datetime.now()
    safe_io.write_json(shopping.HIST_PATH, {texto.lower(): {
        "texto": texto, "datas": [(hoje - timedelta(days=d)).strftime("%Y-%m-%d") for d in dias_atras]}})


def test_comprei_vai_para_o_historico():
    say("coloca café na lista")
    say("comprei o café")
    hist = safe_io.read_json(shopping.HIST_PATH)
    assert hist["cafe"]["datas"] == [datetime.now().strftime("%Y-%m-%d")]


def test_caixinha_da_tela_tambem_conta():
    shopping.add(["Arroz"])
    item = shopping.list_items()[0]
    shopping.set_bought(item["id"], True)
    shopping.set_bought(item["id"], True)  # marcar de novo não conta duas vezes
    assert len(safe_io.read_json(shopping.HIST_PATH)["arroz"]["datas"]) == 1


def test_acabando_pelo_ritmo():
    _historico("Café", [21, 14, 7])  # a cada 7 dias; a última foi há 7
    assert [s["texto"] for s in shopping.acabando()] == ["Café"]
    assert say("o que está acabando?").startswith("Pelo seu ritmo, devem estar acabando: café.")
    say("coloca café na lista")  # já na lista: não sugere mais
    assert shopping.acabando() == []


def test_nao_sugere_cedo_nem_com_pouco_historico():
    _historico("Café", [20, 10, 2])  # a cada 9 dias; a última foi há 2
    assert shopping.acabando() == []
    _historico("Café", [14, 7])  # só 2 compras
    assert shopping.acabando() == []
    assert say("o que está acabando?").startswith("Ainda não vi nada acabando")


def test_o_que_falta_lembra_do_que_acaba():
    _historico("Café", [21, 14, 7])
    say("coloca pão na lista")
    assert say("o que falta comprar") == "Na lista de compras: pão. Talvez esteja acabando também: café."


def test_historico_estragado_nao_quebra_o_comprei():
    shopping.HIST_PATH.write_text("{estragado", encoding="utf-8")
    say("coloca leite na lista")
    assert say("comprei o leite") == "Marquei leite como comprado."


@pytest.mark.parametrize("frase", ["o que falta comprar?", "o que está acabando em casa?", "sugere compras"])
def test_skills_nao_roubam(real_skills, frase):
    assert asyncio.run(router.try_fast_path(frase)) is None
