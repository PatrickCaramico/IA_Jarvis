"""V9.6.3: o tempo desligado contado com honestidade, o resumo da volta uma vez só, o briefing curto e a sugestão com motivo."""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta

import pytest

from core import confirm, runtime, speech, watchers
from core.skills import registry, router
from modules import access, atencao, ausencia, briefing, event_log, ligar_desligar, prefs, reminders, routine, triggers
from modules.quick_replies import _norm
from skills import contas, guardiao_dados
from skills import o_que_perdi as perdi
from tests.test_briefing_43 import offline  # noqa: F401 - fixture

run = asyncio.run
HORA = 3600


@pytest.fixture(autouse=True)
def _limpo(monkeypatch):
    perdi.reset_for_tests()
    ausencia.reset_for_tests()
    watchers._held.clear()
    watchers._sugestao.update(pergunta=None, em=0.0)
    monkeypatch.setattr(perdi, "_next_commitment", lambda now: None)
    monkeypatch.setattr(guardiao_dados, "_load", lambda: {})
    yield
    perdi.reset_for_tests()


def pergunta(frase):
    r = run(router.try_fast_path(frase))
    assert r, frase
    return r


def desligou(horas=8, motivo="pc"):
    """O JARVIS bateu ponto há `horas` e só voltou agora."""
    agora = time.time()
    ausencia.reset_for_tests()
    ausencia._PATH.unlink(missing_ok=True)
    ausencia.bater(agora - horas * HORA)
    ausencia.reset_for_tests()
    return ausencia.bater(agora, boot=agora - 60 if motivo == "pc" else agora - 90 * HORA)


# ------------------------------------------------------------------ honestidade
@pytest.mark.parametrize("frase", ["o que você fez enquanto a máquina estava desligada?", "Jarvis, o que você fez enquanto o PC estava desligado",
                                   "você sonha quando eu desligo?", "o que você faz quando eu te desligo?", "o que você fez enquanto estava desligado"])
def test_frases(real_skills, frase):
    assert registry.match(_norm(frase), frase)[0].name == "enquanto_desligado"


@pytest.mark.parametrize("frase", ["desliga o pc", "o que você fez hoje", "você dormiu bem?", "o que aconteceu enquanto eu estava fora?",
                                   "quando eu desligar o pc me lembra do lixo"])
def test_frases_que_nao_sao_dela(real_skills, frase):
    achado = registry.match(_norm(frase), frase)
    assert not achado or achado[0].name != "enquanto_desligado"


def test_desligado_nao_fez_nada_e_diz_isso(real_skills):
    desligou(8)
    r = pergunta("o que você fez enquanto a máquina estava desligada?")
    assert r.speech.startswith("Nada, senhor. Desligado eu não ouço, não vigio e não aviso.")
    assert "O PC ficou desligado por 8 horas" in r.speech and "não ficou nada pendente" in r.speech


def test_sonho_e_um_nao_com_humor_curto(real_skills):
    r = pergunta("você sonha quando eu desligo?")
    assert r.speech.startswith("Não, senhor.") and len(r.speech) < 130


def test_sem_ter_desligado_nao_inventa(real_skills):
    assert "não fiquei desligado nas últimas 24 horas" in pergunta("o que você fez enquanto o pc estava desligado").speech


def test_ao_voltar_conta_o_que_venceu(real_skills, monkeypatch):
    p = desligou(8)
    monkeypatch.setattr(reminders, "get_reminders", lambda only_pending=True: [
        {"texto": "Tirar o lixo", "data_hora": datetime.fromtimestamp(p["inicio"] + HORA).isoformat()},
        {"texto": "Só na semana que vem", "data_hora": (datetime.now() + timedelta(days=7)).isoformat()}])
    monkeypatch.setattr(contas, "_load", lambda: {"contas": [{"nome": "luz", "dia": datetime.now().day}]})
    monkeypatch.setattr(guardiao_dados, "_load", lambda: {"ultimo": "2026-01-01T10:00:00"})
    r = pergunta("o que você fez enquanto a máquina estava desligada?")
    assert "Venceu o lembrete Tirar o lixo" in r.speech and "Conferi agora: a conta luz vence hoje" in r.speech and "o backup atrasou" in r.speech
    assert "semana que vem" not in str(r.cards)


