"""Módulo de voz: sintetiza fala em português com edge-tts e reproduz com pygame.

Para a resposta começar a tocar mais cedo, o texto é dividido em frases: todas são
sintetizadas em paralelo e tocadas em ordem, assim que cada uma fica pronta.
Um lock garante que duas falas nunca toquem ao mesmo tempo.

Otimizações 4.2 (latência):
- a primeira parte é curta (corta numa vírgula se a primeira frase for longa), então o primeiro
  som sai antes enquanto o resto ainda é sintetizado;
- frases fixas (avisos, "só um minutinho") ficam num cache em disco e frases curtas repetidas num
  cache em memória, tocando sem nova síntese;
- a pausa entre partes caiu de 0,35 s para 0,2 s.
"""
import hashlib
import asyncio
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from collections import deque
from contextvars import ContextVar
from pathlib import Path
from typing import Awaitable, Callable, Optional

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

from core.lazy import LazyModule  # noqa: E402
from modules import servicos  # noqa: E402

# V9.4.1: o pygame (~1 s, bem mais com o disco frio) carrega na primeira fala ou no preload, não na subida
pygame = LazyModule("pygame")

# V4.4: o edge_tts (com o aiohttp) levava ~4 s só para importar e segurava a subida do servidor.
# Agora ele é carregado na primeira fala ou por preload() em segundo plano logo após o servidor subir.
_edge_tts = None


def _get_edge_tts():
    global _edge_tts
    if _edge_tts is None:
        import edge_tts

        _edge_tts = edge_tts
    return _edge_tts


async def preload() -> None:
    """Carrega o edge_tts numa thread, sem atrasar a subida do servidor."""
    try:
        await asyncio.to_thread(_get_edge_tts)
    except Exception:  # noqa: BLE001
        log.warning("Não foi possível pré-carregar o edge-tts.", exc_info=True)
    try:  # V9.4.1: o pygame também carrega aqui, depois que o servidor já está respondendo
        from core.lazy import warm

        await asyncio.to_thread(warm, pygame)
    except Exception:  # noqa: BLE001
        log.warning("Não foi possível pré-carregar o pygame.", exc_info=True)

from config import settings  # noqa: E402

log = logging.getLogger("jarvis.tts")

_playback_lock = asyncio.Lock()


def _clean_for_speech(text: str) -> str:
    """Remove marcações Markdown que a voz leria em voz alta (asteriscos, #, crases...)."""
    text = re.sub(r"[*_`#>]+", "", text)
    text = re.sub(r"\.{3,}|…", ",", text)  # V6.1: "Olá... tudo bem" soava arrastado; vira uma pausa curta
    text = re.sub(r",\s*,", ",", text)
    # V9.6.1: siglas soletradas ("IA" vira "I.A"; antes a voz lia "ia", do verbo ir). Só na voz: a tela recebe o
    # texto antes daqui. Fica neste ponto para valer no PC, na voz pré-gerada do briefing e no celular (/api/tts).
    from modules import pronuncia

    text = pronuncia.para_fala(text)
    return re.sub(r"\s+", " ", text).strip()


FIRST_CHUNK_MAX = 90  # caracteres: acima disso a primeira frase é cortada numa vírgula
PAUSE_BETWEEN_CHUNKS = 0.2


def _split_first(sentence: str) -> list[str]:
    """Corta uma primeira frase longa na primeira vírgula/ponto e vírgula depois de ~25 caracteres."""
    if len(sentence) <= FIRST_CHUNK_MAX:
        return [sentence]
    m = re.search(r"^(.{25,%d}?[,;:])\s+(.+)$" % FIRST_CHUNK_MAX, sentence)
    return [m.group(1), m.group(2)] if m else [sentence]


ONE_PIECE_MAX = 280  # V6.1: até aqui a fala vai inteira (entonação contínua, sem "recomeçar" a cada frase)


