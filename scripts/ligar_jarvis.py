"""V8.11: liga o JARVIS em segundo plano, sem janela (usado pelo atalho da Inicialização do Windows).

    pythonw scripts/ligar_jarvis.py --logon   # ao entrar no Windows (espera o Windows assentar)
    pythonw scripts/ligar_jarvis.py           # agora
    pythonw scripts/ligar_jarvis.py --url jarvis://atualizar   # V9.5.3: atalho do site (atualiza e liga)

Se o JARVIS já está no ar, não faz nada. Senão roda o Iniciar-JARVIS.bat no modo "site" (liga tudo, não abre aba)
com o console escondido. Registro em logs/ligar.log.

V9.6.1: em 01/12/2026 o JARVIS não ligou ao entrar no Windows e o ligar.log não tinha nem uma linha: não dava para
saber se o Windows chamou o atalho ou se este script caiu antes de abrir o registro (a pasta fica no OneDrive, que
pode segurar arquivos logo depois de entrar). Agora:
  - a primeira coisa que ele faz é anotar a chamada FORA do OneDrive (%LOCALAPPDATA%/JARVIS/ligar.log), que também
    guarda o erro, se ele cair;
  - há um segundo gatilho (a entrada "Run" do registro, criada por backend/modules/autostart.py) que chama
    "--logon --via run": ele espera um pouco mais e só liga se o atalho não ligou e se o atalho não foi desativado
    (desativar no Gerenciador de Tarefas continua valendo).

V9.6.2 (pedido do usuário): ao entrar no Windows, depois que o JARVIS liga, abre o que o usuário escolheu em
"Ao entrar no Windows, abrir" (preferência abrir_ao_entrar; primeiro uso e Configurações): nada, a central numa
janela de app do Edge/Chrome (sem barra de endereço) ou o app com a ilha (desktop/jarvis_desktop.py, que abre só a
ilha). Não é um gatilho novo: só quem ligou o JARVIS ao entrar abre, uma vez por entrada (trava em
%LOCALAPPDATA%\\JARVIS), e o próprio app tem trava de instância única.

V9.6.2 (pedido do usuário: "quando eu ligar o PC, o app já abre no modo bloqueio e avisa que o sistema ligou"):
  - nova escolha "bloqueio" (o padrão): o app abre com a janela grande já na tela de bloqueio (desktop/jarvis_desktop.py
    --bloqueio), além da ilha;
  - ao entrar no Windows, deixa a marca logs/entrada_windows.json ({"at", "chave", "via"}) antes de ligar o backend:
    é por ela que o backend sabe que o PC acabou de ligar (bloqueia e fala "Sistema ligado, senhor"). Religadas
    comuns (guardião, atualização, Iniciar manual, botão LIGAR do site) não passam por "--logon" e não deixam marca;
  - pc_desligando(): o guardião e o ouvido não religam o JARVIS enquanto o Windows desliga (o backend grava
    logs/desligando.flag ao receber o aviso do Windows; o próprio Windows também avisa, por SM_SHUTTINGDOWN).
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
import traceback
import json
import socket
import urllib.request
from typing import Optional
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BAT = ROOT / "Iniciar-JARVIS.bat"
HEALTH = "http://127.0.0.1:8000/api/health"
# V9.4: eram 20 s fixos ao entrar no Windows, somados à inicialização (a central ficava "procurando" o PC por ~1 min).
# 5 s bastam para a área de trabalho assentar; o backend não depende da rede para subir.
LOGON_DELAY_S = 5
# V9.6.1: o gatilho reserva (registro "Run") espera mais um pouco: o atalho da pasta Inicializar costuma vir antes
RUN_EXTRA_DELAY_S = 20
STARTING_FLAG = ROOT / "logs" / "iniciando.flag"
INICIAR_LOCK = ROOT / "logs" / "iniciar.lock"
STARTING_FRESH_S = 300
LOCAL_LOG_MAX = 200_000

log = logging.getLogger("jarvis.ligar")


def backend_up(timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(HEALTH, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:  # noqa: BLE001
        return False


def pasta_do_jarvis(pasta: Path) -> bool:
    """O backend de um JARVIS (esta pasta ou outra cópia dele), e não de outro projeto que também tem um run_server.py ou main:app."""
    return (pasta / "run_server.py").is_file() and (pasta / "core" / "skills").is_dir() and (pasta.parent / "Iniciar-JARVIS.bat").is_file()


def e_o_jarvis(p) -> bool:
    """O processo é o backend do JARVIS? Pela linha de comando E pela pasta. Sem conseguir ver, a resposta é não: quem não foi
    reconhecido nunca é encerrado. No modo dev (--reload) quem escuta pode ser o filho do uvicorn: vale o pai."""
    import psutil

    for proc in (p, p.parent()):
        if proc is None:
            continue
        try:
            linha = proc.cmdline()
            if not any(Path(x).name == "run_server.py" or x == "main:app" for x in linha):
                continue
            arquivo = next((Path(x) for x in linha if Path(x).name == "run_server.py"), None)
            pasta = arquivo.parent if arquivo is not None and arquivo.is_absolute() else Path(proc.cwd()) / (arquivo.parent if arquivo else ".")
        except (psutil.Error, OSError):
            continue
        if pasta_do_jarvis(pasta):
            return True
    return False


def _quem_escuta(porta: int) -> list[tuple[int, bool, str]]:
    """[(processo, é o JARVIS?, "programa.exe (processo 123)")] de quem escuta a porta."""
    import psutil

    donos = {c.pid for c in psutil.net_connections(kind="tcp") if c.status == psutil.CONN_LISTEN and c.laddr and c.laddr.port == porta}
    saida = []
    for pid in donos:
        if not pid:
            saida.append((0, False, "um processo que o Windows não identifica"))
            continue
        try:
            p = psutil.Process(pid)
            saida.append((pid, e_o_jarvis(p), f"{p.name()} (processo {pid})"))
        except psutil.NoSuchProcess:
            continue
        except (psutil.Error, OSError):
            saida.append((pid, False, f"um programa sem permissão de leitura (processo {pid})"))
    return saida


def dono_da_porta(porta: int = 8000) -> tuple[bool, str]:
    """V9.6.8: (é o JARVIS?, quem escuta a porta, ou ""). Quem diz é o Windows: antes qualquer programa na porta 8000 passava por um
    JARVIS lento. Lança erro se não der para ver."""
    donos = _quem_escuta(porta)
    meu = next((quem for _pid, jarvis, quem in donos if jarvis), None)
    return (True, meu) if meu else (False, donos[0][2] if donos else "")


def outro_na_porta(porta: int = 8000) -> str:
    """Quem ocupa a porta sem ser o JARVIS ("" = ninguém, o próprio JARVIS, ou não deu para ver)."""
    try:
        meu, quem = dono_da_porta(porta)
    except Exception:  # noqa: BLE001 - sem conseguir ver, segue como se estivesse livre: ligar de novo não encerra ninguém às cegas
        log.debug("Não consegui ver quem está na porta %d", porta, exc_info=True)
        return ""
    return "" if meu else quem


OCUPADA = 3  # o que o Iniciar-JARVIS.bat recebe quando a porta 8000 é de outro programa


def liberar_portas(espera_s: float = 8) -> int:
    """V9.6.8: o Iniciar chama antes de subir. Encerra só o JARVIS anterior (portas 8000 e 8443). Outro programa na 8000 fica como está,
    e o JARVIS não sobe: antes o Iniciar encerrava qualquer um. 0 = pode subir."""
    import psutil

    donos = {porta: _quem_escuta(porta) for porta in (8000, 8443)}
    meus = {pid for lista in donos.values() for pid, jarvis, _q in lista if jarvis}
    outros = {porta: next((q for _p, jarvis, q in lista if not jarvis), "") for porta, lista in donos.items()}
    if outros[8000]:
        log.error("A porta 8000 está com outro programa: %s. Não encerrei nada. O JARVIS só sobe com ela livre.", outros[8000])
        return OCUPADA
    if outros[8443]:
        log.warning("A porta 8443 está com outro programa: %s. O JARVIS sobe sem a conexão criptografada da rede de casa.", outros[8443])
    procs = []
    for pid in meus:
        try:
            procs.append(psutil.Process(pid))
            procs[-1].kill()
        except psutil.NoSuchProcess:
            continue
        except psutil.Error:
            log.exception("Não consegui encerrar o JARVIS anterior (processo %d)", pid)
    psutil.wait_procs(procs, timeout=espera_s)
    return 0


def backend_aberto(porta: int = 8000) -> bool:
    """V9.6.8: há um JARVIS aberto na porta, mesmo que demore a responder? Quem diz é o Windows (quem escuta a porta), não o
    próprio JARVIS: com o PC sobrecarregado ele não responde a tempo, mas continua vivo."""
    try:
        return dono_da_porta(porta)[0]
    except Exception:  # noqa: BLE001 - sem o psutil (ou sem permissão): tenta só abrir a conexão, sem esperar resposta
        log.debug("Sem a lista de portas; tentando conectar", exc_info=True)
    try:
        with socket.create_connection(("127.0.0.1", porta), timeout=5):
            return True
    except OSError:
        return False


def start_command(bat: Path = BAT, mode: str = "site") -> list[str]:
    return ["cmd.exe", "/c", str(bat), mode if mode in MODES else "site"]


# V9.5.3: o atalho jarvis:// agora passa o endereço para cá. Só duas coisas são aceitas: ligar (qualquer endereço) ou
# atualizar e ligar (jarvis://atualizar). O endereço nunca vira comando: só escolhe uma das duas opções fixas.
MODES = ("site", "atualizar")


def mode_from_url(url: str) -> str:
    u = (url or "").strip().lower()
    return "atualizar" if u.startswith("jarvis://atualizar") else "site"


def start_hidden(bat: Path = BAT, mode: str = "site") -> bool:
    """Roda o Iniciar-JARVIS.bat sem mostrar o console (e num grupo próprio: sobrevive a quem chamou)."""
    if not bat.is_file():
        log.error("Iniciar-JARVIS.bat não encontrado em %s", bat)
        return False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    info = None
    if hasattr(subprocess, "STARTUPINFO"):
        info = subprocess.STARTUPINFO()
        info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        info.wShowWindow = 0  # SW_HIDE
    subprocess.Popen(start_command(bat, mode), cwd=str(bat.parent), creationflags=flags, startupinfo=info,  # noqa: S603
                     close_fds=True)
    return True


def local_log_path() -> Optional[Path]:
    """V9.6.1: registro fora do OneDrive (%LOCALAPPDATA%\\JARVIS\\ligar.log)."""
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "JARVIS" / "ligar.log" if base else None


def note_local(text: str, path: Optional[Path] = None) -> None:
    """Anota uma linha no registro local. Nunca falha: é o registro de último recurso."""
    path = path or local_log_path()
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file() and path.stat().st_size > LOCAL_LOG_MAX:
            path.write_text("", encoding="utf-8")  # recomeça (só guarda as últimas chamadas)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    except OSError:
        pass  # sem onde anotar: segue ligando o JARVIS do mesmo jeito


def setup_logging() -> None:
    """Registro em logs/ligar.log e, sempre, uma cópia em %LOCALAPPDATA%\\JARVIS\\ligar.log (fora do OneDrive)."""
    fmt = logging.Formatter("%(asctime)s %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for path in (ROOT / "logs" / "ligar.log", local_log_path()):
        if path is None:
            continue
        # V9.6.2: não abre o mesmo arquivo duas vezes (chamar de novo duplicava cada linha)
        if any(getattr(h, "baseFilename", None) == str(path.resolve()) for h in root.handlers):
            continue
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            handler = logging.FileHandler(path, encoding="utf-8")
        except OSError as exc:
            note_local(f"Não consegui abrir o registro {path}: {exc}")
            continue
        handler.setFormatter(fmt)
        root.addHandler(handler)


def shortcut_disabled() -> bool:
    """O atalho da pasta Inicializar foi desativado (Gerenciador de Tarefas ou o Windows)? Mesma regra do
    backend/modules/autostart.py: 1º byte ímpar em StartupApproved = desativado."""
    if os.name != "nt":
        return False
    import winreg

    key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            value, _ = winreg.QueryValueEx(k, "JARVIS.lnk")
    except OSError:
        return False
    return isinstance(value, (bytes, bytearray)) and len(value) > 0 and value[0] % 2 == 1


def starting_now(now: Optional[float] = None) -> bool:
    """Outro Iniciar está trabalhando (o atalho chegou antes)?"""
    now = now or time.time()
    if INICIAR_LOCK.exists():
        return True
    try:
        return now - STARTING_FLAG.stat().st_mtime < STARTING_FRESH_S
    except OSError:
        return False


def logon_note(now: float, boot: Optional[float], logon: Optional[float]) -> str:
    """V9.5.8 (parte pura): quanto o Windows demorou para chamar o atalho da Inicialização. Antes o ligar.log só
    dizia "Ligando o JARVIS", e não dava para saber se a demora depois de entrar no Windows vinha do próprio Windows
    (ele atrasa os programas da pasta Inicializar) ou do JARVIS. O "entrar" é a hora em que o explorer.exe nasceu."""
    parts = []
    if logon and now >= logon:
        parts.append(f"{now - logon:.0f} s depois de entrar no Windows")
    if boot and now >= boot:
        parts.append(f"{now - boot:.0f} s depois de ligar o PC")
    return "Atalho da Inicialização chamado" + (f" ({'; '.join(parts)})." if parts else ".")


def logon_times() -> tuple[Optional[float], Optional[float]]:
    """(hora em que o PC ligou, hora em que o explorer.exe desta sessão nasceu), ou None no que não der para ler."""
    try:
        import psutil
    except ImportError:
        return None, None
    boot = logon = None
    try:
        boot = psutil.boot_time()
        starts = [p.info["create_time"] for p in psutil.process_iter(["name", "create_time"])
                  if (p.info.get("name") or "").lower() == "explorer.exe" and p.info.get("create_time")]
        logon = min(starts) if starts else None
    except Exception:  # noqa: BLE001 - só uma anotação no log: sem ela, o JARVIS liga do mesmo jeito
        log.debug("Sem a hora de entrada no Windows", exc_info=True)
    return boot, logon


# --------------------------------------------------------------------------- V9.6.2: abrir ao entrar
SETTINGS = ROOT / "data" / "jarvis_settings.json"
APP_PYW = ROOT / "desktop" / ".venv" / "Scripts" / "pythonw.exe"
APP_SCRIPT = ROOT / "desktop" / "jarvis_desktop.py"
CENTRAL_URL = "https://projeto-jarvis-ia.netlify.app/app/"
ABRIR = ("nada", "central", "app", "bloqueio")
ABRIR_PADRAO = "bloqueio"  # V9.6.2: o app já na tela de bloqueio
OPEN_WAIT_S = 180


def preferencia_abrir(path: Path = SETTINGS) -> str:
    """O que abrir ao entrar ("bloqueio" se não houver escolha ou o arquivo não der para ler)."""
    try:
        valor = json.loads(path.read_text(encoding="utf-8")).get("abrir_ao_entrar")
    except (OSError, ValueError, AttributeError):
        return ABRIR_PADRAO
    return valor if valor in ABRIR else ABRIR_PADRAO


def navegador_app(env: Optional[dict] = None) -> Optional[Path]:
    """O Edge (vem com o Windows) ou o Chrome, para abrir a central como janela de app (--app=)."""
    env = env if env is not None else os.environ
    bases = [env.get("ProgramFiles(x86)"), env.get("ProgramFiles"), env.get("LOCALAPPDATA")]
    for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
        for base in bases:
            if base and (Path(base) / rel).is_file():
                return Path(base) / rel
    return None


def comando_abrir(pref: str, app_pyw: Path = APP_PYW, navegador: Optional[Path] = None) -> Optional[list[str]]:
    """O comando (lista fixa, sem shell) para a escolha. Sem o app instalado, cai na central; sem navegador, None."""
    if pref == "nada":
        return None
    if pref in ("app", "bloqueio") and app_pyw.is_file():
        # V9.6.2: "bloqueio" abre também a janela grande (a central sobe bloqueada; o backend garante)
        return [str(app_pyw), str(APP_SCRIPT)] + (["--bloqueio"] if pref == "bloqueio" else [])
    if navegador:
        return [str(navegador), f"--app={CENTRAL_URL}"]
    return None


def marcar_abertura(chave: str, base: Optional[Path] = None) -> bool:
    """Uma abertura por entrada no Windows: o mkdir é atômico, só o primeiro gatilho consegue. Apaga as antigas."""
    base = base or (Path(os.environ.get("LOCALAPPDATA") or ROOT / "logs") / "JARVIS")
    try:
        base.mkdir(parents=True, exist_ok=True)
        for antigo in base.glob("abriu-*"):
            if antigo.name != f"abriu-{chave}":
                try:
                    antigo.rmdir()
                except OSError:
                    pass
        (base / f"abriu-{chave}").mkdir()
    except FileExistsError:
        return False
    except OSError:
        return True  # sem onde marcar: abre (o app ainda tem a trava de instância única)
    return True


def front_up(timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 5173), timeout=timeout):
            return True
    except OSError:
        return False


def abrir_ao_entrar(chave: str, pref: Optional[str] = None, up=None, popen=None, sleep=time.sleep,
                    navegador: Optional[Path] = None, espera_s: float = OPEN_WAIT_S) -> str:
    """Depois de ligar o JARVIS ao entrar: espera ele responder e abre a escolha. Devolve o que aconteceu."""
    pref = pref or preferencia_abrir()
    if pref == "nada":
        log.info("Ao entrar no Windows: nada a abrir (escolha do usuário).")
        return "nada"
    if shortcut_disabled():
        return "desativado"
    if not marcar_abertura(chave):
        log.info("Ao entrar no Windows: outro gatilho já abriu %s.", pref)
        return "ja-aberto"
    up = up or (lambda: backend_up() and front_up())
    tentativas = max(1, int(espera_s // 2))
    while not up():
        tentativas -= 1
        if tentativas <= 0:
            log.warning("Ao entrar no Windows: o JARVIS não respondeu a tempo; não abri %s.", pref)
            return "sem-jarvis"
        sleep(2)
    cmd = comando_abrir(pref, navegador=navegador if navegador is not None else navegador_app())
    if not cmd:
        log.warning("Ao entrar no Windows: sem o app nem um navegador para abrir %s.", pref)
        return "sem-programa"
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    (popen or subprocess.Popen)(cmd, cwd=str(ROOT), creationflags=flags, close_fds=True)  # noqa: S603 - lista fixa
    if not cmd[0].endswith("pythonw.exe"):
        oque = "a central"
    else:
        oque = "o app na tela de bloqueio" if "--bloqueio" in cmd else "o app com a ilha"
    log.info("Ao entrar no Windows: abri %s.", oque)
    return pref


def chave_entrada(boot: Optional[float], logon: Optional[float]) -> str:
    """Identifica esta entrada no Windows (hora em que o explorer nasceu; senão, a do PC ligado)."""
    return str(int(logon or boot or time.time() // 3600))


# --------------------------------------------------------------------------- V9.6.2: ligar e desligar o PC
ENTRADA_MARCA = ROOT / "logs" / "entrada_windows.json"  # lida pelo backend (modules/ligar_desligar.py)
DESLIGANDO_FLAG = ROOT / "logs" / "desligando.flag"  # gravada pelo backend quando o Windows avisa que vai desligar
DESLIGANDO_VALE_S = 600
# V9.6.2: no Windows, a data de um arquivo recém-gravado às vezes sai uma fração de segundo à frente do time.time();
# sem folga, a marca acabada de gravar parecia "do futuro" e o guardião podia religar com o PC desligando.
RELOGIO_FOLGA_S = 2


def marcar_entrada(chave: str, via: str = "", path: Optional[Path] = None, now: Optional[float] = None) -> bool:
    """Marca que o PC acabou de entrar no Windows. Uma vez por entrada: com a mesma chave, quem chega depois não
    troca nada (nem o "via"). Devolve se gravou."""
    path = path or ENTRADA_MARCA
    try:
        atual = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(atual, dict) and str(atual.get("chave")) == str(chave):
            return False
    except (OSError, ValueError):
        pass  # sem marca (ou ilegível): grava uma nova
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"at": now if now is not None else time.time(), "chave": str(chave),
                                   "via": via or "atalho"}), encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError as exc:
        log.warning("Não consegui marcar a entrada no Windows (%s): sem o aviso de sistema ligado.", exc)
        return False


def _windows_desligando() -> bool:
    """O próprio Windows diz que está desligando (GetSystemMetrics(SM_SHUTTINGDOWN))."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.user32.GetSystemMetrics(0x2000))
    except Exception:  # noqa: BLE001 - sem como perguntar: fica valendo a marca do backend
        return False


