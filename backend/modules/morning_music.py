"""V8.14.1: a música de entrada (Back in Black) na INICIALIZAÇÃO DO DIA — o briefing de "bom dia".

Antes ela só tocava nas entradas seguintes (junto da saudação curta): a 1ª entrada do dia roda o briefing e esse
caminho não chamava a música. Agora, no briefing da manhã:
  - começa a música BAIXINHO (trilha de fundo, BACKGROUND_VOLUME) para não abafar a voz do JARVIS;
  - no fim do briefing o volume sobe aos poucos até NORMAL_VOLUME;
  - se o aparelho não deixa mudar o volume, a música espera o briefing acabar (nunca por cima da fala);
  - nunca no modo silencioso;
  - V9.6.8: se você já ouvia outra música, ela é pausada, esta toca durante o briefing e a sua volta do mesmo ponto
    (briefing_music.devolver). Com "Pausar a música durante o briefing" desligado, a sua segue e esta não entra.
Desliga no painel VOZ ("Tocar na inicialização do dia") — preferência intro_song_morning.
"""
from __future__ import annotations

import logging
import time
from datetime import date
from typing import Callable, Optional

from modules import prefs, spotify

log = logging.getLogger("jarvis.morning_music")

BACKGROUND_VOLUME = 25
# V9.5.4: logo depois de ligar o PC, o Spotify leva mais que os 12 s de sempre para aparecer depois de aberto.
# Na música da manhã o JARVIS espera mais: o briefing só começa a falar depois que ela entra (o senhor pediu).
DEVICE_WAIT_S = 25
LATE_WAIT_S = 6  # no fim do briefing, só se o Spotify já está quase pronto
NORMAL_VOLUME = 60  # padrão; V8.15.1: no fim sobe até o volume que você escolheu no painel VOZ (music_volume)


END_VOLUME = 80  # V9.4: no fim do briefing do dia, a música sobe ainda mais (preferência briefing_end_volume)


def _int(value, default: int) -> int:
    try:
        return int(value if value not in (None, "") else default)
    except (TypeError, ValueError):
        return default


def target_volume() -> int:
    """O volume da música depois do briefing.

    V8.15.1: subia até o volume do painel VOZ (music_volume, 60). V9.4: o senhor pediu para subir ainda mais ao fim
    do briefing do dia: vai até o maior entre o music_volume e o briefing_end_volume (80 por padrão)."""
    data = prefs.get_all()
    v = max(_int(data.get("music_volume"), NORMAL_VOLUME), _int(data.get("briefing_end_volume"), END_VOLUME))
    return max(BACKGROUND_VOLUME, min(100, v))
DEFAULT_SONG = "Back in Black AC/DC"


class Plan:
    """O que ficou combinado no começo do briefing (para o fim saber o que fazer)."""

    def __init__(self, song: str, device_id: str = "", uri: str = "", playing: bool = False, deferred: bool = False, title: str = ""):
        self.song, self.device_id, self.uri, self.playing, self.deferred, self.title = song, device_id, uri, playing, deferred, title
        self.fim = 0.0  # V9.6.8: quando ela acaba (relógio monotônico): o que o Spotify emenda depois também é dela


AUTOPLAY_FOLGA_S = 6.0
CONFERE_S = (0.7, 1.0, 1.3)  # depois do play: quanto espera entre uma olhada e outra
_espera = time.sleep  # trocado nos testes
# por que não tocou, sem ser falha do Spotify: não há o que avisar
SEM_AVISO = {"tocou", "adiada", "outra_musica", "desistiu", "desligada"}


class Registro:
    """V9.6.8: até onde a música do briefing chegou. Em 30/12 ela não tocou e o log não dizia o motivo. Vão as etapas, o erro e o tempo;
    nunca o nome de uma música ou de um aparelho."""

    def __init__(self) -> None:
        self.t0, self.etapas, self.motivo = time.monotonic(), [], ""

    def passo(self, nome: str) -> None:
        self.etapas.append(f"{nome} {time.monotonic() - self.t0:.1f}s")

    def fim(self, motivo: str) -> None:
        self.motivo = motivo
        log.info("Música do briefing: %s em %.1f s (%s).", motivo, time.monotonic() - self.t0, ", ".join(self.etapas) or "nenhuma etapa")


