"""V9.6.3 (mobile): as decisões do app Android rodando de verdade (Java comum, sem aparelho nem emulador)."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2] / "mobile"


def _jdk(nome: str) -> str:
    exe = nome + (".exe" if os.name == "nt" else "")
    for casa in (os.environ.get("JAVA_HOME"), Path.home() / ".jarvis-android" / "jdk"):
        if casa and (Path(casa) / "bin" / exe).exists():
            return str(Path(casa) / "bin" / exe)
    return shutil.which(nome) or ""


def test_regras_do_app(tmp_path):
    javac, java = _jdk("javac"), _jdk("java")
    if not javac or not java:
        if os.environ.get("CI"):
            pytest.fail("O CI precisa de um JDK para testar o app.")
        pytest.skip("Sem JDK neste computador.")
    fontes = [RAIZ / "android" / "src" / "com" / "patrick" / "jarvis" / "Regras.java", RAIZ / "testes" / "RegrasTeste.java"]
    r = subprocess.run([javac, "-encoding", "UTF-8", "-d", str(tmp_path), *map(str, fontes)], capture_output=True, text=True, timeout=90)
    assert r.returncode == 0, r.stderr
    r = subprocess.run([java, "-cp", str(tmp_path), "com.patrick.jarvis.RegrasTeste"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and r.stdout.startswith("ok "), r.stdout + r.stderr
