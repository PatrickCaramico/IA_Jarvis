"""Ouvido offline do JARVIS (V6.3): "Jarvis, que horas são?" com o navegador FECHADO.

Roda em segundo plano (o Iniciar-JARVIS.bat abre com pythonw.exe quando o modelo existe).
Reconhecimento 100% local com o Vosk (modelo pt-BR pequeno em %USERPROFILE%\\.jarvis-voice);
nada de áudio sai do PC e nada é gravado em disco.

Como funciona:
    1. dois reconhecedores ouvem o mesmo áudio: um só com a gramática ["jarvis", "jarbas"]
       (acorda), outro com o modelo completo e o horário de cada palavra (o pedido);
    2. quando a frase tem a palavra de ativação, o pedido é o que foi dito DEPOIS dela
       ("jarvis que horas são" -> "que horas são"); se não disse nada depois, bipa e
       ouve a próxima frase como pedido (até 8 s);
    3. o pedido vai para http://127.0.0.1:8000/api/chat e a resposta sai pela caixa do PC.

V9.6.2 (palavra de ativação, modo "palavra" do microfone — o novo padrão):
    - só a gramática pequena roda o tempo todo ("jarvis", "ei jarvis", "jarvis tá aí"...): gasta pouca CPU;
    - ao ouvir "Jarvis" com confiança (sensibilidade nas Configurações), o modelo completo transcreve SÓ aquela
      frase: "Jarvis, que horas são?" vira o pedido na hora; "Jarvis" ou "Jarvis, tá aí?" faz o JARVIS responder
      ("Às ordens, senhor.") e abre o microfone para o pedido, que fecha sozinho após 8 s de silêncio;
    - V9.6.3: "Jarvis" no meio da fala dele cala na hora e abre o microfone ("Jarvis... não, o outro");
    - vale com a central aberta ou bloqueada (o microfone do navegador fica fechado nesse modo);
    - pausa em reunião, jogo ou gravação quando o senhor liga isso; "Jarvis, para de ouvir" volta ao botão.

Fica quieto quando:
    - a central está aberta numa aba do PC (o reconhecimento da página já atende);
    - o JARVIS está falando (não ouve a própria voz);
    - a preferência "voice_listener_enabled" está desligada.

Uso (na pasta do projeto):
    python scripts/voice_listener.py --test      # mostra o que ouviu, não envia nada
    python scripts/voice_listener.py             # modo normal
    python scripts/voice_listener.py --test --palavra   # V9.6.2: testa a palavra "Jarvis" (mostra a confiança)
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import queue
import re
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
LOG_PATH = ROOT / "logs" / "ouvido.log"
PID_PATH = ROOT / "logs" / "ouvido.pid"
BACKEND = "http://127.0.0.1:8000"
MODEL_DIR = Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".jarvis-voice" / "vosk-model-small-pt-0.3"
SAMPLE_RATE = 16000
WAKE_WORDS = ("jarvis", "jarbas")
FOLLOW_UP_SECONDS = 8.0
STATE_EVERY_SECONDS = 2.0
# V8.11: "Jarvis, para" corta a fala/resposta na hora, mesmo com o ouvido "fechado" porque o JARVIS fala.
# Só frases inteiras desta lista (gramática fechada do Vosk): a voz do próprio JARVIS não dispara à toa.
STOP_PHRASES = (
    "jarvis para", "jarvis pare", "jarvis parar", "jarvis cancela", "jarvis cancelar", "jarvis silencio",
    "jarvis chega", "jarvis cala a boca", "jarbas para", "jarbas pare", "jarbas cancela", "jarbas chega",
)
SEND_TIMEOUT_S = 120
# V9.6.2: modo "palavra". Frases da gramática pequena (o resto vira [unk]); a confiança mínima vem do backend.
MIC_MODES = ("botao", "palavra", "sempre")
# O modelo pequeno pt-BR não tem "jarvis" no vocabulário (o Vosk ignora a palavra): é como "jarbas" que ele ouve o
# nome. "jarvis" fica na lista para um modelo maior que tenha a palavra.
WAKE_PHRASES = ("jarvis", "jarbas", "ei jarbas", "jarbas ta ai", "jarbas voce esta ai", "jarbas voce ta ai")
WAKE_SILENCE_SECONDS = 8.0
WAKE_MIN_CONF = 0.7
UTTERANCE_MAX_SECONDS = 12.0  # frase mais longa que isso (música, TV) é descartada sem transcrever
PHRASE_MAX_SECONDS = 10.0  # depois do "Jarvis", a frase do pedido não passa disso
_PRESENCE_WORDS = {"ta", "ai", "voce", "esta"}

log = logging.getLogger("jarvis.ouvido")


# ------------------------------------------------------------------ partes puras (testadas)
def _para_o_log(command: str) -> str:
    """V9.6.3: o que foi dito não fica escrito no registro, que qualquer pessoa do PC abre. O ouvido não sabe o que é
    pessoal (uma surpresa, uma senha recusada, um remédio), então nenhum pedido vai com o texto: só quantas palavras."""
    n = len(command.split())
    return f"({n} palavra{'s' if n != 1 else ''})"


def _norm(word: str) -> str:
    word = unicodedata.normalize("NFKD", word.lower())
    return "".join(c for c in word if not unicodedata.combining(c))


def wake_end(grammar_words: list[dict]) -> Optional[float]:
    """Fim (em segundos) da última palavra de ativação reconhecida pela gramática, ou None."""
    end = None
    for w in grammar_words or []:
        if _norm(str(w.get("word", ""))) in WAKE_WORDS:
            end = float(w.get("end", 0.0))
    return end


def command_after(full_words: list[dict], wake_at: float) -> str:
    """Palavras do reconhecedor completo que começam depois da ativação ("já visto que horas são"
    com a ativação até 0,6 s -> "que horas são"). Tolera 0,15 s de sobreposição."""
    words = [w for w in full_words or [] if float(w.get("start", 0.0)) >= wake_at - 0.15]
    # o fim de "jar-VIS" às vezes vira uma palavrinha logo depois da ativação ("já DIZ", "já SE")
    if words and float(words[0].get("start", 0.0)) < wake_at + 0.2 and _norm(str(words[0].get("word", ""))) in _TAIL_GHOSTS:
        words = words[1:]
    text = " ".join(str(w.get("word", "")) for w in words if w.get("word") and w.get("word") != "[unk]")
    return clean_command(text)


_TAIL_GHOSTS = {"se", "diz", "vis", "bis", "vez", "ves", "vi", "is"}


def clean_command(text: str) -> str:
    """Tira sobras da ativação no começo ("jarvis", "jarbas", "já", "visto") e espaços."""
    words = text.split()
    leftovers = set(WAKE_WORDS) | {"ja", "visto", "vis", "jar", "bas"}
    while words and _norm(words[0]) in leftovers:
        words.pop(0)
    return re.sub(r"\s+", " ", " ".join(words)).strip()


def wake_hit(grammar_words: list[dict], min_conf: float = WAKE_MIN_CONF) -> Optional[float]:
    """V9.6.2: fim da palavra "Jarvis" ouvida COM confiança suficiente (a gramática força tudo a parecer "jarvis";
    a confiança separa o chamado de verdade da TV ou da música). None = não chamou."""
    end = None
    for w in grammar_words or []:
        if _norm(str(w.get("word", ""))) in WAKE_WORDS and float(w.get("conf", 1.0)) >= min_conf:
            end = float(w.get("end", 0.0))
    return end


# "Jarvis, tá aí?", "você está aí?", "tá me ouvindo?": é só chamar, não é pedido
_PRESENCE = re.compile(r"^(?:(?:ei|oi|ola)\s+)?(?:(?:voce\s+)?(?:ta|esta)\s+(?:ai|acordado|me\s+ouvindo|on|online)"
                       r"(?:\s+(?:jarvis|jarbas))?|acorda|oi|ola|ei)?$")


def strip_presence(command: str) -> str:
    """V9.6.2: "tá aí", "você está aí" = só chamou (vazio); o resto é o pedido como veio."""
    norm = " ".join(_norm(w) for w in (command or "").split())
    norm = re.sub(r"[?!.,]", "", norm).strip()
    return "" if _PRESENCE.fullmatch(norm) else (command or "").strip()


def grammar_presence(grammar_words: list[dict]) -> bool:
    """V9.6.2: a gramática ouviu "Jarvis, tá aí?" / "você está aí?" (só chamou)? O modelo completo às vezes transcreve
    o "tá aí" como outra palavra ("cai"); a gramática, que só conhece essas palavras, é mais confiável aqui."""
    tail: list[str] = []
    for w in grammar_words or []:
        word = _norm(str(w.get("word", "")))
        if word in WAKE_WORDS:
            tail = []
        elif word != "[unk]":
            tail.append(word)
        else:
            return False  # tem mais coisa dita: é um pedido
    return bool(tail) and all(t in _PRESENCE_WORDS for t in tail)


def split_request(full_words: list[dict], wake_at: float) -> str:
    """V9.6.2: o pedido que veio junto com o "Jarvis" ("Jarvis, que horas são?" -> "que horas são"); vazio = só chamou."""
    return strip_presence(command_after(full_words, wake_at))


def mic_mode(wake_state: Optional[dict], prefs: Optional[dict], last: str = "botao") -> str:
    """V9.6.2: o modo do microfone. Backend novo diz em /api/voice/wake/state; backend antigo só tem o
    mic_push_to_talk (botão ou sempre). Sem resposta: o último conhecido (começa no botão: microfone fechado)."""
    if isinstance(wake_state, dict) and wake_state.get("mode") in MIC_MODES:
        return wake_state["mode"]
    if isinstance(prefs, dict):
        return "botao" if push_to_talk(prefs, last != "sempre") else "sempre"
    return last


def should_listen_wake(health: Optional[dict], enabled: bool, wake_state: Optional[dict]) -> bool:
    """V9.6.2: no modo "palavra" o ouvido escuta mesmo com a central aberta (o microfone do navegador fica fechado),
    mas não enquanto o JARVIS fala e nem em reunião/jogo/gravação (quando o senhor liga a pausa)."""
    if not enabled or not health or health.get("status") not in ("ok", "online") or health.get("speaking"):
        return False
    return not (isinstance(wake_state, dict) and wake_state.get("paused"))


class WakeWindow:
    """V9.6.2: o microfone aberto depois do "Jarvis". Fecha sozinho após `silence` s sem ninguém falar; enquanto o
    JARVIS responde "Às ordens, senhor." o prazo fica parado (`hold`) e só começa a contar quando ele se cala."""

    def __init__(self, now: float, silence: float = WAKE_SILENCE_SECONDS) -> None:
        self.silence = float(silence)
        self.last = now

    def hold(self, now: float) -> None:
        self.last = now

    def voice(self, now: float) -> None:
        self.last = now

    def expired(self, now: float) -> bool:
        return now - self.last >= self.silence


class Utterance:
    """V9.6.2: o áudio da frase atual (desde o último fim de frase da gramática). Só fica na memória e só é
    transcrito pelo modelo completo quando a frase tem "Jarvis"; frase longa demais (música, TV) é descartada."""

    def __init__(self, max_seconds: float = UTTERANCE_MAX_SECONDS, rate: int = SAMPLE_RATE) -> None:
        self.max_bytes = int(max_seconds * rate * 2)  # 16 bits por amostra
        self.chunks: list[bytes] = []
        self.size = 0

    def add(self, chunk: bytes) -> bool:
        """Guarda o pedaço; devolve False quando a frase passou do limite (aí é para recomeçar)."""
        self.chunks.append(chunk)
        self.size += len(chunk)
        return self.size <= self.max_bytes

    def data(self) -> bytes:
        return b"".join(self.chunks)

    def clear(self) -> None:
        self.chunks, self.size = [], 0


class WakeSpotter:
    """V9.6.2 (palavra com música): acha o "Jarvis" sem depender do fim da frase.

    Antes a gramática só decidia quando o Vosk fechava a frase, e isso pedia silêncio: com música a frase nunca
    fechava, passava de 12 s e era jogada fora SEM ser conferida (o "Jarvis" no meio da música sumia). E no silêncio o
    Vosk fecha uma frase vazia a cada 5 s; quando o corte caía no começo do "Jarvis", a palavra era perdida.

    Agora: (1) a frase é cortada no máximo a cada `max_s` e o reconhecedor novo recebe de novo o último `preroll_s`
    de áudio (sobreposição: nenhum "Jarvis" fica partido entre dois cortes); (2) quando o parcial já mostra a palavra
    completa (terminou há `settle_s`), decide na hora, sem esperar a frase acabar; (3) a mesma palavra vista nas duas
    pontas da sobreposição conta uma vez só. `new_rec` cria o reconhecedor da gramática (SetWords ligado)."""

    def __init__(self, new_rec, rate: int = SAMPLE_RATE, max_s: float = 4.0, preroll_s: float = 1.0,
                 settle_s: float = 0.5) -> None:
        self._new_rec = new_rec
        self.rate = rate
        self.max_bytes = int(max_s * rate * 2)
        self.preroll_bytes = int(preroll_s * rate * 2)
        self.settle_s = settle_s
        self.last_hit_end = -1.0  # fim (absoluto, em segundos) do último "Jarvis" aceito
        self.weak: list[float] = []  # confianças de um "Jarvis" fraco demais (o --test mostra)
        # V9.6.2 (09/12): com música, o mínimo sobe para 0,9 e o "Jarvis" falado normalmente ficava abaixo: o senhor
        # chamava e nada. Agora um "Jarvis" que passaria SEM música (`relaxed`) e não passou fica guardado; se outro
        # vier em até `again_s`, os dois juntos valem (quem chama de novo é gente; a TV raramente diz "Jarvis" duas vezes).
        self.again_s = 5.0
        self.near_end = -100.0  # fim (absoluto) do último "Jarvis" quase aceito
        self.near: list[float] = []  # confianças dos quase aceitos (o ouvido anota no log)
        self.reset(0.0)

    def reset(self, start: float, preroll: bytes = b"") -> None:
        """Reconhecedor novo a partir de `start` (segundos absolutos), já com o `preroll` ouvido."""
        self.rec = self._new_rec()
        if hasattr(self.rec, "SetPartialWords"):
            self.rec.SetPartialWords(True)
        self.start = start - len(preroll) / 2 / self.rate
        self.buf = bytearray()
        if preroll:
            self.buf += preroll
            self.rec.AcceptWaveform(bytes(preroll))  # fim de frase aqui é raro e não importa: a decisão vem depois

    def restart(self) -> None:
        """Recomeça do ponto atual, sem sobreposição (o áudio de agora em diante é outra coisa)."""
        self.reset(self.start + self.elapsed)

    @property
    def elapsed(self) -> float:
        return len(self.buf) / 2 / self.rate

    def feed(self, chunk: bytes, min_conf: float, relaxed: Optional[float] = None) -> Optional[dict]:
        """Ouve um pedaço. Devolve o "Jarvis" aceito ({"at", "conf", "words", "pcm"}; `at` = fim da palavra em
        segundos desde o começo de `pcm`) ou None. `relaxed` (V9.6.2): mínimo para o "Jarvis" repetido."""
        self.buf += chunk
        if self.rec.AcceptWaveform(chunk):
            return self._decide(json.loads(self.rec.Result()).get("result", []), min_conf, relaxed)
        if len(self.buf) >= self.max_bytes:  # música ou conversa sem fim: confere o que ouviu e recomeça
            return self._decide(json.loads(self.rec.FinalResult()).get("result", []), min_conf, relaxed)
        partial = json.loads(self.rec.PartialResult()).get("partial_result", [])
        if any(_norm(str(w.get("word", ""))) in WAKE_WORDS and float(w.get("end", 0.0)) <= self.elapsed - self.settle_s
               and self._new_word(w) for w in partial):
            return self._decide(json.loads(self.rec.FinalResult()).get("result", []), min_conf, relaxed)
        return None

    def _new_word(self, word: dict) -> bool:
        """A palavra não é a mesma do último "Jarvis" aceito (vista de novo na sobreposição)?"""
        return self.start + float(word.get("end", 0.0)) > self.last_hit_end + 0.3

    def _decide(self, words: list[dict], min_conf: float, relaxed: Optional[float] = None) -> Optional[dict]:
        pcm, start = bytes(self.buf), self.start
        fresh = [w for w in words or [] if self._new_word(w)]
        at = wake_hit(fresh, min_conf)
        if at is None and relaxed is not None and relaxed < min_conf:
            near = wake_hit(fresh, relaxed)
            if near is not None:
                gap = start + near - self.near_end
                if 0.3 < gap <= self.again_s:
                    at, min_conf = near, relaxed  # segunda chamada logo depois da primeira: vale
                elif gap > self.again_s:  # (gap <= 0,3 = a mesma palavra vista de novo na sobreposição)
                    self.near_end = start + near
                    self.near.append(max(round(float(w.get("conf", 0.0)), 2) for w in fresh
                                         if _norm(str(w.get("word", ""))) in WAKE_WORDS))
        if at is None:
            self.weak = [round(float(w.get("conf", 0.0)), 2) for w in fresh
                         if _norm(str(w.get("word", ""))) in WAKE_WORDS]
            # recomeça com a sobreposição (o começo de um "Jarvis" cortado agora é ouvido de novo)
            self.reset(start + len(pcm) / 2 / self.rate, pcm[-self.preroll_bytes:] if self.preroll_bytes else b"")
            return None
        self.last_hit_end = start + at
        self.near_end = -100.0
        conf = max((float(w.get("conf", 1.0)) for w in fresh if _norm(str(w.get("word", ""))) in WAKE_WORDS
                    and float(w.get("conf", 1.0)) >= min_conf), default=1.0)
        # quem chamou cuida do resto da frase (o pedido): o próximo reconhecedor começa do zero, sem sobreposição
        self.reset(start + len(pcm) / 2 / self.rate)
        return {"at": at, "conf": conf, "words": fresh, "pcm": pcm}


def should_listen(health: Optional[dict], status: Optional[dict], enabled: bool) -> bool:
    """O ouvido só atende com o backend no ar, a preferência ligada, o JARVIS calado
    e NENHUMA aba da central aberta no PC (celulares não contam)."""
    if not enabled or not health or health.get("status") not in ("ok", "online"):
        return False
    if health.get("speaking"):
        return False
    if status is not None:
        pc_tabs = int(status.get("devices", 0)) - int(status.get("phones", 0))
        if pc_tabs > 0:
            return False
    return True


def can_barge_in(health: Optional[dict], status: Optional[dict], enabled: bool) -> bool:
    """V8.11: vale ouvir só o "Jarvis, para"? Quando o JARVIS está falando ou pensando (o ouvido normal fica
    fechado para não ouvir a própria voz), com a preferência ligada e nenhuma aba da central aberta no PC."""
    if not enabled or not health or health.get("status") not in ("ok", "online"):
        return False
    if not (health.get("speaking") or health.get("busy")):
        return False
    if status is not None and int(status.get("devices", 0)) - int(status.get("phones", 0)) > 0:
        return False
    return True


def is_stop_phrase(text: str) -> bool:
    return " ".join(_norm(w) for w in (text or "").split()) in STOP_PHRASES


def next_backoff(previous: float, ran_for: float, first: float = 2.0, cap: float = 30.0) -> float:
    """V8.11: espera antes de reabrir o microfone. Começa em 2 s e dobra até 30 s; se o ouvido tinha
    funcionado por mais de 1 min, a falha é nova e volta para 2 s (antes: sempre 30 s parado)."""
    if ran_for >= 60 or previous <= 0:
        return first
    return min(cap, previous * 2)


def match_input(wanted: str, devices: list[dict]) -> Optional[int]:
    """V6.5.8: índice do microfone escolhido no botão de áudio (nome do Windows) entre os do sounddevice.
    Prefere o MME (hostapi 0, que converte para 16 kHz sozinho); o MME corta o nome em 31 letras."""
    if not wanted:
        return None
    target = wanted.strip().lower()
    best = None
    for i, dev in enumerate(devices):
        if int(dev.get("max_input_channels", 0)) <= 0:
            continue
        name = str(dev.get("name", "")).strip().lower()
        if not name:
            continue
        if name == target or target.startswith(name) or name.startswith(target[:31]):
            if int(dev.get("hostapi", 0)) == 0:
                return i
            if best is None:
                best = i
    return best


class DeviceChanged(Exception):
    """O microfone escolhido mudou: reabre o ouvido no novo."""


class MicReleased(Exception):
    """V8.11: o usuário escolheu "microfone só no botão": fecha o microfone (não só ignora o áudio)."""


def push_to_talk(prefs: Optional[dict], last: bool = True) -> bool:
    """V8.11: "microfone só no botão" está ligado? Sem resposta do JARVIS, vale o último valor conhecido
    (começa como ligado: na dúvida, o microfone fica fechado e a música do senhor não é atrapalhada)."""
    if not isinstance(prefs, dict):
        return last
    data = prefs.get("prefs", prefs)
    value = data.get("mic_push_to_talk") if isinstance(data, dict) else None
    return bool(value) if isinstance(value, bool) else last


# ------------------------------------------------------------------ backend
def _get(path: str) -> Optional[dict]:
    try:
        with urllib.request.urlopen(BACKEND + path, timeout=3) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 - backend fora do ar: o ouvido só espera
        return None


def _post(path: str, payload: dict, timeout: float) -> int:
    """POST no backend. Devolve o código HTTP (0 = backend fora do ar)."""
    req = urllib.request.Request(
        BACKEND + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Jarvis-Client": "ouvido"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp.read()
            return int(resp.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)
    except Exception as exc:  # noqa: BLE001
        log.warning("Backend não respondeu a %s: %s", path, exc)
        return 0


def send_command(text: str) -> bool:
    """Entrega o pedido (bloqueia até a resposta). Falhou ou o JARVIS estava ocupado: bipe de erro."""
    voz = getattr(text, "voz", None)
    code = _post("/api/chat", {"message": text, **({"voz": voz} if voz else {})}, SEND_TIMEOUT_S)
    if 200 <= code < 300:
        return True
    log.warning("Pedido não entregue (HTTP %s): %s", code or "sem resposta", _para_o_log(text))
    beep_error()
    return False


def notify_wake(heard: str, conf: Optional[float] = None, cortou: bool = False) -> bool:
    """V9.6.2: ouviu só "Jarvis": o backend responde ("Às ordens, senhor.") e mostra que está ouvindo.
    cortou (V9.6.3): o "Jarvis" calou a fala dele: só escuta, sem responder por cima."""
    return 200 <= _post("/api/voice/wake", {"heard": heard[:120], "conf": conf, "cortou": cortou}, 5) < 300


class Pedido(str):
    """V9.6.3: o texto do pedido e como foi ouvido (o backend não aceita um "sim" mal ouvido como confirmação)."""

    voz: Optional[dict] = None


def pedido(texto: str, palavras: list[dict], nome: bool, som: bool) -> Pedido:
    ditas = {_norm(p) for p in texto.split()}
    confs = [float(w.get("conf") or 0.0) for w in palavras or [] if _norm(str(w.get("word", ""))) in ditas]
    p = Pedido(texto)
    p.voz = {"nome": nome, "conf": round(min(confs), 2) if confs else None, "som": som}
    return p


def interrupt_speech() -> dict:
    """V9.6.3: ouviu "Jarvis": se ele estiver falando, cala na hora. {"cortou", "eco"} ({} = o backend não respondeu).
    Espera a resposta (local, poucos ms): sem ela não dá para saber se o "Jarvis" era a voz dele mesmo."""
    req = urllib.request.Request(BACKEND + "/api/voice/interrupt", data=b"{}", method="POST",
                                 headers={"Content-Type": "application/json", "X-Jarvis-Client": "ouvido"})
    try:
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data if isinstance(data, dict) else {}
    except Exception as exc:  # noqa: BLE001 - backend antigo ou fora do ar: segue como antes
        log.warning("Não consegui interromper a fala: %s", exc)
        return {}


def notify_wake_end(reason: str = "silencio") -> bool:
    return 200 <= _post("/api/voice/wake/end", {"reason": reason}, 5) < 300


def notify_duck() -> bool:
    """V9.6.2: ouviu "Jarvis" com música na caixa: o backend baixa a música já, antes do resto da frase."""
    return 200 <= _post("/api/voice/wake/duck", {}, 5) < 300


def _in_thread(fn, *args) -> None:
    threading.Thread(target=fn, args=args, name="ouvido-aviso", daemon=True).start()


def cancel_current() -> bool:
    """V8.11: "Jarvis, para": corta a voz e descarta a resposta a caminho (o mesmo do botão Cancelar)."""
    return 200 <= _post("/api/cancel", {}, 5) < 300


class CommandSender:
    """V8.11: entrega os pedidos numa thread própria. Antes o envio rodava no laço do áudio e o microfone
    ficava surdo até a resposta terminar (até 120 s): o áudio acumulado era jogado fora e não dava para
    interromper. A fila é curta: pedido velho demais não serve mais."""

    def __init__(self, send=send_command) -> None:
        self._send = send
        self._queue: "queue.Queue[str]" = queue.Queue(maxsize=3)
        self._thread = threading.Thread(target=self._loop, name="ouvido-envio", daemon=True)
        self._thread.start()

    def submit(self, text: str) -> bool:
        try:
            self._queue.put_nowait(text)
            return True
        except queue.Full:
            log.warning("Fila de pedidos cheia; descartando: %s", _para_o_log(text))
            beep_error()
            return False

    def _loop(self) -> None:
        while True:
            text = self._queue.get()
            try:
                self._send(text)
            except Exception:  # noqa: BLE001
                log.exception("Falha ao entregar o pedido")
            finally:
                self._queue.task_done()


def beep() -> None:
    try:
        import winsound

        winsound.Beep(880, 120)
    except Exception:  # noqa: BLE001
        pass


def beep_error() -> None:
    """V8.11: dois bipes graves = o pedido NÃO chegou (antes ficava só o bipe de "entendi" e silêncio)."""
    try:
        import winsound

        winsound.Beep(330, 150)
        winsound.Beep(262, 220)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ laço principal
# V6.5.19: vigia do JARVIS. Se o backend cair sozinho (o processo some sem deixar erro), o ouvido — que já
# confere o JARVIS a cada 2 s — liga de novo pelo Iniciar-JARVIS.bat. O Parar-JARVIS.bat encerra o ouvido
# antes, então parar de propósito nunca religa. No máximo uma tentativa a cada 10 minutos.
REVIVE_AFTER_S = 45
REVIVE_COOLDOWN_S = 600


def should_revive(down_since: Optional[float], now: float, last_revive: float, seen_up: bool) -> bool:
    """Religa só se o JARVIS já esteve no ar, está fora há REVIVE_AFTER_S e não tentou há pouco."""
    if not seen_up or down_since is None:
        return False
    return now - down_since >= REVIVE_AFTER_S and now - last_revive >= REVIVE_COOLDOWN_S


def revive_backend() -> None:
    import subprocess

    bat = ROOT / "Iniciar-JARVIS.bat"
    if not bat.exists():
        return
    log.warning("O JARVIS parou de responder; ligando de novo (Iniciar-JARVIS.bat site).")
    flags = 0
    if os.name == "nt":
        # console escondido (o .bat usa comandos de console) e grupo próprio: sobrevive ao Iniciar encerrar o ouvido
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    # mesmo formato do atalho jarvis://: cmd /c ""C:\caminho com espaços\Iniciar-JARVIS.bat" site"
    command = f'cmd.exe /c ""{bat}" site"'
    subprocess.Popen(command, cwd=str(ROOT), creationflags=flags, close_fds=True)  # noqa: S603


def pc_shutting_down() -> bool:
    """V9.6.2: o PC está desligando (scripts/ligar_jarvis.py: marca do backend e o próprio Windows)? Aí não religa."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from ligar_jarvis import pc_desligando

        return pc_desligando()
    except Exception:  # noqa: BLE001 - sem como saber: segue a regra de antes
        log.debug("Não consegui saber se o PC está desligando", exc_info=True)
        return False


