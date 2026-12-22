"""V9.6.2: Saúde do JARVIS (modules/saude.py + skills/saude_do_jarvis.py + /api/health/report + briefing).

Os registros são de exemplo, gravados aqui na pasta temporária (o conftest aponta saude.LOGS e o %LOCALAPPDATA% para
ela e troca os eventos do Windows por falsos): nada dos registros reais do PC é lido.

Cenário (relativo a "agora", 21h de hoje):
  - 6 dias atrás 06:25: entrou no Windows e nenhum gatilho foi chamado              -> ❌
  - 5 dias atrás 20:19: só a reserva foi chamada e o atalho estava desativado      -> ❌
  - 4 dias atrás 21:03: o atalho ligou; pronto 60 s depois                          -> ✅
  - 2 dias atrás 08:28: o atalho ligou; pronto 25 s depois                          -> ✅
  - hoje 19:59: a tarefa agendada ligou antes do atalho; pronto 54 s depois         -> ⚠️
  - ontem 22:00 e 22:01: o guardião religou duas vezes (uma queda); voltou às 22:02:35
  - 3 dias atrás 07:00: caiu ao ligar (faltava a biblioteca icalendar)
  - pedidos: hoje 1,2 s, 1,8 s e 9,4 s (IA); semana anterior ~1 s (ficou mais lento)
"""
import asyncio
from datetime import datetime, timedelta

import pytest

from core import runtime
from core.skills import SkillContext, executor, registry
from modules import event_log, quick_replies, saude
from modules.quick_replies import _norm
from skills import saude_do_jarvis as skill_mod

NOW = datetime.now().replace(hour=21, minute=0, second=0, microsecond=0)


def D(days_ago: int, hms: str) -> datetime:
    h, m, s = (int(x) for x in hms.split(":"))
    return (NOW - timedelta(days=days_ago)).replace(hour=h, minute=m, second=s)


def L(dt: datetime, text: str, ms: str = "123") -> str:
    return f"{dt:%Y-%m-%d %H:%M:%S},{ms} {text}"


def J(dt: datetime, text: str) -> str:
    return f"{dt:%Y-%m-%d %H:%M:%S},500 [INFO] {text}"


LOGONS = [D(6, "06:25:08"), D(5, "20:19:06"), D(4, "21:03:06"), D(2, "08:28:29"), D(0, "19:59:03")]


def ligar_lines() -> list[str]:
    return [
        L(D(5, "20:19:30"), "chamado: --logon --via run"),
        L(D(5, "20:19:30"), "Gatilho reserva chamado (24 s depois de entrar no Windows; 90 s depois de ligar o PC)."),
        L(D(5, "20:19:55"), "Gatilho reserva: o atalho do JARVIS está desativado na inicialização; não liguei."),
        L(D(4, "21:03:35"), "chamado: --logon"),
        L(D(4, "21:03:35"), "Atalho da Inicialização chamado (29 s depois de entrar no Windows; 80 s depois de ligar o PC)."),
        L(D(4, "21:03:41"), "Ligando o JARVIS (entrada no Windows)."),
        L(D(2, "08:28:41"), "Atalho da Inicialização chamado (12 s depois de entrar no Windows; 40 s depois de ligar o PC)."),
        L(D(2, "08:28:48"), "Ligando o JARVIS (entrada no Windows)."),
        L(D(2, "08:29:10"), "Gatilho reserva chamado (41 s depois de entrar no Windows; 70 s depois de ligar o PC)."),
        L(D(2, "08:29:35"), "Gatilho reserva: o JARVIS já estava ligado ou ligando."),
        L(D(0, "19:59:19"), "Tarefa agendada chamada (16 s depois de entrar no Windows; 939492 s depois de ligar o PC)."),
        L(D(0, "19:59:46"), "Atalho da Inicialização chamado (43 s depois de entrar no Windows; 939519 s depois de ligar o PC)."),
        L(D(0, "19:59:47"), "Tarefa agendada: ninguém ligou o JARVIS ao entrar no Windows; ligando por aqui."),
        L(D(0, "19:59:53"), "Ligando o JARVIS (entrada no Windows)."),
        L(D(0, "19:59:58"), "Ao entrar no Windows: abri a central."),
    ]