def _split_chunks(text: str, max_chunks: int = 4) -> list[str]:
    """V6.1: fala curta vai inteira; fala longa vai em blocos de frases inteiras (~240 caracteres).

    Antes a primeira frase saía sozinha (para começar mais rápido) e cada pedaço recomeçava a entonação,
    o que deixava a voz picotada e robótica.
    """
    for frase in _frases_ingles:  # V9.6.3: a frase em inglês sai num pedaço só dela, com outra voz
        if frase in text and frase != text:
            antes, depois = text.split(frase, 1)
            return [p.strip() for p in (antes, frase, depois) if speakable(p)]
    if len(text) <= ONE_PIECE_MAX:
        return [text] if text else []
    parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+", text) if p.strip()]
    chunks: list[str] = []
    for p in parts:
        if chunks and len(chunks[-1]) + 1 + len(p) <= 240:
            chunks[-1] = f"{chunks[-1]} {p}"
        else:
            chunks.append(p)
    if len(chunks) <= max_chunks:
        return chunks
    return chunks[: max_chunks - 1] + [" ".join(chunks[max_chunks - 1:])]


# ---- cache de frases fixas e repetidas --------------------------------------------------------
# Frases fixas do sistema (avisos, "só um minutinho") podem ser registradas com register_phrases():
# ficam em disco e tocam na hora até depois de reiniciar. Outras frases curtas só entram num cache
# em memória quando se repetem na mesma sessão, e nunca vão para o disco (podem ser pessoais).
CACHE_DIR = Path(tempfile.gettempdir()) / "jarvis_tts_cache"
CACHE_MAX_CHARS = 160
CACHE_MAX_FILES = 80  # V9.6.8: cabem também as frases do desbloqueio, nos volumes do dia e da noite
MEMORY_CACHE_MAX = 20
_preset_phrases: set[str] = set()
_seen_counts: dict[str, int] = {}
_memory_cache: dict[str, bytes] = {}


def register_phrases(phrases) -> None:
    """Marca frases fixas para o cache em disco (texto exatamente como será falado)."""
    for phrase in phrases:
        cleaned = _clean_for_speech(phrase)
        for chunk in _split_chunks(cleaned):
            _preset_phrases.add(chunk)


# V6.1: estilos de voz (Configurações › Voz). "natural" é o padrão: o mesmo Antonio, um pouco mais grave e
# mais calmo, como um mordomo. Quem definiu TTS_VOICE/TTS_RATE no .env continua com eles em "classica".
VOICE_STYLES = {
    "natural": {"label": "Natural (padrão)", "voice": None, "rate": "-4%", "pitch": "-3Hz"},
    "grave": {"label": "Grave", "voice": None, "rate": "-7%", "pitch": "-9Hz"},
    "classica": {"label": "Clássica (como antes)", "voice": None, "rate": None, "pitch": "+0Hz"},
    "thalita": {"label": "Thalita (feminina)", "voice": "pt-BR-ThalitaMultilingualNeural", "rate": "-2%", "pitch": "+0Hz"},
    "andrew": {"label": "Andrew (multilíngue)", "voice": "en-US-AndrewMultilingualNeural", "rate": "-3%", "pitch": "+0Hz"},
}


# V8.14: velocidade da narração do holograma (1x, 1,25x, 1,5x). Vale só para a fala pedida com ela: vive numa
# ContextVar, e a tarefa da fala (e da voz gerada antes) copia o valor de quem pediu.
SPEEDS = (1.0, 1.25, 1.5)
_speed_var: ContextVar[float] = ContextVar("jarvis_tts_speed", default=1.0)


def use_speed(speed) -> object:
    try:
        value = float(speed) if speed is not None else 1.0
    except (TypeError, ValueError):
        value = 1.0
    return _speed_var.set(value if value in SPEEDS else 1.0)


def reset_speed(token) -> None:
    _speed_var.reset(token)


def combine_rate(base: str, speed: float) -> str:
    """"-4%" a 1,25x vira "+21%" (o edge-tts aceita de -100% a +200%)."""
    m = re.fullmatch(r"\s*([+-]?\d+)\s*%\s*", str(base or "+0%"))
    pct = int(m.group(1)) if m else 0
    total = max(-50, min(200, pct + round((speed - 1.0) * 100)))
    return f"{total:+d}%"


