"""V9.6.2: agenda que escreve — "marca dentista quinta às 15h": frases, pergunta antes, link preenchido do Google
Agenda (iCal só lê) ou gravação direta pela API, aviso de conflito e erro honesto."""
import asyncio
from datetime import datetime

import pytest

from core.skills import registry
from modules import calendar_hub, google_calendar
from modules.quick_replies import _norm
from skills import agenda_escreve as ag

NOW = datetime(2026, 12, 9, 11, 0)  # quarta


def run(coro):
    return asyncio.run(coro)


def match(phrase):
    hit = registry.match(_norm(phrase), phrase)
    return (hit[0].name, hit[1]) if hit else (None, None)


@pytest.mark.parametrize("phrase,expected", [
    ("Marca dentista quinta às 15h", {"titulo": "Dentista", "inicio": "2026-12-10T15:00", "minutos": 60, "dia_todo": False}),
    ("Jarvis, agenda reunião com o João amanhã às 10 por 2 horas",
     {"titulo": "Reunião com o João", "inicio": "2026-12-10T10:00", "minutos": 120, "dia_todo": False}),
    ("coloca na agenda almoço com a Ana dia 20 ao meio-dia",
     {"titulo": "Almoço com a Ana", "inicio": "2026-12-20T12:00", "minutos": 60, "dia_todo": False}),
    ("marca consulta 15/12 às 9 e meia", {"titulo": "Consulta", "inicio": "2026-12-15T09:30", "minutos": 60, "dia_todo": False}),
    ("marca viagem sábado o dia todo", {"titulo": "Viagem", "inicio": "2026-12-12T00:00", "minutos": 60, "dia_todo": True}),
    ("marca call com o time hoje às 16h por 30 minutos",
     {"titulo": "Call com o time", "inicio": "2026-12-09T16:00", "minutos": 30, "dia_todo": False}),
])
def test_leitura(phrase, expected):
    assert ag.parse(_norm(phrase), phrase, now=NOW) == expected


@pytest.mark.parametrize("phrase", ["agenda de amanhã", "marca um lembrete amanhã às 9", "agenda o alarme pra 7h",
                                    "qual minha agenda", "marca dentista", "me lembra de ligar amanhã às 9",
                                    "qual minha próxima reunião", "roda o modo trabalho todo dia útil às 9h"])
def test_frases_que_nao_sao_dela(real_skills, phrase):
    assert match(phrase)[0] != "marcar_compromisso"


def test_pelo_caminho_rapido(real_skills):
    name, args = match("marca dentista quinta às 15h")
    assert name == "marcar_compromisso" and args["titulo"] == "Dentista"


def test_pergunta_antes_e_abre_o_link(real_skills, monkeypatch):
    from core import confirm, session
    from core.skills import executor, router

    monkeypatch.setattr(calendar_hub, "connected", lambda: False)
    monkeypatch.setattr(google_calendar, "can_write", lambda: False)
    opened = []

    async def fake_open(url):
        opened.append(url)

    monkeypatch.setattr(executor, "_open_on_device", fake_open)
    res = run(router.try_fast_path("marca dentista quinta às 15h"))
    assert "Marco Dentista" in res.speech and "Diga sim" in res.speech and not opened
    assert session.pending_action is not None
    reply = run(confirm.answer("sim"))
    text = reply if isinstance(reply, str) else getattr(reply, "speech", str(reply))
    assert "É só clicar em Salvar" in text
    assert opened and opened[0].startswith("https://calendar.google.com/calendar/render?action=TEMPLATE")
    assert "text=Dentista" in opened[0] and "T150000%2F" in opened[0]


def test_grava_direto_e_avisa_conflito(monkeypatch):
    monkeypatch.setattr(google_calendar, "can_write", lambda: True)
    made = []
    monkeypatch.setattr(google_calendar, "create_event", lambda t, s, e, d: made.append((t, s, e, d)) or {"id": "ev1"})
    monkeypatch.setattr(calendar_hub, "connected", lambda: True)
    monkeypatch.setattr(calendar_hub, "upcoming_events", lambda days, limit: [
        {"title": "Daily", "start": "2026-12-10T15:30:00", "end": "2026-12-10T15:45:00"},
        {"title": "Feriado", "start": "2026-12-10"},
        {"title": "Mais tarde", "start": "2026-12-10T17:00:00"}])
    res = ag.marcar_compromisso(None, "Dentista", "2026-12-10T15:00", 60)
    assert res.ok and res.data["via"] == "google" and "Marcado, senhor: Dentista" in res.speech
    assert "Atenção: bate com Daily às 15:30." in res.speech and "Mais tarde" not in res.speech
    assert made[0][0] == "Dentista" and made[0][2] == datetime(2026, 12, 10, 16, 0)


def test_google_recusa_abre_o_link(monkeypatch):
    monkeypatch.setattr(google_calendar, "can_write", lambda: True)
    monkeypatch.setattr(calendar_hub, "connected", lambda: False)

    def boom(*a):
        raise RuntimeError("403")

    monkeypatch.setattr(google_calendar, "create_event", boom)
    res = ag.marcar_compromisso(None, "Dentista", "2026-12-10T15:00", 60)
    assert not res.ok and "marcar à mão" in res.speech and res.url.startswith("https://calendar.google.com")
    assert "403" not in res.speech


def test_link_do_dia_todo():
    url = ag.template_url("Viagem", datetime(2026, 12, 12), datetime(2026, 12, 13), True)
    assert "dates=20261212%2F20261213" in url


def test_permissao_de_escrita():
    assert google_calendar.EVENTS_SCOPE in google_calendar._SCOPES
    assert "calendar.readonly" in google_calendar._SCOPES and google_calendar.TASKS_SCOPE in google_calendar._SCOPES


def test_comandos_md():
    from pathlib import Path

    doc = (Path(__file__).resolve().parents[2] / "docs" / "COMANDOS.md").read_text(encoding="utf-8").lower()
    assert "marca dentista quinta às 15h" in doc
