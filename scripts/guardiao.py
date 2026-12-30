"""V8.11: GUARDIÃO do JARVIS — mantém o JARVIS ligado.

Roda em segundo plano (o Iniciar-JARVIS.bat liga com o pythonw, sem janela). A cada 10 s confere o backend; se ele
caiu sozinho (estava no ar e parou de responder por 45 s), liga de novo pelo Iniciar-JARVIS.bat no modo "site".

Não religa quando:
  - o JARVIS está ligando ou atualizando (o Iniciar deixa logs/iniciando.flag enquanto trabalha);
  - foi parado de propósito (o Parar-JARVIS.bat encerra o guardião antes);
  - já religou demais (no máximo 4 vezes por hora, com espera crescente: 1, 5 e 15 min entre as tentativas).
V9.5.2: também religa quando o JARVIS NUNCA respondeu desde que o guardião ligou (caiu logo ao subir, por exemplo
depois de uma atualização) e o Iniciar já terminou: antes só religava quem já tinha estado no ar.
Também deixa um "sinal de vida" (logs/guardiao.beat): com ele ativo, o ouvido offline não tenta religar junto.
Registro em logs/guardiao.log.

V9.6.1: a avalanche de 26/11/2026. Cada Iniciar-JARVIS.bat ligava um guardião e só encerrava o do logs/guardiao.pid;
com vários Iniciar ao mesmo tempo, os guardiões antigos ficavam vivos (79 "Guardião ligado." numa hora). Cada um
contava as suas 4 religadas por hora, e cada religada abria outro Iniciar, que derrubava o backend que o anterior
estava subindo e ligava mais um guardião: 116 Iniciar em 50 min, até faltar memória e o PC reiniciar. Agora:
  - só existe UM guardião (trava em logs/guardiao.lock, que o Windows solta quando o processo morre);
  - as religadas ficam gravadas em logs/guardiao.religadas e valem para qualquer guardião (no máximo 3 em 10 min e 4
    por hora); passou disso, o guardião desiste, avisa (logs/guardiao.desistiu, que o backend mostra ao subir) e só
    volta a religar depois que o JARVIS responder de novo.
V9.6.2: não religa enquanto o PC está desligando ou reiniciando. O backend cai junto com o Windows, e o guardião
(que ainda não foi encerrado) via "o JARVIS parou de responder" e abria outro Iniciar no meio do desligamento. Agora
confere ligar_jarvis.pc_desligando() (a marca logs/desligando.flag, gravada pelo backend quando o Windows avisa, e o
próprio Windows, por SM_SHUTTINGDOWN).
V9.6.8: lento não é caído. Em 27 e 28/12 ele religou 9 vezes, quase todas com o PC sobrecarregado: o JARVIS estava aberto,
mas levava mais de 2 s para responder, e subir de novo num PC cheio demorou até 107 s. Agora, com o JARVIS ainda aberto
(ligar_jarvis.backend_aberto()), espera até 3 min; fechado de verdade, religa em 45 s como antes. E a volta da suspensão
não conta como tempo sem resposta, uma vez por queda (num PC tão cheio que cada volta passa de 1 min, o perdão se repetia e
ele nunca religava). Com a porta 8000 ocupada por outro programa ele não religa nem encerra ninguém: registra quem é, avisa na tela
uma vez e espera; livre a porta, liga na hora.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import IO, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "logs"
PID_PATH = LOGS / "guardiao.pid"
BEAT_PATH = LOGS / "guardiao.beat"
LOCK_PATH = LOGS / "guardiao.lock"  # V9.6.1: só um guardião
HISTORY_PATH = LOGS / "guardiao.religadas"  # V9.6.1: religadas de todos os guardiões
GAVE_UP_PATH = LOGS / "guardiao.desistiu"  # V9.6.1: aviso para o backend mostrar ao subir
STARTING_FLAG = LOGS / "iniciando.flag"
CHECK_EVERY_S = 10
DOWN_FOR_S = 45
SLOW_FOR_S = 180  # V9.6.8: aberto, mas sem responder: PC cheio costuma passar; travado de verdade ainda é religado
PAUSA_S = 60  # V9.6.8: mais que isso entre duas conferidas = o PC dormiu
STARTING_GRACE_S = 300  # o Iniciar leva até uns minutos (interface nova, dependências)
COOLDOWNS_S = (60, 300, 900)
MAX_PER_HOUR = 4
MAX_IN_WINDOW, WINDOW_S = 3, 600  # V9.6.1: no máximo 3 religadas em 10 min
LOCK_WAIT_S = 15  # V9.6.1: o Iniciar encerra o guardião antigo e liga o novo logo em seguida
BEAT_FRESH_S = 60
NEVER_UP_S = 120  # V9.5.2: o Iniciar terminou e o JARVIS não respondeu em 2 min: religa

log = logging.getLogger("jarvis.guardiao")


class Guardian:
    """Parte pura: decide quando religar."""

    def __init__(self, started: Optional[float] = None, history: Optional[Path] = None) -> None:
        self.seen_up = False
        self.started = started if started is not None else time.time()
        self.down_since: Optional[float] = None
        # V9.6.1: as religadas ficam num arquivo (history). Antes ficavam só na memória deste guardião, e cada
        # guardião novo (um por Iniciar) começava do zero: o limite de 4 por hora virava 4 POR GUARDIÃO.
        self.history = history
        self.revives: list[float] = load_history(history, self.started) if history else []
        self.gave_up = False
        self.perdoou = False  # V9.6.8: a pausa longa já foi descontada nesta queda
        self.notice: Optional[str] = None  # V9.6.1: o que avisar (uma vez) quando desiste

    def _limit_reached(self, now: float) -> bool:
        recent = [t for t in self.revives if now - t < WINDOW_S]
        return len(self.revives) >= MAX_PER_HOUR or len(recent) >= MAX_IN_WINDOW

    def pausou(self, now: float) -> None:
        """V9.6.8: o PC dormiu: o JARVIS ganha o prazo inteiro para voltar a responder. Uma vez por queda, e também uma vez só antes
        da primeira resposta."""
        if self.perdoou or (self.seen_up and self.down_since is None):
            return
        self.perdoou = True
        if self.down_since is not None:
            self.down_since = now
        if not self.seen_up:
            self.started = now

    def should_revive(self, up: bool, now: float, starting_age: Optional[float], shutting_down: bool = False,
                      aberto: bool = False, ocupada: bool = False) -> bool:
        if up:
            self.seen_up, self.down_since, self.gave_up, self.perdoou = True, None, False, False
            return False
        if shutting_down:
            return False  # V9.6.2: o PC está desligando: o JARVIS caiu junto, de propósito
        if self.gave_up:
            return False  # V9.6.1: desistiu; só volta depois que o JARVIS responder (ou alguém ligar na mão)
        if not self.seen_up:
            # V9.5.2: nunca respondeu desde que o guardião ligou. Antes esperava para sempre (quem liga é o Iniciar);
            # se o JARVIS caiu logo ao subir, ninguém religava. Agora, com o Iniciar já terminado, espera 2 min.
            if starting_age is not None and starting_age < STARTING_GRACE_S:
                return False
            if self.down_since is None:
                self.down_since = self.started  # conta desde que o guardião ligou
            if now - self.down_since < (SLOW_FOR_S if aberto else NEVER_UP_S):
                return False
        else:
            if self.down_since is None:
                self.down_since = now
            if now - self.down_since < (SLOW_FOR_S if aberto else DOWN_FOR_S):
                return False
        if starting_age is not None and starting_age < STARTING_GRACE_S:
            return False  # ligando/atualizando agora
        if ocupada:
            return False  # V9.6.8: outro programa está na porta: espera (o prazo já passou, então liga assim que ela ficar livre)
        self.revives = [t for t in self.revives if now - t < 3600]
        if self._limit_reached(now):
            self.gave_up = True
            self.notice = (f"O JARVIS não ficou de pé depois de {len(self.revives)} tentativas na última hora; "
                           "o guardião parou de religar para não travar o PC. Ligue pelo Iniciar-JARVIS.bat "
                           "e veja o motivo em logs/backend-erro.log.")
            return False
        if self.revives:
            wait = COOLDOWNS_S[min(len(self.revives), len(COOLDOWNS_S)) - 1]
            if now - self.revives[-1] < wait:
                return False
        self.revives.append(now)
        if self.history:
            save_history(self.history, self.revives)
        self.down_since = now  # dá tempo para o Iniciar trabalhar antes de contar de novo
        return True


def load_history(path: Path, now: Optional[float] = None) -> list[float]:
    """V9.6.1: as religadas gravadas (de qualquer guardião), da última hora."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    now = now if now is not None else time.time()
    return sorted(float(t) for t in data if isinstance(t, (int, float)) and 0 <= now - float(t) < 3600)


