"""V9.6.3 (Mega Otimização): tarefa de fundo que cai, trava ou pesa volta sozinha, sem derrubar as outras."""
import asyncio
import threading
import time

import pytest

from core.skills import registry
from modules import autodiagnostico, consumo, microfone, recuperacao

REAL_SLEEP = asyncio.sleep


@pytest.fixture
def avisos(monkeypatch):
    from core import watchers

    saiu = []

    async def entrega(tipo, texto, **k):
        saiu.append((tipo, texto, k.get("pergunta")))
        return "tela"

    monkeypatch.setattr(watchers, "deliver_alert", entrega)
    monkeypatch.setattr(recuperacao, "CONFIRMA_S", 0.02)
    return saiu


async def ate(cond):
    for _ in range(400):
        if cond():
            return
        await REAL_SLEEP(0.005)
    raise AssertionError("não aconteceu a tempo")


def rapido(monkeypatch):
    """As esperas do supervisor passam na hora (as do teste não)."""
    dormiu = []

    async def dorme(s, *a):
        dormiu.append(s)
        await REAL_SLEEP(0)

    monkeypatch.setattr(recuperacao.asyncio, "sleep", dorme)
    return dormiu


async def fim(*tarefas):
    for t in tarefas:
        t.cancel()
    await asyncio.gather(*tarefas, return_exceptions=True)


def test_a_que_cai_volta_e_a_outra_nem_percebe(avisos, monkeypatch):
    dormiu, vezes, outra = rapido(monkeypatch), [], []

    async def news_watcher_loop():
        vezes.append(1)
        if len(vezes) < 4:
            raise RuntimeError("quebrou")
        await asyncio.Event().wait()

    async def firme():
        outra.append(1)
        await asyncio.Event().wait()

    async def roda():
        a, b = (asyncio.create_task(recuperacao.vigiar(f.__name__, f)) for f in (news_watcher_loop, firme))
        await ate(lambda: avisos)
        assert len(vezes) == 4 and outra == [1] and recuperacao.estado()["ok"] == ["as notícias", "a tarefa “firme”"]
        await fim(a, b)

    asyncio.run(roda())
    assert dormiu == [5.0, 10.0, 20.0]
    assert len(avisos) == 1 and "as notícias" in avisos[0][1] and "quebrou" not in avisos[0][1]


def test_a_que_termina_de_proposito_nao_volta(avisos):
    vezes = []

    async def uma():
        vezes.append(1)

    asyncio.run(recuperacao.vigiar("uma", uma))
    assert vezes == [1] and avisos == [] and recuperacao.estado()["ok"] == []


def test_desligar_o_jarvis_encerra_a_tarefa_de_dentro(avisos):
    async def roda():
        async def laco():
            await asyncio.Event().wait()

        t = asyncio.create_task(recuperacao.vigiar("laco", laco))
        await ate(lambda: recuperacao._servicos.get("laco", {}).get("tarefa"))
        dentro = recuperacao._servicos["laco"]["tarefa"]
        await REAL_SLEEP(0)
        await fim(t)
        await REAL_SLEEP(0)
        assert dentro.cancelled()

    asyncio.run(roda())
    assert avisos == []


async def passa(minutos, inicio=1e6, passo=60):
    """Confere de minuto em minuto, num relógio de mentira."""
    for i in range(minutos + 1):
        await recuperacao.conferir(inicio + i * passo)
        await REAL_SLEEP(0.002)
    return inicio + minutos * passo


def test_espera_que_nao_anda_e_religada_sozinha(avisos):
    vezes = []

    async def roda():
        async def sync_loop():
            vezes.append(1)
            await asyncio.get_running_loop().create_future()  # ninguém nunca responde

        t = asyncio.create_task(recuperacao.vigiar("sync_loop", sync_loop))
        await REAL_SLEEP(0.01)
        await passa(14)
        assert vezes == [1]
        await passa(17, 2e6)
        assert avisos == []  # ainda não sei se voltou
        await ate(lambda: avisos)
        assert len(vezes) == 2
        await fim(t)

    asyncio.run(roda())
    assert len(avisos) == 1 and "o modo nuvem" in avisos[0][1] and avisos[0][0] == "saude"


