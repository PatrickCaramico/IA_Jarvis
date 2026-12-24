"""V9.6.3 (Modo Sintoma): fluxo curto e pulável, comparação com fonte, consulta e rever só se ele quiser, e o mesmo sigilo."""
import asyncio
import json
import time
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException

from core import confirm, session
from modules import access, diario_saude as ds, event_log, hoje, prefs
from routes import diario_saude as rota
from skills import diario_saude as skill
from tests.test_skill_diario_saude import NOITE, diz, mundo, pergunta, skill_de  # noqa: F401 - o mesmo mundo falso do diário

pytestmark = pytest.mark.usefixtures("real_skills")
AGORA = datetime.now()


@pytest.fixture(autouse=True)
def limpo():
    ds.encerrar()
    skill._reviu.clear()  # noqa: SLF001


def anota(tipo="cansaco", nivel=4, dias=0, **campos):
    ds.relatar("")
    ds.ajustar({"tipo": tipo, "qual": "coceira" if tipo == "outro" else None, "nivel": nivel, "desde": "", "tomou": "", **campos})
    return ds.salvar(AGORA - timedelta(days=dias))["id"]


def tela():
    return asyncio.run(rota.ver())


# ------------------------------------------------------------------ entrada
@pytest.mark.parametrize("frase,tipo", [
    ("Jarvis, sintoma", ""), ("anota um sintoma", ""), ("modo sintoma", ""), ("sintoma enjoo", "enjoo"), ("sintoma dor de cabeça", "dor"), ("estou com febre", "febre"),
    ("tô enjoado", "enjoo"), ("estou muito tonto", "tontura"), ("acordei com um cansaço", "cansaco"), ("estou com dor de cabeça", "dor")])
def test_abre_com_o_tipo_que_a_frase_disse(frase, tipo):
    assert skill_de(frase) == "saude_relatar_dor"
    diz(frase)
    assert ds.aberto()["tipo"] == tipo


@pytest.mark.parametrize("frase", ["quais os sintomas de gripe?", "sintoma de gripe", "o que é tontura?", "estou enjoado dessa música", "estou com febre de jogar",
                                   "fiquei tonto com essa notícia", "estou cansado"])
def test_frase_parecida_nao_abre(frase):
    assert skill_de(frase) != "saude_relatar_dor"


def test_fluxo_por_voz_e_curto_e_a_voz_nao_repete_nada(mundo):  # noqa: F811
    assert "O que o senhor está sentindo?" in diz("Jarvis, sintoma")
    falas = [diz("enjoo"), diz("seis"), diz("desde ontem"), diz("comi só uma torrada")]
    assert "0 a 10" in falas[0] and "Desde quando" in falas[1] and "comer" in falas[2] and "É isso" in falas[3]
    fim = diz("sim")
    assert fim == skill.REVER
    x = ds.ler()["dores"][0]
    assert (x["tipo"], x["nivel"], x["desde"], x["tomou"], x["regioes"]) == ("enjoo", 6, "desde ontem", "comi só uma torrada", [])
    assert not any(p in " ".join([*falas, fim]).lower() for p in ("enjoo", "seis", "ontem", "torrada"))


def test_tudo_pode_ser_pulado():
    diz("estou com dor")
    for _ in range(4):
        diz("pular")
    assert ds.aberto()["passo"] == "confirmar"
    diz("sim")
    x = ds.ler()["dores"][0]
    assert x["nivel"] is None and x["regioes"] == [] and ds.texto_dor(x).startswith("Você relatou dor em ")


def test_febre_nao_pergunta_nivel_e_outro_pergunta_o_que_e():
    diz("estou com febre")
    assert ds.aberto()["passo"] == "desde"
    diz("Jarvis, sintoma")
    diz("outro")
    assert ds.aberto()["passo"] == "qual"
    diz("coceira no braço direito")
    a = ds.aberto()
    assert a["qual"] == "coceira no braço direito" and a["regioes"] == ["braco_d"]  # tem lugar: o holograma aparece


def test_sintoma_geral_nao_tem_lugar_no_corpo():
    for tipo in ("cansaco", "enjoo", "tontura", "febre"):
        ds.relatar("")
        assert ds.ajustar({"tipo": tipo})["regioes"] == [] and ds.aberto()["passo"] not in {"onde", "lado"}


def test_trocar_o_tipo_aproveita_o_que_ja_foi_respondido():
    ds.relatar("")
    ds.ajustar({"nivel": 5, "regioes": ["cabeca"], "desde": "hoje", "tomou": "não"})
    a = ds.ajustar({"tipo": "tontura"})
    assert (a["nivel"], a["desde"], a["regioes"], a["tomou"], a["passo"]) == (5, "hoje", [], None, "tomou")


