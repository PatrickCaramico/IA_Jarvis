"""V9.6.3 (Atualização Baymax): check-in, recusa, dor com holograma, sigilo, emergência, corrigir e apagar."""
import asyncio
import json
from pathlib import Path
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

from core import confirm, runtime, session, speech, turns, watchers
from core.skills import registry, router
from modules import access, acoes, atencao, diario_saude as ds, event_log, hoje, memory, modo_gamer, phrases, prefs, sentinel, wellbeing
from routes import diario_saude as rota
from skills import diario_saude as skill

pytestmark = pytest.mark.usefixtures("real_skills")
FRASES = json.loads((Path(__file__).parent / "dados" / "emergencia_frases.json").read_text(encoding="utf-8"))  # a nuvem usa a mesma lista
NOITE = datetime.combine(date.today(), datetime.min.time()).replace(hour=20, minute=5)


@pytest.fixture(autouse=True)
def mundo(monkeypatch):
    e = {"tela": [], "voz": [], "socorro": [], "avisos": [], "livre": True, "presente": True, "voz_sai": True}
    skill._tentou.clear()  # noqa: SLF001

    async def mostra(ev):
        e["tela"].append(ev)

    async def fala(texto, *a, **k):
        confirm.falando(texto)
        session.busy = False
        e["voz"].append(texto)
        return True

    async def socorro(texto):
        e["socorro"].append(texto)
        return True

    async def aviso(kind, texto, **k):
        e["avisos"].append((kind, texto, k))
        if k.get("pergunta") and e["voz_sai"]:
            confirm.offer(*k["pergunta"])
            confirm.registrar(texto)
        k["ao_falar"](e["voz_sai"])
        return "falar"

    monkeypatch.setattr(runtime.manager, "broadcast", mostra)
    monkeypatch.setattr(speech, "speak", fala)
    monkeypatch.setattr(speech, "say_quietly", fala)
    monkeypatch.setattr(speech, "falar_socorro", socorro)
    monkeypatch.setattr(watchers, "deliver_alert", aviso)
    monkeypatch.setattr(atencao, "pode_oferecer", lambda cat: e["livre"])
    monkeypatch.setattr(atencao, "_presente", lambda: e["presente"])

    async def ia(*a, **k):
        raise AssertionError("a IA não pode receber dado de saúde")

    monkeypatch.setattr(turns, "generate_jarvis_response", ia)
    session.history.clear()
    ds.fechar()
    prefs.update({"checkin_saude_hora": "20:00"})  # o horário destes testes; o padrão (10h e depois do bom dia) está no _965
    return e


def diz(frase):
    async def roda():
        r = await turns.handle_turn(frase, routine=False)
        await asyncio.sleep(0)
        return r
    session.busy = False
    return asyncio.run(roda())["response"]


def skill_de(frase):
    a = registry.match(router._norm(frase), frase)  # noqa: SLF001
    return a[0].name if a else None


def relata(nivel, lugar, dia):
    ds.relatar("")
    ds.ajustar({"nivel": nivel, "regioes": [lugar], "desde": "", "tomou": ""})
    return ds.salvar(dia)


# ------------------------------------------------------------------ dor
def test_dor_pergunta_nivel_lugar_tempo_e_remedio_e_so_guarda_depois_do_sim(mundo):
    assert "De 0 a 10" in diz("Jarvis, estou com dor de cabeça")
    assert any(ev == {"type": "diario_saude", "aba": "dor", "client_id": None} for ev in mundo["tela"])
    assert ds.aberto()["regioes"] == ["cabeca"]
    assert diz("seis") == "Desde quando, senhor?"
    assert "tomou" in diz("desde hoje de manhã")
    assert "É isso, senhor?" in diz("não tomei nada")
    assert ds.ler()["dores"] == []
    assert diz("sim").startswith("Anotado")
    x = ds.ler()["dores"][0]
    assert (x["regioes"], x["nivel"], x["desde"], x["tomou"]) == (["cabeca"], 6, "desde hoje de manhã", "não")
    hoje_ = datetime.now().strftime("%d/%m")
    assert ds.registros()[0]["texto"] == f"Você relatou dor (cabeça), nível 6, em {hoje_}"


def test_o_que_ja_veio_na_frase_nao_e_perguntado():
    ds.relatar("estou com dor no joelho direito desde ontem, nível 4")
    a = ds.aberto()
    assert (a["regioes"], a["nivel"], a["desde"], a["passo"]) == (["joelho_d"], 4, "desde ontem", "tomou")


@pytest.mark.parametrize("frase,regioes", [
    ("dos dois lados", ["ombro_d", "ombro_e"]), ("do outro lado", ["ombro_e"]), ("é o esquerdo", ["ombro_e"]),
    ("mais pra baixo", ["braco_d"]), ("não, é no joelho direito", ["joelho_d"]), ("na nuca também", ["ombro_d", "nuca"]),
])
def test_corrige_o_ponto_falando(frase, regioes):
    ds.relatar("meu ombro direito está doendo, nível 3")
    diz(frase)
    assert ds.aberto()["regioes"] == regioes


