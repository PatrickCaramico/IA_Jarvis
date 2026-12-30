"""V4.3: briefing do "bom dia" (e fechamento do "boa noite") em etapas, com um card por assunto.

Sequência enviada pelo WebSocket:
  briefing_start {mode, title, tabs, greeting, opening, opening_sub, text, total, plan}
                 (plan = todos os cards já no início: a tela mostra a pauta desde a saudação)
  briefing_step  {index, total, tab, progress, card, text}   (um por assunto, antes da fala dele)
  briefing_end   {cards, readiness, closing}
  response       {text: closing, cards: [{type: "briefing", ...}]}  (fica no Canal Ativo)
"text" é o que o JARVIS vai falar agora (legenda e Canal Ativo ao vivo).
A fala de cada parte termina antes do próximo card entrar. "Próximo" (skip) corta só a parte atual.

V9.6.8 (28/12), nada segura o começo e nada some sem explicação:
- o primeiro briefing_start (`preparando`) sai no pedido, com o cumprimento já falado enquanto o resto é montado; outro, com a pauta,
  vem quando ela existe. A música corre por fora e entra quando estiver pronta.
- interrompeu (Cancelar, "Jarvis", 🎙 ou um pedido novo), ele PAUSA: `briefing_pausado` {em, total, sozinho, texto}. Num pedido
  novo ele volta sozinho depois de responder; no Cancelar, espera "continua o briefing" ou o botão. Cancelar de novo encerra.
- só `briefing_fim` tira o briefing da tela antes da hora: o "em espera" de outra fala não encerra mais nada.
"""

import asyncio
import itertools
import logging
import time
from typing import Any, Optional

from modules import briefing, memory, prefs, telao
from modules import tts as tts_module
from core import runtime, session, speech, turn_timing

log = logging.getLogger("jarvis.briefing_flow")

SILENT_STEP_SECONDS = 2.5  # no modo silencioso, tempo de cada card na tela
# V9.6.8: a música nunca segura o briefing (antes ele esperava até 10 s dizendo "Conectando ao Spotify, senhor."). Ela entra baixinho
# quando estiver pronta; se não veio, ele diz isso uma vez, no fim.
MUSIC_START_TIMEOUT_S = 35
PAUSE_WAIT_BEFORE_SPEECH_S = 1.5  # a música do senhor pausa enquanto o resto é montado; passou disso, ele fala assim mesmo
# V9.5.7: a música entra em todo briefing que o senhor inicia (antes só no "bom dia", uma vez por dia)
MUSIC_MODES = ("morning", "afternoon", "evening")
NOT_CONNECTED_SPEECH = "O Spotify não está conectado, senhor. O briefing foi sem música."
FAILED_SPEECH = "O Spotify não respondeu, senhor. O briefing foi sem música."
PAUSED_SPEECH = "Briefing pausado, senhor. Para seguir, diga: continua o briefing."

VOLTA = "Voltando ao briefing."

VELHO_SPEECH = "Esse briefing já ficou velho, senhor. Peça um novo quando quiser."

PAUSA_VALE_S = 15 * 60  # depois disso, continuar seria ler um briefing velho
DADOS_VALEM_S = 30 * 60  # contado de quando clima, agenda e e-mails foram lidos, some a pausa que somar
DADOS_NOVOS_S = 5 * 60  # passou disso, ao voltar ele diz de que horas são os dados
FALHA_VALE_S = 15.0  # dizer que o Spotify falhou só faz sentido logo depois do fim
VOLTA_SOZINHO_S = 3 * 60  # um pedido no meio: até aqui ele retoma sem pedir; depois, só se o senhor mandar
QUIETO_S = {"pedido": 1.2, "voz": 2.5}  # silêncio antes de retomar (na voz, a frase ainda pode estar sendo transcrita)
PASSO_S = 0.25

_skip: asyncio.Event | None = None  # existe só enquanto um briefing está passando
_motivo = ""  # quem interrompeu o que está passando: "parar" | "voz" | "pedido" | "encerrar" | "socorro"
_ao_fim_da_parte = False  # um pedido de outro aparelho ou de uma rotina espera este assunto acabar
_montando = False  # ainda lendo clima, agenda...: não há nada passando além do cumprimento
_deve_a_vez = False  # quem interrompeu não esperou a sequência parar: é ela quem devolve a vez
_aparelho: Optional[str] = None  # onde este briefing é ouvido (None = no PC)
_ultima_musica: Optional["Music"] = None
_ids = itertools.count(int(time.time() * 1000))  # cada briefing tem o seu número, maior que os de antes de religar
_pausa: Optional[dict[str, Any]] = None  # o briefing interrompido, com o ponto em que parou


def active() -> bool:
    return _skip is not None


def skip() -> bool:
    """Pula para o próximo assunto (botão PRÓXIMO ▸ ou seta para a direita). False sem briefing ativo."""
    if _skip is None:
        return False
    _skip.set()
    tts_module.stop_playback()
    # V6.5.3: a voz pode estar tocando no celular: cala só a fala atual dele (a próxima parte segue)
    from core import voice_route

    if voice_route.playing_on_device:
        runtime.track(runtime.manager.broadcast({"type": "speech_stop", "say_id": voice_route.playing_on_device}))
    return True