@pytest.mark.parametrize("frase", ["abre o Spotify", "que horas são?", "boa noite", "toca uma música", "pausa a música"])
def test_pedido_comum_no_meio_nao_vira_resposta(frase):
    for passo in ({"tipo": ""}, {"tipo": "outro"}):
        ds.fechar()
        ds._mudar(**passo)  # noqa: SLF001
        assert ds.interpretar(frase) is None


# ------------------------------------------------------------------ comparação e fechamento
def test_compara_com_o_historico_e_mostra_a_fonte():
    anota(nivel=3, dias=3)
    anota(nivel=4, dias=1)
    anota("febre", None, 1)
    ds.relatar("")
    ds.ajustar({"tipo": "cansaco", "nivel": 6, "desde": "", "tomou": ""})
    c = tela()["comparacao"]
    assert c["texto"] == "Terceira vez em 7 dias, nível maior que o da última."
    assert "nível 3" in c["fonte"] and "nível 4" in c["fonte"] and "febre" not in json.dumps(c, ensure_ascii=False)
    ds.salvar()
    assert tela()["comparacao"] == c  # depois de guardar, não conta ele mesmo


def test_sem_historico_recente_nao_compara():
    anota(dias=9)
    ds.relatar("")
    ds.ajustar({"tipo": "cansaco", "nivel": 6, "desde": "", "tomou": ""})
    assert tela()["comparacao"] is None


def test_consulta_so_com_o_toque_e_uma_vez():
    i = anota()
    d = tela()
    assert d["fecho"] == {"id": i, "consulta": False} and not ds.ler()["consulta"]
    asyncio.run(rota.fecho("consulta"))
    d = asyncio.run(rota.fecho("consulta"))
    assert d["fecho"]["consulta"] and len(ds.ler()["consulta"]) == 1
    assert next(r for r in d["registros"] if r["tipo"] == "consulta")["texto"] == "Para a consulta: cansaço"
    assert asyncio.run(rota.fecho("pronto"))["fecho"] is None


def test_sintoma_que_volta_sugere_a_consulta_sem_dizer_causa():
    for dias in (4, 2, 0):
        anota("tontura", 5, dias)
    s = tela()["sugestao"]
    assert "relatou tontura em 3 dias" in s["motivo"]


def test_niveis_pulados_nao_viram_subida():
    for n, dias in ((2, 0), (None, 0), (6, 0)):
        anota("enjoo", n, dias, pulou="nivel")
    assert tela()["sugestao"] is None


# ------------------------------------------------------------------ rever
def test_nao_ao_rever_nao_marca_nada():
    diz("estou com febre")
    diz("pular")
    diz("pular")
    assert diz("sim") == skill.REVER and "Melhoras" in diz("não")
    assert "rever" not in ds.ler() and confirm.pending() is None


def test_rever_pergunta_na_hora_sem_dizer_o_assunto(mundo):  # noqa: F811
    anota("enjoo", 7)
    asyncio.run(rota.rever(rota.ReverIn(horas=2)))
    assert not asyncio.run(skill.rodada_rever(datetime.now() + timedelta(hours=1)))
    mundo["livre"] = False  # jogo, gravação ou silêncio: espera
    assert not asyncio.run(skill.rodada_rever(datetime.now() + timedelta(hours=2, minutes=1)))
    mundo["livre"] = True
    assert asyncio.run(skill.rodada_rever(datetime.now() + timedelta(hours=2, minutes=1)))
    fala = mundo["avisos"][-1][1]
    assert "enjoo" not in fala and "7" not in fala
    a = ds.aberto()
    assert a["tipo"] == "enjoo" and a["passo"] == "nivel"  # só o nível: o resto já foi respondido
    diz("quatro")
    assert ds.aberto()["passo"] == "confirmar" and "rever" not in ds.ler()


def test_rever_vencido_ou_de_registro_apagado_some():
    anota()
    ds.marcar_rever()
    assert not ds.hora_de_rever(datetime.now() + timedelta(hours=20)) and "rever" not in ds.ler()
    ds.marcar_rever()
    ds.apagar({r["id"]: r["versao"] for r in ds.registros()})
    assert "rever" not in ds.ler()


def test_rever_com_visita_espera(monkeypatch, mundo):  # noqa: F811
    anota()
    ds.marcar_rever(horas=1)
    monkeypatch.setattr(ds, "com_visita", lambda: True)
    assert not asyncio.run(skill.rodada_rever(datetime.now() + timedelta(hours=1, minutes=1))) and not mundo["avisos"]


def test_rever_sem_registro_recente_e_recusado():
    with pytest.raises(HTTPException) as e:
        asyncio.run(rota.rever(rota.ReverIn(horas=2)))
    assert e.value.status_code == 409


