"""V9.6.2: mensagem no WhatsApp que o JARVIS ENVIA depois do "sim".

Antes (V4.5, modules/whatsapp.py), o JARVIS abria a conversa com o texto pronto e o senhor tocava em enviar, e a frase
precisava da palavra "WhatsApp". Agora:
  - "manda mensagem pra Ana dizendo que eu chego às 8" / "manda um zap pro João: bom dia" /
    "whatsapp para a Ana: já estou saindo" / "fala pra Ana no whatsapp que eu chego às 8"
    -> "Mando para Ana: 'eu chego às 8'? Diga sim."  -> no "sim": abre a conversa no WhatsApp do PC e aperta Enter.
  - "salva o contato Ana 11 99999-8888" / "o número da Ana é 11 99999-8888"
  - "quais contatos você tem?"

Regras:
  - CRITICAL: nada sai sem o senhor ouvir a mensagem e dizer "sim"; pedido vindo de outro aparelho é recusado (o envio
    aperta teclas no PC).
  - Só envia sozinho pelo aplicativo WhatsApp do Windows. Sem o aplicativo, abre o WhatsApp Web com tudo pronto e o
    senhor toca em enviar (o Web pode estar desconectado, e o JARVIS não diria que enviou sem ter enviado).
  - Antes do Enter, confere que a janela da frente é a do WhatsApp; se não for, não aperta nada e avisa.
  - Precisa do número salvo: o JARVIS não lê a agenda do celular.
  - O texto e o nome só viram parâmetros de um link whatsapp:// (com quote); nunca viram comando.
"""
from __future__ import annotations

import logging
import os
import re
import time
import unicodedata
import webbrowser
from typing import Optional
from urllib.parse import quote

from core.skills import Permission, SkillContext, SkillResult, skill
from modules import whatsapp as contatos

log = logging.getLogger("jarvis.skills.whatsapp")

WAIT_WINDOW_S = 15.0   # o aplicativo pode demorar para abrir
SETTLE_S = 2.5         # tempo para a conversa carregar e o texto entrar na caixa
VK_RETURN = 0x0D
MAX_TEXT = 1000

# Quem não é pessoa (são de outras skills): "manda pro celular", "avisa todo mundo"
_NOT_PEOPLE = {"celular", "meu celular", "telefone", "meu telefone", "pc", "computador", "todo mundo", "todos",
               "tela", "central", "grupo"}

_WHO = r"(?P<who>[a-z][a-z0-9]*(?:\s+[a-z][a-z0-9]*){0,3}?)"
_SEP = r"(?:\s*:\s*|\s+dizendo(?:\s+que)?\s+|\s+falando(?:\s+que)?\s+|\s+com\s+o\s+texto\s+|\s+que\s+)"
_ZAP = r"(?:no\s+|pelo\s+|por\s+)?(?:whatsapp|whats|zap|zapzap)"
_SEND = [
    # manda (uma) mensagem/msg/um zap (no whatsapp) pra Ana dizendo ...
    re.compile(r"^(?:jarvis\s+)?(?:manda|mande|envia|envie|escreve|escreva)\s+(?:uma\s+|um\s+)?"
               r"(?:mensagem|msg|zap|recado|whatsapp)(?:\s+" + _ZAP + r")?\s+(?:para|pra|pro)\s+(?:a\s+|o\s+)?"
               + _WHO + r"(?:\s+" + _ZAP + r")?" + _SEP + r"(?P<text>.+)$"),
    # (manda) no whatsapp pra Ana: ... / whatsapp para a Ana: ...
    re.compile(r"^(?:jarvis\s+)?(?:(?:manda|mande|envia|envie)\s+)?" + _ZAP + r"\s+(?:para|pra|pro)\s+(?:a\s+|o\s+)?"
               + _WHO + _SEP + r"(?P<text>.+)$"),
    # fala pra Ana no whatsapp que ...
    re.compile(r"^(?:jarvis\s+)?(?:fala|diz|avisa)\s+(?:para|pra|pro)\s+(?:a\s+|o\s+)?" + _WHO + r"\s+" + _ZAP
               + _SEP + r"(?P<text>.+)$"),
]
_SAVE = [
    re.compile(r"^(?:jarvis\s+)?(?:salva|salve|grava|grave|adiciona|adicione|anota|anote)\s+(?:o\s+)?"
               r"(?:contato|numero|telefone|whatsapp)\s+(?:d[aeo]\s+)?(?P<who>[a-z][a-z ]{0,40}?)\s*:?\s+(?P<phone>\(?\+?[\d][\d ()./-]{7,})$"),
    re.compile(r"^(?:jarvis\s+)?o\s+(?:numero|telefone|whatsapp|zap)\s+d[aeo]\s+(?P<who>[a-z][a-z ]{0,40}?)\s+e\s+"
               r"(?P<phone>\(?\+?[\d][\d ()./-]{7,})$"),
]
_LIST = re.compile(r"^(?:jarvis\s+)?(?:quais|que)\s+contatos\s+(?:voce\s+)?(?:tem|sabe|conhece|guardou|salvou)"
                   r"(?:\s+salvos?)?(?:\s+no\s+whatsapp)?$|^(?:jarvis\s+)?(?:lista|mostra)\s+(?:os\s+|meus\s+)?contatos$")


