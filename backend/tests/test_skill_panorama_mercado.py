"""V9.6.2: Skill panorama_mercado (e acompanhar_ativo). As fontes são trocadas por respostas salvas
(tests/fixtures/mercado/, gravadas da AwesomeAPI e do gráfico do Yahoo Finance): nada de internet aqui."""
import asyncio
import json
from pathlib import Path

import pytest
import requests

import skills.panorama_mercado as pm
from core import reactive_cards, runtime, session, speech, turns
from core.skills import SkillContext, executor, registry
from modules import event_log, prefs
from services import quotes

FIX = Path(__file__).parent / "fixtures" / "mercado"
_CHARTS = {"^BVSP": "bvsp.json", "^GSPC": "gspc.json", "^IXIC": "ixic.json", "MXRF11.SA": "mxrf11.json",
           "HGLG11.SA": "hglg11.json"}


def load(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def run(coro):
    return asyncio.run(coro)


class Sources:
    """Fontes falsas: o que está em `down` falha como a rede; símbolo desconhecido = 404 do Yahoo."""

    def __init__(self):
        self.down: set = set()
        self.calls: list = []

    def chart(self, symbol, timeout=6):
        self.calls.append(symbol)
        if symbol in self.down:
            raise requests.ConnectionError("sem rede")
        if symbol not in _CHARTS:
            resp = requests.Response()
            resp.status_code = 404
            raise requests.HTTPError("404", response=resp)
        return load(_CHARTS[symbol])

    def rates(self, pairs=quotes.DEFAULT_PAIRS, timeout=6):
        self.calls.append("rates")
        if "rates" in self.down:
            raise requests.Timeout("prazo")
        return load("awesome.json")


@pytest.fixture
def src(real_skills, monkeypatch):
    fake = Sources()
    monkeypatch.setattr(quotes, "fetch_chart", fake.chart)
    monkeypatch.setattr(quotes, "fetch_rates", fake.rates)
    monkeypatch.setattr(prefs, "is_silent_mode", lambda: False)
    return fake


@pytest.fixture
def stage(monkeypatch):
    """Grava o que vai para a central e o que seria falado (sem voz de verdade)."""
    log = []

    async def fake_broadcast(event):
        log.append(("event", event))

    async def fake_speak(text, release_busy=True, idle_after=True):
        log.append(("speak", text, idle_after))
        return True

    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    monkeypatch.setattr(speech, "speak", fake_speak)
    return log


def ctx(origin="voice"):
    return SkillContext(message="como está o mercado", norm="como esta o mercado", origin=origin)


# ===================================================================== frases → skill e parâmetros
@pytest.mark.parametrize("phrase, foco", [
    ("como está o mercado?", "panorama"),
    ("Jarvis, como está o mercado hoje", "panorama"),
    ("panorama do mercado", "panorama"),
    ("me dá um resumo do mercado financeiro", "panorama"),
    ("analisa o mercado financeiro", "panorama"),
    ("como está o Ibovespa?", "ibovespa"),
    ("como fechou a bolsa", "ibovespa"),
    ("como está o dólar hoje", "dolar"),
    ("como está o bitcoin", "bitcoin"),
    ("como está a Nasdaq", "exterior"),
    ("como estão meus fundos?", "ativos"),
    ("como está minha carteira", "ativos"),
    ("como está o MXRF11", "MXRF11"),
])
def test_frases_acionam_o_panorama(real_skills, phrase, foco):
    from modules.quick_replies import _norm

    hit = registry.match(_norm(phrase), phrase)
    assert hit is not None and hit[0].name == "panorama_mercado"
    assert hit[1] == {"foco": foco}


@pytest.mark.parametrize("phrase, ticker, acao", [
    ("acompanhe o MXRF11", "mxrf11", "acompanhe"),
    ("adiciona hglg11 nos meus ativos", "hglg11", "adiciona"),
    ("pare de acompanhar o MXRF11", "mxrf11", "pare de acompanhar"),
])
def test_frases_da_lista_de_ativos(real_skills, phrase, ticker, acao):
    from modules.quick_replies import _norm

    hit = registry.match(_norm(phrase), phrase)
    assert hit is not None and hit[0].name == "acompanhar_ativo"
    assert hit[1] == {"ticker": ticker, "acao": acao}


@pytest.mark.parametrize("phrase", [
    "cotação do dólar",  # continua com a função legada de câmbio
    "quanto está o dólar",
    "quanto custa o bitcoin",
    "o que falta comprar no mercado",
    "vou ao mercado amanhã",
    "adiciona leite na lista do mercado",
    "como está o tempo",
    "como estão as coisas",
])
def test_frases_que_nao_sao_do_panorama(real_skills, phrase):
    from modules.quick_replies import _norm

    hit = registry.match(_norm(phrase), phrase)
    assert hit is None or hit[0].name not in ("panorama_mercado", "acompanhar_ativo")


# ===================================================================== fala
def test_formatos_em_portugues():
    assert pm.fmt_num(176573.2, 0) == "176.573"
    assert pm.fmt_num(5.5582, 4) == "5,5582"
    assert pm.fmt_num(7297.49, 2) == "7.297,49"
    assert pm.move_words(-0.13) == "cai 0,13 por cento"
    assert pm.move_words(1.6) == "sobe 1,60 por cento"
    assert pm.move_words(0.001) == "fica estável"
    assert pm.fmt_pct(-0.13) == "−0,13%"


def test_panorama_fala_item_por_item_com_os_numeros_da_fonte(src):
    pm.save_config({"ativos": ["MXRF11", "HGLG11"], "briefing": False})
    board = pm.build_board("panorama", run(pm.collect("panorama")))
    says = [it["say"] for it in board["items"]]
    assert board["intro"] == "Panorama do mercado, senhor."
    assert says == [
        "O Ibovespa fechou em 170.703 pontos, com queda de 1,11 por cento.",
        "O dólar está em 5,66 reais e sobe 1,23 por cento.",
        "No exterior, o S e P 500 sobe 0,06 por cento, enquanto a Nasdaq sobe 0,34 por cento.",
        "O bitcoin está em 299.113 reais e cai 9,70 por cento em 24 horas.",
        "Entre os seus ativos, HGLG11 é o movimento mais relevante: cai 0,02 por cento, a 142,99 reais.",
    ]
    for text in says:  # voz curta, sem markdown e sem conselho
        assert len(text) < 160 and "*" not in text and "recomend" not in text.lower()
    ibov = board["items"][0]
    assert ibov["value"] == "170.703" and ibov["tag"] == "BOLSA" and len(ibov["series"]) > 10
    assert board["items"][2]["keys"] == ["sp500", "nasdaq"]
    assert [r["key"] for r in board["column"]] == ["ibov", "dolar", "sp500", "nasdaq", "btc", "MXRF11", "HGLG11"]
    assert board["column"][1]["value"] == "R$ 5,6601"


def test_pregao_aberto_fala_no_presente(src, monkeypatch):
    raw = load("bvsp.json")
    meta = raw["chart"]["result"][0]["meta"]
    meta["regularMarketTime"] = meta["currentTradingPeriod"]["regular"]["start"] + 3600
    item = pm.item_ibov(quotes.chart_summary(raw))
    assert item["say"] == "O Ibovespa está em 170.703 pontos e cai 1,11 por cento no dia."


def test_item_sem_dado_vira_aviso_e_nao_inventa_numero(src):
    src.down = {"^GSPC", "rates"}
    board = pm.build_board("panorama", run(pm.collect("panorama")))
    says = {it["key"]: it for it in board["items"]}
    assert says["dolar"]["ok"] is False and says["dolar"]["say"] == "Não consegui a cotação do dólar agora."
    assert says["btc"]["say"] == "Não consegui a cotação do bitcoin agora."
    assert says["exterior"]["say"] == "No exterior, a Nasdaq sobe 0,34 por cento. Não consegui o S e P 500 agora."
    assert says["dolar"]["value"] == "" and says["dolar"]["pct"] is None
    assert {r["key"] for r in board["column"]} == {"ibov", "nasdaq"}  # na tela, só o que veio da fonte


def test_resposta_torta_da_fonte_e_erro_e_nao_zero():
    with pytest.raises(ValueError):
        quotes.chart_summary({"chart": {"result": None, "error": {"code": "Not Found"}}})
    with pytest.raises(ValueError):
        quotes.chart_summary({"chart": {"result": [{"meta": {"symbol": "X"}}]}})


def test_todas_as_fontes_fora_fala_com_calma_e_registra(src, stage, monkeypatch):
    src.down = {"^BVSP", "^GSPC", "^IXIC", "rates"}
    errors = []
    monkeypatch.setattr(event_log, "add", lambda kind, msg, detail="": errors.append((kind, msg)))
    res = run(executor.execute("panorama_mercado", {"foco": "panorama"}, ctx()))
    assert res.ok is False and res.spoken is False
    assert res.speech == "Não consegui consultar o mercado agora, senhor. Tente de novo em instantes."
    assert errors and errors[0][0] == "error"
    assert not [e for e in stage if e[0] == "speak"]


def test_foco_so_consulta_o_necessario(src):
    run(pm.collect("dolar"))
    assert src.calls == ["rates"]
    src.calls.clear()
    run(pm.collect("ativo", "PETR4"))
    assert src.calls == ["PETR4.SA"]


# ===================================================================== palco + narração sincronizada
def test_narracao_avisa_a_central_antes_de_cada_fala(src, stage):
    res = run(_execute_and_wait(executor.execute("panorama_mercado", {"foco": "panorama"}, ctx())))
    assert res.ok and res.spoken is True
    assert res.speech.startswith("Panorama do mercado, senhor. O Ibovespa fechou em 170.703 pontos")
    start = _market(stage)[0]
    assert start["type"] == "market_stage" and start["phase"] == "start" and start["mode"] == "narrate"
    assert start["has_intro"] and [it["key"] for it in start["items"]] == ["ibov", "dolar", "exterior", "btc"]
    seq = [(e[1]["phase"], e[1].get("index")) if e[0] == "event" else ("speak", e[1][:12]) for e in stage
           if e[0] == "speak" or e[1].get("type") == "market_stage"]
    assert seq == [("start", None), ("step", -1), ("speak", "Panorama do "), ("step", 0), ("speak", "O Ibovespa f"),
                   ("step", 1), ("speak", "O dólar está"), ("step", 2), ("speak", "No exterior,"),
                   ("step", 3), ("speak", "O bitcoin es"), ("end", None)]
    speaks = [e for e in stage if e[0] == "speak"]
    assert [s[2] for s in speaks] == [False, False, False, False, True]  # só a última volta para "em espera"
    ids = {e[1]["id"] for e in stage if e[0] == "event" and e[1].get("type") == "market_stage"}
    assert len(ids) == 1


def test_narracao_cortada_por_pedido_novo_para_e_fecha_o_palco(src, stage, monkeypatch):
    spoken = []

    async def speak_then_new_request(text, release_busy=True, idle_after=True):
        spoken.append(text)
        session.turn_id += 1  # o usuário pediu outra coisa no meio
        return True

    monkeypatch.setattr(speech, "speak", speak_then_new_request)
    run(_execute_and_wait(executor.execute("panorama_mercado", {"foco": "panorama"}, ctx())))
    assert spoken == ["Panorama do mercado, senhor."]
    assert _market(stage)[-1]["phase"] == "end"


def test_pedido_pela_ia_nao_narra_e_entrega_os_dados(src, stage):
    res = run(_execute_and_wait(executor.execute("panorama_mercado", {"foco": "dolar"}, ctx("llm"))))
    assert res.speech == "" and res.spoken is False
    assert res.data["itens"][0]["valor"] == "R$ 5,6601"
    assert "recomendação" in res.data["aviso"]
    assert [e for e in stage if e[0] == "speak"] == []
    assert _market(stage)[0]["mode"] == "auto"


def test_caminho_rapido_mostra_o_texto_e_nao_fala_por_cima(src, stage, monkeypatch):
    async def no_cards(message, reply):
        return []

    monkeypatch.setattr(reactive_cards, "detect_reactive_cards", no_cards)
    monkeypatch.setattr(session, "busy", False)

    async def scenario():
        out = await turns.handle_turn("como está o dólar?", routine=False)
        await asyncio.sleep(0.05)
        return out

    out = run(scenario())
    assert out["response"] == "O dólar está em 5,66 reais e sobe 1,23 por cento."
    speaks = [e[1] for e in stage if e[0] == "speak"]
    assert speaks == ["O dólar está em 5,66 reais e sobe 1,23 por cento."]  # uma vez só (a da narração)
    replies = [e[1] for e in stage if e[0] == "event" and e[1].get("type") == "response"]
    assert replies and replies[-1]["cards"][0]["data"]["tag"] == "MERCADO"


def _market(stage):
    return [e[1] for e in stage if e[0] == "event" and e[1].get("type") == "market_stage"]


async def _execute_and_wait(coro):
    res = await coro
    for _ in range(20):  # a narração corre numa tarefa à parte
        await asyncio.sleep(0.01)
    return res


# ===================================================================== lista de ativos do usuário
def test_meus_fundos_sem_lista_explica_como_colocar(src):
    res = run(executor.execute("panorama_mercado", {"foco": "ativos"}, ctx()))
    assert res.speech == "O senhor ainda não tem ativos na lista. Diga, por exemplo: acompanhe o MXRF11."


def test_meus_fundos_fala_cada_um(src, stage):
    pm.save_config({"ativos": ["MXRF11", "HGLG11", "XPTO11"]})
    res = run(_execute_and_wait(executor.execute("panorama_mercado", {"foco": "ativos"}, ctx())))
    assert res.speech == ("Os seus ativos: HGLG11 cai 0,02 por cento; MXRF11 fica estável. "
                          "Não consegui XPTO11 agora.")


def test_acompanhar_e_deixar_de_acompanhar(src):
    say = lambda t, a: run(executor.execute("acompanhar_ativo", {"ticker": t, "acao": a}, ctx())).speech  # noqa: E731
    assert say("mxrf11", "acompanhe") == "Pronto, senhor. MXRF11 entrou na sua lista de ativos."
    assert pm.load_config()["ativos"] == ["MXRF11"]
    assert say("MXRF11", "adicionar") == "MXRF11 já está na sua lista, senhor."
    assert say("XPTO11", "acompanhe") == "Não encontrei XPTO11 na bolsa, senhor. Confira o código."
    src.down = {"HGLG11.SA"}
    assert say("HGLG11", "acompanhe") == "Não consegui conferir HGLG11 agora, senhor. Tente de novo em instantes."
    assert pm.load_config()["ativos"] == ["MXRF11"]  # sem conferir, não entra
    assert say("mxrf11", "pare de acompanhar") == "Pronto, deixei de acompanhar MXRF11."
    assert pm.load_config()["ativos"] == []


def test_arquivo_de_config_torto_nao_derruba(src):
    pm._PATH.write_text('{"ativos": ["mxrf11", "nao vale", 3]}', encoding="utf-8")
    assert pm.load_config() == {"ativos": ["MXRF11"], "briefing": False}


# ===================================================================== linha opcional do briefing
def test_linha_do_briefing_desligada_por_padrao(src):
    assert run(pm.briefing_line()) is None
    assert src.calls == []


def test_linha_do_briefing_ligada(src):
    pm.save_config({"ativos": [], "briefing": True})
    assert run(pm.briefing_line()) == ("No mercado, o Ibovespa fechou em 170.703 pontos, com queda de 1,11 por cento "
                                       "e o dólar está em 5,66 reais.")