def test_uma_fonte_quebrada_nao_derruba(monkeypatch):
    def cai():
        raise RuntimeError("x")
    monkeypatch.setattr(contas, "_load", cai)
    assert perdi.pendente(time.time() - HORA, time.time())["count"] == 0


# ------------------------------------------------------------------ tempo parado
def test_religada_comum_nao_e_ausencia():
    ausencia.bater(1000.0)
    ausencia.reset_for_tests()
    assert ausencia.bater(1000.0 + 120, boot=1.0) is None


def test_sabe_por_que_parou():
    assert desligou(8)["motivo"] == "pc" and desligou(8, "jarvis")["motivo"] == "jarvis"
    assert ausencia.bater(time.time() + HORA)["motivo"] == "suspenso"  # sem reiniciar, uma volta levou 1 h


def test_o_arquivo_nao_guarda_o_texto():
    ausencia.contar(["Consulta com a Dra. Ana"])
    assert "Ana" not in ausencia._PATH.read_text(encoding="utf-8")


# ------------------------------------------------------------------ resumo único
@pytest.fixture
def volta(monkeypatch):
    tela, voz = [], []

    async def bc(msg):
        tela.append(msg)

    async def say(texto, *a, **k):
        voz.append(texto)

    async def ja(_s):
        return None

    monkeypatch.setattr(runtime.manager, "broadcast", bc)
    monkeypatch.setattr(speech, "say_quietly", say)
    monkeypatch.setattr(triggers, "is_quiet", lambda now: False)
    dorme = asyncio.sleep
    monkeypatch.setattr(perdi.asyncio, "sleep", ja)
    access.reset_for_tests(access.UNLOCKED)

    async def voltar():
        await perdi._welcome_back(time.time() - 1800, time.time())
        await dorme(0.01)
    return tela, voz, lambda: run(voltar())


def test_o_resumo_sai_uma_vez_e_so_volta_com_novidade(volta):
    tela, voz, voltar = volta
    event_log.add("timer", "timer de pizza")
    voltar()
    voltar()
    assert len(tela) == len(voz) == 1
    event_log.add("reminder", "ligar para o dentista")
    voltar()
    assert len(voz) == 2 and "dentista" in voz[1] and "pizza" not in voz[1]


def test_quando_pergunta_ele_conta_tudo_de_novo(real_skills, volta):
    event_log.add("timer", "timer de pizza")
    volta[2]()
    assert "pizza" in pergunta("o que eu perdi?").speech


def test_depois_de_desligado_a_volta_diz_que_nao_acompanhou(volta, monkeypatch):
    p = desligou(8)
    monkeypatch.setattr(reminders, "get_reminders", lambda only_pending=True: [
        {"texto": "Tirar o lixo", "data_hora": datetime.fromtimestamp(p["inicio"] + HORA).isoformat()}])
    volta[2]()
    assert "O PC ficou desligado por 8 horas" in volta[1][0] and "Tirar o lixo" in volta[1][0]
    assert "Não acompanhei nada" in str(volta[0][0]["cards"])


def _um_giro(monkeypatch, vezes=1):
    """Roda o laço de presença `vezes` voltas."""
    voltas = {"n": 0}

    async def dorme(_s):
        voltas["n"] += 1
        if voltas["n"] > vezes:
            raise asyncio.CancelledError
    monkeypatch.setattr(perdi.asyncio, "sleep", dorme)
    with pytest.raises(asyncio.CancelledError):
        run(perdi.presenca_loop())


