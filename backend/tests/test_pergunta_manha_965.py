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
    assert {r["fonte"] for r in ds.registros()} == {f"pergunta da manhã de {HOJE:%d/%m}"}
    # sigilo: nem voz, nem log, nem conversa, nem arquivo aberto, nem o aviso para a tela
    tudo = " ".join([*mundo["voz"], caplog.text, json.dumps(session.history, ensure_ascii=False), json.dumps(memory.get_memory(), ensure_ascii=False, default=str),
                     json.dumps(mundo["tela"], ensure_ascii=False, default=str), ds._caminho().read_text(encoding="utf-8")])  # noqa: SLF001
    assert "dormi mal" not in tudo and "trabalhei" not in tudo


def test_nao_na_confirmacao_nao_guarda():
    abre_manha()
    diz("bem")
    diz("pular")
    assert "corrijo" in diz("não") and ds.rascunho()  # o primeiro "não" pergunta o que corrigir; o rascunho continua
    assert diz("deixa pra lá") == "Tudo bem, senhor. Não guardei nada."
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

    assert fala("marca 10 de maio como data especial: Formatura da Lu").speech == "Marcado, senhor: dia 10/05. Lembro todo ano."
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


# ------------------------------------------------------------------ revisão do #266
NATURAIS_SONO = [("dormi mal porque acordei várias vezes", "mal"), ("bom dia, dormi mal porque fez calor", "mal"), ("foi boa, acordei uma vez só", "bem"),
                 ("não dormi muito bem", "mal"), ("dormi bem mal", "muito mal"), ("acordei várias vezes de madrugada", ""), ("o vizinho fez barulho até as três", ""),
                 ("dormi bem tarde", ""), ("me senti cansado a noite toda", "")]
NATURAIS_ONTEM = ["a ceia foi ótima", "abri os presentes com a família", "saí com a Ana", "me senti sozinho", "mandei mensagem para todo mundo", "quem cozinhou fui eu",
                  "como sempre, muita comida", "Bruno veio jantar", "muita gente em casa"]


def vazou(mundo, caplog, frase):
    tudo = " ".join([*mundo["voz"], caplog.text, json.dumps(session.history, ensure_ascii=False), json.dumps(memory.get_memory(), ensure_ascii=False, default=str),
                     json.dumps(mundo["tela"], ensure_ascii=False, default=str), json.dumps(event_log_todo(), ensure_ascii=False, default=str)])
    return frase in tudo


def event_log_todo():
    from modules import event_log

    return event_log.list_events(200)


@pytest.mark.parametrize("frase,sono", NATURAIS_SONO)
def test_frase_natural_de_sono_nunca_sai_do_diario(mundo, caplog, frase, sono):
    caplog.set_level(logging.DEBUG)
    abre_manha()
    r = diz(frase)
    assert not vazou(mundo, caplog, frase)
    if sono:
        assert ds.rascunho()["sono"] == sono and ds.checkin_aberto() == "ontem"
    else:
        assert "não anotei" in r and ds.rascunho() is None and ds.checkin_aberto() == "sono"


@pytest.mark.parametrize("frase", NATURAIS_ONTEM)
def test_frase_natural_sobre_ontem_vira_rascunho_e_nao_vaza(mundo, caplog, frase):
    caplog.set_level(logging.DEBUG)
    abre_manha()
    diz("bem")
    assert diz(frase) == ds.CONFIRMA_MANHA
    assert ds.rascunho()["ontem"] == frase and not vazou(mundo, caplog, frase)


@pytest.mark.parametrize("frase", ["dormi mal, acordei várias vezes", "acordei várias vezes de madrugada", "não consegui dormir", "tive insônia", "minha noite foi péssima"])
def test_fora_da_pergunta_contar_da_noite_tambem_e_privado(mundo, caplog, frase):
    caplog.set_level(logging.DEBUG)
    assert ds.privada(frase) and ds.para_registro(frase) == ds.SIGILO
    diz(frase)
    assert not vazou(mundo, caplog, frase)


@pytest.mark.parametrize("frase", ["clima de hoje", "volume no 30", "que horas são", "abre o mapa", "liga o modo foco", "quem ganhou o jogo", "toca uma música", "obrigado"])
def test_ordem_continua_sendo_ordem_com_a_pergunta_aberta(frase):
    abre_manha()
    assert ds.resposta_ao_checkin(frase) is None
    ds.responder_manha({"sono": "bem"})
    assert ds.resposta_ao_checkin(frase) is None


