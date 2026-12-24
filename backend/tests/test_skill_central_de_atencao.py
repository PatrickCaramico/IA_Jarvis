"""V9.6.3: camada de confiança, recurso 3 — central de atenção (contextos, agrupamento, resumo, regra manual)."""
import asyncio
import time
from datetime import datetime

import pytest

from core import confirm, runtime, session, speech, watchers
from core.skills import registry, router
from modules import access, atencao, focus, memory, partida, prefs, triggers
from skills import central_de_atencao as central

CONTA = "Senhor, a conta de luz vence amanhã."
REMEDIO = "Senhor, hora do remédio: losartana."


@pytest.fixture(autouse=True)
def saida(real_skills, monkeypatch):
    tela, voz, celular = [], [], []

    async def bc(msg):
        if msg["type"] != "doing":  # "fazendo ...", de cada comando de voz
            tela.append(msg)

    async def say(text, forcar=False):
        if prefs.is_silent_mode() and not forcar:
            return False
        voz.append(("forçada: " if forcar else "") + text)
        return True

    monkeypatch.setattr(runtime.manager, "broadcast", bc)
    monkeypatch.setattr(speech, "say_quietly", say)
    monkeypatch.setattr(runtime, "notify", lambda *a, **k: celular.append(a))
    monkeypatch.setattr(session, "busy", False)
    yield tela, voz, celular
    focus.session.active, focus.session.phase = False, "idle"


def avisar(*avisos):
    async def go():
        out = [await watchers.deliver_alert(k, t) for k, t in avisos]
        await asyncio.sleep(0.01)
        return out
    return asyncio.run(go())


def say(frase):
    r = asyncio.run(router.try_fast_path(frase))
    return r.speech if r else None


def entrar(monkeypatch, ctx):
    if ctx == "estudio":
        monkeypatch.setattr(atencao, "_gravando", lambda: True)
    elif ctx == "foco":
        focus.session.active, focus.session.phase = True, "work"
    elif ctx == "jogo":
        monkeypatch.setattr(atencao, "_em_tela_cheia", lambda: True)
    elif ctx == "partida":
        monkeypatch.setattr(partida, "jogo_da_frente", lambda: "Hades II")
    elif ctx == "noite":
        monkeypatch.setattr(triggers, "is_quiet", lambda now: True)
    elif ctx == "fora":
        atencao.marcar_fora(True)
    elif ctx == "silencio":
        atencao.silenciar(3600)
    assert atencao.contexto() == ctx


# ------------------------------------------------------------------ cada contexto
@pytest.mark.parametrize("ctx,normal,critico,timer", [
    ("livre", "falar", "falar", "falar"),
    ("foco", "resumo", "falar", "falar"),
    ("silencio", "resumo", "falar", "falar"),
    ("estudio", "resumo", "tela", "tela"),
    ("jogo", "tela", "tela", "falar"),
    ("partida", "resumo", "falar", "falar"),
    ("noite", "tela", "tela", "falar"),
    ("fora", "resumo", "tela", "tela"),
])
def test_contextos(monkeypatch, saida, ctx, normal, critico, timer):
    tela, voz, _ = saida
    entrar(monkeypatch, ctx)
    assert avisar(("conta", CONTA), ("remedio", REMEDIO), ("timer", "Timer do bolo.")) == [normal, critico, timer]
    assert (REMEDIO in [m["text"] for m in tela]) and (CONTA in [m["text"] for m in tela]) == (normal != "resumo")
    assert (REMEDIO in voz) == (critico == "falar")
    assert [r["texto"] for r in atencao.retidos()] == ([CONTA] if normal == "resumo" else [])


def test_fora_de_casa_manda_para_o_celular(monkeypatch, saida):
    entrar(monkeypatch, "fora")
    avisar(("conta", CONTA))
    assert saida[2] == [("trigger", "Aviso do JARVIS", CONTA)] and saida[0] == []


