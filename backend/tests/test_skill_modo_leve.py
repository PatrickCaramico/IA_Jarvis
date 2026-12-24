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
    d = {"ctx": "livre", "bateria": False, "pico": False, "fraco": False}
    monkeypatch.setattr(atencao, "contexto", lambda: d["ctx"])
    monkeypatch.setattr(modo_leve, "_pc_fraco", lambda: d["fraco"])
    monkeypatch.setattr(modo_leve, "_na_bateria", lambda: d["bateria"])
    monkeypatch.setattr(modo_leve, "_em_pico", lambda agora: d["pico"])
    return d


@pytest.fixture
def relogio(monkeypatch):
    """Tempo falso para a fila: dormir só anda o relógio."""
    t, real = {"mono": 1000.0, "dormiu": []}, asyncio.sleep

    async def dorme(s):
        t["dormiu"].append(round(s))
        t["mono"] += s
        await real(0)

    monkeypatch.setattr(modo_leve.time, "monotonic", lambda: t["mono"])
    monkeypatch.setattr(modo_leve.asyncio, "sleep", dorme)
    return t


async def vez(nome, espera="", urgente=False):
    async with modo_leve.trabalho(nome, espera, urgente) as pode:
        return pode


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


def test_desligar_no_meio_do_jogo_vale_para_este_jogo(pc, monkeypatch):
    agora = {"t": 1e9}
    monkeypatch.setattr(modo_leve.time, "time", lambda: agora["t"])
    pc.update(ctx="gamer", bateria=True)
    r = modo_leve.definir(False)
    assert (r["dispensei"], r["esperando"]) == ("jogo", "jogo")
    assert leve() == (False, "")  # nem pela bateria, que já estava ali
    modo_leve.reset_for_tests()  # o JARVIS reiniciou no meio da partida
    assert leve() == (False, "")
    pc["ctx"] = "livre"
    agora["t"] += 30
    leve()
    pc["ctx"] = "gamer"
    assert leve() == (False, "")  # foi só um Alt+Tab
    pc["ctx"] = "livre"
    leve()
    agora["t"] += modo_leve.ESQUECE_S - 1
    leve()
    modo_leve.reset_for_tests()  # reiniciar não zera o relógio da ausência
    agora["t"] += 1
    assert leve() == (False, "")  # a bateria continua dispensada
    pc["ctx"] = "gamer"
    assert leve() == (True, "jogo")  # outro jogo: liga de novo


def test_horas_sem_ninguem_perguntar_nao_sao_ausencia(pc, monkeypatch):
    agora = {"t": 1e9}
    monkeypatch.setattr(modo_leve.time, "time", lambda: agora["t"])
    pc["ctx"] = "gamer"
    modo_leve.definir(False)
    agora["t"] += 3 * 3600  # a última leitura é velha, mas o jogo é o mesmo
    assert leve() == (False, "")
    pc["ctx"] = "livre"
    leve()
    agora["t"] -= 7200  # o relógio do PC voltou
    leve()
    agora["t"] += modo_leve.ESQUECE_S
    leve()
    pc["ctx"] = "gamer"
    assert leve() == (True, "jogo")


def test_arquivo_do_formato_anterior_ou_estragado(pc):
    pc["ctx"] = "gamer"
    modo_leve.safe_io.write_json(modo_leve._PATH, {"dispensados": ["jogo", 3, "nada"]})
    assert leve() == (False, "")
    for lixo in ({"dispensados": {"jogo": "x"}}, {"dispensados": 5}, []):
        modo_leve.safe_io.write_json(modo_leve._PATH, lixo)
        modo_leve.reset_for_tests()
        assert leve() == (True, "jogo")


def test_falha_ao_guardar_nao_quebra_a_fala_e_tenta_de_novo(pc, monkeypatch, caplog):
    grava, falha = modo_leve.safe_io.write_json, {"sim": True}

    def as_vezes(path, dado):
        if falha["sim"] and path == modo_leve._PATH:
            raise PermissionError("OneDrive")
        grava(path, dado)

    monkeypatch.setattr(modo_leve.safe_io, "write_json", as_vezes)
    pc["ctx"] = "gamer"
    assert modo_leve.definir(False)["dispensei"] == "jogo" and leve() == (False, "")
    leve()
    assert sum("não consegui guardar" in r.getMessage() for r in caplog.records) == 1
    falha["sim"] = False
    leve()
    modo_leve.reset_for_tests()
    assert leve() == (False, "")  # chegou ao arquivo


