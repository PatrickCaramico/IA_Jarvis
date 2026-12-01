"""V9.5.10: function calling também no Claude (Anthropic). Antes o _call_anthropic não passava "tools" e, com o
Claude escolhido, as Skills nunca chegavam à IA."""
import asyncio
from types import SimpleNamespace as NS

import pytest

from core.skills.base import Skill
from core.skills.llm_adapters import to_anthropic
from services import llm_orchestrator as llm
from services import llm_stream


def _skill(name="workspace_layout", params=None):
    return Skill(name=name, title="organizar janelas", description="Organiza as janelas.", handler=lambda ctx: None,
                 params=params if params is not None else {
                     "type": "object", "properties": {"layout": {"type": "string", "enum": ["foco", "lado a lado"]}},
                     "required": ["layout"]})


def _text(t):
    return NS(type="text", text=t)


def _use(id_, name, args):
    return NS(type="tool_use", id=id_, name=name, input=args)


class FakeClaude:
    """Devolve as respostas na ordem e guarda cada pedido."""

    def __init__(self, *responses, fail_with_tools=None):
        self.responses, self.calls, self.fail_with_tools = list(responses), [], fail_with_tools
        self.messages = NS(create=self.create)

    def create(self, **kw):
        self.calls.append(kw)
        if self.fail_with_tools and "tools" in kw:
            raise RuntimeError(self.fail_with_tools)
        return NS(content=self.responses.pop(0))


class TS:
    def __init__(self, speech="", ok=True):
        self.skills, self.ran, self.speech, self.ok = [_skill()], [], speech, ok

    def run(self, name, args):
        self.ran.append((name, args))
        return NS(ok=self.ok, speech=self.speech, data={"janelas": 2}, pending=False, cards=[])


# ------------------------------------------------------------------ adaptador
def test_to_anthropic_uses_input_schema():
    tools = to_anthropic([_skill(), _skill("hora_certa", params={})])
    assert tools[0] == {"name": "workspace_layout", "description": "Organiza as janelas.", "input_schema": {
        "type": "object", "properties": {"layout": {"type": "string", "enum": ["foco", "lado a lado"]}},
        "required": ["layout"]}}
    assert tools[1]["input_schema"] == {"type": "object", "properties": {}}  # sem parâmetros: objeto vazio


# ------------------------------------------------------------------ conversa
def test_without_skills_it_sends_no_tools():
    client = FakeClaude([_text(" Boa noite, senhor. ")])
    assert llm._anthropic_style(client, "m", [{"role": "user", "content": "oi"}], None) == "Boa noite, senhor."
    assert "tools" not in client.calls[0] and client.calls[0]["system"] == llm.SYSTEM_PROMPT


def test_skill_with_ready_speech_skips_second_call():
    client = FakeClaude([_text("Certo."), _use("t1", "workspace_layout", {"layout": "lado a lado"})])
    ts = TS(speech="Janelas organizadas, senhor.")
    out = llm._anthropic_style(client, "m", [{"role": "user", "content": "organiza as janelas lado a lado"}], ts)
    assert out == "Janelas organizadas, senhor."
    assert ts.ran == [("workspace_layout", {"layout": "lado a lado"})]
    first = client.calls[0]
    assert first["tools"][0]["name"] == "workspace_layout" and first["tool_choice"] == {"type": "auto"}
    assert "funções do sistema local" in first["system"]  # TOOL_GUIDE
    assert len(client.calls) == 1


def test_skill_without_speech_goes_back_to_claude_with_tool_result():
    client = FakeClaude([_use("t1", "workspace_layout", {"layout": "foco"})], [_text("Deixei duas janelas em foco.")])
    ts = TS()
    out = llm._anthropic_style(client, "m", [{"role": "user", "content": "janelas em foco"}], ts)
    assert out == "Deixei duas janelas em foco."
    follow = client.calls[1]
    assistant, answer = follow["messages"][-2], follow["messages"][-1]
    assert assistant == {"role": "assistant", "content": [
        {"type": "tool_use", "id": "t1", "name": "workspace_layout", "input": {"layout": "foco"}}]}
    assert answer["role"] == "user" and answer["content"][0]["tool_use_id"] == "t1"
    assert '"janelas": 2' in answer["content"][0]["content"]
    assert follow["tool_choice"] == {"type": "none"} and follow["tools"]  # a API exige tools com tool_use


def test_extra_tool_uses_are_capped_and_not_sent_back(monkeypatch):
    monkeypatch.setattr(llm, "MAX_TOOL_CALLS", 1)
    client = FakeClaude([_use("a", "workspace_layout", {"layout": "foco"}), _use("b", "workspace_layout", {})],
                        [_text("Feito.")])
    ts = TS()
    assert llm._anthropic_style(client, "m", [], ts) == "Feito."
    assert len(ts.ran) == 1
    sent = client.calls[1]["messages"][-2]["content"]
    assert [b["id"] for b in sent] == ["a"]  # tool_use sem tool_result seria recusada pela API


def test_follow_up_failure_still_answers_honestly():
    class Broken(FakeClaude):
        def create(self, **kw):
            if self.calls:
                self.calls.append(kw)
                raise RuntimeError("rede caiu")
            return super().create(**kw)

    ts = TS(ok=False)
    client = Broken([_use("t1", "workspace_layout", {"layout": "foco"})])
    assert llm._anthropic_style(client, "m", [], ts) == "Não consegui concluir essa ação, senhor."
    assert len(ts.ran) == 1  # não repete a ação


def test_model_refusing_tools_answers_without_them():
    client = FakeClaude([_text("Posso ajudar de outro jeito, senhor.")], fail_with_tools="tools not supported")
    ts = TS()
    assert llm._anthropic_style(client, "m", [], ts) == "Posso ajudar de outro jeito, senhor."
    assert ts.ran == [] and "tools" not in client.calls[-1]


def test_quota_error_is_not_swallowed():
    client = FakeClaude(fail_with_tools="429 rate limit")
    with pytest.raises(RuntimeError):
        llm._anthropic_style(client, "m", [], TS())


def test_call_anthropic_passes_the_turn_skills(monkeypatch):
    client = FakeClaude([_use("t1", "workspace_layout", {"layout": "foco"})])
    monkeypatch.setattr(llm.settings, "ANTHROPIC_API_KEY", "x", raising=False)
    monkeypatch.setattr(llm, "_client", lambda *a: client)
    ts = TS(speech="Pronto, senhor.")
    token = llm._tools_var.set(ts)
    try:
        assert llm._call_anthropic("janelas em foco", None, []) == "Pronto, senhor."
    finally:
        llm._tools_var.reset(token)
    assert ts.ran == [("workspace_layout", {"layout": "foco"})]


# ------------------------------------------------------------------ streaming
def test_streaming_reads_tool_use_from_final_message():
    loop = asyncio.new_event_loop()
    events = []
    sink = llm_stream.StreamSink(loop, events.append, min_interval=0)
    sink.claim()
    token = llm_stream.use(sink)
    final = NS(content=[_text("Um momento. "), _use("t1", "workspace_layout", {"layout": "foco"})])

    class Stream:
        def __enter__(self):
            return NS(text_stream=iter(["Um momento. "]), get_final_message=lambda: final)

        def __exit__(self, *a):
            return False

    client = NS(messages=NS(stream=lambda **kw: Stream()))
    ts = TS(speech="Janelas em foco, senhor.")
    try:
        assert llm._anthropic_style(client, "m", [], ts) == "Janelas em foco, senhor."
    finally:
        llm_stream.reset(token)
        loop.close()
    assert ts.ran == [("workspace_layout", {"layout": "foco"})]
