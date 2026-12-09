"""V9.6.2: rotina disparada por contexto — "roda o modo trabalho quando eu abrir o VS Code", "...quando eu conectar
o fone", "...quando começar uma reunião"; a regra de disparo (só na mudança, 30 min de espera, central bloqueada não
roda) e o resultado falado."""
import asyncio

import pytest

from core.skills import registry
from modules import access, palavra_jarvis, prefs, protocols
from modules.quick_replies import _norm
from skills import rotinas


@pytest.fixture(autouse=True)
def _clean():
    rotinas.reset_context_for_tests()
    yield
    rotinas.reset_context_for_tests()


def run(coro):
    return asyncio.run(coro)


def match(phrase):
    hit = registry.match(_norm(phrase), phrase)
    return (hit[0].name, hit[1]) if hit else (None, None)


@pytest.mark.parametrize("phrase,args", [
    ("roda o modo trabalho quando eu abrir o VS Code", {"nome": "trabalho", "tipo": "app", "valor": "vs code"}),
    ("ativa a rotina foco quando eu conectar o fone", {"nome": "foco", "tipo": "fone"}),
    ("roda o modo reunião quando começar uma reunião", {"nome": "reuniao", "tipo": "agenda", "valor": "reuniao"}),
    ("roda o modo estudo sempre que começar um compromisso com aula no nome",
     {"nome": "estudo", "tipo": "agenda", "valor": "aula"}),
    ("tira o gatilho da rotina trabalho", {"nome": "trabalho", "tirar": True}),
])
def test_frases(real_skills, phrase, args):
    assert match(phrase) == ("gatilho_rotina", args)


@pytest.mark.parametrize("phrase", ["roda o modo trabalho todo dia útil às 9h", "modo trabalho",
                                    "abre o vs code", "conecta o fone", "quando é minha próxima reunião"])
def test_frases_de_outras(real_skills, phrase):
    assert match(phrase)[0] != "gatilho_rotina"


def test_programa_combina():
    assert rotinas.app_matches("vs code", "Code.exe") and rotinas.app_matches("spotify", "Spotify.exe")
    assert rotinas.app_matches("obs", "obs64.exe") and rotinas.app_matches("notion", "Notion.exe")
    assert not rotinas.app_matches("obs", "chrome.exe") and not rotinas.app_matches("vs code", "")


def test_criar_ver_e_tirar_o_gatilho(real_skills):
    from core.skills import router

    res = run(router.try_fast_path("roda o modo trabalho quando eu abrir o VS Code"))
    assert res.ok and res.speech == "Combinado, senhor. A rotina Trabalho vai rodar sozinha quando o senhor abrir o vs code."
    assert prefs.get_all()["protocols"]["trabalho"]["when"] == {"app": "vs code"}
    assert protocols.validate(prefs.get_all()["protocols"]) is None
    assert "quando o senhor abrir o vs code" in run(router.try_fast_path("o que faz a rotina trabalho?")).speech
    assert "Trabalho (quando o senhor abrir o vs code)" in run(router.try_fast_path("quais são minhas rotinas")).speech
    res = run(router.try_fast_path("tira o gatilho da rotina trabalho"))
    assert "não depende mais de contexto" in res.speech and "when" not in prefs.get_all()["protocols"]["trabalho"]
    assert not run(router.try_fast_path("roda o modo xyz quando eu abrir o word")).ok


def test_validacao():
    assert protocols.validate_when({"app": "vs code"}) is None
    assert protocols.validate_when({"fone": True}) is None and protocols.validate_when({"agenda": ""}) is None
    assert protocols.validate_when({"fone": False}) and protocols.validate_when({"app": "x", "fone": True})
    assert protocols.validate_when({"hora": "9"})


