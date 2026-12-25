"""V9.6.5: a pergunta da manhã (sono e ontem): quando pergunta, o que guarda, o que nunca diz, e as datas especiais."""
import asyncio
import json
import logging
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

from core import confirm, runtime, session, speech, turns, watchers
from core.skills import registry, router
from modules import access, atencao, datas_especiais as de, diario_saude as ds, memory, phrases, prefs
from routes import diario_saude as rota
from skills import diario_saude as skill

pytestmark = pytest.mark.usefixtures("real_skills")
HOJE = date.today()
ONTEM = HOJE - timedelta(days=1)
DEZ = datetime.combine(HOJE, datetime.min.time()).replace(hour=10, minute=5)
OITO = DEZ.replace(hour=8, minute=0)


@pytest.fixture(autouse=True)
def mundo(monkeypatch):
    e = {"tela": [], "voz": [], "avisos": [], "livre": True}
    skill._tentou.clear()  # noqa: SLF001
    ds._bom_dia.clear()  # noqa: SLF001
    ds.descartar_rascunho()
    ds.fechar()
    session.history.clear()
    session.pending_action = None

    async def mostra(ev):
        e["tela"].append(ev)

    async def fala(texto, *a, **k):
        confirm.falando(texto)
        session.busy = False
        e["voz"].append(texto)
        return True

    async def aviso(kind, texto, **k):
        e["avisos"].append(texto)
        k["ao_falar"](True)
        return "falar"

    async def ia(*a, **k):
        raise AssertionError("a IA não pode receber dado de saúde")

    monkeypatch.setattr(runtime.manager, "broadcast", mostra)
    monkeypatch.setattr(speech, "speak", fala)
    monkeypatch.setattr(speech, "say_quietly", fala)
    monkeypatch.setattr(watchers, "deliver_alert", aviso)
    monkeypatch.setattr(atencao, "pode_oferecer", lambda cat: e["livre"])
    monkeypatch.setattr(atencao, "_presente", lambda: True)
    monkeypatch.setattr(turns, "generate_jarvis_response", ia)
    yield e
    session.pending_action = None


def pergunta(agora=DEZ):
    return asyncio.run(skill.rodada(agora))


def diz(frase):
    async def roda():
        r = await turns.handle_turn(frase, routine=False)
        await asyncio.sleep(0)
        return r
    session.busy = False
    return asyncio.run(roda())["response"]


def abre_manha():
    ds.marcar_perguntado(manha=True)


# ------------------------------------------------------------------ quando
def test_sem_bom_dia_pergunta_as_dez_e_uma_vez_so(mundo):
    assert pergunta(OITO) == ""
    assert pergunta() == "como" and mundo["avisos"] == [phrases.POOLS["manha_sono"][0]]
    assert pergunta(DEZ + timedelta(minutes=40)) == "" and pergunta(DEZ.replace(hour=20)) == ""


def test_depois_do_bom_dia_pergunta_sem_esperar_as_dez():
    ds.bom_dia_terminou(OITO)
    assert pergunta(OITO + timedelta(seconds=5)) == ""  # deixa a última frase respirar
    assert pergunta(OITO + timedelta(seconds=40)) == "como"
    assert pergunta() == ""


def test_horario_escolhido_vale_no_lugar_do_bom_dia():
    diz("me pergunta como foi a noite às 9h")
    p = prefs.get_all()
    assert (p["checkin_saude_hora"], p["checkin_saude_bom_dia"]) == ("09:00", False)
    ds.bom_dia_terminou(OITO)
    assert pergunta(OITO + timedelta(minutes=1)) == "" and pergunta(DEZ.replace(hour=9)) == "como"
    diz("check-in depois do bom dia")
    assert prefs.get_all()["checkin_saude_bom_dia"] is True


def test_calado_no_jogo_e_com_visita(mundo, monkeypatch):
    mundo["livre"] = False
    assert pergunta() == ""
    mundo["livre"] = True
    monkeypatch.setattr(access, "familia", lambda: True)
    assert pergunta() == "" and mundo["avisos"] == []


