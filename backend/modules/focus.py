"""Modo Foco / Pomodoro do JARVIS: timer de concentração, pausas e som ambiente opcional.

V9.6.3 (guardião da atenção): a sessão guarda a tarefa ("foco em relatório"), segura os avisos não urgentes enquanto
dura a concentração (a fila é a de modules/atencao.py) e, no fim, fala um resumo com o tempo, as distrações
(contadas pelo serviço de skills/foco.py) e os avisos guardados, que voltam para a tela.
"""
import asyncio
import logging
import re
import time
import uuid
from typing import Awaitable, Callable, Optional

from modules import atencao

log = logging.getLogger("jarvis.focus")

_announcer: Optional[Callable[[str], Awaitable[None]]] = None
_ws_broadcaster: Optional[Callable[[dict], Awaitable[None]]] = None
_current_channel = None


def set_focus_announcer(fn: Callable[[str], Awaitable[None]]) -> None:
    global _announcer
    _announcer = fn


def set_ws_broadcaster(fn: Callable[[dict], Awaitable[None]]) -> None:
    global _ws_broadcaster
    _ws_broadcaster = fn


class FocusSession:
    def __init__(self) -> None:
        self.active: bool = False
        self.phase: str = "idle"  # "work" | "break" | "idle"
        self.focus_duration: int = 25 * 60
        self.break_duration: int = 5 * 60
        self.end_time: float = 0
        self.task: Optional[asyncio.Task] = None
        self.sound_playing: bool = False
        self.tarefa: str = ""
        self.distracoes: int = 0
        self.perfil: str = ""  # V9.6.3: de quem é a tarefa (não aparece na central de outra pessoa)
        self.sid: str = ""  # V9.6.3: qual sessão é esta (o desfazer de uma rotina só para a que ela começou)

    def status(self) -> dict:
        remaining = max(0, int(self.end_time - time.monotonic())) if self.active else 0
        return {
            "active": self.active,
            "phase": self.phase,
            "remaining_seconds": remaining,
            "focus_duration": self.focus_duration,
            "break_duration": self.break_duration,
            "sound_playing": self.sound_playing,
            "tarefa": self.tarefa,
            "perfil": self.perfil,
            "distracoes": self.distracoes,
            "guardados": sum(r["ctx"] == "foco" for r in atencao.retidos()),
        }


session = FocusSession()


def holding() -> bool:
    """V9.6.3: True durante a concentração (os avisos não urgentes esperam o fim)."""
    return session.active and session.phase == "work"


def _pegar_guardados() -> list[dict]:
    """V9.6.3: os avisos segurados, se já dá para contar. Com a central bloqueada, gravando ou em silêncio pedido, eles
    continuam na fila, e a central de atenção entrega quando o senhor ficar livre. Chame com a fase de foco encerrada.
    Só os que o foco segurou: os da regra "só no resumo" esperam as 19h. Quem chama conclui a entrega."""
    from modules import access

    if access.is_restricted() or atencao.contexto() in {"gamer", "estudio", "silencio", "fora", "foco", "partida"}:
        return []
    return atencao.reservar({"foco"})


async def _liberar(itens: list[dict]) -> bool:
    """Mostra num cartão só os avisos guardados (antes ia um por um e só o último ficava na tela). Só saem da fila se
    alguma tela recebeu; senão, a central de atenção tenta de novo."""
    mostrou = False
    if _ws_broadcaster and itens:
        try:
            mostrou = await _ws_broadcaster({"type": "response", "text": atencao.frase(itens), "local": True,
                                             "cards": [atencao.cartao(itens, "durante o foco")]}) != 0
        except Exception:  # noqa: BLE001
            log.exception("Foco: não consegui devolver os avisos guardados à tela")
    await asyncio.to_thread(atencao.concluir, itens, mostrou)
    return mostrou


def resumo_fim(minutos: int, itens: Optional[list[dict]] = None) -> str:
    alvo = f" em {session.tarefa}" if session.tarefa else ""
    d = session.distracoes
    dist = "sem distrações" if d == 0 else ("1 distração" if d == 1 else f"{d} distrações")
    fala = f"Sessão de foco{alvo} concluída, senhor: {minutos} minutos, {dist}."
    return f"{fala} {atencao.frase(itens or [])}".strip()


def _play_ambient_sound(start: bool = True) -> None:
    """O áudio ambiente agora é sintetizado no frontend com Web Audio API."""
    global _current_channel
    try:
        import pygame
        if pygame.mixer.get_init():
            pygame.mixer.stop()
    except Exception:
        pass
    session.sound_playing = False


