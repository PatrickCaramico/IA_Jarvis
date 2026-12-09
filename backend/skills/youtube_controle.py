"""V9.6.2: controlar o vídeo do YouTube pela voz. Antes, o JARVIS abria o vídeo ("toca Coldplay Yellow no YouTube",
skills/youtube.py), mas depois era preciso ir ao mouse para pausar, pular ou pôr em tela cheia.

Frases: "pausa o vídeo", "continua o vídeo", "pula 30 segundos", "volta 10 segundos", "próximo vídeo",
"vídeo anterior", "tela cheia", "sai da tela cheia", "velocidade 1.5" / "mais rápido o vídeo", "tira o som do
vídeo" / "volta o som do vídeo", "liga a legenda".

Como faz (nesta ordem):
1. Vídeo aberto no navegador do JARVIS (porta de depuração, skills/navegador/cdp.py): mexe direto no <video> da página,
   sem tirar o foco de onde o senhor está (pausar, continuar, pular, velocidade, som, próximo).
2. Vídeo no navegador do senhor: traz a janela "… - YouTube" para a frente, aperta os atalhos do próprio YouTube
   (k, l, j, f, c, m, Shift+N/P, Shift+. e Shift+,) e devolve o foco para a janela de antes (menos na tela cheia).
3. Sem janela do YouTube achada: pausar, continuar, próximo e anterior ainda vão pelas teclas de mídia do Windows.
"""
from __future__ import annotations

import logging
import re
import time
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill

log = logging.getLogger("jarvis.youtube_controle")

ACOES = ["pausar", "continuar", "avancar", "voltar", "proximo", "anterior", "tela_cheia", "sair_tela_cheia",
         "velocidade", "mais_rapido", "mais_devagar", "mudo", "som", "legenda"]

# teclas virtuais do Windows
VK_SHIFT, VK_LEFT, VK_RIGHT, VK_ESC = 0x10, 0x25, 0x27, 0x1B
VK_PERIOD, VK_COMMA = 0xBE, 0xBC
MEDIA = {"pausar": 0xB3, "continuar": 0xB3, "proximo": 0xB0, "anterior": 0xB1}  # play/pause, next, prev

_NUM = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "dez": 10, "quinze": 15,
        "vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60, "noventa": 90, "meio": 0.5}
_NOT_VIDEO = re.compile(r"\b(?:musica|spotify|timer|alarme|lembrete|despertador|playlist|podcast)\b")


# ------------------------------------------------------------------ frase -> ação
def _amount(num: str, unit: str) -> Optional[int]:
    n = float(num) if re.fullmatch(r"\d+", num) else _NUM.get(num)
    if n is None:
        return None
    seconds = int(n * 60) if unit.startswith("min") else int(n)
    return seconds if 1 <= seconds <= 3600 else None


def parse_speed(text: str) -> Optional[float]:
    t = text.strip()
    if t in ("normal", "1x", "uma vez"):
        return 1.0
    m = re.fullmatch(r"(\d)(?:\s*(?:[.,]|ponto|virgula|e)\s*(\d{1,2}|meio))?\s*(?:x|vezes)?", t)
    if not m:
        n = _NUM.get(t.split(" ")[0])
        return float(n) if n and n <= 2 else None
    whole, frac = int(m.group(1)), m.group(2)
    value = whole + (0.5 if frac == "meio" else float(f"0.{frac}") if frac else 0.0)
    return value if 0.25 <= value <= 2.0 else None


_V = r"(?:\s+(?:o|do|no|esse|este|desse)?\s*(?:video|youtube))"  # "o vídeo", "do youtube"


def parse(norm: str, _original: str = "") -> Optional[dict]:
    t = re.sub(r"^(?:(?:ei|ok)\s+)?jarvis\s+", "", (norm or "").strip(" .!?"))
    if _NOT_VIDEO.search(t):
        return None
    rules: list[tuple[str, str]] = [
        (r"(?:pausa|pause|para|pare|congela|segura)" + _V, "pausar"),
        (r"(?:continua|continue|despausa|retoma|solta|da (?:o )?play(?: n[oa])?|volta a (?:tocar|passar))" + _V, "continuar"),
        (r"(?:proximo video|pula (?:esse|este|o) video|passa (?:esse|este|o|pro proximo) video)", "proximo"),
        (r"(?:video anterior|volta (?:pro|para o) video anterior)", "anterior"),
        (r"(?:sai|sair|tira) da tela cheia(?:\s+do video)?", "sair_tela_cheia"),
        (r"(?:(?:poe|coloca|deixa|bota|abre)\s+)?(?:(?:o|esse)\s+)?(?:video\s+|youtube\s+)?(?:em\s+)?tela cheia(?:\s+(?:no|o) (?:video|youtube))?", "tela_cheia"),
        (r"(?:tira o som|muta|silencia)" + _V, "mudo"),
        (r"(?:volta o som|desmuta|liga o som)" + _V, "som"),
        (r"(?:liga|ativa|desliga|desativa|tira|poe|coloca)\s+(?:a|as)\s+legendas?(?:\s+do video)?", "legenda"),
        (r"(?:mais rapido|acelera)" + _V, "mais_rapido"),
        (r"(?:mais devagar|mais lento|desacelera)" + _V, "mais_devagar"),
    ]
    for pattern, action in rules:
        if re.fullmatch(pattern, t):
            return {"acao": action}
    m = re.fullmatch(r"(?:(?:coloca|poe|deixa|bota)\s+(?:o video\s+)?(?:na|em)\s+)?velocidade(?:\s+do video)?\s+(?:em|para|pra|de)?\s*(.+?)"
                     r"(?:\s+no video)?", t)
    if m:
        # a frase normalizada perde o ponto ("1.5" vira "15"): o número vem da frase original quando houver
        dec = re.search(r"(\d)\s*[.,]\s*(\d{1,2})", _original or "")
        speed = parse_speed(f"{dec.group(1)}.{dec.group(2)}") if dec else parse_speed(m.group(1))
        return {"acao": "velocidade", "velocidade": speed} if speed else None
    m = re.fullmatch(r"(adianta|avanca|pula|passa|volta|retrocede|recua|voltar)\s+(?:o video\s+)?(\d+|\w+)\s+(segundos?|minutos?)"
                     r"(?:\s+(?:do|no|o) (?:video|youtube))?", t)
    if m:
        secs = _amount(m.group(2), m.group(3))
        if secs:
            return {"acao": "voltar" if m.group(1).startswith(("volta", "retro", "recua")) else "avancar", "segundos": secs}
    return None


