"""V9.6.1: "Guarda meu trabalho" / "Volta pro projeto X" — um retrato do momento, restaurado com uma frase.

  - "guarda meu trabalho como estudo" (ou só "guarda meu trabalho" = "trabalho"): guarda as janelas e posições
    (skill salvar_workspace), as abas do navegador do JARVIS (skill sessao_navegador) e a música que está tocando
    no Spotify (faixa, playlist e o ponto da música);
  - "volta pro projeto estudo" / "retoma o trabalho estudo": remonta as janelas, reabre as abas e volta a música
    do mesmo ponto;
  - "quais trabalhos eu guardei?" lista.

Reaproveita as skills que já existem (ctx.call: as mesmas regras de permissão) e guarda só o resumo em
data/projetos.json. Cada parte que não der (sem Windows, sem abas, nada tocando) é dita com honestidade; o resto
segue.

Frases que NÃO são desta skill: "salva esse layout como X" (só janelas, skills/workspace), "salva as abas como
sessão X" (só abas, skills/navegador), "anota um projeto: ..." / "quais são meus projetos" (bloco de ideias).
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, skill

log = logging.getLogger("jarvis.skills.projeto")

_PATH: Path = settings.DATA_DIR / "projetos.json"
DEFAULT_NAME = "trabalho"
MAX_PROJECTS = 12

_NAME = r"(?P<nome>[a-z0-9][a-z0-9 ]{1,39})"
_SAVE = re.compile(r"^(?:jarvis\s+)?(?:guarda|guarde|salva|salve|congela|congele)\s+(?:o\s+)?(?:meu|o)\s+trabalho"
                   rf"(?:\s+(?:como|com o nome(?: de)?|no projeto|na pasta)\s+{_NAME})?$")
_RESTORE = re.compile(r"^(?:jarvis\s+)?(?:volta|volte|voltar|retoma|retome|retomar|reabre|reabra|restaura|restaure)\s+"
                      rf"(?:pro|para o|ao|o|no)\s+(?:projeto|trabalho)(?:\s+{_NAME})?$")
_LIST = re.compile(r"^(?:jarvis\s+)?(?:quais|que)\s+(?:trabalhos|projetos\s+salvos|retratos)\s+(?:eu\s+)?(?:guardei|salvei|tenho)$")


def _key(nome: str) -> str:
    from modules.quick_replies import _norm

    return " ".join(_norm(nome or "").split())[:40] or DEFAULT_NAME


def _load() -> dict:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.exception("Não consegui ler %s", _PATH)
        return {}
    return data if isinstance(data, dict) else {}


def _parse_save(norm: str, _original: str) -> Optional[dict]:
    m = _SAVE.match(norm.strip())
    return {"nome": _key(m.group("nome") or DEFAULT_NAME)} if m else None


def _parse_restore(norm: str, _original: str) -> Optional[dict]:
    m = _RESTORE.match(norm.strip())
    if not m:
        return None
    if not m.group("nome"):
        # "volta pro trabalho" sem nome: só é desta skill se há um trabalho guardado com esse nome
        return {"nome": DEFAULT_NAME} if DEFAULT_NAME in _load() else None
    return {"nome": _key(m.group("nome"))}


def _music_snapshot() -> Optional[dict]:
    from modules import spotify

    if not spotify.connected():
        return None
    return spotify.playback_snapshot()


def _music_resume(snap: dict) -> None:
    from modules import spotify

    spotify.resume_snapshot(snap)


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " e " + parts[-1]


@skill(
    name="guardar_trabalho",
    title="guardar o trabalho",
    description="Guarda um retrato do momento com um nome: as janelas e posições, as abas do navegador e a música "
                "que está tocando, para voltar depois com 'volta pro projeto <nome>'.",
    permission=Permission.ACTION,
    allow_remote=False,
    timeout=60,
    parse=_parse_save,
    params={"type": "object", "properties": {"nome": {"type": "string", "description": "Nome (ex.: estudo, cliente X)."}}},
    examples=["guarda meu trabalho como estudo", "guarda meu trabalho"],
)
async def guardar_trabalho(ctx: SkillContext, nome: str = DEFAULT_NAME) -> SkillResult:
    key = _key(nome)
    data = _load()
    if key not in data and len(data) >= MAX_PROJECTS:
        return SkillResult(ok=False, speech=f"Já são {MAX_PROJECTS} trabalhos guardados, senhor. Guarde por cima de um deles.")
    janelas = await ctx.call("salvar_workspace", nome=key)
    abas = await ctx.call("sessao_navegador", acao="salvar", nome=key)
    try:
        musica = await asyncio.to_thread(_music_snapshot)
    except Exception:  # noqa: BLE001 - sem música, o resto segue
        log.exception("Não consegui ler o que o Spotify está tocando")
        musica = None
    saved = [p for p, ok in (("as janelas", janelas.ok), ("as abas", abas.ok), ("a música", bool(musica))) if ok]
    if not saved:
        return SkillResult(ok=False, speech="Não consegui guardar nada agora, senhor: nem janelas, nem abas, nem música.")
    data[key] = {"janelas": janelas.ok, "abas": abas.ok, "musica": musica, "salvo_em": datetime.now().isoformat(timespec="seconds")}
    try:
        await asyncio.to_thread(safe_io.write_json, _PATH, data)
    except Exception:  # noqa: BLE001
        log.exception("Não consegui gravar o trabalho %s", key)
        return SkillResult(ok=False, speech="Não consegui guardar agora, senhor. Tente de novo daqui a pouco.")
    rows = [{"label": "Janelas", "value": "guardadas" if janelas.ok else "não deu"},
            {"label": "Abas", "value": "guardadas" if abas.ok else "não deu"},
            {"label": "Música", "value": f"{musica['title']} — {musica['artist']}" if musica else "nada tocando"}]
    return SkillResult(speech=f"Trabalho {key} guardado, senhor: {_join(saved)}. Para voltar, diga: volta pro projeto {key}.",
                       cards=[{"type": "skill", "data": {"tag": "TRABALHO GUARDADO", "source": key, "rows": rows}}])


@skill(
    name="voltar_projeto",
    title="voltar ao projeto",
    description="Restaura um trabalho guardado: remonta as janelas, reabre as abas do navegador e volta a música do mesmo ponto.",
    permission=Permission.ACTION,
    allow_remote=False,
    timeout=90,
    parse=_parse_restore,
    params={"type": "object", "required": ["nome"], "properties": {"nome": {"type": "string"}}},
    examples=["volta pro projeto estudo"],
)
async def voltar_projeto(ctx: SkillContext, nome: str) -> SkillResult:
    key = _key(nome)
    data = _load()
    item = data.get(key)
    if not item:
        others = ", ".join(sorted(data)) if data else ""
        return SkillResult(ok=False, speech=f"Não tenho um trabalho {key} guardado, senhor." + (f" Os guardados: {others}." if others else ""))
    done, failed = [], []
    if item.get("janelas"):
        r = await ctx.call("abrir_workspace", nome=key)
        (done if r.ok else failed).append("as janelas")
    if item.get("abas"):
        r = await ctx.call("sessao_navegador", acao="abrir", nome=key)
        (done if r.ok else failed).append("as abas")
    if item.get("musica"):
        try:
            await asyncio.to_thread(_music_resume, item["musica"])
            done.append("a música")
        except Exception:  # noqa: BLE001
            log.exception("Não consegui voltar a música do trabalho %s", key)
            failed.append("a música")
    if not done:
        return SkillResult(ok=False, speech=f"Não consegui voltar o trabalho {key}, senhor.")
    speech = f"De volta ao {key}, senhor: {_join(done)}."
    if failed:
        speech += f" Não consegui {_join(failed)}."
    return SkillResult(speech=speech)


@skill(
    name="listar_trabalhos",
    title="listar os trabalhos guardados",
    description="Lista os trabalhos guardados com 'guarda meu trabalho'.",
    permission=Permission.READ,
    timeout=5,
    triggers=[_LIST.pattern],
    params={"type": "object", "properties": {}},
    examples=["quais trabalhos eu guardei?"],
)
def listar_trabalhos(ctx: SkillContext) -> SkillResult:
    data = _load()
    if not data:
        return SkillResult(speech="Ainda não guardei nenhum trabalho, senhor. Diga: guarda meu trabalho como estudo.")
    names = sorted(data)
    return SkillResult(speech=f"Guardei {len(names)} {'trabalho' if len(names) == 1 else 'trabalhos'}, senhor: {_join(names)}.")