# ------------------------------------------------------------------ check-in
def test_mal_no_checkin_oferece_o_sintoma_e_o_nao_segue_o_checkin(mundo):  # noqa: F811
    pergunta(datetime.now())
    ds.marcar_perguntado()
    fala = diz("mal")
    assert "Se for um sintoma" in fala and ds.aberto()["passo"] == "tipo"
    assert ds.PERGUNTA_DIA in diz("não") and ds.aberto() is None
    diz("foi corrido")
    e = ds.ler()["days"][datetime.now().date().isoformat()]
    assert e["estado"] == "mal" and "corrido" in e["dia"]


def test_mal_e_depois_um_sintoma_nao_repete_pergunta():
    ds.marcar_perguntado()
    diz("mal")
    assert "0 a 10" in diz("dor de cabeça")
    assert ds.aberto()["regioes"] == ["cabeca"]


# ------------------------------------------------------------------ emergência e sigilo
@pytest.mark.parametrize("campos", [{"tipo": "outro", "qual": "falta de ar"}, {"tipo": "outro", "qual": "dormência de um lado"}, {"tomou": "tomei muitos comprimidos"}])
def test_sinal_escrito_na_tela_mostra_o_192(mundo, campos):  # noqa: F811
    r = asyncio.run(rota.dor(rota.DorIn(**campos)))
    assert r["emergencia"] == ds.EMERGENCIA


def test_emergencia_falada_no_meio_do_relato_nao_vira_resposta(mundo):  # noqa: F811
    diz("Jarvis, sintoma")
    assert diz("estou com falta de ar") == ds.EMERGENCIA and not ds.ler()["dores"]


def test_nada_do_sintoma_sai_do_diario(mundo, caplog):  # noqa: F811
    caplog.set_level("DEBUG")
    for f in ("Jarvis, sintoma", "outro", "coceira estranha", "oito", "desde ontem", "piora de noite", "sim"):
        assert ds.para_registro(f) == ds.SIGILO or f == "sim"
        diz(f)
    fora = json.dumps([mundo["tela"], mundo["voz"], session.history, event_log.recent(50) if hasattr(event_log, "recent") else []], ensure_ascii=False, default=str) + caplog.text
    assert "coceira" not in fora and "piora" not in fora
    assert "coceira" not in ds._caminho().read_text(encoding="utf-8")  # noqa: SLF001 - cifrado
    prefs.update(saude_cartao_hoje=True)
    assert "coceira" not in json.dumps(hoje._saude(), ensure_ascii=False)  # noqa: SLF001


@pytest.mark.parametrize("estado", ["ligada", "pausada"])
def test_visita_e_familia_nao_abrem(monkeypatch, estado):
    monkeypatch.setattr(access, "familia", lambda: estado)
    assert diz("Jarvis, sintoma") == skill.SO_SEU and ds.aberto() is None


# ------------------------------------------------------------------ o que já existia
def test_registro_antigo_sem_tipo_continua_sendo_dor():
    d = ds.ler()
    d["dores"].append({"id": "dor-velha", "em": AGORA.isoformat(timespec="minutes"), "regioes": ["cabeca"], "nivel": 5, "desde": "", "tomou": ""})
    ds.gravar(d)
    r = tela()["registros"][0]
    assert r["texto"].startswith("Você relatou dor (cabeça), nível 5, em") and r["sintoma"] == "dor"


def test_semana_e_correcao_de_sintoma_geral():
    i = anota("cansaco", 5)
    assert "cansaço em 1 dia" in ds.semana() and "Dor relatada" not in ds.semana()
    ds.corrigir(i, {"nivel": 2, "regioes": [], "desde": "", "tomou": "dormi mal"})
    x = ds.ler()["dores"][0]
    assert x["nivel"] == 2 and x["corrigido"] and time.time()
    ds.corrigir(anota("dor", 5, regioes=["nuca"]), {"nivel": 3})
    with pytest.raises(ValueError):
        ds.corrigir(ds.ler()["dores"][-1]["id"], {"regioes": []})
    assert NOITE


# ------------------------------------------------------------------ revisão dos PRs 230 a 233
def test_dor_no_joelho_pulando_tudo_nao_inventa_lado():
    assert "0 a 10" in diz("estou com dor no joelho")
    assert "De que lado" in diz("pular")
    for _ in range(3):
        diz("pular")
    assert ds.aberto()["passo"] == "confirmar"
    diz("sim")
    x = ds.ler()["dores"][0]
    assert x["regioes"] == [] and x["nivel"] is None


def test_pular_o_lado_na_tela_guarda_so_o_que_foi_dito():
    ds.relatar("estou com dor de cabeça e no joelho")
    asyncio.run(rota.dor(rota.DorIn(nivel=4)))
    assert ds.aberto()["passo"] == "lado"
    r = asyncio.run(rota.dor(rota.DorIn(pulou="lado")))
    assert r["dor"]["regioes"] == ["cabeca"] and r["dor"]["passo"] == "desde"


