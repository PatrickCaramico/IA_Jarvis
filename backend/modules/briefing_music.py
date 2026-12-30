"""V8.15.1: pausar o Spotify durante o briefing (e continuar depois).

Antes, pedir o briefing com música tocando fazia o JARVIS falar por cima dela. Agora, quando o briefing começa e o
Spotify está tocando, a música pausa; no fim (ou se o briefing for cancelado) ela continua de onde parou. Não retoma
se você mesmo trocou de música ou deu play em outra coisa no meio. Vale para todos os briefings (bom dia, boa tarde,
boa noite e por assunto); nunca no modo silencioso (lá o briefing não é falado). Desliga no painel VOZ
("Pausar a música durante o briefing") — preferência briefing_pause_music.
"""
from __future__ import annotations

import logging
from typing import Optional

from modules import prefs, spotify

log = logging.getLogger("jarvis.briefing_music")


def enabled() -> bool:
    data = prefs.get_all()
    return bool(data.get("briefing_pause_music", True)) and not data.get("silent_mode") and spotify.connected()


def pause_if_playing() -> Optional[dict]:
    """Pausa a música se estiver tocando. Devolve o que pausou ({"title": ...}) ou None."""
    if not enabled():
        return None
    try:
        now = spotify.now_playing()
        if now.get("state") != "playing":
            return None
        volta = _foto()
        spotify.pause()
        log.info("Briefing: a música que tocava foi pausada%s.", "" if volta else " (sem saber o ponto exato dela)")
        return {"title": now.get("title", ""), "volta": volta}
    except Exception:  # noqa: BLE001 - a música nunca atrapalha o briefing
        log.exception("Briefing: não consegui pausar a música")
        return None


def _foto() -> Optional[dict]:
    """V9.6.8: faixa, ponto, playlist, aparelho e volume da música do senhor: é o que deixa a de abertura tocar no lugar dela e
    devolvê-la no fim. Sem isto, a de abertura não entra: melhor sem ela do que perder a dele."""
    try:
        return spotify.playback_snapshot(com_aparelho=True)
    except Exception:  # noqa: BLE001
        log.exception("Briefing: não consegui guardar o ponto da música")
        return None


def devolver(paused: dict, plan) -> bool:
    """V9.6.8: o briefing acabou ou parou: sai a música de abertura e volta a do senhor, do ponto em que estava. Se ele mexeu no Spotify
    no meio (pausou ou escolheu outra), fica como ele deixou."""
    from modules import morning_music

    try:
        now = spotify.now_playing()
        if not morning_music._e_dela(plan, now):  # noqa: SLF001
            log.info("Briefing: outra música foi escolhida no meio; fica ela.")
            return False
        if now.get("state") != "playing" and not (plan.fim and morning_music.time.monotonic() >= plan.fim - morning_music.AUTOPLAY_FOLGA_S):
            log.info("Briefing: a música de abertura foi pausada no meio; fica em silêncio.")
            return False
        volta = paused["volta"]
        spotify.pause()  # antes do volume: senão a de abertura sairia alta por um instante
        mesmo = volta.get("device_id") in ("", None, plan.device_id)
        volume = volta.get("volume") if mesmo else morning_music.target_volume()
        if isinstance(volume, (int, float)):
            try:
                spotify.set_volume(int(volume), plan.device_id)
            except Exception:  # noqa: BLE001 - a música volta mesmo assim
                log.info("Briefing: não consegui devolver o volume do Spotify.")
        spotify.resume_snapshot(volta)
        log.info("Briefing: a música que tocava voltou do ponto em que estava.")
        return True
    except Exception:  # noqa: BLE001
        log.exception("Briefing: não consegui devolver a música que tocava")
        return False


def resume(paused: Optional[dict]) -> bool:
    """Continua a música que o briefing pausou (se você não mexeu nela no meio). Devolve se retomou."""
    if not paused:
        return False
    try:
        now = spotify.now_playing()
        if now.get("state") == "playing":
            return False  # você já deu play em alguma coisa
        if paused.get("title") and now.get("title") and now["title"] != paused["title"]:
            return False  # trocou de música no meio: respeita
        spotify.play()
        log.info("Briefing: música retomada.")
        return True
    except Exception:  # noqa: BLE001
        log.exception("Briefing: não consegui retomar a música")
        return False