def test_pc_fraco_dispensado_por_voz_volta_quando_ele_pede(pc):
    pc["fraco"] = True
    assert modo_leve.definir(False)["dispensei"] == "fraco" and leve() == (False, "")
    pc["bateria"] = True
    assert leve() == (True, "bateria")  # as outras causas continuam valendo
    pc["bateria"] = False
    desk.update_config({"desempenho": {"leve": "auto"}})  # escolheu Automático em Personalizar
    assert leve() == (True, "fraco")
    modo_leve.definir(False)
    modo_leve.definir(True)
    assert leve() == (True, "manual")


def test_voz_e_personalizar_ao_mesmo_tempo_nao_travam(pc):
    import threading

    pc["ctx"] = "gamer"
    ts = [threading.Thread(target=lambda: [modo_leve.definir(i % 2 == 0) for i in range(15)], daemon=True),
          threading.Thread(target=lambda: [desk.update_config({"desempenho": {"leve": "auto"}}) for _ in range(15)], daemon=True)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(20)
    assert not any(t.is_alive() for t in ts)


def test_sem_conseguir_ler_o_contexto_vale_a_ultima(pc, monkeypatch):
    pc["ctx"] = "gamer"
    leve()
    monkeypatch.setattr(atencao, "contexto", lambda: 1 / 0)
    assert leve() == (True, "jogo")


@em_laco
async def test_dois_pesados_nao_comecam_no_mesmo_minuto(pc, relogio):
    assert await vez("noticias", "jogo") and await vez("mundo") and await vez("backup", "leve")
    assert sum(relogio["dormiu"]) == 120


@em_laco
async def test_quem_chega_junto_comeca_um_de_cada_vez(pc, relogio):
    comecos = []

    async def um(nome):
        async with modo_leve.trabalho(nome):
            comecos.append(relogio["mono"])

    await asyncio.gather(*(um(n) for n in "abc"))
    assert all(b - a >= 60 for a, b in zip(comecos, comecos[1:])) and len(comecos) == 3


@em_laco
async def test_trabalho_comprido_segura_a_fila_mas_nao_o_aviso_de_perigo(pc, relogio):
    async with modo_leve.trabalho("backup") as pode:
        assert pode
        ini = relogio["mono"]
        assert await vez("mundo", urgente=True)
        assert relogio["mono"] - ini == modo_leve.TETO_URGENTE_S
        ini = relogio["mono"]
        assert not await vez("noticias", "jogo")  # desiste e tenta de novo em minutos
        assert relogio["mono"] - ini == modo_leve.TETO_S and "noticias" in modo_leve._adiado
    assert await vez("noticias", "jogo")


@em_laco
async def test_urgente_passa_na_frente_de_quem_ja_esperava(pc, relogio):
    ordem = []

    async def um(nome, **k):
        async with modo_leve.trabalho(nome, **k):
            ordem.append(nome)

    await vez("primeiro")
    await asyncio.gather(um("varredura"), um("backup"), um("mundo", urgente=True))
    assert ordem[0] == "mundo"


@em_laco
async def test_o_jogo_que_comeca_enquanto_ele_esta_na_fila_tambem_segura(pc, relogio, monkeypatch):
    assert await vez("noticias")
    anda = modo_leve.asyncio.sleep

    async def dorme(s):
        pc["ctx"] = "gamer"  # sem esquecer(): a leitura de segundos atrás ainda diz "livre"
        await anda(s)

    monkeypatch.setattr(modo_leve.asyncio, "sleep", dorme)
    assert not await vez("backup", "leve")


@em_laco
async def test_cancelado_na_fila_ou_no_trabalho_nao_prende_a_vaga(pc):
    assert await vez("a")
    t = asyncio.create_task(vez("b"))
    await asyncio.sleep(0.05)
    t.cancel()
    await asyncio.gather(t, return_exceptions=True)
    assert modo_leve._fila["espera"] == [] and not modo_leve._fila["donos"]
    modo_leve._fila["livre"] = 0.0

    async def longo():
        async with modo_leve.trabalho("c"):
            await asyncio.Event().wait()

    t = asyncio.create_task(longo())
    await asyncio.sleep(0.05)
    assert modo_leve._fila["donos"]
    t.cancel()
    await asyncio.gather(t, return_exceptions=True)
    assert not modo_leve._fila["donos"]


@em_laco
async def test_adiado_volta_em_minutos_quando_o_jogo_acaba(pc, relogio):
    pc["ctx"] = "gamer"
    assert not await vez("atualizacao", "leve")
    ini, voltas = relogio["mono"], []
    segura = modo_leve._segura

    def olha(*a):
        voltas.append(1)
        if len(voltas) == 3:
            pc["ctx"] = "livre"
        return segura(*a)

    modo_leve._segura = olha
    try:
        await modo_leve.descansar("atualizacao", 40 * 60)
    finally:
        modo_leve._segura = segura
    assert relogio["mono"] - ini == 3 * modo_leve.TENTA_S
    assert await vez("atualizacao", "leve")
    ini = relogio["mono"]
    await modo_leve.descansar("atualizacao", 40 * 60)  # feito: a volta inteira
    assert relogio["mono"] - ini == 40 * 60


@em_laco
async def test_pc_fraco_fica_leve_mas_nao_perde_o_backup(pc, relogio):
    pc["fraco"] = True
    assert leve() == (True, "fraco") and modo_leve.ritmo(60) == 180
    assert await vez("backup", "leve")


def test_as_telas_perguntam_sem_reler_o_arquivo(pc, monkeypatch):
    lidas, ler = [], desk._load
    monkeypatch.setattr(desk, "_load", lambda: lidas.append(1) or ler())
    for _ in range(20):
        modo_leve.estado()
    assert len(lidas) == 1
    desk.update_config({"desempenho": {"leve": "sim"}})
    assert modo_leve.estado()["leve"] == "sim"  # mudou: vale na hora


@pytest.mark.parametrize("lixo", ["sim", "talvez", None, 3])
def test_a_escolha_de_antes_estragada_vira_automatico(pc, lixo):
    modo_leve.definir(True)
    d = desk._load()
    d["desempenho"]["antes"] = lixo
    desk._save(d)
    assert modo_leve.definir(False)["ativo"] is False and modo_leve.escolha() == "auto"


def test_a_poda_do_historico_nao_roda_na_subida():
    from skills import historico

    dormiu = []

    async def dorme(s):
        dormiu.append(s)
        raise asyncio.CancelledError

    async def roda():
        real, historico.asyncio.sleep = asyncio.sleep, dorme
        try:
            await historico.historico_poda()
        except asyncio.CancelledError:
            pass
        finally:
            historico.asyncio.sleep = real

    asyncio.run(roda())
    assert dormiu == [historico.PODA_DEPOIS_S]


def test_clima_noticias_e_agenda_nao_buscam_de_novo_dentro_do_prazo(monkeypatch):
    """O prazo dos caches que já existiam: dentro dele não sai pedido; passado, sai um."""
    import types

    from modules import calendar_hub, news_radar, world_data
    from services import http_client

    relogio, pedidos = {"t": 1e6}, []
    falso = types.SimpleNamespace(monotonic=lambda: relogio["t"], time=lambda: relogio["t"], sleep=lambda s: None, perf_counter=lambda: relogio["t"])

    class Resposta:
        content, text, status_code, ok, headers = b"BEGIN:VCALENDAR", "{}", 200, True, {}

        def raise_for_status(self):
            return None

        def json(self):
            return {}

    def pega(*a, **k):
        pedidos.append(1)
        return Resposta()

    for mod in (calendar_hub, http_client, news_radar):
        monkeypatch.setattr(mod, "time", falso)
    monkeypatch.setattr(calendar_hub.requests, "get", pega)
    monkeypatch.setattr(http_client, "session", lambda: types.SimpleNamespace(get=pega))
    http_client.clear_cache()
    monkeypatch.setattr(news_radar, "_baixar", lambda url: pedidos.append(1) or b"<rss/>")
    monkeypatch.setattr(world_data, "parse_forecast", lambda d: d)
    monkeypatch.setattr(calendar_hub, "_cache", {})
    monkeypatch.setattr(news_radar, "_cache", {})
    for busca, prazo in ((lambda: calendar_hub._fetch("https://exemplo.test/a.ics"), calendar_hub.CACHE_SECONDS),
                         (lambda: news_radar._fetch("teste", "https://exemplo.test/rss", 5), news_radar._CACHE_TTL_SECONDS),
                         (lambda: world_data.forecast(-1.234, -2.345), 600)):
        pedidos.clear()
        for _ in range(3):
            busca()
        assert len(pedidos) == 1
        relogio["t"] += prazo + 1
        busca()
        assert len(pedidos) == 2
    http_client.clear_cache()


@em_laco
async def test_no_jogo_nada_pesado_comeca_nem_depois_de_um_dia(pc, relogio, monkeypatch):
    pc["ctx"] = "partida"
    leve()
    assert not await vez("backup", "leve") and not await vez("noticias", "jogo")
    modo_leve._adiado["backup"] -= 2 * modo_leve.ESPERA_MAX_S
    assert not await vez("backup", "leve")
    assert await vez("mundo")  # chuva forte e terremoto não esperam


@em_laco
async def test_modo_leve_a_mao_por_dias_nao_some_com_o_backup(pc, relogio):
    modo_leve.definir(True)
    assert not await vez("backup", "leve")
    assert await vez("noticias", "jogo")
    modo_leve._adiado["backup"] -= modo_leve.ESPERA_MAX_S + 1
    assert await vez("backup", "leve")
    assert not await vez("backup", "leve")  # e a espera recomeça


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
    pc["ctx"] = "gamer"
    leve()
    assert modo_leve.o_que_fiz() == ""  # já estava leve pelo jogo: não foi o pico
    pc.update(ctx="livre", pico=True)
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


@em_laco
async def test_desligar_no_jogo_diz_que_o_pesado_continua_esperando(real_skills, pc):
    from core.skills import SkillContext

    pc["ctx"] = "gamer"
    r = await registry.get("modo_leve").handler(SkillContext(message="", norm=""), ativo=False)
    assert "continuam esperando o jogo acabar" in r.speech and "Voltei ao normal" not in r.speech


@em_laco
async def test_pc_fraco_ouve_que_nao_volta_sozinho(real_skills, pc):
    from core.skills import SkillContext

    pc["fraco"] = True
    r = await registry.get("modo_leve").handler(SkillContext(message="", norm=""), ativo=False)
    assert "assim fica" in r.speech and "depois que isso passar" not in r.speech


# ------------------------------------------------------------------ dentro da vaga, a condição é conferida de novo
class Chega(BaseException):
    pass


def vaga_que_muda(monkeypatch, muda):
    """A fila demora e, quando a vez chega, o mundo mudou."""
    import contextlib

    @contextlib.asynccontextmanager
    async def trabalho(*a, **k):
        muda()
        yield True

    async def fim(*a, **k):
        raise Chega

    monkeypatch.setattr(modo_leve, "trabalho", trabalho)
    monkeypatch.setattr(modo_leve, "descansar", fim)


@pytest.mark.parametrize("fez_por_voz", [False, True])
def test_backup_feito_por_voz_durante_a_fila_nao_se_repete(monkeypatch, fez_por_voz):
    from skills import guardiao_dados as gd

    d, feitos = {"devido": True}, []

    async def backup(data, agora):
        feitos.append(1)
        return True

    monkeypatch.setattr(gd, "backup_devido", lambda data, agora: d["devido"])
    monkeypatch.setattr(gd, "_backup_automatico", backup)
    monkeypatch.setattr(gd, "disco_sistema", lambda: (100.0, 50.0))
    monkeypatch.setattr(gd, "disco_aviso", lambda *a: "")
    vaga_que_muda(monkeypatch, lambda: d.update(devido=not fez_por_voz))
    with pytest.raises(Chega):
        asyncio.run(gd.guardiao_dados.__wrapped__() if hasattr(gd.guardiao_dados, "__wrapped__") else gd.guardiao_dados())
    assert len(feitos) == (0 if fez_por_voz else 1)


@pytest.mark.parametrize("voltou", [False, True])
def test_varredura_nao_comeca_se_ele_voltou_ao_pc_durante_a_fila(monkeypatch, voltou):
    from modules import pc_scan
    from skills import seguranca, tempo_de_tela

    parado, varreu, voltas, real = {"s": 1e6}, [], [], asyncio.sleep

    async def dorme(s):
        voltas.append(s)
        if len(voltas) > 1:
            raise Chega
        await real(0)

    class Hora(seguranca.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 24, 15, 0)

    monkeypatch.setattr(seguranca, "datetime", Hora)
    monkeypatch.setattr(seguranca.asyncio, "sleep", dorme)
    monkeypatch.setattr(tempo_de_tela, "idle_seconds", lambda: parado["s"])
    monkeypatch.setattr(pc_scan, "scan", lambda: varreu.append(1) or {})
    monkeypatch.setattr(seguranca, "worth_optimizing", lambda scan: [])
    vaga_que_muda(monkeypatch, lambda: parado.update(s=0 if voltou else 1e6))
    with pytest.raises(Chega):
        asyncio.run(seguranca.optimize_loop())
    assert len(varreu) == (0 if voltou else 1)


def test_atualizacao_avisa_e_espera_fora_da_vaga(monkeypatch):
    """Com versão nova ela espera até 3 h por um bom momento: segurando a vaga, o backup ficava parado junto."""
    import contextlib

    from modules import auto_update, self_update

    dentro, visto = {"n": 0}, []

    @contextlib.asynccontextmanager
    async def trabalho(*a, **k):
        dentro["n"] += 1
        yield True
        dentro["n"] -= 1

    async def rodada():
        visto.append(dentro["n"])
        return "atualizando"

    async def nada(*a):
        return None

    monkeypatch.setattr(auto_update.os, "name", "nt")
    monkeypatch.setattr(auto_update.asyncio, "sleep", nada)
    monkeypatch.setattr(auto_update, "enabled", lambda: True)
    monkeypatch.setattr(self_update, "check", lambda *a: visto.append(dentro["n"]) or {"available": True})
    monkeypatch.setattr(auto_update, "check_and_update", rodada)
    monkeypatch.setattr(modo_leve, "trabalho", trabalho)
    asyncio.run(auto_update.auto_update_loop())
    assert visto == [1, 0]
