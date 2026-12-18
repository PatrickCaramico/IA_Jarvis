"""V9.6.2: saindo de casa / chegando — checklist com guarda-chuva quando vai chover, próximo compromisso, pausa e
bloqueio na saída; resumo e "volto a música?" na chegada; checklist editável por voz."""
import asyncio
import time
from datetime import datetime, timedelta

import pytest

from core import confirm, runtime
from core.skills import registry
from core.skills.base import SkillContext
from modules import calendar_hub, prefs, protocols, spotify, system_control, tools
from modules.quick_replies import _norm
from skills import saindo_chegando as sc

SNAP = {"track_uri": "spotify:track:1", "context_uri": "", "position_ms": 61000, "title": "Lofi", "artist": "X"}


def match(phrase):
    hit = registry.match(_norm(phrase), phrase)
    return (hit[0].name, hit[1]) if hit else (None, None)


def run_skill(name, **args):
    from core.skills import executor

    return asyncio.run(executor.execute(name, args, SkillContext(message="teste", norm="teste", origin="teste")))


@pytest.fixture
def pc(monkeypatch):
    """Clima, agenda, Spotify e o bloqueio do Windows trocados por falsos."""
    state = {"chuva": 10, "tocando": SNAP, "pausou": 0, "travou": 0, "retomou": None, "eventos": []}
    monkeypatch.setattr(tools, "_fetch_weather", lambda city: {"data": {
        "current": {"temperature_2m": 21, "weather_code": 3},
        "daily": {"precipitation_probability_max": [state["chuva"]], "temperature_2m_min": [17], "temperature_2m_max": [25]}}})
    monkeypatch.setattr(calendar_hub, "connected", lambda: True)
    monkeypatch.setattr(calendar_hub, "upcoming_events", lambda days=1, limit=8: state["eventos"])
    monkeypatch.setattr(spotify, "connected", lambda: True)
    monkeypatch.setattr(spotify, "playback_snapshot", lambda: state["tocando"])
    monkeypatch.setattr(spotify, "pause", lambda: state.__setitem__("pausou", state["pausou"] + 1))
    monkeypatch.setattr(spotify, "resume_snapshot", lambda snap: state.__setitem__("retomou", snap))
    monkeypatch.setattr(system_control, "_lock_screen", lambda: state.__setitem__("travou", state["travou"] + 1))
    monkeypatch.setattr(sc, "TRAVA_ATRASO_S", 0)
    tracked = []
    monkeypatch.setattr(runtime, "track", lambda coro: tracked.append(coro))
    state["tracked"] = tracked
    from core import session

    session.pending_action = None
    yield state
    for coro in tracked:
        coro.close()


@pytest.mark.parametrize("phrase,name,args", [
    ("Jarvis, tô saindo", "saindo_de_casa", {}),
    ("estou saindo de casa", "saindo_de_casa", {}),
    ("vou sair", "saindo_de_casa", {}),
    ("cheguei", "cheguei_em_casa", {}),
    ("Jarvis, cheguei em casa", "cheguei_em_casa", {}),
    ("voltei", "cheguei_em_casa", {}),
    ("tô em casa", "cheguei_em_casa", {}),
    ("adiciona o fone no checklist de saída", "checklist_de_saida", {"acao": "adicionar", "item": "fone"}),
    ("tira a carteira do checklist de saída", "checklist_de_saida", {"acao": "tirar", "item": "carteira"}),
    ("qual é o meu checklist de saída", "checklist_de_saida", {"acao": "ver"}),
])
def test_frases(real_skills, phrase, name, args):
    assert match(phrase) == (name, args)


@pytest.mark.parametrize("phrase", ["vou sair do jogo", "saindo do modo foco", "cheguei no trabalho", "voltei a jogar",
                                    "modo saindo", "protocolo saindo", "estou em casa de praia"])
def test_frases_que_nao_sao_dela(real_skills, phrase):
    assert match(phrase)[0] not in {"saindo_de_casa", "cheguei_em_casa", "checklist_de_saida"}


def test_protocolo_personalizado_continua_valendo(real_skills):
    custom = {**protocols.DEFAULT_PROTOCOLS, "saindo": {"label": "Saindo de casa", "aliases": ["estou saindo"],
                                                         "steps": [{"action": "say", "value": "Tchau."}]}}
    prefs.update({"protocols": custom})
    assert match("estou saindo")[0] is None  # segue para o protocolo do senhor