def test_laco_que_engole_o_cancelamento_tambem_volta(avisos):
    vezes = []

    async def roda():
        async def laco():
            vezes.append(1)
            try:
                await asyncio.get_running_loop().create_future()
            except asyncio.CancelledError:
                return  # como os laços antigos do watchers.py (break)

        t = asyncio.create_task(recuperacao.vigiar("laco", laco))
        await REAL_SLEEP(0.01)
        await passa(17)
        await ate(lambda: len(vezes) == 2)
        await fim(t)

    asyncio.run(roda())


def test_esperar_dentro_do_prazo_nao_e_travar(avisos):
    vezes = []

    async def roda():
        async def dorme():
            vezes.append("d")
            await asyncio.sleep(86400)

        async def sinal():
            vezes.append("s")
            await asyncio.Event().wait()

        async def prazo():
            vezes.append("p")
            await asyncio.wait_for(asyncio.get_running_loop().create_future(), 6000)

        ts = [asyncio.create_task(recuperacao.vigiar(f.__name__, f)) for f in (dorme, sinal, prazo)]
        await REAL_SLEEP(0.01)
        em = await passa(55)
        assert sorted(vezes) == ["d", "p", "s"]
        em = await passa(10, em + 60)  # o sinal não veio em uma hora
        await ate(lambda: sorted(vezes) == ["d", "p", "s", "s"])
        await passa(45, em + 60)  # passou dos 6000 s que a própria espera disse que ia durar
        await ate(lambda: vezes.count("p") == 2)
        assert vezes.count("d") == 1
        await fim(*ts)

    asyncio.run(roda())


@pytest.mark.parametrize("anda", ["processador", "batida"])
def test_backup_de_20_minutos_andando_nao_e_travamento(avisos, monkeypatch, anda):
    solta, vezes, minuto = threading.Event(), [], {"n": 0}

    def trabalho(_):
        if not vezes:
            return None
        minuto["n"] += 1
        return {"desde": 0.0, "cpu": minuto["n"] * 0.1 if anda == "processador" else 1.0}

    monkeypatch.setattr(consumo, "trabalho", trabalho)
    if anda == "batida":
        monkeypatch.setattr(consumo, "batidas", lambda _: minuto["n"])

    async def roda():
        async def guardiao_dados():
            vezes.append(1)
            await asyncio.to_thread(solta.wait, 20)
            await asyncio.sleep(86400)

        t = asyncio.create_task(recuperacao.vigiar("guardiao_dados", guardiao_dados))
        await REAL_SLEEP(0.01)
        em = await passa(50)
        assert recuperacao.estado()["ok"] == ["o backup automático"]
        await passa(140, em + 60)  # andando, mas passou de três horas: aí já não é normal
        assert recuperacao.estado()["parada"] == ["o backup automático"]
        solta.set()
        await fim(t)

    asyncio.run(roda())
    assert vezes == [1] and len(avisos) == 1


def test_trabalho_preso_fica_parado_oferece_reiniciar_e_volta_se_soltar(avisos):
    solta, vezes = threading.Event(), []

    async def roda():
        async def guardiao_dados():
            vezes.append(1)
            await asyncio.to_thread(solta.wait, 20)
            await asyncio.sleep(86400)

        t = asyncio.create_task(recuperacao.vigiar("guardiao_dados", guardiao_dados))
        await REAL_SLEEP(0.01)
        fim_em = await passa(40)
        assert recuperacao.estado()["parada"] == ["o backup automático"]
        r = await autodiagnostico.ver_tarefas(False)
        assert r["status"] == autodiagnostico.FORA and "reinicia o JARVIS" in r["acao"]
        solta.set()
        await ate(lambda: "sleep" in recuperacao.onde_espera(recuperacao._servicos["guardiao_dados"]["coro"])[1])
        await recuperacao.conferir(fim_em + 60)
        assert recuperacao.estado()["ok"] == ["o backup automático"]
        await fim(t)

    asyncio.run(roda())
    assert vezes == [1]  # não abriu outra por cima da presa
    assert len(avisos) == 1 and avisos[0][0] == "falha" and avisos[0][2][1]["name"] == "reiniciar_jarvis"