def test_como_voce_esta_tambem_guarda_segredo(mundo, caplog):
    caplog.set_level(logging.DEBUG)
    ds.marcar_perguntado()
    assert "não anotei" in diz("com a cabeça cheia de coisa") and ds.checkin_aberto() == "como"
    diz("bem")
    diz("a reunião com a Ana foi longa")
    assert ds.ler()["days"][HOJE.isoformat()]["dia"] == "a reunião com a Ana foi longa"
    assert not vazou(mundo, caplog, "reunião") and not vazou(mundo, caplog, "cabeça cheia")


def test_horario_escolhido_antes_da_versao_nao_ganha_o_pos_bom_dia(isolated_data):
    from core import safe_io

    for antes, depois in (("20:00", ("10:00", True)), ("21:30", ("21:30", False))):
        safe_io.write_json(prefs._SETTINGS_PATH, {"checkin_saude_hora": antes})  # noqa: SLF001
        p = prefs.get_all()
        assert (p["checkin_saude_hora"], p["checkin_saude_bom_dia"]) == depois


def test_abrir_o_checkin_retoma_o_rascunho():
    abre_manha()
    diz("dormi mal")
    assert "ontem" in diz("abre o check-in").lower() and ds.rascunho()["sono"] == "mal"
    diz("foi corrido")
    assert diz("abre o check-in") == ds.CONFIRMA_MANHA and confirm.pending()
    diz("sim")
    assert ds.ler()["days"][HOJE.isoformat()]["sono"] == "mal"


def test_rascunho_vencido_recomeca_pelo_sono():
    abre_manha()
    diz("dormi mal")
    ds.descartar_rascunho()
    diz("abre o check-in")
    assert ds.checkin_aberto() == "sono"


def test_abrir_antes_da_hora_nao_gasta_a_pergunta_da_manha():
    ds.marcar_perguntado(OITO, avulso=True)
    assert ds.hora_de_perguntar(OITO + timedelta(minutes=2), "08:00") == ""  # acabou de abrir: não pergunto por cima
    ds.responder("bem", OITO, segunda=False)
    assert pergunta() == "como" and ds.passo_do_checkin(ds.ler()["checkin"]) == "sono"
    ds.marcar_perguntado(DEZ, avulso=True)  # a do dia já foi: abrir de novo não faz perguntar outra vez
    assert ds.hora_de_perguntar(DEZ + timedelta(minutes=30), "10:00") == ""


def test_hoje_nao_no_que_ele_abriu_vale_para_o_dia():
    ds.marcar_perguntado(OITO, avulso=True)
    ds.hoje_nao(OITO)
    assert pergunta() == ""


def test_sono_ja_anotado_pula_o_passo_do_sono(mundo):
    ds.anotar_sono("bem", agora=OITO)
    assert pergunta() == "como" and "ontem" in mundo["avisos"][0].lower()
    assert ds.checkin_aberto(DEZ + timedelta(minutes=1)) == "ontem"


def test_tudo_ja_contado_nao_pergunta(mundo):
    ds.anotar_sono("bem", agora=OITO)
    ds.contar_dia("foi bom", OITO - timedelta(days=1))
    assert pergunta() == "" and mundo["avisos"] == []


@pytest.mark.parametrize("frase", ["marca 10 de maio como data especial: Formatura da Lu", "quais são minhas datas especiais?", "desmarca a data especial formatura da lu"])
def test_data_marcada_com_familia_ou_de_fora_recusa_sem_dizer_o_nome(mundo, monkeypatch, frase):
    from core import voice_route
    from modules import acoes, so_no_pc

    de.marcar(date(2026, 5, 10), "Formatura da Lu")
    acoes.apagar_tudo()
    monkeypatch.setattr(access, "familia", lambda: "ligada")
    r = asyncio.run(router.try_fast_path(frase))
    assert (r.speech, r.cards, r.privado) == (so_no_pc.SO_DONO, [], True) and not confirm.pending()
    monkeypatch.setattr(access, "familia", lambda: "")
    monkeypatch.setattr(voice_route, "is_remote", lambda: True)
    r = asyncio.run(router.try_fast_path(frase))
    assert r.speech == so_no_pc.FALA and not r.cards and not confirm.pending()
    assert len(de.marcadas()) == 1 and "Lu" not in json.dumps(acoes.lista(), ensure_ascii=False)


