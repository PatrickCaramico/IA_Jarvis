"""Skills da playlist do Spotify (V9.6.2): ver e navegar na lista que está tocando, por voz.

Frases:
- "Jarvis, mostra a playlist" / "mostra minhas playlists": abre a janela do Spotify, já expandida, no aparelho
  que pediu (evento open_panel "spotify") e diz o nome da playlist e a faixa atual.
- "toca a próxima da lista": avança e diz o nome da faixa que entrou.
- "toca a música Evidências dessa playlist": acha a faixa na lista atual e toca a partir dela, sem perder a
  playlist (o resto continua depois, como no app).

Tocar exige Spotify Premium e um aparelho com o Spotify aberto; quando falta, o JARVIS diz com calma o que fazer.
O acesso à API fica em `modules/spotify_lista.py` (com cache curto e prazo).
"""
from __future__ import annotations

import asyncio
import logging

import requests

from core.skills import Permission, SkillContext, SkillResult, skill
from modules import spotify, spotify_lista

log = logging.getLogger("jarvis.skills.spotify_playlist")

NOT_CONNECTED = "O Spotify ainda não está conectado, senhor. Abri a janela dele para o senhor conectar."
SPEECH_BY_CODE = {
    "premium": "Para escolher a música, o Spotify exige uma conta Premium, senhor.",
    "no_device": "Não achei o Spotify aberto em nenhum aparelho, senhor. Abra o Spotify e peça de novo.",
    "scope": "Preciso que o senhor conecte o Spotify de novo, pela janela dele: há uma permissão nova para as playlists.",
    "not_listable": "O Spotify não deixa listar as faixas desta seleção, senhor.",
}
FAIL = "O Spotify não respondeu agora, senhor. Tente de novo em instantes."


def _speech_for(exc: Exception) -> str:
    """Frase calma para cada falha; o detalhe técnico vai para o log."""
    if isinstance(exc, spotify.SpotifyError):
        return SPEECH_BY_CODE.get(exc.code, FAIL)
    if isinstance(exc, requests.HTTPError):
        status = exc.response.status_code if exc.response is not None else 0
        if status == 403:
            return SPEECH_BY_CODE["premium"]
        if status == 404:
            return SPEECH_BY_CODE["no_device"]
    if isinstance(exc, RuntimeError):  # token expirado ou sem conexão
        return "A conexão com o Spotify expirou, senhor. Conecte de novo pela janela dele."
    return FAIL


def _ready() -> bool:
    return spotify.configured() and spotify.connected()


async def _open_window(ctx: SkillContext, view: str = "expanded") -> None:
    await ctx.broadcast({"type": "open_panel", "panel": "spotify", "view": view, "client_id": ctx.device})


def _by(track: dict) -> str:
    return f"{track['title']}, de {track['artist']}" if track.get("artist") else track["title"]


@skill(
    name="mostrar_playlist",
    title="mostrar a playlist",
    description=("Abre a janela do Spotify expandida, com a lista de faixas da playlist ou do álbum que está tocando, "
                 "a fila e as playlists do usuário. Use quando ele pedir para ver a playlist ou a lista de músicas."),
    permission=Permission.READ,
    timeout=35,
    triggers=[r"\b(?:mostra|mostre|abre|abra|exibe|exiba|ver|ve)\s+(?:a\s+|essa\s+|esta\s+)?"
              r"(?:playlist|lista de musicas|lista do spotify)(?:\s+(?:atual|tocando|do spotify|que (?:esta|ta) tocando))?$",
              r"\b(?:mostra|mostre|abre|abra|lista|liste|quais sao)\s+(?:as\s+)?minhas\s+playlists\b"],
    examples=["Jarvis, mostra a playlist", "mostra minhas playlists"],
)
async def mostrar_playlist(ctx: SkillContext) -> SkillResult:
    await _open_window(ctx)
    if not _ready():
        return SkillResult(speech=NOT_CONNECTED)
    try:
        data = await asyncio.to_thread(spotify_lista.current_list)
    except Exception as exc:  # noqa: BLE001 - a janela já abriu; a fala diz o próximo passo
        log.warning("Playlist do Spotify indisponível: %s", exc, exc_info=not isinstance(exc, spotify.SpotifyError))
        return SkillResult(speech=f"Abri a janela do Spotify, senhor. {_speech_for(exc)}")
    player, lista = data["player"], data["context"]
    if player.get("state") == "idle":
        return SkillResult(speech="Abri as suas playlists, senhor. Nada está tocando agora; é só escolher uma.")
    now = _by(player["track"]) if player.get("track", {}).get("title") else ""
    if not lista.get("listable"):
        return SkillResult(speech=f"Abri a janela do Spotify, senhor. Está tocando {now}; esta seleção não tem lista "
                                  "de faixas, mas a fila aparece lá.")
    names = [t["title"] for t in lista["tracks"][:15]]
    return SkillResult(
        speech=f"Abri a playlist {lista['name']}, senhor: {lista['total']} faixas, e agora toca {now}.",
        data={"playlist": lista["name"], "faixas": lista["total"], "tocando": now, "primeiras": names},
    )


