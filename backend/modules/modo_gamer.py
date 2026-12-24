"""Modo Gamer (V9.6.3): o senhor joga e o JARVIS some.

Só liga e desliga a pedido (a partida que o PC vê sozinho, modules/partida.py, continua como estava). Ligado:
- nenhum aviso automático fala nem aparece na ilha, no HUD ou em janela do JARVIS (core/runtime segura os eventos);
- o que está em "avisar" ou tem a regra "sempre me interrompe" sai só pela notificação do Windows, com o nome da
  categoria e mais nada: o texto pode ser pessoal e o jogo pode estar sendo transmitido;
- o resto espera na central de atenção (contexto "gamer") e sai num resumo só, quando o senhor sai do modo;
- os pedidos do senhor funcionam sem voz. Com "em voz alta" no pedido, aquela resposta fala.

Estado e escolhas ficam em prefs["modo_gamer"]. O preset de janelas está em skills/modo_gamer/preset.py.
"""
from __future__ import annotations

import logging
import os
import re
import subprocess
import time
from typing import Any, Optional
from urllib.parse import urlsplit

log = logging.getLogger("jarvis.modo_gamer")

MAX_S = 12 * 3600  # esqueceu ligado: no dia seguinte o JARVIS volta a falar sozinho
MAX_GUIAS, MAX_APPS = 6, 5
RESPOSTAS = ("silencio", "minima")
SPOTIFY = ("aberto", "tocando", "nao")
DEFAULT: dict[str, Any] = {
    "ativo": False, "desde": 0,
    "avisar": ["timer", "lembrete", "remedio", "compromisso", "vigia"],
    "resposta": "silencio",  # minima = um toque curto quando o pedido termina
    "guias": ["https://www.youtube.com", "https://www.netflix.com"],
    "apps": [], "monitor": 0,  # 0 = o primeiro que não é o principal
    "spotify": "aberto",
}


def normalize(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    return {k: raw.get(k, list(v) if isinstance(v, list) else v) for k, v in DEFAULT.items()}


def estado() -> dict[str, Any]:
    from modules import prefs

    return normalize(prefs._load().get("modo_gamer"))  # noqa: SLF001 - get_all monta temas e times a cada evento


def ligado() -> bool:
    e = estado()
    return bool(e["ativo"]) and time.time() - float(e["desde"] or 0) < MAX_S


def definir(ativo: bool) -> dict[str, Any]:
    from modules import prefs

    novo = {**estado(), "ativo": ativo, "desde": time.time() if ativo else 0}
    prefs.update({"modo_gamer": novo})
    return novo


def _url_limpa(url: Any) -> Optional[str]:
    url = str(url or "").strip()
    if url and "://" not in url:
        url = f"https://{url}"
    try:
        p = urlsplit(url)
        ok = p.scheme in {"http", "https"} and "." in (p.hostname or "") and not p.username and not re.search(r"[\s\"'<>]", url)
    except ValueError:
        ok = False
    return url if ok and len(url) <= 300 else None


def validate(value: Any) -> tuple[Optional[str], Optional[dict]]:
    """O que vem da tela. Ligar e desligar é pelo pedido (que também abre as janelas e dá o resumo), não por aqui."""
    from modules import atencao

    if not isinstance(value, dict):
        return "modo_gamer deve ser um objeto.", None
    atual = estado()
    e = {**atual, **{k: v for k, v in value.items() if k in DEFAULT}, "ativo": atual["ativo"], "desde": atual["desde"]}
    for chave, limite in (("guias", MAX_GUIAS), ("apps", MAX_APPS), ("avisar", len(atencao.CATEGORIAS))):
        if not isinstance(e[chave], list) or len(e[chave]) > limite:
            return f"modo_gamer.{chave} deve ser uma lista de até {limite}.", None
    guias = [_url_limpa(u) for u in e["guias"] if str(u or "").strip()]
    if None in guias:
        return "Um dos sites não é um endereço válido. Exemplo: youtube.com", None
    apps = [" ".join(str(a or "").split())[:50] for a in e["apps"]]
    if any(re.search(r"[\\/:*?\"<>|;&`$%]", a) for a in apps):
        return "Escreva só o nome do aplicativo, como aparece no menu Iniciar.", None
    if any(c not in atencao.CATEGORIAS for c in e["avisar"]):
        return "modo_gamer.avisar tem uma categoria que não existe.", None
    if e["resposta"] not in RESPOSTAS or e["spotify"] not in SPOTIFY:
        return "modo_gamer: opção desconhecida.", None
    if isinstance(e["monitor"], bool) or not isinstance(e["monitor"], int) or not 0 <= e["monitor"] <= 8:
        return "modo_gamer.monitor deve ser de 0 a 8.", None
    e.update(guias=list(dict.fromkeys(guias)), apps=list(dict.fromkeys(a for a in apps if a)),
             avisar=list(dict.fromkeys(e["avisar"])))
    return None, e


# ------------------------------------------------------------------ voz
_falado: dict[str, Any] = {"turno": None, "ate": 0.0}
FALADO_S = 90
_EM_VOZ = re.compile(r"[\s,]*\b(?:em\s+voz\s+alta|por\s+voz|falando|e\s+(?:me\s+)?(?:fala|responde)\s+em\s+voz\s+alta)[\s.!?]*$", re.I)


def pedir_voz(turno: Any) -> None:
    """A resposta deste pedido (e só ela) pode ser falada."""
    _falado.update(turno=turno, ate=time.time() + FALADO_S)


def separar_voz(frase: str) -> tuple[str, bool]:
    """"que horas são em voz alta" -> ("que horas são", True)."""
    limpa = _EM_VOZ.sub("", frase).strip()
    return (limpa, True) if limpa and limpa != frase.strip() else (frase, False)


def cala_resposta(turno: Any, aparelho: bool = False) -> bool:
    """A resposta deste turno fica sem voz? O pedido feito pelo celular fala no celular, longe do jogo."""
    if aparelho or not ligado():
        return False
    return not (_falado["turno"] == turno and time.time() < _falado["ate"])


def toque() -> None:
    """A confirmação mínima: um toque curto (bloqueante)."""
    if os.name != "nt" or estado()["resposta"] != "minima":
        return
    try:
        import winsound

        winsound.Beep(1320, 60)
    except (RuntimeError, OSError):
        log.warning("Modo Gamer: o toque não saiu", exc_info=True)


# ------------------------------------------------------------------ o que as telas do PC não recebem
SEGURA = {"alert", "speak_everywhere", "fan_shout", "fan_goal", "fan_moment", "notifications", "reminder_due", "update_soon"}


def segura_evento(evento: Any) -> bool:
    return isinstance(evento, dict) and evento.get("type") in SEGURA and ligado()


def sem_aviso_junto(evento: Any) -> Any:
    """O Modo Torcedor liga sozinho e manda um "notice" junto da preferência: a tela recebe só a preferência."""
    if isinstance(evento, dict) and evento.get("type") == "prefs_updated" and evento.get("notice") and ligado():
        return {k: v for k, v in evento.items() if k != "notice"}
    return evento


# ------------------------------------------------------------------ notificação do Windows
APP_ID = "JARVIS.Assistente"
TOAST_S = 12
_ESCONDE = {2, 3, 4, 6}  # tela cheia, jogo, apresentação e "não perturbe": o Windows guarda sem mostrar
_TOAST = r"""
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml('<toast><visual><binding template="ToastGeneric"><text/><text/></binding></visual><audio silent="true"/></toast>')
$t = $x.GetElementsByTagName('text')
$null = $t.Item(0).AppendChild($x.CreateTextNode($env:JARVIS_TOAST_TITULO))
$null = $t.Item(1).AppendChild($x.CreateTextNode($env:JARVIS_TOAST_CORPO))
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:JARVIS_TOAST_APP).Show([Windows.UI.Notifications.ToastNotification]::new($x))
"""


def _registrar_app() -> None:
    """O Windows só aceita notificação de um aplicativo que conhece."""
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{APP_ID}") as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "JARVIS")


def _toast(titulo: str, corpo: str) -> None:
    """Envia a notificação (bloqueante, até TOAST_S). Levanta erro se o Windows recusar."""
    if os.name != "nt":
        raise OSError("só existe notificação do Windows no Windows")
    _registrar_app()
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _TOAST],  # noqa: S603, S607 - script fixo
                       env={**os.environ, "JARVIS_TOAST_APP": APP_ID, "JARVIS_TOAST_TITULO": titulo, "JARVIS_TOAST_CORPO": corpo},
                       capture_output=True, timeout=TOAST_S, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode or r.stderr.strip():
        raise OSError(r.stderr.decode("utf-8", "replace")[:300] or f"código {r.returncode}")