ultimo = Registro()  # o da última tentativa


def _novo() -> Registro:
    global ultimo
    ultimo = Registro()
    return ultimo


def _erro(exc: Exception) -> str:
    codigo = getattr(getattr(exc, "response", None), "status_code", None)
    return f"erro {getattr(exc, 'code', None) or codigo or type(exc).__name__}"


def _entrou(titulo: str, minha: str = "") -> Optional[bool]:
    """O Spotify aceitou o play: está tocando mesmo? None = o senhor pôs outra. `minha`: a que estava antes (a resposta pode vir atrasada)."""
    for s in CONFERE_S:
        _espera(s)
        now = spotify.now_playing()
        nome = (now.get("title") or "").lower()
        if now.get("state") != "playing":
            continue
        if not titulo or nome == titulo.lower():
            return True
        if nome != minha.lower():
            return None
    return False


def _por_para_tocar(uri: str, titulo: str, device_id: str, reg: Registro, minha: str = "") -> str:
    """Dá o play e confere; se o Spotify aceitou e ficou parado, tenta mais uma vez. "" = está tocando, senão o motivo."""
    for vez in ("play", "play de novo"):
        spotify._play({"uris": [uri]}, device_id=device_id)
        reg.passo(vez)
        try:
            certo = _entrou(titulo, minha)
        except Exception as exc:  # noqa: BLE001 - o play foi aceito: sem conseguir conferir, vale o aceite
            log.info("Música do briefing: não consegui conferir (%s).", _erro(exc))
            return ""
        if certo:
            reg.passo("tocando")
            return ""
        if certo is None:
            return "outra_musica"
    return "parada (o Spotify aceitou o play e não tocou)"


def _e_dela(plan: Plan, now: dict) -> bool:
    """V9.6.8: o que toca agora é a música do briefing, ou a que o Spotify emendou sozinho quando ela acabou? Sem saber o nome dela, não:
    pausar a música que o senhor escolheu é pior que deixar esta tocando."""
    if not plan.title:
        return False
    if (now.get("title") or "").lower() == plan.title.lower():
        return True
    if not plan.fim or "progress_ms" not in now:
        return False
    comecou = time.monotonic() - now["progress_ms"] / 1000
    return abs(comecou - plan.fim) <= AUTOPLAY_FOLGA_S


def skip_reason() -> Optional[str]:
    """V9.5.7: por que a música do briefing não vai tocar (para ele dizer em vez de ficar calado), ou None."""
    data = prefs.get_all()
    if not data.get("intro_song_morning", True):
        return "off"
    if data.get("silent_mode"):
        return "silent"
    if not spotify.connected():
        # só avisa quem configurou o Spotify no JARVIS (quem nunca usou não ouve aviso a cada briefing)
        return "not_connected" if spotify.configured() else "not_configured"
    return None


def evening_volume() -> int:
    """V9.5.7: no "boa noite", a música termina no volume do painel VOZ (sem subir até 80 de noite)."""
    return max(BACKGROUND_VOLUME, min(100, _int(prefs.get_all().get("music_volume"), NORMAL_VOLUME)))


def wanted(today: Optional[date] = None) -> Optional[str]:
    """A música a tocar nesta manhã, ou None (desligado, silencioso, sem Spotify ou já tocou hoje)."""
    data = prefs.get_all()
    today = today or date.today()
    # V9.5.5: o motivo vai para o log (antes, sem música, não dava para saber por quê)
    if not data.get("intro_song_morning", True):
        log.info("Música da manhã: desligada no painel VOZ.")
        return None
    if data.get("silent_mode"):
        log.info("Música da manhã: modo silencioso ligado.")
        return None
    if not spotify.connected():
        log.info("Música da manhã: o Spotify não está conectado (Fontes de Dados > Spotify).")
        return None
    # V9.5.7: sem o "uma vez por dia": todo briefing que o senhor iniciar (bom dia, boa tarde, boa noite) toca a música.
    # Antes, depois da primeira vez no dia, os próximos "bom dia" ficavam sem música e sem aviso.
    return (data.get("intro_song") or DEFAULT_SONG).strip() or None