# ------------------------------------------------------------------ frases
def _plain_same_length(text: str) -> str:
    """Minúsculas e sem acento, com o MESMO tamanho da original (para recortar o texto como foi escrito)."""
    out = []
    for ch in text:
        base = unicodedata.normalize("NFD", ch)
        out.append("".join(c for c in base if unicodedata.category(c) != "Mn")[:1].lower() or " ")
    return "".join(out)


def _split(original: str) -> Optional[tuple[str, str, str]]:
    """(nome normalizado, nome como foi escrito, texto como foi escrito)"""
    raw = (original or "").strip().rstrip(".!")
    plain = re.sub(r"[,!?;]", " ", _plain_same_length(raw))  # "Jarvis, manda..." (mesmo tamanho: recorta a original)
    for rx in _SEND:
        m = rx.match(plain)
        if m:
            who = " ".join(m.group("who").split())
            prefix = re.match(r"^(?:minha|meu|a|o)\s+", who)  # "pra minha mãe" -> contato "Mãe"
            start = m.start("who") + (prefix.end() if prefix else 0)
            who = who[prefix.end():] if prefix else who
            who_raw = " ".join(raw[start:m.end("who")].split())
            text = raw[m.start("text"):m.end("text")].strip().strip("\"'“”")
            if who in _NOT_PEOPLE or not text:
                return None
            return who, who_raw, text[:MAX_TEXT]
    return None


def parse_send(norm: str, original: str = "") -> Optional[dict]:
    """Com o contato salvo: para quem e o quê. Sem o contato, quem responde é a skill whatsapp_sem_contato."""
    got = _split(original or norm)
    if not got:
        return None
    found = contatos.find_contact(got[0])
    if not found:
        return None
    return {"para": found[0], "texto": got[2]}


def parse_unknown(norm: str, original: str = "") -> Optional[dict]:
    got = _split(original or norm)
    if not got or contatos.find_contact(got[0]):
        return None
    return {"para": got[1][:1].upper() + got[1][1:]}


def parse_save(norm: str, original: str = "") -> Optional[dict]:
    raw = (original or norm).strip().rstrip(".!")
    plain = re.sub(r"[,!?;]", " ", _plain_same_length(raw))
    for rx in _SAVE:
        m = rx.match(plain)
        if m:
            who = raw[m.start("who"):m.end("who")].strip()
            digits = re.sub(r"\D", "", m.group("phone"))
            if 10 <= len(digits) <= 13 and who:
                return {"nome": who, "numero": digits}
    return None