@pytest.mark.parametrize("jeito", ["gather", "filha", "shield"])
def test_trabalho_longo_por_outra_tarefa_com_batida_nao_e_travamento(avisos, jeito):
    solta, vezes, minuto = threading.Event(), [], {"bate": True}

    async def roda():
        consumo.instalar(asyncio.get_running_loop())

        def trabalha():
            while not solta.wait(0.0005):
                if minuto["bate"]:
                    consumo.batida()

        async def otimizacao_diaria():
            vezes.append(1)
            dentro = asyncio.to_thread(trabalha)
            await (asyncio.gather(dentro, asyncio.sleep(0)) if jeito == "gather" else asyncio.create_task(dentro) if jeito == "filha" else asyncio.shield(dentro))
            await asyncio.sleep(86400)

        t = asyncio.create_task(recuperacao.vigiar("otimizacao_diaria", otimizacao_diaria))
        await ate(lambda: consumo.trabalho("otimizacao_diaria"))
        em = await passa(50)
        assert vezes == [1] and avisos == [] and recuperacao.estado()["ok"] == ["a tarefa “otimizacao diaria”"]
        minuto["bate"] = False  # parou de dar notícia
        consumo._em_curso["otimizacao_diaria"] = {k: (-1, c, d) for k, (n, c, d) in consumo._em_curso["otimizacao_diaria"].items()}
        await passa(40, em + 60)
        assert vezes == [1] and len(avisos) == 1  # presa: oferece reiniciar, sem abrir outra por cima
        solta.set()
        await fim(t)

    asyncio.run(roda())


def test_subprocesso_e_filha_que_anda_contam_como_andar(avisos):
    async def roda():
        passos = asyncio.Queue()

        async def interna():
            while True:
                await passo()

        async def passo():
            await asyncio.get_running_loop().create_task(_um())

        async def _um():
            fut = asyncio.get_running_loop().create_future()
            passos.put_nowait(fut)
            await fut

        async def laco():
            await asyncio.gather(interna(), asyncio.get_running_loop().create_future())

        t = asyncio.create_task(recuperacao.vigiar("laco", laco))
        for i in range(40):
            fut = await passos.get()
            await REAL_SLEEP(0)
            await recuperacao.conferir(1e6 + i * 60)
            fut.set_result(None)
        s = recuperacao._servicos["laco"]
        assert s["estado"] == "ok" and not s["motivo"]
        await fim(t)

        import sys

        async def git():
            p = await asyncio.create_subprocess_exec(sys.executable, "-c", "import time; time.sleep(20)")
            try:
                await asyncio.gather(p.wait())
            finally:
                p.kill()

        t = asyncio.create_task(recuperacao.vigiar("git", git))
        await ate(lambda: "git" in recuperacao._servicos and "wait" in recuperacao.onde_espera(recuperacao._servicos["git"]["coro"], recuperacao._servicos["git"]["tarefa"])[1])
        await passa(30, 5e6)
        assert "a tarefa “git”" in recuperacao.estado()["ok"] and recuperacao._servicos["git"]["quedas"] == 0  # esperar um programa vale como esperar um sinal: até 1 h
        await fim(t)

    asyncio.run(roda())
    assert avisos == []


