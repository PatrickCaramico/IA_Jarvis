"""Guardião do PC e dos dados (V9.6.3, item 4 do roadmap de 17/12, pela proposta aceita pelo usuário).

Antes: só o Backup-Dados.bat, à mão, que copia a pasta data/ inteira (com tokens e chaves) para _backup_dados/ dentro
da própria pasta do JARVIS, no mesmo disco. Agora:
- backup automático uma vez por dia num .zip em C:\\JARVIS-backups (fora do OneDrive e fora da pasta do JARVIS), os 7
  mais recentes; "faz backup no pendrive" grava no pendrive. Ficam de fora o que não serve noutro PC ou é segredo:
  tokens, chaves, PIN, o cofre (cifrado para este Windows), certificados, fotos de rosto e de intrusos, modelos de
  voz e caches;
- "faz um backup agora", "quando foi o último backup?", "abre a pasta de backups";
- aviso se o backup automático falhar (uma vez por dia) e se o disco do sistema ficar com menos de 10% ou 15 GB;
- "o que está ocupando o disco?": os arquivos grandes esquecidos (500 MB ou mais, sem mexer há 30 dias) em
  Downloads, Vídeos, Documentos e Área de Trabalho. Só mostra; nada é apagado.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
import sqlite3
import tempfile
import time
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, service, skill
from modules import consumo

log = logging.getLogger("jarvis.skills.guardiao_dados")
_PATH = settings.DATA_DIR / "guardiao_dados.json"
DEST_PADRAO = Path((os.environ.get("SystemDrive") or "C:") + "\\") / "JARVIS-backups"
MANTER = 7
INTERVALO_H = 24
AVISO_HORAS = (9, 21)
DISCO_MIN_PCT = 10
DISCO_MIN_GB = 15
GRANDE_MB = 500
ESQUECIDO_DIAS = 30
MAX_ENTRADAS = 40000
FORA_PASTAS = {"models", "tls", "intruders", "rosto_extra", "desktop", "__pycache__"}
FORA_ARQUIVOS = {"access_token.txt", "spotify_token.json", "chaves_aparelho.json", "lock_pin.json", "cofre.json",
                 "profile.jpg", "guardiao_dados.json"}
FORA_RX = re.compile(r"(?:_cache\.json|\.tmp|\.bak|\.corrompido.*|\.lock)$", re.I)


# ------------------------------------------------------------------ estado
def _load() -> dict:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError):
        log.exception("Guardião: não consegui ler %s", _PATH.name)
        data = {}
    return data if isinstance(data, dict) else {}


def _save(data: dict) -> None:
    safe_io.write_json(_PATH, data)


def destino(data: Optional[dict] = None) -> Path:
    d = (data or _load()).get("destino")
    return Path(d) if d else DEST_PADRAO


def _gb(n: float) -> str:
    v = n / 1024 ** 3
    return f"{v:.1f}".replace(".", ",") if v < 10 else f"{v:.0f}"


def _tamanho(n: int) -> str:
    if n >= 1024 ** 3:
        return f"{_gb(n)} GB"
    if n >= 1024 ** 2:
        return f"{n // 1024 ** 2} MB"
    return "menos de 1 MB"


# ------------------------------------------------------------------ backup
def entra_no_backup(rel: Path) -> bool:
    partes = rel.parts
    if any(p in FORA_PASTAS for p in partes[:-1]) or (len(partes) == 1 and partes[0] in FORA_PASTAS):
        return False
    return rel.name not in FORA_ARQUIVOS and not FORA_RX.search(rel.name)


def fazer_backup(dest: Path, origem: Optional[Path] = None, agora: Optional[datetime] = None) -> dict:
    """Grava data/ (sem os segredos) num .zip em ``dest`` e apaga os antigos. Devolve {arquivo, tamanho, itens}."""
    origem = origem or settings.DATA_DIR
    agora = agora or datetime.now()
    dest.mkdir(parents=True, exist_ok=True)
    final = dest / f"jarvis-dados-{agora:%Y-%m-%d_%H%M}.zip"
    tmp = final.with_suffix(".zip.parcial")
    itens = 0
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for raiz, pastas, arquivos in os.walk(origem):
            pastas[:] = [p for p in pastas if entra_no_backup(Path(raiz, p).relative_to(origem) / "_")]
            for nome in arquivos:
                caminho = Path(raiz, nome)
                rel = caminho.relative_to(origem)
                if not entra_no_backup(rel):
                    continue
                if caminho.suffix == ".db":  # SQLite aberto: copia consistente pela API de backup
                    with tempfile.TemporaryDirectory() as td:
                        copia = Path(td, nome)
                        src, dst = sqlite3.connect(caminho), sqlite3.connect(copia)
                        try:
                            src.backup(dst)
                        finally:
                            dst.close()
                            src.close()
                        z.write(copia, rel.as_posix())
                else:
                    try:
                        z.write(caminho, rel.as_posix())
                    except (PermissionError, FileNotFoundError):
                        log.warning("Guardião: %s ficou fora do backup (em uso ou sumiu)", rel)
                        continue
                itens += 1
                consumo.batida()  # V9.6.3: backup comprido andando não é backup travado
    tmp.replace(final)
    antigos = sorted(dest.glob("jarvis-dados-*.zip"), key=lambda p: p.name, reverse=True)[MANTER:]
    for velho in antigos:
        try:
            velho.unlink()
        except OSError:
            log.exception("Guardião: não consegui apagar o backup antigo %s", velho.name)
    return {"arquivo": str(final), "tamanho": final.stat().st_size, "itens": itens}


def pendrive() -> Optional[Path]:
    try:
        import psutil

        for p in psutil.disk_partitions(all=False):
            if "removable" in (p.opts or "").lower():
                return Path(p.mountpoint) / "JARVIS-backups"
    except Exception:  # noqa: BLE001
        log.exception("Guardião: não consegui listar os discos")
    return None


def _registrar(res: dict, dest: Path, automatico: bool) -> None:
    data = _load()
    data["ultimo"] = datetime.now().isoformat(timespec="minutes")
    data["ultimo_arquivo"] = res["arquivo"]
    data["ultimo_tamanho"] = res["tamanho"]
    if automatico:
        data["ultimo_auto"] = data["ultimo"]
    data.pop("falhou_em", None)
    _save(data)


def _quando(iso: str, agora: datetime) -> str:
    t = datetime.fromisoformat(iso)
    dias = (agora.date() - t.date()).days
    hora = f"{t.hour}h{t.minute:02d}" if t.minute else f"{t.hour}h"
    if dias == 0:
        return f"hoje às {hora}"
    if dias == 1:
        return f"ontem às {hora}"
    return f"há {dias} dias"


@skill(
    name="backup_agora",
    title="fazer backup dos dados",
    description="Faz agora um backup dos dados do JARVIS (listas, memórias, configurações) num .zip fora do OneDrive, "
                "ou no pendrive. Senhas, chaves e fotos de rosto ficam de fora.",
    permission=Permission.ACTION,
    timeout=90,
    triggers=[r"^(?:jarvis\s+)?(?:faz|faca|fazer|cria|crie)\s+(?:um\s+)?backup(?:\s+(?:agora|dos\s+(?:meus\s+)?dados|"
              r"do\s+jarvis|de\s+tudo))?(?:\s+(?:no|para\s+o|pro)\s+(?P<onde>pendrive|pen\s+drive))?$"],
    params={"type": "object", "properties": {"onde": {"type": "string"}}},
    examples=["faz um backup agora", "faz backup no pendrive"],
)
def backup_agora(ctx: SkillContext, onde: str = "") -> SkillResult:
    dest = destino()
    if onde:
        dest = pendrive()
        if dest is None:
            return SkillResult(ok=False, speech="Não encontrei um pendrive conectado, senhor. Conecte e peça de novo.")
    try:
        res = fazer_backup(dest)
    except Exception:  # noqa: BLE001
        log.exception("Guardião: o backup falhou em %s", dest)
        return SkillResult(ok=False, speech="Não consegui fazer o backup desta vez, senhor. Deixei o motivo no log; "
                                            "confira se há espaço no destino.")
    _registrar(res, dest, automatico=False)
    onde_fala = "no pendrive" if onde else f"em {dest}"
    return SkillResult(speech=f"Backup feito, senhor: {res['itens']} arquivos, {_tamanho(res['tamanho'])}, "
                              f"{onde_fala}. Senhas, chaves e fotos de rosto ficam de fora.",
                       cards=[_card(_load())])


def _card(data: dict) -> dict:
    dest = destino(data)
    zips = sorted(dest.glob("jarvis-dados-*.zip"), reverse=True) if dest.exists() else []
    rows = [{"label": "Destino", "value": str(dest)}]
    if data.get("ultimo"):
        rows.append({"label": "Último", "value": _quando(data["ultimo"], datetime.now())})
    rows.append({"label": "Guardados", "value": f"{len(zips)} de {MANTER}"})
    if data.get("falhou_em"):
        rows.append({"label": "Atenção", "value": "o último backup automático falhou"})
    return {"type": "skill", "data": {"tag": "BACKUP DOS DADOS", "source": "automático, 1 vez por dia", "rows": rows}}


@skill(
    name="backup_status",
    title="ver o último backup",
    description="Diz quando foi o último backup dos dados do JARVIS e onde ele está.",
    permission=Permission.READ,
    timeout=5,
    triggers=[r"^(?:jarvis\s+)?(?:quando\s+foi\s+o\s+)?(?:ultimo|meu\s+ultimo)\s+backup$",
              r"^(?:jarvis\s+)?quando\s+foi\s+o\s+(?:ultimo\s+)?backup(?:\s+dos\s+(?:meus\s+)?dados)?$",
              r"^(?:jarvis\s+)?(?:meus\s+backups|como\s+esta\s+o\s+backup|o\s+backup\s+esta\s+em\s+dia)$"],
    examples=["quando foi o último backup?", "meus backups"],
)
def backup_status(ctx: SkillContext) -> SkillResult:
    data = _load()
    if not data.get("ultimo"):
        return SkillResult(speech="Ainda não fiz nenhum backup, senhor. O automático roda uma vez por dia; se quiser "
                                  "agora, diga \"faz um backup\".", cards=[_card(data)])
    alerta = " O último automático falhou; vale pedir um agora." if data.get("falhou_em") else ""
    return SkillResult(speech=f"O último backup foi {_quando(data['ultimo'], datetime.now())}, senhor, em "
                              f"{Path(data.get('ultimo_arquivo') or destino(data)).parent}.{alerta}", cards=[_card(data)])


@skill(
    name="backup_pasta",
    title="abrir a pasta de backups",
    description="Abre no Explorador a pasta onde ficam os backups dos dados do JARVIS.",
    permission=Permission.ACTION,
    timeout=8,
    triggers=[r"^(?:jarvis\s+)?(?:abre|abra|mostra|mostre)\s+(?:a\s+)?pasta\s+(?:de|dos)\s+backups?$"],
    examples=["abre a pasta de backups"],
)
def backup_pasta(ctx: SkillContext) -> SkillResult:
    dest = destino()
    if not dest.exists():
        return SkillResult(ok=False, speech="Ainda não há pasta de backups, senhor. Diga \"faz um backup\" primeiro.")
    if ctx.remote:
        return SkillResult(speech=f"Os backups ficam em {dest}, senhor, no computador.")
    try:
        os.startfile(str(dest))  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        log.exception("Guardião: não consegui abrir a pasta de backups")
        return SkillResult(ok=False, speech=f"Não consegui abrir a pasta, senhor. Ela fica em {dest}.")
    return SkillResult(speech="Pasta de backups aberta, senhor.")


# ------------------------------------------------------------------ disco
def disco_sistema() -> tuple[float, float]:
    """(GB livres, % livre) do disco do sistema."""
    du = shutil.disk_usage(Path(os.environ.get("SystemDrive", "C:") + "\\") if os.name == "nt" else "/")
    return du.free / 1024 ** 3, du.free / du.total * 100


def pastas_pessoais() -> list[Path]:
    casa = Path.home()
    nomes = ["Downloads", "Videos", "Vídeos", "Documents", "Documentos", "Desktop", "Área de Trabalho"]
    out = [casa / n for n in nomes]
    one = os.environ.get("OneDrive")
    if one:
        out += [Path(one) / n for n in ("Documents", "Documentos", "Desktop", "Área de Trabalho")]
    vistos, uniq = set(), []
    for p in out:
        try:
            r = p.resolve()
        except OSError:
            continue
        if r.exists() and r not in vistos:
            vistos.add(r)
            uniq.append(p)
    return uniq


def grandes_esquecidos(pastas: list[Path], agora: Optional[float] = None, limite: int = 5) -> list[tuple[Path, int]]:
    """Arquivos de 500 MB ou mais, sem mexer há 30 dias, nas pastas dadas (os maiores primeiro). Só lê."""
    agora = agora or time.time()
    corte = agora - ESQUECIDO_DIAS * 86400
    achados: list[tuple[Path, int]] = []
    vistos = 0
    for base in pastas:
        for raiz, subpastas, arquivos in os.walk(base):
            subpastas[:] = [s for s in subpastas if not s.startswith((".", "$")) and s.lower() not in {"node_modules", "appdata"}]
            if raiz.count(os.sep) - str(base).count(os.sep) >= 4:
                subpastas[:] = []
            for nome in arquivos:
                vistos += 1
                if vistos > MAX_ENTRADAS:
                    break
                try:
                    st = Path(raiz, nome).stat()
                except OSError:
                    continue
                if st.st_size >= GRANDE_MB * 1024 ** 2 and max(st.st_mtime, st.st_atime) < corte:
                    achados.append((Path(raiz, nome), st.st_size))
            if vistos > MAX_ENTRADAS:
                break
    achados.sort(key=lambda x: -x[1])
    return achados[:limite]


@skill(
    name="disco_ocupando",
    title="ver o que ocupa o disco",
    description="Mostra quanto o disco tem livre e os arquivos grandes esquecidos (500 MB ou mais, sem uso há 30 dias) "
                "em Downloads, Vídeos, Documentos e Área de Trabalho. Não apaga nada.",
    permission=Permission.READ,
    timeout=40,
    triggers=[r"^(?:jarvis\s+)?o\s+que\s+(?:esta|ta)\s+(?:ocupando|enchendo|lotando)\s+(?:o\s+)?(?:meu\s+)?(?:disco|hd|ssd)$",
              r"^(?:jarvis\s+)?(?:quais\s+(?:sao\s+)?(?:os\s+)?)?arquivos\s+grandes(?:\s+esquecidos)?$",
              r"^(?:jarvis\s+)?(?:libera|liberar)\s+espaco(?:\s+no\s+disco)?$"],
    examples=["o que está ocupando o disco?", "arquivos grandes esquecidos"],
)
def disco_ocupando(ctx: SkillContext) -> SkillResult:
    livre, pct = disco_sistema()
    grandes = grandes_esquecidos(pastas_pessoais())
    cab = f"O disco do sistema tem {livre:.0f} GB livres, {pct:.0f}%."
    if not grandes:
        return SkillResult(speech=f"{cab} Não achei arquivos grandes esquecidos nas suas pastas, senhor.")
    total = sum(t for _p, t in grandes)
    rows = [{"label": p.name[:50], "value": f"{_gb(t)} GB · {p.parent.name}"} for p, t in grandes]
    maior = grandes[0]
    if len(grandes) == 1:
        achei = (f"Achei 1 arquivo grande sem uso há mais de um mês: {maior[0].name}, em {maior[0].parent.name}, "
                 f"com {_gb(total)} GB.")
    else:
        achei = (f"Achei {len(grandes)} arquivos grandes sem uso há mais de um mês, somando {_gb(total)} GB. O maior é "
                 f"{maior[0].name}, em {maior[0].parent.name}.")
    return SkillResult(speech=f"{cab} {achei} Não apaguei nada; a lista está na tela.",
                       cards=[{"type": "skill", "data": {"tag": "ARQUIVOS GRANDES ESQUECIDOS",
                                                         "source": f"{_gb(total)} GB · nada foi apagado", "rows": rows}}])


# ------------------------------------------------------------------ serviço
def backup_devido(data: dict, agora: datetime) -> bool:
    ultimo = data.get("ultimo_auto") or data.get("ultimo")
    if ultimo and agora - datetime.fromisoformat(ultimo) < timedelta(hours=INTERVALO_H):
        return False
    return data.get("falhou_em") != agora.date().isoformat()  # falhou hoje: tenta de novo amanhã


def disco_aviso(livre_gb: float, pct: float, data: dict, agora: datetime) -> Optional[str]:
    if not (pct < DISCO_MIN_PCT or livre_gb < DISCO_MIN_GB):
        return None
    if data.get("disco_avisado") == agora.date().isoformat():
        return None
    return (f"Senhor, o disco do sistema está com {livre_gb:.0f} GB livres. Se quiser, pergunte \"o que está "
            "ocupando o disco?\".")


async def _backup_automatico(data: dict, agora: datetime) -> bool:
    dest = destino(data)
    try:
        res = await asyncio.to_thread(fazer_backup, dest)
        await asyncio.to_thread(_registrar, res, dest, True)
        log.info("Guardião: backup automático em %s (%d arquivos)", res["arquivo"], res["itens"])
        return True
    except Exception:  # noqa: BLE001
        log.exception("Guardião: o backup automático falhou em %s", dest)
        data = await asyncio.to_thread(_load)
        data["falhou_em"] = agora.date().isoformat()
        await asyncio.to_thread(_save, data)
        return False


@service("guardiao_dados")
async def guardiao_dados() -> None:
    from core import watchers
    from modules import modo_leve

    while True:
        try:
            agora = datetime.now()
            data = await asyncio.to_thread(_load)
            avisos = []
            if backup_devido(data, agora):
                async with modo_leve.trabalho("backup", "leve") as pode:  # V9.6.3: nunca no meio do jogo
                    # a fila pode levar 20 min: o senhor pode ter feito o backup por voz ou desligado o automático nesse tempo
                    agora = datetime.now()
                    data = await asyncio.to_thread(_load)
                    if pode and backup_devido(data, agora) and not await _backup_automatico(data, agora):
                        avisos.append("Senhor, o backup automático dos dados falhou hoje. Diga \"faz um backup\" para "
                                      "tentar de novo; o motivo ficou no log.")
            livre, pct = await asyncio.to_thread(disco_sistema)
            data = await asyncio.to_thread(_load)
            texto = disco_aviso(livre, pct, data, agora)
            if texto and AVISO_HORAS[0] <= agora.hour < AVISO_HORAS[1]:
                data["disco_avisado"] = agora.date().isoformat()
                await asyncio.to_thread(_save, data)
                avisos.append(texto)
            if avisos and AVISO_HORAS[0] <= agora.hour < AVISO_HORAS[1]:
                for t in avisos:
                    await watchers.deliver_alert("guardiao", t)
        except Exception:  # noqa: BLE001
            log.exception("Guardião: o laço falhou")
        await modo_leve.descansar("backup", 1800)
