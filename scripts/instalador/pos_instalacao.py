"""V9.6.2: o que o instalador roda depois de copiar os arquivos (e antes de desinstalar).

Roda com o Python que vem dentro do instalador (``%LOCALAPPDATA%\\JARVIS\\python``), então só usa a biblioteca padrão:

    python pos_instalacao.py --app "%LOCALAPPDATA%\\JARVIS\\app" [--migrar-de PASTA] [--inicializacao]
    python pos_instalacao.py --app ... --parar          # antes de atualizar a instalação (o Python fica livre)
    python pos_instalacao.py --app ... --desinstalar    # desliga e tira os gatilhos da inicialização

Etapas (cada uma anota em ``%LOCALAPPDATA%\\JARVIS\\instalacao.log``):
  1. ambiente: ``backend\\venv`` criado a partir do Python embutido (fora do OneDrive);
  2. bibliotecas: ``pip install -r requirements.txt`` (das rodas que vieram no instalador, se houver; senão da
     internet) e a impressão digital que o Iniciar-JARVIS.bat confere (``venv\\.jarvis-req.sha``);
  3. interface: já vem montada no instalador; se faltar, baixa a pronta do site (scripts/prebuilt.py);
  4. ``instalacao.json`` (é o que faz a atualização ir pelo pacote, sem Git) e o manifesto do código;
  5. migração da pasta antiga, se o usuário pediu (scripts/instalador/migrar.py);
  6. ligar com o Windows (os três gatilhos da V9.6.2, backend/modules/autostart.py), se o usuário pediu;
  7. o app do Windows com a ilha (desktop/jarvis_desktop.py): o ambiente dele (``desktop/.venv``, com o pywebview)
     e o ícone. O atalho "JARVIS" do Menu Iniciar abre o app (não o site).
Sai com 0 se o JARVIS ficou pronto para ligar; 1 se uma etapa essencial (1 ou 2) falhou.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

PIP_TIMEOUT_S = 40 * 60
STEP_TIMEOUT_S = 10 * 60
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _log_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "JARVIS"
    base.mkdir(parents=True, exist_ok=True)
    return base / "instalacao.log"


def anotar(msg: str) -> None:
    linha = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(linha, flush=True)
    try:
        with open(_log_path(), "a", encoding="utf-8") as f:
            f.write(linha + "\n")
    except OSError:
        pass


def rodar(cmd: list[str], timeout: int = STEP_TIMEOUT_S, cwd: Optional[Path] = None) -> bool:
    """Roda sem janela e sem shell; a saída vai para o registro (só o fim, para não lotar)."""
    try:
        done = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=timeout,
                              encoding="utf-8", errors="replace", creationflags=SEM_JANELA, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        anotar(f"  falhou: {type(exc).__name__}: {exc}")
        return False
    if done.returncode != 0:
        anotar(f"  saiu com {done.returncode}: {(done.stderr or done.stdout or '').strip()[-800:]}")
    return done.returncode == 0


def venv_python(app: Path) -> Path:
    return app / "backend" / "venv" / "Scripts" / ("python.exe" if os.name == "nt" else "python")


def req_sha(requirements: Path) -> str:
    """A mesma impressão do Iniciar-JARVIS.bat (certutil -hashfile SHA256: hex minúsculo)."""
    return hashlib.sha256(requirements.read_bytes()).hexdigest()


def _modulo(path: Path, nome: str):
    spec = importlib.util.spec_from_file_location(nome, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------- etapas
def criar_ambiente(app: Path, python: Path) -> bool:
    if venv_python(app).is_file():
        anotar("1/7 ambiente Python: já existe")
        return True
    anotar("1/7 criando o ambiente Python")
    return rodar([str(python), "-m", "venv", str(app / "backend" / "venv")])


def instalar_bibliotecas(app: Path, rodas: Optional[Path] = None) -> bool:
    req = app / "backend" / "requirements.txt"
    py = str(venv_python(app))
    anotar("2/7 instalando as bibliotecas (pode levar alguns minutos)")
    base = [py, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "-r", str(req)]
    ok = False
    if rodas and rodas.is_dir() and any(rodas.iterdir()):
        ok = rodar(base + ["--no-index", "--find-links", str(rodas)], timeout=PIP_TIMEOUT_S)
        if not ok:
            anotar("  as bibliotecas do instalador não bastaram: tentando pela internet")
    if not ok:
        ok = rodar(base, timeout=PIP_TIMEOUT_S)
    if ok:
        (app / "backend" / "venv" / ".jarvis-req.sha").write_text(req_sha(req) + "\r\n", encoding="ascii")
    return ok


def garantir_interface(app: Path) -> bool:
    if (app / "frontend" / "dist" / "index.html").is_file():
        anotar("3/7 interface: já veio pronta")
        return True
    anotar("3/7 baixando a interface pronta do site")
    return rodar([str(venv_python(app)), str(app / "scripts" / "prebuilt.py"), str(app / "frontend")])


def marcar_instalacao(app: Path, python: Path) -> None:
    anotar("4/7 anotando a instalação")
    import re

    try:
        versao = re.search(r'^VERSION\s*=\s*"([^"]+)"', (app / "backend" / "version.py").read_text(encoding="utf-8"),
                           re.M).group(1)
    except (OSError, AttributeError):
        versao = ""
    marker = {"tipo": "instalador", "versao": versao, "instalado_em": time.strftime("%Y-%m-%d %H:%M"),
              "python": str(python)}
    (app / "instalacao.json").write_text(json.dumps(marker, ensure_ascii=False, indent=2), encoding="utf-8")
    pacote = _modulo(app / "backend" / "modules" / "pacote_update.py", "jarvis_pacote_update")
    regras = pacote.regras(app / "scripts" / "instalador" / "pacote.json")
    estado = app / ".atualizacao"
    estado.mkdir(exist_ok=True)
    (estado / "manifesto.json").write_text(json.dumps(pacote.manifesto(app, regras), ensure_ascii=False),
                                           encoding="utf-8")


def migrar_de(app: Path, origem: Path) -> bool:
    anotar(f"5/7 trazendo os dados de {origem}")
    return rodar([str(venv_python(app)), str(app / "scripts" / "instalador" / "migrar.py"),
                  "--origem", str(origem), "--destino", str(app)], timeout=STEP_TIMEOUT_S)


def ligar_com_windows(app: Path, ligar: bool) -> bool:
    acao = "instalar" if ligar else "status"
    anotar(f"6/7 ligar junto com o Windows: {'sim' if ligar else 'não'}")
    if not ligar:
        return True
    return rodar([str(venv_python(app)), str(app / "backend" / "modules" / "autostart.py"), acao])


APP_LIBS = ("pywebview==5.3.2", "pillow==11.0.0")  # as mesmas do scripts/desktop/build_exe.ps1


def instalar_app(app: Path, python: Path, rodas: Optional[Path] = None) -> bool:
    """O app com a ilha: ambiente próprio (como o Gerar-App-Windows.bat) e o ícone do atalho."""
    desk = app / "desktop"
    vpy = desk / ".venv" / "Scripts" / ("python.exe" if os.name == "nt" else "python")
    anotar("7/7 instalando o app do Windows com a ilha")
    if not vpy.is_file() and not rodar([str(python), "-m", "venv", str(desk / ".venv")]):
        return False
    base = [str(vpy), "-m", "pip", "install", "--disable-pip-version-check", "--no-input", *APP_LIBS]
    ok = bool(rodas and rodas.is_dir() and any(rodas.iterdir())
              and rodar(base + ["--no-index", "--find-links", str(rodas)], timeout=PIP_TIMEOUT_S))
    if not ok and not rodar(base, timeout=PIP_TIMEOUT_S):
        return False
    png, ico = app / "frontend" / "public" / "brand" / "avatar-512.png", desk / "jarvis.ico"
    if png.is_file() and not ico.is_file():
        rodar([str(vpy), "-c", "import sys; from PIL import Image; Image.open(sys.argv[1]).save(sys.argv[2], "
               "sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])", str(png), str(ico)])
    return True


def parar(app: Path) -> None:
    """Desliga o JARVIS DESTA instalação (guardião e ouvido pelo pid; backend e interface só se forem daqui)."""
    anotar("parando o JARVIS desta instalação")
    for nome in ("guardiao.pid", "ouvido.pid"):
        pid_file = app / "logs" / nome
        try:
            pid = int(pid_file.read_text(encoding="ascii").strip())
        except (OSError, ValueError):
            continue
        rodar(["taskkill", "/PID", str(pid), "/T", "/F"], timeout=30)
    if os.name != "nt":
        return
    # Os processos nas portas do JARVIS, mas só os que rodam o Python desta instalação (nunca outro programa)
    script = ("$app=$env:JARVIS_APP; $root=(Split-Path $app -Parent); "
              "Get-NetTCPConnection -LocalPort 8000,8443,5173,5443 -State Listen -ErrorAction SilentlyContinue | "
              "Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object { "
              "$p=Get-Process -Id $_ -ErrorAction SilentlyContinue; "
              "if ($p -and $p.Path -and $p.Path.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) "
              "{ Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue } }")
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       env={**os.environ, "JARVIS_APP": str(app)}, capture_output=True, timeout=60,
                       creationflags=SEM_JANELA, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        anotar(f"  não consegui conferir as portas: {exc}")
    try:
        (app / "logs" / "iniciar.lock").rmdir()
    except OSError:
        pass


def desinstalar(app: Path) -> None:
    parar(app)
    anotar("tirando o JARVIS da inicialização do Windows")
    py = venv_python(app)
    if py.is_file():
        rodar([str(py), str(app / "backend" / "modules" / "autostart.py"), "remover"])


def instalar(app: Path, python: Path, origem: Optional[Path], inicializacao: bool, rodas: Optional[Path]) -> int:
    anotar(f"instalando em {app}")
    if not criar_ambiente(app, python):
        anotar("ERRO: não consegui criar o ambiente Python")
        return 1
    if not instalar_bibliotecas(app, rodas):
        anotar("ERRO: não consegui instalar as bibliotecas (confira a internet e rode o instalador de novo)")
        return 1
    if not garantir_interface(app):
        anotar("AVISO: sem a interface local; a central abre pelo site mesmo assim")
    marcar_instalacao(app, python)
    if origem:
        if not migrar_de(app, origem):
            anotar("AVISO: a migração teve erros; veja data/migracao.json (a pasta antiga ficou intacta)")
        if not inicializacao:
            # Os gatilhos da pasta antiga (mesmos nomes) ligariam o JARVIS velho ao entrar no Windows, brigando pela
            # porta 8000 com o novo: sem a inicialização marcada, eles saem (o usuário liga de novo em Configurações)
            anotar("  tirando da inicialização os gatilhos da pasta antiga")
            rodar([str(venv_python(app)), str(app / "backend" / "modules" / "autostart.py"), "remover"])
    else:
        anotar("5/7 migração: não pedida")
    if not ligar_com_windows(app, inicializacao):
        anotar("AVISO: não consegui ligar junto com o Windows; dá para ligar em Configurações")
    if not instalar_app(app, python, rodas):
        anotar("AVISO: o app com a ilha não foi instalado (precisa de internet); a central abre no navegador")
    anotar("pronto")
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True)
    ap.add_argument("--python", default=sys.executable)
    ap.add_argument("--migrar-de", default="")
    ap.add_argument("--inicializacao", action="store_true")
    ap.add_argument("--rodas", default="")
    ap.add_argument("--parar", action="store_true")
    ap.add_argument("--desinstalar", action="store_true")
    a = ap.parse_args(argv)
    app = Path(a.app).resolve()
    if a.parar:
        parar(app)
        return 0
    if a.desinstalar:
        desinstalar(app)
        return 0
    origem = Path(a.migrar_de) if a.migrar_de.strip() else None
    return instalar(app, Path(a.python), origem, a.inicializacao, Path(a.rodas) if a.rodas else None)


if __name__ == "__main__":
    sys.exit(main())