# V9.6.3 (sussurro): o aviso crítico e o alarme saem no volume normal mesmo com o JARVIS falando baixo. ContextVar, como a
# velocidade: a tarefa da fala copia o valor de quem pediu.
_alto_var: ContextVar[bool] = ContextVar("jarvis_tts_alto", default=False)


def falar_alto(ligar: bool = True) -> object:
    return _alto_var.set(bool(ligar))


def reset_alto(token) -> None:
    _alto_var.reset(token)


def alto() -> bool:
    return _alto_var.get()


def voice_params() -> tuple[str, str, str]:
    """(voz, velocidade, tom) do estilo escolhido nas preferências."""
    all_prefs: dict = {}
    try:
        from modules import prefs

        all_prefs = prefs._load()
        style = VOICE_STYLES.get(all_prefs.get("voice_style") or "natural") or VOICE_STYLES["natural"]
    except Exception:  # noqa: BLE001
        style = VOICE_STYLES["natural"]
    rate = style["rate"] or settings.TTS_RATE
    pitch = style["pitch"]
    speed = _speed_var.get()
    # V9.6.3: Modo Fã ligado = voz mais grave e lenta (o "tom ameaçador" do tema Doomsday)
    try:
        from modules import modo_fa

        shift = modo_fa.voice_shift(all_prefs)
    except Exception:  # noqa: BLE001
        log.exception("voz sombria do Modo Fã")
        shift = None
    if shift:
        speed = speed * shift[0]
        pitch = combine_pitch(pitch, shift[1])
    if speed != 1.0:
        rate = combine_rate(rate, speed)
    return (style["voice"] or settings.TTS_VOICE, rate, pitch)


# V9.6.3 (treinador de inglês): a frase marcada sai numa voz que fala inglês e português. A voz do JARVIS lê inglês como se
# fosse português. Só o pedaço que tem a frase muda de voz.
VOZ_INGLES = "en-US-AndrewMultilingualNeural"
_frases_ingles: deque[str] = deque(maxlen=12)


def marcar_ingles(frase: str) -> None:
    frase = _clean_for_speech(frase)  # como ela chega à voz
    if frase and frase not in _frases_ingles:
        _frases_ingles.append(frase)


def voz_do_texto(text: str) -> tuple[str, str, str]:
    voice, rate, pitch = voice_params()
    return (VOZ_INGLES if any(f in text for f in _frases_ingles) else voice), rate, pitch


def combine_pitch(base: str, delta_hz: int) -> str:
    """"-3Hz" com -10 vira "-13Hz" (limitado a ±40 Hz, para a voz não ficar caricata)."""
    m = re.fullmatch(r"\s*([+-]?\d+)\s*Hz\s*", str(base or "+0Hz"))
    hz = int(m.group(1)) if m else 0
    total = max(-40, min(40, hz + int(delta_hz)))
    return f"{total:+d}Hz"


def _cache_key(text: str, volume: str) -> str:
    voice, rate, pitch = voz_do_texto(text)
    return hashlib.sha1(f"{voice}|{rate}|{pitch}|{volume}|{text}".encode("utf-8")).hexdigest()


def _trim_disk_cache() -> None:
    try:
        files = sorted(CACHE_DIR.glob("*.mp3"), key=lambda p: p.stat().st_mtime)
        for old in files[:-CACHE_MAX_FILES]:
            old.unlink(missing_ok=True)
    except OSError:
        log.debug("Não foi possível limpar o cache de voz.")


def _from_cache(text: str, volume: str, path: str) -> bool:
    key = _cache_key(text, volume)
    if key in _memory_cache:
        Path(path).write_bytes(_memory_cache[key])
        return True
    disk = CACHE_DIR / f"{key}.mp3"
    if text in _preset_phrases and disk.exists() and disk.stat().st_size > 0:
        shutil.copyfile(disk, path)
        return True
    return False