def save_history(path: Path, revives: list[float]) -> None:
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(revives[-20:]), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        log.exception("Não consegui gravar as religadas do guardião")


def _lock_file(fh: IO[str]) -> None:
    """Trava o arquivo aberto sem esperar (OSError se outro processo já travou). O sistema solta a trava quando o
    processo morre, então uma queda nunca deixa uma trava presa."""
    if os.name == "nt":
        import msvcrt

        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def hold_single(path: Path = LOCK_PATH, wait_s: float = LOCK_WAIT_S, sleep=time.sleep) -> Optional[IO[str]]:
    """V9.6.1: pega a trava de guardião único. Devolve o arquivo aberto (fica aberto enquanto o guardião vive) ou
    None se outro guardião já está rodando. Espera um pouco porque o Iniciar encerra o antigo logo antes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    end = time.monotonic() + wait_s
    while True:
        fh = open(path, "a+", encoding="ascii")  # noqa: SIM115 - fica aberto de propósito (é a trava)
        try:
            _lock_file(fh)
            return fh
        except OSError:
            fh.close()
        if time.monotonic() >= end:
            return None
        sleep(0.5)


def beat_is_fresh(now: Optional[float] = None, path: Path = BEAT_PATH) -> bool:
    """O guardião está vivo? (o ouvido offline usa para não religar junto)."""
    try:
        return (now or time.time()) - path.stat().st_mtime < BEAT_FRESH_S
    except OSError:
        return False


def _starting_age(now: float) -> Optional[float]:
    try:
        return now - STARTING_FLAG.stat().st_mtime
    except OSError:
        return None


def _avisar_ocupada(quem: str) -> None:
    """V9.6.8: o JARVIS está fora do ar, então quem avisa é uma janela simples do Windows, sem tomar o teclado."""
    log.warning("A porta 8000 está com outro programa: %s. Não encerrei nada; espero ela ficar livre.", quem)

    def mostra() -> None:
        try:
            import ctypes

            # MB_ICONWARNING | MB_SETFOREGROUND ausente de propósito: não passa na frente do que o senhor está fazendo
            ctypes.windll.user32.MessageBoxW(None, f"O JARVIS não consegue ligar: outro programa está usando a porta dele (8000).\n\n{quem}\n\n"
                                             "Não fechei nada. Feche esse programa e o JARVIS liga sozinho.", "JARVIS", 0x30)
        except Exception:  # noqa: BLE001 - o registro já diz
            log.exception("Não consegui mostrar o aviso da porta ocupada")

    if os.name == "nt":
        threading.Thread(target=mostra, name="aviso-da-porta", daemon=True).start()


def main() -> int:
    from ligar_jarvis import backend_aberto, backend_up, outro_na_porta, pc_desligando, start_hidden

    LOGS.mkdir(exist_ok=True)
    logging.basicConfig(filename=LOGS / "guardiao.log", level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(message)s")
    lock = hold_single()
    if lock is None:
        # V9.6.1: antes cada guardião extra ficava vivo e religava por conta própria (a avalanche de 26/11)
        log.info("Já existe um guardião rodando; este saiu.")
        return 0
    try:
        PID_PATH.write_text(str(os.getpid()), encoding="ascii")
    except OSError:
        pass
    guardian = Guardian(history=HISTORY_PATH)
    avisou_desligando = avisou_lento = False
    avisei_de = ""
    ultima = time.time()
    log.info("Guardião ligado.")
    while True:
        now = time.time()
        if now - ultima > PAUSA_S:
            guardian.pausou(now)
        ultima = now
        try:
            BEAT_PATH.write_text(str(int(now)), encoding="ascii")
        except OSError:
            pass
        up = backend_up()
        desligando = not up and pc_desligando(now)  # V9.6.2
        if desligando and not avisou_desligando:
            log.info("O PC está desligando: não religo o JARVIS.")
        avisou_desligando = desligando
        aberto = not up and not desligando and backend_aberto()
        desde = guardian.down_since
        if aberto and not avisou_lento and desde is not None and now - desde >= DOWN_FOR_S:
            log.info("O JARVIS está aberto, mas lento para responder: esperando até %d s antes de religar.", SLOW_FOR_S)
            avisou_lento = True
        elif up or desligando:
            avisou_lento = False
        caiu = not up and not desligando and not aberto
        quem = outro_na_porta() if caiu else ""
        if quem and quem != avisei_de and desde is not None and now - desde >= DOWN_FOR_S:
            _avisar_ocupada(quem)
            avisei_de = quem
        elif not quem and avisei_de:
            log.info("A porta 8000 ficou livre.")
            avisei_de = ""
        if guardian.should_revive(up, now, _starting_age(now), shutting_down=desligando, aberto=aberto, ocupada=bool(quem)):
            avisou_lento = False
            log.warning("O JARVIS parou de responder há %d s; ligando de novo.", now - (guardian.started if desde is None else desde))
            try:
                start_hidden()
            except Exception:  # noqa: BLE001
                log.exception("Não consegui religar o JARVIS")
        elif guardian.notice:
            log.error(guardian.notice)
            try:
                GAVE_UP_PATH.write_text(guardian.notice, encoding="utf-8")
            except OSError:
                log.exception("Não consegui gravar o aviso do guardião")
            guardian.notice = None
        time.sleep(CHECK_EVERY_S)


if __name__ == "__main__":
    if os.name != "nt":
        print("Só no Windows.")
        sys.exit(1)
    sys.exit(main())