def test_religar_espera_a_thread_da_antiga_acabar(avisos, monkeypatch):
    monkeypatch.setattr(recuperacao, "THREAD_S", 0.005)
    solta, juntas, vezes = threading.Event(), {"agora": 0, "max": 0}, []

    def trabalha():
        juntas["agora"] += 1
        juntas["max"] = max(juntas["max"], juntas["agora"])
        solta.wait(10)
        juntas["agora"] -= 1

    async def roda():
        consumo.instalar(asyncio.get_running_loop())

        async def curta():
            vezes.append(1)
            await asyncio.to_thread(trabalha)
            await asyncio.sleep(86400)

        t = asyncio.create_task(recuperacao.vigiar("curta", curta))
        await ate(lambda: juntas["agora"])
        s = recuperacao._servicos["curta"]
        s.update(pesado=1.0, segundos=-1e6)
        assert recuperacao._pesou(s, "curta", 1e4, 30)  # o trabalho é novo, dá para cortar
        recuperacao._religar(s, "peso", "x")
        await REAL_SLEEP(0.1)
        assert vezes == [1] and juntas["agora"] == 1
        monkeypatch.setattr(recuperacao, "TRAVOU_S", 0)
        await ate(lambda: avisos)
        assert recuperacao.estado()["parada"] == ["a tarefa “curta”"]
        solta.set()
        await ate(lambda: len(vezes) == 2)
        assert juntas["max"] == 1
        await fim(t)

    asyncio.run(roda())


def test_pc_suspenso_nao_e_travamento(avisos):
    vezes = []

    async def roda():
        async def laco():
            vezes.append(1)
            await asyncio.get_running_loop().create_future()

        t = asyncio.create_task(recuperacao.vigiar("laco", laco))
        await REAL_SLEEP(0.01)
        em = await passa(5)
        await recuperacao.conferir(em + 8 * 3600)
        await recuperacao.conferir(em + 8 * 3600 + 30)
        await fim(t)

    asyncio.run(roda())
    assert vezes == [1]


@pytest.mark.parametrize("nome,descansa", [("caixa_de_entrada", True), ("vigia_camera", False)])
def test_a_que_pesa_religa_e_se_insistir_descansa_menos_a_essencial(avisos, monkeypatch, nome, descansa):
    dormiu, vezes, gasto = rapido(monkeypatch), [], {"s": 0.0}

    def segundos(_):
        gasto["s"] += 40  # 40 s de processador por minuto: 67% de um núcleo
        return gasto["s"]

    monkeypatch.setattr(consumo, "segundos_do_servico", segundos)

    async def roda():
        async def laco():
            vezes.append(1)
            await asyncio.Event().wait()

        t = asyncio.create_task(recuperacao.vigiar(nome, laco))
        await REAL_SLEEP(0.01)
        em = await passa(7)
        await ate(lambda: len(vezes) == 2)
        await passa(7, em + 60)
        await REAL_SLEEP(0.05)
        await fim(t)

    asyncio.run(roda())
    assert (recuperacao.DESCANSO_S in dormiu) is descansa
    assert len(vezes) == (3 if descansa else 2) and len(avisos) == 1


def test_cancelada_sem_ninguem_pedir_e_queda(avisos, monkeypatch):
    rapido(monkeypatch)
    vezes = []

    async def roda():
        async def laco():
            vezes.append(1)
            if len(vezes) == 1:
                raise asyncio.CancelledError
            await asyncio.Event().wait()

        t = asyncio.create_task(recuperacao.vigiar("laco", laco))
        await ate(lambda: avisos)
        await fim(t)

    asyncio.run(roda())
    assert vezes == [1, 1] and "a religuei" in avisos[0][1]


def test_a_que_nunca_fica_de_pe_nao_ouve_que_eu_religuei(avisos, monkeypatch):
    rapido(monkeypatch)
    vezes = []

    async def roda():
        async def laco():
            vezes.append(1)
            raise RuntimeError("sempre")

        t = asyncio.create_task(recuperacao.vigiar("laco", laco))
        await ate(lambda: len(vezes) > 12)
        await fim(t)

    asyncio.run(roda())
    assert len(avisos) == 1 and "ainda não voltou" in avisos[0][1]


def test_ao_desligar_espera_a_tarefa_fechar_o_que_abriu():
    fechou = []

    async def roda():
        async def laco():
            try:
                await asyncio.Event().wait()
            finally:
                await REAL_SLEEP(0.02)
                fechou.append(1)

        t = asyncio.create_task(recuperacao.vigiar("laco", laco))
        await REAL_SLEEP(0.01)
        await fim(t)

    asyncio.run(roda())
    assert fechou == [1]