def test_mais_pra_ca_pede_o_toque_e_nao_muda_nada():
    ds.relatar("meu ombro direito está doendo")
    assert "Toque na tela" in diz("mais pra cá")
    assert ds.aberto()["regioes"] == ["ombro_d"]


def test_sem_lado_pergunta_o_lado():
    diz("meu joelho está doendo, nível 5")
    assert ds.aberto()["passo"] == "lado"
    diz("nos dois")
    assert ds.aberto()["regioes"] == ["joelho_d", "joelho_e"]


def test_nao_a_e_isso_deixa_corrigir_e_cancela_nao_guarda():
    diz("dor de dente")  # sem relato: não abre
    ds.relatar("estou com dor de cabeça nível 5 desde ontem")
    ds.ajustar({"tomou": ""})
    skill.oferecer_confirmacao()
    confirm.registrar(skill.PERGUNTAS["confirmar"])
    assert "corrijo" in diz("não") and ds.aberto()
    assert "Não anotei nada" in diz("cancela")
    assert not ds.aberto() and ds.ler()["dores"] == []


def test_relato_sem_resposta_se_desfaz(monkeypatch):
    ds.relatar("estou com dor de cabeça")
    agora = ds.time.monotonic()
    monkeypatch.setattr(ds.time, "monotonic", lambda: agora + ds.ABERTO_S + 1)
    assert ds.aberto() is None and ds.interpretar("seis") is None


def test_nao_indica_remedio():
    r = diz("estou com dor de cabeça, o que eu posso tomar?")
    assert "Remédio eu não indico" in r


@pytest.mark.parametrize("frase", ["fiquei com dor de cotovelo", "o que é enxaqueca", "toca a música dor de cabeça", "que horas são",
                                   "minha impressora está com problema", "dói no bolso", "me lembra de tomar o remédio às 8"])
def test_frases_que_nao_sao_relato(frase):
    assert skill_de(frase) != "saude_relatar_dor" and not ds.privada(frase)


def test_dor_repetida_oferece_anotar_e_o_nao_encerra():
    agora = datetime.now()
    assert relata(4, "cabeca", agora - timedelta(days=2))["sugestao"] is None
    assert relata(4, "cabeca", agora - timedelta(days=1))["sugestao"] is None
    s = relata(4, "cabeca", agora)["sugestao"]
    assert "em 3 dias" in s["motivo"]
    ds.responder_sugestao(False)
    assert relata(9, "cabeca", agora)["sugestao"] is None
    ds.voltar_a_sugerir("cabeca")
    assert relata(4, "cabeca", agora)["sugestao"]
    ds.responder_sugestao(True)
    assert any(r["tipo"] == "consulta" for r in ds.registros())


def _tres_dores():
    agora = datetime.now()
    for i in (2, 1, 0):
        s = relata(4, "cabeca", agora - timedelta(days=i))["sugestao"]
    return s


def test_sugestao_ignorada_vence_e_nao_anota_nada():
    s = _tres_dores()
    depois = datetime.now() + ds.SUGESTAO_VALE + timedelta(minutes=5)
    assert ds.sugestao_atual(ds.ler()) and ds.sugestao_atual(ds.ler(), depois) is None
    assert ds.responder_sugestao(True, s["id"], depois) is False
    assert ds.ler()["consulta"] == [] and "sugestao" not in ds.ler()


def test_sugestao_de_outra_dor_ou_com_dado_mudado_nao_anota():
    s = _tres_dores()
    with pytest.raises(HTTPException) as e:
        asyncio.run(rota.consulta(rota.SimIn(sim=True, id="outra")))
    assert e.value.status_code == 409 and ds.ler()["consulta"] == []
    d = ds.ler()
    d["dores"].pop(0)  # as dores já não são as que ele viu
    ds.gravar(d)
    assert ds.responder_sugestao(True, s["id"]) is False and ds.ler()["consulta"] == []


def test_sim_por_voz_so_anota_a_sugestao_que_foi_perguntada():
    agora = datetime.now()
    for i in (2, 1):
        relata(4, "cabeca", agora - timedelta(days=i))
    for troca in (True, False):
        ds.relatar("")
        ds.ajustar({"nivel": 4, "regioes": ["cabeca"], "desde": "", "tomou": ""})
        assert "consulta" in asyncio.run(skill.guardar())
        if troca:
            d = ds.ler()
            d["sugestao"]["id"] = "outra"
            ds.gravar(d)
        fala = diz("sim")
        assert (fala == ds.SUGESTAO_VENCEU, len(ds.ler()["consulta"])) == ((True, 0) if troca else (False, 1))


def test_relato_novo_descarta_a_sugestao_anterior():
    _tres_dores()
    assert relata(3, "nuca", datetime.now())["sugestao"] is None
    assert "sugestao" not in ds.ler() and ds.responder_sugestao(True) is False


def test_sugestao_antiga_sem_data_nao_vale():
    _tres_dores()
    d = ds.ler()
    d["sugestao"] = {k: d["sugestao"][k] for k in ("grupo", "motivo", "dores")}
    ds.gravar(d)
    assert asyncio.run(rota.ver())["sugestao"] is None and ds.responder_sugestao(True) is False