def test_o_horario_antigo_de_fabrica_passa_para_a_manha_e_o_escolhido_fica(isolated_data):
    from core import safe_io

    for antes, depois in (("20:00", "10:00"), ("21:30", "21:30")):
        safe_io.write_json(prefs._SETTINGS_PATH, {"checkin_saude_hora": antes})  # noqa: SLF001
        assert prefs.get_all()["checkin_saude_hora"] == depois
    prefs.update({"checkin_saude_hora": "20:00"})  # escolhido depois: não volta para as dez
    assert prefs.get_all()["checkin_saude_hora"] == "20:00"


@pytest.mark.parametrize("modo,marca", [("morning", True), ("evening", False)])
def test_so_o_briefing_da_manha_chama_a_pergunta(monkeypatch, modo, marca):
    from core import briefing_flow

    class Musica:
        async def wait_pause(self): ...
        async def wait_ready(self, say=None): ...
        async def finish(self, canceled): ...

    chamou = []
    monkeypatch.setattr(ds, "bom_dia_terminou", lambda: chamou.append(1))
    dados = {"mode": modo, "title": "BRIEFING", "tabs": [], "greeting": "Bom dia.", "opening_speech": "", "opening": "x", "opening_sub": "", "readiness": None,
             "closing": "Hoje, foco.", "speech": "", "segments": []}
    asyncio.run(briefing_flow.run_sequence("bom dia", session.turn_id, dados, 10, music=Musica()))
    assert bool(chamou) is marca


# ------------------------------------------------------------------ respostas
def test_conversa_inteira_guarda_com_data_e_fonte_so_depois_do_sim(mundo, caplog, monkeypatch):
    monkeypatch.setattr(de, "nome", lambda d, com_pessoas=False: "")
    caplog.set_level(logging.DEBUG)
    abre_manha()
    r1 = diz("dormi mal")
    assert "ontem" in r1.lower() and "mal" not in r1
    r2 = diz("trabalhei demais e vi um filme")
    assert r2 == ds.CONFIRMA_MANHA and ds.ler()["days"] == {}  # ainda não guardou
    assert diz("sim").startswith("Guardado só aqui")
    d = ds.ler()["days"]
    assert d[HOJE.isoformat()]["sono"] == "mal" and d[ONTEM.isoformat()]["dia"] == "trabalhei demais e vi um filme"
    assert all(d[k]["fonte"] == f"pergunta da manhã de {HOJE:%d/%m}" for k in d)
    # sigilo: nem voz, nem log, nem conversa, nem arquivo aberto, nem o aviso para a tela
    tudo = " ".join([*mundo["voz"], caplog.text, json.dumps(session.history, ensure_ascii=False), json.dumps(memory.get_memory(), ensure_ascii=False, default=str),
                     json.dumps(mundo["tela"], ensure_ascii=False, default=str), ds._caminho().read_text(encoding="utf-8")])  # noqa: SLF001
    assert "dormi mal" not in tudo and "trabalhei" not in tudo


def test_nao_na_confirmacao_nao_guarda():
    abre_manha()
    diz("bem")
    diz("pular")
    assert diz("não") == "Tudo bem, senhor. Não guardei nada."
    assert ds.ler()["days"] == {} and ds.rascunho() is None and ds.checkin_aberto() == ""


def test_hoje_nao_encerra_na_hora_e_espaca():
    abre_manha()
    assert diz("hoje não") == "Tudo bem, senhor. Hoje não pergunto mais."
    c = ds.ler()["checkin"]
    assert (c["estado"], c["recusas"]) == ("recusado", 1) and pergunta() == ""


def test_hoje_nao_no_meio_descarta_sem_contar_recusa():
    abre_manha()
    diz("dormi bem")
    assert diz("hoje não") == "Tudo bem, senhor. Não guardei nada."
    assert ds.ler()["checkin"]["recusas"] == 0 and ds.ler()["days"] == {}