@pytest.mark.parametrize("ctx", ["gamer", "estudio", "jogo", "partida"])
def test_no_jogo_ou_gravando_o_resumo_espera(monkeypatch, ctx):
    contados = []

    async def conta(ini, fim, held=None):
        contados.append((ini, fim, held))
    agora = time.time()
    ausencia.bater(agora - 8 * HORA)
    ausencia.reset_for_tests()
    monkeypatch.setattr(ligar_desligar, "boot_time", lambda: agora - 60)
    access.reset_for_tests(access.UNLOCKED)
    monkeypatch.setattr(perdi, "_welcome_back", conta)
    monkeypatch.setattr(perdi, "_idle_seconds", lambda: 0)
    monkeypatch.setattr(atencao, "contexto", lambda: ctx)
    watchers.hold("conta", "Senhor, a luz vence hoje.")
    _um_giro(monkeypatch)
    assert contados == [] and perdi._state["esperando"] and len(watchers._held) == 1
    monkeypatch.setattr(atencao, "contexto", lambda: "livre")
    _um_giro(monkeypatch)
    assert len(contados) == 1 and contados[0][2][0]["text"].endswith("vence hoje.") and not watchers._held
    _um_giro(monkeypatch)
    assert len(contados) == 1


def test_com_visita_o_resumo_nao_sai(volta):
    event_log.add("timer", "timer de pizza")
    access.reset_for_tests(access.GUEST)
    volta[2]()
    assert not volta[0] and not volta[1]


# ------------------------------------------------------------------ briefing
def _dia(monkeypatch):
    from modules import email_triage, tasks

    prefs.update({"briefing_curto": True})
    monkeypatch.setattr(tasks, "get_tasks", lambda include_completed=False: [{"texto": "Renovar o seguro"}])
    monkeypatch.setattr(contas, "_load", lambda: {"contas": [{"nome": "luz"}]})
    monkeypatch.setattr(contas, "_proximo", lambda c, h: ("2026-12", h + timedelta(days=1)))
    monkeypatch.setattr(email_triage, "triage", lambda: {"connected": True, "received": 4, "to_act": 1,
                                                         "items": [{"sender": "Banco", "subject": "Fatura", "action": True}]})


def abas(d):
    return ["noticias" if s["card"]["kind"] == "news" else s["tab"] for s in d["segments"]]


def test_briefing_curto_em_ordem_de_importancia(offline, monkeypatch):  # noqa: F811
    _dia(monkeypatch)
    d = run(briefing.build_morning_briefing())
    assert abas(d) == ["agenda", "tarefas", "email", "contas", "clima", "noticias", "noticias"]
    assert "A conta luz vence amanhã." in d["speech"]
    assert {t["id"] for t in d["tabs"]} >= {"agenda", "contas", "clima"}


def test_sem_noticia_quando_ele_nao_quer_e_completo_quando_pede(offline, monkeypatch):  # noqa: F811
    _dia(monkeypatch)
    prefs.update({"briefing_noticias": False})
    assert "noticias" not in abas(run(briefing.build_morning_briefing()))
    prefs.update({"briefing_curto": False})
    assert "noticias" not in abas(run(briefing.build_morning_briefing()))  # "sem notícias" vale para o completo também
    prefs.update({"briefing_noticias": True})
    completo = abas(run(briefing.build_morning_briefing()))
    assert "saude" in completo and "contas" in completo and completo.count("noticias") > 2


def test_email_sem_acao_nao_entra_no_curto(offline):  # noqa: F811
    prefs.update({"briefing_curto": True})
    assert "email" not in abas(run(briefing.build_morning_briefing()))


@pytest.mark.parametrize("frase,campo,valor", [("quero o briefing completo", "briefing_curto", False), ("quero o bom dia mais curto", "briefing_curto", True),
                                               ("briefing sem notícias", "briefing_noticias", False), ("briefing com notícias", "briefing_noticias", True)])
def test_ajusta_o_briefing_por_voz(real_skills, frase, campo, valor):
    prefs.update({campo: not valor})
    pergunta(frase)
    assert prefs.get_all()[campo] is valor