def test_nivel_subindo_sugere_e_a_voz_nao_diz_dado():
    agora = datetime.now()
    for i, n in enumerate((2, 4)):
        relata(n, "lombar", agora - timedelta(hours=5 - i))
    ds.relatar("")
    ds.ajustar({"nivel": 7, "regioes": ["lombar"], "desde": "", "tomou": ""})
    fala = asyncio.run(skill.guardar())
    assert "profissional de saúde" in fala and "7" not in fala and "lombar" not in fala
    assert "Não toco mais" in diz("não")
    assert "lombar" in ds.ler()["nao_sugerir"]


def test_durante_o_relato_outra_conversa_segue_o_caminho_dela():
    ds.relatar("estou com dor de cabeça nível 6")
    for f in ("que horas são", "sexta tem jogo?", "hoje tem jogo do palmeiras", "toca música", "aumenta o volume para 5"):
        assert ds.interpretar(f) is None, f
    ds.relatar("estou com dor de cabeça")
    assert "Um número só" in ds.interpretar("7 e meio")["aviso"]


def test_nao_de_outra_pergunta_nao_encerra_o_checkin():
    ds.marcar_perguntado()
    confirm.offer("routine", {"key": "x"})
    diz("não")
    assert ds.checkin_aberto() == "como"


# ------------------------------------------------------------------ emergência
@pytest.mark.parametrize("frase", FRASES["emergencia"])
def test_emergencia_orienta_na_hora_e_nao_guarda(mundo, frase):
    assert "192" in diz(frase)
    assert mundo["socorro"] and not ds.aberto() and ds.ler()["dores"] == []
    assert session.history == []


@pytest.mark.parametrize("frase", FRASES["nao"])
def test_nao_e_emergencia(frase):
    assert ds.emergencia(frase) is None


def test_emergencia_vale_bloqueado_com_visita_e_ocupado(mundo):
    r = asyncio.run(sentinel.classify_and_answer("estou com dor no peito", "locked"))
    assert r["public"] and r["sigilo"] and "192" in r["reply"] and "peito" not in json.dumps(r, ensure_ascii=False)
    session.busy = True
    assert "192" in asyncio.run(turns.handle_turn("estou com falta de ar", routine=False))["response"]


def test_tocar_no_peito_mostra_a_orientacao(mundo):
    r = asyncio.run(rota.dor(rota.DorIn(regioes=["peito"])))
    assert "192" in r["emergencia"]


# ------------------------------------------------------------------ check-in
def pergunta(agora=NOITE):
    return asyncio.run(skill.rodada(agora))


def test_pergunta_uma_vez_por_dia_no_horario(mundo):
    assert pergunta(NOITE.replace(hour=19)) == ""
    assert pergunta() == "como"
    assert mundo["avisos"][0][1] == phrases.POOLS["manha_sono"][0] and mundo["avisos"][0][2]["celular"] is None
    assert pergunta(NOITE + timedelta(minutes=30)) == ""
    assert len(mundo["avisos"]) == 1


def test_contexto_calado_espera_e_depois_fica_para_amanha(mundo):
    mundo["livre"] = False
    assert pergunta() == ""
    mundo["livre"], mundo["presente"] = True, False
    assert pergunta() == ""
    mundo["presente"] = True
    assert pergunta(NOITE.replace(hour=23, minute=58)) == "como"
    assert ds.hora_de_perguntar(NOITE.replace(hour=1), "20:00") == "" and mundo["avisos"][0][2]["evento"] is False


def test_voz_que_falha_nao_gasta_o_dia_e_tenta_de_novo_na_janela(mundo, monkeypatch):
    mundo["voz_sai"] = False
    assert pergunta() == "" and len(mundo["avisos"]) == 1
    assert ds.ler()["checkin"] == {} and not ds.checkin_pendente(NOITE) and mundo["tela"] == []
    assert pergunta(NOITE + timedelta(minutes=1)) == "" and len(mundo["avisos"]) == 1  # não insiste a cada meio minuto
    mundo["voz_sai"] = True
    agora = skill.time.monotonic()
    monkeypatch.setattr(skill.time, "monotonic", lambda: agora + skill.TENTA_DE_NOVO_S + 1)
    assert pergunta(NOITE + timedelta(minutes=12)) == "como" and ds.checkin_pendente(NOITE)


def test_voz_fora_do_ar_a_noite_toda_nao_conta_como_recusa(mundo):
    mundo["voz_sai"] = False
    pergunta()
    assert ds.hora_de_perguntar(NOITE + timedelta(days=1), "20:00") == "como"
    assert int(ds.ler()["checkin"].get("recusas") or 0) == 0


def test_aviso_que_a_central_segurou_nao_marca(mundo, monkeypatch):
    async def segurou(*a, **k):
        return "resumo"

    monkeypatch.setattr(watchers, "deliver_alert", segurou)
    assert pergunta() == "" and ds.ler()["checkin"] == {}


def test_pausa_nao_ouvida_continua_valendo(mundo):
    d = ds.ler()
    d["checkin"] = {"recusas": 5}
    ds.gravar(d)
    mundo["voz_sai"] = False
    assert pergunta() == "" and ds.hora_de_perguntar(NOITE, "20:00") == "pausa" and not confirm.pending()


