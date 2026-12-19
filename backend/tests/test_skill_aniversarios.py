"""V9.6.3: não esquecer ninguém — aniversários com aviso uma semana antes e no dia, e mensagem no tom certo."""
import asyncio
from datetime import date, datetime, timedelta

import pytest

from core import safe_io
from core.skills import router
from modules import perfil_vivo
from skills import aniversarios as an


def say(phrase):
    return asyncio.run(router.try_fast_path(phrase))


@pytest.mark.parametrize("frase,esperado", [
    ("O aniversário da Ana é 12 de março", {"quem": "da Ana", "data": "03-12"}),
    ("aniversário da minha mãe é dia 05/05", {"quem": "da minha mãe", "data": "05-05"}),
    ("o aniversário do João é no dia 1 de janeiro", {"quem": "do João", "data": "01-01"}),
    ("a Ana Paula faz aniversário dia 3 de abril", {"quem": "de Ana Paula", "data": "04-03"}),
    ("minha irmã faz aniversário em 20/08", {"quem": "da minha irmã", "data": "08-20"}),
])
def test_cadastro_reconhece(frase, esperado):
    assert an.parse_cadastro(router._norm(frase), frase) == esperado


@pytest.mark.parametrize("frase", ["o aniversário da Ana é amanhã", "eu faço aniversário dia 3 de abril",
                                   "o aniversário da Ana é 31 de fevereiro", "anota que o aniversário da minha mãe é 12/03"])
def test_cadastro_nao_captura(frase):
    assert an.parse_cadastro(router._norm(frase), frase) is None


def test_anota_no_perfil_e_consulta(real_skills):
    r = say("o aniversário da minha mãe é 12 de março")
    assert r.speech == "Anotado: aniversário da sua mãe, 12 de março. Aviso uma semana antes e no dia."
    fatos = [f for f in perfil_vivo.facts() if f.get("aniversario")]
    assert [(f["texto"], f["aniversario"]) for f in fatos] == [("Aniversário da minha mãe: 12 de março", "03-12")]
    r = say("quando é o aniversário da minha mãe?")
    assert r.speech.startswith("O aniversário da sua mãe é ")
    assert r.cards[0]["data"]["tag"] == "ANIVERSÁRIOS" and r.cards[0]["data"]["rows"][0]["label"] == "Minha mãe"


def test_trocar_a_data_nao_duplica(real_skills):
    say("o aniversário da Ana é 12 de março")
    say("o aniversário da Ana é 13 de março")
    assert [f["aniversario"] for f in perfil_vivo.facts() if f.get("aniversario")] == ["03-13"]


def test_proximos_e_do_mes(real_skills):
    hoje = date.today()
    d = hoje + timedelta(days=2)
    say(f"o aniversário do João é {d.day:02d}/{d.month:02d}")
    r = say("próximos aniversários")
    assert r.speech.startswith("Aniversário do João, ")
    assert say("quais aniversários tem essa semana?").speech.startswith("Aniversário do João")


def test_sem_nenhum(real_skills):
    assert say("próximos aniversários").speech.startswith("Não tenho nenhum aniversário anotado")


@pytest.mark.parametrize("quem,estilo", [("da minha mãe", "família"), ("do meu chefe", "trabalho"), ("da Ana", "amizade")])
def test_tom(quem, estilo):
    assert an.tom(quem) == estilo


def test_mensagem(real_skills, monkeypatch):
    from services import llm_orchestrator
    from skills import clipboard_ai

    pedidos, copiado = [], []
    monkeypatch.setattr(llm_orchestrator, "ask_text", lambda p, **kw: pedidos.append(p) or "Feliz aniversário, mãe!")
    monkeypatch.setattr(clipboard_ai, "write_clipboard", lambda t: copiado.append(t) or True)
    r = say("sugere uma mensagem de parabéns pra minha mãe")
    assert r.speech == ("Pronto, senhor, uma mensagem para o aniversário da sua mãe. "
                        "Já está na área de transferência; é só colar.")
    assert "carinhoso" in pedidos[0] and "minha mãe" in pedidos[0]
    assert copiado == ["Feliz aniversário, mãe!"]
    assert r.cards[0]["data"]["source"] == "tom de família"


def test_mensagem_com_a_ia_fora(real_skills, monkeypatch):
    from services import llm_orchestrator

    def boom(p, **kw):
        raise RuntimeError("sem chave")

    monkeypatch.setattr(llm_orchestrator, "ask_text", boom)
    r = say("escreve os parabéns da Ana")
    assert r.ok is False and r.speech


def _b(dias, quem="da Ana", fid="f_1"):
    d = date(2026, 12, 10) + timedelta(days=dias)
    return {"fato": {"id": fid}, "quem": quem, "dias": dias, "data": d.isoformat()}


def test_avisos_semana_e_dia():
    agora = datetime(2026, 12, 10, 10, 0)
    got = an.avisos_devidos([_b(7), _b(0, fid="f_2"), _b(3, fid="f_3")], {}, agora)
    assert [g[1] for g in got] == [
        "Senhor, daqui a uma semana, dia 17, é o aniversário da Ana. Dá tempo de pensar num presente.",
        "Senhor, hoje é o aniversário da Ana. Se quiser, eu escrevo os parabéns: diga "
        "\"sugere uma mensagem de parabéns pra Ana\"."]
    assert an.avisos_devidos([_b(7)], {got[0][0]: "2026-12-10"}, agora) == []
    assert an.avisos_devidos([_b(7)], {}, agora.replace(hour=7)) == []


def test_servico_avisa_uma_vez(monkeypatch):
    from core import watchers

    monkeypatch.setattr(an, "AVISO_HORAS", (0, 24))
    perfil_vivo.add("Aniversário da Ana: " + an._data_texto(date.today().strftime("%m-%d")), how="dito")
    falas = []

    async def deliver(kind, text):
        falas.append(text)

    async def sleep(_s):
        raise asyncio.CancelledError

    monkeypatch.setattr(watchers, "deliver_alert", deliver)
    monkeypatch.setattr(an.asyncio, "sleep", sleep)
    for _ in range(2):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(an.avisos_aniversarios())
    assert len(falas) == 1 and falas[0].startswith("Senhor, hoje é o aniversário da Ana.")
    assert len(safe_io.read_json(an._PATH)) == 1