async def _run_session() -> None:
    try:
        # 1. Fase de foco
        session.phase = "work"
        session.end_time = time.monotonic() + session.focus_duration
        if _ws_broadcaster:
            await _ws_broadcaster({"type": "focus_status", **session.status()})

        # O áudio ambiente (ruído branco/marrom/binaural) agora é gerenciado pelo frontend com controle de volume e silêncio
        # _play_ambient_sound(True)

        await asyncio.sleep(session.focus_duration)

        # 2. Aviso de pausa (V9.6.3: com o resumo e os avisos guardados)
        _play_ambient_sound(False)
        session.phase = "break"
        itens = await asyncio.to_thread(_pegar_guardados)
        resumo = resumo_fim(session.focus_duration // 60, itens)
        if itens and not await _liberar(itens):
            resumo = resumo_fim(session.focus_duration // 60)  # não diz que guardou o que ainda vai entregar
        session.end_time = time.monotonic() + session.break_duration
        if _ws_broadcaster:
            await _ws_broadcaster({"type": "focus_status", **session.status()})

        if _announcer:
            await _announcer(f"{resumo} Hora de uma pausa de {session.break_duration // 60} minutos.")

        await asyncio.sleep(session.break_duration)

        # 3. Conclusão
        session.active = False
        session.phase = "idle"
        _play_ambient_sound(False)
        if _ws_broadcaster:
            await _ws_broadcaster({"type": "focus_status", **session.status()})

        if _announcer:
            await _announcer("Intervalo concluído. Pronto para voltar ao foco quando quiser!")

    except asyncio.CancelledError:
        _play_ambient_sound(False)
        session.active = False
        session.phase = "idle"
        if _ws_broadcaster:
            await _ws_broadcaster({"type": "focus_status", **session.status()})
        raise


def start_focus(minutes: int = 25, break_minutes: int = 5, tarefa: str = "") -> str:
    if session.active or session.sound_playing:
        stop_focus()
    from modules import profiles

    session.tarefa = (tarefa or "").strip()[:60]
    session.perfil = profiles.active_id()
    session.distracoes = 0
    session.sid = uuid.uuid4().hex[:10]
    session.active = True
    session.focus_duration = minutes * 60
    session.break_duration = break_minutes * 60
    session.task = asyncio.create_task(_run_session())
    if session.tarefa:
        return (f"Foco em {session.tarefa} por {minutes} minutos, senhor. Guardo os avisos que não forem urgentes "
                "até o fim.")
    return f"Modo foco ativado por {minutes} minutos. Bom trabalho, senhor."


def stop_focus() -> str:
    was_running = session.active or session.sound_playing
    if session.task and not session.task.done():
        session.task.cancel()
    _play_ambient_sound(False)
    session.active = False
    session.phase = "idle"
    if not was_running:
        return "O som do modo foco já está desligado."
    itens = _pegar_guardados()  # V9.6.3: ao parar antes, os avisos guardados não se perdem
    fala = atencao.frase(itens)
    if itens:
        try:
            asyncio.get_running_loop()
            asyncio.create_task(_liberar(itens))
        except RuntimeError:
            atencao.concluir(itens)
            log.info("Foco: sem laço para mostrar os avisos; eles saem na fala")
    return f"Modo Foco cancelado e som desligado. {fala}".strip()


async def handle_voice(message: str, norm: str, words: int, name: str) -> Optional[str]:
    # 1. Parar / Desligar foco ou som
    stop_words = (
        "parar", "para", "pare", "cancela", "cancelar", "desativar", "desativa",
        "desligar", "desliga", "desligue", "encerrar", "encerra", "silenciar", "silencia"
    )
    target_words = ("foco", "pomodoro", "som do foco", "musica do foco", "barulho do foco", "barulho", "som de fundo")

    if any(sw in norm for sw in stop_words) and any(tw in norm for tw in target_words):
        return stop_focus()

    # 2. Iniciar foco / pomodoro
    start_match = re.search(
        r"\b(?:iniciar|inicia|comecar|comeca|ativar|ativa|liga|ligar|modo)\s+(?:modo\s+)?(?:foco|pomodoro)\b",
        norm
    )
    if start_match:
        match_min = re.search(r"\b(\d+)\s+minutos?\b", norm)
        mins = int(match_min.group(1)) if match_min else 25
        return start_focus(minutes=mins)

    # 3. Status do foco
    if any(q in norm for q in ("tempo de foco", "quanto tempo de foco", "status do foco", "status do pomodoro")):
        st = session.status()
        if not st["active"]:
            return "O modo foco não está ativo no momento."
        rem_min = st["remaining_seconds"] // 60
        fase_nome = "concentração" if st["phase"] == "work" else "pausa"
        return f"Você está na fase de {fase_nome}. Faltam aproximadamente {rem_min} minutos."

    return None