def lat(dt, total_ia=None, voz=1.2, skill=0.01, legado=0.04):
    parts = f"turno=3 caminho={'ia' if total_ia else 'skill'} skill={skill:.2f} legado={legado:.2f}"
    if total_ia:
        parts += f" ia_1o_token=1.80 ia={total_ia:.2f}"
    return J(dt, f"jarvis.latencia: {parts} voz={voz:.2f} (s)")


def run_lines(start: datetime, hours: float) -> list[str]:
    """Uma subida e linhas a cada 30 min até `hours` depois (o trecho no ar)."""
    out = [J(start, f"jarvis.startup: Subida do backend: pronto às {start:%H:%M:%S}; 2.3 s desde que o processo começou.")]
    t = start
    while t < start + timedelta(hours=hours):
        t += timedelta(minutes=30)
        out.append(J(t, "jarvis.music: tocando"))
    return out


def jarvis_lines() -> list[str]:
    lines = []
    for d in (12, 11, 10, 9, 8):  # semana anterior: ~1 s por pedido
        lines += [lat(D(d, "10:00:00"), voz=1.0)]
    lines += run_lines(D(4, "21:04:06"), 2)
    lines += run_lines(D(3, "09:00:00"), 1)
    lines += [lat(D(3, "09:10:00"), voz=1.6), lat(D(3, "09:20:00"), voz=1.6), lat(D(3, "09:30:00"), voz=1.6)]
    lines += run_lines(D(2, "08:28:54"), 3)
    lines += run_lines(D(1, "20:00:00"), 1.5)
    lines += run_lines(D(1, "22:02:35"), 0.5)
    lines += run_lines(D(0, "19:59:57"), 0.5)
    lines += [lat(D(0, "20:10:00"), voz=1.2), lat(D(0, "20:20:00"), voz=1.8),
              lat(D(0, "20:31:00"), total_ia=8.9, voz=9.4)]
    return sorted(lines)


GUARDIAN = [
    L(D(1, "21:50:00"), "Guardião ligado."),
    L(D(1, "22:00:10"), "O JARVIS parou de responder há 45 s; ligando de novo."),
    L(D(1, "22:01:40"), "O JARVIS parou de responder há 45 s; ligando de novo."),
]
CRASH = ["", f"===== {D(3, '07:00:00'):%Y-%m-%d %H:%M:%S} o JARVIS caiu ao ligar =====",
         "Traceback (most recent call last):", '  File "main.py", line 3, in <module>',
         "ModuleNotFoundError: No module named 'icalendar'"]


def report(**over):
    args = dict(now=NOW.timestamp(), ligar_lines=ligar_lines(), jarvis_lines=jarvis_lines(), guardian_lines=GUARDIAN,
                crash_lines=CRASH, logons=[t.timestamp() for t in LOGONS])
    args.update(over)
    return saude.build_report(**args)


@pytest.fixture
def logs(monkeypatch):
    """Os registros de exemplo gravados na pasta temporária (logs/ e %LOCALAPPDATA%), como o PC faria."""
    import os
    from pathlib import Path

    saude.LOGS.mkdir(parents=True, exist_ok=True)
    (saude.LOGS / "ligar.log").write_text("\n".join(ligar_lines()) + "\n", encoding="utf-8")
    local = Path(os.environ["LOCALAPPDATA"]) / "JARVIS" / "ligar.log"
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_text("\n".join(ligar_lines()[:6]) + "\n", encoding="utf-8")  # cópia (repetida de propósito)
    (saude.LOGS / "jarvis.log").write_text("\n".join(jarvis_lines()) + "\n", encoding="utf-8")
    (saude.LOGS / "guardiao.log").write_text("\n".join(GUARDIAN) + "\n", encoding="utf-8")
    (saude.LOGS / "backend-erro.log").write_text("\n".join(CRASH) + "\n", encoding="utf-8")
    (saude.LOGS / "subida.log").write_text("07/12/2026 19:59:47,44 inicio do Iniciar-JARVIS.bat, modo=site\n", encoding="utf-8")
    monkeypatch.setattr(saude, "windows_logons", lambda days=14: [t.timestamp() for t in LOGONS])
    monkeypatch.setattr(saude, "process_info", lambda: {})
    real_build = saude.build_report
    monkeypatch.setattr(saude, "build_report", lambda **kw: real_build(**{**kw, "now": NOW.timestamp()}))
    return saude.LOGS


