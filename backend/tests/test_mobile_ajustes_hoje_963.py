"""V9.6.3 (mobile, revisão dos PRs 247 a 251): "mais detalhes", a tela Hoje fora de casa e a vigia da ilha."""
import sys
import time
from pathlib import Path

import pytest

from core import session, voice_route
from modules import atencao, cloud_sync, diario_saude
from tests.test_desktop_80 import _desktop
from tests.test_ilha_leve_963 import ponte  # noqa: F401 - fixture


@pytest.fixture
def conversa():
    session.history.clear()
    yield session.history
    session.history.clear()


def _resposta(texto, **k):
    return {"role": "assistant", "content": texto, **k}


# ------------------------------------------------------------------ 15. mais detalhes
def test_mais_detalhes_so_da_ultima_resposta_curta_e_por_dez_minutos(conversa):
    agora = time.time()
    conversa[:] = [_resposta("antiga", em=agora - 900)]
    assert session.ultima_curta() == ""
    conversa.append(_resposta("a Lua gira", em=agora - 60))
    assert session.ultima_curta() == "a Lua gira"
    conversa.append(_resposta("a Lua gira, com tudo explicado", em=agora, detalhada=True))
    assert session.ultima_curta() == ""  # já detalhou: não volta para a de antes nem estica a comprida
    conversa.append(_resposta("sem hora"))
    assert session.ultima_curta() == ""


def test_mais_detalhes_do_celular_nao_pula_para_a_resposta_anterior(conversa):
    agora = time.time()
    conversa[:] = [_resposta("sobre a Lua", em=agora), _resposta("dado do PC", em=agora, so_pc=True)]
    assert session.ultima_curta() == "dado do PC"
    token = voice_route.set_remote(True)
    try:
        assert session.ultima_curta() == ""
        assert session.conversa() == [{"role": "assistant", "content": "sobre a Lua"}]  # a IA só recebe quem disse e o quê
    finally:
        voice_route.reset_remote(token)


# ------------------------------------------------------------------ 16. a central de atenção na nuvem
def _guarda(monkeypatch, *cats):
    monkeypatch.setattr(atencao, "retidos", lambda: [{"id": c, "cat": c, "ts": time.time(), "texto": "segredo"} for c in cats])
    monkeypatch.setattr(atencao, "venceu", lambda r: False)


def test_nuvem_recebe_so_a_conta_dos_avisos(monkeypatch):
    _guarda(monkeypatch, "entrega", "entrega")
    assert cloud_sync._atencao() == {"n": 2, "titulo": "entregas"}  # noqa: SLF001
    _guarda(monkeypatch, "entrega", "vigia")
    assert cloud_sync._atencao() == {"n": 2, "titulo": ""}  # noqa: SLF001


def test_nuvem_nao_sabe_de_aviso_de_saude_nem_com_visita(monkeypatch):
    _guarda(monkeypatch, "remedio", "checkin", "sono")
    assert cloud_sync._atencao() == {"n": 0, "titulo": ""}  # noqa: SLF001
    _guarda(monkeypatch, "microfone")
    assert cloud_sync._atencao()["titulo"] == ""  # noqa: SLF001
    monkeypatch.setattr(diario_saude, "com_visita", lambda: True)
    assert cloud_sync._atencao()["n"] == 0  # noqa: SLF001


def test_nao_leu_os_avisos_nao_manda_zero(monkeypatch):
    monkeypatch.setattr(atencao, "retidos", lambda: 1 / 0)
    assert cloud_sync._atencao() is None  # noqa: SLF001 - a nuvem fica com a última conta


# ------------------------------------------------------------------ 19. ilha
def test_app_nao_abre_o_microfone_depois_de_desistir_na_permissao():
    fonte = (Path(__file__).resolve().parents[2] / "mobile/android/src/com/patrick/jarvis/MainActivity.java").read_text(encoding="utf-8")
    resposta = fonte[fonte.index("requestCode == REQ_MIC_SPEECH"):]
    assert resposta.index("if (!espera) return;") < resposta.index("startListening()")
    parar = fonte[fonte.index("private void stopListening("):]
    assert parar.index("pedindoMic = false") < parar.index("recognizer == null")


def _voltas(ponte, monkeypatch, n):  # noqa: F811
    d, voltas = _desktop(), []

    def dorme(s):
        voltas.append(s)
        ponte._quitting = len(voltas) > n

    monkeypatch.setattr(d.time, "sleep", dorme)
    d.vigiar_marcas(ponte)


def test_conferencia_quebrada_nao_impede_de_acertar_a_marca(ponte, monkeypatch):  # noqa: F811
    ponte._conferir_janela = lambda: 1 / 0
    ponte._marcas["ilha"] = (True, False)
    _voltas(ponte, monkeypatch, 6)
    assert ponte._island.marcas == ["add"]


def test_acerto_quebrado_nao_para_a_conferencia_e_cada_um_loga_uma_vez(ponte, monkeypatch, caplog):  # noqa: F811
    caplog.set_level("INFO")
    conferiu = []
    ponte._conferir_janela = lambda: conferiu.append(1)
    ponte._reconciliar = lambda: 1 / 0
    _voltas(ponte, monkeypatch, 20)
    assert len(conferiu) == 20
    assert sum("acertar as marcas das janelas falhou" in r.getMessage() for r in caplog.records) == 1


def test_falha_de_mostrar_aparece_no_log_mesmo_depois_da_de_esconder(ponte, caplog):  # noqa: F811
    caplog.set_level("INFO")
    ponte._island.evaluate_js = lambda js: 1 / 0
    for _ in range(3):
        ponte._mark(ponte._island, True)
        ponte._mark(ponte._island, False)
    falhas = [r.getMessage() for r in caplog.records if "não consegui marcar" in r.getMessage()]
    assert len(falhas) == 2 and "escondida" in falhas[0] and "visível" in falhas[1]


@pytest.mark.skipif(sys.platform != "win32", reason="só no Windows")
def test_sem_a_janela_diz_uma_vez_so(monkeypatch, caplog):
    d = _desktop()
    monkeypatch.setattr(d, "_sem_janela", False)  # o módulo é um só para todos os testes: volta ao que era no fim
    caplog.set_level("INFO")
    assert [d.estado_da_janela() for _ in range(5)] == [None] * 5
    assert sum("não achei a janela grande" in r.getMessage() for r in caplog.records) == 1