def test_um_aviso_por_parte_por_dia_mesmo_reiniciando(avisos):
    async def roda():
        await recuperacao._avisar("backup", "um")
        recuperacao.reset_for_tests()  # o JARVIS reiniciou
        await recuperacao._avisar("backup", "outro motivo")
        await recuperacao._avisar("noticias", "outra parte")

    asyncio.run(roda())
    assert [a[1] for a in avisos] == ["um", "outra parte"]


def gasta(s):
    fim_em = time.thread_time() + s
    while time.thread_time() < fim_em:
        pass


def test_peso_no_laco_fora_de_thread_tambem_conta():
    async def roda():
        async def pesada():
            for _ in range(4):
                gasta(0.03)
                await REAL_SLEEP(0)

        antes, fundo = consumo.segundos_do_servico("pesada"), consumo._segundos.get("fundo", 0)
        await recuperacao.vigiar("pesada", pesada)
        assert consumo._segundos["fundo"] - fundo >= 0.09
        return consumo.segundos_do_servico("pesada") - antes

    assert asyncio.run(roda()) >= 0.09


def test_o_trabalho_que_ainda_nao_acabou_ja_conta_e_nao_e_cortado(avisos):
    solta = threading.Event()

    def trabalha():
        gasta(0.08)
        solta.wait(10)

    async def roda():
        consumo.instalar(asyncio.get_running_loop())

        async def varre():
            await asyncio.to_thread(trabalha)

        antes = consumo.segundos_do_servico("varre")
        t = asyncio.create_task(recuperacao.vigiar("varre", varre))
        await ate(lambda: consumo.segundos_do_servico("varre") - antes >= 0.05)
        s = recuperacao._servicos["varre"]
        s.update(pesado=1.0, segundos=-1e6)
        consumo._em_curso["varre"] = {k: (n, c, d - 600) for k, (n, c, d) in consumo._em_curso["varre"].items()}
        assert not recuperacao._pesou(s, "varre", 1e4, 30)  # cortar não para a thread e abriria outra por cima
        solta.set()
        await t
        assert consumo.trabalho("varre") is None

    asyncio.run(roda())


def test_o_gasto_e_contado_por_tarefa():
    def trabalha():
        fim_em = time.thread_time() + 0.05
        while time.thread_time() < fim_em:
            pass

    async def roda():
        consumo.instalar(asyncio.get_running_loop())

        async def laco_que_gasta():
            await asyncio.to_thread(trabalha)

        antes = consumo.segundos_do_servico("laco_que_gasta")
        await recuperacao.vigiar("laco_que_gasta", laco_que_gasta)
        return consumo.segundos_do_servico("laco_que_gasta") - antes

    assert asyncio.run(roda()) >= 0.03


def test_duas_tarefas_com_o_mesmo_nome_nao_se_misturam():
    async def roda():
        async def alerts_loop():
            await asyncio.Event().wait()

        ts = [asyncio.create_task(recuperacao.vigiar("alerts_loop", alerts_loop)) for _ in range(2)]
        await REAL_SLEEP(0.01)
        assert set(recuperacao._servicos) == {"alerts_loop", "alerts_loop#2"}
        await fim(*ts)

    asyncio.run(roda())


# ------------------------------------------------------------------ o ouvido
@pytest.fixture
def ouvido(monkeypatch, avisos):
    from modules import palavra_jarvis

    d = {"vivo": True, "pesado": False, "abriu": 0, "ocupado": False, "espera": True, "pausado": False, "abre": True, "noticia": 0.0}

    async def estado():
        return {"paused": d["pausado"]}

    monkeypatch.setattr(palavra_jarvis, "state", estado)
    monkeypatch.setattr(microfone, "situacao", lambda **k: {"ouvido": d["vivo"], "pesado": d["pesado"], "espera_ligada": d["espera"]})
    monkeypatch.setattr(microfone, "ultima_noticia", lambda: d["noticia"])
    monkeypatch.setattr(recuperacao, "_pode_ligar_ouvido", lambda: True)
    monkeypatch.setattr(recuperacao, "_subindo_ou_desligando", lambda: d["ocupado"])
    monkeypatch.setattr(recuperacao, "_trocar_ouvido", lambda: d.update(abriu=d["abriu"] + 1) or d["abre"])
    return d


