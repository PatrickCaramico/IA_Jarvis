"""V9.6.2: gera o instalador do JARVIS (um único .exe) a partir deste repositório.

    python scripts\\instalador\\gerar_instalador.py                  # prepara e compila (precisa do Inno Setup 6)
    python scripts\\instalador\\gerar_instalador.py --so-preparar    # só monta a pasta de preparo (sem compilar)
    python scripts\\instalador\\gerar_instalador.py --com-bibliotecas # leva as bibliotecas junto (instala sem internet)

Passos:
  1. o código: ``git archive HEAD`` (só o que está commitado, nunca o .env, data/ ou arquivos soltos), filtrado pelas
     regras de ``pacote.json`` (sem mobile/, site/, testes...);
  2. o Python: o pacote oficial do NuGet (``versoes.json``), conferido pelo sha256, aberto em ``python/``;
  3. a interface: a pronta do site (scripts/prebuilt.py, mesma impressão digital do código) ou, se não der, o
     ``npm run build`` deste PC;
  4. (opcional) as bibliotecas do backend em rodas para Windows/Python 3.12 (``pip download``);
  5. o Inno Setup (``ISCC.exe``) compila ``jarvis.iss`` em ``dist-instalador\\JARVIS-Instalador-<versão>.exe``.

A pasta de preparo fica em ``build\\instalador`` (ignorada pelo Git). Só biblioteca padrão.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
REPO = AQUI.parents[1]
PREPARO = REPO / "build" / "instalador"
SAIDA = REPO / "dist-instalador"
ISCC_CANDIDATOS = (
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inno Setup 6" / "ISCC.exe",
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Inno Setup 6" / "ISCC.exe",
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
)


def passo(msg: str) -> None:
    print(f"==> {msg}", flush=True)


def _pacote_update():
    sys.path.insert(0, str(REPO / "backend"))
    import importlib.util

    spec = importlib.util.spec_from_file_location("jarvis_pacote_update", REPO / "backend" / "modules" / "pacote_update.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def versao() -> str:
    m = re.search(r'^VERSION\s*=\s*"([^"]+)"', (REPO / "backend" / "version.py").read_text(encoding="utf-8"), re.M)
    if not m:
        raise SystemExit("Não achei a versão em backend/version.py")
    return m.group(1)


def preparar_codigo(destino: Path) -> int:
    """git archive HEAD -> destino, filtrado por pacote.json. Devolve quantos arquivos."""
    pacote = _pacote_update()
    regras = pacote.regras(AQUI / "pacote.json")
    tar_bytes = subprocess.run(["git", "-C", str(REPO), "archive", "--format=tar", "HEAD"], capture_output=True,
                               check=True, timeout=300).stdout
    n = 0
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as tar:
        for item in tar.getmembers():
            if not item.isfile():
                continue
            rel = item.name.replace("\\", "/")
            if rel.startswith("/") or ".." in rel.split("/") or not pacote.entra(rel, regras):
                continue
            alvo = destino / rel
            alvo.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(item) as src, open(alvo, "wb") as out:
                shutil.copyfileobj(src, out)
            n += 1
    return n


def preparar_python(destino: Path, cache: Path) -> str:
    cfg = json.loads((AQUI / "versoes.json").read_text(encoding="utf-8"))["python"]
    cache.mkdir(parents=True, exist_ok=True)
    nupkg = cache / f"python.{cfg['versao']}.nupkg"
    if not nupkg.is_file():
        passo(f"baixando o Python {cfg['versao']} (NuGet)")
        req = urllib.request.Request(cfg["url"], headers={"User-Agent": "JARVIS-gerar-instalador"})
        with urllib.request.urlopen(req, timeout=300) as resp:  # noqa: S310 - endereço fixo do versoes.json
            nupkg.write_bytes(resp.read())
    sha = hashlib.sha256(nupkg.read_bytes()).hexdigest()
    if sha != cfg["sha256"]:
        nupkg.unlink()
        raise SystemExit(f"O Python baixado não confere (sha256 {sha}). Nada foi gerado.")
    with zipfile.ZipFile(nupkg) as z:
        for item in z.infolist():
            if not item.filename.startswith("tools/") or item.filename.endswith("/"):
                continue
            rel = item.filename[len("tools/"):]
            if ".." in rel.split("/"):
                continue
            alvo = destino / rel
            alvo.parent.mkdir(parents=True, exist_ok=True)
            with z.open(item) as src, open(alvo, "wb") as out:
                shutil.copyfileobj(src, out)
    return cfg["versao"]


def preparar_interface(app: Path) -> None:
    """A interface montada: a pronta do site (mesma impressão do código) ou o build deste PC."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("jarvis_prebuilt", REPO / "scripts" / "prebuilt.py")
    prebuilt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prebuilt)
    if prebuilt.fetch(app / "frontend", log=lambda m: print("   ", m.strip()), wait_s=30):
        return
    passo("a interface pronta do site não confere com este código: montando aqui (npm run build)")
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm:
        raise SystemExit("Sem o Node/npm para montar a interface. Instale o Node ou publique o site antes.")
    subprocess.run([npm, "run", "build"], cwd=str(REPO / "frontend"), check=True, timeout=900)
    shutil.copytree(REPO / "frontend" / "dist", app / "frontend" / "dist", dirs_exist_ok=True)