def guardian_alive() -> bool:
    try:
        return time.time() - (ROOT / "logs" / "guardiao.beat").stat().st_mtime < 60
    except OSError:
        return False


class Gate:
    """Consulta o backend a cada 2 s (não a cada quadro de áudio).

    V8.11: as consultas rodam numa thread própria (`start()`); o laço do áudio só lê o último estado.
    Antes eram até 3 pedidos HTTP de 3 s cada DENTRO do laço do áudio: com o backend lento, o microfone
    ficava até 9 s sem ser lido.
    """

    def __init__(self) -> None:
        self.at = 0.0
        self.open = False
        self.barge_in = False  # V8.11: só o "Jarvis, para" vale agora
        self.busy = False  # V8.11: o JARVIS está respondendo outro pedido
        self.push_to_talk = True  # V8.11: "microfone só no botão" (fecha o microfone)
        self.mode = "botao"  # V9.6.2: "botao" | "palavra" | "sempre" (começa fechado)
        self.wake_open = False  # V9.6.2: no modo "palavra", vale escutar a palavra agora?
        self.wake_barge_in = False
        self.min_conf = WAKE_MIN_CONF
        self.base_conf = WAKE_MIN_CONF
        self.silence = WAKE_SILENCE_SECONDS
        self.media = False  # V9.6.2: música saindo pela caixa (o backend baixa ao ouvir "Jarvis")
        self.device = None  # V6.5.8: microfone escolhido ("" = padrão); None = ainda não leu
        self.seen_up = False
        self.down_since: Optional[float] = None
        self.last_revive = 0.0

    def start(self) -> "Gate":
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="ouvido-estado", daemon=True)
        self._thread.start()
        return self

    def _loop(self) -> None:
        while not self._stopped.is_set():
            try:
                self.poll()
            except Exception:  # noqa: BLE001
                log.exception("Falha ao consultar o estado do JARVIS")
            self._stopped.wait(0.25)

    def stop(self) -> None:
        stopped = getattr(self, "_stopped", None)
        if stopped is not None:
            stopped.set()

    def refresh_soon(self) -> None:
        """Reconsulta já (o JARVIS vai começar a responder)."""
        self.at = 0.0

    def check(self) -> bool:
        """Último estado conhecido, sem esperar a rede (o laço do áudio nunca bloqueia aqui)."""
        return self.open

    def poll(self) -> bool:
        now = time.monotonic()
        if now - self.at >= STATE_EVERY_SECONDS:
            self.at = now
            health = _get("/api/health")
            if health:
                self.seen_up, self.down_since = True, None
            else:
                self.down_since = self.down_since or now
                # V8.11: com o guardião vivo (scripts/guardiao.py), é ele quem religa (os dois juntos brigavam)
                if should_revive(self.down_since, now, self.last_revive, self.seen_up) and not guardian_alive() \
                        and not pc_shutting_down():
                    self.last_revive = now
                    try:
                        revive_backend()
                    except Exception as exc:  # noqa: BLE001
                        log.warning("Não consegui religar o JARVIS: %s", exc)
            status = _get("/api/lock/status") if health else None
            prefs = _get("/api/prefs") if health else None
            wake = _get("/api/voice/wake/state") if health else None  # V9.6.2
            self.mode = mic_mode(wake, prefs, self.mode)
            self.push_to_talk = self.mode == "botao"
            enabled = True
            if isinstance(prefs, dict):
                data = prefs.get("prefs", prefs)
                enabled = bool(data.get("voice_listener_enabled", True))
                self.device = str(data.get("voice_input_device") or "")
            if isinstance(wake, dict):
                self.min_conf = float(wake.get("min_conf") or WAKE_MIN_CONF)
                # V9.6.2: a confiança sem o acréscimo da música (vale para o "Jarvis" repetido; ver WakeSpotter)
                self.base_conf = float(wake.get("base_conf") or self.min_conf)
                self.silence = float(wake.get("silence_s") or WAKE_SILENCE_SECONDS)
                self.media = bool(wake.get("media"))
            self.open = should_listen(health, status, enabled)
            self.barge_in = (not self.open) and can_barge_in(health, status, enabled)
            # V9.6.2: modo "palavra": a central aberta no PC não fecha o ouvido (o navegador não está ouvindo)
            self.wake_open = should_listen_wake(health, enabled, wake)
            self.wake_barge_in = (not self.wake_open) and can_barge_in(health, None, enabled) \
                and not (isinstance(wake, dict) and wake.get("paused"))
            self.busy = bool(health and health.get("busy"))
        return self.open


