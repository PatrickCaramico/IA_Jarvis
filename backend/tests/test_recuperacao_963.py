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
        await ate(lambda: len(vezes) == 4)
        assert outra == [1] and recuperacao.estado()["ok"] == ["as notícias", "a tarefa “firme”"]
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
        await ate(lambda: len(vezes) == 2)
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


def test_dormir_ou_esperar_um_sinal_por_horas_nao_e_travar(avisos):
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
            await asyncio.wait_for(asyncio.get_running_loop().create_future(), 86400)

        ts = [asyncio.create_task(recuperacao.vigiar(f.__name__, f)) for f in (dorme, sinal, prazo)]
        await REAL_SLEEP(0.01)
        await passa(120)
        await fim(*ts)

    asyncio.run(roda())
    assert sorted(vezes) == ["d", "p", "s"] and avisos == []


def test_trabalho_preso_fica_parado_oferece_reiniciar_e_volta_se_soltar(avisos):
    solta, vezes = threading.Event(), []

    async def roda():
        async def guardiao_dados():
            vezes.append(1)
            await asyncio.to_thread(solta.wait, 20)
            await asyncio.sleep(86400)

        t = asyncio.create_task(recuperacao.vigiar("guardiao_dados", guardiao_dados))
        await REAL_SLEEP(0.01)
        fim_em = await passa(25)
        assert recuperacao.estado()["parada"] == ["o backup automático"]
        r = await autodiagnostico.ver_tarefas(False)
        assert r["status"] == autodiagnostico.FORA and "reinicia o JARVIS" in r["acao"]
        solta.set()
        await ate(lambda: "sleep" in recuperacao.onde_espera(recuperacao._servicos["guardiao_dados"]["tarefa"])[1])
        await recuperacao.conferir(fim_em + 60)
        assert recuperacao.estado()["ok"] == ["o backup automático"]
        await fim(t)

    asyncio.run(roda())
    assert vezes == [1]  # não abriu outra por cima da presa
    assert len(avisos) == 1 and avisos[0][0] == "falha" and avisos[0][2][1]["name"] == "reiniciar_jarvis"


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
        await REAL_SLEEP(0.01)
        await fim(t)

    asyncio.run(roda())
    assert (recuperacao.DESCANSO_S in dormiu) is descansa
    assert len(vezes) == (3 if descansa else 2) and len(avisos) == (2 if descansa else 1)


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
    d = {"vivo": True, "pesado": False, "abriu": 0, "ocupado": False}
    monkeypatch.setattr(microfone, "situacao", lambda **k: {"ouvido": d["vivo"], "pesado": d["pesado"]})
    monkeypatch.setattr(recuperacao, "_pode_ligar_ouvido", lambda: True)
    monkeypatch.setattr(recuperacao, "_subindo_ou_desligando", lambda: d["ocupado"])
    monkeypatch.setattr(recuperacao, "_trocar_ouvido", lambda: d.update(abriu=d["abriu"] + 1))
    return d


def confere(*tempos):
    async def roda():
        for t in tempos:
            await recuperacao.conferir_ouvido(t)

    asyncio.run(roda())


def test_ouvido_que_parou_e_religado_e_avisa_uma_vez(ouvido, avisos):
    confere(1000)
    ouvido["vivo"] = False
    confere(1030, 1060)
    assert ouvido["abriu"] == 0  # pode ser só um atraso
    confere(1080)
    assert ouvido["abriu"] == 1 and len(avisos) == 1 and "o religuei" in avisos[0][1]


def test_ouvido_que_nao_para_de_cair_desiste_e_deixa_o_microfone_avisar(ouvido):
    confere(1000)
    ouvido["vivo"] = False
    confere(*range(1030, 1900, 30))
    assert ouvido["abriu"] == recuperacao.OUVIDO_POR_HORA and not recuperacao.cuidando_do_ouvido()
    ouvido["vivo"] = True
    confere(1930)
    assert recuperacao.cuidando_do_ouvido()


def test_nao_mexe_no_ouvido_enquanto_o_jarvis_liga_ou_o_pc_desliga(ouvido):
    confere(1000)
    ouvido.update(vivo=False, ocupado=True)
    confere(*range(1030, 1200, 30))
    assert ouvido["abriu"] == 0


def test_ouvido_pesado_religa_uma_vez_e_depois_so_avisa(ouvido, avisos):
    ouvido["pesado"] = True
    confere(*range(1000, 2200, 30))
    assert ouvido["abriu"] == 1 and "desligue a espera" in avisos[-1][1] and len(avisos) == 2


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