def test_aviso_agrupado_e_pergunta_tambem_dizem_se_a_voz_saiu(monkeypatch):
    ouvi = []

    async def muda(*a, **k):
        return False

    async def roda():
        for fila, voz in (([("A", "a")], None), ([("A", "a"), ("B", "b"), ("C", "c"), ("D", "d")], None), ([("A", "a")], muda)):
            if voz:
                monkeypatch.setattr(speech, "say_quietly", voz)
            monkeypatch.setitem(watchers._voz, "ultima", 0.0)  # noqa: SLF001
            monkeypatch.setitem(watchers._voz, "fila", [{"kind": "checkin", "fala": f, "texto": f, "id": "", "ao_falar": lambda s, i=i: ouvi.append((i, s))} for f, i in fila])  # noqa: SLF001
            monkeypatch.setattr(watchers, "AGRUPA_VOZ_S", 0)
            await watchers._falar_agrupados()  # noqa: SLF001
        monkeypatch.setattr(speech, "dizer_aviso", muda)
        await watchers._perguntar("", "x", False, {}, None, lambda s: ouvi.append(("p", s)))  # noqa: SLF001

    monkeypatch.setattr(atencao, "rever", lambda cat: ("falar", "", "livre"))
    monkeypatch.setattr(access, "is_restricted", lambda: False)
    asyncio.run(roda())
    assert ouvi == [("a", True), ("a", True), ("b", True), ("c", True), ("d", False), ("a", False), ("p", False)]


def test_pergunta_segurada_nao_vai_para_o_resumo(monkeypatch):
    monkeypatch.setattr(atencao, "_decidir_agora", lambda cat: ("resumo", "", "foco", False))
    atencao.receber("checkin", ds.PERGUNTA)
    assert atencao._fila()["retidos"] == []  # noqa: SLF001


def test_quem_respondeu_na_tela_durante_a_fala_nao_perde_a_resposta(mundo, monkeypatch):
    async def aviso(kind, texto, **k):
        ds.responder("bem", NOITE, segunda=False)
        k["ao_falar"](True)
        return "falar"

    monkeypatch.setattr(watchers, "deliver_alert", aviso)
    assert pergunta() == "" and ds.ler()["checkin"]["estado"] == "respondido"


@pytest.mark.parametrize("corpo", [{}, {"dia": ""}, {"dia": "   "}, {"estado": ""}])
def test_corpo_vazio_nao_fecha_o_checkin(corpo):
    ds.marcar_perguntado()
    for passo in ("como", "dia"):
        with pytest.raises(HTTPException) as e:
            asyncio.run(rota.checkin(rota.CheckinIn(**corpo)))
        assert e.value.status_code == 400 and ds.checkin_aberto() == passo
        if passo == "como":
            ds.responder("bem")
    asyncio.run(skill.responder({}))
    assert ds.checkin_aberto() == "dia"
    asyncio.run(rota.checkin(rota.CheckinIn(nao=True)))  # pular fecha sem texto e não é recusa
    assert ds.ler()["checkin"]["estado"] == "respondido" and ds.ler()["checkin"]["recusas"] == 0


def test_desligado_ou_com_visita_nao_pergunta(monkeypatch):
    prefs.update({"checkin_saude": False})
    assert pergunta() == ""
    prefs.update({"checkin_saude": True})
    monkeypatch.setattr(access, "familia", lambda: "ligada")
    assert pergunta() == ""


def test_hoje_nao_encerra_e_espaca_depois_de_varias():
    base = NOITE - timedelta(days=30)
    for i in range(2):
        ds.marcar_perguntado(base + timedelta(days=i))
        ds.hoje_nao(base + timedelta(days=i))
        assert ds.hora_de_perguntar(base + timedelta(days=i, minutes=20), "20:00") == ""
        assert ds.hora_de_perguntar(base + timedelta(days=i + 1), "20:00") == "como"
    ds.hoje_nao(base + timedelta(days=2))  # terceira seguida: a cada 3 dias
    assert ds.hora_de_perguntar(base + timedelta(days=3), "20:00") == ""
    ds.hoje_nao(base + timedelta(days=5))
    ds.hoje_nao(base + timedelta(days=8))
    assert ds.hora_de_perguntar(base + timedelta(days=11), "20:00") == "pausa"


def test_pergunta_se_quer_pausar_e_o_sim_pausa(mundo):
    d = ds.ler()
    d["checkin"] = {"recusas": 5}
    ds.gravar(d)
    assert pergunta() == "pausa" and mundo["avisos"][0][1] == ds.PERGUNTA_PAUSA
    diz("sim")
    assert prefs.get_all()["checkin_saude"] is False


def test_resposta_do_checkin_e_segunda_pergunta():
    ds.marcar_perguntado()
    r = diz("estou cansado")
    assert ds.PERGUNTA_DIA in r and "cansado" not in r
    assert "Guardado" in diz("foi corrido, mas deu certo")
    e = ds.ler()["days"][date.today().isoformat()]
    assert (e["estado"], e["dia"]) == ("cansado", "foi corrido, mas deu certo") and "score" not in e
    assert ds.checkin_aberto() == ""


def test_com_dor_no_checkin_abre_o_relato():
    ds.marcar_perguntado()
    assert "De 0 a 10" in diz("com dor")
    assert ds.aberto()["passo"] == "nivel"