@skill(
    name="proxima_da_lista",
    title="tocar a próxima da lista",
    description="Pula para a próxima faixa da playlist ou da fila do Spotify e diz qual entrou.",
    permission=Permission.ACTION,
    timeout=25,
    triggers=[r"\b(?:toca|toque|tocar|pula|pule|passa|passe|vai)\s+(?:pra\s+|para\s+)?(?:a\s+)?proxima\s+"
              r"(?:musica\s+|faixa\s+)?(?:da|dessa|desta|na)\s+(?:lista|playlist|fila)\b",
              r"^(?:jarvis\s+)?proxima\s+(?:musica\s+|faixa\s+)?da\s+(?:lista|playlist|fila)$"],
    examples=["toca a próxima da lista"],
)
async def proxima_da_lista(ctx: SkillContext) -> SkillResult:
    if not _ready():
        await _open_window(ctx, "normal")
        return SkillResult(speech=NOT_CONNECTED)
    try:
        upcoming = await asyncio.to_thread(spotify_lista.next_in_list)
    except Exception as exc:  # noqa: BLE001
        log.warning("Próxima da lista falhou: %s", exc, exc_info=not isinstance(exc, spotify.SpotifyError))
        return SkillResult(speech=_speech_for(exc))
    if upcoming:
        return SkillResult(speech=f"Próxima da lista, senhor: {_by(upcoming)}.")
    return SkillResult(speech="Pulei para a próxima, senhor.")


@skill(
    name="tocar_da_playlist",
    title="tocar uma música da playlist",
    description=("Toca uma música específica da playlist ou do álbum que está tocando no Spotify, sem sair da "
                 "playlist. Use quando o usuário pedir 'toca X dessa playlist' ou 'toca X da lista'."),
    permission=Permission.ACTION,
    timeout=40,
    triggers=[r"\b(?:toca|toque|tocar|bota|coloca|poe)\s+(?:a\s+)?(?:musica\s+|faixa\s+|cancao\s+)?"
              r"(?P<musica>(?!proxima\b|anterior\b|seguinte\b).+?)\s+(?:dessa|desta|da|nessa|nesta|na)\s+"
              r"(?:playlist|lista)(?:\s+(?:atual|que (?:esta|ta) tocando))?$"],
    params={"type": "object",
            "properties": {"musica": {"type": "string", "description": "Nome (ou parte do nome) da música da lista."}},
            "required": ["musica"]},
    examples=["toca a música Evidências dessa playlist"],
)
async def tocar_da_playlist(ctx: SkillContext, musica: str) -> SkillResult:
    if not _ready():
        await _open_window(ctx, "normal")
        return SkillResult(speech=NOT_CONNECTED)
    try:
        data = await asyncio.to_thread(spotify_lista.current_list)
        lista = data["context"]
        if not lista.get("listable"):
            return SkillResult(speech="Agora não há uma playlist com lista de faixas tocando, senhor. "
                                      "Peça para tocar uma playlist e depois escolha a música.")
        found = spotify_lista.find_track(lista["tracks"], musica)
        if not found:
            return SkillResult(speech=f"Não achei {musica} na playlist {lista['name']}, senhor.")
        await asyncio.to_thread(spotify_lista.play_in_context, lista["uri"], found["uri"])
    except Exception as exc:  # noqa: BLE001
        log.warning("Tocar da playlist falhou: %s", exc, exc_info=not isinstance(exc, spotify.SpotifyError))
        return SkillResult(speech=_speech_for(exc))
    return SkillResult(speech=f"Tocando {_by(found)}, senhor, e a playlist segue dali.")