def pausado() -> bool:
    return _pausa is not None


def marcar_interrupcao(motivo: str) -> None:
    """Chamado por quem vai cortar o turno (Cancelar, "Jarvis", 🎙): o briefing para na hora e sabe por quê."""
    global _motivo
    if _skip is None:
        return
    log.info("Briefing interrompido (%s).", motivo)
    _motivo = motivo
    _skip.set()


def _com_gente() -> bool:
    """Alguém além do dono pode estar ouvindo (visita, Modo Família), ou a central está bloqueada."""
    from modules import access

    return bool(access.is_restricted() or access.familia())


async def chegou_pedido(rotina: bool = False) -> None:
    """Um pedido comum no meio. De quem está ouvindo o briefing: pausa na hora. De outro aparelho ou de uma rotina: espera o assunto
    acabar (a fila de pedidos segura a vez), porque quem está na sala não pediu para ele se calar."""
    global _ao_fim_da_parte
    from core import voice_route

    if rotina or voice_route.current() != _aparelho:
        _ao_fim_da_parte = True
    else:
        await interromper("pedido")


async def socorro() -> None:
    """V9.6.8: emergência. O briefing se cala sem anunciar nada por cima da orientação, e não volta sozinho."""
    global _motivo
    if _pausa is not None:
        _pausa["motivo"] = "socorro"
    if _skip is not None and _motivo:
        _motivo = "socorro"
    await interromper("socorro")


def _devolver_a_vez() -> None:
    global _deve_a_vez
    if _deve_a_vez:
        _deve_a_vez = False
        session.busy = False


async def interromper(motivo: str) -> None:
    """Um pedido novo no meio: pausa o briefing e libera a vez. V9.6.8: antes ele esperava na fila até 1 minuto e podia se perder."""
    global _deve_a_vez
    if _skip is None or _motivo:  # já está parando por outro motivo
        return
    marcar_interrupcao(motivo)
    session.turn_id += 1
    tts_module.stop_playback()
    await runtime.manager.broadcast({"type": "speech_stop"})
    for _ in range(40):  # a parte cortada devolve a vez em instantes
        if _skip is None:
            break
        await asyncio.sleep(0.05)
    if _skip is not None and not _montando:  # ainda emitindo: a vez só é dada quando ele parar de verdade
        log.warning("Briefing: demorou para parar; o pedido espera ele terminar.")
        _deve_a_vez = True
        return
    session.busy = False


def cancelar() -> None:
    """O Cancelar (botão, Esc ou "Jarvis, para"), antes de cortar tudo. Passando: pausa. Já pausado e sem nada em andamento: encerra."""
    global _deve_a_vez
    _deve_a_vez = False  # quem cancela já libera a vez
    if _ultima_musica is not None:
        _ultima_musica.parou = True  # a que ainda estava abrindo o Spotify não toca mais
    if _skip is not None:
        marcar_interrupcao("encerrar" if _motivo in {"parar", "encerrar"} else "parar")
    elif _pausa is not None:
        if _pausa["motivo"] in {"parar", "segurado", "socorro"} and (_pausa.get("avisando") or not session.busy and not session.speaking):
            encerrar()
        else:
            _pausa["motivo"] = "parar"  # cancelou a resposta do meio: não retoma sozinho
            runtime.manter(_avisar_pausa(_pausa))


VOICE_RETRY_S = 1.5  # V9.5.4: espera antes de tentar falar a parte de novo
MAX_READ_S = 15.0  # V9.5.4: sem voz, o cartão fica no máximo esse tempo na tela


async def _say(text: str) -> bool:
    """Fala uma parte. True = o senhor a recebeu: ouviu, ou leu no silencioso (escolha dele)."""
    if not text:
        await asyncio.sleep(0.8)
        return False
    if prefs.is_silent_mode():
        await asyncio.sleep(SILENT_STEP_SECONDS)
        return True
    saiu = await speech.speak(text, release_busy=False, idle_after=False)
    if saiu is not False:
        return bool(saiu)
    # V9.5.4: a voz falhou (logo depois de ligar o PC, o serviço de voz às vezes ainda não responde). Antes a parte
    # passava na hora: clima, agenda e e-mails voavam pela tela e o briefing "pulava" direto para as notícias.
    # Agora tenta de novo e, se ainda não der, deixa o cartão na tela o tempo de ler.
    log.warning("Briefing: a voz falhou nesta parte; tentando de novo.")
    await asyncio.sleep(VOICE_RETRY_S)
    saiu = await speech.speak(text, release_busy=False, idle_after=False)
    if saiu is not False:
        return bool(saiu)
    from core import voice_route

    await asyncio.sleep(min(MAX_READ_S, voice_route.estimate_seconds(text)))
    return False