def test_data_marcada_nao_fica_no_historico_nem_no_registro(mundo, caplog):
    from modules import acoes

    caplog.set_level(logging.DEBUG)
    frase = "marca 10 de maio como data especial: Formatura da Lu"
    fala = diz(frase)
    diz("desmarca a data especial formatura da lu")
    assert "Lu" not in fala and "Formatura" not in " ".join(mundo["voz"]) + caplog.text + json.dumps([acoes.lista(), event_log_todo(), session.history], ensure_ascii=False, default=str)


@pytest.mark.parametrize("frase", ["não, a ceia foi ótima", "ontem foi cansativo", "na verdade fiquei em casa"])
def test_corrigir_ontem_na_confirmacao_nao_perde_o_dia(frase):
    abre_manha()
    diz("dormi bem")
    diz("foi corrido")
    assert diz(frase) == ds.CONFIRMA_MANHA
    assert ds.rascunho()["sono"] == "bem" and ds.rascunho()["ontem"] in frase and ds.rascunho()["ontem"] != "foi corrido"
    diz("sim")
    assert ds.ler()["days"][ONTEM.isoformat()]["dia"] in frase


def test_energia_corrigivel_depois_de_guardada():
    ds.anotar_sono("bem", 4)
    r = ds.registros()[0]
    asyncio.run(rota.corrigir(r["id"], rota.RegistroIn(energia=2)))
    assert ds.registros()[0]["energia"] == 2 and ds.registros()[0]["sono"] == "bem"
    with pytest.raises(ValueError):
        ds.corrigir(r["id"], {"energia": 9})


def test_cada_campo_tem_a_sua_fonte():
    ds.anotar_sono("bem")
    ds.contar_dia("foi corrido")
    fonte = ds.registros()[0]["fonte"]
    assert "sono: o senhor me disse às" in fonte and "dia: o senhor contou no check-in" in fonte
    d = ds.ler()  # registro da primeira 9.6.5, com uma fonte só: ela continua valendo para o que já estava lá
    d["days"][HOJE.isoformat()] = {"at": "10:00", "sono": "mal", "fonte": "pergunta da manhã de 25/12"}
    ds.gravar(d)
    ds.contar_dia("foi bom")
    assert ds.registros()[0]["fonte"] == "sono: pergunta da manhã de 25/12; dia: o senhor contou no check-in"


@pytest.mark.parametrize("corpo", [{"sono": "bem"}, {"energia": 3}, {"ontem": "foi bom"}, {"pular": True}, {"dia": "foi bom"}])
def test_rota_recusa_resposta_sem_a_pergunta_aberta(corpo):
    with pytest.raises(HTTPException) as e:
        asyncio.run(rota.checkin(rota.CheckinIn(**corpo)))
    assert e.value.status_code == 409 and ds.ler()["days"] == {} and ds.rascunho() is None


def test_rota_recusa_o_passo_errado():
    abre_manha()
    for corpo in ({"ontem": "foi bom"}, {"estado": "bem"}, {"dia": "x"}):
        with pytest.raises(HTTPException) as e:
            asyncio.run(rota.checkin(rota.CheckinIn(**corpo)))
        assert e.value.status_code == 409
    asyncio.run(rota.checkin(rota.CheckinIn(sono="bem")))
    with pytest.raises(HTTPException):
        asyncio.run(rota.checkin(rota.CheckinIn(sono="mal")))  # segundo toque, com a tela velha
    assert ds.rascunho()["sono"] == "bem"


# ------------------------------------------------------------------ revisão do #268
@pytest.mark.parametrize("frase,sono", [("dormi mal porque acordei várias vezes?", "mal"), ("dormi super bem, né?", "muito bem"), ("dormi mal, viu?", "mal")])
def test_sono_com_interrogacao_e_resposta_e_nao_vaza(mundo, caplog, frase, sono):
    caplog.set_level(logging.DEBUG)
    abre_manha()
    diz(frase)
    assert ds.rascunho()["sono"] == sono and not vazou(mundo, caplog, frase)


@pytest.mark.parametrize("frase", ["a ceia foi ótima, né?", "que ceia boa, né?", "foi cansativo, sabe?", "como sempre, muita comida, né?"])
def test_ontem_com_interrogacao_e_resposta_e_nao_vaza(mundo, caplog, frase):
    caplog.set_level(logging.DEBUG)
    abre_manha()
    diz("dormi bem")
    diz(frase)
    assert ds.rascunho()["ontem"] and ds.checkin_aberto() == "confirmar" and not vazou(mundo, caplog, frase)


@pytest.mark.parametrize("frase", ["dormi mal porque acordei várias vezes?", "dormi bem, né?", "acordei várias vezes de madrugada, viu?", "minha energia é 2?", "a ceia foi ótima, né?", "a ceia foi ótima",
                                   "ontem foi cansativo", "minha virada foi muito boa, sabe?", "o jantar de Natal foi incrível"])