def ctx(msg="como você está?", origin="voice"):
    return SkillContext(message=msg, norm=_norm(msg), origin=origin)


# ===================================================================== frases → skill e foco
@pytest.mark.parametrize("phrase, foco", [
    ("Jarvis, como você está?", "geral"),
    ("como você tá", "geral"),
    ("oi Jarvis, como vai você?", "geral"),
    ("você está bem?", "geral"),
    ("como está a sua saúde?", "geral"),
    ("saúde do JARVIS", "geral"),
    ("por que você demorou hoje?", "subida"),
    ("Jarvis, por que você demorou tanto pra ligar?", "subida"),
    ("você ligou sozinho hoje?", "subida"),
    ("você caiu essa semana?", "quedas"),
    ("quantas vezes você caiu?", "quedas"),
    ("por que você demorou pra responder?", "rapidez"),
    ("você está lento hoje", "rapidez"),
])
def test_frases_acionam_a_saude(real_skills, phrase, foco):
    hit = registry.match(_norm(phrase), phrase)
    assert hit is not None and hit[0].name == "saude_do_jarvis"
    assert hit[1] == {"foco": foco}


@pytest.mark.parametrize("phrase", [
    "como está o mercado?",
    "como está o tempo hoje",
    "como você está vendo o jogo do Palmeiras?",
    "oi tudo bem",
    "a internet caiu",
    "o site demorou demais",
    "como está o processador?",
])
def test_frases_que_nao_sao_da_saude(real_skills, phrase):
    hit = registry.match(_norm(phrase), phrase)
    assert hit is None or hit[0].name != "saude_do_jarvis"


def test_como_voce_esta_nao_e_mais_resposta_pronta_e_oi_tudo_bem_continua():
    assert quick_replies.match("Jarvis, como você está?") is None
    assert quick_replies.match("como vai você?") is None
    assert quick_replies.match("oi, tudo bem?")  # a conversa rápida de sempre segue local
    assert quick_replies.match("bom dia, tudo certo?") is None or "ajudar" in quick_replies.match("bom dia, tudo certo?")


# ===================================================================== leitura dos registros
def test_logins_quem_ligou_motivo_e_tempos():
    r = report()
    items = r["logins"]["items"]
    assert [i["status"] for i in items] == ["falhou", "falhou", "ok", "ok", "reserva"]
    assert items[0]["motivo"] == "o Windows não abriu nenhum gatilho"
    assert items[1]["motivo"] == "o atalho estava desativado na inicialização do Windows"
    assert items[2] == {**items[2], "gatilho": "atalho", "chamado_s": 29, "pronto_s": 60}
    assert items[3]["pronto_s"] == 25  # a reserva chamada depois ("já estava ligado") não vira falha
    last = items[4]
    assert last["gatilho"] == "tarefa" and last["chamado_s"] == 16 and last["pronto_s"] == 54
    assert set(last["chamados"]) == {"tarefa", "atalho"}
    lg = r["logins"]
    assert (lg["total"], lg["sozinho"], lg["reserva"], lg["falhou"]) == (5, 2, 1, 2)
    assert lg["mediana_pronto_s"] == 54 and lg["pior_pronto_s"] == 60 and lg["pior_dia"] == items[2]["dia"]


