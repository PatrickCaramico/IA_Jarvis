"""V9.6.2: memória proativa: pendências esquecidas, aniversários e conexões, sempre com o "sim" e sem insistir."""
import asyncio
from datetime import datetime, timedelta

import pytest

from core import confirm, runtime, speech
from core.skills import registry, router
from modules import access, leitura, memory_learn, perfil_vivo, prefs, reminders, tasks, triggers
from modules.quick_replies import _norm
from skills import memoria_proativa as mp

NOW = datetime(2026, 12, 7, 15, 0)  # segunda-feira, 15h


def run(coro):
    return asyncio.run(coro)


def say(phrase):
    return run(router.try_fast_path(phrase))


@pytest.fixture
def screen(monkeypatch, real_skills):
    """Tela, voz e horário de silêncio falsos: guarda o que o JARVIS mostraria e falaria."""
    shown, spoken = [], []

    async def broadcast(event):
        shown.append(event)

    async def quietly(text):
        spoken.append(text)

    def track(coro):
        asyncio.get_event_loop().create_task(coro)

    monkeypatch.setattr(runtime.manager, "broadcast", broadcast)
    monkeypatch.setattr(runtime, "track", track)
    monkeypatch.setattr(speech, "say_quietly", quietly)
    monkeypatch.setattr(triggers, "is_quiet", lambda now: False)
    return shown, spoken


def said(acao_phrase, days_ago, now=NOW):
    """Grava uma frase de pendência dita há `days_ago` dias (como o aprendizado faz depois de uma resposta da IA)."""
    item = perfil_vivo.capture_pending(acao_phrase)
    data = perfil_vivo._load()
    for p in data["pendencias"]:
        if p["id"] == item["id"]:
            p["data"] = (now - timedelta(days=days_ago)).isoformat(timespec="seconds")
    perfil_vivo._save(data)
    return item


async def _check(now):
    sug = await mp.check_once(now)
    await asyncio.sleep(0)  # deixa a fala (runtime.track) acontecer
    return sug


def check(now=NOW):
    return run(_check(now))


# ------------------------------------------------------------------ pendências
@pytest.mark.parametrize("phrase,acao", [
    ("preciso ligar pro dentista", "ligar pro dentista"),
    ("Tenho que renovar a CNH, não posso esquecer.", "renovar a cnh nao posso esquecer"),
    ("eu preciso pagar o IPVA essa semana", "pagar o ipva essa semana"),
])
def test_pending_phrases(phrase, acao):
    assert perfil_vivo.pending_from(phrase) == acao


@pytest.mark.parametrize("phrase", ["preciso ir pra casa", "preciso de ajuda", "qual a previsão do tempo", "liga pro dentista"])
def test_not_pending(phrase):
    assert perfil_vivo.pending_from(phrase) is None


def test_ai_turn_records_the_pending(monkeypatch):
    monkeypatch.setattr(memory_learn, "_ask_llm", lambda prompt: "[]")
    run(memory_learn.learn_from("preciso ligar pro dentista"))
    assert [p["acao"] for p in perfil_vivo.pendings("aberta")] == ["ligar pro dentista"]
    run(memory_learn.learn_from("eu preciso ligar pro dentista"))  # a mesma: não duplica
    assert len(perfil_vivo.pendings()) == 1


def test_forgotten_pending_offer_then_yes(screen):
    shown, spoken = screen
    said("preciso ligar pro dentista", days_ago=8)
    sug = check()
    assert sug["kind"] == "pendencia"
    assert spoken == ["Senhor, na semana passada o senhor falou em ligar pro dentista, e não achei lembrete nem "
                      "tarefa disso. Quer que eu crie um lembrete para amanhã às 09:00?"]
    assert shown[0]["type"] == "alert" and shown[0]["suggestion"] == "proativo:pendencia"
    assert reminders.get_reminders(only_pending=True) == []  # nada feito antes do "sim"
    answer = run(confirm.answer("sim"))
    assert answer.startswith("Lembrete criado para")
    assert reminders.get_reminders(only_pending=True)[0]["texto"] == "Ligar pro dentista"
    perfil_vivo.refresh_pendings()
    assert perfil_vivo.pendings()[0]["status"] == "resolvida"


