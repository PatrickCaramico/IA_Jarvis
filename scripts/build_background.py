"""V8.2.3: monta a interface nova (npm run build) em SEGUNDO PLANO, com o JARVIS já ligado.

O Iniciar-JARVIS.bat chama isto quando a interface pronta do site não serviu: o JARVIS liga na hora com a
interface atual e esta monta a nova sem segurar nada. Registro em logs/build.log. Não roda dois ao mesmo tempo.

V8.3.1: antes de montar no PC (que no PC do Patrick leva mais de 10 minutos), tenta de novo a interface PRONTA do
site por até 10 minutos: logo depois de uma versão nova o site ainda está montando, e o .bat só esperava 20 s.

V9.6.2: antes de montar, instala as bibliotecas da interface quando o package-lock.json mudou (a biblioteca de PDFs
trouxe o pdfjs-dist). Antes só o .bat instalava, e só quando faltava o vite: a montagem falharia sem o pdfjs-dist
e a interface nova não chegaria. A marca fica em node_modules/.jarvis-deps.sha.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
LOGS = ROOT / "logs"
LOCK = LOGS / "build.running"
MAX_AGE = 20 * 60
PREBUILT_WAIT = 10 * 60
INSTALL_TIMEOUT = 15 * 60


def deps_fingerprint() -> str:
    """Impressão digital das bibliotecas pedidas (package-lock.json, ou o package.json). "" = sem projeto."""
    for name in ("package-lock.json", "package.json"):
        path = FRONTEND / name
        if path.exists():
            return hashlib.sha1(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return ""


def deps_stale() -> bool:
    wanted = deps_fingerprint()
    if not wanted:
        return False
    try:
        return (FRONTEND / "node_modules" / ".jarvis-deps.sha").read_text(encoding="utf-8").strip() != wanted
    except OSError:
        return True


def ensure_deps(npm: str, out) -> bool:
    """npm install quando as bibliotecas pedidas mudaram (com prazo). True = pode montar."""
    if not deps_stale():
        return True
    out.write("Instalando as bibliotecas da interface (npm install)...\n")
    out.flush()
    try:
        code = subprocess.run([npm, "install", "--no-audit", "--no-fund"], cwd=str(FRONTEND), stdout=out,  # noqa: S603
                              stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=INSTALL_TIMEOUT,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    except subprocess.TimeoutExpired:
        out.write(f"npm install passou de {INSTALL_TIMEOUT // 60} min\n")
        return False
    if code != 0:
        out.write(f"npm install falhou (código {code})\n")
        return False
    (FRONTEND / "node_modules").mkdir(exist_ok=True)
    (FRONTEND / "node_modules" / ".jarvis-deps.sha").write_text(deps_fingerprint(), encoding="utf-8")
    return True


def try_prebuilt(out, wait_s: float = PREBUILT_WAIT) -> bool:
    """A interface pronta do site (scripts/prebuilt.py), esperando o site terminar de montar."""
    try:
        import importlib.util

        spec = importlib.util.spec_from_file_location("jarvis_prebuilt", ROOT / "scripts" / "prebuilt.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        def log(msg: str) -> None:
            out.write(msg.strip() + "\n")
            out.flush()
        return bool(mod.fetch(FRONTEND, log=log, wait_s=wait_s))
    except Exception as exc:  # noqa: BLE001
        out.write(f"Interface pronta indisponível: {exc}\n")
        return False


def _lower_priority(level: int = 0x00004000) -> None:
    """V8.7.2: roda em prioridade baixa no Windows (não engasga o vídeo/jogo que você estiver usando)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        k32.SetPriorityClass(k32.GetCurrentProcess(), level)
    except Exception:  # noqa: BLE001
        return


def main() -> int:
    _lower_priority(0x00000040)  # IDLE: montar a interface só usa o processador que estiver sobrando
    LOGS.mkdir(exist_ok=True)
    if LOCK.exists() and time.time() - LOCK.stat().st_mtime < MAX_AGE:
        return 0  # já tem uma montagem rodando
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm:
        return 1
    LOCK.write_text(str(os.getpid()))
    try:
        with open(LOGS / "build.log", "w", encoding="utf-8", errors="replace") as out:
            out.write(f"Montando a interface nova em segundo plano ({time.strftime('%d/%m %H:%M:%S')})\n")
            out.flush()
            started = time.time()
            if try_prebuilt(out):
                out.write(f"\nFim: interface pronta do site instalada em {time.time() - started:.0f} s (sem montar no PC)\n")
                return 0
            if not ensure_deps(npm, out):
                out.write(f"\nFim: código 1 em {time.time() - started:.0f} s (bibliotecas não instaladas)\n")
                return 1
            out.write("Montando aqui no PC (npm run build)...\n")
            out.flush()
            code = subprocess.call([npm, "run", "build"], cwd=str(FRONTEND), stdout=out, stderr=subprocess.STDOUT,  # noqa: S603
                                   stdin=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | (0x40 if sys.platform == "win32" else 0))
            out.write(f"\nFim: código {code} em {time.time() - started:.0f} s\n")
        return code
    finally:
        LOCK.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