def test_noite_so_acorda_com_permissao(monkeypatch, saida):
    entrar(monkeypatch, "noite")
    avisar(("remedio", REMEDIO))
    assert saida[1] == []
    assert "só um aviso crítico fala" in say("pode me acordar em emergência")
    avisar(("remedio", REMEDIO + " Segunda vez."), ("conta", CONTA))
    assert saida[1] == [REMEDIO + " Segunda vez."]
    say("não me acorda nem em emergência")
    assert atencao.decidir("remedio", "noite", "sempre", True, False)[0] == "tela"


def test_estudio_so_fala_a_emergencia_configurada(monkeypatch, saida):
    entrar(monkeypatch, "estudio")
    monkeypatch.setattr(prefs, "is_silent_mode", lambda: True)  # o estúdio liga o silêncio
    assert avisar(("remedio", REMEDIO)) == ["tela"] and saida[1] == []
    atencao.definir_regra("remedio", "sempre")
    assert avisar(("remedio", REMEDIO + " De novo.")) == ["falar"] and saida[1] == [f"forçada: {REMEDIO} De novo."]


def test_silencioso_do_senhor_nunca_e_furado(monkeypatch, saida):
    monkeypatch.setattr(prefs, "is_silent_mode", lambda: True)
    atencao.definir_regra("remedio", "sempre")
    assert avisar(("remedio", REMEDIO)) == ["tela"] and "modo silencioso" in atencao.ultimo()["motivo"]


def test_baixa_urgencia_aparece_sem_voz(saida):
    assert avisar(("pendrive", "Pendrive ligado.")) == ["tela"] and saida[1] == [] and len(saida[0]) == 1


# ------------------------------------------------------------------ agrupamento
def test_repetido_e_agrupado(saida):
    assert avisar(("conta", CONTA), ("conta", CONTA), ("conta", CONTA)) == ["falar", "repetido", "repetido"]
    assert len(saida[0]) == 1 and len(saida[1]) == 1 and atencao.ultimo()["vezes"] == 3
    assert avisar(("lembrete", "Timer!"), ("lembrete", "Timer!")) == ["falar", "falar"]  # dois timers são dois


def test_repetido_segurado_conta_as_vezes(monkeypatch):
    entrar(monkeypatch, "foco")
    avisar(("conta", CONTA), ("conta", CONTA))
    assert [r["vezes"] for r in atencao.retidos()] == [2]
    assert "(2 vezes)" in str(atencao.cartao(atencao.retidos()))


def test_avalanche_vira_uma_fala_so(monkeypatch, saida):
    prefs.update(aviso_falado_minutos=0)  # aqui se testa outra regra; o limite por hora tem os testes dele
    monkeypatch.setattr(watchers, "AGRUPA_VOZ_S", 0.6)

    async def go():
        for i in range(6):
            await watchers.deliver_alert("entrega", f"Entrega {i}.")
        await asyncio.sleep(0.9)
    asyncio.run(go())
    assert len(saida[0]) == 6  # todos na tela
    assert saida[1] == ["Entrega 0.", "Entrega 1. Entrega 2. Entrega 3. E mais 2 na tela."]


# ------------------------------------------------------------------ resumo: nada se perde
def test_tudo_que_foi_segurado_sai_no_fim_do_foco(monkeypatch, saida):
    entrar(monkeypatch, "foco")
    avisar(*[("entrega", f"Entrega {i}.") for i in range(25)])
    fala = focus.stop_focus()
    assert "guardei 25 avisos" in fala and "E mais 22 na tela" in fala
    assert atencao.retidos() == [] and len(atencao.entregues_recentes()) == 25


def test_a_fila_sobrevive_a_um_novo_foco_e_ao_reinicio(monkeypatch):
    entrar(monkeypatch, "foco")
    avisar(("conta", CONTA))

    async def outro():
        focus.start_focus(minutes=25)  # antes, começar outro foco apagava os guardados
        focus.session.task.cancel()
    asyncio.run(outro())
    assert CONTA in atencao._FILA_PATH.read_text(encoding="utf-8")  # noqa: SLF001