def test_entrada_vista_so_pelo_ligar_log_e_linhas_repetidas_contam_uma_vez():
    dup = ligar_lines() + ligar_lines()[3:6]  # a cópia do %LOCALAPPDATA% repete linhas
    r = report(ligar_lines=dup, logons=[])  # sem os eventos do Windows: a entrada sai do "(N s depois de entrar)"
    items = r["logins"]["items"]
    assert [i["status"] for i in items] == ["falhou", "ok", "ok", "reserva"]
    assert items[1]["at"] == D(4, "21:03:06").isoformat()


def test_quedas_religadas_e_motivo():
    na = report()["no_ar"]
    assert na["quedas"] == 2 and na["religadas"] == 2
    queda = na["lista"][-1]
    assert queda["religadas"] == 2 and queda["voltou_s"] == 55 and queda["hora"] == "22:00"
    assert na["ultima_queda"]["motivo"] == "parei de responder e o guardião me religou"
    assert not na["desistiu"]
    assert 0 < na["horas"] < 24 and na["percentual"] < 100


def test_motivo_da_queda_ao_ligar_numa_frase():
    na = report(guardian_lines=[])["no_ar"]
    assert na["quedas"] == 1
    assert na["ultima_queda"]["motivo"] == "faltava a biblioteca icalendar"
    assert "icalendar" in na["ultima_queda"]["detalhe"]
    assert saude.crash_reason("Saiu com o código 3 (porta 8000 ocupada ou erro ao abrir o servidor).") == \
        "a porta 8000 estava ocupada por outro programa"
    assert saude.crash_reason("OSError: [WinError 8] Não há recursos de memória") == "faltou memória no PC"
    assert saude.crash_reason("algo estranho") == "um erro ao ligar"


def test_guardiao_desistiu():
    lines = GUARDIAN + [L(D(1, "22:20:00"), "O JARVIS não ficou de pé depois de 4 tentativas na última hora; "
                                            "o guardião parou de religar para não travar o PC.")]
    r = report(guardian_lines=lines)
    assert r["no_ar"]["desistiu"] and r["no_ar"]["desistiu_em"].endswith("22:20")
    assert r["nivel"] == "problema"


def test_pedidos_mediana_mais_lento_e_tendencia():
    pd = report()["pedidos"]
    assert pd["hoje"] == 3 and pd["mediana_hoje_s"] == 1.8
    assert pd["mais_lento"]["s"] == 9.4 and pd["mais_lento"]["etapa"] == "ia" and pd["mais_lento"]["motivo"] == "a IA"
    assert pd["mais_lento"]["etapas"] == {"entender": 0.04, "ia": 8.86, "falar": 0.5}
    assert pd["mediana_semana_s"] == 1.6 and pd["mediana_anterior_s"] == 1.0
    assert pd["ficando_lento"] is True


def test_pouco_pedido_nao_vira_tendencia():
    lines = [ln for ln in jarvis_lines() if "latencia" not in ln or D(0, "00:00:00").strftime("%Y-%m-%d") in ln]
    pd = report(jarvis_lines=lines)["pedidos"]
    assert pd["semana"] == 3 and pd["ficando_lento"] is False


def test_registros_vazios_nao_derrubam():
    r = saude.build_report(now=NOW.timestamp())
    assert r["logins"]["total"] == 0 and r["no_ar"]["quedas"] == 0 and r["pedidos"]["semana"] == 0
    assert r["nivel"] == "ok"
    assert saude.speech_status(r).startswith("Tudo em ordem, senhor. Ainda não tenho registro")
    assert saude.briefing_line(r, NOW.date()) is None


def test_tail_lines_le_so_o_final(tmp_path):
    p = tmp_path / "grande.log"
    p.write_text("".join(f"linha {i:05d}\n" for i in range(5000)), encoding="utf-8")
    lines = saude.tail_lines(p, max_bytes=1200)
    assert lines[-1] == "linha 04999" and len(lines) < 120 and all(ln.startswith("linha ") for ln in lines)
    assert saude.tail_lines(tmp_path / "nao_existe.log") == []