def test_estou_bem_solto_nao_e_do_checkin():
    assert ds.resposta_ao_checkin("estou bem") is None and not ds.privada("estou bem")
    ds.marcar_perguntado(datetime.now() - timedelta(minutes=30))
    assert ds.resposta_ao_checkin("estou bem") is None


def test_crise_escrita_na_tela_recebe_ajuda_e_nao_fica_guardada():
    ds.marcar_perguntado()
    ds.responder("mal")
    r = asyncio.run(rota.checkin(rota.CheckinIn(dia="quero morrer")))
    assert "188" in r["fala"] and r["socorro"] and "dia" not in ds.ler()["days"][date.today().isoformat()]


@pytest.mark.parametrize("frase,hora", [("check-in todo dia às 21h", "21:00"), ("muda o check-in para as 8 e meia", "08:30"), ("check in às 19 30", "19:30")])
def test_escolhe_o_horario_falando(frase, hora):
    diz(frase)
    assert prefs.get_all()["checkin_saude_hora"] == hora


def test_horario_invalido_e_recusado():
    assert prefs.validate_patch({"checkin_saude_hora": "25:00"}) and not prefs.validate_patch({"checkin_saude_hora": "07:15"})


# ------------------------------------------------------------------ sigilo
def test_nada_do_relato_fica_em_conversa_log_eventos_historico_ou_busca(mundo, caplog, monkeypatch):
    guardou = []
    monkeypatch.setattr(memory, "add_conversation", lambda *a, **k: guardou.append(a))
    with caplog.at_level("DEBUG"):
        for f in ("Jarvis, estou com dor no cotovelo direito", "nível 7", "desde ontem", "tomei dipirona", "sim"):
            diz(f)
    assert len(ds.ler()["dores"]) == 1 and guardou == [] and session.history == []
    fora = caplog.text + json.dumps(mundo["tela"] + mundo["voz"], ensure_ascii=False)
    fora += event_log._PATH.read_text(encoding="utf-8") if event_log._PATH.exists() else ""  # noqa: SLF001
    fora += acoes._PATH.read_text(encoding="utf-8") if acoes._PATH.exists() else ""  # noqa: SLF001
    for dado in ("cotovelo", "dipirona", "nível 7", "desde ontem"):
        assert dado not in fora, dado


def test_arquivo_cifrado_e_o_antigo_e_convertido():
    wellbeing._PATH.write_text(json.dumps({"days": {date.today().isoformat(): {"score": 2, "at": "10:00"}}}), encoding="utf-8")  # noqa: SLF001
    assert ds.ler()["days"][date.today().isoformat()]["score"] == 2
    bruto = json.loads(wellbeing._PATH.read_text(encoding="utf-8"))  # noqa: SLF001
    assert set(bruto) == {"versao", "metodo", "cifrado"} and "score" not in json.dumps(bruto)
    assert wellbeing._PATH.name in acoes.FORA  # noqa: SLF001 - sem cópia no "desfaz"


def test_diario_que_nao_abre_nunca_e_sobrescrito():
    wellbeing._PATH.write_text(json.dumps({"versao": 2, "metodo": "dpapi", "cifrado": "bm90"}), encoding="utf-8")  # noqa: SLF001
    antes = wellbeing._PATH.read_bytes()  # noqa: SLF001
    with pytest.raises(ds.DiarioFechado):
        ds.anotar_nota(3)
    assert "Não consegui guardar" in diz("meu humor hoje é 3")
    assert hoje._saude() is None  # noqa: SLF001
    r = asyncio.run(rota.ver())
    assert r["fechado"] and wellbeing._PATH.read_bytes() == antes  # noqa: SLF001
    ds.recomecar()
    assert ds.registros() == [] and list(wellbeing._PATH.parent.glob("humor-antigo-*.json"))  # noqa: SLF001


@pytest.mark.parametrize("estado", ["ligada", "pausada"])
def test_familia_e_visita_nao_veem_nem_anotam(monkeypatch, estado):
    relata(5, "cabeca", datetime.now())
    prefs.update({"saude_cartao_hoje": True})
    ds.marcar_perguntado()
    assert hoje._saude()  # noqa: SLF001
    monkeypatch.setattr(access, "familia", lambda: estado)
    assert hoje._saude() is None  # noqa: SLF001
    with pytest.raises(HTTPException):
        rota._so_o_dono()  # noqa: SLF001
    r = asyncio.run(router.try_fast_path("estou com dor de cabeça"))
    assert r.speech == skill.SO_SEU and not ds.aberto()


def test_cartao_da_tela_hoje_nao_diz_o_que_e():
    assert hoje._saude() is None  # noqa: SLF001
    ds.marcar_perguntado()
    assert "abre o check-in" in hoje._saude().values()  # noqa: SLF001
    ds.responder("bem", segunda=False)
    relata(8, "lombar", datetime.now())
    assert hoje._saude() is None  # noqa: SLF001 - o do registro recente só se ele quiser
    prefs.update({"saude_cartao_hoje": True})
    c = json.dumps(hoje._saude(), ensure_ascii=False)  # noqa: SLF001
    assert "recente" in c and "lombar" not in c and "8" not in c