@pytest.mark.parametrize("resposta,regioes", [("direito", ["braco_d"]), ("é o esquerdo", ["braco_e"]), ("nos dois", ["braco_d", "braco_e"]), ("pular", [])])
def test_outro_com_lugar_sem_lado_pergunta_o_lado(resposta, regioes):
    diz("Jarvis, sintoma")
    diz("coceira no braço")
    assert "De que lado" in diz("três")
    assert tela()["dor"]["sem_lado"] == "braco"  # a tela mostra o corpo
    diz(resposta)
    a = ds.aberto()
    assert a["regioes"] == regioes and a["passo"] == "desde" and a["qual"] == "coceira no braço"


def _dor(nivel, dias, *regioes):
    ds.relatar("")
    ds.ajustar({"nivel": nivel, "regioes": list(regioes), "desde": "", "tomou": "", "pulou": "onde"})
    ds.salvar(AGORA - timedelta(days=dias))


def test_dor_sem_lugar_compara_e_sugere_sem_misturar_com_as_outras():
    _dor(3, 4)
    _dor(8, 3, "cabeca")
    _dor(9, 2, "lombar")
    _dor(4, 1)
    ds.relatar("")
    ds.ajustar({"nivel": 5, "pulou": "onde", "desde": "", "tomou": ""})
    c = tela()["comparacao"]
    assert c["texto"].startswith("Terceira vez") and "nível 8" not in c["fonte"] and "nível 9" not in c["fonte"]
    ds.salvar()
    s = tela()["sugestao"]
    assert "dor sem lugar marcado em 3 dias" in s["motivo"] and len(ds.ler()["sugestao"]["dores"]) == 3


@pytest.mark.parametrize("texto", ["desde que desmaiei ontem", "desde a falta de ar de hoje"])
def test_sinal_escrito_em_desde_quando_mostra_o_192(mundo, texto):  # noqa: F811
    r = asyncio.run(rota.dor(rota.DorIn(tipo="cansaco", desde=texto)))
    assert r["emergencia"] == ds.EMERGENCIA
    assert ds.EMERGENCIA not in asyncio.run(rota.dor(rota.DorIn(desde="ontem")))["emergencia"]


def test_rever_novo_avisa_que_troca_o_anterior(mundo):  # noqa: F811
    anota("enjoo")
    assert ds.marcar_rever(horas=2) == "marcou"
    diz("estou com febre")
    diz("pular")
    diz("pular")
    fala = diz("sim")
    assert "Isso troca o que combinamos para as" in fala and "enjoo" not in fala
    primeiro = ds.ler()["rever"]
    diz("não")
    assert ds.ler()["rever"] == primeiro  # recusou: o anterior fica
    ds._fecho.update(id=ds.ler()["dores"][-1]["id"], ate=time.monotonic() + 60)  # noqa: SLF001
    assert ds.marcar_rever() == "trocou"


def test_rever_no_dia_seguinte_mostra_a_data():
    noite = datetime(2026, 12, 24, 22, 30)
    assert ds.quando_rever("2026-12-25T02:30", noite) == "02:30 de amanhã (25/12)"
    assert ds.quando_rever("2026-12-24T23:30", noite) == "23:30"
    assert ds.quando_rever("2026-12-23T23:30", noite) == "23:30 de 23/12"  # ontem nunca é "amanhã"


def test_rever_de_ontem_mostra_a_data_e_o_vencido_some(mundo):  # noqa: F811
    anota("enjoo")
    agora = datetime(2026, 12, 25, 1, 0)
    assert ds.marcar_rever(ds.ler()["dores"][-1]["id"], 2, datetime(2026, 12, 24, 21, 30)) == "marcou"
    assert ds.rever_marcado(agora=agora) == "23:30 de 24/12"
    vencido = datetime(2026, 12, 25, 9, 0)
    assert ds.rever_marcado(agora=vencido) == ""
    assert ds.marcar_rever(ds.ler()["dores"][-1]["id"], 2, vencido) == "marcou"  # não diz que trocou algo que já não valia


def test_a_rota_manda_o_rever_pronto_para_a_tela(mundo):  # noqa: F811
    anota("enjoo")
    ds.marcar_rever(horas=2)
    assert tela()["rever"] == ds.quando_rever(ds.ler()["rever"]["em"]) and "T" not in tela()["rever"]
    d = ds.ler()
    d["rever"]["em"] = (datetime.now() - timedelta(days=1)).isoformat(timespec="minutes")
    ds.gravar(d)
    assert tela()["rever"] == ""
