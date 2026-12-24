"""V9.6.3: ajustes da revisão da central de atenção (retidos por regra, perguntas, falas, entrega, presença, prazo)."""
import asyncio
import time
from datetime import datetime

import pytest

from core import confirm, runtime, session, speech, watchers
from core.skills import router
from modules import atencao, focus, notifications, perfil_vivo, prefs, triggers
from skills import central_de_atencao as central, context_autopilot, estudio, memoria_proativa, system_guard

CONTA = "Senhor, a conta de luz vence amanhã."


class Saida:
    def __init__(self):
        self.tela, self.voz, self.celular, self.telas, self.voz_ok = [], [], [], 1, True


@pytest.fixture(autouse=True)
def saida(real_skills, monkeypatch):
    s = Saida()

    async def bc(msg):
        if s.telas is None:
            raise RuntimeError("tela caiu")
        if msg["type"] != "doing":
            s.tela.append(msg)
        return s.telas

    async def say(text, forcar=False):
        if (prefs.is_silent_mode() and not forcar) or not s.voz_ok:
            return False
        s.voz.append(text)
        return True

    monkeypatch.setattr(runtime.manager, "broadcast", bc)
    monkeypatch.setattr(speech, "say_quietly", say)
    monkeypatch.setattr(runtime, "notify", lambda *a, **k: s.celular.append(a))
    monkeypatch.setattr(session, "busy", False)
    monkeypatch.setattr(session, "pending_action", None)
    yield s
    focus.session.active, focus.session.phase = False, "idle"


def rodar(coro):
    async def go():
        r = await coro
        # V9.6.3: espera a voz e o que ela dispara terminarem (30 ms fixos falhavam com o PC ou o CI carregado)
        for _ in range(3):
            resto = asyncio.all_tasks() - {asyncio.current_task()}
            if not resto or (await asyncio.wait(resto, timeout=1))[1]:
                break
        return r
    return asyncio.run(go())


def avisar(cat, texto):
    return rodar(watchers.deliver_alert(cat, texto))


def say(frase):
    r = asyncio.run(router.try_fast_path(frase))
    return r.speech if r else None


def em_foco():
    focus.session.active, focus.session.phase = True, "work"


def textos():
    return [r["texto"] for r in atencao.retidos()]


# ------------------------------------------------------------------ 7. só o que o contexto segurou
def test_so_no_resumo_nao_sai_no_fim_do_foco():
    atencao.definir_regra("conta", "resumo")
    em_foco()
    avisar("conta", CONTA)
    avisar("entrega", "Chegou o fone.")
    assert focus.session.status()["guardados"] == 1
    fala = focus.stop_focus()
    assert "Chegou o fone" in fala and "luz" not in fala and textos() == [CONTA]
    assert say("o que você segurou para mim?") == f"Segurei 1 aviso: {CONTA}"  # a pergunta do senhor pega tudo


def test_so_no_resumo_nao_sai_no_fim_da_gravacao(monkeypatch):
    atencao.definir_regra("conta", "resumo")
    data = estudio._load()  # noqa: SLF001
    estudio._save({**data, "ativo": True, "desde": time.time()})  # noqa: SLF001
    avisar("conta", CONTA)
    avisar("entrega", "Chegou o fone.")
    assert "Chegou o fone" in say("terminei de gravar") and textos() == [CONTA]


def test_servico_so_leva_os_da_regra_as_19h(monkeypatch, saida):
    atencao.definir_regra("conta", "resumo")
    avisar("conta", CONTA)
    atencao.reter("entrega", "Chegou o fone.", "foco")
    de_dia, noite = datetime.now().replace(hour=10), datetime.now().replace(hour=19)
    assert [r["texto"] for r in atencao.prontos(de_dia)] == ["Chegou o fone."] and len(atencao.prontos(noite)) == 2


# ------------------------------------------------------------------ 8. o "sim" só vale para pergunta falada
def _sugestao(monkeypatch):
    monkeypatch.setattr(perfil_vivo, "proactive_enabled", lambda: True)
    monkeypatch.setattr(memoria_proativa, "quiet_reason", lambda now=None: "")
    monkeypatch.setattr(memoria_proativa, "pick", lambda now=None: {
        "kind": "pendencia", "key": "k1", "pending_id": "", "speech": "Quer um lembrete do dentista?", "args": {"acao": "dentista"}})