def test_pedir_o_briefing_nao_vira_ajuste(real_skills):
    for frase in ("briefing", "bom dia", "faz o briefing", "quais as notícias"):
        achado = registry.match(_norm(frase), frase)
        assert not achado or achado[0].name != "briefing_ajuste"


# ------------------------------------------------------------------ sugestões
def test_a_sugestao_diz_por_que():
    base = {"kind": "app", "label": "Spotify", "minute": 540, "days": 4}
    assert routine.suggestion_text({**base, "weekday": 4}) == "Senhor, quer que eu abra Spotify? Sugiro porque o senhor faz isso toda sexta, por volta das 9h."
    assert "porque o senhor fez isso em 4 dias" in routine.suggestion_text({**base, "weekday": None})


def _evs(agora, dias):
    return [{"ts": (agora - timedelta(days=d)).replace(hour=9).isoformat(), "key": "k", "label": "Spotify", "kind": "app", "value": "x"} for d in dias]


QUARTA = datetime(2026, 12, 23, 12, 0, tzinfo=routine.SP_TZ)


@pytest.mark.parametrize("dias,esperado", [
    ([5, 12, 19], [4]),        # três sextas em três semanas
    ([5, 12], []),             # duas sextas ainda não provam nada
    ([5, 12, 19, 20], []),     # uma quinta no meio: não é "toda sexta", e em 14 dias não chega a 3
    ([1, 2, 3, 5], [None]),    # dias seguidos: hábito, mas sem dia da semana
    ([1, 2, 3, 19, 26], [None]),
])
def test_toda_sexta_so_com_evidencia_de_semanas(dias, esperado):
    assert [h["weekday"] for h in routine.find_habits(_evs(QUARTA, dias), QUARTA)] == esperado


def test_o_habito_de_sexta_so_e_oferecido_na_sexta():
    sexta = datetime(2026, 12, 25, 9, 0, tzinfo=routine.SP_TZ)
    routine._save({"events": _evs(sexta, [7, 14, 21]), "muted": [], "dismissed": {}, "suggested": {}})
    assert routine.due_suggestion(sexta - timedelta(days=1)) is None
    assert "faz isso toda sexta" in routine.due_suggestion(sexta)["text"]


HABITO = {"key": "k", "label": "Spotify", "kind": "app", "value": "x", "minute": 540, "days": 4, "weekday": None}


def _sugere(monkeypatch, pergunta_, ouviu=True, texto="Senhor, quer?"):
    async def nada(*a, **k):
        return None
    monkeypatch.setattr(runtime.manager, "broadcast", nada)

    async def diz(rid, text, forcar=False):
        return ouviu
    monkeypatch.setattr(speech, "dizer_aviso", diz)
    monkeypatch.setattr(atencao, "_decidir_agora", lambda cat: ("falar", "", "livre", False))
    monkeypatch.setattr(atencao, "limite_falado_s", lambda: 0)
    access.reset_for_tests(access.UNLOCKED)

    async def vai():
        acao = await watchers.deliver_alert("sugestao", texto, celular=None, pergunta=pergunta_)
        await asyncio.gather(*[x for x in asyncio.all_tasks() if x is not asyncio.current_task()])
        return acao
    assert run(vai()) == "falar"


@pytest.mark.parametrize("com_pergunta_aberta", [True, False])
def test_nao_sugere_isso_de_novo_vale_para_sempre(real_skills, monkeypatch, com_pergunta_aberta):
    _sugere(monkeypatch, ("routine", dict(HABITO)))
    if com_pergunta_aberta:
        assert "Não vou mais sugerir isso" in run(confirm.answer(_norm("não sugere isso de novo")))
    else:
        from core import session
        session.pending_action = None
        assert "Não sugiro mais Spotify" in pergunta("não sugere isso de novo").speech
    assert "k" in routine._load()["muted"]


