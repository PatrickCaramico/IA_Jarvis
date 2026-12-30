"""V7.7: sobe o backend do JARVIS. Com https ligado (Configurações > Segurança), atende a rede de casa também
em https na porta 8443, no MESMO processo (mesmo estado, mesmos timers): a porta 8000 continua para este PC e
para as páginas públicas (baixar o app e o certificado); a chave de acesso não é aceita por http na rede.

Uso (o Iniciar-JARVIS.bat chama assim, com o pythonw desde a V9.5.8):  pythonw run_server.py --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import argparse
import asyncio
import faulthandler
import logging
import os
import socket
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import IO

import uvicorn

log = logging.getLogger("jarvis.run_server")


def _livre(porta: int) -> bool:
    """V9.6.8: com outro programa na porta do https, o uvicorn derrubava o JARVIS inteiro ao ligar."""
    with socket.socket() as s:
        try:
            s.bind(("0.0.0.0", porta))  # noqa: S104 - só confere e solta
            return True
        except OSError:
            log.warning("A porta %d está ocupada: seguindo só com http.", porta)
            return False


def build_servers(host: str, port: int) -> list[uvicorn.Server]:
    import main
    from modules import tls

    servers = [uvicorn.Server(uvicorn.Config(main.app, host=host, port=port, lifespan="on"))]
    if tls.enabled() and host not in ("127.0.0.1", "localhost") and _livre(tls.API_HTTPS_PORT):
        try:
            paths = tls.ensure()
            servers.append(uvicorn.Server(uvicorn.Config(
                main.app, host=host, port=tls.API_HTTPS_PORT, lifespan="off",
                ssl_keyfile=str(paths["key"]), ssl_certfile=str(paths["crt"]))))
            log.info("https ligado: rede de casa em https://%s:%d", host, tls.API_HTTPS_PORT)
        except Exception:  # noqa: BLE001 - sem certificado, sobe só o http (e o Diagnóstico avisa)
            log.exception("Não consegui ligar o https; seguindo só com http.")
    for extra in servers[1:]:
        extra.install_signal_handlers = lambda: None  # o primeiro servidor cuida do Ctrl+C
    return servers


async def serve(host: str, port: int) -> None:
    servers = build_servers(host, port)
    await asyncio.gather(*(s.serve() for s in servers))


def main() -> None:
    # V8.7.2: ligar o JARVIS (carregar os modelos) é pesado: começa em prioridade baixa e o próprio JARVIS volta
    # para a normal uns segundos depois de ligado (main.lifespan)
    from core import priority

    priority.set_self("below")
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    asyncio.run(serve(args.host, args.port))


# V9.5.2: o backend sobe escondido (sem console). Antes, se ele caía ao ligar (biblioteca faltando depois de uma
# atualização, porta ocupada), o erro sumia: a central ficava "procurando" o PC e nada dizia o porquê. Agora o
# motivo fica em logs/backend-erro.log (o scripts/socorro_subida.py lê e resolve o que dá, como instalar o que falta).
CRASH_LOG = Path(__file__).resolve().parents[1] / "logs" / "backend-erro.log"


def record_crash(text: str, path: Path = CRASH_LOG) -> None:
    try:
        path.parent.mkdir(exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"\n===== {stamp} o JARVIS caiu ao ligar =====\n{text}\n")
    except OSError:
        pass


# V9.6.8: quando o próprio Python cai (em 27/12 o Windows registrou erro de memória no processo), nada acima roda e o motivo se
# perdia. O faulthandler anota em que função cada tarefa estava: só nomes de arquivo e linha, nunca o conteúdo. O Windows também
# usa esses avisos em erros que o programa trata sozinho; por isso cada subida tem a sua linha de hora.
QUEDA_LOG = CRASH_LOG.with_name("backend-queda.log")
# Tem caminhos com o nome do usuário do Windows: não é para mandar a ninguém sem olhar antes (o próprio arquivo avisa).
QUEDA_MAX = 300_000
QUEDA_SUBIDAS, QUEDA_POR_SUBIDA = 5, 40_000  # o que fica depois da poda: o fim de cada uma das últimas subidas
QUEDA_OLHA_S = 60
_SUBIDA = "\n===== "
_AVISO = "Este arquivo tem caminhos com o nome do usuário do Windows: olhe antes de mandar para alguém.\n"


def podar_queda(path: Path, desviado: bool = False) -> bool:
    """Guarda as últimas subidas, cada uma com o começo (a hora) e o fim (onde a queda aparece). Antes o arquivo era apagado inteiro,
    e a queda da véspera ia junto. True se podou."""
    if not path.exists() or path.stat().st_size <= QUEDA_MAX:
        return False
    solto, *partes = path.read_text(encoding="utf-8", errors="replace").split(_SUBIDA)
    solto = solto.replace(_AVISO, "")
    fica = ["\n[...]\n" + solto[-QUEDA_POR_SUBIDA:]] if solto.strip() and len(partes) < QUEDA_SUBIDAS else []  # sem a linha de hora
    for p in partes[-QUEDA_SUBIDAS:]:
        hora, _, resto = p.partition("\n")
        fica.append(_SUBIDA + hora[:200] + "\n" + ("[...]\n" + resto[-QUEDA_POR_SUBIDA:] if len(resto) > QUEDA_POR_SUBIDA else resto))
    _reescrever(path, _AVISO + "".join(fica), desviado)
    return True


def _reescrever(path: Path, texto: str, desviado: bool = False) -> None:
    """No mesmo arquivo (o registro aberto continua valendo), com uma cópia ao lado: cair no meio não leva o que já estava lá."""
    copia, quase = path.with_suffix(".poda"), path.with_suffix(".poda-quase")
    quase.write_text(texto, encoding="utf-8")
    os.replace(quase, copia)  # a cópia só existe com este nome depois de inteira
    if not desviado:  # com o JARVIS ligado, quem junta é _podar_ligado, depois de fechar o desvio
        _recolher(path)


def _recolher(path: Path) -> None:
    """O que uma poda interrompida deixou ao lado volta para o registro. O que caiu durante ela está no desvio."""
    copia, desvio = path.with_suffix(".poda"), path.with_suffix(".desvio")
    if copia.exists():
        texto = copia.read_text(encoding="utf-8", errors="replace")
        with open(path, "r+" if path.exists() else "w", encoding="utf-8") as fh:
            fh.truncate(0)
            fh.write(texto)
        copia.unlink()
    if desvio.exists():
        texto = desvio.read_text(encoding="utf-8", errors="replace")
        if texto:
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(texto)
        desvio.unlink()


def _podar_ligado(path: Path, saida: IO[str]) -> bool:
    """A poda com o JARVIS ligado. Enquanto ela dura, uma queda é anotada no desvio, e não no arquivo que está sendo reescrito.
    Dê no que der, o registro volta a valer no fim."""
    if path.stat().st_size <= QUEDA_MAX:
        return False
    desvio = open(path.with_suffix(".desvio"), "a", encoding="utf-8")  # noqa: SIM115 - fechado abaixo, depois da troca
    try:
        faulthandler.enable(file=desvio, all_threads=True)
        return podar_queda(path, desviado=True)
    finally:
        faulthandler.enable(file=saida, all_threads=True)
        desvio.close()
        _recolher(path)


def _preparar_queda(path: Path) -> None:
    """Antes de abrir: recolhe o que sobrou, poda e põe o aviso no começo de um arquivo que ainda não o tem."""
    _recolher(path)
    if podar_queda(path) or not path.exists():
        return
    texto = path.read_text(encoding="utf-8", errors="replace")
    if texto and not texto.startswith(_AVISO):
        _reescrever(path, _AVISO + texto)


def anotar_queda(path: Path = QUEDA_LOG, vigiar: bool = True) -> None:
    try:
        path.parent.mkdir(exist_ok=True)
        try:
            _preparar_queda(path)
        except Exception:  # noqa: BLE001 - arrumar o arquivo pode falhar; anotar a próxima queda, não
            log.warning("Não consegui podar o registro de quedas", exc_info=True)
        novo = not path.exists() or not path.stat().st_size
        saida = open(path, "a", encoding="utf-8")  # noqa: SIM115 - vive o processo inteiro
        saida.write((_AVISO if novo else "") + f"{_SUBIDA}{time.strftime('%Y-%m-%d %H:%M:%S')} o JARVIS ligou (processo {os.getpid()}) =====\n")
        saida.flush()
        faulthandler.enable(file=saida, all_threads=True)
        if vigiar:
            threading.Thread(target=_vigiar_queda, args=(path, saida), name="registro-de-quedas", daemon=True).start()
    except OSError:
        log.warning("Não consegui preparar o registro de quedas", exc_info=True)


def _vigiar_queda(path: Path, saida: IO[str]) -> None:
    """Avisos que o Windows repete não podem encher o disco numa subida que dura dias."""
    while True:
        time.sleep(QUEDA_OLHA_S)
        try:
            _podar_ligado(path, saida)
        except Exception:  # noqa: BLE001 - tenta de novo na próxima volta
            log.warning("Não consegui podar o registro de quedas", exc_info=True)


def ensure_streams() -> None:
    """V9.5.8: o Iniciar-JARVIS.bat agora liga o backend com o pythonw (sem console), direto, sem abrir o PowerShell
    (que levava segundos com o disco frio, logo depois de entrar no Windows). No pythonw, sys.stdout e sys.stderr são
    None, e o uvicorn cai ao montar o log (chama sys.stdout.isatty()). Aqui eles viram um destino vazio, como antes,
    quando a saída ia para um console escondido. O log de verdade continua em logs/jarvis.log."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115 - vive o processo inteiro


def run() -> int:
    ensure_streams()
    anotar_queda()
    try:
        main()
    except KeyboardInterrupt:
        return 0
    except SystemExit as exc:  # o uvicorn sai com 1 quando não consegue abrir a porta
        if exc.code not in (0, None):
            record_crash(f"Saiu com o código {exc.code} (porta 8000 ocupada ou erro ao abrir o servidor).")
        return int(exc.code or 0) if isinstance(exc.code, int) else 1
    except BaseException:  # noqa: BLE001 - qualquer outra queda: registra o motivo e sai com erro
        record_crash(traceback.format_exc())
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(run())