def _rebaixar(monkeypatch):
    monkeypatch.setattr(atencao, "sugestao_rebaixar", lambda: "entrega")


async def _cpu():
    await system_guard._alert("cpu", 97.0, 50.0)  # noqa: SLF001


def _vigia(monkeypatch):
    monkeypatch.setattr(system_guard, "processes", lambda: [{"name": "jogo.exe", "cpu": 90.0, "ram": 10.0, "protected": False}])
    monkeypatch.setattr(system_guard, "alert_text", lambda *a: ("Senhor, o processador está no limite.", "jogo.exe"))


PERGUNTAS = [(_sugestao, lambda: memoria_proativa.check_once()), (_rebaixar, lambda: central.rodada()), (_vigia, _cpu)]


@pytest.mark.parametrize("preparar,rodada", PERGUNTAS)
def test_modo_silencioso_nao_deixa_confirmacao_pendente(monkeypatch, saida, preparar, rodada):
    preparar(monkeypatch)
    monkeypatch.setattr(prefs, "is_silent_mode", lambda: True)
    rodar(rodada())
    assert confirm.pending() is None and not any("?" in m["text"] for m in saida.tela)


@pytest.mark.parametrize("preparar,rodada", PERGUNTAS)
def test_voz_que_falha_cancela_a_oferta(monkeypatch, saida, preparar, rodada):
    preparar(monkeypatch)
    saida.voz_ok = False
    rodar(rodada())
    assert confirm.pending() is None and atencao.ultimo()["acao"] == "tela"


@pytest.mark.parametrize("preparar,rodada", PERGUNTAS)
def test_pergunta_falada_espera_o_sim(monkeypatch, saida, preparar, rodada):
    preparar(monkeypatch)
    rodar(rodada())
    assert confirm.pending() and saida.voz[-1].endswith(("?", "Diga sim.", "Diga sim para fechar.")) and saida.tela[-1]["text"] == saida.voz[-1]


def test_repetido_nao_oferece_de_novo():
    alvo = {"name": "x", "args": {}}
    rodar(watchers.deliver_alert("sugestao", "Quer?", pergunta=("skill", alvo)))
    session.pending_action = None
    assert rodar(watchers.deliver_alert("sugestao", "Quer?", pergunta=("skill", alvo))) == "repetido" and confirm.pending() is None


def test_reuniao_no_silencioso_avisa_sem_perguntar(monkeypatch, saida):
    monkeypatch.setattr(prefs, "is_silent_mode", lambda: True)
    rodar(context_autopilot._deliver("Senhor, a reunião começa em 5 minutos.", "Reunião", "... Quer que eu ative?", ("skill", {})))  # noqa: SLF001
    assert saida.tela[-1]["text"] == "Senhor, a reunião começa em 5 minutos." and confirm.pending() is None


# ------------------------------------------------------------------ 9. a regra faz o que a fala diz
@pytest.mark.parametrize("ctx,emergencia,acao", [
    ("livre", False, "falar"), ("foco", False, "falar"), ("silencio", False, "falar"), ("estudio", False, "falar"), ("jogo", False, "falar"),
    ("fora", False, "tela"), ("noite", False, "tela"), ("noite", True, "falar")])
def test_sempre_em_cada_contexto(ctx, emergencia, acao):
    assert atencao.decidir("conta", ctx, "sempre", ctx == "noite", emergencia)[0] == acao


@pytest.mark.parametrize("ctx", list(atencao.CONTEXTOS))
@pytest.mark.parametrize("cat", [c for c, x in atencao.CATEGORIAS.items() if x.urgencia == "critica"])
def test_critico_nunca_fica_so_no_resumo(cat, ctx):
    if ctx == "partida" and cat in atencao.HORA_MARCADA:  # decisão do usuário (22/12): sem voz, mas na hora no celular
        acao = atencao.decidir(cat, ctx, "")[0]
        assert atencao.so_no_celular(cat, {"acao": acao, "ctx": ctx, "regra": ""})
        return
    if ctx == "gamer":  # V9.6.3: no Modo Gamer sai pelo Windows o que o senhor escolheu; o resto é o resumo da saída
        from modules import modo_gamer

        avisar = modo_gamer.DEFAULT["avisar"]
        assert {"timer", "lembrete", "remedio", "compromisso", "vigia"} <= set(avisar)
        assert atencao.decidir(cat, ctx, "resumo", windows=avisar)[0] == ("windows" if cat in avisar else "resumo")
        return
    assert atencao.decidir(cat, ctx, "resumo")[0] in {"falar", "tela"}
    with pytest.raises(ValueError):
        atencao.definir_regra(cat, "resumo")


