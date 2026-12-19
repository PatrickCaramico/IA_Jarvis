"""V9.6.3: corpo em dia — remédios com "já tomei" e pausas de tela."""
import asyncio
from datetime import datetime

import pytest

from core import safe_io
from core.skills import router
from skills import remedios as rm


def say(phrase):
    return asyncio.run(router.try_fast_path(phrase))


@pytest.mark.parametrize("texto,horas", [
    ("as 8h", ["08:00"]), ("as 9 e as 21", ["09:00", "21:00"]), ("as 8 30", ["08:30"]),
    ("as 8h30 e as 20h", ["08:30", "20:00"]), ("as 25h", []),
])
def test_horas(texto, horas):
    assert rm.parse_horas(texto) == horas


@pytest.mark.parametrize("frase,esperado", [
    ("tomo losartana todo dia às 8h", {"nome": "losartana", "horas": ["08:00"]}),
    ("me lembra de tomar vitamina D todo dia às 9 e às 21", {"nome": "vitamina D", "horas": ["09:00", "21:00"]}),
    ("remédio ômega 3 todos os dias às 13h", {"nome": "ômega 3", "horas": ["13:00"]}),
])
def test_cadastro_reconhece(frase, esperado):
    assert rm.parse_cadastro(router._norm(frase), frase) == esperado


def test_cadastro_nao_pega_lembrete_comum():
    assert rm.parse_cadastro(router._norm("me lembra de tomar água às 15h"), "") is None


def _hoje(h, m=0):
    return datetime.now().replace(hour=h, minute=m, second=0, microsecond=0)


def test_tomei_e_consulta(real_skills):
    r = say("tomo losartana todo dia às 8h")
    assert r.speech == "Anotado, senhor: losartana, todo dia às 8h. Eu lembro na hora; quando tomar, diga \"já tomei\"."
    data = rm._load()
    assert rm._dose_para_marcar(data, None, _hoje(9)) is not None
    assert rm._dose_para_marcar(data, None, _hoje(15)) is None  # 7 h depois: não é "essa" dose


def test_ja_tomei_marca(real_skills, monkeypatch):
    say("tomo losartana todo dia às 8h")
    agora = datetime.now()
    hh = f"{agora.hour:02d}:{agora.minute:02d}"
    data = rm._load()
    data["remedios"][0]["horas"] = [hh]
    rm._save(data)
    assert say("já tomei").speech == f"Anotado, senhor: losartana das {rm._hora_fala(hh)} tomado."
    assert say("já tomei a losartana hoje?").speech == "Sim, senhor. Tudo tomado até agora."
    assert say("já tomei").speech == "Não há dose pendente perto deste horário, senhor."


def test_tomei_agua_nao_e_remedio(real_skills):
    say("tomo losartana todo dia às 8h")
    r = say("tomei água")
    assert r is None or "remédio" not in (r.speech or "").lower()


def test_lista(real_skills):
    say("tomo losartana todo dia às 8h")
    say("tomo vitamina D todo dia às 9 e às 21")
    assert say("quais remédios eu tomo?").speech == "Anotados: losartana às 8h e vitamina D às 9h e 21h."


def test_parar_pergunta_antes(real_skills):
    say("tomo losartana todo dia às 8h")
    assert "Diga sim" in say("para de lembrar da losartana").speech
    assert len(rm._load()["remedios"]) == 1


def test_avisos_na_hora_e_30_min_depois():
    data = rm._load()
    data["remedios"] = [{"nome": "Losartana", "horas": ["08:00"]}]
    got = rm.avisos_devidos(data, _hoje(8, 5))
    assert got == [("losartana|08:00|1", "Senhor, hora do remédio: Losartana. Quando tomar, diga \"já tomei\".")]
    data["avisados"] = {_hoje(8).date().isoformat(): ["losartana|08:00|1"]}
    assert rm.avisos_devidos(data, _hoje(8, 10)) == []
    assert rm.avisos_devidos(data, _hoje(8, 31))[0][0] == "losartana|08:00|2"
    data["tomados"] = {_hoje(8).date().isoformat(): ["losartana|08:00"]}
    assert rm.avisos_devidos(data, _hoje(8, 31)) == []


def test_pausas_liga_desliga(real_skills):
    assert say("liga as pausas de tela").speech.startswith("Pausas ligadas")
    assert rm._load()["pausas"] is True
    assert say("desliga as pausas").speech == "Pausas desligadas, senhor."


def test_uso_continuo():
    u = rm._Uso()
    t0 = 1_000_000.0
    assert u.passo(t0, 0) is False
    assert u.passo(t0 + 49 * 60, 10) is False
    assert u.passo(t0 + 50 * 60, 10) is True
    assert u.passo(t0 + 55 * 60, 10) is False       # uma vez por bloco
    assert u.passo(t0 + 60 * 60, 6 * 60) is False   # pausa de 6 min zera
    assert u.passo(t0 + 61 * 60, 0) is False


def test_servico(monkeypatch):
    from core import watchers

    agora = datetime.now()
    safe_io.write_json(rm._PATH, {"remedios": [{"nome": "Losartana", "horas": [f"{agora.hour:02d}:{agora.minute:02d}"]}]})
    falas = []

    async def deliver(kind, text):
        falas.append(text)

    async def sleep(_s):
        raise asyncio.CancelledError

    monkeypatch.setattr(watchers, "deliver_alert", deliver)
    monkeypatch.setattr(rm.asyncio, "sleep", sleep)
    for _ in range(2):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(rm.lembretes_remedios())
    assert falas == ["Senhor, hora do remédio: Losartana. Quando tomar, diga \"já tomei\"."]
