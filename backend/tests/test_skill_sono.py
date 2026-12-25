"""V9.6.3: sono — horário-alvo, lembrete de dormir e registro ao acordar."""
import asyncio
from datetime import date, datetime

import pytest

from core import safe_io
from core.skills import router
from skills import sono


def say(phrase):
    return asyncio.run(router.try_fast_path(phrase))


@pytest.fixture
def sem_agenda(monkeypatch):
    from modules import alarms, calendar_hub, reminders

    monkeypatch.setattr(alarms, "list_alarms", lambda: [])
    monkeypatch.setattr(calendar_hub, "connected", lambda: False)
    monkeypatch.setattr(reminders, "get_reminders", lambda only_pending=True: [])


def test_horario_alvo():
    assert sono.horario_alvo("07:00", 8) == "22:45"
    assert sono.horario_alvo("06:30", 7.5) == "22:45"
    assert sono.horario_alvo("01:00", 8) == "16:45"


def test_acordar_pelo_despertador(monkeypatch, sem_agenda):
    from modules import alarms

    agora = datetime(2026, 12, 19, 21, 0)
    monkeypatch.setattr(alarms, "list_alarms", lambda: [{"hora": "06:15", "proximo": "2026-12-20 06:15"}])
    assert sono.acordar_em(agora, "07:00") == ("06:15", "o despertador")


def test_acordar_pelo_compromisso(monkeypatch, sem_agenda):
    from modules import reminders

    agora = datetime(2026, 12, 19, 21, 0)
    monkeypatch.setattr(reminders, "get_reminders",
                        lambda only_pending=True: [{"data_hora": "2026-12-20 08:00", "texto": "dentista"}])
    assert sono.acordar_em(agora, "07:00") == ("06:30", "dentista às 8h")
    # compromisso tarde não atrasa o acordar de costume
    monkeypatch.setattr(reminders, "get_reminders",
                        lambda only_pending=True: [{"data_hora": "2026-12-20 15:00", "texto": "reunião"}])
    assert sono.acordar_em(agora, "07:00") == ("07:00", "a hora de costume")


def test_de_madrugada_o_dia_e_hoje(monkeypatch, sem_agenda):
    from modules import alarms

    agora = datetime(2026, 12, 20, 1, 0)
    monkeypatch.setattr(alarms, "list_alarms", lambda: [{"hora": "08:00", "proximo": "2026-12-20 08:00"}])
    assert sono.acordar_em(agora, "07:00") == ("08:00", "o despertador")


def test_pergunta_horario(real_skills, sem_agenda):
    r = say("que horas devo dormir?")
    assert r.speech.startswith("Para acordar às 7h, por causa de a hora de costume, com 8 horas de sono, o ideal é "
                               "deitar às 22h45, senhor.")
    assert r.cards[0]["data"]["rows"][0] == {"label": "Deitar", "value": "22:45"}


def test_config(real_skills, sem_agenda):
    assert say("quero dormir 7 horas por noite").speech == "Combinado, senhor: 7 horas de sono por noite."
    assert say("eu costumo acordar às 6h30").speech.endswith("conto com o acordar às 6h30.")
    assert sono._load()["acordar"] == "06:30"
    assert "deitar às 23h15" in say("qual o horário ideal pra dormir hoje").speech
    assert say("liga o lembrete de dormir").speech.startswith("Lembrete de dormir ligado")
    assert sono._load()["lembrete"] is True


@pytest.mark.parametrize("frase", ["vou dormir", "hora de dormir", "boa noite jarvis vou dormir"])
def test_nao_captura_o_protocolo(real_skills, frase):
    r = say(frase)
    assert r is None or "ideal é deitar" not in (r.speech or "")


def test_registro_vai_para_o_diario_cifrado_e_a_voz_nao_repete(real_skills):
    from modules import diario_saude as ds

    for frase in ("dormi bem", "minha energia hoje é 4"):
        r = say(frase)
        assert r.speech == "Anotado no seu diário, senhor." and r.privado and not r.cards
    e = ds.ler()["days"][date.today().isoformat()]
    assert (e["sono"], e["energia"]) == ("bem", 4) and ds.registros()[0]["fonte"].startswith("o senhor me disse")
    say("dormi mal, energia 2")
    assert ds.ler()["days"][date.today().isoformat()]["sono"] == "mal"
    r = say("como foi meu sono essa semana?")
    assert r.speech == "Está na tela, senhor." and r.privado and not r.cards
    assert "Dormiu bem em 0 de 1 noite anotada" in ds.semana()


