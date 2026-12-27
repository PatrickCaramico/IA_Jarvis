"""V9.6.5: calendário na tela: fiel à agenda, honesto quando ela não responde e sem nada do dono para a visita."""
import asyncio
from datetime import date, datetime

import pytest
import requests


from core.skills import SkillContext, executor, registry
from modules import access, calendar_hub, calendario, datas_especiais, face, google_calendar
from modules.quick_replies import _norm

ICS = b"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//t//t//PT
BEGIN:VEVENT
UID:passado
DTSTART:20261202T150000Z
DTEND:20261202T160000Z
SUMMARY:Dentista
LOCATION:Rua das Flores\\, 10
BEGIN:VALARM
TRIGGER:-PT30M
ACTION:DISPLAY
END:VALARM
END:VEVENT
BEGIN:VEVENT
UID:viagem
DTSTART;VALUE=DATE:20261230
DTEND;VALUE=DATE:20270103
SUMMARY:Viagem
END:VEVENT
BEGIN:VEVENT
UID:semanal
DTSTART:20261201T100000
DTEND:20261201T110000
RRULE:FREQ=WEEKLY;COUNT=3
SUMMARY:Academia
END:VEVENT
BEGIN:VEVENT
UID:cancelado
DTSTART:20261210T100000
STATUS:CANCELLED
SUMMARY:Cancelado
END:VEVENT
END:VCALENDAR
"""
DEZ = (date(2026, 12, 1), date(2026, 12, 31))


@pytest.fixture(autouse=True)
def agenda(monkeypatch):
    for c in (calendar_hub._cache, calendar_hub._falhou, calendar_hub._google):
        c.clear()
    monkeypatch.setattr(google_calendar, "connected", lambda: False)
    monkeypatch.setattr(calendar_hub, "ics_url", lambda: "https://exemplo.test/segredo.ics")
    rede = {"erro": None, "pedidos": 0}

    class Resposta:
        content = ICS

        def raise_for_status(self):
            return None

    def get(*a, **k):
        rede["pedidos"] += 1
        assert k.get("timeout")
        if rede["erro"]:
            raise rede["erro"]
        return Resposta()

    monkeypatch.setattr(calendar_hub.requests, "get", get)
    yield rede
    for c in (calendar_hub._cache, calendar_hub._falhou, calendar_hub._google):
        c.clear()


def titulos(d):
    return [(e["titulo"], e["de"]) for e in d["eventos"]]


def test_mes_inteiro_com_passados_repeticao_local_e_lembrete():
    d = calendario.montar(*DEZ)
    assert titulos(d) == [("Academia", "2026-12-01"), ("Dentista", "2026-12-02"), ("Academia", "2026-12-08"), ("Academia", "2026-12-15"), ("Viagem", "2026-12-30")]
    dentista, viagem = d["eventos"][1], d["eventos"][-1]
    assert dentista["local"] == "Rua das Flores, 10" and dentista["lembrete"] == 30 and dentista["inicio"]
    assert viagem["dia_todo"] and viagem["ate"] == "2027-01-02" and viagem["inicio"] == "" and viagem["lembrete"] is None  # o fim do iCal não conta
    assert d["em"] and d["erro"] == "" and d["fonte"] == "Agenda (iCal)"
    assert {"dia": "2026-12-25", "tipo": "festa", "nome": "Natal"} in d["datas"]


def test_o_que_comecou_antes_do_periodo_aparece():
    assert titulos(calendario.montar(date(2027, 1, 1), date(2027, 1, 5))) == [("Viagem", "2026-12-30")]


def test_sem_conexao_sem_copia_nao_inventa_e_nao_insiste(agenda):
    agenda["erro"] = requests.ConnectionError("https://exemplo.test/segredo.ics")
    d = calendario.montar(*DEZ)
    assert d["eventos"] == [] and d["em"] == "" and d["erro"] == "Sem conexão com a agenda agora."
    calendario.montar(*DEZ)
    assert agenda["pedidos"] == 1  # trocar de mês não espera a rede de novo
    calendario.montar(*DEZ, forcar=True)
    assert agenda["pedidos"] == 2  # o botão Atualizar tenta na hora
    assert "segredo" not in str(d)


def test_sem_conexao_com_copia_mostra_a_copia_e_a_hora_dela(agenda, monkeypatch):
    calendario.montar(*DEZ)
    url = calendar_hub.ics_url()
    quando, raw = calendar_hub._cache[url]
    calendar_hub._cache[url] = (quando - 7200, raw)
    agenda["erro"] = requests.Timeout()
    d = calendario.montar(*DEZ)
    assert len(d["eventos"]) == 5 and "demorou" in d["erro"]
    assert d["em"] == datetime.fromtimestamp(quando - 7200).isoformat(timespec="minutes")


def test_acesso_recusado_diz_para_conectar_de_novo(agenda):
    resposta = requests.Response()
    resposta.status_code = 404
    agenda["erro"] = requests.HTTPError(response=resposta)
    assert "Conecte de novo" in calendario.montar(*DEZ)["erro"]


def test_desconectada_diz_e_ainda_mostra_as_festas(monkeypatch):
    monkeypatch.setattr(calendar_hub, "ics_url", lambda: "")
    d = calendario.montar(*DEZ)
    assert not d["conectado"] and "não está conectado" in d["aviso"] and d["datas"]


@pytest.mark.parametrize("quem", ["familia", "visita"])
def test_visita_ve_so_as_festas(monkeypatch, agenda, quem):
    datas_especiais.marcar(date(2026, 12, 10), "Formatura")
    monkeypatch.setattr(access, "familia", lambda: "ligada" if quem == "familia" else "")
    monkeypatch.setattr(access, "is_restricted", lambda: quem == "visita")
    d = calendario.montar(*DEZ)
    assert d["reservado"] and d["eventos"] == [] and {x["tipo"] for x in d["datas"]} == {"festa"}
    assert agenda["pedidos"] == 0
    assert not any(p in str(d) for p in ("Dentista", "Formatura", "Flores", "iCal"))


def test_aniversario_sem_nome_fora_do_pc(monkeypatch):
    monkeypatch.setattr(datas_especiais, "no_periodo", lambda *a: {date(2026, 12, 5): [{"tipo": "aniversario", "nome": "Aniversário da Ana", "geral": "aniversário"}]})
    assert calendario.montar(*DEZ)["datas"][0]["nome"] == "Aniversário da Ana"
    assert calendario.montar(*DEZ, remoto=True)["datas"][0]["nome"] == "aniversário"


def test_rotas_fechadas_com_a_central_bloqueada(monkeypatch):
    monkeypatch.setattr(face, "has_profile", lambda: True)
    access.reset_for_tests(access.LOCKED)
    for metodo, rota in (("GET", "/api/calendario"), ("POST", "/api/calendario/preparar")):
        assert not access.is_allowed(metodo, rota, access.LOCKED) and not access.is_allowed(metodo, rota, access.GUEST)


def test_periodo_grande_demais_e_recusado():
    with pytest.raises(ValueError):
        calendario.montar(date(2026, 1, 1), date(2026, 12, 31))


def test_preparar_so_monta_a_previa_e_avisa_o_choque(monkeypatch):
    monkeypatch.setattr(google_calendar, "create_event", lambda *a, **k: pytest.fail("não pode gravar"))
    p = calendario.preparar("Almoço", date(2026, 12, 8), "10:30", 60, "Rua A")
    assert p["choque"] == ["Academia às 10:00"] and p["url"].startswith("https://calendar.google.com/calendar/render?") and "location=Rua+A" in p["url"]
    assert "20261208T103000" in p["url"]
    assert "dates=20261208%2F20261209" in calendario.preparar("Folga", date(2026, 12, 8))["url"]
    with pytest.raises(ValueError):
        calendario.preparar("   ", date(2026, 12, 8))


def test_pela_api_do_google_le_paginas_e_lembrete_padrao(monkeypatch):
    paginas = [{"items": [{"id": "a", "summary": "Reunião", "start": {"dateTime": "2026-12-03T10:00:00-03:00"}, "end": {"dateTime": "2026-12-03T11:00:00-03:00"},
                           "reminders": {"useDefault": True}, "htmlLink": "https://www.google.com/x"}], "defaultReminders": [{"method": "popup", "minutes": 10}], "nextPageToken": "2"},
               {"items": [{"id": "b", "summary": "Férias", "start": {"date": "2026-12-20"}, "end": {"date": "2026-12-22"}, "reminders": {"useDefault": False}},
                          {"id": "c", "status": "cancelled", "start": {"date": "2026-12-20"}}]}]

    class R:
        status_code = 200

        def __init__(self, d):
            self.d = d

        def raise_for_status(self):
            return None

        def json(self):
            return self.d

    monkeypatch.setattr(google_calendar, "connected", lambda: True)
    monkeypatch.setattr(google_calendar, "_access_token", lambda: "t")
    monkeypatch.setattr(google_calendar.requests, "get", lambda *a, **k: R(paginas[1 if k["params"].get("pageToken") else 0]))
    d = calendario.montar(*DEZ)
    assert [(e["titulo"], e["lembrete"], e["ate"]) for e in d["eventos"]] == [("Reunião", 10, "2026-12-03"), ("Férias", None, "2026-12-21")]


@pytest.mark.parametrize("frase,args", [
    ("abre o calendário", {"vista": "mes"}), ("Jarvis, mostra meu calendário", {"vista": "mes"}), ("calendário da semana", {"vista": "semana"}),
    ("mostra o calendário deste mês", {"vista": "mes"}), ("abre o calendário do Google", {"vista": "mes"}),
    ("calendário do dia 25/12/2026", {"vista": "dia", "dia": "2026-12-25"}), ("mostra o dia 10 de janeiro de 2027 no calendário", {"vista": "dia", "dia": "2027-01-10"}),
])
def test_frases(real_skills, frase, args):
    skill, achou = registry.match(_norm(frase), frase)
    assert skill.name == "calendario_abrir" and achou == args


@pytest.mark.parametrize("frase", ["calendário do brasileirão", "calendário de vacinas", "o que tenho hoje", "minha agenda", "calendário de postagens", "marca dentista quinta às 15h"])
def test_frases_que_nao_sao_dela(real_skills, frase):
    achou = registry.match(_norm(frase), frase)
    assert not achou or achou[0].name != "calendario_abrir"


def test_abre_no_aparelho_que_pediu_sem_ler_compromisso(real_skills, monkeypatch):
    enviados = []

    async def fake(self, msg):
        enviados.append(msg)

    monkeypatch.setattr(SkillContext, "broadcast", fake)
    r = asyncio.run(executor.execute("calendario_abrir", {"vista": "semana"}, SkillContext(message="", norm="", device="tela-1")))
    assert r.speech == "Está na tela, senhor."
    assert enviados == [{"type": "open_panel", "panel": "calendario", "vista": "semana", "dia": "", "client_id": "tela-1"}]


# ------------------------------------------------------------------ revisão do #267
@pytest.mark.parametrize("frase,dia", [("calendário do dia 10 de janeiro", "2027-01-10"), ("mostra o dia 10/01 no calendário", "2027-01-10"), ("calendário do dia 20 de dezembro", "2026-12-20"),
                                       ("calendário do dia 10 de janeiro de 2026", "2026-01-10"), ("calendário do dia 10/01/2026", "2026-01-10")])
def test_data_sem_ano_abre_a_proxima_e_com_ano_vale_o_ano(real_skills, monkeypatch, frase, dia):
    from skills import calendario as skill
    from skills import datas

    class Hoje(date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 25)

    monkeypatch.setattr(skill, "date", Hoje)
    monkeypatch.setattr(datas, "_today", lambda: date(2026, 12, 25))
    assert registry.match(_norm(frase), frase)[1] == {"vista": "dia", "dia": dia}


def test_previa_diz_quando_nao_conferiu_o_choque(monkeypatch, agenda):
    dia = date(2026, 12, 8)
    assert calendario.preparar("Almoço", dia, "15:00")["sem_conferir"] == ""
    assert "não consegui conferir choque" in calendario.preparar("Folga", dia)["sem_conferir"]
    p = calendario.preparar("Almoço", date(2026, 12, 31), "15:00")  # a viagem ocupa o dia todo
    assert p["choque"] == [] and "o dia todo: Viagem" in p["sem_conferir"]
    calendar_hub._cache.clear()
    agenda["erro"] = requests.ConnectionError()
    assert calendario.preparar("Almoço", dia, "10:30")["sem_conferir"] == "Não consegui conferir choque. Sem conexão com a agenda agora."
    monkeypatch.setattr(calendar_hub, "ics_url", lambda: "")
    assert "não está conectado: não consegui conferir choque" in calendario.preparar("Almoço", dia, "10:30")["sem_conferir"]


def test_agenda_cortada_diz_ate_onde_leu(monkeypatch):
    class R:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"items": [{"id": "a", "summary": "x", "start": {"dateTime": "2026-12-10T10:00:00-03:00"}, "end": {"dateTime": "2026-12-10T11:00:00-03:00"}}], "nextPageToken": "mais"}

    monkeypatch.setattr(google_calendar, "connected", lambda: True)
    monkeypatch.setattr(google_calendar, "_access_token", lambda: "t")
    monkeypatch.setattr(google_calendar.requests, "get", lambda *a, **k: R())
    d = calendario.montar(*DEZ)
    assert d["cobre"] == {"de": "2026-12-01", "hora": "", "ate": "2026-12-09"} and d["nota"] == calendario.NOTA_GOOGLE


def test_diz_qual_agenda_le():
    d = calendario.montar(*DEZ)
    assert d["nota"] == calendario.NOTA_ICAL and d["cobre"] is None


@pytest.mark.parametrize("estado", ["bloqueada", "familia"])
def test_por_voz_bloqueada_nao_diz_que_esta_na_tela(real_skills, monkeypatch, estado):
    from core import runtime, session, speech, turns

    enviados = []

    async def mostra(ev):
        enviados.append(ev)

    async def fala(*a, **k):
        return True

    monkeypatch.setattr(runtime.manager, "broadcast", mostra)
    monkeypatch.setattr(speech, "speak", fala)
    monkeypatch.setattr(face, "has_profile", lambda: True)
    if estado == "bloqueada":
        access.reset_for_tests(access.LOCKED)
    else:
        monkeypatch.setattr(access, "familia", lambda: "ligada")
        monkeypatch.setattr(access, "is_restricted", lambda: True)
    session.busy = False
    r = asyncio.run(turns.handle_turn("abre o calendário", routine=False))
    assert "Está na tela" not in r["response"] and not any(e.get("type") == "open_panel" for e in enviados)


def test_festas_iguais_as_da_tela():
    import json
    from pathlib import Path

    casos = json.loads((Path(__file__).parent / "dados" / "festas_do_ano.json").read_text(encoding="utf-8"))
    for ano, festas in casos.items():
        assert {d.isoformat(): n for d, n in datas_especiais.festas_do_ano(int(ano)).items()} == festas


# ------------------------------------------------------------------ revisão do #269
def _evento(titulo, de, ate, dia_todo=False):
    ini, fim = datetime.fromisoformat(de), datetime.fromisoformat(ate)
    return calendar_hub._do_periodo(titulo, titulo, ini, fim, dia_todo, "", None)  # noqa: SLF001


def _le(monkeypatch, *eventos, cobre_ate=""):
    pedidos = []

    def periodo(de, ate, forcar=False):
        pedidos.append((de, ate))
        return {"eventos": list(eventos), "em": 1.0, "erro": "", "cobre_ate": cobre_ate}

    monkeypatch.setattr(calendar_hub, "periodo", periodo)
    return pedidos


def test_corte_sem_nenhum_evento_aproveitavel_nao_diz_que_leu_tudo(monkeypatch):
    monkeypatch.setattr(google_calendar, "connected", lambda: True)
    monkeypatch.setattr(google_calendar, "events_between", lambda de, ate: ([], False))
    d = calendario.montar(*DEZ)
    assert d["eventos"] == [] and d["cobre"] == {"de": "2026-12-01", "hora": "", "ate": "2026-11-30"}


def test_choque_ve_o_dia_todo_do_dia_em_que_o_compromisso_termina(monkeypatch):
    _le(monkeypatch, _evento("Feriado", "2026-12-11", "2026-12-12", True))
    assert "o dia todo: Feriado" in calendario.preparar("Festa", date(2026, 12, 10), "22:00", 240)["sem_conferir"]
    assert calendario.preparar("Jantar", date(2026, 12, 10), "22:00", 120)["sem_conferir"] == ""  # acaba à meia-noite em ponto


def test_corte_so_avisa_se_cair_antes_do_ultimo_dia_que_interessa(monkeypatch):
    pedidos = _le(monkeypatch, cobre_ate="2026-12-10")
    assert calendario.preparar("Almoço", date(2026, 12, 10), "12:00")["sem_conferir"] == ""
    assert calendario.preparar("Jantar", date(2026, 12, 10), "22:00", 120)["sem_conferir"] == "" and pedidos[-1][1] == date(2026, 12, 10)
    assert "Não consegui conferir" in calendario.preparar("Festa", date(2026, 12, 10), "22:00", 240)["sem_conferir"]


def test_choque_com_o_que_acaba_a_meia_noite(monkeypatch):
    _le(monkeypatch, _evento("Show", "2026-12-10T20:00", "2026-12-11T00:00"))
    assert calendario.preparar("Jantar", date(2026, 12, 10), "23:00")["choque"] == ["Show às 20:00"]


@pytest.mark.parametrize("frase,dia", [("calendário do dia 29 de fevereiro", "2028-02-29"), ("calendário do dia 29/02", "2028-02-29"), ("calendário do dia 29 de fevereiro de 2024", "2024-02-29")])
def test_29_de_fevereiro_sem_ano_abre_o_proximo(real_skills, monkeypatch, frase, dia):
    from skills import datas

    monkeypatch.setattr(datas, "_today", lambda: date(2026, 12, 25))
    assert registry.match(_norm(frase), frase)[1] == {"vista": "dia", "dia": dia}


def test_data_que_nao_existe_continua_sem_data():
    from skills.datas import parse_date

    assert parse_date("31 de fevereiro") is None and parse_date("29 de fevereiro de 2026") is None
    assert parse_date("29 de fevereiro", date(2026, 12, 25), "past")[0] == date(2024, 2, 29)


# ------------------------------------------------------------------ revisão do #271
def test_meia_noite_a_meia_noite_e_24_horas_e_o_instante_nao(monkeypatch):
    _le(monkeypatch, _evento("Plantão", "2026-12-10T00:00", "2026-12-11T00:00"))
    assert calendario.preparar("Jantar", date(2026, 12, 10), "20:00")["choque"] == ["Plantão às 00:00"]
    _le(monkeypatch, _evento("Aviso", "2026-12-10T00:00", "2026-12-10T00:00"))
    assert calendario.preparar("Jantar", date(2026, 12, 10), "20:00")["choque"] == []
    assert calendario.preparar("Virada", date(2026, 12, 10), "00:00")["choque"] == ["Aviso às 00:00"]


def _nuvem_le(monkeypatch, agora, *eventos):
    """O caminho de verdade: endereço iCal -> calendar_hub.periodo -> o que vai para a nuvem."""
    from modules import cloud_sync

    corpo = "".join(f"BEGIN:VEVENT\r\nUID:{i}\r\nSUMMARY:{t}\r\n{linhas}\r\nEND:VEVENT\r\n" for i, (t, linhas) in enumerate(eventos))
    monkeypatch.setattr(calendar_hub, "_fetch", lambda url, force=False: calendar_hub._cache.__setitem__(url, (agora.timestamp(), f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\n{corpo}END:VCALENDAR\r\n".encode())))  # noqa: SLF001
    monkeypatch.setattr("time.time", lambda: agora.timestamp())
    monkeypatch.setattr(cloud_sync, "_agenda_cache", {"at": 0.0, "items": []})
    return [(e["titulo"], e["inicio"], e["ate"], e["fim"]) for e in cloud_sync._agenda()]  # noqa: SLF001


def test_ical_de_verdade_viagem_em_andamento_vai_para_a_nuvem(monkeypatch):
    agenda = _nuvem_le(monkeypatch, datetime(2026, 12, 29, 1, 0),
                       ("Viagem", "DTSTART;VALUE=DATE:20261227\r\nDTEND;VALUE=DATE:20261231"), ("Festa", "DTSTART:20261228T220000\r\nDTEND:20261229T020000"),
                       ("Ontem", "DTSTART:20261228T100000\r\nDTEND:20261228T110000"))
    assert agenda == [("Viagem", "2026-12-27", "2026-12-30", ""), ("Festa", "2026-12-28T22:00:00", "2026-12-29", "02:00")]


def test_sem_hora_de_fim_continua_na_nuvem_ate_o_fim_do_dia(monkeypatch):
    sem_fim = ("Mutirão", "DTSTART:20261229T070000")
    assert _nuvem_le(monkeypatch, datetime(2026, 12, 29, 8, 0), sem_fim) == [("Mutirão", "2026-12-29T07:00:00", "2026-12-29", "")]
    assert _nuvem_le(monkeypatch, datetime(2026, 12, 30, 0, 5), sem_fim) == []


def test_o_que_foi_so_um_instante_sai_da_nuvem_depois_dele(monkeypatch):
    instante = ("Aviso", "DTSTART:20261229T000000\r\nDTEND:20261229T000000")
    assert _nuvem_le(monkeypatch, datetime(2026, 12, 28, 8, 0), instante) == [("Aviso", "2026-12-29T00:00:00", "2026-12-29", "")]
    assert _nuvem_le(monkeypatch, datetime(2026, 12, 29, 8, 0), instante) == []


def test_visao_do_dia_mostra_o_que_veio_da_vespera():
    raw = b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:f\r\nSUMMARY:Festa\r\nDTSTART:20261228T220000\r\nDTEND:20261229T020000\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    calendar_hub._cache["https://exemplo.test/segredo.ics"] = (__import__("time").time(), raw)  # noqa: SLF001
    titulos = lambda d: [e["titulo"] for e in calendario.montar(d, d)["eventos"]]  # noqa: E731
    assert [titulos(date(2026, 12, d)) for d in (27, 28, 29, 30)] == [[], ["Festa"], ["Festa"], []]