def test_no_creates_nothing_and_does_not_insist(screen):
    said("preciso ligar pro dentista", days_ago=3)
    assert check()
    assert run(confirm.answer("nao")) == "Certo, senhor. Não mexi em nada."
    assert reminders.get_reminders(only_pending=True) == []
    assert check(NOW + timedelta(hours=5)) is None  # a mesma pendência não volta


def test_too_new_too_old_or_already_done_is_not_suggested(screen):
    said("preciso ligar pro dentista", days_ago=1)  # nova demais
    said("preciso pagar o condomínio", days_ago=30)  # velha demais
    said("preciso comprar ração do cachorro", days_ago=4)
    tasks.add_task("Comprar ração do cachorro")  # já virou tarefa
    assert check() is None


def test_offered_on_the_spot_is_not_offered_again(screen, monkeypatch):
    from skills import intencao

    intencao.reset_for_tests()
    r = say("preciso ligar pro dentista essa semana")
    assert r.pending
    run(confirm.answer("nao"))
    data = perfil_vivo._load()
    data["pendencias"][0]["data"] = (NOW - timedelta(days=5)).isoformat()
    perfil_vivo._save(data)
    assert perfil_vivo.pendings()[0]["status"] == "oferecida"
    assert check() is None


# ------------------------------------------------------------------ limites
def test_at_most_one_suggestion_per_hour(screen):
    prefs.update(aviso_falado_minutos=0)  # o relógio do teste anda, o de verdade não
    said("preciso ligar pro dentista", days_ago=5)
    said("preciso renovar o passaporte", days_ago=4)
    assert check()["kind"] == "pendencia"
    session_offer = confirm.pending()
    run(confirm.answer("nao"))
    assert session_offer
    assert check(NOW + timedelta(minutes=59)) is None
    second = check(NOW + timedelta(minutes=61))
    assert second and "renovar o passaporte" in second["speech"]


@pytest.mark.parametrize("why", ["reuniao", "gravando", "jogo", "bloqueado", "silencioso", "ocupado"])
def test_never_in_meeting_game_recording_or_locked(screen, monkeypatch, credentials, why):
    from core import session
    from modules import sports_provider
    from skills import context_autopilot, modo_gravar

    said("preciso ligar pro dentista", days_ago=5)
    if why == "reuniao":
        monkeypatch.setattr(context_autopilot, "load_state", lambda: {"meeting": {"active": True}})
    elif why == "gravando":
        monkeypatch.setattr(modo_gravar, "recording", lambda: {"label": "rotina"})
    elif why == "jogo":
        prefs.update(fan_mode_enabled=True)
        monkeypatch.setattr(sports_provider, "get_current_or_next_match", lambda team: {"status": "live"})
    elif why == "bloqueado":
        access.reset_for_tests(access.LOCKED)
    elif why == "silencioso":
        monkeypatch.setattr(prefs, "is_silent_mode", lambda: True)
    else:
        session.busy = True
    try:
        assert check() is None
        assert confirm.pending() is None
    finally:
        session.busy = False
    assert perfil_vivo.pendings()[0]["status"] == "aberta"  # continua guardada para outra hora


def test_stop_suggesting_this_is_forever(screen):
    prefs.update(aviso_falado_minutos=0)  # o relógio do teste anda, o de verdade não
    said("preciso ligar pro dentista", days_ago=5)
    assert check()
    answer = run(confirm.answer("para de sugerir isso"))
    assert answer.startswith("Entendido, senhor. Não sugiro mais isso")
    said("preciso renovar o passaporte", days_ago=4)
    assert check(NOW + timedelta(days=3)) is None
    assert say("pode voltar a sugerir").speech.startswith("Pode deixar")
    assert check(NOW + timedelta(days=3))["kind"] == "pendencia"


