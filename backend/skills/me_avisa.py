"""V9.6: "Me avisa quando…" — vigias criados por voz, que avisam UMA vez e somem.

  - "me avisa quando o OBS fechar" / "me avisa quando o instalador terminar" (programa fechou);
  - "me avisa quando o download terminar" (pasta Downloads: sem .crdownload/.part/.tmp e tamanho parado);
  - "me avisa quando o processador baixar" / "quando a CPU ficar abaixo de 30%" (30 s seguidos abaixo);
  - "o que você está vigiando?" / "para de vigiar o download" / "cancela os avisos".

O laço (@service) confere a cada 15 s; no máximo 5 vigias, cada um expira em 6 h (avisa uma vez). Ficam em
data/vigias.json, então sobrevivem a reiniciar o JARVIS. O aviso sai pelo mesmo caminho dos gatilhos
(core/watchers.deliver_alert): registro, tela, celular e voz fora do silêncio; com a central bloqueada, a fala
não diz o nome do programa nem do arquivo.

SEGURANÇA: o nome do programa vem da voz/IA e só é COMPARADO com os nomes dos processos abertos
(psutil.process_iter). Nunca vira comando, caminho nem argumento de subprocess.

Frases que NÃO são desta skill: "me avisa em 10 minutos", "me avisa às 15h", "me lembra daqui a 10 minutos",
"me avisa quando der 15h" (lembretes e timers), "me avisa 5 minutos antes da reunião" (agenda), "avisa todo
mundo que..." (anúncio) e "liga o vigia do sistema" (system_guard).
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from pathlib import Path
from typing import Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, service, skill

log = logging.getLogger("jarvis.skills.me_avisa")

_PATH: Path = settings.DATA_DIR / "vigias.json"
MAX_WATCHES = 5
EXPIRE_S = 6 * 3600
INTERVAL_S = 15
CPU_DEFAULT = 30
CPU_HOLD_S = 30
DOWNLOAD_STABLE_S = 10
LIST_SPOKEN = 3
PARTIAL_EXT = (".crdownload", ".part", ".partial", ".tmp", ".download", ".opdownload")

# Palavras que não são o nome do processo: vigiam um grupo de nomes
_ALIASES = {
    "instalador": ("setup", "install", "instal", "msiexec", "unins"),
    "navegador": ("chrome", "msedge", "firefox", "brave", "opera"),
}
# Programas comuns: mesmo fechados, a frase é desta skill (para responder "não encontrei o X aberto")
_COMMON = {"obs", "obs studio", "chrome", "google chrome", "edge", "firefox", "spotify", "discord", "steam", "word",
           "excel", "powerpoint", "teams", "zoom", "vlc", "premiere", "photoshop", "after effects", "blender",
           "vs code", "code", "davinci", "resolve", "handbrake", "winrar", "7zip", "notepad", "bloco de notas",
           "whatsapp", "telegram", "outlook", "epic", "epic games", "battle net", "valorant", "minecraft",
           "roblox", "obsidian", "notion", "audacity", "capcut"} | set(_ALIASES)

_LEAD = r"^(?:jarvis\s+)?(?:me\s+)?(?:avisa|avise)(?:\s+me)?\s+quando\s+"
_CPU = re.compile(
    _LEAD + r"(?:o\s+|a\s+)?(?:uso\s+d[oa]\s+)?(?:processador|cpu)(?:\s+do\s+pc)?\s+"
    r"(?:baixar|cair|diminuir|descer|ficar\s+abaixo|estiver\s+abaixo|for\s+abaixo|ficar\s+menor|normalizar)"
    r"(?:\s+(?:de|do|da|que|para|pra))?(?:\s+(?P<limite>\d{1,2})(?:\s+por\s+cento)?)?$")
_DOWNLOAD = re.compile(
    _LEAD + r"(?:o\s+|os\s+|meu\s+|meus\s+|esse\s+|este\s+)?downloads?\s+"
    r"(?:terminar|terminarem|acabar|acabarem|concluir|concluirem|ficar\s+pronto|ficarem\s+prontos|baixar)$")
_PROGRAM = re.compile(
    _LEAD + r"(?:o\s+|a\s+|os\s+|as\s+)?(?P<programa>[a-z0-9][a-z0-9 ]{0,40}?)\s+"
    r"(?:fechar|fecharem|for\s+fechado|for\s+fechada|terminar|acabar|encerrar|sair|parar\s+de\s+rodar)$")
_LIST = re.compile(
    r"^(?:jarvis\s+)?(?:o\s+que\s+(?:voce\s+)?(?:esta|ta)\s+vigiando|quais\s+(?:sao\s+)?(?:os\s+)?(?:meus\s+)?vigias|"
    r"(?:lista|mostra)\s+(?:os\s+)?vigias|quais\s+avisos\s+(?:voce\s+)?(?:esta|ta)\s+esperando)$")
_CANCEL = re.compile(
    r"^(?:jarvis\s+)?(?:(?:para|pare)\s+de\s+vigiar(?:\s+(?:o|a|os|as))?(?:\s+(?P<alvo>.+))?|"
    r"(?:cancela|cancele|tira|remove|apaga)\s+(?:o\s+|os\s+|todos\s+os\s+)?(?:vigias?|avisos\s+de\s+quando|avisos)"
    r"(?:\s+d[oa]s?\s+(?P<alvo2>.+))?)$")


# ------------------------------------------------------------------ ambiente (trocado nos testes)
def _now() -> float:
    return time.time()


def _process_names() -> list[str]:
    from skills.system_guard import running_names

    return running_names()


def _cpu() -> float:
    import psutil

    return float(psutil.cpu_percent(interval=1))


def _downloads_dir() -> Path:
    return Path.home() / "Downloads"


def _scan_downloads(folder: Path, since: float) -> dict:
    """{'partial': bool, 'files': {nome: tamanho}} dos arquivos mexidos desde `since` (e dos parciais)."""
    partial, files = False, {}
    try:
        for entry in folder.iterdir():
            if not entry.is_file():
                continue
            st = entry.stat()
            if entry.name.lower().endswith(PARTIAL_EXT):
                partial = True
            elif st.st_mtime >= since - 5:
                files[entry.name] = st.st_size
    except OSError:
        log.exception("Não consegui ler a pasta de downloads %s", folder)
    return {"partial": partial, "files": files}


async def _deliver(kind: str, text: str) -> None:
    from core import watchers

    await watchers.deliver_alert(kind, text)


# ------------------------------------------------------------------ dados
def _norm(text: str) -> str:
    from modules.quick_replies import _norm as norm

    return norm(text or "")


def _load() -> list[dict]:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        log.exception("Não consegui ler %s", _PATH)
        return []
    items = data.get("vigias") if isinstance(data, dict) else None
    return [w for w in (items or []) if isinstance(w, dict) and w.get("tipo")]


def _save(items: list[dict]) -> None:
    safe_io.write_json(_PATH, {"vigias": items})


def program_key(name: str) -> str:
    """'OBS.exe' / 'o OBS' -> 'obs' (sem .exe, sem acento, minúsculo). Só para comparar com processos."""
    words = _norm(re.sub(r"\.exe\b", "", str(name or ""), flags=re.I)).split()
    while words and words[0] in {"o", "a", "os", "as", "programa"}:
        words.pop(0)
    return " ".join(words)[:40]


def _matching(key: str, names: list[str]) -> list[str]:
    """Processos abertos que são o programa pedido (os apelidos, como 'instalador', viram um grupo)."""
    if key in _ALIASES:
        stems = [_norm(re.sub(r"\.exe$", "", n, flags=re.I)).replace(" ", "") for n in names]
        return [n for n, s in zip(names, stems) if any(a in s for a in _ALIASES[key])]
    from skills.system_guard import match_process

    return match_process(key, names)


def _label(w: dict) -> str:
    if w["tipo"] == "download":
        return "o download"
    if w["tipo"] == "cpu":
        return f"o processador abaixo de {w.get('limite', CPU_DEFAULT)}%"
    return f"o {w.get('nome') or w.get('alvo')}"


def _same(a: dict, b: dict) -> bool:
    return a["tipo"] == b["tipo"] and a.get("alvo", "") == b.get("alvo", "") and a.get("limite") == b.get("limite")


# ------------------------------------------------------------------ gatilhos
def _parse_create(norm: str, _original: str) -> Optional[dict]:
    norm = norm.strip()
    m = _CPU.match(norm)
    if m:
        return {"tipo": "cpu", "limite": int(m.group("limite") or CPU_DEFAULT)}
    if _DOWNLOAD.match(norm):
        return {"tipo": "download"}
    m = _PROGRAM.match(norm)
    if not m:
        return None
    key = program_key(m.group("programa"))
    if not key or re.search(r"\d", key) or key in {"download", "downloads", "processador", "cpu"}:
        return None  # "quando der 15h", "quando o download..." (outros gatilhos)
    if key not in _COMMON and not _matching(key, _process_names()):
        return None  # "quando a reunião terminar": não é programa (segue para a IA)
    return {"tipo": "programa", "programa": key}


def _parse_cancel(norm: str, _original: str) -> Optional[dict]:
    m = _CANCEL.match(norm.strip())
    if not m:
        return None
    alvo = (m.group("alvo") or m.group("alvo2") or "").strip()
    if alvo in {"sistema", "pc", "computador"}:
        return None  # "desliga os avisos do sistema" é do vigia do sistema (system_guard)
    if "vigi" not in norm and not any(w.get("expira", 0) > _now() for w in _load()):
        return None  # "cancela os avisos" sem vigia ativo: pode ser lembrete (segue para as funções antigas)
    return {"alvo": "" if alvo in {"tudo", "todos", "nada"} else alvo}


# ------------------------------------------------------------------ skills
def _card(items: list[dict], source: str) -> dict:
    rows = [{"label": _label(w), "value": f"expira em {max(0, int((w['expira'] - _now()) // 60))} min"} for w in items]
    return {"type": "skill", "data": {"tag": "VIGIAS", "source": source, "rows": rows}}


@skill(
    name="criar_vigia",
    sempre=True,  # V9.6.6: vai para a IA em todo pedido (core/skills/selector.py)
    title="criar o aviso",
    description="Avisa UMA vez quando algo acontecer no PC: um programa fechar (tipo=programa, com o nome), o "
                "download terminar (tipo=download) ou o processador baixar (tipo=cpu, limite em %). Não serve para "
                "horários: lembretes por hora continuam nos lembretes.",
    permission=Permission.ACTION,
    timeout=10,
    parse=_parse_create,
    params={
        "type": "object",
        "properties": {
            "tipo": {"type": "string", "enum": ["programa", "download", "cpu"]},
            "programa": {"type": "string", "description": "Nome do programa (só com tipo=programa), ex.: OBS."},
            "limite": {"type": "integer", "description": "Limite de uso do processador em % (padrão 30)."},
        },
        "required": ["tipo"],
    },
    examples=["me avisa quando o OBS fechar", "me avisa quando o download terminar",
              "me avisa quando a CPU ficar abaixo de 30%"],
)
async def criar_vigia(ctx: SkillContext, tipo: str, programa: str = "", limite: int = CPU_DEFAULT) -> SkillResult:
    now = _now()
    watch: dict = {"id": uuid.uuid4().hex[:8], "tipo": tipo, "criado": now, "expira": now + EXPIRE_S, "estado": {}}
    if tipo == "programa":
        key = program_key(programa)
        if not key:
            return SkillResult(ok=False, speech="Qual programa, senhor?")
        nome = key.upper() if len(key) <= 3 else key.title()
        running = await asyncio.to_thread(lambda: _matching(key, _process_names()))
        if not running:
            return SkillResult(ok=False, speech=f"Não encontrei o {nome} aberto, senhor.")
        watch.update(alvo=key, nome=nome)
        done = f"Aviso quando o {nome} fechar."
    elif tipo == "download":
        folder = _downloads_dir()
        snap = await asyncio.to_thread(_scan_downloads, folder, now)
        watch.update(alvo="download", estado={"baixando": snap["partial"], "arquivos": snap["files"], "visto": now})
        done = "Aviso quando o download terminar."
    elif tipo == "cpu":
        limite = max(5, min(95, int(limite or CPU_DEFAULT)))
        watch.update(alvo="cpu", limite=limite)
        done = f"Aviso quando o processador ficar abaixo de {limite}%."
    else:
        return SkillResult(ok=False, speech="Esse tipo de aviso eu ainda não sei fazer, senhor.")

    items = [w for w in _load() if w.get("expira", 0) > now]
    if any(_same(w, watch) for w in items):
        return SkillResult(speech=f"Já estou de olho, senhor. {done}")
    if len(items) >= MAX_WATCHES:
        return SkillResult(ok=False, speech=f"Já tenho {MAX_WATCHES} avisos ativos, senhor. Cancele um para criar outro.")
    items.append(watch)
    try:
        await asyncio.to_thread(_save, items)
    except Exception:  # noqa: BLE001 - nunca dizer "combinado" sem ter gravado
        log.exception("Não consegui gravar o vigia")
        return SkillResult(ok=False, speech="Não consegui criar o aviso agora, senhor. Pode repetir daqui a pouco?")
    return SkillResult(speech=f"Combinado, senhor. {done}")


@skill(
    name="listar_vigias",
    title="listar os avisos ativos",
    description="Diz quais avisos do tipo 'me avisa quando' estão ativos.",
    permission=Permission.READ,
    timeout=8,
    triggers=[_LIST.pattern],
    params={"type": "object", "properties": {}},
    examples=["o que você está vigiando?"],
)
def listar_vigias(ctx: SkillContext) -> SkillResult:
    items = [w for w in _load() if w.get("expira", 0) > _now()]
    if not items:
        return SkillResult(speech="Não estou vigiando nada agora, senhor.")
    names = [_label(w) for w in items[:LIST_SPOKEN]]
    fala = names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" e {names[-1]}"
    extra = len(items) - LIST_SPOKEN
    fala = f"Estou de olho n{fala[0]}{fala[1:]}, senhor." if fala.startswith(("o ", "a ")) else f"Estou de olho em {fala}, senhor."
    if extra > 0:
        fala += f" E mais {extra} no cartão."
    return SkillResult(speech=fala, cards=[_card(items, f"{len(items)} ativos")])


@skill(
    name="cancelar_vigia",
    title="cancelar o aviso",
    description="Cancela um aviso do tipo 'me avisa quando' (alvo: download, processador ou o nome do programa) "
                "ou todos (alvo vazio).",
    permission=Permission.ACTION,
    timeout=8,
    parse=_parse_cancel,
    params={"type": "object", "properties": {"alvo": {"type": "string", "description": "O que parar de vigiar; vazio = todos."}}},
    examples=["para de vigiar o download", "cancela os avisos"],
)
def cancelar_vigia(ctx: SkillContext, alvo: str = "") -> SkillResult:
    items = [w for w in _load() if w.get("expira", 0) > _now()]
    if not items:
        return SkillResult(speech="Não havia nenhum aviso ativo, senhor.")
    want = program_key(alvo)
    if want in {"processador", "cpu"}:
        want = "cpu"
    elif want in {"downloads"}:
        want = "download"
    keep = [w for w in items if want and want not in (w.get("alvo", ""), w["tipo"])]
    gone = len(items) - len(keep)
    if not gone:
        return SkillResult(speech=f"Não encontrei um aviso de {alvo}, senhor.")
    try:
        _save(keep)
    except Exception:  # noqa: BLE001
        log.exception("Não consegui cancelar o vigia")
        return SkillResult(ok=False, speech="Não consegui cancelar agora, senhor. Tente de novo daqui a pouco.")
    if not want:
        return SkillResult(speech="Cancelei todos os avisos, senhor." if gone > 1 else "Aviso cancelado, senhor.")
    return SkillResult(speech="Aviso cancelado, senhor.")


# ------------------------------------------------------------------ o laço
def _check(w: dict, now: float) -> Optional[str]:
    """Texto do aviso se a condição aconteceu (None = continua vigiando). Roda numa thread (psutil/disco)."""
    st = w.setdefault("estado", {})
    if w["tipo"] == "programa":
        if not _matching(w["alvo"], _process_names()):
            return f"Senhor, o {w.get('nome') or w['alvo']} foi fechado."
        return None
    if w["tipo"] == "cpu":
        if _cpu() < float(w.get("limite", CPU_DEFAULT)):
            st.setdefault("abaixo_desde", now)
            if now - st["abaixo_desde"] >= CPU_HOLD_S:
                return f"Senhor, o processador baixou para menos de {w.get('limite', CPU_DEFAULT)}%."
        else:
            st.pop("abaixo_desde", None)
        return None
    if w["tipo"] == "download":
        snap = _scan_downloads(_downloads_dir(), w.get("criado", now))
        before = st.get("arquivos") or {}
        stable = snap["files"] == before and now - st.get("visto", now) >= DOWNLOAD_STABLE_S
        if snap["files"] != before:
            st.update(arquivos=snap["files"], visto=now)
        if snap["partial"]:
            st["baixando"] = True
            return None
        if stable and (st.get("baixando") or snap["files"]):
            # o maior arquivo novo costuma ser o download (os outros são miniaturas e atalhos)
            biggest = max(snap["files"], key=lambda n: snap["files"][n]) if snap["files"] else ""
            return f"Senhor, o download terminou: {biggest}." if biggest else "Senhor, o download terminou."
        return None
    return None


async def check_once() -> int:
    """Uma passada pelos vigias: dispara os que aconteceram e os que expiraram (uma vez) e grava o resto."""
    items = _load()
    if not items:
        return 0
    now = _now()
    keep, fired = [], 0
    for w in items:
        if w.get("expira", 0) <= now:
            await _deliver("vigia", f"Senhor, parei de vigiar {_label(w)}: passaram 6 horas sem acontecer.")
            fired += 1
            continue
        try:
            text = await asyncio.to_thread(_check, w, now)
        except Exception:  # noqa: BLE001 - um vigia com problema não derruba os outros
            log.exception("Vigia %s falhou", w.get("id"))
            keep.append(w)
            continue
        if text:
            await _deliver("vigia", text)
            fired += 1
        else:
            keep.append(w)
    await asyncio.to_thread(_save, keep)
    return fired


@service("vigias_me_avisa")
async def vigias_loop() -> None:
    while True:
        await asyncio.sleep(INTERVAL_S)
        try:
            await check_once()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Erro no laço dos vigias (me avisa quando)")
