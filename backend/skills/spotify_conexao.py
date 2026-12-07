"""V9.6.2: serviço de fundo que mantém a conexão com o Spotify viva.

Antes o token (vale 1 h) só era renovado no meio de um pedido, no último minuto; se a rede soluçasse nessa hora, o
pedido virava "autorize novamente". Agora este serviço renova o token com 5 min de folga, sem ninguém pedir, e
tenta de novo na rodada seguinte quando a falha é passageira. Acesso revogado (só conectando de novo) vai uma vez
para o registro de eventos, para a central avisar. Não tem frase nem função para a IA: é só o serviço.
"""
from __future__ import annotations

import asyncio
import logging

from core.skills import service

log = logging.getLogger("jarvis.skills.spotify_conexao")

CHECK_EVERY_S = 120  # o token dura 1 h e a folga é de 5 min: 2 min entre rodadas sobra
_warned = {"lost": False}


async def check_once() -> str:
    """Uma rodada (testada): renova se precisar e avisa uma vez quando a conexão foi desfeita."""
    from modules import event_log, spotify

    result = await asyncio.wait_for(asyncio.to_thread(spotify.keep_alive), timeout=40)
    if result == "lost" and not _warned["lost"]:
        _warned["lost"] = True
        event_log.add("error", "Spotify desconectado", "O Spotify recusou a renovação. Conecte de novo na janela do Spotify.")
    elif result in ("renewed", "fresh"):
        _warned["lost"] = False
    return result


@service("spotify_conexao")
async def spotify_keep_alive() -> None:
    await asyncio.sleep(20)  # deixa o JARVIS terminar de ligar
    while True:
        try:
            await check_once()
        except Exception:  # noqa: BLE001
            log.exception("Manter o Spotify conectado falhou nesta rodada")
        await asyncio.sleep(CHECK_EVERY_S)
