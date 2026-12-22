"""V9.6.3: ajustes da revisão da memória com fonte (migração, prazo, privada, purga, lote confirmado, validade)."""
import asyncio
import json
from datetime import date, datetime, timedelta

import pytest

from core import confirm, session
from core.skills import router
from modules import acoes, memory, memory_index, perfil_vivo as pv


@pytest.fixture(autouse=True)
def _limpo(real_skills):
    session.history.clear()
    yield
    session.history.clear()


def say(frase):
    r = asyncio.run(router.try_fast_path(frase))
    return r.speech if r else None


def textos():
    return [f["texto"] for f in pv.facts()]


def fatos_no_arquivo(n, como="dito", confirmado="2026-12-01"):
    fatos = [{"id": f"f_{i}", "texto": f"Coleciona o selo numero {i:04d}", "categoria": "gostos",
              "origem": {"frase": "", "data": "2026-12-01T10:00:00", "como": como}, "confianca": 1.0,
              "confirmado_em": confirmado, "criado_em": "2026-12-01T10:00:00"} for i in range(n)]
    pv._PATH.write_text(json.dumps({"versao": 1, "fatos": fatos}), encoding="utf-8")  # noqa: SLF001


def memoria_antiga(*itens):
    memory._PATH.write_text(json.dumps({"facts": list(itens), "routine": [], "preferences": {}, "conversation": []}),  # noqa: SLF001
                            encoding="utf-8")


# ------------------------------------------------------------------ 1. migração
def test_perfil_quase_cheio_nao_perde_nada_da_memoria_antiga():
    fatos_no_arquivo(295)
    memoria_antiga(*[{"text": f"Lembranca antiga {i:02d}", "created_at": "2026-01-01T10:00:00"} for i in range(20)])
    t = textos()
    assert len(t) == 315 and all(f"Lembranca antiga {i:02d}" in t for i in range(20)) and "Coleciona o selo numero 0000" in t
    assert memory.listas_antigas() == []
    pv.add("Gosta de pudim", how="tela")  # gravar de novo também não corta o que o senhor disse
    assert len(textos()) == 316


def test_passando_do_limite_so_sai_deducao_nao_confirmada():
    fatos_no_arquivo(300, como="conversa", confirmado=None)
    pv.add("Gosta de pudim", how="tela")
    t = textos()
    assert len(t) == 300 and "Gosta de pudim" in t and "Coleciona o selo numero 0000" not in t


def test_se_algo_nao_coube_a_origem_fica(monkeypatch):
    memoria_antiga({"text": "Lembranca antiga", "created_at": "2026-01-01T10:00:00"})
    monkeypatch.setattr(pv, "_cortar", lambda fatos: [])
    pv.facts()
    assert [x["text"] for x in memory.listas_antigas()] == ["Lembranca antiga"]


def test_duplicado_da_migracao_mantem_fonte_e_categoria():
    fatos_no_arquivo(1, como="memoria", confirmado=None)
    memoria_antiga({"text": "Coleciona o selo numero 0000", "created_at": "2025-05-05T10:00:00", "source": "missao", "category": "rotina"})
    f = pv.facts()[0]
    assert len(textos()) == 1 and f["origem"]["como"] == "missao" and f["origem"]["data"].startswith("2025-05-05")
    assert [o["como"] for o in f["outras_origens"]] == ["memoria"] and f["categoria_antiga"] == "rotina"


# ------------------------------------------------------------------ 2. reconfirmar a cada X dias
def test_reconfirmar_conta_de_quando_foi_pedido():
    f, _ = pv.add("Gosta de pudim")
    data = pv._load()  # noqa: SLF001
    data["fatos"][0]["confirmado_em"] = (date.today() - timedelta(days=40)).isoformat()
    pv._save(data)  # noqa: SLF001
    f = pv.ajustar(f["id"], validade={"tipo": "reconfirmar", "dias": 30})
    assert f["confirmado_em"] == (date.today() - timedelta(days=40)).isoformat()  # não vale como confirmação
    assert not pv.vencida(f) and not pv.vencida(f, date.today() + timedelta(days=30))
    assert pv.vencida(f, date.today() + timedelta(days=31))


# ------------------------------------------------------------------ 3. privada
def test_uma_palavra_em_comum_nao_leva_a_privada_para_a_ia():
    pv.add("Faz terapia toda terça às 18h com a doutora Marta")
    assert pv.facts()[0]["privada"]
    for frase in ("existe terapia para cachorro?", "marca reunião toda terça às 18h", "bom dia"):
        assert "terapia" not in pv.prompt_context(frase), frase
    for frase in ("que horas é minha terapia?", "a doutora Marta atende na terapia?"):
        assert "terapia" in pv.prompt_context(frase), frase


def test_busca_nao_mostra_privada_nem_dado_de_acesso_antigo():
    pv.add("Faz terapia com a doutora Marta")
    memory.add_conversation("anota que eu faço terapia com a doutora Marta", "Anotado.")
    memoria_antiga({"text": "A senha do cofre é 9988", "created_at": "2026-01-01T10:00:00"})
    pv.add("Gosta de pudim")
    assert memory_index.search("Marta") == [] and memory_index.search("9988") == []
    assert [r["title"] for r in memory_index.search("pudim")] == ["Gosta de pudim"]
    assert "Marta" in say("o que você lembra sobre a doutora Marta?")  # perguntando dela, ele responde