def run(test: bool, palavra: bool = False) -> int:
    try:
        import sounddevice as sd
        from vosk import KaldiRecognizer, Model, SetLogLevel
    except ImportError:
        log.error("Faltam pacotes: pip install -r scripts/requirements-ouvido.txt")
        return 2
    if not MODEL_DIR.exists():
        log.error("Modelo não encontrado em %s", MODEL_DIR)
        return 2

    SetLogLevel(-1)
    model = Model(str(MODEL_DIR))

    def new_recognizers():
        wake = KaldiRecognizer(model, SAMPLE_RATE, json.dumps(list(WAKE_WORDS) + ["[unk]"]))
        wake.SetWords(True)
        full = KaldiRecognizer(model, SAMPLE_RATE)
        full.SetWords(True)
        return wake, full

    def new_stop_recognizer():
        return KaldiRecognizer(model, SAMPLE_RATE, json.dumps(list(STOP_PHRASES) + ["[unk]"]))

    audio: "queue.Queue[bytes]" = queue.Queue(maxsize=200)
    gate = Gate()
    gate.poll()  # o primeiro estado antes de abrir o microfone (microfone escolhido)
    gate.start()
    sender = _sender()
    if not test and gate.mode == "botao":  # V8.11: microfone fechado até o modo mudar (sem abrir o dispositivo)
        log.info("Microfone só no botão: o ouvido fica com o microfone FECHADO.")
        while gate.mode == "botao":
            time.sleep(2)
        log.info("Modo do microfone: %s; abrindo o microfone.", gate.mode)
    try:
        if palavra or (not test and gate.mode == "palavra"):  # V9.6.2
            return _listen_wake(test, sd, model, gate, sender, new_stop_recognizer, audio)
        return _listen(test, sd, model, gate, sender, new_recognizers, new_stop_recognizer, audio)
    finally:
        gate.stop()  # a thread de estado deste microfone não sobra ao reabrir o ouvido


