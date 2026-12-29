"""V9.6.1: a avalanche de 26/11/2026 (116 Iniciar-JARVIS.bat em 50 min, dezenas de guardiões, PC sem memória).

Reproduz a corrida com processos de verdade (guardiões falsos, com o backend sempre fora do ar) e o .bat de verdade
(o trecho da trava do Iniciar-JARVIS.bat, rodado 10 vezes ao mesmo tempo no Windows), e confere:
  - 10 guardiões ao mesmo tempo -> só um fica vivo e religa;
  - as religadas valem para qualquer guardião (3 em 10 min) e, passado o limite, ele desiste e avisa;
  - 10 Iniciar ao mesmo tempo -> só um trabalha; os outros saem sem mexer em nada;
  - o backend mostra o aviso do guardião quando volta.
"""
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import guardiao  # noqa: E402

BAT_TEXT = (ROOT / "Iniciar-JARVIS.bat").read_bytes().decode("latin-1")


# ------------------------------------------------------------------ guardião: parte pura
def _avalanche(hist):
    """10 guardiões, um atrás do outro (cada Iniciar ligava um), com o JARVIS caído por 20 min."""
    t, total = 1000.0, 0
    for _ in range(10):
        g = guardiao.Guardian(started=t, history=hist)
        g.should_revive(True, t, None)  # cada um viu o JARVIS no ar por um instante
        for _ in range(12):  # 2 min de vida
            t += guardiao.CHECK_EVERY_S
            total += g.should_revive(False, t, None)
    return total


def test_religadas_valem_para_todos_os_guardioes(tmp_path):
    """Antes cada guardião novo começava do zero e o limite valia por guardião."""
    assert _avalanche(None) > guardiao.MAX_PER_HOUR  # o comportamento antigo: religadas sem fim
    assert _avalanche(tmp_path / "guardiao.religadas") <= guardiao.MAX_IN_WINDOW


def test_historico_le_so_a_ultima_hora_e_ignora_lixo(tmp_path):
    hist = tmp_path / "guardiao.religadas"
    now = time.time()
    guardiao.save_history(hist, [now - 7200, now - 30])
    assert guardiao.load_history(hist) == [pytest.approx(now - 30)]
    hist.write_text("{quebrado", encoding="utf-8")
    assert guardiao.load_history(hist) == []
    hist.write_text('{"a": 1}', encoding="utf-8")
    assert guardiao.load_history(hist) == []


def test_desiste_avisa_uma_vez_e_volta_quando_o_jarvis_responde():
    g = guardiao.Guardian(started=0)
    g.should_revive(True, 0, None)
    t, revived = 10.0, 0
    for _ in range(200):
        revived += g.should_revive(False, t, None)
        t += guardiao.CHECK_EVERY_S
    assert revived == guardiao.MAX_IN_WINDOW
    assert g.gave_up and "parou de religar" in g.notice
    # o JARVIS voltou (alguém ligou na mão): o guardião volta a cuidar dele
    assert g.should_revive(True, t + 3600, None) is False
    assert g.gave_up is False


def test_trava_solta_quando_o_dono_sai(tmp_path):
    lock = tmp_path / "guardiao.lock"
    first = guardiao.hold_single(lock, wait_s=0)
    assert first is not None
    first.close()  # o guardião saiu (ou morreu): o sistema solta a trava
    again = guardiao.hold_single(lock, wait_s=0)
    assert again is not None
    again.close()