def test_dispara_na_mudanca_e_espera_30_min():
    protos = {"trabalho": {"label": "Trabalho", "steps": [], "when": {"app": "vs code"}},
              "foco": {"label": "Foco", "steps": [], "when": {"fone": True}}}
    t = 10_000.0
    assert rotinas.context_due(protos, "chrome.exe", False, [], t) == []
    assert rotinas.context_due(protos, "Code.exe", False, [], t + 5) == [("trabalho", "porque o senhor abriu o vs code")]
    assert rotinas.context_due(protos, "Code.exe", False, [], t + 10) == []  # continua no VS Code: não repete
    rotinas.context_due(protos, "chrome.exe", False, [], t + 15)
    assert rotinas.context_due(protos, "Code.exe", False, [], t + 20) == []  # voltou antes de 30 min
    rotinas.context_due(protos, "chrome.exe", False, [], t + 1900)
    assert rotinas.context_due(protos, "Code.exe", False, [], t + 1905) == [("trabalho", "porque o senhor abriu o vs code")]
    # fone: só quando passa de "não" para "sim" (o primeiro "sim" ao ligar o JARVIS não conta)
    assert rotinas.context_due(protos, "Code.exe", True, [], t + 1910) == [("foco", "porque o fone conectou")]
    rotinas.reset_context_for_tests()
    assert rotinas.context_due(protos, "", True, [], t) == []
    assert rotinas.context_due(protos, "", None, [], t + 5) == []  # sem leitura do fone: mantém o último


def test_agenda_reuniao_e_palavra():
    protos = {"reuniao": {"label": "Reunião", "steps": [], "when": {"agenda": "reuniao"}},
              "estudo": {"label": "Estudo", "steps": [], "when": {"agenda": "aula"}}}
    daily = {"title": "Daily do time", "start": "2026-12-09T09:30:00"}
    aula = {"title": "Aula de inglês", "start": "2026-12-09T09:30:00"}
    dentista = {"title": "Dentista", "start": "2026-12-09T09:30:00", "location": "Rua X"}
    zoom = {"title": "Conversa com João", "start": "2026-12-09T09:30:00", "location": "https://us02web.zoom.us/j/123"}
    assert rotinas.context_due(protos, "", None, [dentista], 1.0) == []
    got = rotinas.context_due(protos, "", None, [daily, aula], 2.0)
    assert ("reuniao", "porque começou Daily do time") in got and ("estudo", "porque começou Aula de inglês") in got
    rotinas.reset_context_for_tests()
    assert rotinas.context_due(protos, "", None, [zoom], 3.0) == [("reuniao", "porque começou Conversa com João")]
    assert rotinas.context_due(protos, "", None, [zoom], 5000.0) == []  # o mesmo evento não dispara de novo


def test_laco_roda_e_fala_mas_nao_com_a_central_bloqueada(monkeypatch):
    from core import runtime, speech

    prefs.update({"protocols": {"trabalho": {"label": "Trabalho", "steps": [{"action": "say", "value": "Bom trabalho."}],
                                             "when": {"app": "vs code"}}}})
    sent, spoken = [], []

    async def bc(msg):
        sent.append(msg)

    async def speak(text):
        spoken.append(text)

    monkeypatch.setattr(runtime.manager, "broadcast", bc)
    monkeypatch.setattr(speech, "speak", speak)
    exes = iter(["chrome.exe", "Code.exe"])
    monkeypatch.setattr(rotinas, "_read_context", lambda f, a: (next(exes), None, []))
    monkeypatch.setattr(rotinas, "CTX_INTERVAL_S", 0)
    calls = {"n": 0}
    real_sleep = asyncio.sleep

    async def fake_sleep(_s):
        calls["n"] += 1
        if calls["n"] > 2:
            raise asyncio.CancelledError
        await real_sleep(0)

    monkeypatch.setattr(rotinas.asyncio, "sleep", fake_sleep)
    access.reset_for_tests(access.UNLOCKED)

    async def go():
        try:
            await rotinas.rotinas_contexto_loop()
        except asyncio.CancelledError:
            pass
        await real_sleep(0.01)

    run(go())
    assert sent and sent[0]["text"] == "Rotina Trabalho, porque o senhor abriu o vs code. Bom trabalho."
    assert spoken == [sent[0]["text"]]

    rotinas.reset_context_for_tests()
    sent.clear()
    exes = iter(["chrome.exe", "Code.exe"])
    monkeypatch.setattr(rotinas, "_read_context", lambda f, a: (next(exes), None, []))
    calls["n"] = 0
    from modules import lock_pin

    lock_pin.set_pin("4821")
    access.lock("test")
    run(go())
    assert not sent


def test_saida_de_som_fora_do_windows(monkeypatch):
    monkeypatch.setattr(palavra_jarvis, "_WINDOWS", False)
    assert palavra_jarvis.current_output_name() == ""