def confere(*tempos):
    async def roda():
        for t in tempos:
            await recuperacao.conferir_ouvido(t)

    asyncio.run(roda())


def test_ouvido_que_parou_e_religado_e_so_avisa_quando_volta(ouvido, avisos):
    confere(1000)
    ouvido["vivo"] = False
    confere(1030, 1060)
    assert ouvido["abriu"] == 0  # pode ser só um atraso
    confere(1080)
    assert ouvido["abriu"] == 1 and avisos == []
    ouvido.update(vivo=True, noticia=1070)  # a última notícia ainda é do antigo
    confere(1090)
    assert avisos == []
    ouvido["noticia"] = 1095
    confere(1100, 1130)
    assert len(avisos) == 1 and "o religuei" in avisos[0][1]


@pytest.mark.parametrize("como", [{"espera": False}, {"pausado": True}])
@pytest.mark.parametrize("problema", [{"vivo": False}, {"pesado": True}])
def test_desligado_ou_pausado_no_jogo_nao_volta_sozinho(ouvido, avisos, como, problema):
    confere(1000)
    ouvido.update(como, **problema)
    confere(*range(1030, 3000, 30))
    assert ouvido["abriu"] == 0 and avisos == []
    ouvido.update(espera=True, pausado=False)
    confere(3000, 3030)
    assert ouvido["abriu"] == 0  # a contagem recomeça quando a espera volta
    confere(*range(3060, 3400, 30))
    assert ouvido["abriu"] >= 1


def test_ouvido_que_nao_para_de_cair_desiste_e_deixa_o_microfone_avisar(ouvido, avisos):
    confere(1000)
    ouvido.update(vivo=False, abre=False)
    confere(*range(1030, 1900, 30))
    assert ouvido["abriu"] == recuperacao.OUVIDO_POR_HORA and not recuperacao.cuidando_do_ouvido() and avisos == []
    ouvido["vivo"] = True
    confere(1930)
    assert recuperacao.cuidando_do_ouvido()


def test_nao_mexe_no_ouvido_enquanto_o_jarvis_liga_ou_o_pc_desliga(ouvido):
    confere(1000)
    ouvido.update(vivo=False, ocupado=True)
    confere(*range(1030, 1200, 30))
    assert ouvido["abriu"] == 0


def test_ouvido_pesado_religa_uma_vez(ouvido, avisos):
    ouvido["pesado"] = True
    confere(*range(1000, 2200, 30))
    assert ouvido["abriu"] == 1 and len(avisos) == 1 and "desligue a espera" in avisos[0][1]


class Processo:
    def __init__(self, teimoso=False):
        self.vivo, self.teimoso = True, teimoso

    def kill(self):
        self.vivo = self.teimoso


@pytest.fixture
def troca(monkeypatch):
    import psutil

    from modules import palavra_jarvis

    d = {"vivos": [], "abriu": 0, "modo": "palavra", "pausa": []}
    monkeypatch.setattr(recuperacao, "_ouvidos_vivos", lambda: d["vivos"])
    monkeypatch.setattr(recuperacao, "_abrir_ouvido", lambda: d.update(abriu=d["abriu"] + 1))
    monkeypatch.setattr(palavra_jarvis, "mode", lambda *a: d["modo"])
    monkeypatch.setattr(palavra_jarvis, "pause_check", lambda data: (d["pausa"].pop(0) if d["pausa"] else None, False))
    monkeypatch.setattr(psutil, "wait_procs", lambda ps, timeout: ([p for p in ps if not p.vivo], [p for p in ps if p.vivo]))
    return d


def test_troca_encerra_todos_os_ouvidos_e_abre_um(troca):
    troca["vivos"] = [Processo(), Processo()]  # o ouvido.pid só conhece um deles
    assert recuperacao._trocar_ouvido() and troca["abriu"] == 1 and not any(p.vivo for p in troca["vivos"])


