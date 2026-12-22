"""V9.6.2: rotinas por voz — criar, ver, listar, agendar, apagar (com "sim") e rodar sozinha no horário; o passo
"command" (pedido comum dentro da rotina) e as travas (rotina não chama rotina; skill crítica não roda na rotina)."""
import asyncio
from datetime import datetime

import pytest

from core.skills import registry
from core.skills.base import SkillResult
from modules import prefs, protocols
from modules.quick_replies import _norm
from skills import rotinas


def run(coro):
    return asyncio.run(coro)


def match(phrase):
    hit = registry.match(_norm(phrase), phrase)
    return (hit[0].name, hit[1]) if hit else (None, None)


def say(phrase):
    from core.skills import router

    return run(router.try_fast_path(phrase))


@pytest.mark.parametrize("phrase,name,args", [
    ("Jarvis, cria uma rotina estudo: abre o Notion, toca lofi no YouTube e foco de 25 minutos", "criar_rotina",
     {"nome": "estudo", "passos": "abre o notion, toca lofi no youtube e foco de 25 minutos"}),
    ("monta um modo leitura com silêncio e volume em 20", "criar_rotina", {"nome": "leitura", "passos": "silencio e volume em 20"}),
    ("o que faz a rotina estudo?", "ver_rotina", {"nome": "estudo"}),
    ("quais são minhas rotinas?", "listar_rotinas", {}),
    ("apaga a rotina estudo", "apagar_rotina", {"nome": "estudo"}),
    ("roda o modo trabalho todo dia útil às 9h", "agendar_rotina", {"nome": "trabalho", "dias": [0, 1, 2, 3, 4], "hora": "09:00"}),
    ("ativa a rotina estudo toda segunda e quarta às 19 30", "agendar_rotina", {"nome": "estudo", "dias": [0, 2], "hora": "19:30"}),
    ("roda o modo dormir todo dia às 11 da noite", "agendar_rotina", {"nome": "dormir", "dias": list(range(7)), "hora": "23:00"}),
    ("tira o horário da rotina trabalho", "agendar_rotina", {"nome": "trabalho", "tirar": True}),
], ids=lambda v: v if isinstance(v, str) else "")
def test_frases_viram_a_skill_certa(real_skills, phrase, name, args):
    assert match(phrase) == (name, args)


@pytest.mark.parametrize("phrase", [
    "modo trabalho", "protocolo gravação", "vou dormir", "estou saindo", "ativa o modo foco",
    "quais são meus protocolos", "cria um lembrete para amanhã", "roda o modo trabalho",
    "cria uma tarefa comprar pão", "apaga o lembrete do dentista",
])
def test_frases_legadas_nao_sao_capturadas(real_skills, phrase):
    assert match(phrase)[0] not in {"criar_rotina", "ver_rotina", "listar_rotinas", "apagar_rotina", "agendar_rotina"}


def test_passos_da_frase():
    pieces = rotinas.split_steps("abre o notion, toca lofi no youtube e foco de 25 minutos e depois fala bom estudo")
    steps = [rotinas.step_for(p) for p in pieces]
    assert steps == [{"action": "command", "value": "abre o notion"},
                     {"action": "command", "value": "toca lofi no youtube"},
                     {"action": "focus", "value": 25},
                     {"action": "say", "value": "bom estudo"}]
    assert rotinas.split_steps("compra arroz e feijao") == ["compra arroz e feijao"]  # "e" sem verbo não separa
    assert rotinas.step_for("pausa a musica") == {"action": "pause_music", "value": None}
    assert rotinas.step_for("bloqueia o computador") == {"action": "lock_pc", "value": None}
    assert rotinas.step_for("fala o clima") == {"action": "weather_now", "value": None}
    assert rotinas.step_for("desliga o silencio") == {"action": "silent", "value": False}


def test_criar_ver_agendar_listar_e_refazer(real_skills):
    res = say("cria uma rotina estudo: abre o Notion, toca lofi no YouTube e foco de 25 minutos")
    assert res.ok and "Rotina Estudo criada" in res.speech and "modo estudo" in res.speech
    saved = prefs.get_all()["protocols"]
    assert "trabalho" in saved and "dormir" in saved  # os exemplos viram do usuário, não somem
    assert saved["estudo"]["steps"][2] == {"action": "focus", "value": 25}
    assert protocols.validate(saved) is None

    res = say("roda o modo estudo de segunda a sexta às 7 e 15")
    assert res.pending and "de segunda a sexta às 7h15" in res.speech  # nova: grava só depois do sim da prévia
    from core import confirm

    run(confirm.answer("sim"))
    assert prefs.get_all()["protocols"]["estudo"]["schedule"] == {"days": [0, 1, 2, 3, 4], "time": "07:15"}

    res = say("o que faz a rotina estudo?")
    assert "abre o notion" in res.speech and "foco de 25 minutos" in res.speech and "Roda sozinha" in res.speech
    assert "Estudo (de segunda a sexta às 7h15)" in say("quais são minhas rotinas?").speech

    res = say("cria uma rotina estudo: volume em 10")  # refaz, mantém o horário
    assert "refeita" in res.speech
    entry = prefs.get_all()["protocols"]["estudo"]
    assert entry["steps"] == [{"action": "volume", "value": 10}] and entry["schedule"]["time"] == "07:15"

    assert "não roda mais sozinha" in say("tira o horário da rotina estudo").speech
    assert "schedule" not in prefs.get_all()["protocols"]["estudo"]