# ------------------------------------------------------------------ 1) navegador do JARVIS (CDP)
_JS = {
    "pausar": "v.pause(); r = 'ok';",
    "continuar": "v.play(); r = 'ok';",
    "avancar": "v.currentTime = Math.min(v.duration || 1e9, v.currentTime + {s}); r = 'ok';",
    "voltar": "v.currentTime = Math.max(0, v.currentTime - {s}); r = 'ok';",
    "velocidade": "v.playbackRate = {x}; r = 'ok';",
    "mais_rapido": "v.playbackRate = Math.min(2, v.playbackRate + 0.25); r = String(v.playbackRate);",
    "mais_devagar": "v.playbackRate = Math.max(0.25, v.playbackRate - 0.25); r = String(v.playbackRate);",
    "mudo": "v.muted = true; r = 'ok';",
    "som": "v.muted = false; r = 'ok';",
    "proximo": "const b = document.querySelector('.ytp-next-button'); if (b) { b.click(); r = 'ok'; } else r = 'sem';",
}


def _cdp_tab() -> Optional[dict]:
    from skills.navegador import cdp

    if not cdp.available():
        return None
    for tab in cdp.web_tabs():
        if "youtube.com/watch" in (tab.get("url") or "") or "youtube.com/shorts" in (tab.get("url") or ""):
            return tab
    return None


def via_cdp(acao: str, segundos: int = 0, velocidade: float = 0.0) -> Optional[str]:
    """Faz no navegador do JARVIS. Devolve o resultado do JS ou None (sem aba do YouTube lá / ação sem JS)."""
    if acao not in _JS:
        return None
    tab = _cdp_tab()
    if not tab:
        return None
    from skills.navegador import cdp

    body = _JS[acao].format(s=int(segundos), x=float(velocidade or 1))
    js = f"(() => {{ const v = document.querySelector('video'); let r = 'sem_video'; if (v) {{ {body} }} return r; }})()"
    return cdp.evaluate(tab, js, timeout=5)


# ------------------------------------------------------------------ 2) navegador do senhor (atalhos do YouTube)
def _keys_for(acao: str, segundos: int = 0, velocidade: float = 0.0) -> list[tuple[int, ...]]:
    """Sequência de teclas (cada item: teclas apertadas juntas)."""
    letter = {"pausar": "K", "continuar": "K", "tela_cheia": "F", "legenda": "C", "mudo": "M", "som": "M"}
    if acao in letter:
        return [(ord(letter[acao]),)]
    if acao in ("avancar", "voltar"):
        tens, rest = divmod(max(1, segundos), 10)
        key = ord("L") if acao == "avancar" else ord("J")
        arrow = VK_RIGHT if acao == "avancar" else VK_LEFT
        return [(key,)] * min(tens, 360) + [(arrow,)] * (1 if rest >= 3 else 0)
    if acao == "proximo":
        return [(VK_SHIFT, ord("N"))]
    if acao == "anterior":
        return [(VK_SHIFT, ord("P"))]
    if acao == "sair_tela_cheia":
        return [(VK_ESC,)]
    if acao == "mais_rapido":
        return [(VK_SHIFT, VK_PERIOD)]
    if acao == "mais_devagar":
        return [(VK_SHIFT, VK_COMMA)]
    if acao == "velocidade":  # o YouTube não tem "ir para 1,5x": desce até 0,25 e sobe de 0,25 em 0,25
        steps = round((float(velocidade or 1) - 0.25) / 0.25)
        return [(VK_SHIFT, VK_COMMA)] * 8 + [(VK_SHIFT, VK_PERIOD)] * max(0, steps)
    return []


