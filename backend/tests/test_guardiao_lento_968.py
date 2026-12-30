"""V9.6.8: o guardião não religa um JARVIS que só está lento, e a queda do próprio Python deixa rastro."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import pytest  # noqa: E402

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


OUVE = ("import socket, sys, time\ns = socket.socket(); s.bind(('127.0.0.1', 0)); s.listen(1)\n"
        "print(s.getsockname()[1], flush=True); time.sleep(60)\n")


def _ouvinte(tmp_path, nome, jarvis=True):
    """Um processo de verdade escutando uma porta sem nunca responder: o JARVIS travado, ou outro programa."""
    pasta = tmp_path / "projeto" / "backend"
    pasta.mkdir(parents=True)
    if jarvis:
        (pasta / "core" / "skills").mkdir(parents=True)
        (pasta.parent / "Iniciar-JARVIS.bat").write_text("", encoding="ascii")
    arq = pasta / nome
    arq.write_text(OUVE, encoding="utf-8")
    p = subprocess.Popen([sys.executable, nome], cwd=pasta, stdout=subprocess.PIPE, text=True)  # noqa: S603
    return p, int(p.stdout.readline())


def test_aberto_e_dito_pelo_windows_mesmo_sem_responder(tmp_path, monkeypatch):
    p, porta = _ouvinte(tmp_path, "run_server.py")
    try:
        assert ligar_jarvis.backend_aberto(porta) is True
        monkeypatch.setitem(sys.modules, "psutil", None)  # sem o psutil, vale a conexão
        assert ligar_jarvis.backend_aberto(porta) is True
    finally:
        p.kill()
        p.wait()
    assert ligar_jarvis.backend_aberto(porta) is False


@pytest.mark.parametrize("nome,jarvis", [("outro_servidor.py", True), ("run_server.py", False)])
def test_outro_programa_na_porta_nao_e_o_jarvis_nem_e_encerrado(tmp_path, monkeypatch, caplog, nome, jarvis):
    """Outro script, ou outro projeto que também tem um run_server.py."""
    p, porta = _ouvinte(tmp_path, nome, jarvis)
    try:
        assert ligar_jarvis.backend_aberto(porta) is False
        meu, quem = ligar_jarvis.dono_da_porta(porta)
        assert not meu and "python" in quem.lower() and "processo" in quem and str(tmp_path) not in quem
        assert ligar_jarvis.outro_na_porta(porta) == quem
        escuta = ligar_jarvis._quem_escuta
        monkeypatch.setattr(ligar_jarvis, "_quem_escuta", lambda q: escuta(porta) if q == 8000 else [])
        assert ligar_jarvis.liberar_portas() == ligar_jarvis.OCUPADA == 3
        assert p.poll() is None and quem in caplog.text
    finally:
        p.kill()
        p.wait()


def test_o_jarvis_anterior_e_encerrado(tmp_path, monkeypatch):
    p, porta = _ouvinte(tmp_path, "run_server.py")
    try:
        escuta = ligar_jarvis._quem_escuta
        monkeypatch.setattr(ligar_jarvis, "_quem_escuta", lambda q: escuta(porta) if q == 8000 else [(1, False, "outro.exe (processo 1)")])
        assert ligar_jarvis.liberar_portas() == 0  # outro programa só na 8443 não impede de ligar
        assert p.wait(5) is not None
    finally:
        p.kill()


def test_python_que_nao_se_deixa_ver_nao_e_o_jarvis():
    import psutil

    class P:
        def parent(self):
            return None

        def cmdline(self):
            raise psutil.AccessDenied(7)

    assert ligar_jarvis.e_o_jarvis(P()) is False


def test_iniciar_e_parar_nao_encerram_quem_estiver_na_porta():
    raiz = SCRIPTS.parent
    for nome in ("Iniciar-JARVIS.bat", "Parar-JARVIS.bat"):
        bat = (raiz / nome).read_text(encoding="utf-8")
        assert "--liberar-porta" in bat and "LocalPort 8000" not in bat
    bat_trecho = (raiz / "Iniciar-JARVIS.bat").read_text(encoding="utf-8")
    trecho = bat_trecho[bat_trecho.index("[porta]"):bat_trecho.index("[/porta]")]
    assert "errorlevel 3" in trecho and "guardiao.py" in trecho and 'rmdir "%LOCK%"' in trecho and "iniciando.flag" in trecho


def _laco(tmp_path, monkeypatch, passos, up=(True,), aberto=False, desligando=lambda: False, ocupada=lambda: ""):
    """O laço de verdade, com relógio falso. Devolve as horas em que religou."""
    relogio, religou = [1000.0], []
    passos = iter(passos)

    def dorme(_s):
        try:
            relogio[0] += next(passos)
        except StopIteration:
            raise SystemExit from None

    for nome in ("LOGS", "PID_PATH", "BEAT_PATH", "HISTORY_PATH", "GAVE_UP_PATH", "STARTING_FLAG"):
        monkeypatch.setattr(guardiao, nome, tmp_path / nome if nome != "LOGS" else tmp_path)
    monkeypatch.setattr(guardiao, "hold_single", lambda: object())
    monkeypatch.setattr(guardiao.logging, "basicConfig", lambda **_k: None)
    monkeypatch.setattr(guardiao.time, "time", lambda: relogio[0])
    monkeypatch.setattr(guardiao.time, "sleep", dorme)
    respostas = iter(up)
    monkeypatch.setattr(ligar_jarvis, "backend_up", lambda: next(respostas, False))
    monkeypatch.setattr(ligar_jarvis, "backend_aberto", lambda: aberto)
    monkeypatch.setattr(ligar_jarvis, "outro_na_porta", ocupada)
    monkeypatch.setattr(guardiao, "_avisar_ocupada", lambda quem: religou.append(quem))
    monkeypatch.setattr(ligar_jarvis, "pc_desligando", lambda _n=None: desligando())
    monkeypatch.setattr(ligar_jarvis, "start_hidden", lambda: religou.append(relogio[0] - 1000))
    try:
        guardiao.main()
    except SystemExit:
        pass
    return religou


def test_laco_perdoa_a_suspensao(tmp_path, monkeypatch):
    """40 s sem resposta, 1 h dormindo e mais 40 s não religa."""
    assert _laco(tmp_path, monkeypatch, [10] * 4 + [3600] + [10] * 4) == []


def test_lento_e_dito_uma_vez_e_a_religada_diz_o_tempo_de_verdade(tmp_path, monkeypatch, caplog):
    with caplog.at_level("INFO"):
        assert _laco(tmp_path, monkeypatch, [10] * 4 + [3600] + [10] * 19, aberto=True) == [3820]
    assert caplog.text.count("mas lento para responder") == 1
    assert "há 180 s; ligando de novo" in caplog.text and "outro.exe" not in caplog.text


def test_voltas_sempre_longas_nao_adiam_a_religada_para_sempre(tmp_path, monkeypatch, caplog):
    """PC tão cheio que cada volta do laço leva mais de 1 min: o perdão da pausa vale uma vez só."""
    with caplog.at_level("INFO"):
        religou = _laco(tmp_path, monkeypatch, [70] * 6, aberto=True)
    assert religou == [350]  # caiu em 70 s, perdoado em 140 s, prazo de 180 s
    assert "há 210 s; ligando de novo" in caplog.text


def test_nunca_respondeu_e_o_pc_dormiu_ganha_o_prazo_de_novo():
    g = guardiao.Guardian(started=1000)
    assert g.should_revive(False, 1010, None) is False
    g.pausou(4600)
    assert g.should_revive(False, 4600, None) is False
    assert g.should_revive(False, 4600 + guardiao.NEVER_UP_S, None) is True


def test_nunca_respondeu_e_as_pausas_se_repetem_ele_liga_assim_mesmo(tmp_path, monkeypatch):
    """Antes de a primeira resposta chegar, cada volta longa empurrava o prazo de novo."""
    religou = _laco(tmp_path, monkeypatch, [70] * 6, up=(False,))
    assert religou and religou[0] <= 70 + guardiao.NEVER_UP_S + 70


def test_porta_de_outro_programa_avisa_uma_vez_espera_e_liga_quando_ela_fica_livre(tmp_path, monkeypatch, caplog):
    vez = iter(["outro.exe (processo 7)"] * 12)
    with caplog.at_level("INFO"):
        feito = _laco(tmp_path, monkeypatch, [10] * 16, ocupada=lambda: next(vez, ""))
    assert feito == ["outro.exe (processo 7)", 130]  # nem gastou tentativas nem religou por cima
    assert "A porta 8000 ficou livre" in caplog.text


def test_desligamento_encerra_o_aviso_de_lento(tmp_path, monkeypatch, caplog):
    """O desligamento foi cancelado: o episódio seguinte de lentidão é dito de novo."""
    vez = iter([False] * 6 + [True] + [False] * 20)
    with caplog.at_level("INFO"):
        _laco(tmp_path, monkeypatch, [10] * 9, aberto=True, desligando=lambda: next(vez))
    assert caplog.text.count("mas lento para responder") == 2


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


def _anota(arq):
    import faulthandler

    ligado = faulthandler.is_enabled()
    try:
        run_server.anotar_queda(arq, vigiar=False)
    finally:
        faulthandler.disable()
        if ligado:
            faulthandler.enable(file=sys.__stderr__)


def test_queda_de_ontem_sobrevive_a_poda(tmp_path):
    arq = tmp_path / "backend-queda.log"
    velhas = "".join(f"\n===== dia {n} o JARVIS ligou =====\n" + "ruído\n" * 15_000 + f"queda do dia {n}\n" for n in range(8))
    arq.write_text(velhas, encoding="utf-8")
    _anota(arq)
    texto = arq.read_text(encoding="utf-8")
    assert arq.stat().st_size < run_server.QUEDA_MAX
    assert [n for n in range(8) if f"queda do dia {n}\n" in texto and f"dia {n} o JARVIS" in texto] == [3, 4, 5, 6, 7]
    assert texto.startswith("Este arquivo tem caminhos com o nome do usuário") and texto.rstrip().endswith("=====")


def test_registro_aberto_e_podado_no_meio_e_segue_anotando(tmp_path):
    """Numa subida só, os avisos repetidos do Windows não passam do limite, e a queda que vem depois da poda ainda entra."""
    arq = tmp_path / "backend-queda.log"
    with open(arq, "a", encoding="utf-8") as aberto:  # como o faulthandler: o arquivo fica aberto o tempo todo
        aberto.write("\n===== hoje o JARVIS ligou =====\n" + "aviso\n" * 80_000)
        aberto.flush()
        assert run_server.podar_queda(arq) is True and run_server.podar_queda(arq) is False
        aberto.write("a queda de verdade\n")
    texto = arq.read_text(encoding="utf-8")
    assert not list(tmp_path.glob("*.poda*"))
    assert len(texto) < 50_000 and "hoje o JARVIS ligou" in texto and texto.endswith("a queda de verdade\n") and "\0" not in texto


@pytest.fixture
def _faulthandler():
    import faulthandler

    ligado = faulthandler.is_enabled()
    yield faulthandler
    faulthandler.disable()
    if ligado:
        faulthandler.enable(file=sys.__stderr__)


def test_queda_escrita_durante_a_poda_nao_se_perde(tmp_path, monkeypatch, _faulthandler):
    """No meio da reescrita, uma tarefa é anotada (como numa queda): o registro tem de sair com ela."""
    arq = tmp_path / "backend-queda.log"
    arq.write_text("\n===== hoje o JARVIS ligou =====\n" + "aviso\n" * 80_000, encoding="utf-8")
    reescrever = run_server._reescrever

    def no_meio(path, texto, desviado=False):
        reescrever(path, texto, desviado)
        with open(tmp_path / "backend-queda.desvio", "a", encoding="utf-8") as fh:
            fh.write("a queda do meio\n")

    monkeypatch.setattr(run_server, "_reescrever", no_meio)
    with open(arq, "a", encoding="utf-8") as saida:
        assert run_server._podar_ligado(arq, saida) is True and _faulthandler.is_enabled()
        _faulthandler.dump_traceback(file=saida)
    texto = arq.read_text(encoding="utf-8")
    assert texto.index("hoje o JARVIS") < texto.index("a queda do meio") < texto.index("most recent call first")
    assert [p.name for p in tmp_path.iterdir()] == [arq.name]


def test_poda_que_falha_deixa_o_registro_ligado_e_inteiro(tmp_path, monkeypatch, _faulthandler):
    arq = tmp_path / "backend-queda.log"
    cheio = "\n===== hoje o JARVIS ligou =====\n" + "aviso\n" * 80_000
    arq.write_text(cheio, encoding="utf-8")

    def quebra(*_a, **_k):
        raise RuntimeError("quebrou")

    monkeypatch.setattr(run_server, "_reescrever", quebra)
    with open(arq, "a", encoding="utf-8") as saida:
        with pytest.raises(RuntimeError):
            run_server._podar_ligado(arq, saida)
        assert _faulthandler.is_enabled()
    assert arq.read_text(encoding="utf-8") == cheio
    _anota(arq)  # e ligar de novo também não deixa de anotar
    assert arq.read_text(encoding="utf-8").rstrip().endswith("=====")


def test_caiu_no_meio_da_poda_e_o_proximo_inicio_junta_tudo(tmp_path):
    arq = tmp_path / "backend-queda.log"
    arq.write_text("pela metade", encoding="utf-8")
    arq.with_suffix(".poda").write_text(run_server._AVISO + "\n===== ontem =====\nqueda de ontem\n", encoding="utf-8")
    arq.with_suffix(".desvio").write_text("queda do meio\n", encoding="utf-8")
    _anota(arq)
    texto = arq.read_text(encoding="utf-8")
    assert "pela metade" not in texto and texto.index("queda de ontem") < texto.index("queda do meio") < texto.index("o JARVIS ligou")
    assert [p.name for p in tmp_path.iterdir()] == [arq.name]


def test_arquivo_sem_marca_guarda_o_fim_e_o_pequeno_ganha_o_aviso(tmp_path):
    arq = tmp_path / "backend-queda.log"
    arq.write_text("x\n" * 200_000 + "queda sem hora\n", encoding="utf-8")
    _anota(arq)
    texto = arq.read_text(encoding="utf-8")
    assert "queda sem hora" in texto and texto.startswith(run_server._AVISO) and len(texto) < 50_000
    arq.write_text("\n===== ontem o JARVIS ligou =====\nqueda\n", encoding="utf-8")
    _anota(arq)
    _anota(arq)
    texto = arq.read_text(encoding="utf-8")
    assert texto.startswith(run_server._AVISO) and texto.count(run_server._AVISO) == 1 and "queda\n" in texto


def test_porta_do_https_ocupada_nao_derruba(monkeypatch):
    import socket

    with socket.socket() as s:
        s.bind(("0.0.0.0", 0))
        s.listen(1)
        assert run_server._livre(s.getsockname()[1]) is False
