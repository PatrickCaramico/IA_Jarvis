"""V9.6.5: falas que variam sem repetir, iguais na voz e no texto, e humor raro."""
import asyncio

import pytest

from core import session
from core.skills import executor
from modules import access, atencao, phrases, quick_replies
from services import llm_orchestrator as ia

CONVERSA = ["feito", "anotado", "certo", "espera", "erro", "demorou", "resto_tela", "obrigado", "despedida", "despedida_noite", "tudo_bem", "oferta"]


@pytest.fixture(autouse=True)
def varia(monkeypatch):
    monkeypatch.setattr(phrases, "VARIAR", True)
    monkeypatch.setattr(phrases, "_recent", None)
    monkeypatch.setattr(phrases, "_ultima", "")
    monkeypatch.setattr(phrases, "_humor_em", 0.0)
    monkeypatch.setattr(phrases, "_humor_pode", lambda agora=None: False)


@pytest.mark.parametrize("key", CONVERSA)
def test_nunca_repete_em_sequencia(key):
    falas = [phrases.frase(key, who=", Ana", title="abrir o mapa") for _ in range(40)]
    assert all(a != b for a, b in zip(falas, falas[1:])) and len(set(falas)) >= 3
    assert not any("~" in f or "{" in f for f in falas)


def test_troca_so_o_comeco_e_guarda_o_resto():
    vistas = {phrases.variar("Anotado, senhor. Comprar leite.") for _ in range(30)}
    assert len(vistas) >= 3 and all(v.endswith(" Comprar leite.") for v in vistas)


@pytest.mark.parametrize("texto", ["Pronto, senhor. O que vai ser?", "Pronto para trabalhar", "Prontos os 3 arquivos.", "Hoje é sexta.", "",
                                   "Certo, senhor. Apago mesmo?"])
def test_nao_mexe_em_pergunta_nem_em_outra_frase(texto):
    assert phrases.variar(texto) == texto


def test_humor_raro_e_nunca_na_hora_errada(monkeypatch):
    monkeypatch.undo()
    monkeypatch.setattr(phrases, "_recent", {})
    monkeypatch.setattr(phrases, "_humor_em", 0.0)
    monkeypatch.setattr(phrases, "_save", lambda: None)
    from datetime import datetime

    dia = datetime(2026, 12, 26, 15)
    monkeypatch.setattr(access, "is_restricted", lambda: False)
    for ctx, pode in (("livre", True), ("gamer", False), ("foco", False), ("noite", False), ("silencio", False), ("estudio", False)):
        monkeypatch.setattr(atencao, "contexto", lambda c=ctx: c)
        assert phrases._humor_pode(dia) is pode  # noqa: SLF001
    monkeypatch.setattr(atencao, "contexto", lambda: "livre")
    assert phrases._humor_pode(dia.replace(hour=3)) is False  # noqa: SLF001
    monkeypatch.setattr(access, "is_restricted", lambda: True)
    assert phrases._humor_pode(dia) is False  # noqa: SLF001
    monkeypatch.setattr(access, "is_restricted", lambda: False)
    monkeypatch.setattr(access, "familia", lambda: "pausada")  # o rosto liberou o pedido, mas a visita continua na sala
    assert phrases._humor_pode(dia) is False  # noqa: SLF001
    monkeypatch.setattr(access, "familia", lambda: "")
    real = phrases._humor_pode  # noqa: SLF001
    monkeypatch.setattr(phrases, "_humor_pode", lambda agora=None: real(dia))
    graca = [f.removeprefix("~") for f in phrases.POOLS["feito"] if f.startswith("~")]
    assert sum(phrases.pick("feito") in graca for _ in range(200)) == 1  # uma vez, e só volta 45 min depois


def test_obrigado_e_tchau_variam_mas_o_editado_fica(monkeypatch):
    assert len({quick_replies.match("obrigado", "Ana") for _ in range(20)}) >= 3
    assert len({quick_replies.match("tchau", "Ana") for _ in range(20)}) >= 2
    monkeypatch.setattr(quick_replies, "_load_custom", lambda: [{"perguntas": ["tchau"], "resposta": "Fui!"}])
    assert {quick_replies.match("tchau", "Ana") for _ in range(5)} == {"Fui!"}


def test_variacao_nao_depende_da_ordem_nem_da_pergunta(monkeypatch):
    monkeypatch.setattr(quick_replies, "_load_custom", lambda: [
        {"perguntas": ["obrigado", "agradecido"], "resposta": ["Sempre às ordens, {nome}."], "nota": "minha"}, {"perguntas": ["falou"], "resposta": []}])
    assert len({quick_replies.match("agradecido", "Ana") for _ in range(20)}) >= 3


@pytest.mark.parametrize("key", ["erro", "demorou"])
@pytest.mark.parametrize("title", ["retrospectiva do ano", "abrir o mapa"])
def test_titulo_coisa_ou_acao_cabe_na_frase(key, title):
    for molde in phrases.POOLS[key]:
        antes = molde[:molde.lower().index("{title}")]
        assert not antes or antes.endswith((": ", "concluir ")), molde
        assert title in phrases._preencher(molde, {"title": title}).lower()  # noqa: SLF001


def test_erro_calmo_sem_detalhe_tecnico():
    for _ in range(20):
        fala = phrases.frase("erro", title="abrir o mapa")
        assert "abrir o mapa" in fala.lower() and "log" not in fala.lower()


def test_skill_que_falha_usa_o_banco(real_skills, monkeypatch):
    from skills import festas

    monkeypatch.setattr(festas.festas, "retrospectiva", lambda ano: 1 / 0)
    fala = asyncio.run(executor.execute("retrospectiva_do_ano", {})).speech
    assert "retrospectiva" in fala.lower()


def test_ia_recebe_as_aberturas_ja_usadas(monkeypatch):
    monkeypatch.setattr(session, "history", [
        {"role": "assistant", "content": "Claro, senhor. O mar é azul."},
        {"role": "assistant", "content": "A consulta da Ana é às nove da manhã de quinta. Leve os exames."}])
    assert ia._aberturas() == ["Claro, senhor."]  # noqa: SLF001 - frase com assunto não vai junto


@pytest.mark.parametrize("curta", ["Consulta da Ana amanhã.", "Consulta amanhã cedo.", "Bruno chegou agora.", "Dentista às 15.", "Sua mãe ligou."])
def test_abertura_curta_mas_pessoal_nao_vai_para_a_ia(monkeypatch, curta):
    monkeypatch.setattr(session, "history", [{"role": "assistant", "content": f"{curta} Quer que eu lembre?"}, {"role": "assistant", "content": "Claro, senhor. É azul."}])
    assert ia._aberturas() == ["Claro, senhor."]  # noqa: SLF001