def _hora_que_ligou() -> Optional[float]:
    if os.name != "nt":
        return None
    try:
        import ctypes

        ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_ulonglong
        return time.time() - ctypes.windll.kernel32.GetTickCount64() / 1000
    except Exception:  # noqa: BLE001
        return None


def pc_desligando(now: Optional[float] = None, flag: Optional[Path] = None, boot: Optional[float] = None,
                  sistema: Optional[bool] = None) -> bool:
    """O PC está desligando? Nessa hora o guardião e o ouvido não religam o JARVIS. A marca do backend não vale se
    é de uma ligada anterior do PC ou tem mais de 10 min (desligamento cancelado sem ninguém apagar)."""
    if sistema if sistema is not None else _windows_desligando():
        return True
    try:
        mtime = (flag or DESLIGANDO_FLAG).stat().st_mtime
    except OSError:
        return False
    boot = boot if boot is not None else _hora_que_ligou()
    if boot and mtime < boot:
        return False
    return -RELOGIO_FOLGA_S <= (now or time.time()) - mtime < DESLIGANDO_VALE_S


def main(argv: list[str]) -> int:
    setup_logging()
    if "--liberar-porta" in argv:  # V9.6.8: chamado pelo Iniciar e pelo Parar
        return liberar_portas()
    via = argv[argv.index("--via") + 1] if "--via" in argv and argv.index("--via") + 1 < len(argv) else ""
    # V9.6.2: a tarefa agendada ("--via tarefa") segue a mesma regra da reserva ("--via run")
    via_run = via in ("run", "tarefa")
    label = "Tarefa agendada" if via == "tarefa" else "Gatilho reserva"
    called = "Tarefa agendada chamada" if via == "tarefa" else "Gatilho reserva chamado"
    boot = logon = None
    if "--logon" in argv:
        boot, logon = logon_times()
        note = logon_note(time.time(), boot, logon)
        log.info(note.replace("Atalho da Inicialização chamado", called, 1) if via_run else note)
        time.sleep(LOGON_DELAY_S)
    if via_run:
        # V9.6.1: gatilho reserva: dá a vez ao atalho e respeita quem o desativou
        time.sleep(RUN_EXTRA_DELAY_S)
        if shortcut_disabled():
            log.info("%s: o atalho do JARVIS está desativado na inicialização; não liguei.", label)
            return 0
        if backend_up() or starting_now():
            log.info("%s: o JARVIS já estava ligado ou ligando.", label)
            return 0
        log.warning("%s: ninguém ligou o JARVIS ao entrar no Windows; ligando por aqui.", label)
        marcar_entrada(chave_entrada(boot, logon), via)  # V9.6.2: o backend avisa "sistema ligado" (pela reserva)
        if not start_hidden():
            return 1
        abrir_ao_entrar(chave_entrada(boot, logon))  # V9.6.2: quem ligou abre a escolha do usuário
        return 0
    mode = mode_from_url(argv[argv.index("--url") + 1]) if "--url" in argv and argv.index("--url") + 1 < len(argv) else "site"
    if mode == "atualizar":  # V9.5.3: botão ⟳ ATUALIZAR E LIGAR da central
        log.info("Atualizando e ligando o JARVIS (botão da central).")
        return 0 if start_hidden(mode="atualizar") else 1
    if "--logon" in argv:
        marcar_entrada(chave_entrada(boot, logon))  # V9.6.2: antes de ligar, para o backend ler ao subir
    if backend_up():
        log.info("O JARVIS já estava ligado.")
    else:
        log.info("Ligando o JARVIS%s.", " (entrada no Windows)" if "--logon" in argv else "")
        if not start_hidden():
            return 1
    if "--logon" in argv:
        abrir_ao_entrar(chave_entrada(boot, logon))  # V9.6.2: só ao entrar no Windows (o botão do site não abre)
    return 0


if __name__ == "__main__":
    if os.name != "nt":
        print("Só no Windows.")
        sys.exit(1)
    note_local(f"chamado: {' '.join(sys.argv[1:]) or '(sem argumentos)'}")  # V9.6.1: antes de qualquer coisa
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:  # noqa: BLE001 - o pythonw não mostra erro: sem isto, a queda some sem rastro
        note_local("caiu:\n" + traceback.format_exc())
        sys.exit(1)