def test_nenhuma_skill_do_diario_e_oferecida_a_ia_com_dado():
    nomes = [s for s in registry.available() if s.module == "skills.diario_saude"]
    assert nomes and all(not s.llm and s.sensivel for s in nomes if s.name != "saude_checkin_horario")


def test_modo_gamer_mostra_a_emergencia_e_fala(mundo, monkeypatch):
    monkeypatch.setattr(modo_gamer, "ligado", lambda: True)
    assert "192" in diz("estou com dor no peito") and mundo["socorro"]


# ------------------------------------------------------------------ corrigir e apagar
def v(*ids):
    return {r["id"]: r["versao"] for r in ds.registros() if r["id"] in ids}


def test_registro_mudado_depois_da_previa_nao_apaga_nenhum():
    a, b = relata(5, "cabeca", datetime.now())["id"], relata(6, "nuca", datetime.now())["id"]
    previa = v(a, b)
    ds.corrigir(a, {"nivel": 9})
    with pytest.raises(HTTPException) as e:
        asyncio.run(rota.apagar(rota.LoteIn(versoes=previa, confirmar=2)))
    assert e.value.status_code == 409 and "escolha de novo" in e.value.detail and len(ds.registros()) == 2
    assert asyncio.run(rota.apagar(rota.LoteIn(versoes=v(a, b), confirmar=2)))["apagados"] == 2


def test_corrige_e_apaga_com_previa():
    a, b = relata(5, "cabeca", datetime.now())["id"], relata(6, "nuca", datetime.now())["id"]
    asyncio.run(rota.corrigir(a, rota.RegistroIn(nivel=3)))
    assert next(r for r in ds.registros() if r["id"] == a)["nivel"] == 3
    with pytest.raises(HTTPException) as e:
        asyncio.run(rota.apagar(rota.LoteIn(versoes=v(a), confirmar=2)))
    assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e:
        asyncio.run(rota.apagar(rota.LoteIn(versoes={**v(a), "dor-sumiu": "x"}, confirmar=2)))
    assert e.value.status_code == 409 and len(ds.registros()) == 2
    assert asyncio.run(rota.apagar(rota.LoteIn(versoes=v(a), confirmar=1)))["apagados"] == 1
    assert [r["id"] for r in ds.registros()] == [b]


def test_apagar_a_dor_tira_da_consulta():
    agora = datetime.now()
    ids = {relata(4, "cabeca", agora - timedelta(days=i))["id"] for i in (2, 1, 0)}
    ds.responder_sugestao(True)
    ds.apagar(v(*ids))
    assert ds.registros() == [] and ds.ler()["consulta"] == []


def _depois(monkeypatch, dias):
    class Data(date):
        @classmethod
        def today(cls):
            return date(2026, 1, 1) + timedelta(days=dias)
    monkeypatch.setattr(ds, "date", Data)


def test_nada_sai_sem_aviso_e_depois_do_aviso_sai_no_prazo(monkeypatch):
    _depois(monkeypatch, 0)
    a = relata(5, "cabeca", datetime(2026, 1, 1, 10))["id"]
    b = relata(5, "nuca", datetime(2026, 1, 20, 10))["id"]
    _depois(monkeypatch, ds.GUARDA_DOR_DIAS - ds.AVISA_DIAS - 1)
    assert ds.a_vencer(ds.ler()) == []
    _depois(monkeypatch, ds.GUARDA_DOR_DIAS + 40)  # passou do prazo com a tela fechada: fica, e avisa
    ds.gravar(ds.ler())
    assert set(ds.a_vencer(ds.ler())) == {a, b}
    ds.prazo(v(a, b), "avisado")
    _depois(monkeypatch, ds.GUARDA_DOR_DIAS + 40 + ds.AVISA_DIAS)
    ds.gravar(ds.ler())
    assert len(ds.registros()) == 2
    _depois(monkeypatch, ds.GUARDA_DOR_DIAS + 41 + ds.AVISA_DIAS)
    ds.gravar(ds.ler())
    assert ds.registros() == []


def test_guardar_sem_prazo_e_pode_sair(monkeypatch):
    _depois(monkeypatch, 0)
    a = relata(5, "cabeca", datetime(2026, 1, 1, 10))["id"]
    ds.responder("bem", datetime(2026, 1, 2, 20), segunda=False)
    _depois(monkeypatch, 355)
    r = asyncio.run(rota.ver())
    assert set(r["a_vencer"]) == {a, "dia-2026-01-02"}
    with pytest.raises(HTTPException):
        asyncio.run(rota.prazo(rota.PrazoIn(versoes={a: "velha"}, acao="guardar")))
    asyncio.run(rota.prazo(rota.PrazoIn(versoes=v(a), acao="guardar")))
    r = asyncio.run(rota.prazo(rota.PrazoIn(versoes=v("dia-2026-01-02"), acao="pode_sair")))
    assert r["a_vencer"] == []
    _depois(monkeypatch, 2000)
    ds.gravar(ds.ler())
    assert [(x["id"], x["vale_ate"], x["guardado"]) for x in ds.registros()] == [(a, "", True)]


