"""V9.6.3 (Mega Otimização): modo leve à mão e sozinho, e a fila dos trabalhos pesados."""
import asyncio
import functools

import pytest

from core.skills import registry
from modules import atencao, consumo, desk, modo_leve


def em_laco(fn):
    @functools.wraps(fn)
    def roda(*a, **k):
        asyncio.run(fn(*a, **k))

    return roda


@pytest.fixture
def pc(monkeypatch):
    """O PC de mentira: mude `ctx` e `bateria` à vontade."""
    d = {"ctx": "livre", "bateria": False, "pico": False}
    monkeypatch.setattr(atencao, "contexto", lambda: d["ctx"])
    monkeypatch.setattr(modo_leve, "_na_bateria", lambda: d["bateria"])
    monkeypatch.setattr(modo_leve, "_em_pico", lambda agora: d["pico"])
    return d


@pytest.fixture
def relogio(monkeypatch):
    """Tempo falso para a fila: dormir só anda o relógio."""
    t = {"mono": 1000.0, "dormiu": []}

    async def dorme(s):
        t["dormiu"].append(round(s))
        t["mono"] += s

    monkeypatch.setattr(modo_leve.time, "monotonic", lambda: t["mono"])
    monkeypatch.setattr(modo_leve.asyncio, "sleep", dorme)
    return t


def leve():
    e = modo_leve.estado(novo=True)
    return e["ativo"], e["motivo"]


@pytest.mark.parametrize("ctx,motivo", [("gamer", "jogo"), ("partida", "jogo"), ("jogo", "jogo"), ("estudio", "gravacao")])
def test_liga_sozinho_no_jogo_e_na_gravacao_e_volta(pc, ctx, motivo):
    assert leve() == (False, "")
    pc["ctx"] = ctx
    assert leve() == (True, motivo)
    pc["ctx"] = "livre"
    assert leve() == (False, "")


def test_bateria_e_pico_tambem_ligam(pc):
    pc["bateria"] = True
    assert leve() == (True, "bateria")
    pc.update(bateria=False, pico=True)
    assert leve() == (True, "pico")


def test_pico_so_conta_o_episodio_aberto_e_recente(monkeypatch):
    ep = {"ini": 1000, "visto": 1100}
    monkeypatch.setattr(consumo, "ler", lambda: {"aberto": ep})
    assert modo_leve._em_pico(1100)
    assert not modo_leve._em_pico(1300)  # o PC ficou suspenso: a leitura é velha
    ep["ini"] = 1080
    assert not modo_leve._em_pico(1100)  # pico curto não muda nada


@pytest.mark.parametrize("antes", ["auto", "nao"])
def test_a_mao_vale_ate_desligar_e_devolve_a_escolha_de_antes(pc, antes):
    desk.update_config({"desempenho": {"leve": antes}})
    assert modo_leve.definir(True) == {"leve": "sim", "ativo": True, "motivo": "manual"}
    modo_leve.definir(True)  # pedir duas vezes não perde a escolha de antes
    assert modo_leve.definir(False)["ativo"] is False
    assert modo_leve.escolha() == antes


def test_automatico_desligado_em_personalizar_nao_liga(pc):
    desk.update_config({"desempenho": {"leve": "nao"}})
    pc["ctx"] = "gamer"
    assert leve() == (False, "")


def test_desligar_no_meio_do_jogo_vale_para_este_jogo(pc):
    pc["ctx"] = "gamer"
    assert modo_leve.definir(False)["dispensei"] == "jogo"
    assert leve() == (False, "")
    pc["ctx"] = "livre"
    leve()
    pc["ctx"] = "gamer"
    assert leve() == (True, "jogo")  # outro jogo: liga de novo


def test_sem_conseguir_ler_o_contexto_vale_a_ultima(pc, monkeypatch):
    pc["ctx"] = "gamer"
    leve()
    monkeypatch.setattr(atencao, "contexto", lambda: 1 / 0)
    assert leve() == (True, "jogo")


@em_laco
async def test_dois_pesados_nao_comecam_no_mesmo_minuto(pc, relogio):
    assert await modo_leve.vez("noticias", "jogo") and await modo_leve.vez("mundo") and await modo_leve.vez("backup", "leve")
    assert relogio["dormiu"] == [60, 60]