DETALHES = "Os detalhes estão na central."
COMO_OUVIR = "Para ouvir a pergunta, diga: Jarvis, sim, em voz alta."


def notificar(rotulo: str, dica: str = DETALHES) -> bool:
    """Só o nome da categoria. False = não saiu ou o Windows deve ter escondido (o aviso então entra no resumo falado)."""
    from modules import palavra_jarvis

    try:
        _toast("JARVIS", f"{rotulo[:1].upper()}{rotulo[1:]}, às {time.strftime('%H:%M')}. {dica}")
    except (OSError, subprocess.SubprocessError):
        log.exception("Modo Gamer: a notificação do Windows não saiu")
        return False
    return palavra_jarvis._notification_state() not in _ESCONDE  # noqa: SLF001


def central_na_frente() -> bool:
    """A central é a janela da frente? (o título dela é "J.A.R.V.I.S."; uma aba qualquer com "Jarvis" no nome não conta)"""
    try:
        from skills import foco

        exe, titulo = foco.janela_frente()
    except Exception:  # noqa: BLE001 - na dúvida, o senhor não leu
        log.exception("Modo Gamer: não consegui ver a janela da frente")
        return False
    return "jarvis" in exe or titulo.lower().startswith("j.a.r.v.i.s")


def no_pc() -> bool:
    """O senhor está jogando ou mexeu no PC há pouco? Senão, o despertador toca de verdade."""
    from modules import partida
    from skills.modo_gamer import preset
    from skills.tempo_de_tela import idle_seconds

    try:  # jogo_na_frente: no controle, o Windows não vê ninguém mexendo no teclado nem no mouse
        return partida.jogando() or idle_seconds() < 600 or preset.jogo_na_frente()
    except Exception:  # noqa: BLE001 - na dúvida, o alarme toca
        log.exception("Modo Gamer: não consegui ver se o senhor está no PC")
        return False


# ------------------------------------------------------------------ o que não deu certo no preset (sai uma vez, no resumo)
_falhas: list[str] = []


def anotar_falha(texto: str) -> None:
    if texto not in _falhas:
        _falhas.append(texto)


def pegar_falhas() -> list[str]:
    out = list(_falhas)
    _falhas.clear()
    return out