def test_na_duvida_nao_abre_um_segundo_ouvido(troca):
    troca["vivos"] = [Processo(teimoso=True)]
    assert not recuperacao._trocar_ouvido()
    troca["vivos"] = None  # não deu para ver a lista
    assert not recuperacao._trocar_ouvido()
    troca.update(vivos=[], modo="botao")  # desligou a espera no meio
    assert not recuperacao._trocar_ouvido() and troca["abriu"] == 0


def test_jogo_que_abre_durante_a_troca_nao_ganha_um_ouvido(troca):
    velho = Processo()
    troca.update(vivos=[velho], pausa=["jogo"])
    assert recuperacao._trocar_ouvido() is None and velho.vivo  # já estava pausado: nem encerra
    troca["pausa"] = [None, "jogo"]
    assert recuperacao._trocar_ouvido() is None and troca["abriu"] == 0
    assert recuperacao._trocar_ouvido() and troca["abriu"] == 1  # a pausa acabou


def test_troca_que_a_pausa_interrompeu_nao_gasta_tentativa(ouvido):
    confere(1000)
    ouvido.update(vivo=False, abre=None)
    confere(*range(1030, 1900, 30))
    assert recuperacao._ouvido["religadas"] == [] and recuperacao.cuidando_do_ouvido()


def test_pausa_longa_com_o_ouvido_parado_nao_cala_o_aviso_para_sempre(ouvido, monkeypatch):
    relogio = {"t": 1000.0}
    monkeypatch.setattr(recuperacao.time, "monotonic", lambda: relogio["t"])
    confere(1000)
    ouvido.update(vivo=False, pausado=True)
    confere(1030)
    relogio["t"] = 1030 + recuperacao.PAUSA_CALA_S - 1
    assert recuperacao.cuidando_do_ouvido()
    relogio["t"] += 1
    assert not recuperacao.cuidando_do_ouvido() and ouvido["abriu"] == 0
    ouvido["pausado"] = False
    confere(relogio["t"])
    assert recuperacao.cuidando_do_ouvido()  # acabou a pausa: a vez é da religada


def test_o_windows_negou_abrir_nao_conta_como_religado(troca, monkeypatch):
    def nega():
        raise OSError("negado")

    monkeypatch.setattr(recuperacao, "_abrir_ouvido", nega)
    assert recuperacao._trocar_ouvido() is False


# ------------------------------------------------------------------ "reinicia o JARVIS"
@pytest.mark.parametrize("frase", ["reinicia o jarvis", "jarvis reinicia os seus sistemas", "se reinicia", "religa o jarvis"])
def test_frases_que_reiniciam(real_skills, frase):
    assert registry.match(frase, frase)[0].name == "reiniciar_jarvis"


@pytest.mark.parametrize("frase", ["reinicia o pc", "reinicia o computador", "reinicia o timer", "reinicia a musica"])
def test_frases_que_nao_sao_comigo(real_skills, frase):
    achou = registry.match(frase, frase)
    assert achou is None or achou[0].name != "reiniciar_jarvis"


def test_reiniciar_pergunta_antes_e_so_reinicia_com_o_sim(real_skills, monkeypatch):
    from core import confirm
    from core.skills import SkillContext, executor
    from modules import self_update
    from skills import recuperacao as sk

    fez = []
    monkeypatch.setattr(self_update, "restart", lambda: fez.append(1) or True)
    monkeypatch.setattr(sk, "DEPOIS_DA_FALA_S", 0)

    async def roda():
        ctx = SkillContext(message="reinicia o jarvis", norm="reinicia o jarvis")
        r = await executor.execute("reiniciar_jarvis", {}, ctx)
        assert "Reinicio o JARVIS agora" in r.speech and fez == [] and confirm.pending()
        r = await registry.get("reiniciar_jarvis").handler(ctx)
        await ate(lambda: fez)
        return r

    assert "Volto em cerca de um minuto" in asyncio.run(roda()).speech and fez == [1]