def test_indice_antigo_com_a_privada_e_refeito():
    pv.add("Gosta de pudim")
    memory_index.refresh()
    con = memory_index._connect()  # noqa: SLF001
    con.execute("INSERT INTO docs (kind, title, body, at) VALUES ('memoria', 'x', 'segredo zebra', '')")
    con.execute("UPDATE sources SET stamp = ? WHERE kind = 'memoria'", (memory_index._stamp(pv._PATH),))  # noqa: SLF001
    con.commit()
    con.close()
    assert memory_index.search("zebra") == []


# ------------------------------------------------------------------ 4. esquecer de verdade
def em_todo_lugar(palavra):
    onde = {"histórico": acoes._PATH, "conversas": memory._PATH}  # noqa: SLF001
    achou = [k for k, p in onde.items() if p.exists() and palavra in p.read_text(encoding="utf-8")]
    return achou + (["busca"] if memory_index.search(palavra) else [])


def test_esquecer_limpa_o_detalhe_do_historico():
    f, _ = pv.add("Gosta de pudim de leite")
    acoes.registrar(titulo="Anotar", nivel="acao", resultado="falha", detalhe="não gravei: gosta de pudim de leite")
    assert em_todo_lugar("pudim")
    pv.delete(f["id"])
    assert em_todo_lugar("pudim") == []


def test_apagar_tudo_limpa_tambem_as_pendencias():
    pv.record_pending("ligar para o dentista", "preciso ligar para o dentista")
    memory.add_conversation("preciso ligar para o dentista", "Quer um lembrete?")
    acoes.registrar(titulo="Oferta", nivel="acao", resultado="sucesso", frase="preciso ligar para o dentista")
    pv.add("Gosta de pudim")
    assert pv.apagar_tudo() == 1  # conta as memórias, não as pendências
    assert em_todo_lugar("dentista") == [] and pv.pendings() == []


def test_copia_removida_na_correcao_tambem_sai():
    fatos_no_arquivo(2)
    data = pv._load()  # noqa: SLF001
    for x, frase in zip(data["fatos"], ("", "anota que eu treino às 18h na praia")):
        x["texto"], x["origem"]["frase"] = "Treina às 18h na praia", frase
    pv._save(data)  # noqa: SLF001
    memory.add_conversation("anota que eu treino às 18h na praia", "Anotado.")
    pv.corrigir("f_0", "Treina às 19h no clube")
    assert textos() == ["Treina às 19h no clube"] and em_todo_lugar("praia") == []


# ------------------------------------------------------------------ 5. apaga só o que foi confirmado
def test_memoria_nova_entre_a_pergunta_e_o_sim_fica():
    for x in ("Viagem para Lisboa em maio", "Viagem com a irmã Bia", "Viagem de trem noturno", "Viagem com mala pequena"):
        pv.add(x)
    fala = memory.handle_voice("esqueca a viagem", "esqueça a viagem")
    assert "apaga 4 memórias" in fala and "Lisboa" in fala and "e mais 1" in fala
    pv.add("Viagem precisa de adaptador")
    assert "Apaguei 4 memórias" in asyncio.run(confirm.answer("sim"))
    assert textos() == ["Viagem precisa de adaptador"]


# ------------------------------------------------------------------ 6. a validade não some calada
def _sexta():
    return (date.today() + timedelta(days=5)).isoformat()


def test_corrigir_mantem_o_prazo_e_diz():
    f, _ = pv.add("Treina às 18h")
    pv.ajustar(f["id"], validade={"tipo": "ate", "data": _sexta()})
    pv.focar(f["id"])
    d = date.fromisoformat(_sexta())
    assert say("isso mudou: agora é às 19h").endswith(f"Continua valendo só até {d.day}/{d.month:02d}.")
    assert pv.facts()[0]["validade"] == {"tipo": "ate", "data": _sexta()}
    pv.update(f["id"], text="Treina às 20h")
    pv.add("Treina às 20h")
    assert pv.facts()[0]["validade"]["tipo"] == "ate"


def test_prazo_que_ja_passou_sai_e_e_avisado():
    f, _ = pv.add("Treina às 18h")
    ontem = (date.today() - timedelta(days=1)).isoformat()
    for acao in (lambda: say("isso mudou: agora é às 19h"), lambda: say("isso ainda vale")):
        pv.ajustar(f["id"], validade={"tipo": "ate", "data": ontem})
        pv.focar(f["id"])
        assert "ficou sem prazo" in acao()
        assert pv.facts()[0]["validade"] == {"tipo": "permanente"}
    pv.ajustar(f["id"], validade={"tipo": "ate", "data": ontem})
    assert pv.update(f["id"], text="Treina às 21h")["prazo_saiu"] is True  # a tela avisa
    assert "prazo_saiu" not in pv.facts()[0]


def test_reconfirmar_continua_depois_de_corrigir():
    f, _ = pv.add("Treina às 18h")
    pv.ajustar(f["id"], validade={"tipo": "reconfirmar", "dias": 30})
    pv.corrigir(f["id"], "Treina às 19h")
    assert pv.facts()[0]["validade"]["dias"] == 30 and datetime.fromisoformat(pv.facts()[0]["validade"]["desde"])