@em_laco
async def test_quem_chega_junto_reserva_vagas_diferentes(pc, monkeypatch):
    dormiu, real = [], asyncio.sleep

    async def dorme(s):
        dormiu.append(round(s))
        await real(0)

    monkeypatch.setattr(modo_leve.asyncio, "sleep", dorme)
    assert all(await asyncio.gather(*(modo_leve.vez(n) for n in "abc")))
    assert sorted(dormiu) == [60, 120]


@em_laco
async def test_no_jogo_nada_pesado_comeca_nem_depois_de_um_dia(pc, relogio, monkeypatch):
    pc["ctx"] = "partida"
    leve()
    assert not await modo_leve.vez("backup", "leve") and not await modo_leve.vez("noticias", "jogo")
    modo_leve._adiado["backup"] -= 2 * modo_leve.ESPERA_MAX_S
    assert not await modo_leve.vez("backup", "leve")
    assert await modo_leve.vez("mundo")  # chuva forte e terremoto não esperam


@em_laco
async def test_modo_leve_a_mao_por_dias_nao_some_com_o_backup(pc, relogio):
    modo_leve.definir(True)
    assert not await modo_leve.vez("backup", "leve")
    assert await modo_leve.vez("noticias", "jogo")
    modo_leve._adiado["backup"] -= modo_leve.ESPERA_MAX_S + 1
    assert await modo_leve.vez("backup", "leve")
    assert not await modo_leve.vez("backup", "leve")  # e a espera recomeça


def test_ritmo_mais_lento_so_no_leve(pc):
    assert modo_leve.ritmo(60) == 60
    modo_leve.definir(True)
    assert modo_leve.ritmo(60) == 180


@em_laco
async def test_telas_so_sao_avisadas_quando_muda(pc, monkeypatch):
    from core import runtime

    saiu = []

    async def manda(msg):
        saiu.append(msg)

    monkeypatch.setattr(runtime.manager, "broadcast", manda)
    await modo_leve.anunciar()
    assert saiu == []
    pc["ctx"] = "gamer"
    leve()
    await modo_leve.anunciar()
    await modo_leve.anunciar()
    assert [m["data"]["ativo"] for m in saiu] == [True] and saiu[0]["type"] == "desempenho"


def test_aviso_de_processador_diz_o_que_ja_fiz_so_quando_fiz(pc):
    ep = {"ini": 0, "pc": 95.0, "n": 1}
    jarvis = {"motivo": "longo", "ep": ep, "causa": {"tipo": "jarvis", "parte": "janelas", "parte_pct": 30, "eu": 40}}
    assert modo_leve.o_que_fiz() == ""
    pc["pico"] = True
    leve()
    texto, _ = consumo.frase(jarvis, 300, modo_leve.o_que_fiz())
    assert "Já entrei no modo leve" in texto and texto.index("30%") < texto.index("Já entrei") < texto.index("Recolha a ilha")
    assert "modo leve" not in consumo.frase(jarvis, 300)[0]


# ------------------------------------------------------------------ voz
@pytest.mark.parametrize("frase,ativo", [
    ("modo leve", True), ("liga o modo leve", True), ("jarvis modo leve", True), ("entra no modo leve", True), ("ativa o modo economico", True),
    ("desliga o modo leve", False), ("sai do modo leve", False), ("desativa o modo leve por favor", False)])
def test_frases_que_mudam(real_skills, frase, ativo):
    sk, args = registry.match(frase, frase)
    assert (sk.name, args) == ("modo_leve", {"ativo": ativo})


@pytest.mark.parametrize("frase", ["o modo leve esta ligado", "voce esta em modo leve", "por que o modo leve ligou"])
def test_frases_que_perguntam(real_skills, frase):
    assert registry.match(frase, frase)[0].name == "ver_modo_leve"


@pytest.mark.parametrize("frase", ["modo gamer", "liga o modo foco", "otimiza o sistema", "o que e o modo leve do celular", "quero um almoco leve"])
def test_frases_dos_outros(real_skills, frase):
    achou = registry.match(frase, frase)
    assert achou is None or "modo_leve" not in achou[0].name


@em_laco
async def test_pela_voz_liga_explica_e_desliga(real_skills, pc):
    from core.skills import SkillContext

    ctx = SkillContext(message="modo leve", norm="modo leve")
    r = await registry.get("modo_leve").handler(ctx, ativo=True)
    assert "Modo leve ligado" in r.speech and leve() == (True, "manual")
    assert "o senhor pediu" in registry.get("ver_modo_leve").handler(ctx).speech
    r = await registry.get("modo_leve").handler(ctx, ativo=False)
    assert "Voltei ao normal" in r.speech and leve() == (False, "")