def test_recusar_levar_avisos_para_o_resumo_tambem_vale(real_skills, monkeypatch):
    _sugere(monkeypatch, ("skill", {"name": "atencao_regra", "args": {"regra": "resumo", "categoria": "entrega"}, "message": "", "origin": "atencao"}))
    assert "Não sugiro mais isso para os avisos de" in run(confirm.answer(_norm("não sugere isso de novo")))
    assert atencao._fila()["sugeridas"]["entrega"] == atencao.NUNCA


# ================================================================== revisão do PR #216 (itens 19 a 29)
def test_sugestao_que_nao_foi_ouvida_nao_e_a_ultima(real_skills, monkeypatch):
    _sugere(monkeypatch, ("routine", dict(HABITO)))
    _sugere(monkeypatch, ("routine", {**HABITO, "key": "outra", "label": "Steam"}), ouviu=False, texto="Senhor, quer o Steam?")
    pergunta("não sugere isso de novo")
    assert routine._load()["muted"] == ["k"]


def test_recusa_nunca_desliga_a_errada(real_skills, monkeypatch):
    from core import session
    from modules import perfil_vivo
    from skills import rotinas_sugeridas

    perfil_vivo.mark_suggested("aniversario", "x")
    rotinas_sugeridas._ultima.update(chaves=["command:abrir obs"], em=time.time() - 60)
    # a última foi a do e-mail, que não se desliga por voz: nada mais pode ser desligado no lugar dela
    _sugere(monkeypatch, ("skill", {"name": "caixa_regra_salvar", "args": {}, "message": ""}))
    session.pending_action = None
    assert "não mexi em mais nada" in pergunta("não sugere isso de novo").speech
    pergunta("não sugere isso de novo")
    assert not perfil_vivo.proactive_state().get("nunca") and rotinas_sugeridas._ultima["chaves"]
    rotinas_sugeridas._ultima["chaves"] = []


def test_recusa_sem_sugestao_recente_pergunta_qual(real_skills):
    from modules import perfil_vivo

    perfil_vivo.mark_suggested("aniversario", "x", time.time() - 5 * HORA)
    r = pergunta("não sugere isso de novo")
    assert not r.ok and "Diga qual" in r.speech and not perfil_vivo.proactive_state().get("nunca")


# ---- 19 e 20: a hora certa
def _cena(monkeypatch, ctx, voltou_ha=60):
    """O senhor voltou há `voltou_ha` segundos, com um timer que terminou enquanto ele estava fora."""
    tela, voz, chega = [], [], {"tela": 1, "voz": True}

    async def bc(msg):
        tela.append(msg)
        return chega["tela"]

    async def say(texto, *a, **k):
        voz.append(texto)
        return chega["voz"]
    monkeypatch.setattr(runtime.manager, "broadcast", bc)
    monkeypatch.setattr(speech, "say_quietly", say)
    monkeypatch.setattr(perdi, "_idle_seconds", lambda: 0)
    monkeypatch.setattr(ausencia, "bater", lambda *a, **k: None)
    monkeypatch.setattr(triggers, "is_quiet", lambda now: False)
    monkeypatch.setattr(atencao, "contexto", lambda: ctx["agora"])
    access.reset_for_tests(access.UNLOCKED)
    event_log.add("timer", "timer de pizza")
    fim = time.time() - voltou_ha
    perdi._state["esperando"] = (fim - 1800, fim)
    return tela, voz, chega


@pytest.mark.parametrize("quieto", ["foco", "silencio", "noite"])
def test_no_foco_no_silencio_e_a_noite_o_resumo_espera_sem_gastar(monkeypatch, quieto):
    ctx = {"agora": quieto}
    tela, voz, _ = _cena(monkeypatch, ctx)
    _giros(monkeypatch)
    assert not tela and not voz and perdi._state["esperando"]
    ctx["agora"] = "livre"
    _giros(monkeypatch)
    assert "pizza" in voz[0] and perdi._state["esperando"] is None
    _giros(monkeypatch)
    assert len(voz) == 1


