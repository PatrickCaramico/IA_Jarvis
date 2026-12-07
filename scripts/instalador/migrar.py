"""V9.6.2: traz os dados de um JARVIS que já roda numa pasta (ex.: o clone dentro do OneDrive) para a instalação nova.

    python migrar.py --detectar                       # mostra as pastas antigas encontradas
    python migrar.py --origem "C:\\...\\JARVIS_v4.1" --destino "%LOCALAPPDATA%\\JARVIS\\app"

O que vem: a pasta ``data/`` inteira (rosto, perfis, PIN, preferências, memória, listas, tokens do Spotify/Google,
certificados, cofre), o ``.env`` e o app Android gerado (``mobile/dist/JARVIS.apk``). Regras, para não perder nada:

- COPIA, nunca move nem apaga: a pasta antiga fica como está (ganha só um aviso, ``JARVIS-MIGRADO.txt``);
- arquivo que já existe no destino e é diferente não é sobrescrito às cegas: o do destino vira ``<nome>.instalacao-nova``;
- cada arquivo copiado é conferido (sha256) e o relatório fica em ``data/migracao.json`` no destino;
- o JARVIS antigo é desligado antes (Parar-JARVIS.bat da pasta antiga), para não copiar um arquivo no meio da gravação;
- no fim, os segredos do ``.env`` vão para o cofre (DPAPI) da instalação nova (``--sem-cofre`` pula).

Só biblioteca padrão (o cofre é importado da instalação nova, quando pedido).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Optional

ITENS = ("data", ".env", "mobile/dist/JARVIS.apk")
PULAR = (".tmp", ".lock")
PULAR_PASTAS = ("__pycache__",)
SUFIXO_NOVO = ".instalacao-nova"
AVISO = "JARVIS-MIGRADO.txt"
HEALTH = "http://127.0.0.1:8000/api/health"


# --------------------------------------------------------------------------- detectar
def eh_jarvis(pasta: Path) -> bool:
    return (pasta / "backend" / "main.py").is_file() and (pasta / "data").is_dir()


def pasta_do_comando(comando: str) -> Optional[Path]:
    """A pasta do JARVIS a partir do comando de um gatilho (jarvis://, "Run"): o caminho do ligar_jarvis.py."""
    m = re.search(r'"?([^"]*?)[\\/]+scripts[\\/]+ligar_jarvis\.py"?', comando or "", re.I)
    return Path(m.group(1)) if m and m.group(1) else None


def _comandos_registrados() -> list[str]:
    if os.name != "nt":
        return []
    import winreg

    out = []
    for chave, nome in ((r"Software\Classes\jarvis\shell\open\command", ""),
                        (r"Software\Microsoft\Windows\CurrentVersion\Run", "JARVIS (reserva)")):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, chave) as k:
                valor, _ = winreg.QueryValueEx(k, nome)
                out.append(str(valor))
        except OSError:
            continue
    return out


def detectar(destino: Optional[Path] = None, comandos: Optional[list[str]] = None,
             extras: Optional[list[Path]] = None) -> list[Path]:
    """As pastas de JARVIS antigas deste usuário (sem repetir e sem a própria instalação nova)."""
    candidatos: list[Path] = []
    for cmd in (comandos if comandos is not None else _comandos_registrados()):
        p = pasta_do_comando(cmd)
        if p:
            candidatos.append(p)
    candidatos += list(extras or [])
    vistos, achados = set(), []
    for p in candidatos:
        try:
            real = p.resolve()
        except OSError:
            continue
        if real in vistos or (destino and real == Path(destino).resolve()):
            continue
        vistos.add(real)
        if eh_jarvis(real):
            achados.append(real)
    return achados


# --------------------------------------------------------------------------- copiar
def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for bloco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloco)
    return h.hexdigest()


def arquivos(origem: Path) -> list[str]:
    """Os arquivos a trazer, em caminhos relativos (com /)."""
    out = []
    for item in ITENS:
        p = origem / item
        if p.is_file():
            out.append(item)
        elif p.is_dir():
            for dirpath, dirnames, filenames in os.walk(p):
                dirnames[:] = [d for d in dirnames if d not in PULAR_PASTAS]
                for f in filenames:
                    if f.endswith(PULAR):
                        continue
                    out.append((Path(dirpath) / f).relative_to(origem).as_posix())
    return sorted(out)