def start(today: Optional[date] = None, desistiu: Callable[[], bool] = lambda: False, minha: str = "") -> Optional[Plan]:
    """Começo do briefing da manhã (roda numa thread). Devolve o plano, ou None se não for tocar.

    V9.6.8: `desistiu` é conferido antes do play: abrir o Spotify leva até 25 s, e o briefing pode ter parado nesse meio tempo.
    `minha`: o nome da música do senhor que o briefing acabou de pausar (o Spotify ainda pode dizer que ela toca)."""
    reg = _novo()
    song = wanted(today)
    if not song:
        reg.motivo = "desligada"
        return None
    try:
        now = spotify.now_playing()
        if now.get("state") == "playing" and (not minha or (now.get("title") or "").lower() != minha.lower()):
            reg.fim("outra_musica")
            return None
        track = spotify.find_track(song)
        if not track:
            reg.fim("a música escolhida não foi achada")
            return None
        reg.passo("faixa")
        device_id = spotify.ensure_device(wait_s=DEVICE_WAIT_S, prefer_computer=True)  # abre o Spotify se estiver fechado
        reg.passo("aparelho")
        try:
            spotify.set_volume(BACKGROUND_VOLUME, device_id)
        except Exception as exc:  # noqa: BLE001 - aparelho sem controle de volume: toca depois do briefing
            if minha:  # no fim quem volta é a dele: não há quando tocar esta
                reg.fim(f"sem controle de volume, {_erro(exc)}")
                return None
            reg.fim("adiada")
            _mark_played(today)
            return Plan(song, device_id, track["uri"], deferred=True)
        reg.passo("volume")
        if desistiu():
            reg.fim("desistiu")
            return None
        falha = _por_para_tocar(track["uri"], track.get("name") or "", device_id, reg, minha)
        if falha:
            reg.fim(falha)
            return None
        plan = Plan(song, device_id, track["uri"], playing=True, title=track.get("name") or "")
        plan.fim = time.monotonic() + track["duration_ms"] / 1000 if track.get("duration_ms") else 0.0
        if desistiu():  # o Cancelar chegou com o play já a caminho: ninguém mais ia pará-la
            calar(plan)
            reg.fim("desistiu")
            return None
        reg.fim("tocou")
        # V9.5.4: o dia só fica marcado depois de tocar (antes marcava antes, e uma falha no meio cancelava o dia)
        _mark_played(today)
        return plan
    except spotify.SpotifyError as exc:
        reg.fim(_erro(exc))
    except Exception as exc:  # noqa: BLE001 - a música nunca atrapalha o briefing
        log.exception("Música da manhã falhou")
        reg.fim(_erro(exc))
    return None


def _mark_played(today: Optional[date] = None) -> None:
    prefs.update(intro_song_morning_ok_day=(today or date.today()).isoformat())


def calar(plan: Plan) -> bool:
    """V9.6.8: o briefing parou no meio: a música que o JARVIS pôs para. A que o senhor escolheu depois, não."""
    now = spotify.now_playing()
    if now.get("state") != "playing" or not _e_dela(plan, now):
        return False
    spotify.pause()
    log.info("Música da manhã: pausada, porque o briefing parou.")
    return True


