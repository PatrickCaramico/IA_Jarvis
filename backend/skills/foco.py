"""Modo Foco — guardião da atenção (V9.6.3, item 3 do roadmap de 17/12).

O pomodoro já existia (modules/focus.py: "liga o modo foco 25 minutos", widget ⏱ na central). Aqui entra:
- "foco em relatório por 50 minutos" / "vou focar no TCC por 40 minutos" -> o foco com a tarefa;
- enquanto dura a concentração, os avisos não urgentes esperam o fim (core/watchers.deliver_alert);
- se um app ou site de distração (YouTube, Instagram, TikTok, jogos...) ficar mais de 1 min na frente, um toque
  gentil, um por episódio ("Senhor, o foco agora é relatório. Faltam 18 minutos.");
- "libera o YouTube no foco" / "volta a vigiar o YouTube no foco": o que é trabalho para o senhor não conta. O que
  aparece na própria tarefa ("foco em editar o vídeo do YouTube") também não conta;
- no fim, o resumo: tempo, distrações e os avisos guardados (modules/focus.resumo_fim).
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from typing import Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, service, skill

log = logging.getLogger("jarvis.skills.foco")
_PATH = settings.DATA_DIR / "foco.json"
DISTRACAO_S = 60
CHECA_S = 15

# nome falado -> padrão no título da janela (normalizado) ou no executável
DISTRACOES = {
    "youtube": r"\byoutube\b", "instagram": r"\binstagram\b", "tiktok": r"\btiktok\b", "twitter": r"\btwitter\b|/ x\b",
    "facebook": r"\bfacebook\b", "netflix": r"\bnetflix\b", "twitch": r"\btwitch\b", "reddit": r"\breddit\b",
    "kwai": r"\bkwai\b", "prime video": r"\bprime video\b", "disney": r"\bdisney\b", "jogos": r"\bsteam\b|\bepic games\b",
}
JOGOS_EXE = {"steam.exe", "epicgameslauncher.exe", "riotclientservices.exe", "leagueclient.exe", "valorant.exe",
             "fortniteclient-win64-shipping.exe", "robloxplayerbeta.exe", "minecraft.exe", "minecraftlauncher.exe", "minecraft.windows.exe", "gta5.exe", "cs2.exe",
             "rocketleague.exe", "fc25.exe", "fc26.exe"}


def _norm(text: str) -> str:
    from modules.quick_replies import _norm as n

    return n(text or "")


def _load() -> dict:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError):
        log.exception("Foco: não consegui ler %s", _PATH.name)
        data = {}
    if not isinstance(data, dict):
        data = {}
    data["liberados"] = [x for x in (data.get("liberados") or []) if x in DISTRACOES]
    return data


def _save(data: dict) -> None:
    safe_io.write_json(_PATH, data)


# ------------------------------------------------------------------ iniciar
_INICIO = [
    re.compile(r"^(?:jarvis\s+)?(?:(?:liga|ativa|inicia|comeca)\s+o\s+)?(?:modo\s+)?foco\s+(?:em|no|na|nos|nas|para|pra)\s+"
               r"(?P<tarefa>.+?)(?:\s+(?:por|durante)\s+(?P<min>\d{1,3})\s+minutos?)?$"),
    re.compile(r"^(?:jarvis\s+)?vou\s+(?:focar|me\s+concentrar)\s+(?:em|no|na|nos|nas)\s+(?P<tarefa>.+?)"
               r"(?:\s+(?:por|durante)\s+(?P<min>\d{1,3})\s+minutos?)?$"),
]


def parse_inicio(norm: str, original: str) -> Optional[dict]:
    for rx in _INICIO:
        m = rx.match(norm)
        if not m:
            continue
        tarefa = m.group("tarefa").strip()
        if re.fullmatch(r"\d+(?:\s+minutos?)?", tarefa):
            return None  # "modo foco em 30 minutos" segue no pomodoro de sempre
        minutos = int(m.group("min") or 25)
        if not 5 <= minutos <= 180:
            return None
        return {"tarefa": _com_acento(tarefa, original), "minutos": minutos}
    return None


def _com_acento(nome_norm: str, original: str) -> str:
    alvo = nome_norm.split()
    toks = re.findall(r"[\wÀ-ÿ]+", original or "")
    for i in range(len(toks)):
        if alvo and [_norm(t) for t in toks[i:i + len(alvo)]] == alvo:
            return " ".join(toks[i:i + len(alvo)])
    return nome_norm


@skill(
    name="foco_iniciar",
    title="começar o foco numa tarefa",
    description="Começa o Modo Foco numa tarefa por N minutos: segura os avisos não urgentes e dá um toque gentil se "
                "o senhor abrir algo que distrai.",
    permission=Permission.ACTION,
    timeout=5,
    parse=parse_inicio,
    params={"type": "object", "properties": {
        "tarefa": {"type": "string", "maxLength": 60}, "minutos": {"type": "integer", "minimum": 5, "maximum": 180}},
        "required": ["tarefa"]},
    examples=["foco em relatório por 50 minutos", "vou focar no TCC por 40 minutos"],
)
async def foco_iniciar(ctx: SkillContext, tarefa: str, minutos: int = 25) -> SkillResult:
    from modules import focus

    _guarda.reset()
    return SkillResult(speech=focus.start_focus(minutes=int(minutos), tarefa=tarefa))


# ------------------------------------------------------------------ liberar / vigiar
def _parse_liberar(norm: str, original: str) -> Optional[dict]:
    nomes = "|".join(sorted(DISTRACOES, key=len, reverse=True))
    m = re.match(rf"^(?:jarvis\s+)?(?P<acao>libera|liberar|desbloqueia|volta\s+a\s+vigiar|vigia|bloqueia)\s+(?:o\s+|a\s+|os\s+)?"
                 rf"(?P<nome>{nomes})\s+(?:no|do|durante\s+o)\s+(?:modo\s+)?foco$", norm)
    if not m:
        return None
    return {"nome": m.group("nome"), "liberar": m.group("acao").startswith(("libera", "desbloq"))}


@skill(
    name="foco_liberar",
    title="liberar ou vigiar um site no foco",
    description="Diz ao guardião do foco que um site ou app (YouTube, Instagram, jogos...) é trabalho e não conta como "
                "distração, ou volta a vigiar.",
    permission=Permission.ACTION,
    timeout=3,
    parse=_parse_liberar,
    params={"type": "object", "properties": {"nome": {"type": "string", "enum": sorted(DISTRACOES)},
                                             "liberar": {"type": "boolean"}}, "required": ["nome", "liberar"]},
    examples=["libera o YouTube no foco", "volta a vigiar o YouTube no foco"],
)
def foco_liberar(ctx: SkillContext, nome: str, liberar: bool) -> SkillResult:
    data = _load()
    lib = set(data["liberados"])
    (lib.add if liberar else lib.discard)(nome)
    data["liberados"] = sorted(lib)
    _save(data)
    if liberar:
        return SkillResult(speech=f"Combinado, senhor: {nome} não conta mais como distração no foco.")
    return SkillResult(speech=f"Combinado, senhor: volto a avisar se {nome} tomar o foco.")


# ------------------------------------------------------------------ guardião
def janela_frente() -> tuple[str, str]:
    """(executável, título) da janela da frente; ('', '') fora do Windows."""
    if os.name != "nt":
        return "", ""
    import ctypes

    from skills.tempo_de_tela import foreground_exe

    u = ctypes.windll.user32
    buf = ctypes.create_unicode_buffer(512)
    u.GetWindowTextW(u.GetForegroundWindow(), buf, 512)
    return (foreground_exe() or "").lower(), buf.value


def distracao(exe: str, titulo: str, tarefa: str, liberados: list[str], caminho: str = "", pid: int = 0) -> Optional[str]:
    """Nome da distração na frente, ou None (o que está liberado ou na própria tarefa não conta)."""
    from modules import partida

    t = _norm(titulo)
    tarefa_n = _norm(tarefa)
    for nome, rx in DISTRACOES.items():
        if nome in liberados or (nome != "jogos" and nome in tarefa_n):
            continue
        # V9.6.8: o Minecraft Java é um javaw.exe comum, e passava pelo foco sem aviso; o iniciador continua contando
        if re.search(rx, t) or (nome == "jogos" and (exe in JOGOS_EXE or partida.minecraft_java(exe, caminho, titulo, pid))):
            return nome
    return None


class _Guarda:
    """Episódios de distração: conta quando começa e dá o toque uma vez quando passa de 1 min."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.nome: Optional[str] = None
        self.desde = 0.0
        self.tocou = False

    def passo(self, agora: float, nome: Optional[str]) -> bool:
        from modules import focus

        if nome is None:
            self.reset()
            return False
        if nome != self.nome:
            self.nome, self.desde, self.tocou = nome, agora, False
            return False
        if not self.tocou and agora - self.desde >= DISTRACAO_S:
            self.tocou = True
            focus.session.distracoes += 1
            return True
        return False


_guarda = _Guarda()


def toque(nome: str) -> str:
    from modules import focus

    st = focus.session.status()
    falta = max(1, st["remaining_seconds"] // 60)
    alvo = f"o foco agora é {st['tarefa']}" if st.get("tarefa") else "ainda estamos no modo foco"
    return f"Senhor, {alvo}. Faltam {falta} minutos. Isso pode esperar."


@service("guardiao_foco")
async def guardiao_foco() -> None:
    from core import watchers
    from modules import focus, partida

    while True:
        try:
            if focus.holding():
                exe, titulo = await asyncio.to_thread(janela_frente)
                liberados = (await asyncio.to_thread(_load))["liberados"]
                java = await asyncio.to_thread(partida.java_da_frente, exe)  # o título pode ser o de um pacote de mods
                nome = await asyncio.to_thread(distracao, exe, titulo, focus.session.tarefa, liberados, **java)
                if _guarda.passo(time.monotonic(), nome):
                    await watchers.deliver_alert("foco", toque(nome))
            else:
                _guarda.reset()
        except Exception:  # noqa: BLE001
            log.exception("Foco: o laço do guardião falhou")
        await asyncio.sleep(CHECA_S)
