"""HUD no segundo monitor (V9.6.3): a tela ambiente que acompanha o momento (livre, foco, gravação, jogo, noite).

"Mostra o HUD" abre a janela no monitor do JARVIS (o mesmo escolhido em skills/tela_jarvis), sem tirar o foco do
teclado. "Apaga o HUD" fecha. O conteúdo é montado em modules/hud.py; a tela é o HudAmbiente.jsx (?display=secondary).
"""
from __future__ import annotations

import importlib.util
import logging
import re
import socket
import subprocess
import time
from pathlib import Path
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill
from modules import hud

log = logging.getLogger("jarvis.skills.hud")
_J = r"^(?:jarvis[\s,]+)?"
_HUD = r"(?:hud|h\s?u\s?d|rud|raud|painel\s+ambiente)"
_ACOES = [
    ("relogio", _J + rf"(?:(?:deixa|coloca|mostra|quero)\s+)?(?:o\s+)?{_HUD}\s+(?:so|somente|apenas)\s+(?:com\s+)?(?:o\s+)?relogio$"),
    ("completo", _J + rf"(?:(?:deixa|coloca|mostra|volta|quero)\s+)?(?:o\s+)?{_HUD}\s+(?:completo|normal|inteiro)$"),
    ("placar", _J + rf"(?:fixa|fixe|prende|deixa|coloca)\s+o\s+placar\s+(?:no|na\s+tela\s+do)\s+{_HUD}$"),
    ("sem_placar", _J + rf"(?:tira|tire|solta|solte|remove)\s+o\s+placar\s+d[oa]\s+{_HUD}$"),
    ("apagar", _J + rf"(?:apaga|apague|desliga|desligue|fecha|feche|esconde|esconda|tira)\s+(?:o\s+)?{_HUD}$"),
    ("mostrar", _J + rf"(?:mostra|mostre|abre|abra|liga|ligue|acende|acenda|ativa|ative)\s+(?:o\s+)?{_HUD}(?:\s+n[oa]\s+(?:segundo\s+monitor|segunda\s+tela|outra\s+tela))?$"),
]
TITULO = "JARVIS · HUD"
TITULOS = (TITULO, "JARVIS · Segunda tela")
CENTRAL_LOCAL = "http://127.0.0.1:5173/"
ESPERA_S = 8.0


# ------------------------------------------------------------------ janela
def _desktop():
    from skills.tela_jarvis import tela

    return tela.get_desktop()


def _janela(dk):
    return next((w for w in dk.windows() if w.title.startswith(TITULOS)), None)