def _to_cache(text: str, volume: str, path: str) -> None:
    if len(text) > CACHE_MAX_CHARS:
        return
    try:
        data = Path(path).read_bytes()
    except OSError:
        return
    if not data:
        return
    key = _cache_key(text, volume)
    if text in _preset_phrases:
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            (CACHE_DIR / f"{key}.mp3").write_bytes(data)
            _trim_disk_cache()
        except OSError:
            log.debug("Não foi possível guardar a frase no cache de voz.")
        return
    _seen_counts[key] = _seen_counts.get(key, 0) + 1
    if _seen_counts[key] >= 2:
        if len(_memory_cache) >= MEMORY_CACHE_MAX:
            _memory_cache.pop(next(iter(_memory_cache)))
        _memory_cache[key] = data
    if len(_seen_counts) > 500:
        _seen_counts.clear()


_mixer_device: Optional[str] = None  # V6.5.8: aparelho em que o mixer foi aberto ("" = padrão)


def _ensure_mixer() -> None:
    """Abre (ou reabre) o som na caixa escolhida no botão de áudio do bloqueio."""
    global _mixer_device
    try:
        from modules import prefs

        wanted = prefs.get_all().get("audio_output_device") or ""
    except Exception:  # noqa: BLE001
        wanted = ""
    if pygame.mixer.get_init() and wanted == (_mixer_device or ""):
        return
    if pygame.mixer.get_init():
        pygame.mixer.quit()
    try:
        pygame.mixer.init(devicename=wanted) if wanted else pygame.mixer.init()
        _mixer_device = wanted
    except pygame.error:
        log.warning("Saída de áudio %r indisponível; usando a padrão.", wanted)
        pygame.mixer.init()
        _mixer_device = ""


def _play_audio_blocking(path: str) -> None:
    """Toca o arquivo de áudio e só retorna quando terminar (rodar em thread)."""
    _ensure_mixer()
    pygame.mixer.music.load(path)
    pygame.mixer.music.play()
    clock = pygame.time.Clock()
    while pygame.mixer.music.get_busy():
        clock.tick(15)
    pygame.mixer.music.unload()  # libera o arquivo (necessário para apagá-lo no Windows)


# V9.6.3 (interromper falando): cada corte muda o número, e a fala em andamento vê que não deve tocar os próximos pedaços.
# Antes, stop_playback parava só o pedaço que tocava: num aviso com várias frases, a próxima começava em seguida.
_corte = 0


# V9.6.3 (eco): quando o nome "Jarvis" sai (ou vai sair) da caixa de som. O ouvido só desconfia da própria voz perto desses
# instantes; antes, uma resposta com o nome em qualquer ponto não podia ser interrompida nunca.
_NOME = re.compile(r"\b(?:jarvis|jarbas)\b", re.I)
_nomes_no_ar: list[tuple[float, float]] = []  # (de, até), em time.monotonic()
ECO_ANTES_S, ECO_DEPOIS_S = 0.7, 2.5  # o ouvido só avisa quando a palavra (e a pausa depois dela) acabou


def _duracao(path: str) -> float:
    """Quanto o áudio dura (WAV da voz do Windows, ou o MP3 de 48 kbit/s da Microsoft)."""
    try:
        with open(path, "rb") as f:
            wav = f.read(4) == b"RIFF"
        if wav:
            with wave.open(path, "rb") as w:
                return w.getnframes() / float(w.getframerate() or 1)
        return os.path.getsize(path) * 8 / 48000
    except (OSError, EOFError, wave.Error):
        return 0.0


def marcar_nomes(texto: str, dur: float, agora: float) -> None:
    """Um pedaço da fala vai tocar: calcula em que segundo ele diz o nome (pela posição no texto)."""
    _nomes_no_ar[:] = [n for n in _nomes_no_ar if n[1] >= agora]
    folga = 0.1 * dur  # a posição é uma estimativa: quanto mais longo o pedaço, maior o erro possível
    for m in _NOME.finditer(texto):
        t = agora + dur * m.start() / max(1, len(texto))
        _nomes_no_ar.append((t - ECO_ANTES_S - folga, t + ECO_DEPOIS_S + folga))