# ------------------------------------------------------------------ guardião: 10 processos de verdade
DRIVER = textwrap.dedent('''
    import sys, types, time
    from pathlib import Path
    sys.path.insert(0, sys.argv[1])
    tmp = Path(sys.argv[2])
    fake = types.ModuleType("ligar_jarvis")
    fake.backend_up = lambda: False  # o backend nunca responde (como em 26/11)
    fake.backend_aberto = lambda: False
    fake.dono_da_porta = lambda: (False, "")
    def start_hidden():
        with open(tmp / "iniciar.txt", "a", encoding="ascii") as f:
            f.write("x\\n")
        return True
    fake.start_hidden = start_hidden
    fake.pc_desligando = lambda now=None: False  # V9.6.2: o PC não está desligando
    sys.modules["ligar_jarvis"] = fake
    import guardiao as g
    g.LOGS = tmp
    g.PID_PATH, g.BEAT_PATH = tmp / "guardiao.pid", tmp / "guardiao.beat"
    g.LOCK_PATH, g.HISTORY_PATH = tmp / "guardiao.lock", tmp / "guardiao.religadas"
    g.GAVE_UP_PATH, g.STARTING_FLAG = tmp / "guardiao.desistiu", tmp / "iniciando.flag"
    g.CHECK_EVERY_S, g.NEVER_UP_S, g.COOLDOWNS_S, g.LOCK_WAIT_S = 0.05, 0.1, (0.1, 0.1, 0.1), 0.5
    g.hold_single.__defaults__ = (g.LOCK_PATH, g.LOCK_WAIT_S, time.sleep)
    sys.exit(g.main())
''')


def test_dez_guardioes_ao_mesmo_tempo_viram_um(tmp_path):
    driver = tmp_path / "driver.py"
    driver.write_text(DRIVER, encoding="utf-8")
    procs = [subprocess.Popen([sys.executable, str(driver), str(SCRIPTS), str(tmp_path)])  # noqa: S603
             for _ in range(10)]
    try:
        deadline = time.monotonic() + 20
        # os 9 que perderam a trava saem sozinhos; o que ganhou fica no laço
        while time.monotonic() < deadline and sum(p.poll() is None for p in procs) > 1:
            time.sleep(0.1)
        time.sleep(1.5)  # deixa o vencedor tentar religar à vontade
        alive = [p for p in procs if p.poll() is None]
        assert len(alive) == 1
        assert all(p.returncode == 0 for p in procs if p not in alive)
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
            p.wait(timeout=10)
    log = (tmp_path / "guardiao.log").read_text(encoding="utf-8")
    assert log.count("Guardião ligado.") == 1
    # 10 processos gravando o mesmo log ao mesmo tempo: no Windows uma ou outra linha se perde (o CI perdeu 3).
    # O que importa já foi conferido acima: só um ficou vivo e os outros 9 saíram sem erro.
    assert 1 <= log.count("Já existe um guardião rodando") <= 9
    starts = (tmp_path / "iniciar.txt").read_text(encoding="ascii").count("x")
    assert 1 <= starts <= guardiao.MAX_IN_WINDOW  # nunca a avalanche: no máximo 3 Iniciar
    assert "parou de religar" in (tmp_path / "guardiao.desistiu").read_text(encoding="utf-8")


# ------------------------------------------------------------------ Iniciar-JARVIS.bat: trava
def _lock_block() -> str:
    start = BAT_TEXT.index("rem V9.6.1: [trava]")
    end = BAT_TEXT.index("rem [/trava]")
    return BAT_TEXT[start:end]


def test_bat_trava_antes_de_mexer_em_qualquer_coisa():
    lock = BAT_TEXT.index('mkdir "%LOCK%"')
    assert lock < BAT_TEXT.index("iniciando.flag")  # quem sai não apaga o sinal do Iniciar que está trabalhando
    assert lock < BAT_TEXT.index("inicio do Iniciar-JARVIS.bat")
    assert lock < BAT_TEXT.index("Stop-Process")  # nem derruba o backend que o outro está ligando
    # toda saída com erro solta a trava; a saída normal também
    assert BAT_TEXT.count("pause\r\n    exit /b 1") == BAT_TEXT.count('rmdir "%LOCK%" 2>nul\r\n    pause\r\n    exit /b 1')
    assert BAT_TEXT.index('rmdir "%LOCK%"', BAT_TEXT.index('del "%ROOT%logs\\iniciando.flag"')) > 0