def _giros(monkeypatch, vezes=2):
    """Voltas do laço; a pausa curta de antes da fala não conta como volta."""
    voltas = {"n": 0}

    async def dorme(s):
        if s != perdi.INTERVAL_S:
            return
        voltas["n"] += 1
        if voltas["n"] > vezes:
            raise asyncio.CancelledError
    monkeypatch.setattr(perdi.asyncio, "sleep", dorme)
    with pytest.raises(asyncio.CancelledError):
        run(perdi.presenca_loop())


def test_aviso_guardado_aparece_no_foco_sem_voz_e_nao_repete_no_resumo(monkeypatch):
    ctx = {"agora": "foco"}
    tela, voz, _ = _cena(monkeypatch, ctx)
    event_log.add("trigger", "entrega", "A encomenda chegou, senhor.")
    watchers.hold("entrega", "A encomenda chegou, senhor.")
    _giros(monkeypatch)
    assert "encomenda" in str(tela) and not voz and perdi._state["esperando"]
    ctx["agora"] = "livre"
    _giros(monkeypatch)
    assert "pizza" in voz[0] and "encomenda" not in voz[0]


def test_resumo_que_esperou_demais_vira_aviso_curto(real_skills, monkeypatch):
    tela, voz, _ = _cena(monkeypatch, {"agora": "livre"}, voltou_ha=7 * HORA)
    perdi._state["esperando"] = (time.time() - 9 * HORA, time.time() - 7 * HORA)
    _giros(monkeypatch)
    assert voz == ["Senhor, guardei o resumo de quando o senhor esteve fora: 1 novidade. Para ouvir, pergunte o que eu perdi."]
    assert "pizza" not in str(tela)
    assert "pizza" in pergunta("o que eu perdi?").speech
    assert perdi._state["guardado"] is None


# ---- 24: entrega e identidade
def test_entrega_que_falhou_nao_perde_o_resumo(monkeypatch):
    _tela, voz, chega = _cena(monkeypatch, {"agora": "livre"})
    chega.update(tela=0, voz=False)
    watchers.hold("conta", "A luz vence hoje, senhor.")
    _giros(monkeypatch, 3)
    assert len(voz) == 1 and perdi._state["esperando"] and len(watchers._held) == 1  # tentou uma vez e espera um minuto
    assert ausencia._load()["contados"] == {}
    perdi._state["tentar"] = 0.0
    chega.update(tela=1, voz=True)
    _giros(monkeypatch)
    assert "pizza" in voz[-1] and perdi._state["esperando"] is None and ausencia._load()["contados"]


def test_dois_timers_iguais_sao_dois_e_a_contagem_nao_conta_de_novo(volta, monkeypatch):
    eventos = [{"kind": "error", "message": "x", "detail": "", "at": (datetime.now() - timedelta(minutes=m)).isoformat(timespec="seconds")} for m in (9, 8)]
    monkeypatch.setattr(event_log, "list_events", lambda n=50: list(reversed(eventos)))
    _tela, voz, voltar = volta
    voltar()
    assert "2 falhas" in voz[0]
    eventos.append({**eventos[0], "at": datetime.now().isoformat(timespec="seconds")})
    voltar()
    assert "Houve uma falha" in voz[1] and len(voz) == 2  # "3 falhas" repetiria as duas já contadas
    voltar()
    assert len(voz) == 2


# ---- 21: até o PC ligar, e depois
def test_separa_pc_desligado_de_jarvis_fora_do_ar():
    agora = time.time()
    ausencia._PATH.unlink(missing_ok=True)
    ausencia.bater(agora - 8 * HORA)
    ausencia.reset_for_tests()
    p = ausencia.bater(agora, boot=agora - 2 * HORA)
    assert p["motivo"] == "pc" and p["religou"] == agora - 2 * HORA
    assert "desligado por 6 horas" in perdi._periodo(p) and "só voltei a funcionar 2 horas depois" in perdi._periodo(p)
    assert "religou" not in desligou(8)


