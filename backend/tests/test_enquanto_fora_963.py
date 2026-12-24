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
    monkeypatch.setattr(contas, "_load", lambda: {"contas": [{"nome": "luz"}]})
    monkeypatch.setattr(contas, "_proximo", lambda c, h: ("2026-12", h))
    monkeypatch.setattr(guardiao_dados, "_load", lambda: {"ultimo": "2026-01-01T10:00:00"})
    r = pergunta("o que você fez enquanto a máquina estava desligada?")
    assert "venceu o lembrete Tirar o lixo" in r.speech and "a conta luz vence hoje" in r.speech and "o backup atrasou" in r.speech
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


def test_toda_sexta_so_quando_foi_sempre_na_sexta():
    agora = datetime(2026, 12, 23, 12, 0, tzinfo=routine.SP_TZ)
    def evs(dias):
        return [{"ts": (agora - timedelta(days=d)).replace(hour=9).isoformat(), "key": "k", "label": "Spotify", "kind": "app", "value": "x"} for d in dias]
    assert [h["weekday"] for h in routine.find_habits(evs([5, 12, 19]), agora)] in ([4], [])
    assert [h["weekday"] for h in routine.find_habits(evs([1, 2, 3, 5]), agora)] == [None]


HABITO = {"key": "k", "label": "Spotify", "kind": "app", "value": "x", "minute": 540, "days": 4, "weekday": None}


def _sugere(monkeypatch, pergunta_):
    async def nada(*a, **k):
        return None
    monkeypatch.setattr(runtime.manager, "broadcast", nada)
    monkeypatch.setattr(watchers, "_perguntar", nada)
    monkeypatch.setattr(atencao, "_decidir_agora", lambda cat: ("falar", "", "livre", False))
    access.reset_for_tests(access.UNLOCKED)
    assert run(watchers.deliver_alert("sugestao", "Senhor, quer?", celular=None, pergunta=pergunta_)) == "falar"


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