_SENDER: Optional[CommandSender] = None


def _sender() -> CommandSender:
    """Uma thread de envio só, mesmo quando o ouvido reabre (troca de microfone)."""
    global _SENDER
    if _SENDER is None:
        _SENDER = CommandSender()
    return _SENDER


def _listen(test, sd, model, gate, sender, new_recognizers, new_stop_recognizer, audio) -> int:  # noqa: ARG001
    wake_rec, full_rec = new_recognizers()
    stop_rec = new_stop_recognizer()
    last_stop = 0.0
    awaiting_until = 0.0  # disse só "Jarvis": a próxima frase é o pedido
    pending_wake: Optional[float] = None  # a gramática fechou a frase antes do reconhecedor completo

    def on_audio(indata, frames, t, status):  # noqa: ARG001
        try:
            audio.put_nowait(bytes(indata))
        except queue.Full:
            pass

    chosen = gate.device or ""
    index = match_input(chosen, list(sd.query_devices())) if chosen else None
    log.info("Ouvido offline ligado (modelo %s, microfone %s).", MODEL_DIR.name, chosen or "padrão do Windows")
    with sd.RawInputStream(samplerate=SAMPLE_RATE, blocksize=4000, dtype="int16", channels=1, callback=on_audio,
                           device=index):
        was_open = None
        closed = False
        while True:
            chunk = audio.get()
            is_open = test or gate.check()
            if gate.device is not None and gate.device != chosen:
                raise DeviceChanged
            if not test and gate.mode != "sempre":
                raise MicReleased  # sai do "with": o microfone é fechado de verdade (V9.6.2: ou troca de modo)
            if is_open != was_open:
                log.info("Ouvindo." if is_open else "Em espera (central aberta, JARVIS falando ou desligado).")
                was_open = is_open
            if not is_open:
                closed = True
                awaiting_until, pending_wake = 0.0, None
                # V8.11: JARVIS falando/pensando: só a gramática do "Jarvis, para" escuta
                if gate.barge_in and stop_rec.AcceptWaveform(chunk):
                    heard_stop = json.loads(stop_rec.Result()).get("text", "")
                    if is_stop_phrase(heard_stop) and time.monotonic() - last_stop > 2.0:
                        last_stop = time.monotonic()
                        log.info("Interrupção por voz: %s", heard_stop)
                        if test:
                            print(f"PARAR: {heard_stop}")
                        else:
                            threading.Thread(target=cancel_current, name="ouvido-parar", daemon=True).start()
                            gate.refresh_soon()
                continue
            if closed:
                # descarta o que ficou pela metade enquanto estava fechado (mesma base de tempo nos dois)
                wake_rec, full_rec = new_recognizers()
                stop_rec = new_stop_recognizer()
                closed = False
            # os dois recebem o mesmo áudio desde a criação: os horários das palavras são comparáveis
            if wake_rec.AcceptWaveform(chunk):
                at = wake_end(json.loads(wake_rec.Result()).get("result", []))
                if at is not None:
                    pending_wake = at
            if not full_rec.AcceptWaveform(chunk):
                continue
            full = json.loads(full_rec.Result())
            at = pending_wake
            if at is None:
                at = wake_end(json.loads(wake_rec.FinalResult()).get("result", []))
            pending_wake = None
            full_words = full.get("result", [])
            heard = full.get("text", "")
            if not heard:
                continue
            if at is not None:
                command = command_after(full_words, at)
            elif time.monotonic() < awaiting_until:
                command = clean_command(heard)
            else:
                if test:
                    print(f"(ignorado) {heard}")
                continue
            if not command:
                beep()
                awaiting_until = time.monotonic() + FOLLOW_UP_SECONDS
                log.info("Ativação ouvida; aguardando o pedido.")
                continue
            awaiting_until = 0.0
            log.info("Pedido: %s", _para_o_log(command))
            if test:
                print(f"PEDIDO: {command}")
                continue
            if gate.busy and is_stop_phrase(f"jarvis {command}"):  # V8.11: "Jarvis, para" com ele pensando
                threading.Thread(target=cancel_current, name="ouvido-parar", daemon=True).start()
                gate.refresh_soon()
                continue
            beep()
            sender.submit(command)  # V8.11: em outra thread; o microfone continua sendo lido
            gate.refresh_soon()  # reconsulta já (o JARVIS vai falar a resposta)