def test_agendar_rotina_que_nao_existe(real_skills):
    res = say("roda o modo inexistente todo dia às 9h")
    assert not res.ok and "Não tenho uma rotina inexistente" in res.speech


def test_apagar_pede_sim(real_skills):
    from core import confirm, session

    say("cria uma rotina estudo: volume em 10")
    res = say("apaga a rotina estudo")
    assert "Diga sim" in res.speech and "estudo" in prefs.get_all()["protocols"]
    assert session.pending_action is not None
    reply = run(confirm.answer("sim"))
    text = reply if isinstance(reply, str) else getattr(reply, "speech", str(reply))
    assert "apagada" in text and "estudo" not in prefs.get_all()["protocols"]


def test_erro_ao_salvar_e_honesto(real_skills, monkeypatch):
    def boom(_patch=None, **_k):
        raise OSError("disco cheio")

    monkeypatch.setattr(prefs, "update", boom)
    res = say("cria uma rotina estudo: volume em 10")
    assert not res.ok and "Não consegui guardar" in res.speech and "disco" not in res.speech


def test_passo_command_usa_skills_e_recusa_rotina_e_critica(real_skills, monkeypatch):
    called = []

    async def fake_exec(name, args, ctx):
        called.append((name, args, ctx.origin))
        return SkillResult(speech="ok")

    from core.skills import executor

    monkeypatch.setattr(executor, "execute", fake_exec)
    assert run(protocols._run_command("toca lofi no youtube")) is None
    assert called and called[0][0] == "youtube_video" and called[0][2] == "rotina"
    assert "rotina não chama outra rotina" in run(protocols._run_command("modo dormir"))
    assert "pede confirmação" in run(protocols._run_command("apaga a rotina trabalho"))
    assert len(called) == 1


def test_passo_command_cai_nas_funcoes_locais(real_skills, monkeypatch):
    from modules import agents, tools

    async def no_agent(_m):
        return None

    async def legacy(msg, name=""):
        return "Abrindo a calculadora." if "calculadora" in msg else None

    monkeypatch.setattr(agents, "handle", no_agent)
    monkeypatch.setattr(tools, "run", legacy)
    assert run(protocols._run_command("abre a calculadora")) is None
    assert run(protocols._run_command("faz um bolo de cenoura")) == "não entendi faz um bolo de cenoura"


def test_validacao_do_horario():
    assert protocols.validate_schedule({"days": [0, 6], "time": "07:05"}) is None
    assert protocols.validate_schedule({"days": [7], "time": "07:05"})
    assert protocols.validate_schedule({"days": [1], "time": "24:00"})
    assert protocols.validate_schedule({"days": [], "time": "07:00"})
    bad = {"x": {"label": "X", "steps": [{"action": "say", "value": "oi"}], "schedule": {"days": [1], "time": "9h"}}}
    assert "hora inválida" in protocols.validate(bad)


def test_roda_no_horario_uma_vez_por_dia(monkeypatch):
    protos = {"trabalho": {"label": "Trabalho", "steps": [{"action": "say", "value": "Bom trabalho."}],
                           "schedule": {"days": [2], "time": "09:00"}}}  # quarta
    prefs.update({"protocols": protos})
    spoken, sent = [], []

    from core import runtime, speech

    async def fake_speak(text):
        spoken.append(text)

    async def fake_broadcast(msg):
        sent.append(msg)

    monkeypatch.setattr(speech, "speak", fake_speak)
    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    wed = datetime(2026, 12, 9, 9, 1)  # quarta, 1 min de atraso: vale
    assert rotinas.due(protos, datetime(2026, 12, 9, 8, 59), {}) == []
    assert rotinas.due(protos, datetime(2026, 12, 9, 9, 3), {}) == []  # atraso demais
    assert rotinas.due(protos, datetime(2026, 12, 10, 9, 0), {}) == []  # quinta

    async def go():
        first = await rotinas.check_once(wed)
        await asyncio.sleep(0.01)
        again = await rotinas.check_once(wed)
        return first, again

    first, again = run(go())
    assert first == ["trabalho"] and again == []
    assert "Rotina Trabalho, no horário. Bom trabalho." in sent[0]["text"]
    assert spoken and "Bom trabalho" in spoken[0]


def test_comandos_md_tem_rotinas():
    from pathlib import Path

    doc = (Path(__file__).resolve().parents[2] / "docs" / "COMANDOS.md").read_text(encoding="utf-8")
    assert "cria uma rotina" in doc and "todo dia útil" in doc
