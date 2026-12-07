"""V9.6.2: atualização por pacote, para o JARVIS instalado pelo instalador (sem Git).

A pasta do desenvolvedor (um clone do GitHub) continua atualizando pelo "git pull seguro" do self_update. A instalação
feita pelo instalador (``%LOCALAPPDATA%\\JARVIS\\app``) não tem Git — exigir o Git de quem só quer usar o JARVIS seria
mais uma coisa para instalar e mais uma coisa para quebrar. Ela atualiza assim, pelo mesmo botão ATUALIZAR e pela
mesma atualização automática (o self_update chama este módulo quando a pasta tem o ``instalacao.json``):

1. ``check()`` lê a ``backend/version.py`` publicada no canal (``main``) e compara com a deste PC;
2. ``pull()`` baixa o pacote do canal (o zip do GitHub, por https), abre numa pasta temporária sem deixar nada sair
   dela, confere que é mesmo o JARVIS (``backend/main.py`` e a versão), e troca só os arquivos de código:
   - nunca toca o que está em ``preservar`` (dados, .env, cofre, venv, interface montada) — ver
     ``scripts/instalador/pacote.json``;
   - guarda cada arquivo trocado ou apagado em ``.atualizacao/anterior`` e, se algo falhar no meio, devolve tudo;
   - apaga o código que saiu da versão nova (pela lista ``.atualizacao/manifesto.json``): uma skill removida não pode
     continuar carregando;
3. o reinício é o de sempre (``self_update.restart``): o Iniciar reinstala as bibliotecas se o requirements mudou e
   baixa a interface pronta do site.

Só biblioteca padrão (roda também antes das dependências, pelo scripts/atualizar_jarvis.py).
"""
from __future__ import annotations

import fnmatch
import json
import logging
import os
import re
import shutil
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

log = logging.getLogger("jarvis.pacote")

ROOT = Path(__file__).resolve().parents[2]
MARKER = ROOT / "instalacao.json"
REGRAS_PATH = ROOT / "scripts" / "instalador" / "pacote.json"
STATE_DIR = ROOT / ".atualizacao"
TIMEOUT_S = 60
MAX_ZIP = 300 * 1024 * 1024
_VERSION_RE = re.compile(r'^VERSION\s*=\s*"([^"]+)"', re.M)

REGRAS_PADRAO = {
    "repo": "PatrickCaramico/IA_Jarvis",
    "canal": "main",
    "preservar": ["data/", "logs/", ".env", "instalacao.json", ".atualizacao/", "backend/venv/", "frontend/dist/",
                  "frontend/node_modules/", "python/", "desktop/.venv/", "desktop/jarvis.ico"],
    "excluir": [".git/", ".github/", ".claude/", "mobile/", "site/", "netlify/", "node_modules/", "tests/"],
}


class PacoteErro(RuntimeError):
    pass


# --------------------------------------------------------------------------- funções puras (testadas)
def regras(path: Path = REGRAS_PATH) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(REGRAS_PADRAO)
    return {k: data.get(k, v) for k, v in REGRAS_PADRAO.items()}


def casa(rel: str, padroes: list[str]) -> bool:
    """O caminho relativo (com /) casa com algum padrão? "pasta/" = tudo dentro dela (a partir da raiz);
    "*.ext" = nome do arquivo em qualquer pasta; o resto = o caminho exato."""
    rel = rel.replace("\\", "/").lstrip("/")
    nome = rel.rsplit("/", 1)[-1]
    for p in padroes:
        if p.endswith("/"):
            if rel == p[:-1] or rel.startswith(p):
                return True
        elif "*" in p or "?" in p:
            if fnmatch.fnmatch(nome, p):
                return True
        elif rel == p:
            return True
    return False


def entra(rel: str, r: dict) -> bool:
    """Este arquivo do pacote vai para a instalação?"""
    return not casa(rel, r["preservar"]) and not casa(rel, r["excluir"])


def ler_versao(texto: str) -> str:
    m = _VERSION_RE.search(texto or "")
    return m.group(1) if m else ""