def test_vencido_aparece_marcado_e_nao_e_dito_como_atual():
    atencao.reter("compromisso", "Reunião em 10 minutos.", "foco")
    itens = [{**atencao.retidos()[0], "vence": time.time() - 1}]
    fala = atencao.frase(itens)
    assert "Reunião" not in fala and "já passou" in fala and "(já passou)" in str(atencao.cartao(itens))


def test_voz_o_que_voce_segurou(monkeypatch):
    assert say("o que você segurou para mim?") == "Não segurei nenhum aviso, senhor."
    entrar(monkeypatch, "silencio")
    avisar(("conta", CONTA))
    assert say("o que você segurou para mim?") == f"Segurei 1 aviso: {CONTA}"
    assert say("o que você segurou para mim?").startswith("Nada segurado agora")


def test_servico_entrega_quando_fica_livre(monkeypatch, saida):
    entrar(monkeypatch, "silencio")
    avisar(("conta", CONTA))
    monkeypatch.setattr("skills.tempo_de_tela.idle_seconds", lambda: 0)
    asyncio.run(central.rodada())
    assert atencao.retidos()
    say("acabou o silêncio")
    monkeypatch.setattr(access, "is_restricted", lambda: True)
    asyncio.run(central.rodada())
    assert atencao.retidos() and saida[0] == []  # bloqueada: continua guardado
    monkeypatch.setattr(access, "is_restricted", lambda: False)
    asyncio.run(central.rodada())
    assert saida[0][-1]["text"] == f"Senhor, segurei 1 aviso: {CONTA}" and atencao.retidos() == []


def test_fim_do_foco_com_a_central_bloqueada_nao_mostra_nem_perde(monkeypatch):
    entrar(monkeypatch, "foco")
    avisar(("conta", CONTA))
    monkeypatch.setattr(access, "is_restricted", lambda: True)
    assert "conta" not in focus.stop_focus() and len(atencao.retidos()) == 1


# ------------------------------------------------------------------ regra manual
def test_regra_manual_por_voz_e_o_motivo(monkeypatch, saida):
    avisar(("conta", CONTA))
    assert "porque o senhor está livre" in say("por que você me avisou isso agora?")
    assert say("isso é urgente, sempre me interrompe").startswith("Certo, senhor. Contas: sempre interrompo")
    entrar(monkeypatch, "foco")
    assert avisar(("conta", CONTA + " Mesmo.")) == ["falar"]
    assert "a sua regra manda sempre interromper com contas" in say("por que você me avisou isso agora?")
    say("esse tipo de aviso só no resumo")
    focus.session.active = False
    assert avisar(("conta", CONTA + " Resumo.")) == ["resumo"]
    assert atencao.hora_do_resumo(datetime(2026, 12, 22, 10)) is False
    assert atencao.hora_do_resumo(datetime(2026, 12, 22, 19)) is True
    say("volta os avisos de contas ao normal")
    assert atencao.regras() == {}


def test_ignorar_so_com_ordem_e_nunca_o_critico(saida):
    assert say("não me avisa mais de avisos de despensa").startswith("Certo, senhor. Não aviso mais de despensa.")
    assert avisar(("despensa", "O leite vence.")) == ["descartar"] and saida[0] == []
    assert "O leite vence." in atencao._FILA_PATH.read_text(encoding="utf-8")  # noqa: SLF001 - fica no registro
    assert "são críticos" in say("ignora os avisos de remédios") and avisar(("remedio", REMEDIO)) == ["falar"]