def test_resumo_da_semana_so_na_tela(mundo):
    ds.responder("cansado")
    relata(5, "cabeca", datetime.now())
    assert diz("como foi meu humor essa semana?") == "Está na tela, senhor."
    t = ds.semana()
    assert "cansado em 1" in t and "cabeça" in t and not any(p in t.lower() for p in ("por causa", "enxaqueca", "você tem"))


def test_cada_corpo_tem_os_dois_lados_e_vizinhos_validos():
    for mapa in (ds._CIMA, ds._BAIXO):  # noqa: SLF001
        assert set(mapa) | set(mapa.values()) <= set(ds.CORPO)
    assert ds.REGIOES["mao_d"] == "mão direita" and ds.REGIOES["pe_e"] == "pé esquerdo"


# ------------------------------------------------------------------ revisão do #227: voz atrasada, pausa do aviso e consulta
def test_aviso_forcado_tambem_diz_se_a_voz_saiu(monkeypatch):
    ouvi = []

    async def roda():
        for saiu in (True, False):
            async def voz(rid, texto, forcar=False, saiu=saiu):
                assert forcar
                return saiu
            monkeypatch.setattr(speech, "dizer_aviso", voz)
            await watchers._falar_aviso("checkin", "x", True, "", "", ouvi.append)  # noqa: SLF001
            await asyncio.sleep(0.01)

    asyncio.run(roda())
    assert ouvi == [True, False]


@pytest.mark.parametrize("onde", ["voz", "contexto"])
def test_falha_no_meio_da_fila_avisa_todos_uma_vez(monkeypatch, onde):
    ouvi = []

    async def quebra(*a, **k):
        raise RuntimeError("voz")

    def rever(cat):
        if onde == "contexto":
            raise RuntimeError("contexto")
        return "falar", "", "livre"

    def ruim(saiu):
        raise RuntimeError("quem esperava")

    monkeypatch.setattr(speech, "say_quietly", quebra)
    monkeypatch.setattr(atencao, "rever", rever)
    monkeypatch.setattr(access, "is_restricted", lambda: False)
    monkeypatch.setattr(watchers, "AGRUPA_VOZ_S", 0)
    monkeypatch.setitem(watchers._voz, "fila", [{"kind": "checkin", "fala": f, "texto": f, "id": "", "ao_falar": c}  # noqa: SLF001
                                                for f, c in (("a", ouvi.append), ("b", ruim), ("c", ouvi.append))])
    with pytest.raises(RuntimeError):
        asyncio.run(watchers._falar_agrupados())  # noqa: SLF001
    assert ouvi == [False, False]


@pytest.mark.parametrize("saiu", [True, False])
def test_voz_que_sai_depois_do_prazo_conta_e_nao_repete(mundo, monkeypatch, saiu):
    espera = []

    async def aviso(kind, texto, **k):
        espera.append(k["ao_falar"])
        return "falar"

    monkeypatch.setattr(watchers, "deliver_alert", aviso)
    monkeypatch.setattr(skill, "ENTREGA_S", 0.01)
    monkeypatch.setattr(skill, "TENTA_DE_NOVO_S", 0)

    async def roda():
        assert await skill.rodada(NOITE) == ""
        assert await skill.rodada(NOITE + timedelta(minutes=12)) == "" and len(espera) == 1  # ainda na fila: não pergunta outra vez
        espera[0](saiu)
        await asyncio.sleep(0.3)
        await skill.rodada(NOITE + timedelta(minutes=13))

    asyncio.run(roda())
    assert ds.checkin_pendente(NOITE) is saiu and len(espera) == (1 if saiu else 2)


@pytest.mark.parametrize("hoje_", ["perguntado", "respondido"])
def test_pergunta_de_ontem_que_sai_hoje_nao_muda_o_checkin_de_hoje(mundo, monkeypatch, hoje_):
    espera, relogio = [], {"t": 1_000_000.0}

    async def aviso(kind, texto, **k):
        espera.append(k["ao_falar"])
        if len(espera) == 2:
            k["ao_falar"](True)
        return "falar"

    monkeypatch.setattr(watchers, "deliver_alert", aviso)
    monkeypatch.setattr(skill, "ENTREGA_S", 0.05)
    monkeypatch.setattr(skill, "TENTA_DE_NOVO_S", 0)
    monkeypatch.setattr(skill.time, "time", lambda: relogio["t"])

    async def roda():
        assert await skill.rodada(NOITE - timedelta(days=1)) == ""
        relogio["t"] += 86400
        assert await skill.rodada(NOITE) == "como"
        if hoje_ == "respondido":
            ds.responder("bem", NOITE, segunda=False)
        antes = ds.ler()["checkin"]
        espera[0](True)
        await asyncio.sleep(0.3)
        return antes

    antes = asyncio.run(roda())
    assert antes["estado"] == hoje_ and antes["data"] == NOITE.date().isoformat() and ds.ler()["checkin"] == antes


def test_fala_de_ontem_sem_checkin_hoje_nao_marca_nada(monkeypatch):
    agora = datetime.now()
    assert asyncio.run(skill._perguntei(NOITE - timedelta(days=1), "como", "20:00", agora.timestamp() - 86400)) is False  # noqa: SLF001
    assert ds.ler()["checkin"] == {}