def test_fora_da_pergunta_a_interrogacao_nao_abre_a_porta(mundo, caplog, frase):
    caplog.set_level(logging.DEBUG)
    assert ds.privada(frase) and ds.para_registro(frase) == ds.SIGILO
    assert "só entre nós" in diz(frase)
    assert not vazou(mundo, caplog, frase) and ds.ler()["days"] == {}


@pytest.mark.parametrize("frase", ["que horas são?", "Jarvis, que horas são, hein?", "como foi o jogo ontem?", "vai chover hoje?", "abre o spotify?", "qual a previsão do tempo?", "que dia é hoje?", "quem ganhou o jogo?"])
def test_pergunta_de_verdade_continua_sendo_pergunta(frase):
    assert not ds.privada(frase)
    abre_manha()
    assert ds.resposta_ao_checkin(frase) is None
    ds.responder_manha({"sono": "bem"})
    assert ds.resposta_ao_checkin(frase) is None


@pytest.mark.parametrize("frase", ["o jogo foi ótimo", "o filme de ontem foi bom", "ontem foi o jogo do Palmeiras", "a festa começa que horas?", "como foi a ceia?", "energia solar vale a pena"])
def test_conversa_comum_nao_vira_segredo(frase):
    assert not ds.privada(frase)


@pytest.mark.parametrize("frase,dia", [("Minha energia é 2, dormi mal", {"sono": "mal", "energia": 2}), ("estou com energia 4 e dormi muito bem", {"sono": "muito bem", "energia": 4}),
                                       ("minha energia hoje é 2, acordei várias vezes", {"energia": 2})])
def test_energia_antes_do_sono_fora_da_pergunta(mundo, caplog, frase, dia):
    caplog.set_level(logging.DEBUG)
    assert ds.para_registro(frase) == ds.SIGILO
    diz(frase)
    e = ds.ler()["days"][date.today().isoformat()]
    assert {k: e[k] for k in ("sono", "energia") if k in e} == dia and not vazou(mundo, caplog, frase)


def test_quem_ja_passou_pela_primeira_versao_tambem_tem_o_horario_respeitado(isolated_data):
    from core import safe_io

    for hora, junto in (("21:30", False), ("10:00", True)):
        safe_io.write_json(prefs._SETTINGS_PATH, {"checkin_saude_hora": hora, "checkin_saude_bom_dia": True, "_v965_manha": True})  # noqa: SLF001
        p = prefs.get_all()
        assert (p["checkin_saude_hora"], p["checkin_saude_bom_dia"]) == (hora, junto)


def test_religar_o_bom_dia_depois_fica_ligado(isolated_data):
    from core import safe_io

    safe_io.write_json(prefs._SETTINGS_PATH, {"checkin_saude_hora": "21:30", "checkin_saude_bom_dia": True, "_v965_manha": True})  # noqa: SLF001
    assert prefs.get_all()["checkin_saude_bom_dia"] is False
    prefs.update({"checkin_saude_bom_dia": True})
    assert prefs.get_all()["checkin_saude_bom_dia"] is True and prefs.get_all()["checkin_saude_hora"] == "21:30"


def test_nao_na_confirmacao_renova_o_prazo_e_avisa_a_tela(mundo, monkeypatch):
    abre_manha()
    diz("dormi bem")
    diz("foi corrido")
    agora = ds.time.monotonic()
    ds._manha["ate"] = agora + 5  # noqa: SLF001 - quase vencendo
    d = ds.ler()
    d["checkin"]["em"] -= ds.ABERTO_S - 5
    ds.gravar(d)
    antes = d["checkin"]["em"]
    mundo["tela"].clear()
    assert "corrijo" in diz("não")
    assert ds._manha["ate"] > agora + ds.ABERTO_S - 5 and ds.ler()["checkin"]["em"] > antes + 60  # noqa: SLF001
    assert any(e.get("type") == "diario_saude" for e in mundo["tela"])
    diz("ontem foi cansativo")
    assert ds.rascunho()["ontem"] == "ontem foi cansativo" and ds.rascunho()["sono"] == "bem"


def test_nao_com_o_rascunho_vencido_diz_que_venceu():
    abre_manha()
    diz("dormi bem")
    diz("foi corrido")
    ds._manha["ate"] = 0  # noqa: SLF001
    assert "vencido" in asyncio.run(skill.recusar("manha", "nao"))