def nome_no_ar(agora: float | None = None) -> bool:
    agora = time.monotonic() if agora is None else agora
    return any(de <= agora <= ate for de, ate in _nomes_no_ar)


def cortar_fala() -> None:
    global _corte
    _corte += 1
    agora = time.monotonic()
    _nomes_no_ar[:] = [n for n in _nomes_no_ar if n[0] <= agora]  # o que não chegou a tocar não faz eco
    stop_playback()


def stop_playback() -> None:
    """Corta na hora o áudio que estiver tocando (usado pelo botão Cancelar)."""
    try:
        if pygame.mixer.get_init():
            pygame.mixer.music.stop()
    except pygame.error:
        log.debug("Não foi possível parar o áudio.")


# Permite ao main baixar o volume da voz (ex.: modo noturno da tela de bloqueio). Formato edge-tts: "+0%", "-35%".
volume_provider = None


def _current_volume() -> str:
    try:
        return volume_provider() if volume_provider else "+0%"
    except Exception:  # noqa: BLE001
        return "+0%"


ADIANTAR_DE_NOVO_S = (60.0, 600.0)  # logo depois de ligar o PC a rede ainda pode estar chegando


async def adiantar(frases, espera: float = 20.0, volumes=("+0%",)) -> int:
    """V9.6.8: grava já, uma por vez, as frases fixas que ainda não estão no disco. A primeira vez de cada saudação levava
    1 a 2 segundos: a central já estava aberta e a voz chegava atrasada. Devolve quantas gravou.

    `volumes`: todos em que elas podem ser ditas (o volume faz parte da gravação). A que falha não impede as outras e é tentada de novo."""
    await asyncio.sleep(espera)  # a subida do JARVIS vem primeiro
    feitas = 0
    faltam = [(f, v) for v in dict.fromkeys(volumes) for f in map(_clean_for_speech, frases) if speakable(f)]
    for depois in (*ADIANTAR_DE_NOVO_S, None):
        falhou = []
        for fala, volume in faltam:
            if (CACHE_DIR / f"{_cache_key(fala, volume)}.mp3").exists():
                continue
            fd, tmp = tempfile.mkstemp(suffix=".mp3", prefix="jarvis_")
            os.close(fd)
            try:  # direto na voz de sempre: a reserva do Windows não vai para o cache
                await asyncio.wait_for(_synthesize_remote(fala, tmp, volume), timeout=30)
                _to_cache(fala, volume, tmp)
                feitas += 1
            except Exception as exc:  # noqa: BLE001 - sem internet: fica para depois, ou para a hora de falar
                log.info("Uma saudação do desbloqueio não foi adiantada (%s).", str(exc)[:80] or type(exc).__name__)
                falhou.append((fala, volume))
            finally:
                Path(tmp).unlink(missing_ok=True)
        faltam = falhou
        if not faltam or depois is None:
            break
        await asyncio.sleep(depois)
    if faltam:
        log.warning("%d saudações do desbloqueio ficaram sem gravar; saem na hora de falar.", len(faltam))
    return feitas


async def _synthesize(text: str, path: str) -> None:
    volume = _current_volume()
    if _from_cache(text, volume, path):
        return
    from modules import rede

    if rede.fora_recente() and await asyncio.to_thread(synthesize_offline, text, path, volume):
        return  # V9.6.3: sabidamente sem internet: nem tenta a voz da Microsoft (a resposta saía mais tarde)
    task = _prefetched.pop(_cache_key(text, volume), None)
    if task is not None:  # V6.5.1: já estava sendo gerada antes (briefing): só espera terminar
        try:
            data = await task
            if data:
                Path(path).write_bytes(data)
                return
        except Exception:  # noqa: BLE001 - a geração adiantada falhou: gera agora, como antes
            log.debug("Voz adiantada falhou; gerando de novo.")
    try:
        await _synthesize_remote(text, path, volume)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - V8.1.5: a voz da Microsoft falhou: fala com a voz do Windows
        if not await asyncio.to_thread(synthesize_offline, text, path, volume):
            raise
        log.warning("Voz da Microsoft indisponível (%s); falei com a voz do Windows.", str(exc)[:80])
        return  # não guarda no cache: na próxima, tenta a voz normal de novo
    _to_cache(text, volume, path)