# ------------------------------------------------------------------ envio (Windows; trocado nos testes)
def _open(phone: str, text: str) -> str:
    """Abre a conversa com o texto. 'app' = aplicativo do Windows; 'web' = WhatsApp Web no navegador."""
    app_url = f"whatsapp://send?phone={quote(phone)}&text={quote(text)}"
    try:
        os.startfile(app_url)  # type: ignore[attr-defined]
        return "app"
    except (OSError, AttributeError):
        webbrowser.open(f"https://web.whatsapp.com/send?phone={quote(phone)}&text={quote(text)}")
        return "web"


def _whatsapp_window(desktop):
    for w in desktop.windows():
        if "whatsapp" in (w.process or "").lower() or (w.title or "").strip().lower() == "whatsapp":
            return w
    return None


def _press_enter(desktop) -> None:
    desktop.u.keybd_event(VK_RETURN, 0, 0, 0)
    desktop.u.keybd_event(VK_RETURN, 0, 2, 0)  # KEYEVENTF_KEYUP


def send_now(phone: str, text: str) -> str:
    """'enviado' | 'web' (abriu o Web, o senhor toca em enviar) | 'aberto' (abriu, mas não deu para apertar Enter)."""
    from skills.workspace import get_desktop

    how = _open(phone, text)
    if how == "web":
        return "web"
    desktop = get_desktop()
    if desktop is None:
        return "aberto"
    deadline = time.monotonic() + WAIT_WINDOW_S
    win = None
    while time.monotonic() < deadline:
        win = _whatsapp_window(desktop)
        if win is not None:
            if win.minimized:
                desktop.u.ShowWindow(win.hwnd, 9)  # SW_RESTORE
            if desktop.foreground() == win.hwnd or desktop.focus_checked(win.hwnd):
                break
        time.sleep(0.4)
    else:
        log.warning("WhatsApp: a janela não veio para a frente em %.0f s", WAIT_WINDOW_S)
        return "aberto"
    time.sleep(SETTLE_S)
    if desktop.foreground() != win.hwnd:  # o senhor trocou de janela nesse meio-tempo: não aperta Enter em outra
        log.warning("WhatsApp: outra janela na frente na hora de enviar; não apertei Enter")
        return "aberto"
    _press_enter(desktop)
    time.sleep(0.3)
    return "enviado"


# ------------------------------------------------------------------ skills
def _confirm(args: dict) -> str:
    return f"Mando para {args.get('para')}: \"{args.get('texto')}\"? Diga sim para enviar."


@skill(
    name="enviar_whatsapp",
    title="enviar a mensagem no WhatsApp",
    nivel="externa",  # V9.6.3: sai do PC (histórico de ações)
    description=("Envia uma mensagem de WhatsApp para um contato salvo no JARVIS (nome e texto). Pergunta antes e só "
                 "envia depois do sim. Ex.: 'manda mensagem pra Ana dizendo que eu chego às 8'."),
    permission=Permission.CRITICAL,
    timeout=40,
    confirm_text=_confirm,
    parse=parse_send,
    params={"type": "object",
            "properties": {"para": {"type": "string", "description": "nome do contato salvo"},
                           "texto": {"type": "string", "maxLength": MAX_TEXT}},
            "required": ["para", "texto"]},
    examples=["manda mensagem pra Ana dizendo que eu chego às 8", "manda um zap pro João: bom dia"],
)
def enviar_whatsapp(ctx: SkillContext, para: str, texto: str) -> SkillResult:
    found = contatos.find_contact(para)
    if not found:
        return SkillResult(ok=False, speech=f"Não tenho o número de {para}, senhor. Diga: salva o contato {para} e o número.")
    nome, phone = found
    texto = " ".join(str(texto).split())[:MAX_TEXT]
    if not texto:
        return SkillResult(ok=False, speech="A mensagem ficou vazia, senhor. Diga de novo o que devo mandar.")
    try:
        result = send_now(phone, texto)
    except Exception:
        log.exception("WhatsApp: falha ao enviar para %s", nome)
        return SkillResult(ok=False, speech="Não consegui abrir o WhatsApp agora, senhor. Tente de novo em instantes.")
    card = {"type": "skill", "data": {"tag": "WHATSAPP", "source": nome,
                                      "rows": [{"label": "Mensagem", "value": texto}]}}
    if result == "enviado":
        card["data"]["rows"].append({"label": "Situação", "value": "enviada"})
        return SkillResult(speech=f"Mensagem enviada para {nome}, senhor.", cards=[card])
    if result == "web":
        card["data"]["rows"].append({"label": "Situação", "value": "pronta no WhatsApp Web"})
        return SkillResult(speech=(f"Abri a conversa com {nome} no WhatsApp Web com a mensagem pronta, senhor. "
                                   "É só tocar em enviar."), cards=[card])
    card["data"]["rows"].append({"label": "Situação", "value": "pronta, não enviada"})
    return SkillResult(ok=False, speech=(f"Abri a conversa com {nome} com a mensagem pronta, mas não consegui enviar "
                                         "sozinho, senhor. É só tocar em enviar."), cards=[card])


