"""V9.6.2 (09/12): com música, o "Jarvis" falado normalmente ficava abaixo do mínimo (0,9) e o senhor chamava sem
resposta. Agora o "Jarvis" quase aceito, repetido em até 5 s, vale; e as ferramentas da IA não têm enum vazio (o Gemini
recusava todas com 400 e a resposta demorava ~30 s)."""
import asyncio

from core.skills import registry
from modules import palavra_jarvis
from tests.test_palavra_musica_962 import WEAK, WORD, FakeRec, _stream, vl


def _run(samples, min_conf=0.9, relaxed=0.45):
    spot = vl.WakeSpotter(FakeRec)
    hits, near = [], []
    data = b"".join(int(s).to_bytes(2, "little", signed=True) for s in samples)
    for i in range(0, len(data), 8000):
        hit = spot.feed(data[i:i + 8000], min_conf, relaxed)
        near += spot.near
        spot.near = []
        if hit is not None:
            hits.append(hit)
    return hits, near


def test_jarvis_fraco_sozinho_nao_aciona_e_fica_no_log():
    _, samples = _stream(12, [(2.0, 0.6, WEAK)])
    hits, near = _run(samples)
    assert hits == []
    assert near == [0.5]  # anotado uma vez só (a sobreposição não conta de novo)


def test_jarvis_fraco_repetido_logo_depois_aciona():
    _, samples = _stream(12, [(2.0, 0.6, WEAK), (4.5, 0.6, WEAK)])
    hits, _ = _run(samples)
    assert len(hits) == 1 and hits[0]["conf"] == 0.5


def test_jarvis_fraco_repetido_muito_depois_nao_aciona():
    _, samples = _stream(20, [(2.0, 0.6, WEAK), (12.0, 0.6, WEAK)])
    hits, near = _run(samples)
    assert hits == [] and len(near) == 2


def test_sem_musica_nao_ha_segunda_chance():
    _, samples = _stream(12, [(2.0, 0.6, WEAK), (4.5, 0.6, WEAK)])
    hits, near = _run(samples, min_conf=0.7, relaxed=None)
    assert hits == [] and near == []


def test_jarvis_forte_continua_valendo_de_primeira():
    _, samples = _stream(10, [(2.0, 0.6, WORD)])
    hits, _ = _run(samples)
    assert len(hits) == 1


def test_estado_manda_o_minimo_sem_musica(monkeypatch):
    monkeypatch.setattr(palavra_jarvis, "pause_check", lambda data: (None, True))
    palavra_jarvis._pause_cache["at"] = -1e9
    st = asyncio.run(palavra_jarvis.state())
    assert st["media"] and st["min_conf"] > st["base_conf"] == palavra_jarvis.min_conf(st["sensitivity"])


def test_gate_le_o_minimo_sem_musica(monkeypatch):
    answers = {"/api/health": {"status": "ok"}, "/api/lock/status": {}, "/api/prefs": {},
               "/api/voice/wake/state": {"mode": "palavra", "min_conf": 0.9, "base_conf": 0.7, "media": True}}
    monkeypatch.setattr(vl, "_get", lambda path: answers.get(path))
    gate = vl.Gate()
    gate.poll()
    assert gate.min_conf == 0.9 and gate.base_conf == 0.7


def _enums(schema):
    if isinstance(schema, dict):
        if "enum" in schema:
            yield schema["enum"]
        for v in schema.values():
            yield from _enums(v)
    elif isinstance(schema, list):
        for v in schema:
            yield from _enums(v)


def test_nenhuma_ferramenta_da_ia_tem_enum_vazio(real_skills):
    """O Gemini recusa a lista inteira de ferramentas se um enum tiver "" (foi o parar_sugestoes)."""
    bad = [sk.name for sk in registry.all_skills() for enum in _enums(sk.params) if "" in enum]
    assert bad == []


def test_parar_sugestoes_sem_tipo_continua_funcionando(real_skills):
    sk, args = registry.match("para de sugerir isso", "para de sugerir isso")
    assert sk.name == "parar_sugestoes" and args == {}