def test_a_confirmacao_diz_as_excecoes():
    fala = say("avisos de contas são urgentes")
    assert "À noite" not in fala and "Só à noite, no modo silencioso e fora de casa, mostro sem voz." in fala
    assert "Só o que for crítico ou da sua regra de sempre interromper (contas) interrompe" in say("silêncio por 1 hora, só emergência")
    assert "ou da sua regra de sempre interromper (contas) fala" in say("pode me acordar em emergência")
    assert "Só no modo silencioso e fora de casa, mostro sem voz." in say("avisos de contas são urgentes")
    assert "não esperam o resumo" in say("avisos de remédios só no resumo") and "remedio" not in atencao.regras()


def test_so_no_resumo_fora_de_casa_nao_toca_o_celular(saida):
    atencao.definir_regra("conta", "resumo")
    atencao.definir_regra("financas", "resumo")
    atencao.marcar_fora(True)
    avisar("conta", CONTA)
    rodar(speech.announce("O orçamento passou.", "financas"))
    assert saida.celular == [] and len(textos()) == 2
    avisar("entrega", "Chegou o fone.")
    assert len(saida.celular) == 1


# ------------------------------------------------------------------ 10. só sai da fila depois de entregue
@pytest.mark.parametrize("telas", [None, 0])
def test_entrega_que_falha_mantem_os_avisos(saida, telas):
    for i in range(4):
        atencao.reter("entrega", f"Entrega {i}.", "foco")
    saida.telas = telas
    assert rodar(central.entregar_resumo()) is False and len(textos()) == 4 and atencao.entregues_recentes() == []
    saida.telas = 1
    assert rodar(central.entregar_resumo()) is True and textos() == [] and len(atencao.entregues_recentes()) == 4


def test_sem_tela_a_voz_entrega_quando_cabe_tudo(saida):
    atencao.reter("conta", CONTA, "foco")
    saida.telas = 0
    assert rodar(central.entregar_resumo()) is True and CONTA in saida.voz[-1] and textos() == []


def test_fim_do_foco_com_a_tela_fora_do_ar_nao_perde(monkeypatch, saida):
    em_foco()
    avisar("conta", CONTA)
    focus.session.active = False
    saida.telas = None
    monkeypatch.setattr(focus, "_ws_broadcaster", runtime.manager.broadcast)
    itens = focus._pegar_guardados()  # noqa: SLF001
    assert len(itens) == 1 and rodar(focus._liberar(itens)) is False and textos() == [CONTA]  # noqa: SLF001


def test_duas_entregas_ao_mesmo_tempo_nao_repetem():
    atencao.reter("conta", CONTA, "foco")
    assert len(atencao.reservar()) == 1 and atencao.reservar() == [] and textos() == [CONTA]


def test_aviso_que_volta_durante_a_entrega_continua_na_fila():
    atencao.reter("conta", CONTA, "foco")
    itens = atencao.reservar()
    atencao.reter("conta", CONTA, "foco")
    atencao.concluir(itens)
    assert textos() == [CONTA]


@pytest.mark.parametrize("muda,acao", [(em_foco, "resumo"), (lambda: atencao.silenciar(600), "resumo"), (None, "tela")])
def test_fala_agrupada_que_perdeu_a_vez_e_registrada_como_foi(monkeypatch, saida, muda, acao):
    prefs.update(aviso_falado_minutos=0)  # aqui se testa outra regra; o limite por hora tem os testes dele
    monkeypatch.setattr(watchers, "AGRUPA_VOZ_S", 0.2)

    async def go():
        await watchers.deliver_alert("entrega", "Entrega 1.")
        await watchers.deliver_alert("entrega", "Entrega 2.")
        muda() if muda else monkeypatch.setattr(triggers, "is_quiet", lambda now: True)
        await asyncio.wait_for(watchers._voz["tarefa"], 10)  # espera a fala agrupada, e não um tempo fixo (o CI é mais lento)
    asyncio.run(go())
    r = atencao._fila()["registro"][-1]  # noqa: SLF001
    assert saida.voz == ["Entrega 1."] and r["texto"] == "Entrega 2." and r["acao"] == acao
    assert textos() == (["Entrega 2."] if acao == "resumo" else [])