@skill(
    name="whatsapp_sem_contato",
    title="mensagem para quem não tem número salvo",
    description="Responde quando o senhor pede mensagem de WhatsApp para alguém sem número salvo.",
    permission=Permission.READ,
    timeout=5,
    parse=parse_unknown,
    llm=False,
    params={"type": "object", "properties": {"para": {"type": "string"}}, "required": ["para"]},
)
def whatsapp_sem_contato(ctx: SkillContext, para: str) -> SkillResult:
    return SkillResult(ok=False, speech=(f"Não tenho o número de {para}, senhor. Diga, por exemplo: salva o contato "
                                         f"{para} 11 99999 8888. Depois é só pedir de novo."))


@skill(
    name="salvar_contato_whatsapp",
    title="salvar o contato",
    description="Salva o nome e o número de WhatsApp de um contato, só neste PC.",
    permission=Permission.ACTION,
    timeout=5,
    parse=parse_save,
    params={"type": "object", "properties": {"nome": {"type": "string"}, "numero": {"type": "string"}},
            "required": ["nome", "numero"]},
    examples=["salva o contato Ana 11 99999-8888", "o número da Ana é 11 99999-8888"],
)
def salvar_contato_whatsapp(ctx: SkillContext, nome: str, numero: str) -> SkillResult:
    digits = re.sub(r"\D", "", numero)
    if not 10 <= len(digits) <= 13:
        return SkillResult(ok=False, speech="Esse número não parece completo, senhor. Diga com o DDD, por exemplo 11 99999 8888.")
    try:
        saved = contatos.save_contact(nome, digits)
    except OSError:
        log.exception("WhatsApp: não consegui salvar o contato %s", nome)
        return SkillResult(ok=False, speech="Não consegui salvar o contato agora, senhor. Tente de novo em instantes.")
    fim = saved[-4:]
    return SkillResult(speech=f"Contato {nome.strip().title()} salvo, senhor. Número terminado em {fim}.")


@skill(
    name="listar_contatos_whatsapp",
    title="listar os contatos",
    description="Diz quais contatos de WhatsApp estão salvos no JARVIS.",
    permission=Permission.READ,
    timeout=5,
    triggers=[_LIST.pattern],
    examples=["quais contatos você tem?"],
)
def listar_contatos_whatsapp(ctx: SkillContext) -> SkillResult:
    nomes = sorted(contatos.all_contacts())
    if not nomes:
        return SkillResult(speech="Ainda não tenho contatos salvos, senhor. Diga: salva o contato Ana 11 99999 8888.")
    falados = ", ".join(nomes[:5]) + (f" e mais {len(nomes) - 5}" if len(nomes) > 5 else "")
    return SkillResult(speech=f"Tenho {len(nomes)} contato{'s' if len(nomes) > 1 else ''}, senhor: {falados}.",
                       cards=[{"type": "skill", "data": {"tag": "CONTATOS", "source": "WhatsApp",
                                                          "rows": [{"label": n, "value": "salvo"} for n in nomes]}}])