def _dia_com(**e):
    d = ds.ler()
    d["days"][HOJE.isoformat()] = {"at": "10:00", **e}
    ds.gravar(d)


def test_dia_legado_nao_ganha_fonte_inventada():
    _dia_com(estado="cansado", dia="foi puxado")  # de antes de haver fonte
    assert ds.registros()[0]["fonte"] == ""
    d = ds.ler()
    ds._por_no_dia(d, HOJE, DEZ, "registro de sono", sono="bem")  # noqa: SLF001
    ds.gravar(d)
    assert ds.registros()[0]["fonte"] == "sono: registro de sono"  # os outros dois ficam sem, em vez de "contou no check-in"


def test_fonte_unica_antiga_so_vale_para_o_que_ela_explica():
    _dia_com(sono="mal", estado="cansado", fonte="registro de sono")
    assert ds.registros()[0]["fonte"] == "sono: registro de sono"
    _dia_com(sono="mal", dia="corrido", fonte="pergunta da manhã de 25/12")  # podia ser de qualquer um dos dois
    assert ds.registros()[0]["fonte"] == ""


def test_nota_de_humor_tem_a_propria_fonte_e_nao_herda_a_do_estado():
    ds.responder("cansado")
    ds.anotar_nota(3)
    assert ds.registros()[0]["fonte"].startswith("o senhor me disse às")
    assert "estado" not in ds.ler()["days"][date.today().isoformat()]["fontes"]


# ------------------------------------------------------------------ revisão do #270
@pytest.mark.parametrize("frase", ["você acredita que a ceia foi ótima?", "quem diria, a ceia foi ótima?", "acredita que o Bruno veio jantar?", "sabe que a ceia foi ótima?"])
def test_contar_ontem_em_forma_de_pergunta_e_resposta(mundo, caplog, frase):
    caplog.set_level(logging.DEBUG)
    abre_manha()
    diz("dormi bem")
    diz(frase)
    assert ds.rascunho()["ontem"] and ds.checkin_aberto() == "confirmar" and not vazou(mundo, caplog, frase)


@pytest.mark.parametrize("frase", ["será que dormi mal?", "você acredita que dormi mal?", "quem diria, dormi mal?"])
def test_contar_da_noite_em_forma_de_pergunta_e_resposta(mundo, caplog, frase):
    caplog.set_level(logging.DEBUG)
    abre_manha()
    diz(frase)
    assert ds.rascunho()["sono"] == "mal" and not vazou(mundo, caplog, frase)


@pytest.mark.parametrize("frase", ["você acredita que a ceia foi ótima?", "quem diria, a ceia foi ótima?", "será que dormi mal?", "sabe que a ceia foi ótima?", "ontem foi mais ou menos", "a ceia foi mais ou menos, né?",
                                   "ontem foi um dia cansativo", "ontem foi um dia muito puxado", "minha energia está um pouco baixa"])
def test_fora_da_pergunta_as_variantes_tambem_param_no_diario(mundo, caplog, frase):
    caplog.set_level(logging.DEBUG)
    assert ds.privada(frase) and ds.para_registro(frase) == ds.SIGILO
    assert "só entre nós" in diz(frase)
    assert not vazou(mundo, caplog, frase) and ds.ler()["days"] == {}


@pytest.mark.parametrize("frase", ["por que eu durmo mal?", "você sabe como foi a ceia?", "será que vai chover?", "quem ganhou o jogo?", "você sabe que horas são?", "você acredita que vai chover?"])
def test_pergunta_de_verdade_com_enfeite_continua_pergunta(frase):
    assert not ds.privada(frase)
    abre_manha()
    assert ds.resposta_ao_checkin(frase) is None
    ds.responder_manha({"sono": "bem"})
    assert ds.resposta_ao_checkin(frase) is None


@pytest.mark.parametrize("frase", ["o jogo foi ótimo", "o filme de ontem foi bom", "ontem foi um jogo bom", "você acredita que o filme foi ruim?", "energia solar vale a pena", "energia 2 da casa", "minha energia foi cortada"])
def test_conversa_comum_continua_livre(frase):
    assert not ds.privada(frase)


@pytest.mark.parametrize("frase,dia", [("energia 2, dormi mal", {"sono": "mal", "energia": 2}), ("minha energia é dois, dormi mal", {"sono": "mal", "energia": 2}), ("energia um, dormi muito mal", {"sono": "muito mal", "energia": 1}),
                                       ("dormi bem, energia cinco", {"sono": "bem", "energia": 5}), ("minha energia hoje é quatro", {"energia": 4})])