def _lancador():
    """scripts/ligar_jarvis.py: já sabe achar o Edge ou o Chrome e o endereço da central."""
    spec = importlib.util.spec_from_file_location("jarvis_ligar", Path(__file__).resolve().parents[2] / "scripts" / "ligar_jarvis.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _endereco() -> str:
    """A central deste PC, se estiver no ar (é a mesma versão do backend); senão, a do site."""
    try:
        with socket.create_connection(("127.0.0.1", 5173), timeout=0.5):
            return f"{CENTRAL_LOCAL}?display=secondary"
    except OSError:
        return f"{_lancador().CENTRAL_URL}?display=secondary"


def _abrir_navegador() -> bool:
    exe = _lancador().navegador_app()
    if exe is None:
        return False
    subprocess.Popen([str(exe), f"--app={_endereco()}"], close_fds=True)  # noqa: S603 - programa e endereço fixos
    return True


def abrir() -> str:
    """Abre (ou traz) a janela do HUD para o monitor do JARVIS. "monitor" | "janela" | "sem" (não deu para abrir)."""
    from skills.tela_jarvis import load_prefs, tela

    dk = _desktop()
    if dk is None:
        return "sem"
    antes = dk.foreground()
    win = _janela(dk)
    if win is None:
        if not _abrir_navegador():
            return "sem"
        fim = time.monotonic() + ESPERA_S
        while win is None and time.monotonic() < fim:
            time.sleep(0.3)
            win = _janela(dk)
        if win is None:
            return "sem"
    mon, proprio = tela.pick_monitor(dk.monitors(), load_prefs()["monitor"])
    if mon is not None:
        dk.move(win.hwnd, (mon.left, mon.top, mon.width, mon.height) if proprio else tela.separate_rect(mon))
        if proprio:
            dk.maximize(win.hwnd)
        dk.raise_no_focus(win.hwnd)
    if antes and dk.foreground() != antes:
        dk.focus(antes)  # a janela nova não pode ficar com o teclado do senhor
    return "monitor" if proprio else "janela"


def fechar() -> None:
    """Fecha só a janela própria do HUD. Numa aba do navegador do senhor, o título vem com o nome do navegador: ali o
    HUD só escurece, porque fechar a janela levaria as outras abas junto."""
    dk = _desktop()
    if dk is None:
        return
    for w in dk.windows():
        if w.title == TITULO:
            dk.close(w.hwnd)


# ------------------------------------------------------------------ comandos
def _parse(norm: str, _original: str = "") -> Optional[dict]:
    text = (norm or "").strip(" .!?")
    return next(({"acao": acao} for acao, rx in _ACOES if re.match(rx, text)), None)


@skill(
    name="hud_controle",
    title="controlar o HUD",
    description="Mostra, apaga ou ajusta o HUD (tela ambiente do segundo monitor): completo, só com o relógio, placar fixo.",
    permission=Permission.ACTION,
    timeout=20,
    parse=_parse,
    params={"type": "object", "required": ["acao"],
            "properties": {"acao": {"type": "string", "enum": [a for a, _ in _ACOES]}}},
    examples=["mostra o HUD", "apaga o HUD", "HUD só com o relógio", "HUD completo", "fixa o placar no HUD"],
)
def hud_controle(ctx: SkillContext, acao: str) -> SkillResult:
    if acao == "apagar":
        hud.mudar(ligado=False)
        try:
            fechar()
        except Exception:  # noqa: BLE001 - a tela já escurece sozinha
            log.exception("HUD: não consegui fechar a janela")
        return SkillResult(speech="HUD apagado, senhor. Os avisos continuam guardados.")
    ajuste = {"relogio": {"so_relogio": True}, "completo": {"so_relogio": False},
              "placar": {"placar": True, "so_relogio": False}, "sem_placar": {"placar": False}, "mostrar": {}}[acao]
    if acao == "sem_placar":
        hud.mudar(**ajuste)
        return SkillResult(speech="Tirei o placar do HUD, senhor.")
    e = hud.mudar(ligado=True, mostrar=time.time(), **ajuste)
    try:
        onde = abrir()
    except Exception:  # noqa: BLE001
        log.exception("HUD: não consegui abrir a janela")
        onde = "sem"
    if onde == "sem":
        return SkillResult(ok=False, speech="Não consegui abrir a janela do HUD, senhor. Abra a segunda tela pela central, que ele aparece lá.")
    fala = {"relogio": "HUD só com o relógio, senhor. Para voltar, diga: HUD completo.",
            "completo": "HUD completo, senhor.",
            "placar": "Placar fixado no HUD, senhor. À noite, fica só o relógio."}.get(acao)
    if fala is None:
        fala = "HUD na tela, senhor." + (" Está só com o relógio; para tudo, diga: HUD completo." if e["so_relogio"] else "")
    if onde == "janela":
        fala += " Como há um monitor só, abri numa janela à parte."
    return SkillResult(speech=fala)


@skill(
    name="hud_o_que_tem",
    title="dizer o que está no HUD",
    description="Diz o que o HUD do segundo monitor está mostrando agora.",
    permission=Permission.READ,
    timeout=8,
    triggers=[_J + rf"(?:o\s+)?que\s+(?:e\s+que\s+)?(?:tem|esta|aparece|ta)\s+(?:mostrando\s+|aparecendo\s+)?(?:no|o)\s+{_HUD}(?:\s+agora)?$"],
    examples=["o que tem no HUD?"],
)
async def hud_o_que_tem(ctx: SkillContext) -> SkillResult:
    dados = await hud.para_tela()
    if not dados["ligado"]:
        return SkillResult(speech="O HUD está apagado, senhor. Para ligar, diga: mostra o HUD.")
    itens = hud.em_palavras(dados)
    if not itens:
        return SkillResult(speech="Só o relógio, senhor.")
    from skills.rotinas import join_pt

    return SkillResult(speech=f"No HUD estão o relógio e: {join_pt(itens)}.")