def test_saida_checklist_compromisso_musica_e_bloqueio(real_skills, pc, monkeypatch):
    agora = datetime(2026, 12, 17, 14, 0)  # hora fixa: perto da meia-noite, "daqui a 1 hora" já seria amanhã
    monkeypatch.setattr(sc, "_agora", lambda: agora)
    pc["eventos"] = [{"title": "Dentista", "start": (agora + timedelta(hours=1)).isoformat()},
                     {"title": "Amanhã cedo", "start": (agora + timedelta(hours=20)).isoformat()}]
    r = run_skill("saindo_de_casa")
    assert r.ok
    assert r.speech.startswith("Antes de sair, senhor: chaves, carteira e celular.")
    assert "Próximo compromisso: Dentista, às 15:00." in r.speech and "Pausei a música e vou bloquear o computador" in r.speech
    assert "guarda-chuva" not in r.speech  # 10% de chuva
    assert pc["pausou"] == 1 and sc._load()["musica"] == SNAP  # noqa: SLF001
    rows = {row["label"]: row["value"] for row in r.cards[0]["data"]["rows"]}
    assert "🌦 Clima" in rows and rows["📅 A seguir"].startswith("Dentista")
    asyncio.run(pc["tracked"].pop())  # o bloqueio vem depois da fala
    assert pc["travou"] == 1


def test_guarda_chuva_entra_quando_vai_chover(real_skills, pc):
    pc["chuva"] = 80
    pc["tocando"] = None
    r = run_skill("saindo_de_casa")
    assert "chaves, carteira, celular e guarda-chuva, a chance de chuva hoje é de 80%." in r.speech
    assert r.speech.endswith("Vou bloquear o computador. Até mais.") and pc["pausou"] == 0


def test_saida_sem_clima_e_sem_agenda_nao_quebra(real_skills, pc, monkeypatch):
    def boom(*_a, **_k):
        raise OSError("sem internet")

    monkeypatch.setattr(tools, "_fetch_weather", boom)
    monkeypatch.setattr(calendar_hub, "upcoming_events", boom)
    r = run_skill("saindo_de_casa")
    assert r.ok and r.speech.startswith("Antes de sair, senhor: chaves, carteira e celular.")


def test_chegada_resume_e_oferece_a_musica(real_skills, pc):
    sc._save({"saiu_em": time.time() - 3600, "musica": SNAP})  # noqa: SLF001
    r = run_skill("cheguei_em_casa")
    assert r.speech.startswith("Bem-vindo de volta, senhor.")
    assert r.speech.endswith("Quer que eu volte a música de onde parou?")
    assert r.cards[0]["data"]["tag"] == "BEM-VINDO DE VOLTA" and r.cards[0]["data"]["source"].startswith("fora por")
    pend = confirm.pending()
    assert pend and pend["data"]["name"] == "voltar_musica_da_saida"
    from core import session

    session.pending_action = None
    r2 = run_skill("voltar_musica_da_saida")
    assert pc["retomou"] == SNAP and r2.speech == "Pronto, senhor. A música voltou de onde parou."
    assert "saiu_em" not in sc._load()  # noqa: SLF001


def test_chegada_sem_musica_nao_pergunta(real_skills, pc):
    r = run_skill("cheguei_em_casa")
    assert "Quer que eu volte a música" not in r.speech
    assert r.speech.startswith("Bem-vindo de volta, senhor.")


def test_checklist_por_voz(real_skills):
    assert run_skill("checklist_de_saida", acao="adicionar", item="fone").speech == \
        "Pronto, senhor. Fone entrou no checklist de saída."
    assert sc.checklist() == ["chaves", "carteira", "celular", "fone"]
    assert "já está" in run_skill("checklist_de_saida", acao="adicionar", item="Fone").speech
    assert run_skill("checklist_de_saida", acao="tirar", item="carteira").speech == \
        "Pronto, senhor. Tirei carteira do checklist de saída."
    assert run_skill("checklist_de_saida", acao="ver").speech == "No checklist de saída: chaves, celular e fone."
    assert "não está" in run_skill("checklist_de_saida", acao="tirar", item="crachá").speech
