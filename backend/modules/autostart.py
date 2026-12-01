"""V8.11: ligar o JARVIS junto com o Windows (sem janela e sem abrir aba).

Cria (ou apaga) o atalho "JARVIS.lnk" na pasta Inicializar do usuário (sem administrador). Ao entrar no Windows,
o atalho roda o scripts/ligar_jarvis.py com o pythonw (sem console): ele espera o Windows assentar e chama o
Iniciar-JARVIS.bat no modo "site" (liga tudo em segundo plano, sem abrir aba nova). O guardião (scripts/guardiao.py)
mantém o JARVIS no ar depois disso.

V9.6: o Windows pode DESATIVAR o atalho sem apagá-lo (Gerenciador de Tarefas › Aplicativos de inicialização, ou o
próprio Windows). Antes o JARVIS só conferia se o arquivo existia: a tela dizia "ligado" e ele não ligava mais com
o Windows (aconteceu de 24/11 a 30/11). Agora status() traz "blocked", o aviso aparece em Configurações e na voz, e
ligar de novo pelo JARVIS (enable) reativa a entrada. Sozinho, ele NÃO reativa: pode ter sido escolha do usuário.

V9.6.1: um segundo gatilho, a entrada "JARVIS (reserva)" em HKCU\\...\\Run. Em 01/12/2026 o atalho estava ativo e
mesmo assim o JARVIS não ligou ao entrar no Windows (sem nenhum registro). A reserva chama o ligar_jarvis.py com
"--via run": ele espera um pouco, não faz nada se o atalho já ligou e respeita o atalho desativado. Ligar/desligar
cuida dos dois; o backend cria a reserva sozinho quando o atalho existe e ela ainda não (sem reativar nada).

Liga/desliga: Configurações › Diagnóstico & Backup › Inicialização, "liga o JARVIS junto com o Windows" (skill) ou
Instalar-JARVIS-no-Windows.bat / Remover-JARVIS-do-Windows.bat.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

log = logging.getLogger("jarvis.autostart")

ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "scripts" / "ligar_jarvis.py"
SHORTCUT_NAME = "JARVIS.lnk"
PS_TIMEOUT_S = 20
# V9.6: onde o Windows guarda "habilitado/desabilitado" de cada item da pasta Inicializar. 1º byte par = habilitado
# (02), ímpar = desabilitado (03); os 8 bytes seguintes são a data em que foi desabilitado.
APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder"
APPROVED_ON = bytes([2] + [0] * 11)
# V9.6.1: o gatilho reserva (entrada "Run" do registro) e onde o Windows guarda se ela está desativada
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
RUN_NAME = "JARVIS (reserva)"
BLOCKED_MESSAGE = ("O Windows desativou o JARVIS nos aplicativos de inicialização. Ligue de novo aqui para ele voltar "
                   "a ligar junto com o Windows.")


def _is_windows() -> bool:
    return os.name == "nt"


def startup_dir() -> Optional[Path]:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def shortcut_path() -> Optional[Path]:
    folder = startup_dir()
    return folder / SHORTCUT_NAME if folder else None


def pythonw() -> Optional[Path]:
    """O pythonw.exe do ambiente do JARVIS (roda sem abrir janela de console)."""
    for cand in (ROOT / "backend" / "venv" / "Scripts" / "pythonw.exe", Path(sys.executable).with_name("pythonw.exe")):
        if cand.is_file():
            return cand
    return None


def _read_approved() -> Optional[bytes]:
    """O valor do JARVIS.lnk em StartupApproved (None = o Windows nunca mexeu nele = habilitado)."""
    if not _is_windows():
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED_KEY) as key:
            value, _ = winreg.QueryValueEx(key, SHORTCUT_NAME)
            return bytes(value) if isinstance(value, (bytes, bytearray)) else None
    except OSError:
        return None


def _write_approved(value: bytes) -> None:
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, APPROVED_KEY) as key:
        winreg.SetValueEx(key, SHORTCUT_NAME, 0, winreg.REG_BINARY, value)


def run_command(pyw: Path) -> str:
    """V9.6.1: o comando do gatilho reserva (caminhos fixos, entre aspas)."""
    return f'"{pyw}" "{LAUNCHER}" --logon --via run'


def _read_run() -> Optional[str]:
    """O comando gravado na entrada reserva (None = não existe)."""
    if not _is_windows():
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, RUN_NAME)
            return str(value) if value else None
    except OSError:
        return None


def _write_run(command: Optional[str]) -> None:
    """Grava (ou apaga, com None) a entrada reserva."""
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if command is None:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass
        else:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, command)


def _read_run_approved() -> Optional[bytes]:
    if not _is_windows():
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_APPROVED_KEY) as key:
            value, _ = winreg.QueryValueEx(key, RUN_NAME)
            return bytes(value) if isinstance(value, (bytes, bytearray)) else None
    except OSError:
        return None


def _write_run_approved(value: bytes) -> None:
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_APPROVED_KEY) as key:
        winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_BINARY, value)


def run_blocked() -> bool:
    """V9.6.1: a entrada reserva existe, mas foi desativada (Gerenciador de Tarefas)?"""
    try:
        value = _read_run_approved()
    except Exception:  # noqa: BLE001 - sem como ler: não acusa bloqueio
        log.exception("Não consegui ler se a entrada reserva do JARVIS está desativada")
        return False
    return bool(value) and value[0] % 2 == 1


def blocked() -> bool:
    """V9.6: o atalho existe, mas o Windows o desativou na inicialização?"""
    try:
        value = _read_approved()
    except Exception:  # noqa: BLE001 - sem como ler: não acusa bloqueio
        log.exception("Não consegui ler se o Windows desativou o JARVIS na inicialização")
        return False
    return bool(value) and value[0] % 2 == 1


def status() -> dict:
    path = shortcut_path()
    available = _is_windows() and path is not None and pythonw() is not None
    exists = bool(path and path.is_file())
    run = _read_run() if available else None
    # V9.6.1: desativar qualquer um dos dois (atalho ou reserva) conta como "o usuário/Windows desativou"
    is_blocked = available and ((exists and blocked()) or (run is not None and run_blocked()))
    message = "" if available else "Ligar junto com o Windows só funciona no PC com Windows."
    return {"available": available, "enabled": exists and not is_blocked, "blocked": is_blocked,
            "backup": run is not None and not is_blocked,
            "message": BLOCKED_MESSAGE if is_blocked else message}


def _unblock() -> bool:
    """Reativa a entrada desativada pelo Windows (só quando o usuário pede para ligar)."""
    if not blocked() and not run_blocked():
        return True
    try:
        if blocked():
            _write_approved(APPROVED_ON)
        if run_blocked():
            _write_run_approved(APPROVED_ON)
    except OSError:
        log.exception("Não consegui reativar o JARVIS na inicialização do Windows")
        return False
    log.info("JARVIS reativado nos aplicativos de inicialização do Windows.")
    return not blocked() and not run_blocked()


def ensure_backup() -> bool:
    """V9.6.1: cria o gatilho reserva quando o atalho está ativo e a reserva ainda não existe (instalações antigas).
    Nunca reativa nada: se a reserva foi desativada, fica como está. Devolve se criou."""
    st = status()
    if not st["enabled"] or _read_run() is not None:
        return False
    try:
        _write_run(run_command(pythonw()))
    except OSError:
        log.exception("Não consegui criar o gatilho reserva da inicialização")
        return False
    log.info("Gatilho reserva da inicialização criado (%s).", RUN_NAME)
    return True


def enable() -> dict:
    """Cria o atalho na Inicialização. Os caminhos vão por variável de ambiente (nada é montado como comando)."""
    st = status()
    if not st["available"]:
        return {**st, "ok": False}
    path, pyw = shortcut_path(), pythonw()
    path.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "JARVIS_LNK": str(path), "JARVIS_PYW": str(pyw), "JARVIS_ARGS": f'"{LAUNCHER}" --logon',
           "JARVIS_DIR": str(ROOT)}
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:JARVIS_LNK); $s.TargetPath=$env:JARVIS_PYW; "
              "$s.Arguments=$env:JARVIS_ARGS; $s.WorkingDirectory=$env:JARVIS_DIR; $s.WindowStyle=7; "
              "$s.Description='JARVIS - liga junto com o Windows'; $s.Save()")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], env=env, capture_output=True,
                       timeout=PS_TIMEOUT_S, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
    except (OSError, subprocess.SubprocessError):
        log.exception("Não consegui criar o atalho da Inicialização")
    try:
        if _read_run() != run_command(pyw):
            _write_run(run_command(pyw))  # V9.6.1: o gatilho reserva
    except OSError:
        log.exception("Não consegui criar o gatilho reserva da inicialização")  # o atalho sozinho ainda liga
    ok = path.is_file() and _unblock()
    if ok:
        log.info("JARVIS vai ligar junto com o Windows (%s).", path)
    return {**status(), "ok": ok, "message": "" if ok else "Não consegui ligar o JARVIS na Inicialização do Windows."}


def disable() -> dict:
    path = shortcut_path()
    try:
        if _read_run() is not None:
            _write_run(None)  # V9.6.1: apaga o gatilho reserva junto
        if path and path.is_file():
            path.unlink()
            log.info("JARVIS não liga mais junto com o Windows.")
    except OSError:
        log.exception("Não consegui apagar o atalho da Inicialização")
        return {**status(), "ok": False, "message": "Não consegui apagar o atalho da Inicialização."}
    return {**status(), "ok": True}


if __name__ == "__main__":  # Instalar-JARVIS-no-Windows.bat / Remover-JARVIS-do-Windows.bat
    action = sys.argv[1] if len(sys.argv) > 1 else "status"
    result = enable() if action == "instalar" else disable() if action == "remover" else status()
    print("OK" if result.get("ok", result.get("enabled")) else "ERRO", result.get("message", ""))
    sys.exit(0 if result.get("ok", True) else 1)
