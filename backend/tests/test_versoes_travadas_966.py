"""V9.6.6: versões travadas. O requirements.txt é gerado do requirements.in e só muda de propósito (ou pelo Dependabot)."""
import json
import re
from pathlib import Path

import yaml
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

RAIZ = Path(__file__).resolve().parents[2]
BACKEND = RAIZ / "backend"
FRONTEND = RAIZ / "frontend"
TRAVADO = (BACKEND / "requirements.txt").read_text(encoding="utf-8")


def _requisitos(nome: str) -> list[Requirement]:
    linhas = (BACKEND / nome).read_text(encoding="utf-8").splitlines()
    limpas = (re.sub(r"(^|\s)#.*$", "", linha).strip() for linha in linhas)
    return [Requirement(linha) for linha in limpas if linha]


def _no_pc(reqs, python="3.12"):
    """Só o que o pip instalaria no Windows com este Python."""
    pc = {"sys_platform": "win32", "platform_system": "Windows", "os_name": "nt", "python_version": python,
          "python_full_version": f"{python}.0", "platform_python_implementation": "CPython",
          "implementation_name": "cpython"}
    return [r for r in reqs if r.marker is None or r.marker.evaluate(pc)]


def test_toda_versao_e_exata():
    for r in _requisitos("requirements.txt"):
        assert re.fullmatch(r"==[^*,]+", str(r.specifier)), f"{r} não está travado: gere de novo com o uv"


def test_o_txt_atende_ao_in_no_windows():
    """Mudou o .in e esqueceu de gerar o .txt? Falha aqui, e não no PC."""
    for python in ("3.11", "3.12", "3.13"):
        travadas = {}
        for r in _no_pc(_requisitos("requirements.txt"), python):
            nome = canonicalize_name(r.name)
            assert nome not in travadas, f"{nome} com duas versões no Python {python}"
            travadas[nome] = str(r.specifier).removeprefix("==")
        for r in _no_pc(_requisitos("requirements.in"), python):
            versao = travadas.get(canonicalize_name(r.name))
            assert versao, f"{r.name} está no .in e falta no .txt"
            assert r.specifier.contains(versao, prereleases=True), f"{r.name} {versao} não atende a {r.specifier}"


def test_o_que_e_so_do_windows_continua_no_arquivo():
    """O arquivo é gerado também no Linux (Dependabot): sem o --universal, essas sumiriam em silêncio."""
    assert "uv pip compile --universal --python-version=3.11" in TRAVADO.split("\naio", 1)[0]
    assert {"pycaw", "comtypes"} <= {canonicalize_name(r.name) for r in _no_pc(_requisitos("requirements.txt"))}


def test_o_bat_e_o_instalador_continuam_lendo_o_requirements_txt():
    bat = (RAIZ / "Iniciar-JARVIS.bat").read_text(encoding="utf-8", errors="replace")
    assert 'certutil -hashfile "%BACKEND%\\requirements.txt" SHA256' in bat
    assert '-m pip install --disable-pip-version-check -r "%BACKEND%\\requirements.txt"' in bat
    assert "requirements.in" not in bat


def test_eslint_vem_do_package_lock():
    pkg = json.loads((FRONTEND / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((FRONTEND / "package-lock.json").read_text(encoding="utf-8"))
    assert pkg["scripts"]["lint"] == "eslint ."
    assert "eslint" in pkg["devDependencies"]
    assert lock["packages"][""]["devDependencies"]["eslint"] == pkg["devDependencies"]["eslint"]
    assert lock["packages"]["node_modules/eslint"]["version"]


def test_dependabot_semanal_e_agrupado():
    conf = yaml.safe_load((RAIZ / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    por_tipo = {u["package-ecosystem"]: u for u in conf["updates"]}
    assert set(por_tipo) == {"uv", "npm", "github-actions"}
    assert por_tipo["uv"]["directory"] == "/backend"
    assert por_tipo["npm"]["directories"] == ["/frontend", "/"]
    for u in conf["updates"]:
        assert u["schedule"]["interval"] == "weekly" and u["groups"]