def test_energia_sem_minha_e_por_extenso(mundo, caplog, frase, dia):
    caplog.set_level(logging.DEBUG)
    assert ds.para_registro(frase) == ds.SIGILO
    diz(frase)
    e = ds.ler()["days"][date.today().isoformat()]
    assert {k: e[k] for k in ("sono", "energia") if k in e} == dia and not vazou(mundo, caplog, frase)


def test_fonte_antiga_do_checkin_vale_para_o_estado_e_sobrevive():
    veio = "o senhor contou no check-in"
    _dia_com(estado="cansado", score=3, fonte=veio)
    assert ds.registros()[0]["fonte"] == veio
    _dia_com(estado="cansado", score=3, dia="foi puxado", fonte=veio)
    assert ds.registros()[0]["fonte"] == veio
    d = ds.ler()
    ds._por_no_dia(d, HOJE, DEZ, "registro de sono", sono="bem")  # noqa: SLF001
    ds.gravar(d)
    assert ds.ler()["days"][HOJE.isoformat()]["fontes"] == {"estado": veio, "dia": veio, "sono": "registro de sono"}  # a nota não ganhou fonte


CONTA = """eu dormi mal hoje?|hoje dormi mal|dormi pouco|dormi pouquinho|não dormi nada essa noite|a noite foi péssima|minha noite foi boa?|cara, dormi mal|olha, dormi super mal|então, a ceia foi ótima
que ceia ótima|a ceia ontem foi ótima|a ceia de ontem foi ótima|ontem a ceia foi ótima|o Natal foi maravilhoso|nosso Natal foi lindo|ontem foi ótimo demais|ontem foi bem corrido|ontem foi péssimo|meu dia ontem foi cansativo
meu dia foi uma correria|ontem foi uma correria|ontem foi legal, sabe?|não foi boa a noite|estou com sono, dormi mal|acordei cansado|acordei cansada?|tô com energia três|energia três e dormi bem|minha energia é três de cinco
será que a noite foi boa?|sabia que dormi mal?|acho que dormi mal|nossa, que noite ruim|tive uma noite ruim|passei a noite acordado|não preguei o olho|quase não dormi|dormi feito pedra|dormi três horas
jarvis, você acredita que a ceia foi ótima?|adivinha, dormi mal|pois é, dormi mal|sério que dormi mal?|infelizmente dormi mal|essa noite eu dormi mal|de noite dormi mal|ontem à noite dormi mal
quem diria, cara, dormi mal?|será que, cara, a ceia foi ótima?|quem diria, sabe que dormi mal?|energia 2, ontem foi cansativo|energia dois, a ceia foi ótima?|energia 2, cara, dormi mal
quem diria, né, dormi mal?|quem diria, meu amigo, a ceia foi ótima?|será que, meu Deus, a ceia foi ótima?|caramba, a ceia foi ótima?|meu Deus, a ceia foi ótima?|pô, a ceia foi ótima?|não acredito que a ceia foi ótima?
quem diria meu amigo a ceia foi ótima?|caramba a ceia foi ótima|quem diria, tio Zé, a ceia foi ótima?|será que, dona Maria, dormi mal?|você não vai acreditar, a ceia foi ótima|nossa ceia foi ótima|deixa eu te contar, ontem foi cansativo
hoje foi bom|foi um dia bom|hoje foi corrido|foi cansativo ontem|tive um dia puxado|foi um ótimo dia|hoje o dia foi puxado|hoje está corrido|energia 2, foi um dia cansativo|energia 2, hoje foi corrido|energia 2, foi cansativo ontem
energia 2, tive um dia puxado|energia 2, dia cansativo|energia 2, estou cansado|energia 2 da casa, dormi mal|energia 2 do celular, dormi mal
gente do céu, a ceia foi ótima?|quem diria, Jarvis, meu Deus, ontem foi corrido?|sabe, a noite foi ruim|olha só, dormi mal|sei lá, dormi mal|bom, hoje foi puxado|hoje foi um dia daqueles|foi um dia corrido demais|tive um dia péssimo|que dia cansativo|ontem foi um caos|foi uma correria hoje|não sei se te contei, a ceia foi ótima|juro, a ceia foi ótima?|energia três, estou exausto|energia 2, eu dormi mal|energia 2 porque dormi mal|hoje foi mais ou menos|energia 1, foi péssimo|minha energia é 2, hoje foi corrido|passei um Natal ótimo|obrigado, a ceia foi ótima""".replace("\n", "|").split("|")
CONVERSA = """a noite de jogos vai ser boa|como dormir melhor?|quantas horas devo dormir?|a festa é que dia?|o jantar está pronto|acorda o pc|o almoço foi pago?|qual a agenda de ontem|energia da casa|o dia está bonito|ontem o Palmeiras ganhou|sabe que dia é hoje?|você acha que chove?|o ano novo cai que dia|a virada do Palmeiras foi incrível|o Natal foi em que dia?|toca a noite foi boa|a virada do jogo foi ótima|que filme bom|que horas é a ceia?|ontem foi o aniversário do Bruno|será que vai chover?|você sabe como foi a ceia?|quem diria, cara, vai chover?|será que, cara, o jogo foi bom?|energia 2 da casa|energia 2, o jogo foi ótimo|energia dois, que horas são?|quem diria, meu amigo, vai chover?|será que, meu Deus, vai chover?|caramba, que horas são?|caramba, o jogo foi ótimo?|foi um jogo bom|hoje foi o jogo|hoje foi bom o jogo|hoje foi feriado|tive uma ideia boa|foi bom o filme ontem|o jogo, foi bom ontem|energia 2, foi bom o jogo|energia 2 do celular|anota: a ceia foi ótima|o dia está lindo|hoje está quente|meu amigo chegou|tipo de energia|abre o spotify, por favor|toca uma música, foi um show bom|qual o placar, foi bom o jogo?|que horas são, por favor?|manda mensagem para Ana: a festa foi ótima|lembra de comprar pão, leite e café|hoje foi quem que ganhou?|quem ganhou ontem, o Palmeiras?|hoje tem jogo?|meu amigo Bruno vem hoje|o dia hoje está quente|me conta uma piada, amigo|foi o Bruno que ligou?|tive uma reunião boa|fala sobre a ceia, resumido|pesquisa: a virada do ano foi boa em Copacabana?|energia nuclear foi boa ideia?|hoje foi lançado o jogo|vai chover hoje, né?|velho oeste é bom?|tipo sanguíneo|po de café acabou|será que, por acaso, hoje tem jogo?|você sabe, por acaso, que horas são?""".split("|")