def _listen_wake(test, sd, model, gate, sender, new_stop_recognizer, audio) -> int:
    """V9.6.2: modo "palavra". Só a gramática pequena escuta; o modelo completo trabalha só depois do "Jarvis"."""
    from vosk import KaldiRecognizer

    grammar = json.dumps(list(WAKE_PHRASES) + ["[unk]"])

    def new_wake():
        rec = KaldiRecognizer(model, SAMPLE_RATE, grammar)
        rec.SetWords(True)
        return rec

    def new_full():
        rec = KaldiRecognizer(model, SAMPLE_RATE)
        rec.SetWords(True)
        return rec

    wake_rec, stop_rec = new_wake(), new_stop_recognizer()
    spotter = WakeSpotter(new_wake)  # V9.6.2: acha o "Jarvis" também no meio da música (ver WakeSpotter)
    window: Optional[WakeWindow] = None
    phrase: Optional[dict] = None  # a frase do "Jarvis" que o modelo completo ainda está ouvindo
    window_wake: Optional[float] = None  # "Jarvis" dito de novo dentro da janela (fim da palavra, em segundos)
    full_rec = None
    last_stop = 0.0
    closed = False
    aberto_ate = 0.0  # V9.6.3: acabou de cortar a fala: escuta já, sem esperar a próxima consulta do estado

    def on_audio(indata, frames, t, status):  # noqa: ARG001
        try:
            audio.put_nowait(bytes(indata))
        except queue.Full:
            pass

    def deliver(command: str, words: list[dict], nome: bool, cortou: bool = False) -> None:
        log.info("Pedido: %s", _para_o_log(command))
        if test:
            print(f"PEDIDO: {command}")
            return
        if (cortou or gate.busy) and is_stop_phrase(f"jarvis {command}"):  # V9.6.3: "Jarvis, para": cala e cancela, sem entrar na fila
            _in_thread(cancel_current)
            gate.refresh_soon()
            return
        beep()
        sender.submit(pedido(command, words, nome, gate.media))
        gate.refresh_soon()

    def finish_phrase(res: dict, now: float) -> None:
        """A frase do "Jarvis" acabou: com pedido, executa; só "Jarvis" (ou "tá aí?"), responde e abre o microfone."""
        nonlocal phrase, window, full_rec, wake_rec, window_wake
        at, conf, presence, cortou = phrase["at"], phrase["conf"], phrase["presence"], phrase["cortou"]
        phrase = None
        command = "" if presence else split_request(res.get("result", []), at)
        log.info("\"Jarvis\" ouvido (confiança %.2f): %s", conf, _para_o_log(res.get("text", "")))
        if test:
            print(f"ATIVAÇÃO (confiança {conf:.2f}): {res.get('text', '')}")
        if command:
            deliver(command, res.get("result", []), True, cortou)
            if not test and gate.media:  # V9.6.2: devolve a música baixada no "Jarvis" quando a resposta terminar
                _in_thread(notify_wake_end, "pedido")
            return
        beep()
        window, full_rec, wake_rec, window_wake = WakeWindow(now, gate.silence), new_full(), new_wake(), None
        if not test:
            _in_thread(notify_wake, res.get("text", "") or "jarvis", round(conf, 2), *([True] if cortou else []))
            gate.refresh_soon()

    chosen = gate.device or ""
    index = match_input(chosen, list(sd.query_devices())) if chosen else None
    log.info("Palavra de ativação ligada (só \"Jarvis\", local; microfone %s).", chosen or "padrão do Windows")
    with sd.RawInputStream(samplerate=SAMPLE_RATE, blocksize=4000, dtype="int16", channels=1, callback=on_audio,
                           device=index):
        while True:
            chunk = audio.get()
            if gate.device is not None and gate.device != chosen:
                raise DeviceChanged
            if not test and gate.mode != "palavra":
                if window is not None:
                    _in_thread(notify_wake_end, "modo")
                raise MicReleased
            now = time.monotonic()
            falando = not (test or gate.wake_open or now < aberto_ate)
            if falando:
                if not closed:
                    spotter.restart()
                closed = True
                if window is not None:
                    window.hold(now)  # o JARVIS está respondendo "Às ordens": o prazo de silêncio espera
                if gate.wake_barge_in and stop_rec.AcceptWaveform(chunk):
                    heard_stop = json.loads(stop_rec.Result()).get("text", "")
                    if is_stop_phrase(heard_stop) and now - last_stop > 2.0:
                        last_stop = now
                        log.info("Interrupção por voz: %s", heard_stop)
                        if window is not None:
                            window, full_rec = None, None
                        threading.Thread(target=cancel_current, name="ouvido-parar", daemon=True).start()
                        gate.refresh_soon()
                        continue
                if not gate.wake_barge_in:
                    continue
            elif closed:
                wake_rec, stop_rec, full_rec = new_wake(), new_stop_recognizer(), (new_full() if window else None)
                spotter.restart()
                phrase, window_wake = None, None
                closed = False

            if phrase is not None and not falando:  # a frase do "Jarvis" ainda não acabou: o modelo completo ouve até o fim dela
                done = phrase["rec"].AcceptWaveform(chunk)
                if done or now - phrase["since"] > PHRASE_MAX_SECONDS:
                    raw = phrase["rec"].Result() if done else phrase["rec"].FinalResult()
                    finish_phrase(json.loads(raw), now)
                continue

            if window is not None and not falando:  # microfone aberto para o pedido (depois do "Jarvis")
                # a gramática ouve junto (mesmo começo): "Jarvis" dito de novo sai do pedido pelo horário da palavra
                if wake_rec.AcceptWaveform(chunk):
                    again = wake_hit(json.loads(wake_rec.Result()).get("result", []), 0.0)
                    window_wake = again if again is not None else window_wake
                if full_rec.AcceptWaveform(chunk):
                    res = json.loads(full_rec.Result())
                    if window_wake is None:
                        window_wake = wake_hit(json.loads(wake_rec.FinalResult()).get("result", []), 0.0)
                    nome = window_wake is not None
                    if window_wake is not None:
                        command = split_request(res.get("result", []), window_wake)
                    else:
                        command = strip_presence(clean_command(res.get("text", "")))
                    wake_rec, full_rec, window_wake = new_wake(), new_full(), None
                    if command:
                        window, full_rec = None, None
                        deliver(command, res.get("result", []), nome)
                        if not test:  # V9.6.2: a música baixada no "Jarvis" volta depois da resposta
                            _in_thread(notify_wake_end, "pedido")
                        continue
                elif json.loads(full_rec.PartialResult()).get("partial"):
                    window.voice(now)
                if window is not None and window.expired(now):
                    log.info("Ninguém falou depois do \"Jarvis\"; microfone do pedido fechado.")
                    window, full_rec = None, None
                    if not test:
                        _in_thread(notify_wake_end, "silencio")
                    wake_rec = new_wake()
                    spotter.restart()
                continue

            hit = spotter.feed(chunk, gate.min_conf, gate.base_conf if gate.base_conf < gate.min_conf else None)
            if spotter.near:  # V9.6.2: "Jarvis" quase aceito (com música): fica no log para afinar a sensibilidade
                log.info("\"Jarvis\" fraco com som na caixa (confiança %s, mínimo %.2f); repetindo em até %.0f s, vale.",
                         spotter.near, gate.min_conf, spotter.again_s)
                if test:
                    print(f"(quase: confiança {spotter.near}; diga \"Jarvis\" de novo em até {spotter.again_s:.0f} s)")
                spotter.near = []
            if hit is None:
                if test and spotter.weak:
                    print(f"(fraco demais: confiança {spotter.weak}, mínimo {gate.min_conf})")
                    spotter.weak = []
                continue
            pcm, at, conf, words = hit["pcm"], hit["at"], hit["conf"], hit["words"]
            # V9.6.3 (interromper falando): "Jarvis" no meio da fala cala na hora e o resto da frase é o pedido. Antes só
            # "Jarvis, para" funcionava enquanto ele falava. Vale também se a fala começou depois da última consulta.
            corte = {} if test else interrupt_speech()
            if corte.get("eco") or (falando and not corte):
                continue  # a própria voz dele disse "Jarvis" (ou não deu para saber): nada é ouvido como pedido
            if corte.get("cortou"):
                log.info("Fala interrompida por \"Jarvis\" (confiança %.2f).", conf)
            if falando:
                aberto_ate, closed, window, full_rec = now + 3.0, False, None, None
                gate.refresh_soon()
            if not test and gate.media:  # V9.6.2: a música baixa já; o resto da frase chega limpo
                _in_thread(notify_duck)
            # Só agora o modelo completo trabalha: ouve a frase guardada e CONTINUA ouvindo até ela acabar. A gramática
            # costuma fechar a frase na pausa depois de "Jarvis," ("Ei Jarvis, como está o tempo?" virava só "como").
            rec = new_full()
            phrase = {"rec": rec, "at": at, "conf": conf, "since": now, "presence": grammar_presence(words),
                      "cortou": bool(corte.get("cortou"))}
            for i in range(0, len(pcm), 8000):
                if rec.AcceptWaveform(pcm[i:i + 8000]):
                    finish_phrase(json.loads(rec.Result()), now)
                    break