def test_registros_antigos_em_texto_puro_vao_para_o_diario(isolated_data):
    from modules import diario_saude as ds

    hoje = date.today().isoformat()
    safe_io.write_json(sono._PATH, {"horas": 7, "registros": {hoje: {"q": "otimo", "energia": 5}}})
    assert sono._load()["horas"] == 7
    assert "registros" not in safe_io.read_json(sono._PATH)
    assert ds.ler()["days"][hoje]["sono"] == "muito bem"
    assert "muito bem" not in ds._caminho().read_text(encoding="utf-8")


def test_migracao_traz_so_energia_mescla_e_nao_apaga_o_que_nao_entendeu(isolated_data):
    from datetime import timedelta

    from modules import diario_saude as ds

    hoje, ontem, antes = ((date.today() - timedelta(days=i)).isoformat() for i in range(3))
    ds.anotar_sono("mal")
    safe_io.write_json(sono._PATH, {"registros": {hoje: {"q": "bem", "energia": 4}, ontem: {"energia": 2}, antes: {"q": "estranho", "energia": 3}, "sem data": {"q": "bem"}}})
    assert sono._load()["registros"] == {antes: {"q": "estranho", "energia": 3}, "sem data": {"q": "bem"}}
    d = ds.ler()["days"]
    assert (d[hoje]["sono"], d[hoje]["energia"]) == ("mal", 4)  # o que ele já disse no diário vale mais; o que faltava entrou
    assert d[ontem]["energia"] == 2 and "sono" not in d[ontem]
    assert set(safe_io.read_json(sono._PATH)["registros"]) == {antes, "sem data"}


def test_diario_que_nao_abre_nao_perde_o_registro_antigo(monkeypatch, isolated_data):
    from modules import diario_saude as ds

    def fechado(_r):
        raise ds.DiarioFechado("outro Windows")

    monkeypatch.setattr(ds, "trazer_sono", fechado)
    antigo = {date.today().isoformat(): {"q": "bem"}}
    safe_io.write_json(sono._PATH, {"registros": antigo})
    assert sono._load()["registros"] == antigo and safe_io.read_json(sono._PATH)["registros"] == antigo


def test_lembrete_devido():
    data = {**sono.DEFAULT, "lembrete": True}
    assert sono.lembrete_devido(data, datetime(2026, 12, 19, 22, 20), "22:45", "07:00") == (
        "Senhor, para acordar às 7h com 8 horas de sono, o ideal é deitar às 22h45. Quando for, diga \"vou dormir\".")
    assert sono.lembrete_devido(data, datetime(2026, 12, 19, 21, 0), "22:45", "07:00") is None  # cedo demais
    data["avisado"] = "2026-12-19"
    assert sono.lembrete_devido(data, datetime(2026, 12, 19, 22, 20), "22:45", "07:00") is None
    assert sono.lembrete_devido({**sono.DEFAULT}, datetime(2026, 12, 19, 22, 20), "22:45", "07:00") is None


def test_servico_um_aviso_por_noite(monkeypatch):
    from core import watchers
    from skills import tempo_de_tela

    class Relogio(datetime):  # hora fixa: com a do PC, o teste falhava do minuto 50 ao 59 de cada hora
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 19, 22, 35, 20)

    monkeypatch.setattr(sono, "datetime", Relogio)
    safe_io.write_json(sono._PATH, {"lembrete": True})
    monkeypatch.setattr(sono, "acordar_em", lambda a, p: ("07:00", "teste"))
    monkeypatch.setattr(sono, "horario_alvo", lambda a, h: "22:45")
    monkeypatch.setattr(tempo_de_tela, "idle_seconds", lambda: 0.0)
    falas = []

    async def deliver(kind, text):
        falas.append(text)

    async def sleep(_s):
        raise asyncio.CancelledError

    monkeypatch.setattr(watchers, "deliver_alert", deliver)
    monkeypatch.setattr(sono.asyncio, "sleep", sleep)
    for _ in range(2):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(sono.lembrete_dormir())
    assert len(falas) == 1 and falas[0].startswith("Senhor, para acordar às 7h")