def test_lote_de_frases_do_dia_a_dia():
    """Uma lista larga, para a próxima mudança no padrão não abrir a porta nem prender a conversa comum."""
    assert [f for f in CONTA if not ds.privada(f)] == []
    assert [f for f in CONVERSA if ds.privada(f)] == []


# ------------------------------------------------------------------ segunda revisão do #270
def test_enfeite_empilhado_em_qualquer_ordem():
    pecas = ["cara", "quem diria", "será que", "sabe que", "você acredita que", "nossa", "jarvis", "sério que"]
    juntas = [f"{a}, {b}, {c}" for a in pecas for b in pecas for c in pecas]
    for miolo in ("dormi mal?", "a ceia foi ótima?", "energia 2, dormi mal?"):
        assert [j for j in juntas if ds.para_registro(f"{j}, {miolo}") != ds.SIGILO] == []
    for miolo in ("vai chover?", "que horas são?", "quem ganhou o jogo?"):
        assert [j for j in juntas if ds.privada(f"{j}, {miolo}")] == []


def test_enfeite_empilhado_com_a_pergunta_aberta_e_resposta(mundo, caplog):
    caplog.set_level(logging.DEBUG)
    abre_manha()
    diz("quem diria, cara, dormi mal?")
    assert ds.rascunho()["sono"] == "mal" and ds.checkin_aberto() == "ontem"
    diz("será que, cara, a ceia foi ótima?")
    assert ds.rascunho()["ontem"] and ds.checkin_aberto() == "confirmar"
    assert not vazou(mundo, caplog, "dormi mal") and not vazou(mundo, caplog, "ceia foi")


@pytest.mark.parametrize("frase", ["quem diria, cara, dormi mal?", "será que, cara, a ceia foi ótima?", "quem diria, sabe que dormi mal?", "energia dois, a ceia foi ótima?"])
def test_enfeite_empilhado_fora_da_pergunta_para_no_diario(mundo, caplog, frase):
    caplog.set_level(logging.DEBUG)
    assert "só entre nós" in diz(frase)
    assert not vazou(mundo, caplog, frase) and ds.ler()["days"] == {}