# ===================================================================== voz (sempre com os números reais)
def test_falas_com_os_numeros():
    r = report()
    status = saude.speech_status(r)
    assert status.startswith("Quase tudo em ordem, senhor. Liguei sozinho em 2 de 5 entradas no Windows")
    assert "1 pela reserva ou pela tarefa" in status and "em 2 não liguei" in status
    assert "caí duas vezes em 7 dias" in status and "1,6 segundos" in status
    assert saude.speech_startup(r) == ("O Windows levou 16 segundos para me chamar e eu levei 38 segundos para ficar "
                                       "pronto, senhor. Quem me ligou foi a tarefa agendada.")
    falls = saude.speech_falls(r)
    assert falls.startswith("Duas vezes, senhor; a última") and "às 22h" in falls and "55 segundos" in falls
    speed = saude.speech_speed(r)
    assert "1,6 segundos" in speed and "9,4 segundos, às 20:31, quase todo em a IA" in speed
    assert "1,0 segundos" in speed


def test_fala_tudo_em_ordem():
    lines = ligar_lines()[3:9]
    r = report(ligar_lines=lines, logons=[D(4, "21:03:06").timestamp(), D(2, "08:28:29").timestamp()],
               guardian_lines=[], crash_lines=[], jarvis_lines=[ln for ln in jarvis_lines() if "latencia" not in ln])
    assert saude.speech_status(r) == ("Tudo em ordem, senhor. Liguei sozinho nas últimas 2 entradas no Windows e não "
                                      "caí nenhuma vez.")
    assert saude.speech_falls(r).startswith("Não, senhor. Fiquei de pé nos últimos 7 dias")


def test_skill_responde_com_cartao_e_dados(real_skills, logs):
    res = asyncio.run(executor.execute("saude_do_jarvis", {"foco": "subida"}, ctx("por que você demorou hoje?")))
    assert res.ok and "16 segundos para me chamar" in res.speech
    card = res.cards[0]["data"]
    assert card["tag"] == "🩺 SAÚDE DO JARVIS"
    rows = {r["label"]: r["value"] for r in card["rows"]}
    assert rows["Ligou com o Windows"].startswith("❌❌✅✅⚠️ 2 de 5")
    assert rows["Última subida"] == "login → pronto em 54 s"
    assert res.data["no_ar"]["quedas"] == 2 and res.data["nivel"] == "atencao"


def test_skill_falha_com_calma_e_registra(real_skills, monkeypatch, caplog):
    def boom():
        raise OSError("disco ocupado")

    monkeypatch.setattr(saude, "report", boom)
    res = asyncio.run(executor.execute("saude_do_jarvis", {}, ctx()))
    assert not res.ok and res.speech == "Não consegui ler os meus registros agora, senhor. Tente de novo em instantes."
    assert "disco ocupado" not in res.speech
    assert "não consegui montar o relatório" in caplog.text


# ===================================================================== briefing e avisos
def test_linha_do_briefing_so_quando_ha_algo_a_dizer():
    r = report()
    line = saude.briefing_line(r, NOW.date())
    assert line == ("Senhor, hoje o Windows não me abriu sozinho; liguei pela tarefa agendada, 54 segundos depois; "
                    "e os pedidos ficaram mais lentos esta semana: 1,6 segundos na mediana, contra 1,0 segundos na "
                    "anterior.")
    calm = report(jarvis_lines=[ln for ln in jarvis_lines() if "latencia" not in ln])
    assert saude.briefing_line(calm, (NOW - timedelta(days=2)).date()) is None  # dia em que o atalho ligou
    assert saude.briefing_line(calm, (NOW - timedelta(days=5)).date()) == (
        "Senhor, hoje eu não liguei sozinho com o Windows: o atalho estava desativado na inicialização do Windows.")


def test_briefing_da_manha_traz_a_linha(logs):
    from modules import briefing

    assert asyncio.run(briefing._health_note()).startswith("Senhor, hoje o Windows não me abriu sozinho")