# V8.1.5: VOZ RESERVA. Quando a voz da Microsoft (edge-tts, pela internet) não responde, o JARVIS fala com a
# voz do próprio Windows (System.Speech, sem internet). O texto vai pela entrada padrão (nunca na linha de
# comando) e o arquivo sai em WAV (o pygame reconhece pelo cabeçalho).
_OFFLINE_PS = (
    "Add-Type -AssemblyName System.Speech;"
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
    "$v = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like 'pt-*' } | Select-Object -First 1;"
    "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) };"
    "$s.Rate = 1; $s.Volume = [int]$env:JARVIS_TTS_VOL;"
    "$s.SetOutputToWaveFile($env:JARVIS_TTS_OUT);"
    "$s.Speak([Console]::In.ReadToEnd());"
    "$s.Dispose()"
)


def _volume_sapi(volume: str) -> int:
    """"-50%" (edge-tts) vira 50 na voz do Windows (0 a 100)."""
    m = re.fullmatch(r"([+-]?\d+)%", volume or "")
    return max(10, min(100, 100 + int(m.group(1)))) if m else 100


def synthesize_offline(text: str, path: str, volume: str = "+0%") -> bool:
    """Gera a fala com a voz do Windows. Devolve False fora do Windows ou se falhar."""
    if sys.platform != "win32" or not (text or "").strip():
        return False
    try:
        env = {**os.environ, "JARVIS_TTS_OUT": str(path), "JARVIS_TTS_VOL": str(_volume_sapi(volume))}
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        r = subprocess.run(  # noqa: S603,S607 - comando fixo; o texto entra pela stdin
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _OFFLINE_PS],
            input=text.encode("utf-8"), env=env, capture_output=True, timeout=60, creationflags=flags,
        )
        return r.returncode == 0 and Path(path).exists() and Path(path).stat().st_size > 1000
    except Exception as exc:  # noqa: BLE001
        log.info("Voz do Windows também falhou: %s", exc)
        return False


# ---- V6.5.1: voz adiantada ------------------------------------------------------------------
# No briefing, cada parte só começava a ser gerada quando chegava a vez dela: o card entrava e a voz
# demorava (pior nas notícias, as falas mais longas). Agora todas as partes começam a ser geradas no
# início (no máximo 3 de cada vez) e cada fala só espera o que faltar.
_prefetched: dict[str, "asyncio.Task[bytes]"] = {}
_PREFETCH_MAX = 24
_prefetch_slots: Optional[asyncio.Semaphore] = None


async def _render_bytes(text: str, volume: str) -> bytes:
    global _prefetch_slots
    if _prefetch_slots is None:
        _prefetch_slots = asyncio.Semaphore(3)
    async with _prefetch_slots:
        fd, path = tempfile.mkstemp(suffix=".mp3", prefix="jarvis_pre_")
        os.close(fd)
        try:
            await _synthesize_remote(text, path, volume)
            return Path(path).read_bytes()
        finally:
            try:
                os.remove(path)
            except OSError:
                pass


def prefetch(texts, whole: bool = False) -> int:
    """Começa a gerar a voz destes textos já. whole=False: nos mesmos pedaços que a caixa do PC toca;
    whole=True: o texto inteiro, como o celular pede em /api/tts. Devolve quantos pedidos começaram."""
    volume = _current_volume()
    started = 0
    for text in texts:
        speech = _clean_for_speech(text or "")
        if not speech:
            continue
        for piece in ([speech[:1500]] if whole else _split_chunks(speech)):
            if not speakable(piece):
                continue
            key = _cache_key(piece, volume)
            if key in _prefetched or key in _memory_cache:
                continue
            while len(_prefetched) >= _PREFETCH_MAX:
                old = _prefetched.pop(next(iter(_prefetched)))
                old.cancel()
            _prefetched[key] = asyncio.create_task(_render_bytes(piece, volume))
            started += 1
    return started