@pytest.mark.parametrize("frase", ["energia 2, ontem foi cansativo", "energia dois, a ceia foi ótima", "minha energia é 2, ontem foi cansativo"])
def test_energia_sem_minha_seguida_do_dia_anota_a_energia(mundo, caplog, frase):
    caplog.set_level(logging.DEBUG)
    assert ds.para_registro(frase) == ds.SIGILO
    assert diz(frase) == "Anotei só a energia, senhor. Para guardar o resto, diga: abre o check-in."
    e = ds.ler()["days"][date.today().isoformat()]
    assert e["energia"] == 2 and "sono" not in e and "dia" not in e and not vazou(mundo, caplog, frase)


@pytest.mark.parametrize("frase", ["energia 2, dormi mal", "minha energia hoje é 4", "dormi bem, energia 4"])
def test_quando_tudo_foi_anotado_a_fala_continua_a_mesma(mundo, frase):
    assert diz(frase) == "Anotado no seu diário, senhor."


# ------------------------------------------------------------------ terceira revisão do #270
@pytest.mark.parametrize("frase", ["quem diria, meu amigo, a ceia foi ótima?", "será que, meu Deus, a ceia foi ótima?", "caramba, a ceia foi ótima?", "não acredito que a ceia foi ótima?", "quem diria, tio Zé, a ceia foi ótima?"])
def test_chamamento_no_meio_aberta_e_resposta_e_fechada_para_no_diario(mundo, caplog, frase):
    caplog.set_level(logging.DEBUG)
    assert "só entre nós" in diz(frase) and ds.ler()["days"] == {}
    abre_manha()
    diz("dormi bem")
    diz(frase)
    assert ds.rascunho()["ontem"] and ds.checkin_aberto() == "confirmar" and not vazou(mundo, caplog, frase)


def test_chamamento_no_meio_do_sono_e_resposta(mundo, caplog):
    caplog.set_level(logging.DEBUG)
    abre_manha()
    diz("quem diria, né, dormi mal?")
    assert ds.rascunho()["sono"] == "mal" and not vazou(mundo, caplog, "dormi mal")


@pytest.mark.parametrize("frase", ["quem diria, meu amigo, vai chover?", "será que, meu Deus, vai chover?", "caramba, que horas são?"])
def test_pergunta_com_chamamento_continua_pergunta_com_a_manha_aberta(frase):
    abre_manha()
    assert ds.resposta_ao_checkin(frase) is None
    ds.responder_manha({"sono": "bem"})
    assert ds.resposta_ao_checkin(frase) is None


@pytest.mark.parametrize("frase", ["energia 2 da casa, dormi mal", "energia 2 do celular, dormi mal", "energia 2 no celular, dormi mal", "dormi mal, energia 2 da casa"])
def test_energia_de_outra_coisa_nunca_vira_registro_dele(mundo, caplog, frase):
    caplog.set_level(logging.DEBUG)
    diz(frase)
    assert all("energia" not in e for e in ds.ler()["days"].values()) and not vazou(mundo, caplog, frase)
    abre_manha()
    diz(frase)
    assert (ds.rascunho() or {}).get("energia") is None


SO = "Anotei só {}, senhor. Para guardar o resto, diga: abre o check-in."


@pytest.mark.parametrize("frase,fala,campos", [
    ("energia 2, dormi mal e ontem foi cansativo", SO.format("a noite e a energia"), {"sono": "mal", "energia": 2}),
    ("dormi mal, energia 2, ontem foi cansativo", SO.format("a noite e a energia"), {"sono": "mal", "energia": 2}),
    ("dormi mal, ontem foi cansativo", SO.format("a noite"), {"sono": "mal"}),
    ("energia 2, foi um dia cansativo", SO.format("a energia"), {"energia": 2}),
    ("energia 2, hoje foi corrido", SO.format("a energia"), {"energia": 2}),
    ("energia 2, foi cansativo ontem", SO.format("a energia"), {"energia": 2}),
    ("energia 2, tive um dia puxado", SO.format("a energia"), {"energia": 2}),
    ("energia 2, eu dormi mal", "Anotado no seu diário, senhor.", {"sono": "mal", "energia": 2}),
    ("energia 2, cara, dormi mal", "Anotado no seu diário, senhor.", {"sono": "mal", "energia": 2}),
    ("dormi mal, a noite foi péssima", "Anotado no seu diário, senhor.", {"sono": "mal"})])
def test_fala_diz_exatamente_o_que_entrou(mundo, caplog, frase, fala, campos):
    caplog.set_level(logging.DEBUG)
    assert diz(frase) == fala
    e = ds.ler()["days"][date.today().isoformat()]
    assert {k: e[k] for k in ("sono", "energia", "dia") if k in e} == campos and not vazou(mundo, caplog, frase)