async def _say_or_skip(text: str) -> bool:
    """Fala uma parte; se pedirem "próximo", corta a fala e segue. True = ouvida, lida no silencioso ou pulada de propósito."""
    if _skip is None:
        return await _say(text)
    _skip.clear()
    talk = asyncio.create_task(_say(text))
    skipped = asyncio.create_task(_skip.wait())
    try:
        await asyncio.wait({talk, skipped}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in (talk, skipped):
            if not task.done():
                task.cancel()
        await asyncio.gather(talk, skipped, return_exceptions=True)
    return skipped.done() and not skipped.cancelled() or talk.done() and not talk.cancelled() and talk.exception() is None and talk.result()


def _morning_music_wanted() -> bool:
    """V9.5.5: a música da manhã vai tentar tocar? (rápido: só preferências e se o Spotify está conectado)"""
    from modules import morning_music

    try:
        return bool(morning_music.wanted())
    except Exception:  # noqa: BLE001
        log.exception("Não consegui conferir a música da manhã")
        return False


def _morning_music_skip() -> Optional[str]:
    from modules import morning_music

    try:
        return morning_music.skip_reason()
    except Exception:  # noqa: BLE001
        log.exception("Não consegui conferir por que a música não toca")
        return None


async def _morning_music_start(desistiu=lambda: False, minha: str = ""):
    """V8.14.1: Back in Black baixinho na inicialização do dia (em paralelo: o briefing não espera)."""
    from modules import morning_music

    try:
        return await asyncio.wait_for(asyncio.to_thread(morning_music.start, None, desistiu, minha), timeout=MUSIC_START_TIMEOUT_S)
    except asyncio.TimeoutError:
        log.warning("Música do briefing: passou de %s s; parou depois de: %s.", MUSIC_START_TIMEOUT_S,
                    ", ".join(morning_music.ultimo.etapas) or "nenhuma etapa")
        return None
    except Exception:  # noqa: BLE001 - a música nunca atrapalha o briefing
        log.exception("Música da manhã não começou")
        return None


PAUSE_WAIT_S = 6  # V8.15.1: quanto o briefing espera a pausa antes de seguir
PAUSE_LATE_S = 20  # V9.6.2: quanto ainda espera a resposta atrasada do Spotify, em segundo plano


async def _pause_music():
    """V8.15.1: música tocando no Spotify? Pausa para o JARVIS ler o briefing (rápido; no máximo 6 s).

    V9.6.2: em 04/12 o Spotify levou 10 s: o prazo de 6 s cancelava a ESPERA, não a pausa. O log dizia "Não
    consegui pausar a música", a música pausava 4 s depois e, como o briefing achava que nada tinha pausado,
    ela não voltava no fim. Agora, passado o prazo, ele avisa no log e continua esperando a resposta em
    segundo plano (até PAUSE_LATE_S); se a música pausou, ela volta no fim como sempre."""
    from modules import briefing_music

    job = asyncio.ensure_future(asyncio.to_thread(briefing_music.pause_if_playing))
    try:
        return await asyncio.wait_for(asyncio.shield(job), timeout=PAUSE_WAIT_S)
    except asyncio.TimeoutError:
        log.warning("Briefing: o Spotify demorou para pausar a música; sigo e confiro a resposta depois.")
    except Exception:  # noqa: BLE001 - sem pausar, o briefing segue igual
        log.exception("Não consegui pausar a música para o briefing")
        return None
    try:
        return await asyncio.wait_for(job, timeout=PAUSE_LATE_S)
    except Exception:  # noqa: BLE001
        log.exception("Não consegui pausar a música para o briefing")
        return None


async def _resume_music(paused) -> None:
    from modules import briefing_music

    try:
        await asyncio.wait_for(asyncio.to_thread(briefing_music.resume, paused), timeout=20)
    except Exception:  # noqa: BLE001
        log.exception("Não consegui retomar a música depois do briefing")


class Music:
    """V9.4: a música do briefing começa JÁ, enquanto o briefing ainda está sendo montado.

    Antes, pausar a sua música e tocar a da manhã (Back in Black) só começava depois de montar o briefing inteiro
    (notícias, clima, e-mails, agenda...), e a música chegava muitos segundos atrasada. Agora:
      1. pausa a música que estiver tocando (V8.15.1) e avisa (pause_done), para o JARVIS não falar por cima dela;
      2. no "bom dia", já começa a da manhã baixinho, em paralelo com a montagem.
    No fim, a música da manhã sobe de volume ou, se havia uma sua, sai e a sua volta de onde parou.

    V9.6.8 (uso real, 30/12): com uma música sua tocando, ela pausava e a de abertura não entrava: o briefing ficava mudo.

    V9.6.8: nada aqui segura o briefing, e o Cancelar não mata esta tarefa: parou o briefing, a música para junto."""

    def __init__(self, mode: str, anterior: Optional["Music"] = None) -> None:
        self.mode = mode
        self.paused = None
        self.plan = None
        self.pause_done = asyncio.Event()
        self.ready = asyncio.Event()  # V9.5.4: a música da manhã já entrou (ou não vai entrar)
        self.trying = False  # V9.5.5: a música da manhã vai mesmo tentar tocar (Spotify conectado, ainda não tocou hoje)
        self.skip: Optional[str] = None  # V9.5.7: por que não vai tocar ("off", "silent", "not_connected")
        self.task: Optional[asyncio.Task] = None
        self.parou = False  # o briefing acabou ou parou: quem ainda está abrindo o Spotify não toca mais
        self.anterior = anterior  # o briefing continuou: a música de antes volta de onde estava
        self.avisou = False  # já disse que o Spotify falhou
        self.em = 0.0  # quando entrou (relógio monotônico), para a medida

    def _desistiu(self) -> bool:
        return self.parou or self.ready.is_set()  # "pronto" sem ela = o prazo passou: a thread atrasada não liga a música sozinha

    async def _run(self) -> None:
        if self.anterior is not None and self.anterior.fim is not None:
            await asyncio.wait({self.anterior.fim}, timeout=8)  # ela ainda pode estar pausando
        try:
            self.paused = await _pause_music()
        finally:
            self.pause_done.set()
        try:
            # no lugar da sua só quando dá para devolver a sua no fim
            if self.mode in MUSIC_MODES and (not self.paused or self.paused.get("volta")):
                self.trying = _morning_music_wanted()
                self.skip = None if self.trying else _morning_music_skip()
                velho = self.anterior.plan if self.anterior is not None else None
                if self.trying and velho is not None and velho.playing and not self.paused:
                    from modules import morning_music

                    self.plan = await asyncio.wait_for(asyncio.to_thread(morning_music.voltar, velho, self._desistiu), timeout=20)
                elif self.trying:
                    self.plan = await _morning_music_start(self._desistiu, (self.paused or {}).get("title") or "")
                self.em = time.monotonic() if self.plan is not None else 0.0
        finally:
            self.ready.set()

    fim: Optional[asyncio.Task] = None

    def start(self) -> "Music":
        global _ultima_musica
        _ultima_musica = self
        self.task = runtime.manter(self._run())
        return self

    def encerrar(self, canceled: bool) -> None:
        self.parou = self.parou or canceled
        self.fim = runtime.manter(self.finish(canceled))

    def por_que_nao(self) -> str:
        """V9.5.7: a música não entrou: diz por quê (calado, parecia que ele nem tentou). V9.6.8: uma vez, no fim."""
        if self.mode not in MUSIC_MODES or self.plan is not None:
            return ""
        if self.trying:
            # com a sua para voltar não há segunda tentativa no fim: o aviso cabe aqui, dentro do briefing
            if self.paused and self.ready.is_set() and _spotify_falhou():
                self.avisou = True
                return FAILED_SPEECH
            return ""
        if self.paused:
            return ""
        return NOT_CONNECTED_SPEECH if self.skip == "not_connected" else ""

    async def wait_pause(self, timeout: float = PAUSE_WAIT_BEFORE_SPEECH_S) -> None:
        try:
            await asyncio.wait_for(self.pause_done.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            log.warning("Briefing: pausar a música demorou; sigo sem esperar.")

    async def finish(self, canceled: bool) -> None:
        from modules import briefing_music, morning_music

        try:
            if self.task is not None:
                await asyncio.wait_for(asyncio.shield(self.task), timeout=40)
        except Exception:  # noqa: BLE001 - a música nunca atrapalha o briefing
            log.exception("Música do briefing não terminou de começar")
        if self.plan is not None and self.paused:
            try:
                await asyncio.wait_for(asyncio.to_thread(briefing_music.devolver, self.paused, self.plan), timeout=20)
            except Exception:  # noqa: BLE001
                log.exception("Não consegui devolver a música do senhor")
            return
        if self.plan is not None:
            try:
                await asyncio.wait_for(asyncio.to_thread(morning_music.finish, self.plan, canceled,
                                                         target=morning_music.evening_volume() if self.mode == "evening" else None,
                                                         desistiu=lambda: self.parou),
                                       timeout=20)
            except Exception:  # noqa: BLE001
                log.exception("Música da manhã não terminou")
        elif self.mode in MUSIC_MODES and not self.paused and not canceled:
            # V9.5.4: a música da manhã não começou junto (Spotify ainda abrindo ou rede chegando, logo depois de
            # ligar o PC). Antes ficava sem música; agora tenta de novo no fim, já no volume de depois do briefing.
            turno, tocou, acabou = session.turn_id, False, time.monotonic()
            try:
                tocou = await asyncio.wait_for(asyncio.to_thread(morning_music.start_late, None,
                                                                 morning_music.evening_volume() if self.mode == "evening" else None,
                                                                 lambda: self.parou),
                                               timeout=40)
            except Exception:  # noqa: BLE001
                log.exception("Música da manhã não tocou nem no fim do briefing")
            # V9.6.8: nem no fim: diz uma vez, se ninguém pediu nada nesse meio tempo
            if self.trying and tocou is False and turno == session.turn_id and not session.busy and not prefs.is_silent_mode() and _spotify_falhou():
                await _dizer_falha(time.monotonic() - acabou)
        elif self.paused and self.trying and not self.avisou and not canceled and not session.busy and _spotify_falhou():
            await _dizer_falha(0.0)  # a tentativa só acabou depois do conselho final
        if self.paused:  # V8.15.1: a sua música continua de onde parou
            await _resume_music(self.paused)


def _spotify_falhou() -> bool:
    """A última tentativa parou por falha do Spotify? (outra música escolhida no meio, por exemplo, não é falha)"""
    from modules import morning_music

    return morning_music.ultimo.motivo not in morning_music.SEM_AVISO


async def _dizer_falha(ha: float) -> None:
    """Só logo depois do fim, com o dono sozinho e fora de jogo, foco, gravação ou silêncio. Fora disso, fica no registro."""
    from modules import entry_greeting

    if ha <= FALHA_VALE_S and not _com_gente() and await asyncio.to_thread(entry_greeting.cabe_saudar):
        runtime.track(speech.speak(FAILED_SPEECH))
    else:
        log.info("Briefing: o Spotify falhou, e não era hora de dizer.")


def start_music(mode: str, anterior: Optional[Music] = None) -> Music:
    return Music(mode, anterior).start()


async def _attach_previews(cards: list[dict]) -> None:
    """V9.6.2: prévia (imagem da página) das notícias, em segundo plano e com prazo total (news_preview.attach)."""
    from modules import news_preview

    try:
        n = await news_preview.attach(cards)
        log.info("Briefing: %d de %d notícias com a imagem da página.", n, len(cards))
    except Exception:  # noqa: BLE001 - sem prévia, o cartão da notícia fica como antes
        log.exception("Prévia das notícias do briefing falhou")


def _numerar(evento: dict, dono: Optional[dict]) -> dict:
    """V9.6.8: de qual briefing é o evento: o fim atrasado de um não fecha os cartões do seguinte."""
    return {**evento, "id": dono["id"]} if dono and dono.get("id") else evento


async def _emitir_fim(dono: Optional[dict], so_pc: bool = False) -> None:
    await runtime.manager.broadcast(_numerar({"type": "briefing_fim", "so_pc": so_pc}, dono))


async def _emitir(evento: dict, dono: Optional[dict] = None) -> None:
    evento = _numerar(evento, dono)
    try:
        telao.acompanhar(evento, dono)  # V9.6.8: os cartões também podem estar na segunda tela
    except Exception:  # noqa: BLE001 - o espelho não derruba a central
        log.exception("Segunda tela: não consegui acompanhar o briefing")
    await runtime.manager.broadcast(evento)


# V9.6.8: quanto o senhor esperou, do pedido ao primeiro cartão, à primeira fala e à música (uma linha no log por briefing)
class Medida:
    def __init__(self) -> None:
        self.t0 = time.monotonic()
        turno = turn_timing.current()
        if turno is not None:  # desde o pedido, e não desde aqui
            self.t0 = turno.t0
        self.turno = turno
        self.cartao = 0.0
        self.pronto = 0.0

    def desde(self, t: float) -> str:
        return f"{t - self.t0:.2f} s" if t else "não entrou"

    def registrar(self, musica: "Music", dono: dict) -> None:
        voz = (self.turno.marks if self.turno is not None else {}).get("voz")
        log.info("Tempo do briefing, desde o pedido: central %s; segunda tela %s; primeira fala %s; conteúdo pronto %s; música %s.",
                 self.desde(self.cartao), self.desde(dono.get("apareceu") or 0.0), f"{voz:.2f} s" if voz is not None else "não saiu",
                 self.desde(self.pronto), self.desde(getattr(musica, "em", 0.0)))


def _evento_inicio(mode: str, title: str, texto: str, so_pc: bool = False, **resto) -> dict:
    return {"type": "briefing_start", "mode": mode, "title": title, "tabs": [], "greeting": texto, "opening": title, "opening_sub": "",
            "text": texto, "total": 0, "plan": [], "abas": [], "so_pc": so_pc, **resto}


def _evento_pauta(data: dict, so_pc: bool) -> dict:
    segments = _partes(data)
    return _evento_inicio(
        data["mode"], data["title"], " ".join(p for p in (data["greeting"], data["opening_speech"]) if p), so_pc,
        tabs=data["tabs"], greeting=data["greeting"], opening=data["opening"], opening_sub=data["opening_sub"],
        total=len(segments), plan=[seg["card"] for seg in segments],
        abas=[seg["tab"] for seg in segments])  # V9.6.8: é por ela que a segunda tela sabe o que é pessoal


def _partes(data: dict) -> list[dict]:
    """V9.6.2: a Leitura JARVIS (observações do dia) é a última parte falada, antes do conselho final."""
    return [*data["segments"], *([data["insight"]] if data.get("insight") else [])]


def _parar_por_visita() -> None:
    log.info("Briefing encerrado: chegou visita ou a central bloqueou.")
    encerrar()


async def run_sequence(message: str, turn: int, data: dict, max_history: int, music: Optional[Music] = None,
                       dono: Optional[dict] = None, *, desde: int = -1, saudou: Optional[asyncio.Task] = None,
                       medida: Optional[Medida] = None) -> None:
    """Fala o briefing parte a parte. Libera o JARVIS (busy) ao terminar ou parar.

    desde: -1 = da abertura; 0 em diante = o assunto em que ele tinha parado. saudou: a tarefa que já está dizendo o cumprimento."""
    global _skip, _motivo, _ao_fim_da_parte
    if _skip is None:
        _skip, _motivo = asyncio.Event(), ""
    dono = dono if dono is not None else {}
    dono.setdefault("id", next(_ids))
    data.setdefault("lido_em", time.time())
    # quem já pediu com gente por perto (o rosto no Modo Família) recebeu o que pediu; o que muda tudo é a visita chegar no meio
    sozinho = not _com_gente()
    music = music or start_music(data.get("mode", ""))
    if data.get("mode") in ("morning", "afternoon", "evening"):
        try:  # V5.4: "bom dia" pedido por voz também conta: a próxima entrada não repete o briefing
            from modules import entry_greeting

            entry_greeting.mark_briefed()
        except Exception as exc:  # noqa: BLE001
            log.warning("Não consegui registrar o briefing do dia: %s", exc)
    so_pc = data["mode"] == "topic:saude" and not _remoto()  # V9.6.3 (mobile): pedido no PC, fica no PC
    ponto, contado, falhou, solta = desde, False, False, False
    try:
        segments = _partes(data)
        # V9.6.2: a imagem da página de cada notícia é buscada enquanto ele já fala clima, agenda e e-mails; o
        # cartão é o mesmo dicionário que o briefing_step envia depois (sem prévia, fica o cartão de antes)
        from modules import news_preview

        news_cards = [seg["card"] for seg in segments if seg["card"].get("kind") == "news"]
        if news_cards and news_preview.ENABLED and desde < 0:
            runtime.track(_attach_previews(news_cards))
        ola = data["greeting"]
        if saudou is not None:  # o cumprimento já saiu: aqui vem só o que ele não disse
            ola = ola.removeprefix(data.get("ola") or "").strip()
        opening_text = " ".join(p for p in (ola, data["opening_speech"]) if p)
        if not prefs.is_silent_mode():
            # V6.5.1: gera a voz de todas as partes já (no celular, o texto inteiro, como ele pede)
            from core import voice_route

            falas = [] if desde >= 0 else [opening_text]
            restam = [s["speech"] for s in segments[max(0, desde):]]
            if desde >= 0 and restam:
                restam[0] = f"{_volta(data)} {restam[0]}"
            tts_module.prefetch([*falas, *restam, data.get("closing") or ""],
                                whole=voice_route.current() is not None)
        recebeu = False
        if desde < 0 and speech.canceled(turn):  # interrompido na montagem: nada de abrir cartões por cima da resposta
            return
        if desde < 0:
            await _emitir(_evento_pauta(data, so_pc), dono)
            if medida is not None and not medida.cartao:
                medida.cartao = time.monotonic()
            await music.wait_pause()  # V8.15.1: a sua música pausa antes de ele ler (V9.6.8: com os cartões já na tela)
            if saudou is not None:
                recebeu = bool(await saudou)
            if opening_text and not speech.canceled(turn):
                recebeu = await _say_or_skip(opening_text) or recebeu
        for index, seg in enumerate(segments):
            if index < desde:
                continue
            if speech.canceled(turn):
                return
            ponto = index
            if sozinho and _com_gente():  # a máscara da montagem não vale mais: o que falta é do dono
                _parar_por_visita()
                return
            if _ao_fim_da_parte:
                _ao_fim_da_parte = False
                marcar_interrupcao("pedido")
                session.turn_id += 1
                solta = True
                return
            await _emitir({
                "type": "briefing_step",
                "index": index,
                "total": len(segments),
                "tab": seg["tab"],
                "progress": seg["progress"],
                "card": seg["card"],
                "text": seg["speech"],
                "so_pc": so_pc,
            }, dono)
            recebeu = await _say_or_skip(f"{_volta(data)} {seg['speech']}" if index == desde else seg["speech"]) or recebeu
        if speech.canceled(turn):
            return
        if sozinho and _com_gente():
            _parar_por_visita()
            return
        contado = True  # todos os assuntos foram ditos: daqui em diante, interromper é só acabar antes
        # V9.6.5: a versão de festa só se gasta se alguma parte chegou ao senhor. Cancelada (saiu acima), com a voz fora do ar em
        # todas as partes ou calada pelo Modo Gamer, ela volta inteira no próximo "bom dia"
        if data.get("festivo") and recebeu:
            from modules import festas

            await asyncio.to_thread(festas.marcar_vista)

        cards = [seg["card"] for seg in segments]
        await _emitir({
            "type": "briefing_end",
            "cards": cards,
            "readiness": data["readiness"],
            "closing": data["closing"],
            "so_pc": so_pc,
        }, dono)
        text = data["speech"]
        summary_card = {"type": "briefing", "data": {"cards": cards, "closing": data["closing"], "mode": data["mode"]}}
        if data["mode"] != "topic:saude":  # V9.6.3: os números do relógio não entram na conversa, que vai para a IA e a busca
            session.history.extend([{"role": "user", "content": message}, {"role": "assistant", "content": text}])
            memory.add_conversation(message, text)
        del session.history[:-max_history]
        # O Canal Ativo já mostrou cada parte ao vivo; aqui entra só a recomendação com o resumo dos cards
        await runtime.manager.broadcast(
            {"type": "response", "text": data["closing"] or f"{data['opening']}: pronto.", "cards": [summary_card],
             "local": True, "so_pc": so_pc}
        )
        if not prefs.is_silent_mode():
            fim = " ".join(p for p in (data["closing"], music.por_que_nao()) if p)
            if fim:  # a recomendação final não é pulada; o Cancelar ainda corta
                await speech.speak(fim, release_busy=False, idle_after=False)
        if data["mode"] == "morning" and not speech.canceled(turn):  # V9.6.5: a pergunta da manhã vem depois do bom dia inteiro
            from modules import diario_saude

            diario_saude.bom_dia_terminou()
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001
        falhou = True
        log.exception("Falha no briefing em etapas")
        await runtime.manager.broadcast({"type": "error", "message": "O briefing foi interrompido por uma falha."})
    finally:
        parou = speech.canceled(turn)
        motivo, _skip, _motivo, _ao_fim_da_parte = _motivo, None, "", False
        tts_module.clear_prefetch()  # V6.5.1: sobras de um briefing cancelado não ficam gerando voz
        if medida is not None:
            medida.registrar(music, dono or {})
        # V8.14.1: sobe o volume da música da manhã (ou toca agora a que esperou); V8.15.1: a sua volta. Parou no meio: ela para junto
        # (interrompido já na despedida por um pedido novo, o briefing tinha acabado: a música fica)
        music.encerrar(falhou or parou and (not contado or motivo in {"parar", "encerrar", "socorro"}))
        if parou and not contado and not falhou and motivo != "encerrar":
            _pausar({"message": message, "data": data, "max_history": max_history, "dono": dono, "ponto": ponto, "musica": music,
                     "motivo": motivo or "parar", "so_pc": so_pc, "em": time.monotonic()})
        else:
            runtime.manter(telao.terminou(parou or falhou, dono))
            if falhou or motivo == "encerrar":
                runtime.manter(_emitir_fim(dono, so_pc))
        _devolver_a_vez()
        if solta:
            session.busy = False
        if not parou:
            session.busy = False
            await runtime.manager.broadcast({"type": "state", "state": "idle"})


def _remoto() -> bool:
    from core import voice_route

    return voice_route.is_remote()


# ------------------------------------------------------------------ V9.6.8: pausa e continuação
def _volta(data: dict) -> str:
    """Voltando depois de um tempo, ele diz de que horas são os dados: o clima e a agenda não são de agora."""
    lido = data.get("lido_em") or time.time()
    if time.time() - lido < DADOS_NOVOS_S:
        return VOLTA
    h = time.localtime(lido)
    return f"Voltando ao briefing, com os dados das {h.tm_hour} horas{f' e {h.tm_min} minutos' if h.tm_min else ''}."


def _passou_da_hora(p: dict[str, Any]) -> bool:
    return time.monotonic() - p.get("desde", p["em"]) > PAUSA_VALE_S or time.time() - (p["data"].get("lido_em") or time.time()) > DADOS_VALEM_S


def _pausar(p: dict[str, Any]) -> None:
    global _pausa
    p.setdefault("desde", p["em"])  # "em" recomeça a cada "continua"; este não
    _pausa = p
    log.info("Briefing pausado no assunto %d de %d (%s).", max(0, p["ponto"]) + 1, len(p["data"]["segments"]), p["motivo"])
    runtime.manter(_cuidar_da_pausa(p))


async def _avisar_pausa(p: dict[str, Any]) -> None:
    total = len(p["data"]["segments"]) + bool(p["data"].get("insight"))
    await _emitir({"type": "briefing_pausado", "em": max(0, p["ponto"]) + 1, "total": total, "sozinho": p["motivo"] in QUIETO_S,
                   "so_pc": p["so_pc"]}, p["dono"])


def _quieto() -> bool:
    """Ninguém falando, pensando, ouvindo nem esperando um "sim"."""
    from core import confirm, turn_queue
    from modules import microfone

    return not (session.busy or session.speaking or speech.only_speaking() or turn_queue.waiting() or confirm.pending()
                or microfone.situacao()["estado"] == "ouvindo")


async def _cuidar_da_pausa(p: dict[str, Any]) -> None:
    """Mostra que pausou, retoma sozinho depois de um pedido e desiste quando já não faz sentido (bloqueou, passou da hora)."""
    try:
        await _avisar_pausa(p)
        falou, quieto_desde = p["motivo"] != "parar", 0.0
        while _pausa is p:
            await asyncio.sleep(PASSO_S)
            if _pausa is not p:
                return
            agora = time.monotonic()
            if _com_gente() or _passou_da_hora(p):
                return encerrar()
            if not _quieto():
                quieto_desde = 0.0
                continue
            quieto_desde = quieto_desde or agora
            if not falou and agora - quieto_desde >= 0.5:  # o Cancelar: diz que pausou, em vez de sumir calado
                falou = True
                if not prefs.is_silent_mode():
                    p["avisando"] = True
                    runtime.track(speech.speak(PAUSED_SPEECH)).add_done_callback(lambda _t: p.update(avisando=False))
            elif p["motivo"] in QUIETO_S:
                if agora - p["em"] > VOLTA_SOZINHO_S:
                    p["motivo"] = "parar"
                    await _avisar_pausa(p)
                elif agora - quieto_desde >= QUIETO_S[p["motivo"]]:
                    continuar()
    except Exception:  # noqa: BLE001 - sem ela, o botão e a voz continuam valendo
        log.exception("Não consegui cuidar da pausa do briefing")


def continuar() -> bool:
    """Volta ao assunto em que parou, do começo dele. False = não há o que continuar."""
    global _pausa, _skip, _motivo, _ao_fim_da_parte
    p = _pausa
    if p is None or _skip is not None or session.busy:
        return False
    if _com_gente() or _passou_da_hora(p):  # o botão pode chegar antes de o vigia da pausa olhar
        encerrar()
        return False
    _pausa = None
    session.busy = True
    _skip, _motivo, _ao_fim_da_parte = asyncio.Event(), "", False
    log.info("Briefing continuando do assunto %d.", max(0, p["ponto"]) + 1)
    musica = start_music(p["musica"].mode, p["musica"])
    runtime.track(_retomar(p, session.turn_id, musica))
    return True


async def _retomar(p: dict[str, Any], turn: int, musica: Music) -> None:
    data = p["data"]
    if p["ponto"] < 0:  # parou no cumprimento: falta o que vem depois dele
        data = {**data, "greeting": "", "opening_speech": f"{_volta(data)} {data['opening_speech']}"}
    await run_sequence(p["message"], turn, data, p["max_history"], musica, p["dono"], desde=p["ponto"])


def continuar_depois() -> bool:
    """O pedido "continua" ainda está sendo respondido: retoma assim que a vez ficar livre."""
    if _pausa is None:
        return False
    if _com_gente() or _passou_da_hora(_pausa):
        encerrar()
        return False
    _pausa.update(motivo="pedido", em=time.monotonic())
    return True


def segurar() -> bool:
    """O pedido "pausa o briefing", que já o interrompeu: agora ele não volta sozinho."""
    if _pausa is None:
        return False
    _pausa["motivo"] = "parar"
    runtime.manter(_avisar_pausa(_pausa))
    return True


def encerrar() -> bool:
    """Acaba de vez: os cartões saem das telas."""
    global _pausa
    if _skip is not None:
        marcar_interrupcao("encerrar")
        session.turn_id += 1
        session.busy = False
        tts_module.stop_playback()
        runtime.manter(runtime.manager.broadcast({"type": "state", "state": "idle"}))
        return True
    p, _pausa = _pausa, None
    if p is None:
        return False
    log.info("Briefing pausado encerrado.")
    runtime.manter(telao.terminou(True, p["dono"]))
    runtime.manter(_emitir_fim(p["dono"], p["so_pc"]))
    return True


async def start(message: str, turn: int, max_history: int, mode: str = "morning") -> dict:
    """Monta o briefing (manhã ou fechamento da noite) e dispara a sequência em segundo plano.

    A resposta HTTP volta na hora; o conteúdo chega pelo WebSocket.
    """
    global _skip, _motivo, _pausa, _montando, _aparelho, _ao_fim_da_parte
    from core import voice_route

    anterior, _pausa = _pausa, None  # um briefing novo no lugar do pausado, que só se perde quando o novo existir
    _aparelho, _ao_fim_da_parte, _montando = voice_route.current(), False, True
    medida = Medida()
    music = start_music("topic" if mode.startswith("topic:") else mode)  # V9.4: a música não espera a montagem
    dono = telao.preparar(mode)
    dono["id"] = next(_ids)
    saudou: Optional[asyncio.Task] = None
    ola = ""
    _skip, _motivo = asyncio.Event(), ""
    try:
        if mode.startswith("topic:"):
            from modules import briefing_topics

            data = await briefing_topics.build(mode.split(":", 1)[1])
        else:
            montar = briefing.build_for(mode)
            if not prefs.is_silent_mode():
                ola = briefing.ola_ja(mode)
            # V9.6.8: a tela e a voz começam já; clima, agenda e notícias chegam durante o cumprimento
            await _emitir(_evento_inicio(mode, briefing.TITULOS.get(mode, "BRIEFING"), ola, preparando=True), dono)
            medida.cartao = time.monotonic()
            if ola:
                saudou = runtime.track(_cumprimentar(ola, music, turn))
            data = await montar()
            data["ola"] = ola
        data["lido_em"] = time.time()
        medida.pronto = time.monotonic()
    except BaseException as exc:
        if saudou is not None:
            saudou.cancel()
        _skip = None
        _devolver_a_vez()
        music.encerrar(True)
        runtime.manter(telao.terminou(True, dono))
        runtime.manter(_fim_e_volta(dono, anterior if isinstance(exc, Exception) else None))
        raise
    finally:
        _montando = False
        briefing.esquecer_ola()
    if speech.canceled(turn) and not data["segments"]:  # nada para continuar
        _skip = None
        _devolver_a_vez()
        music.encerrar(True)
        runtime.manter(telao.terminou(True, dono))
        runtime.manter(_emitir_fim(dono))
        return {"status": "canceled"}
    runtime.track(run_sequence(message, turn, data, max_history, music, dono, saudou=saudou, medida=medida))
    if speech.canceled(turn):
        return {"status": "canceled"}
    return {"status": "ok", "response": "", "cards": [], "source": "briefing", "briefing": data}


async def _fim_e_volta(dono: dict, anterior: Optional[dict[str, Any]]) -> None:
    """O novo não ficou pronto: sai da tela, e o que estava pausado volta a esperar (antes ele sumia calado)."""
    await _emitir_fim(dono)
    if anterior is None or _pausa is not None or _skip is not None or _passou_da_hora(anterior) or _com_gente():
        return
    anterior["motivo"] = "socorro" if anterior["motivo"] == "socorro" else "segurado"  # espera o senhor, sem repetir o anúncio
    await _emitir({**_evento_pauta(anterior["data"], anterior["so_pc"]), "volta": True}, anterior["dono"])
    _pausar(anterior)


async def _cumprimentar(ola: str, music: Music, turn: int) -> bool:
    await music.wait_pause()  # não fala por cima da música do senhor
    if speech.canceled(turn):
        return False
    return bool(await _say_or_skip(ola))