def _partes(versao: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", versao or "")[:4]) or (0,)


def mais_nova(remota: str, local: str) -> bool:
    return _partes(remota) > _partes(local)


def caminho_seguro(nome: str) -> str | None:
    """O caminho de um item do zip, sem a pasta de cima ("IA_Jarvis-main/"), ou None se for perigoso
    (absoluto, com "..", com unidade do Windows) ou for pasta."""
    if nome.endswith("/"):
        return None
    partes = PurePosixPath(nome.replace("\\", "/")).parts
    if len(partes) < 2 or any(p in ("..", "") for p in partes) or ":" in partes[0] or nome.startswith("/"):
        return None
    return "/".join(partes[1:])


def extrair(zip_path: Path, destino: Path, r: dict) -> list[str]:
    """Abre o pacote em ``destino`` (só o que entra na instalação). Devolve os caminhos relativos."""
    feitos = []
    with zipfile.ZipFile(zip_path) as z:
        for item in z.infolist():
            rel = caminho_seguro(item.filename)
            if rel is None or not entra(rel, r):
                continue
            alvo = destino / rel
            alvo.parent.mkdir(parents=True, exist_ok=True)
            with z.open(item) as src, open(alvo, "wb") as out:
                shutil.copyfileobj(src, out)
            feitos.append(rel)
    return feitos


def conferir(novo: Path, local_version: str = "") -> str:
    """É mesmo o JARVIS? Devolve a versão do pacote (PacoteErro se não for)."""
    if not (novo / "backend" / "main.py").is_file():
        raise PacoteErro("O pacote baixado não é do JARVIS.")
    versao = ler_versao((novo / "backend" / "version.py").read_text(encoding="utf-8", errors="replace")) \
        if (novo / "backend" / "version.py").is_file() else ""
    if not versao:
        raise PacoteErro("O pacote baixado não tem a versão do JARVIS.")
    if local_version and mais_nova(local_version, versao):
        raise PacoteErro(f"O pacote ({versao}) é mais antigo que este PC ({local_version}).")
    return versao


def manifesto(root: Path, r: dict) -> list[str]:
    """Os arquivos de código de uma instalação (tudo menos o preservado), em caminhos relativos."""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        base = Path(dirpath)
        rel_dir = base.relative_to(root).as_posix()
        rel_dir = "" if rel_dir == "." else rel_dir + "/"
        dirnames[:] = [d for d in dirnames if not casa(rel_dir + d + "/", r["preservar"])]
        for f in filenames:
            rel = rel_dir + f
            if not casa(rel, r["preservar"]):
                out.append(rel)
    return sorted(out)


def aplicar(novo: Path, root: Path, arquivos: list[str], antigos: list[str], backup: Path) -> dict:
    """Troca o código de ``root`` pelo de ``novo``. Guarda o que mudou em ``backup`` e desfaz tudo se falhar."""
    if backup.exists():
        shutil.rmtree(backup)
    backup.mkdir(parents=True)
    trocados: list[str] = []
    criados: list[str] = []
    apagados: list[str] = []
    novos = set(arquivos)
    try:
        for rel in arquivos:
            origem, alvo = novo / rel, root / rel
            if alvo.is_file():
                if alvo.read_bytes() == origem.read_bytes():
                    continue
                (backup / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(alvo, backup / rel)
                trocados.append(rel)
            else:
                criados.append(rel)
            alvo.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origem, alvo)
        for rel in antigos:
            alvo = root / rel
            if rel not in novos and alvo.is_file():
                (backup / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(alvo), backup / rel)
                apagados.append(rel)
    except OSError:
        log.exception("Atualização por pacote falhou no meio: devolvendo os arquivos anteriores")
        for rel in trocados + apagados:
            try:
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(backup / rel, root / rel)
            except OSError:
                log.exception("Não consegui devolver %s", rel)
        for rel in criados:
            try:
                (root / rel).unlink(missing_ok=True)
            except OSError:
                log.exception("Não consegui apagar %s", rel)
        raise
    return {"trocados": len(trocados), "criados": len(criados), "apagados": len(apagados)}


# --------------------------------------------------------------------------- rede
def instalado(root: Path = ROOT) -> bool:
    return (root / "instalacao.json").is_file() and not (root / ".git").exists()


def _baixar(url: str, limite: int = MAX_ZIP) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "JARVIS-atualizador"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:  # noqa: S310 - endereço fixo (https do GitHub)
        dados = resp.read(limite + 1)
    if len(dados) > limite:
        raise PacoteErro("O pacote baixado é grande demais.")
    return dados


def _local_version() -> str:
    try:
        return ler_versao((ROOT / "backend" / "version.py").read_text(encoding="utf-8"))
    except OSError:
        return ""


def check(baixar=_baixar) -> dict:
    r = regras()
    current = _local_version()
    base = {"available": False, "count": 0, "current": current, "latest": current, "notes": [], "message": ""}
    url = f"https://raw.githubusercontent.com/{r['repo']}/{r['canal']}/backend/version.py"
    try:
        latest = ler_versao(baixar(url, 64 * 1024).decode("utf-8", errors="replace"))
    except Exception as exc:  # noqa: BLE001 - sem internet: só não há o que avisar
        log.info("Atualização por pacote: não consegui conferir (%s)", type(exc).__name__)
        return {**base, "message": "Não consegui falar com o GitHub agora."}
    if not latest:
        return {**base, "message": "Não consegui ler a versão publicada."}
    nova = mais_nova(latest, current)
    return {**base, "available": nova, "count": 1 if nova else 0, "latest": latest,
            "notes": [f"JARVIS {latest}"] if nova else [],
            "message": f"Versão {latest} disponível." if nova else "Você já está na versão mais nova."}


def pull(baixar=_baixar) -> dict:
    """Baixa e aplica o pacote do canal. Mesmo formato do self_update.pull()."""
    r = regras()
    antes = _local_version()
    falha = {"ok": False, "changed": False, "before": antes, "after": antes}
    url = f"https://codeload.github.com/{r['repo']}/zip/refs/heads/{r['canal']}"
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=STATE_DIR) as tmp:
        tmp_path = Path(tmp)
        try:
            zip_path = tmp_path / "pacote.zip"
            zip_path.write_bytes(baixar(url))
            novo = tmp_path / "novo"
            arquivos = extrair(zip_path, novo, r)
            depois = conferir(novo, antes)
        except PacoteErro as exc:
            log.warning("Atualização por pacote recusada: %s", exc)
            return {**falha, "message": str(exc)}
        except (OSError, zipfile.BadZipFile) as exc:
            log.warning("Atualização por pacote: não consegui baixar/abrir (%s)", exc)
            return {**falha, "message": "Não consegui baixar a versão nova agora. Confira a internet e tente de novo."}
        man_path = STATE_DIR / "manifesto.json"
        try:
            antigos = json.loads(man_path.read_text(encoding="utf-8")) if man_path.is_file() else []
        except (OSError, ValueError):
            antigos = []
        try:
            resumo = aplicar(novo, ROOT, arquivos, antigos, STATE_DIR / "anterior")
        except OSError:
            return {**falha, "message": "Não consegui trocar os arquivos; a versão anterior foi mantida."}
    from core import safe_io

    safe_io.write_text(man_path, json.dumps(sorted(arquivos), ensure_ascii=False))
    mudou = bool(resumo["trocados"] or resumo["criados"] or resumo["apagados"])
    log.info("Atualização por pacote: %s -> %s (%s)", antes, depois, resumo)
    _anotar_marker(depois)
    return {"ok": True, "changed": mudou, "before": antes, "after": depois, "stashed": False, "switched": "",
            "message": f"Atualizado de {antes} para {depois}." if mudou else "Já estava na versão mais nova."}


def _anotar_marker(versao: str) -> None:
    try:
        data = json.loads(MARKER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data.update(versao=versao, atualizado_em=time.strftime("%Y-%m-%d %H:%M"))
    try:
        from core import safe_io

        safe_io.write_text(MARKER, json.dumps(data, ensure_ascii=False, indent=2))
    except OSError:
        log.exception("Não consegui anotar a versão no instalacao.json")