def test_dor_liberada_longe_do_prazo_segura_a_anotacao(monkeypatch):
    _depois(monkeypatch, 0)
    ids = [relata(4, "cabeca", datetime(2026, 1, 1 + i, 10))["id"] for i in range(3)]
    ds.responder_sugestao(True, agora=datetime(2026, 1, 3, 11))
    d = ds.ler()
    d["dores"][2].update(em="2026-06-01T10:00", pode_sair=True, avisado="2026-06-02")
    ds.gravar(d)
    _depois(monkeypatch, 355)
    assert ds.consultas_junto(ds.ler(), ids[:2]) == []
    _depois(monkeypatch, 480)  # agora ela também está de saída
    d = ds.ler()
    assert ds.consultas_junto(d, ids[:2]) == ["Para a consulta: dor (cabeça)"]


def test_aviso_de_prazo_descansa_e_lembra_uma_vez(monkeypatch):
    _depois(monkeypatch, 0)
    a = relata(5, "cabeca", datetime(2026, 1, 1, 10))["id"]
    visto = []
    for dia in range(340, 366):
        _depois(monkeypatch, dia)
        r = asyncio.run(rota.ver())
        if r["a_vencer"]:
            visto.append(dia)
            asyncio.run(rota.prazo(rota.PrazoIn(versoes=v(a), acao="avisado")))
            assert asyncio.run(rota.ver())["a_vencer"] == [a]  # no mesmo dia continua na tela
    assert visto == [365 - ds.AVISA_DIAS, 365 - ds.LEMBRA_DIAS]
    _depois(monkeypatch, 366)
    ds.gravar(ds.ler())
    assert ds.registros() == []


def test_desfazer_a_escolha_recomeca_o_aviso(monkeypatch):
    _depois(monkeypatch, 0)
    a = relata(5, "cabeca", datetime(2026, 1, 1, 10))["id"]
    with pytest.raises(ValueError):  # a um ano da saída não dá para liberar: sairia sem outro aviso
        ds.prazo(v(a), "pode_sair")
    _depois(monkeypatch, 355)
    ds.prazo(v(a), "pode_sair")
    assert ds.registros()[0]["pode_sair"]
    ds.prazo(v(a), "guardar")
    assert ds.registros()[0]["guardado"] and not ds.registros()[0]["pode_sair"]
    _depois(monkeypatch, 500)  # o prazo passou enquanto estava guardado
    r = asyncio.run(rota.prazo(rota.PrazoIn(versoes=v(a), acao="desfazer")))
    assert r["a_vencer"] == [a] and not r["registros"][0]["guardado"] and r["registros"][0]["vale_ate"] == "2027-05-31"


@pytest.mark.parametrize("dias", [0, 500])  # recém-contado, e guardado com o prazo natural já vencido (sairia na mesma hora)
def test_guardado_nao_vai_direto_para_pode_sair(monkeypatch, dias):
    _depois(monkeypatch, 0)
    a = relata(5, "cabeca", datetime(2026, 1, 1, 10))["id"]
    b = relata(3, "lombar", datetime(2026, 1, 1, 11))["id"]
    ds.prazo(v(a, b), "guardar")
    _depois(monkeypatch, dias)
    antes = ds.ler()
    with pytest.raises(ValueError, match="guardado sem prazo"):
        ds.prazo(v(a), "pode_sair")
    assert ds.ler() == antes and ds.registros()[0]["guardado"]
    ds.prazo(v(a), "desfazer")
    antes = ds.ler()
    with pytest.raises(ValueError):  # em lote com um guardado, nenhum muda
        ds.prazo(v(a, b), "pode_sair")
    assert ds.ler() == antes and not any(r["pode_sair"] for r in ds.registros())
    if dias:
        ds.prazo(v(a), "pode_sair")  # perto da saída, depois de voltar ao prazo, vale e ainda dá os 15 dias
        assert {r["id"] for r in ds.registros()} == {a, b}
    else:
        with pytest.raises(ValueError, match="falta muito"):
            ds.prazo(v(a), "pode_sair")


def test_aviso_diz_que_a_anotacao_da_consulta_vai_junto(monkeypatch):
    _depois(monkeypatch, 0)
    ids = [relata(4, "cabeca", datetime(2026, 1, 1 + i, 10))["id"] for i in range(3)]
    assert ds.responder_sugestao(True, agora=datetime(2026, 1, 3, 11))
    _depois(monkeypatch, 355)
    r = asyncio.run(rota.ver())
    assert set(r["a_vencer"]) == set(ids) and r["consulta_junto"] == ["Para a consulta: dor (cabeça)"]
    ds.prazo(v(ids[0]), "pode_sair")  # decidida antes: a anotação continua indo com as outras duas
    assert asyncio.run(rota.ver())["consulta_junto"]
    ds.prazo(v(ids[2]), "guardar")  # uma fica: a anotação também
    r = asyncio.run(rota.ver())
    assert r["a_vencer"] == [ids[1]] and r["consulta_junto"] == []
    ds.prazo(v(ids[1]), "pode_sair")
    _depois(monkeypatch, 400)
    ds.gravar(ds.ler())
    assert [x["tipo"] for x in ds.registros()] == ["dor", "consulta"] or [x["tipo"] for x in ds.registros()] == ["consulta", "dor"]