def clear_prefetch() -> None:
    for task in _prefetched.values():
        task.cancel()
    _prefetched.clear()


# V7.4.2: o serviço de voz da Microsoft às vezes responde "No audio was received" (instabilidade dele ou
# muitas falas pedidas juntas, como no holograma). Antes isso virava "Falha na voz" na tela; agora tenta de
# novo (até 2 vezes, com uma pausa curta) antes de desistir.
RETRY_DELAYS = (0.6, 1.5)
_SPEAKABLE = re.compile(r"[0-9A-Za-zÀ-ÿ]")


def speakable(text: str) -> bool:
    """Tem algo para falar? (pedaço só com emoji ou pontuação faz a Microsoft responder sem áudio)"""
    return bool(_SPEAKABLE.search(text or ""))


async def _synthesize_remote(text: str, path: str, volume: str) -> None:
    edge_tts = _get_edge_tts() if _edge_tts is not None else await asyncio.to_thread(_get_edge_tts)
    voice, rate, pitch = voz_do_texto(text)
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            await edge_tts.Communicate(text, voice, rate=rate, volume=volume, pitch=pitch).save(path)
            if Path(path).stat().st_size > 0:
                servicos.anotar("voz")
                return
            raise RuntimeError("áudio vazio")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            if attempt >= len(RETRY_DELAYS):
                servicos.anotar("voz", exc)  # V9.6.3: o autodiagnóstico diz que estou com a voz reserva
                raise
            log.info("Voz sem resposta (%s); tentando de novo.", str(exc)[:80])
            await asyncio.sleep(RETRY_DELAYS[attempt])


async def render_file(text: str, path: str, volume: str = "+0%") -> str:
    """V9.6.2: grava a fala num arquivo para tocar depois (a despedida do desligamento, quando a rede pode já ter
    caído). Volume fixo (não o da noite) e, sem a voz da Microsoft, a do Windows. Devolve "voz" ou "reserva"."""
    try:
        await _synthesize_remote(text, path, volume)
        return "voz"
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - cai na voz do Windows; se ela também falhar, quem chamou fica sabendo
        if not await asyncio.to_thread(synthesize_offline, text, path, volume):
            raise
        log.warning("Voz da Microsoft indisponível ao preparar um áudio (%s); usei a voz do Windows.", str(exc)[:80])
        return "reserva"


async def generate_and_play_speech(
    text: str,
    on_playback_start: Optional[Callable[[], Awaitable[None]]] = None,
) -> None:
    """Gera e toca a voz. on_playback_start é chamado logo antes do primeiro som."""
    speech = _clean_for_speech(text)
    if not speech:
        return

    chunks = [c for c in _split_chunks(speech) if speakable(c)]  # V7.4.2
    if not chunks:
        return
    paths: list[str] = []
    for _ in chunks:
        fd, p = tempfile.mkstemp(suffix=".mp3", prefix="jarvis_")
        os.close(fd)
        paths.append(p)

    corte = _corte
    # Começa a sintetizar tudo já (inclusive enquanto outra fala ainda toca).
    tasks = [asyncio.create_task(_synthesize(c, p)) for c, p in zip(chunks, paths)]
    try:
        async with _playback_lock:
            started = False
            for task, path, trecho in zip(tasks, paths, chunks):
                await task
                if corte != _corte:  # V9.6.3: "Jarvis" no meio da fala: os pedaços que faltam não tocam
                    break
                if not started:
                    started = True
                    if on_playback_start:
                        await on_playback_start()
                marcar_nomes(trecho, await asyncio.to_thread(_duracao, path), time.monotonic())
                await asyncio.to_thread(_play_audio_blocking, path)
                if path != paths[-1]:
                    await asyncio.sleep(PAUSE_BETWEEN_CHUNKS)
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for p in paths:
            try:
                os.remove(p)
            except OSError:
                log.debug("Não foi possível apagar %s", p)
