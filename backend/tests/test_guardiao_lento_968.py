"""V9.6.8: o guardião não religa um JARVIS que só está lento, e a queda do próprio Python deixa rastro."""
from __future__ import annotations

import socket
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import guardiao  # noqa: E402
import ligar_jarvis  # noqa: E402
import run_server  # noqa: E402


def _quando_religa(aberto, ate=400):
    g = guardiao.Guardian(started=0)
    g.should_revive(True, 1000, None)
    for t in range(0, ate, 10):
        if g.should_revive(False, 1010 + t, None, aberto=aberto(t)):
            return t
    return None


def test_lento_espera_tres_minutos_e_caido_continua_em_45s():
    assert _quando_religa(lambda t: False) == 50  # primeira conferida depois dos 45 s
    assert _quando_religa(lambda t: True) == guardiao.SLOW_FOR_S  # travado de verdade ainda é religado


def test_lento_que_responde_no_meio_nao_e_religado():
    g = guardiao.Guardian(started=0)
    g.should_revive(True, 1000, None)
    for t in range(1010, 1180, 10):
        assert g.should_revive(False, t, None, aberto=True) is False
    assert g.should_revive(True, 1180, None) is False
    assert g.should_revive(False, 1190, None, aberto=True) is False  # a conta recomeça
    assert g.should_revive(False, 1190 + guardiao.SLOW_FOR_S - 1, None, aberto=True) is False


def test_lento_que_cai_no_meio_religa_logo():
    assert _quando_religa(lambda t: t < 90) == 90


def test_aberto_e_dito_pelo_windows_mesmo_sem_responder(monkeypatch):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        porta = s.getsockname()[1]
        assert ligar_jarvis.backend_aberto(porta) is False
        s.listen(1)  # escuta e nunca responde: é o JARVIS travado ou lento
        assert ligar_jarvis.backend_aberto(porta) is True
        monkeypatch.setitem(sys.modules, "psutil", None)  # sem o psutil, vale a conexão
        assert ligar_jarvis.backend_aberto(porta) is True
    assert ligar_jarvis.backend_aberto(porta) is False


def test_laco_perdoa_a_suspensao_e_diz_que_esta_lento(tmp_path, monkeypatch, caplog):
    """O laço de verdade, com relógio falso: 40 s sem resposta, 1 h dormindo e mais 40 s não religa."""
    relogio, religou = [1000.0], []
    passos = iter([10] * 4 + [3600] + [10] * 3)

    def dorme(_s):
        try:
            relogio[0] += next(passos)
        except StopIteration:
            raise SystemExit from None

    for nome in ("LOGS", "PID_PATH", "BEAT_PATH", "HISTORY_PATH", "GAVE_UP_PATH", "STARTING_FLAG"):
        monkeypatch.setattr(guardiao, nome, tmp_path / nome if nome != "LOGS" else tmp_path)
    monkeypatch.setattr(guardiao, "hold_single", lambda: object())
    monkeypatch.setattr(guardiao.time, "time", lambda: relogio[0])
    monkeypatch.setattr(guardiao.time, "sleep", dorme)
    respostas = iter([True])
    monkeypatch.setattr(ligar_jarvis, "backend_up", lambda: next(respostas, False))
    monkeypatch.setattr(ligar_jarvis, "backend_aberto", lambda: False)
    monkeypatch.setattr(ligar_jarvis, "pc_desligando", lambda _n=None: False)
    monkeypatch.setattr(ligar_jarvis, "start_hidden", lambda: religou.append(relogio[0]))
    try:
        guardiao.main()
    except SystemExit:
        pass
    assert religou == []


def test_queda_do_python_deixa_o_lugar_no_registro(tmp_path):
    """Um processo de verdade cai com erro de memória; o registro diz a função em que ele estava."""
    destino = tmp_path / "logs" / "backend-queda.log"
    codigo = ("import sys, ctypes; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import run_server\n"
              "run_server.anotar_queda(Path(sys.argv[2]))\n"
              "def onde_caiu():\n    ctypes.string_at(0)\n"
              "import faulthandler; faulthandler._sigsegv() if sys.platform != 'win32' else faulthandler._read_null()\n")
    r = subprocess.run([sys.executable, "-c", codigo, str(Path(run_server.__file__).parent), str(destino)],  # noqa: S603
                       capture_output=True, timeout=60)
    assert r.returncode != 0
    texto = destino.read_text(encoding="utf-8")
    assert "o JARVIS ligou" in texto and "most recent call first" in texto


def test_registro_de_queda_nao_cresce_sem_fim(tmp_path):
    import faulthandler

    arq = tmp_path / "backend-queda.log"
    arq.write_text("x" * (run_server.QUEDA_MAX + 1), encoding="utf-8")
    ligado = faulthandler.is_enabled()
    try:
        run_server.anotar_queda(arq)
    finally:
        faulthandler.disable()
        if ligado:
            faulthandler.enable(file=sys.__stderr__)
    assert arq.stat().st_size < 200