def _mini_bat(root: Path) -> Path:
    body = ("@echo off\r\nsetlocal enabledelayedexpansion\r\n"
            f'set "ROOT={root}\\"\r\n'
            + _lock_block().replace("\n", "\r\n").replace("\r\r\n", "\r\n")
            + '>> "%ROOT%ran.txt" echo x\r\n'
            + "ping -n 9 127.0.0.1 >nul\r\n"  # ~8 s: os 10 se sobrepõem mesmo com o PC ocupado
            + 'rmdir "%LOCK%" 2>nul\r\n')
    bat = root / "mini-iniciar.bat"
    bat.write_bytes(body.encode("latin-1"))
    return bat


def _run_parallel(bat: Path, n: int = 10) -> None:
    procs = [subprocess.Popen(["cmd.exe", "/c", str(bat), "site"], cwd=str(bat.parent),  # noqa: S603
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for _ in range(n)]
    for p in procs:
        p.wait(timeout=60)


windows_only = pytest.mark.skipif(os.name != "nt", reason="roda o cmd.exe de verdade")


@windows_only
def test_dez_iniciar_ao_mesmo_tempo_so_um_trabalha(tmp_path):
    (tmp_path / "logs").mkdir()
    _run_parallel(_mini_bat(tmp_path))
    assert (tmp_path / "ran.txt").read_text(encoding="latin-1").count("x") == 1
    subida = (tmp_path / "logs" / "subida.log").read_text(encoding="latin-1")
    # o cmd abre o arquivo só para si ao gravar: com 9 saindo no mesmo instante, uma ou outra linha se perde
    assert 1 <= subida.count("outro Iniciar ja esta rodando") <= 9  # no CI chegou a sobrar só 4
    assert not (tmp_path / "logs" / "iniciar.lock").exists()  # soltou no fim


@windows_only
def test_trava_recente_de_outro_iniciar_e_respeitada(tmp_path):
    (tmp_path / "logs" / "iniciar.lock").mkdir(parents=True)
    _run_parallel(_mini_bat(tmp_path), n=3)
    assert not (tmp_path / "ran.txt").exists()


@windows_only
def test_trava_esquecida_e_retomada(tmp_path):
    lock = tmp_path / "logs" / "iniciar.lock"
    lock.mkdir(parents=True)
    old = time.time() - 3600
    os.utime(lock, (old, old))  # Iniciar interrompido há 1 h
    _run_parallel(_mini_bat(tmp_path), n=1)
    assert (tmp_path / "ran.txt").read_text(encoding="latin-1").count("x") == 1


# ------------------------------------------------------------------ backend: o aviso aparece
def test_backend_mostra_o_aviso_do_guardiao(monkeypatch, tmp_path):
    from modules import always_on, event_log

    notice = tmp_path / "guardiao.desistiu"
    monkeypatch.setattr(always_on, "GAVE_UP_PATH", notice)
    events = []
    monkeypatch.setattr(event_log, "add", lambda *a, **k: events.append(a))
    assert always_on.report_guardian_gave_up() is False
    notice.write_text("O guardião parou de religar.", encoding="utf-8")
    assert always_on.report_guardian_gave_up() is True
    assert events and events[0][0] == "warning" and "parou de religar" in events[0][2]
    assert not notice.exists()  # avisa uma vez só


def test_parar_solta_a_trava_do_iniciar():
    # V9.6.1: um Iniciar interrompido deixava a trava; o Parar-JARVIS.bat solta, para o próximo Iniciar ligar na hora
    from pathlib import Path

    text = (Path(__file__).resolve().parents[2] / "Parar-JARVIS.bat").read_text(encoding="utf-8", errors="replace")
    assert r'rmdir "%~dp0logs\iniciar.lock"' in text