def test_briefing_segue_sem_a_linha_se_a_leitura_falhar(monkeypatch):
    from modules import briefing

    monkeypatch.setattr(saude, "report", lambda: (_ for _ in ()).throw(OSError("sem disco")))
    assert asyncio.run(briefing._health_note()) is None


def test_aviso_de_dois_dias_sem_ligar_uma_vez_so(real_skills, logs, monkeypatch):
    sent, events = [], []

    async def fake_broadcast(event):
        events.append(event)

    monkeypatch.setattr(runtime, "notify", lambda kind, title, body, **k: sent.append((kind, title, body)))
    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    two_bad = [t.timestamp() for t in LOGONS[:2]]
    monkeypatch.setattr(saude, "windows_logons", lambda days=14: two_bad)
    real_build = saude.build_report
    # só as duas entradas que falharam (a janela termina antes do dia em que o atalho ligou)
    monkeypatch.setattr(saude, "build_report", lambda **kw: real_build(**{
        **kw, "now": D(4, "12:00:00").timestamp(), "ligar_lines": ligar_lines()[:3]}))
    asyncio.run(skill_mod._check())
    asyncio.run(skill_mod._check())
    assert len(sent) == 1
    kind, title, body = sent[0]
    assert title == "🩺 O JARVIS não ligou com o Windows"
    assert body == ("Senhor, há dois dias eu não ligo sozinho com o Windows. Motivo provável: o atalho estava "
                    "desativado na inicialização do Windows. Veja a aba Saúde da Central de Agentes.")
    assert events == [{"type": "alert", "text": body, "trigger": "saude"}]  # V9.6.3: pela central de atenção
    assert any(e["message"] == "O JARVIS não ligou com o Windows dois dias seguidos" for e in event_log.list_events())


def test_sem_aviso_quando_o_ultimo_dia_ligou(real_skills, logs, monkeypatch):
    sent = []
    monkeypatch.setattr(runtime, "notify", lambda *a, **k: sent.append(a))
    asyncio.run(skill_mod._check())
    assert sent == []
    assert saude.failed_two_days(report()) is None


def test_sinal_no_ar_e_resumo_diario(logs):
    saude.heartbeat(5, now=NOW)
    saude.heartbeat(5, now=NOW)
    data = saude._load()
    assert data["dias"][NOW.date().isoformat()]["no_ar_min"] == 10
    big = {"dias": {NOW.date().isoformat(): {"no_ar_min": 600}}}
    assert report(daily=big)["no_ar"]["horas"] >= 10  # o sinal do serviço cobre o que o log não mostra
    saude.save_daily(report(), now=NOW)
    day = saude._load()["resumos"][NOW.date().isoformat()]
    assert day["logins"] == [{"hora": "19:59", "status": "reserva", "gatilho": "tarefa"}]
    assert saude.mark_notice("nao_ligou", "x") is True and saude.mark_notice("nao_ligou", "x") is False


# ===================================================================== rota e VER REGISTROS
def test_rota_do_relatorio_e_registros(logs):
    from routes import health

    r = asyncio.run(health.jarvis_health_report(registros=True))
    assert r["logins"]["total"] == 5 and "registros" in r
    regs = r["registros"]
    assert any("Tarefa agendada: ninguém ligou" in ln for ln in regs["ligar"])
    assert len([ln for ln in regs["ligar"] if "Ligando o JARVIS" in ln]) == 3  # sem repetir a cópia do LOCALAPPDATA
    assert all("tocando" not in ln for ln in regs["jarvis"])  # só subida e latência
    assert regs["erro"] and regs["subida"]


def test_rota_com_erro_diz_com_calma(monkeypatch):
    from routes import health

    monkeypatch.setattr(saude, "report", lambda: (_ for _ in ()).throw(ValueError("x")))
    assert asyncio.run(health.jarvis_health_report()) == {"erro": "Não consegui ler os registros agora. Tente de novo em instantes."}