def test_broadcast_conta_quem_recebeu():
    class Tela:
        def __init__(self, ok):
            self.ok = ok

        async def send_json(self, _e):
            if not self.ok:
                raise RuntimeError("caiu")

    m = type(runtime.manager)()
    assert asyncio.run(m.broadcast({"type": "x"})) == 0
    m.connections.update({Tela(True), Tela(False)})
    assert asyncio.run(m.broadcast({"type": "x"})) == 1


# ------------------------------------------------------------------ 11. presença na hora do aviso
@pytest.mark.parametrize("presente,esperado", [(False, None), (True, False)])
def test_ausencia_na_hora_do_aviso_nao_vira_ignorado(monkeypatch, presente, esperado):
    monkeypatch.setattr(atencao, "_presente", lambda: presente)
    avisar("entrega", "Entrega.")
    monkeypatch.setattr(atencao, "_presente", lambda: True)  # voltou
    data = atencao._fila()  # noqa: SLF001
    data["registro"][-1]["ts"] -= 900
    atencao._save_fila(data)  # noqa: SLF001
    atencao.observar_reacoes(0)
    assert atencao._fila()["registro"][-1]["reagiu"] is esperado  # noqa: SLF001


# ------------------------------------------------------------------ 12. repetição renova; corte é avisado
def test_repetido_perto_do_vencimento_sai_como_atual():
    atencao.reter("compromisso", "Reunião no Meet.", "foco")
    data = atencao._fila()  # noqa: SLF001
    data["retidos"][0].update(ts=time.time() - 3500, vence=time.time() + 1)
    atencao._save_fila(data)  # noqa: SLF001
    atencao.reter("compromisso", "Reunião no Meet.", "foco")
    r = atencao.retidos()[0]
    assert r["vezes"] == 2 and r["vence"] > time.time() + 3000 and time.time() - r["ts"] < 5
    assert "Reunião" in atencao.frase([r]) and "(2 vezes)" in str(atencao.cartao([r]))


def test_fila_cheia_avisa_quantos_sairam(monkeypatch):
    monkeypatch.setattr(atencao, "MAX_RETIDOS", 3)
    for i in range(5):
        atencao.reter("entrega", f"Entrega {i}.", "foco")
    assert textos() == ["Entrega 2.", "Entrega 3.", "Entrega 4."]
    assert "2 avisos mais antigos saíram" in say("o que você segurou para mim?")
    atencao.reter("entrega", "Outra.", "foco")
    assert "encheu" not in say("o que você segurou para mim?")  # contado uma vez só


# ------------------------------------------------------------------ 13. notificações do Windows
def _notificacao(monkeypatch):
    async def poll():
        return [{"app": "WhatsApp", "text": "segredo da Bia"}]

    voltas = []
    dormir = asyncio.sleep

    async def sleep(s):
        if s >= 20:
            voltas.append(s)
            if len(voltas) > 1:
                await dormir(0.03)
                raise asyncio.CancelledError
        await dormir(0)

    monkeypatch.setattr(prefs, "get_all", lambda: {"notifications_enabled": True})
    monkeypatch.setattr(notifications, "poll", poll)
    monkeypatch.setattr(notifications, "items", lambda: [])
    monkeypatch.setattr(notifications, "spoken_summary", lambda new, ler: "Uma notificação do WhatsApp: segredo da Bia.")
    monkeypatch.setattr(watchers.asyncio, "sleep", sleep)
    asyncio.run(watchers.notifications_watcher_loop())
    monkeypatch.setattr(watchers.asyncio, "sleep", dormir)


def test_o_porque_e_a_regra_acham_a_notificacao(monkeypatch, saida):
    avisar("conta", CONTA)
    _notificacao(monkeypatch)
    assert saida.voz[-1].startswith("Uma notificação") and "notificações do Windows" in say("por que você me avisou isso agora?")
    assert "segredo" not in atencao._FILA_PATH.read_text(encoding="utf-8")  # noqa: SLF001
    say("esse tipo de aviso só no resumo")
    assert atencao.regras() == {"notificacao": "resumo"}
    _notificacao(monkeypatch)
    assert len([v for v in saida.voz if "WhatsApp" in v]) == 1 and textos() == [watchers.NOTIFICACAO_TEXT]