# ---- 22: a janela
def test_conta_antiga_nao_some_e_a_de_agora_e_dita_como_agora(monkeypatch):
    hoje = datetime.now().date()
    antiga = hoje - timedelta(days=12)
    monkeypatch.setattr(contas, "_load", lambda: {"contas": [{"nome": "água", "dia": antiga.day, "inicio": f"{antiga:%Y-%m}", "fim": f"{antiga:%Y-%m}"},
                                                             {"nome": "luz", "dia": hoje.day, "inicio": f"{hoje:%Y-%m}", "fim": f"{hoje:%Y-%m}"}]})
    d = perdi.pendente(time.time() - 20 * 86400, time.time())
    assert d["speech"].startswith("A conta água venceu.") and "Conferi agora: a conta luz vence hoje." in d["speech"]
    assert [r["label"] for r in d["items"]] == ["🧾 Conta", "🧾 Conta, conferi agora"]


@pytest.mark.parametrize("dados", [{"falhou_em": datetime.now().date().isoformat()},
                                   {"ultimo": "2026-01-01T10:00:00", "falhou_em": datetime.now().date().isoformat()}])
def test_backup_que_falhou_aparece(monkeypatch, dados):
    monkeypatch.setattr(guardiao_dados, "_load", lambda: dados)
    assert "o backup automático falhou" in perdi.pendente(time.time() - HORA, time.time())["speech"]


def test_email_importante_daquele_tempo_e_dito_como_email():
    from modules import caixa_entrada

    agora = time.time()
    caixa_entrada.anotar_importantes([{"uid": 7, "ts": agora - 2 * HORA, "de": "Banco Tal", "assunto": "Fatura"}, {"uid": 6, "ts": agora - 30 * HORA}])
    d = perdi.pendente(agora - 8 * HORA, agora)
    assert d["speech"] == "Chegou 1 e-mail importante." and d["items"][0]["label"] == "✉ E-mail"
    assert "Banco" not in caixa_entrada._ESTADO.read_text(encoding="utf-8")


# ---- 23: lembretes
def test_lembrete_vencido_nao_duplica_nem_some_ao_se_repetir(volta, monkeypatch):
    async def anuncia(_m):
        return None
    monkeypatch.setattr(reminders, "_announcer", anuncia)
    p = desligou(8)
    rem = reminders.add_reminder("Tomar o remédio", datetime.fromtimestamp(p["inicio"] + HORA), recorrencia="diaria")
    run(reminders.check_pending_reminders())
    assert next(r for r in reminders.get_reminders() if r["id"] == rem["id"])["data_hora"] > datetime.now().strftime("%Y-%m-%d %H:%M")
    tela, voz, voltar = volta
    tela.clear()
    voltar()
    cartao = str(tela[-1]["cards"])
    assert cartao.count("Tomar o remédio") == 1 and "Venceu" in cartao and voz[-1].count("Tomar o remédio") == 1
    voltar()
    assert len(voz) == 1


# ---- 25: quem está ouvindo
@pytest.mark.parametrize("frase", ["o que eu perdi?", "o que você fez enquanto o pc estava desligado"])
@pytest.mark.parametrize("quem", ["visita", "familia", "outro perfil"])
def test_pergunta_manual_nao_conta_para_outra_pessoa(real_skills, monkeypatch, frase, quem):
    from modules import profiles

    desligou(8)
    event_log.add("reminder", "Consulta com a Dra. Ana")
    if quem == "outro perfil":
        monkeypatch.setattr(profiles, "is_owner_active", lambda: False)
    else:
        access.reset_for_tests(access.GUEST)
        if quem == "familia":
            monkeypatch.setattr(access, "_method", "familia")
    r = run(router.try_fast_path(frase))
    assert not r or (not r.ok and "Ana" not in r.speech + str(r.cards) and "horas" not in r.speech)
    nome = "o_que_perdi" if "perdi" in frase else "enquanto_desligado"
    direto = getattr(perdi, nome)(None)  # por outra skill ou pela IA, a mesma trava
    assert not direto.ok and "Ana" not in direto.speech and not direto.cards