def preparar_rodas(app: Path, destino: Path, python_versao: str) -> None:
    passo("baixando as bibliotecas para levar junto (Windows, Python 3.12)")
    py_curta = "".join(python_versao.split(".")[:2])
    subprocess.run([sys.executable, "-m", "pip", "download", "--disable-pip-version-check", "--only-binary=:all:",
                    "--platform", "win_amd64", "--python-version", py_curta, "--implementation", "cp",
                    "-r", str(app / "backend" / "requirements.txt"), "-d", str(destino),
                    "pywebview==5.3.2", "pillow==11.0.0"],  # V9.6.2: e as do app com a ilha
                   check=True, timeout=1800)


def achar_iscc(dado: str = "") -> Path | None:
    for cand in ([Path(dado)] if dado else []) + list(ISCC_CANDIDATOS):
        if cand.is_file():
            return cand
    found = shutil.which("ISCC") or shutil.which("iscc")
    return Path(found) if found else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Gera o instalador do JARVIS.")
    ap.add_argument("--so-preparar", action="store_true", help="monta a pasta de preparo e não compila")
    ap.add_argument("--com-bibliotecas", action="store_true", help="leva as bibliotecas (instala sem internet)")
    ap.add_argument("--iscc", default="", help="caminho do ISCC.exe (Inno Setup 6)")
    a = ap.parse_args(argv)

    v = versao()
    passo(f"JARVIS {v}: preparando em {PREPARO}")
    if PREPARO.exists():
        shutil.rmtree(PREPARO)
    app, python, rodas = PREPARO / "app", PREPARO / "python", PREPARO / "rodas"
    app.mkdir(parents=True)
    rodas.mkdir()
    passo("código (git archive HEAD)")
    print(f"    {preparar_codigo(app)} arquivos")
    pv = preparar_python(python, REPO / "build" / "cache")
    passo(f"Python {pv} pronto")
    passo("interface montada")
    preparar_interface(app)
    if a.com_bibliotecas:
        preparar_rodas(app, rodas, pv)
    (PREPARO / "versao.txt").write_text(v, encoding="utf-8")
    if a.so_preparar:
        passo("pronto (sem compilar). Compile com: ISCC.exe /DAppVersion=" + v + " scripts\\instalador\\jarvis.iss")
        return 0
    iscc = achar_iscc(a.iscc)
    if not iscc:
        print("Inno Setup 6 não encontrado. Instale em https://jrsoftware.org/isdl.php (ou: winget install "
              "JRSoftware.InnoSetup) e rode de novo, ou passe --iscc.")
        return 2
    SAIDA.mkdir(exist_ok=True)
    passo(f"compilando com {iscc}")
    subprocess.run([str(iscc), f"/DAppVersion={v}", f"/DPreparo={PREPARO}", f"/O{SAIDA}", str(AQUI / "jarvis.iss")],
                   check=True, timeout=1800)
    passo(f"instalador: {SAIDA / f'JARVIS-Instalador-{v}.exe'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