def copiar(origem: Path, destino: Path) -> dict:
    """Copia (nunca move). Devolve o relatório {copiados, iguais, guardados, erros, ...}."""
    origem, destino = Path(origem), Path(destino)
    rel = {"origem": str(origem), "destino": str(destino), "em": time.strftime("%Y-%m-%d %H:%M:%S"),
           "copiados": 0, "iguais": 0, "guardados": [], "erros": []}
    for r in arquivos(origem):
        src, dst = origem / r, destino / r
        try:
            sha = _sha(src)
            if dst.is_file():
                if _sha(dst) == sha:
                    rel["iguais"] += 1
                    continue
                guardado = dst.with_name(dst.name + SUFIXO_NOVO)
                if guardado.exists():
                    guardado.unlink()
                dst.rename(guardado)
                rel["guardados"].append(r)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            if _sha(dst) != sha:
                raise OSError("a cópia ficou diferente do original")
            rel["copiados"] += 1
        except OSError as exc:
            rel["erros"].append(f"{r}: {exc}")
    return rel


def anotar_origem(origem: Path, destino: Path) -> None:
    texto = (f"Os dados deste JARVIS foram copiados em {time.strftime('%d/%m/%Y %H:%M')} para a instalação nova:\r\n"
             f"{destino}\r\n\r\nNada foi apagado aqui. Depois de conferir que está tudo certo na instalação nova, "
             "esta pasta pode ser arquivada.\r\n")
    try:
        (origem / AVISO).write_text(texto, encoding="utf-8")
    except OSError:
        pass  # só um aviso; a migração já terminou


# --------------------------------------------------------------------------- desligar o antigo e o cofre
def backend_no_ar(timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(HEALTH, timeout=timeout) as resp:  # noqa: S310 - endereço local fixo
            return resp.status == 200
    except Exception:  # noqa: BLE001
        return False


def desligar_antigo(origem: Path, rodar=subprocess.run) -> bool:
    """Roda o Parar-JARVIS.bat da pasta antiga (encerra guardião, backend, interface e ouvido)."""
    bat = origem / "Parar-JARVIS.bat"
    if os.name != "nt" or not bat.is_file():
        return False
    try:
        rodar(["cmd.exe", "/c", str(bat)], cwd=str(origem), capture_output=True, timeout=60, check=False,
              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def proteger_chaves(destino: Path) -> list[str]:
    """Os segredos do .env copiado vão para o cofre da instalação nova (DPAPI). Devolve os nomes."""
    sys.path.insert(0, str(Path(destino) / "backend"))
    from config import cofre  # da instalação nova

    cofre._PATH = Path(destino) / "data" / "cofre.json"
    return cofre.migrar_env(Path(destino) / ".env")


def migrar(origem: Path, destino: Path, cofre: bool = True, desligar: bool = True) -> dict:
    origem, destino = Path(origem).resolve(), Path(destino).resolve()
    if not eh_jarvis(origem):
        raise SystemExit(f"Não achei um JARVIS em {origem}.")
    if origem == destino:
        raise SystemExit("A origem e o destino são a mesma pasta.")
    if desligar and backend_no_ar():
        desligar_antigo(origem)
    rel = copiar(origem, destino)
    if cofre and (destino / ".env").is_file():
        try:
            rel["cofre"] = proteger_chaves(destino)
        except Exception as exc:  # noqa: BLE001 - as chaves ficam no .env copiado; dá para guardar depois pela central
            rel["erros"].append(f"cofre: {type(exc).__name__}")
    (destino / "data").mkdir(parents=True, exist_ok=True)
    (destino / "data" / "migracao.json").write_text(json.dumps(rel, ensure_ascii=False, indent=2), encoding="utf-8")
    if not rel["erros"]:
        anotar_origem(origem, destino)
    return rel


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Traz os dados de um JARVIS antigo para a instalação nova.")
    ap.add_argument("--detectar", action="store_true")
    ap.add_argument("--origem")
    ap.add_argument("--destino", default=str(Path(__file__).resolve().parents[2]))
    ap.add_argument("--sem-cofre", action="store_true")
    a = ap.parse_args(argv)
    if a.detectar:
        for p in detectar(Path(a.destino)):
            print(p)
        return 0
    if not a.origem:
        ap.error("informe --origem ou --detectar")
    rel = migrar(Path(a.origem), Path(a.destino), cofre=not a.sem_cofre)
    print(f"Copiados: {rel['copiados']}  iguais: {rel['iguais']}  guardados: {len(rel['guardados'])}  "
          f"erros: {len(rel['erros'])}")
    for e in rel["erros"]:
        print("  ERRO", e)
    return 1 if rel["erros"] else 0


if __name__ == "__main__":
    sys.exit(main())