def voltar(plan: Plan, desistiu: Callable[[], bool] = lambda: False) -> Optional[Plan]:
    """V9.6.8: o briefing continuou: a mesma música, de onde parou e baixinho. Se o senhor pôs outra nesse meio tempo, ela fica."""
    try:
        now = spotify.now_playing()
        if not _e_dela(plan, now) or desistiu():
            log.info("Música da manhã: não voltei com ela (outra música, ou o briefing parou).")
            return None
        spotify.set_volume(BACKGROUND_VOLUME, plan.device_id)
        if now.get("state") != "playing":
            if desistiu():
                return None
            spotify.play()
        if now.get("duration_ms"):
            plan.fim = time.monotonic() + (now["duration_ms"] - (now.get("progress_ms") or 0)) / 1000
        if desistiu():
            calar(plan)
            return None
        return plan
    except Exception:  # noqa: BLE001 - a música nunca atrapalha o briefing
        log.exception("Música da manhã: não consegui continuar")
        return None


def start_late(today: Optional[date] = None, volume: Optional[int] = None, desistiu: Callable[[], bool] = lambda: False) -> bool:
    """V9.5.4: segunda chance no FIM do briefing, quando a música não começou junto com ele (logo depois de ligar o
    PC, o Spotify ainda está abrindo ou a rede chegando). Toca já no volume de depois do briefing. True se tocou."""
    reg = _novo()
    song = wanted(today)
    if not song:
        reg.motivo = "desligada"
        return False
    try:
        now = spotify.now_playing()
        track = spotify.find_track(song)
        if not track:
            reg.fim("a música escolhida não foi achada")
            return False
        if now.get("state") == "playing":
            # a primeira tentativa pode ter conseguido depois do prazo: só sobe o volume da mesma música
            if (now.get("title") or "").lower() == (track.get("name") or "").lower():
                spotify.set_volume(volume or target_volume())
                _mark_played(today)
                reg.fim("tocou")
                return True
            reg.fim("outra_musica")
            return False
        # V9.6.8: eram 25 s: a música começava sozinha muito depois do fim, sem ninguém entender por quê
        device_id = spotify.ensure_device(wait_s=LATE_WAIT_S, prefer_computer=True)
        reg.passo("aparelho")
        try:
            spotify.set_volume(volume or target_volume(), device_id)
        except Exception:  # noqa: BLE001 - aparelho sem controle de volume: toca no volume dele
            log.info("Música da manhã: o aparelho não deixa mudar o volume.")
        if desistiu():
            reg.fim("desistiu")
            return False
        falha = _por_para_tocar(track["uri"], track.get("name") or "", device_id, reg)
        if falha:
            reg.fim(falha)
            return False
        if desistiu():
            calar(Plan(song, device_id, track["uri"], playing=True, title=track.get("name") or ""))
            reg.fim("desistiu")
            return False
        _mark_played(today)
        reg.fim("tocou")
        return True
    except spotify.SpotifyError as exc:
        reg.fim(_erro(exc))
    except Exception as exc:  # noqa: BLE001 - a música nunca atrapalha
        log.exception("Música da manhã (fim do briefing) falhou")
        reg.fim(_erro(exc))
    return False


def finish(plan: Optional[Plan], canceled: bool = False, sleep=time.sleep, target: Optional[int] = None,
           desistiu: Callable[[], bool] = lambda: False) -> None:
    """Fim do briefing (thread): sobe o volume aos poucos, ou toca agora a que esperou. V9.6.8: cancelado, a música dele para
    junto (antes o volume SUBIA até 80: ficava a música sem o briefing)."""
    if plan is None:
        return
    try:
        if canceled:
            if plan.playing:
                calar(plan)
            return
        now = spotify.now_playing()
        if plan.deferred:
            if now.get("state") == "playing" or desistiu():
                return
            spotify._play({"uris": [plan.uri]}, device_id=plan.device_id)
            return
        if plan.playing:
            if now.get("state") != "playing" or not _e_dela(plan, now):  # pausada ou trocada: o volume é do senhor
                return
            target = target if target is not None else target_volume()  # V9.5.7: "boa noite" termina mais baixo
            for vol in range(BACKGROUND_VOLUME + 10, target + 1, 10):
                sleep(0.6)
                if desistiu():
                    return
                spotify.set_volume(vol, plan.device_id)
            spotify.set_volume(target, plan.device_id)
    except Exception:  # noqa: BLE001
        log.exception("Música da manhã: não consegui terminar (volume)")