def test_stop_by_voice_later_and_everything(screen):
    said("preciso ligar pro dentista", days_ago=5)
    check()
    from core import session

    session.pending_action = None  # a pergunta já expirou: o pedido vai para a skill
    assert say("para de sugerir isso").speech == "Entendido, senhor. Não sugiro mais pendências esquecidas."
    assert "pendencia" in perfil_vivo.proactive_state()["nunca"]
    assert say("para de me sugerir coisas").speech.startswith("Certo, senhor. Não faço mais sugestões")
    assert perfil_vivo.proactive_enabled() is False


@pytest.mark.parametrize("phrase", ["para de tocar a musica", "nao sugira mais musicas de rock", "para de me lembrar da agua"])
def test_stop_phrases_from_others_are_not_captured(real_skills, phrase):
    hit = registry.match(_norm(phrase), phrase)
    assert hit is None or hit[0].name != "parar_sugestoes", phrase


# ------------------------------------------------------------------ aniversários e conexões
def test_birthday_suggestion(screen):
    perfil_vivo.add("O aniversário da mãe é 09/12", how="dito")
    sug = check()
    assert sug["kind"] == "aniversario"
    assert sug["speech"] == ("Senhor, o aniversário da mãe é daqui a 2 dias. Quer um lembrete no dia, às 09:00, "
                             "para mandar os parabéns?")
    assert run(confirm.answer("sim")).startswith("Lembrete criado")
    r = reminders.get_reminders(only_pending=True)[0]
    assert r["texto"] == "Aniversário da mãe: mandar os parabéns" and r["data_hora"] == "2026-12-09 09:00"


def test_briefing_connections(credentials):
    access.reset_for_tests(access.UNLOCKED)
    try:
        perfil_vivo.add("O aniversário da mãe é 10/12", how="dito")
        perfil_vivo.add("Treina segunda e quarta às 19h", category="rotina", how="dito")
        agenda = [{"time": "19:30", "title": "Reunião do condomínio", "location": "Salão"},
                  {"time": "21:00", "title": "Jantar com a Ana", "location": "Centro"}]
        notes = perfil_vivo.connections(NOW, agenda=agenda, match={"hm": "21:30", "team": "Palmeiras"})
        texts = [n["text"] for n in notes]
        assert texts[0] == "O aniversário da mãe é daqui a 3 dias."
        assert "O jogo do Palmeiras às 21:30 cai perto de Reunião do condomínio, às 19:30." in texts
        assert any("costuma: treina segunda e quarta às 19h" in t for t in texts)
        # a Leitura JARVIS do bom dia recebe essas observações (no máximo 3 no total)
        got = leitura.observations(NOW, agenda=agenda, pessoal=notes)
        assert [n["title"] for n in got][:1] == ["Aniversário chegando"]
        assert len(got) <= leitura.MAX_NOTES
        access.reset_for_tests(access.GUEST)
        assert perfil_vivo.connections(NOW, agenda=agenda) == []
    finally:
        access.reset_for_tests(access.LOCKED)


def test_list_pending_by_voice(real_skills):
    assert say("o que eu falei que ia fazer?").speech.startswith("Nada esquecido")
    said("preciso ligar pro dentista", days_ago=3, now=datetime.now())
    r = say("o que eu falei que ia fazer?")
    assert r.speech.startswith("Uma pendência, senhor. A mais antiga: ligar pro dentista, há 3 dias.")
    assert r.cards[0]["data"]["tag"] == "PENDÊNCIAS"


def test_visitor_cannot_list(real_skills, credentials):
    said("preciso ligar pro dentista", days_ago=3, now=datetime.now())
    access.reset_for_tests(access.GUEST)
    r = say("o que eu falei que ia fazer?")
    assert r is None or "dentista" not in (r.speech or "")