def _youtube_window(desktop):
    for w in desktop.windows():
        if re.search(r" - YouTube(?: Music)?(?: [-—] |$)", w.title or ""):
            return w
    return None


def _press(desktop, combo: tuple[int, ...]) -> None:
    for code in combo:
        desktop.u.keybd_event(code, 0, 0, 0)
    for code in reversed(combo):
        desktop.u.keybd_event(code, 0, 2, 0)  # KEYEVENTF_KEYUP


def via_keys(acao: str, segundos: int = 0, velocidade: float = 0.0) -> Optional[bool]:
    """Atalhos na janela do YouTube. True = feito; False = janela achada mas não veio para a frente; None = sem janela."""
    from skills.workspace import get_desktop

    desktop = get_desktop()
    if desktop is None:
        return None
    win = _youtube_window(desktop)
    if win is None:
        return None
    keys = _keys_for(acao, segundos, velocidade)
    if not keys:
        return None
    before = desktop.foreground()
    if win.minimized:
        desktop.u.ShowWindow(win.hwnd, 9)  # SW_RESTORE
    if before != win.hwnd and not desktop.focus_checked(win.hwnd):
        return False
    time.sleep(0.08)
    for combo in keys:
        _press(desktop, combo)
        time.sleep(0.03)
    if before and before != win.hwnd and acao != "tela_cheia":
        time.sleep(0.1)
        desktop.focus(before)  # devolve o teclado para onde o senhor estava
    return True


def via_media_key(acao: str) -> bool:
    from skills.workspace import get_desktop

    desktop = get_desktop()
    if desktop is None or acao not in MEDIA:
        return False
    _press(desktop, (MEDIA[acao],))
    return True


# ------------------------------------------------------------------ fala
def _speech(acao: str, segundos: int, velocidade: float, extra: str = "") -> str:
    def dur(s: int) -> str:
        if s % 60 == 0:
            return "1 minuto" if s == 60 else f"{s // 60} minutos"
        return f"{s} segundos"

    if acao == "velocidade":
        return f"Velocidade {str(velocidade).replace('.', ',').removesuffix(',0')} vezes, senhor."
    if acao in ("mais_rapido", "mais_devagar") and extra and extra not in ("ok", "sem_video"):
        return f"Velocidade {extra.replace('.', ',')} vezes, senhor."
    return {
        "pausar": "Vídeo pausado, senhor.", "continuar": "Continuando, senhor.",
        "avancar": f"Adiantei {dur(segundos)}, senhor.", "voltar": f"Voltei {dur(segundos)}, senhor.",
        "proximo": "Próximo vídeo, senhor.", "anterior": "Vídeo anterior, senhor.", "tela_cheia": "Tela cheia, senhor.",
        "sair_tela_cheia": "Saí da tela cheia, senhor.", "mais_rapido": "Mais rápido, senhor.",
        "mais_devagar": "Mais devagar, senhor.", "mudo": "Som do vídeo desligado, senhor.",
        "som": "Som do vídeo de volta, senhor.", "legenda": "Legenda alternada, senhor.",
    }.get(acao, "Feito, senhor.")


@skill(
    name="controlar_video",
    title="controlar o vídeo",
    description=("Controla o vídeo do YouTube aberto no PC: pausar, continuar, avançar/voltar N segundos, próximo, "
                 "anterior, tela cheia, sair da tela cheia, velocidade (0.25 a 2), mais rápido/devagar, mudo/som e legenda."),
    permission=Permission.ACTION,
    timeout=10,
    parse=parse,
    params={"type": "object",
            "properties": {"acao": {"type": "string", "enum": ACOES},
                           "segundos": {"type": "integer", "minimum": 1, "maximum": 3600},
                           "velocidade": {"type": "number", "minimum": 0.25, "maximum": 2}},
            "required": ["acao"]},
    examples=["pausa o vídeo", "pula 30 segundos", "tela cheia", "velocidade 1.5", "próximo vídeo"],
)
def controlar_video(ctx: SkillContext, acao: str, segundos: int = 10, velocidade: float = 1.0) -> SkillResult:
    if acao in ("avancar", "voltar") and not segundos:
        segundos = 10
    done: Optional[bool] = None
    try:
        res = via_cdp(acao, segundos, velocidade)
        if res and res not in ("sem_video", "sem"):
            return SkillResult(speech=_speech(acao, segundos, velocidade, res), data={"via": "jarvis"})
        done = via_keys(acao, segundos, velocidade)
        if done:
            return SkillResult(speech=_speech(acao, segundos, velocidade), data={"via": "teclas"})
        if acao in MEDIA and via_media_key(acao):
            return SkillResult(speech=_speech(acao, segundos, velocidade), data={"via": "midia"})
    except Exception:  # noqa: BLE001
        log.exception("Falha ao controlar o vídeo (%s)", acao)
        return SkillResult(ok=False, speech="Não consegui mexer no vídeo agora, senhor. Tente de novo em instantes.")
    if done is False:
        return SkillResult(ok=False, speech="O Windows não deixou trazer o vídeo para a frente, senhor. Clique nele uma vez e peça de novo.")
    return SkillResult(ok=False, speech="Não achei um vídeo do YouTube aberto no PC, senhor.")