def test_regra_vence_a_sugestao_e_nada_muda_sem_o_sim(monkeypatch, saida):
    prefs.update(aviso_falado_minutos=0)  # aqui se testa outra regra; o limite por hora tem os testes dele
    monkeypatch.setattr("skills.tempo_de_tela.idle_seconds", lambda: 0)
    avisar(*[("entrega", f"Entrega {i}.") for i in range(5)])
    data = atencao._fila()  # noqa: SLF001
    for r in data["registro"]:
        r["ts"] -= 900
    atencao._save_fila(data)  # noqa: SLF001
    atencao.observar_reacoes(0)
    assert atencao.sugestao_rebaixar() == "entrega"
    atencao.definir_regra("entrega", "sempre")
    assert atencao.sugestao_rebaixar() is None  # o senhor já decidiu
    atencao.definir_regra("entrega", "")
    asyncio.run(central.rodada())
    assert "só no resumo? Diga sim" in saida[0][-1]["text"] and atencao.regras() == {}
    asyncio.run(central.rodada())
    assert atencao.sugestao_rebaixar() is None  # não insiste
    asyncio.run(confirm.answer("sim"))
    assert atencao.regra_de("entrega") == "resumo"


def test_ausente_ou_com_resposta_nao_conta_como_ignorado():
    avisar(("entrega", "Entrega."))
    memory.add_conversation("obrigado", "Disponha.")
    atencao.observar_reacoes(time.time())
    assert atencao._fila()["registro"][-1]["reagiu"] is True  # noqa: SLF001


# ------------------------------------------------------------------ voz, sugestões e quem já existia
@pytest.mark.parametrize("frase,minutos", [("silêncio por 1 hora, só emergência", 60), ("silêncio por uma hora e meia", 90),
                                           ("fica em silêncio por 30 minutos", 30)])
def test_silencio_por_voz(frase, minutos):
    assert say(frase).startswith("Silêncio até")
    assert abs(atencao.silencio_restante() - minutos * 60) < 5


def test_pergunta_nao_e_feita_fora_de_hora(monkeypatch):
    assert atencao.pode_oferecer("sugestao")
    entrar(monkeypatch, "jogo")
    assert not atencao.pode_oferecer("sugestao")


def test_timer_no_foco_toca_e_financas_espera(monkeypatch, saida):
    entrar(monkeypatch, "foco")
    asyncio.run(speech.announce("Timer do bolo."))
    asyncio.run(speech.announce("O orçamento passou.", "financas"))
    assert saida[1] == ["Timer do bolo."] and [r["cat"] for r in atencao.retidos()] == ["financas"]


@pytest.mark.parametrize("frase", ["silêncio", "por que o céu é azul?", "avisos de tráfego só no resumo", "o que você sabe fazer?",
                                   "me avisa quando o download terminar"])
def test_frases_que_nao_captura(frase):
    norm = router._norm(frase)  # noqa: SLF001
    minhas = [registry.get(n) for n in ("atencao_segurados", "atencao_porque", "atencao_regra", "atencao_regras",
                                        "atencao_silencio", "atencao_emergencia_noite", "atencao_fora")]
    assert all(minhas)
    for sk in minhas:
        assert not any(t.search(norm) for t in sk.triggers) and (sk.parse is None or sk.parse(norm, frase) is None), sk.name


def test_fora_de_casa_por_voz():
    assert "cheguei" in say("saí de casa") and atencao.contexto() == "fora"
    say("cheguei em casa")
    assert atencao.contexto() == "livre"


def test_todo_aviso_passa_pela_central():
    """Nenhum módulo volta a mostrar aviso por conta própria: só a entrega comum e as falas que o senhor pediu."""
    from pathlib import Path

    raiz = Path(watchers.__file__).parents[1]
    donos = {p.relative_to(raiz).as_posix() for pasta in ("core", "modules", "skills") for p in (raiz / pasta).rglob("*.py")
             if '"type": "alert"' in p.read_text(encoding="utf-8")}
    assert donos == {"core/watchers.py", "core/speech.py"}