def test_pular_as_duas_conta_como_hoje_nao():
    abre_manha()
    assert "ontem" in diz("pular").lower()
    assert "Hoje não pergunto mais" in diz("pular")
    assert ds.ler()["checkin"]["recusas"] == 1


def test_corrige_falando_antes_do_sim():
    prefs.update({"checkin_saude_dia": False})
    abre_manha()
    assert diz("dormi bem") == ds.CONFIRMA_MANHA
    assert diz("dormi muito mal") == ds.CONFIRMA_MANHA
    diz("sim")
    assert ds.ler()["days"][HOJE.isoformat()]["sono"] == "muito mal"


def test_ontem_ja_contado_nao_pergunta_de_novo():
    ds.contar_dia("foi bom", datetime.combine(ONTEM, datetime.min.time()).replace(hour=21))
    abre_manha()
    assert diz("bem") == ds.CONFIRMA_MANHA


def test_rascunho_vence_sem_guardar(monkeypatch):
    abre_manha()
    diz("bem")
    agora = ds.time.monotonic()
    monkeypatch.setattr(ds.time, "monotonic", lambda: agora + ds.ABERTO_S + 1)
    with pytest.raises(ValueError):
        ds.guardar_manha()
    assert ds.ler()["days"] == {}


@pytest.mark.parametrize("frase", ["abre o spotify", "que horas são", "toca uma música", "bom dia", "como foi o jogo ontem?"])
def test_pedido_comum_no_meio_nao_vira_resposta(frase):
    abre_manha()
    assert ds.resposta_ao_checkin(frase) is None
    ds.responder_manha({"sono": "bem"})
    assert ds.checkin_aberto() == "ontem" and ds.resposta_ao_checkin(frase) is None


@pytest.mark.parametrize("frase,sono", [("dormi muito bem", "muito bem"), ("foi ótima", "muito bem"), ("bem", "bem"), ("a noite foi tranquila", "bem"), ("mais ou menos", "mais ou menos"),
                                        ("dormi pouco", "mais ou menos"), ("nada bem", "mal"), ("dormi mal", "mal"), ("não dormi nada", "muito mal")])
def test_entende_como_dormiu(frase, sono):
    assert ds.sono_na_frase(frase)["sono"] == sono


def test_frase_solta_so_vale_com_dormi():
    assert ds.sono_na_frase("bem", solto=True) == {} and ds.privada("dormi mal, energia 2") and not ds.privada("tudo bem")
    assert ds.sono_na_frase("dormi mal, energia 2", solto=True) == {"sono": "mal", "energia": 2}


def test_crise_no_relato_de_ontem_recebe_ajuda_e_nao_guarda():
    abre_manha()
    diz("mal")
    r = asyncio.run(rota.checkin(rota.CheckinIn(ontem="quero morrer")))
    assert "188" in r["fala"] and ds.rascunho() is None and ds.ler()["days"] == {}


def test_abrir_o_checkin_volta_para_a_da_manha_e_depois_dela_pergunta_como_esta():
    abre_manha()
    assert diz("abre o check-in") == phrases.POOLS["manha_sono"][0] and ds.checkin_aberto() == "sono"
    diz("hoje não")
    assert diz("abre o check-in") == ds.PERGUNTA and ds.checkin_aberto() == "como"


# ------------------------------------------------------------------ tela, corrigir e apagar
def test_toque_na_tela_faz_o_mesmo_caminho():
    abre_manha()
    r = asyncio.run(rota.checkin(rota.CheckinIn(sono="bem")))
    assert r["manha"]["passo"] == "ontem"
    r = asyncio.run(rota.checkin(rota.CheckinIn(ontem="foi corrido")))
    assert r["manha"]["passo"] == "confirmar" and (r["manha"]["sono"], r["manha"]["ontem"]) == ("bem", "foi corrido")
    r = asyncio.run(rota.guardar_manha())
    assert r["manha"]["passo"] == "" and len(r["registros"]) == 2 and not confirm.pending()
    with pytest.raises(HTTPException) as e:
        asyncio.run(rota.guardar_manha())
    assert e.value.status_code == 409