# ---- 26: o bom dia inteiro
def test_o_bom_dia_curto_e_falado_inteiro_em_ordem_e_sem_repetir(offline, monkeypatch):  # noqa: F811
    from core import briefing_flow, session

    _dia(monkeypatch)
    monkeypatch.setattr(briefing, "_health_note", lambda: _ja("O Windows não me abriu hoje."))
    d = run(briefing.build_morning_briefing())
    falas = []

    async def diz(texto, *a, **k):
        falas.append(texto)

    async def bc(_m):
        return 1
    monkeypatch.setattr(briefing_flow, "_say_or_skip", diz)
    monkeypatch.setattr(speech, "speak", diz)
    monkeypatch.setattr(runtime.manager, "broadcast", bc)
    session.busy = False
    run(_toca(briefing_flow, d))
    falado = " ".join(f for f in falas if f)
    assert "O Windows não me abriu hoje." in falas[0] and falas[-1] == d["closing"]
    assert [f for f in falas[1:-1] if f] == [s["speech"] for s in d["segments"] if s["speech"]]
    assert falado.count("Renovar o seguro") == 1 and falado.split() == d["speech"].split()


async def _ja(v):
    return v


class _SemMusica:
    async def wait_pause(self):
        return None

    async def wait_ready(self, say=None):
        return None

    async def finish(self, _c):
        return None


async def _toca(fluxo, d):
    from core import session

    await fluxo.run_sequence("bom dia", session.turn_id, d, 20, _SemMusica())
    await asyncio.sleep(0)


def test_email_fora_do_ar_e_dito_no_curto(offline, monkeypatch):  # noqa: F811
    from modules import email_triage

    prefs.update({"briefing_curto": True})
    monkeypatch.setattr(email_triage, "triage", lambda: {"connected": True, "received": 0, "to_act": 0, "items": [], "error": "x"})
    assert "Não consegui acessar sua caixa de entrada agora." in run(briefing.build_morning_briefing())["speech"]


# ---- 29: o arquivo
def test_a_impressao_nao_se_adivinha_sem_a_chave():
    import hashlib

    ausencia.contar(["lembrete:1:2026-12-23 08:00"])
    texto = ausencia._PATH.read_text(encoding="utf-8")
    for h in (hashlib.sha1, hashlib.sha256):
        assert h(b"lembrete:1:2026-12-23 08:00").hexdigest()[:16] not in texto
    assert ausencia._chave["valor"].decode() not in texto
    ausencia.reset_for_tests()  # religou: a chave do arquivo abre e o que foi contado continua contado
    assert not ausencia.so_novo()("lembrete:1:2026-12-23 08:00") and ausencia.so_novo()("outro")


@pytest.mark.parametrize("conteudo", ["{", "[]", "null", '{"batida": "ontem", "parado": 3, "contados": [1]}',
                                      '{"batida": true, "parado": {"inicio": "x", "fim": {}}, "contados": {"a": "b"}, "chave": "lixo"}',
                                      '{"batida": 1e999, "parado": {"inicio": 5, "fim": 1}, "chave": 7}'])
def test_arquivo_estragado_nao_derruba(conteudo):
    ausencia._PATH.write_text(conteudo, encoding="utf-8")
    assert ausencia.ultimo_parado() is None and ausencia.bater(time.time()) is None
    ausencia.contar(["a"])
    assert not ausencia.so_novo()("a") and ausencia.so_novo()("b")


def test_disco_que_recusa_nao_faz_repetir(monkeypatch):
    def cheio(*a, **k):
        raise OSError("disco cheio")
    monkeypatch.setattr(ausencia.safe_io, "write_json", cheio)
    ausencia.contar(["a"])
    assert not ausencia.so_novo()("a")