def setup_logging(to_console: bool) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [RotatingFileHandler(LOG_PATH, maxBytes=512 * 1024, backupCount=2, encoding="utf-8")]
    if to_console:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)


def main() -> int:
    parser = argparse.ArgumentParser(description="Ouvido offline do JARVIS")
    parser.add_argument("--test", action="store_true", help="mostra o que ouviu, não envia nada")
    parser.add_argument("--palavra", action="store_true", help="V9.6.2: com --test, testa só a palavra \"Jarvis\"")
    args = parser.parse_args()
    setup_logging(to_console=args.test)
    if not args.test:
        try:  # o Parar-JARVIS.bat e o Iniciar (que troca o antigo) encerram por este número
            PID_PATH.write_text(str(os.getpid()), encoding="ascii")
        except OSError:
            pass
    wait = 0.0
    while True:
        started = time.monotonic()
        try:
            return run(args.test, args.palavra)
        except KeyboardInterrupt:
            return 0
        except DeviceChanged:
            log.info("Microfone trocado; reabrindo o ouvido.")
            wait = 0.0
            continue
        except MicReleased:
            log.info("Modo do microfone mudou: microfone fechado e reaberto no modo novo.")
            wait = 0.0
            continue
        except Exception as exc:  # noqa: BLE001 - microfone sumiu etc.: tenta de novo (2 s, 4 s ... até 30 s)
            wait = next_backoff(wait, time.monotonic() - started)
            log.warning("Ouvido parou (%s); tentando de novo em %.0f s.", exc, wait)
            time.sleep(wait)


if __name__ == "__main__":
    sys.exit(main())