def test_corrigir_e_apagar_o_sono():
    ds.anotar_sono("bem", 4)
    r = ds.registros()[0]
    assert r["texto"] == f"Você disse que dormiu bem e estava com energia 4 de 5 em {HOJE:%d/%m}"
    ds.corrigir(r["id"], {"sono": "mal"})
    with pytest.raises(ValueError):
        ds.corrigir(r["id"], {"sono": "inventado"})
    r = ds.registros()[0]
    assert r["sono"] == "mal" and r["corrigido"]
    assert ds.apagar({r["id"]: r["versao"]}) == 1 and ds.registros() == []


def test_nada_de_sono_vai_para_a_ia():
    for nome in ("sono_registro", "sono_semana", "saude_guardar_manha", "saude_responder_checkin"):
        s = registry.get(nome)
        assert s.sensivel and not s.llm


# ------------------------------------------------------------------ datas especiais
def test_pergunta_de_ontem_lembra_a_data_sem_nome_de_ninguem(monkeypatch):
    assert skill.pergunta_de_ontem(datetime(2026, 12, 26, 9)) == "E ontem, Natal, como foi?"
    assert skill.pergunta_de_ontem(datetime(2027, 1, 2, 9)) == "E ontem, Ano Novo, como foi?"
    from modules import perfil_vivo

    monkeypatch.setattr(perfil_vivo, "validos", lambda: [{"id": "1", "texto": "Aniversário da Ana: 14 de julho", "aniversario": "07-14"}])
    assert "aniversário" in skill.pergunta_de_ontem(datetime(2026, 7, 15, 9)) and "Ana" not in skill.pergunta_de_ontem(datetime(2026, 7, 15, 9))
    assert "Ana" in de.nome(date(2026, 7, 14), com_pessoas=True)
    assert skill.pergunta_de_ontem(datetime(2026, 7, 18, 9)) == phrases.POOLS["manha_ontem"][0]


def test_festas_moveis():
    f = de.festas_do_ano(2026)
    assert (f[date(2026, 4, 5)], f[date(2026, 5, 10)], f[date(2026, 8, 9)], f[date(2026, 2, 17)]) == ("Páscoa", "Dia das Mães", "Dia dos Pais", "Carnaval")


def test_resumo_lembra_a_data_sem_cobrar(monkeypatch):
    monkeypatch.setattr(de, "nome", lambda d, com_pessoas=False: "Natal" if d == HOJE else "")
    ds.anotar_sono("mal")
    assert f"Nesses dias: Natal ({HOJE:%d/%m})." in ds.semana()


def test_marcar_ver_e_tirar_uma_data():
    def fala(frase):
        return asyncio.run(router.try_fast_path(frase))

    assert fala("marca 10 de maio como data especial: Formatura da Lu").speech == "Marcado, senhor: Formatura da Lu, dia 10/05. Lembro todo ano."
    assert fala("anota 12/06 como data importante").ok
    assert [x["value"] for x in fala("quais são minhas datas especiais?").cards[0]["data"]["rows"]] == ["Formatura da Lu", "data especial"]
    assert "Formatura da Lu" in de.nome(date(2031, 5, 10), com_pessoas=True) and "Lu" not in de.nome(date(2031, 5, 10))
    r = fala("desmarca a data especial formatura da lu")
    assert r.pending and len(de.marcadas()) == 2  # só com o "sim"
    confirm.registrar(r.speech)
    asyncio.run(confirm.answer("sim"))
    assert [x["nome"] for x in de.marcadas()] == ["data especial"]


def test_arquivo_de_datas_ilegivel_nao_e_trocado():
    de._PATH.write_text("{quebrado", encoding="utf-8")  # noqa: SLF001
    with pytest.raises(ValueError):
        de.marcar(HOJE, "x")
