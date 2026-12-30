"""Infraestrutura compartilhada: token de acesso, conexões WebSocket e tarefas em segundo plano."""

import logging
import asyncio
import contextlib
import contextvars
import secrets
from fastapi import WebSocket
from config import settings

log = logging.getLogger("jarvis.runtime")


def get_or_create_access_token() -> str:
    """Carrega o token de acesso persistido ou gera um novo na primeira execução."""
    if settings.ACCESS_TOKEN_FILE.exists():
        try:
            token = settings.ACCESS_TOKEN_FILE.read_text(encoding="utf-8").strip()
            if token:
                return token
        except Exception:
            log.exception("Falha ao ler token de acesso existente")
    token = secrets.token_urlsafe(32)
    try:
        settings.ACCESS_TOKEN_FILE.write_text(token, encoding="utf-8")
    except Exception:
        log.exception("Falha ao salvar token de acesso")
    return token


ACCESS_TOKEN = get_or_create_access_token()


LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}
# V6.3: túneis (Cloudflare, ngrok, proxies) entregam a conexão a partir de 127.0.0.1, mas o pedido veio
# da internet. Com estes cabeçalhos, a conexão NUNCA conta como "este PC" (exige a chave, não ganha a chave).
_PROXY_HEADERS = ("cf-connecting-ip", "cf-ray", "x-forwarded-for", "x-forwarded-host", "x-real-ip", "forwarded")


def is_local_conn(conn) -> bool:
    """O pedido (HTTP ou WebSocket) veio mesmo deste PC? Falso para qualquer coisa que passou por túnel."""
    client = getattr(conn, "client", None)
    host = client.host if client else ""
    if host not in LOCAL_HOSTS:
        return False
    try:
        headers = conn.headers
        return not any(h in headers for h in _PROXY_HEADERS)
    except Exception:  # noqa: BLE001
        return True


def describe_device(ip: str, user_agent: str, local: bool) -> dict:
    """V5.5: nome amigável do aparelho a partir do user agent ("Celular · SM-A546E", "Este PC")."""
    import re
    import time as _time

    ua = user_agent or ""
    app = "JarvisApp/" in ua
    model = ""
    m = re.search(r"Android [\d.]+; (?:[a-z]{2}-[a-z]{2}; )?([^;)]+?)(?: Build/[^;)]*)?[;)]", ua)
    if m:
        model = m.group(1).strip()
        if model.lower() in ("k", "wv"):  # Chrome novo esconde o modelo ("Android 10; K")
            model = ""
    if "JarvisDesktop/" in ua:  # V8.0: o JARVIS.exe (não ouve pelo navegador: o ouvido do PC continua atendendo)
        kind, name = "desktop", "App JARVIS (Windows)"
    elif app:
        kind, name = "app", f"Celular · {model}" if model else "Celular (app JARVIS)"
    elif local:
        kind, name = "pc", "Este PC"
    elif "Android" in ua or "iPhone" in ua:
        kind, name = "browser", f"Navegador do celular{' · ' + model if model else ''}"
    else:
        kind, name = "browser", "Outro computador"
    return {"kind": kind, "name": name, "ip": ip, "since": _time.time()}


SEND_TIMEOUT_S = 2.0  # V8.11: prazo para cada aparelho receber um aviso pelo WebSocket


async def _close_quietly(ws: WebSocket) -> None:
    """Fecha a conexão travada para o aparelho perceber e reconectar (o frontend já faz isso sozinho)."""
    try:
        await asyncio.wait_for(ws.close(code=1011), timeout=SEND_TIMEOUT_S)
    except Exception:  # noqa: BLE001
        pass


class ConnectionManager:
    """Mantém os WebSockets abertos e distribui eventos para todos."""

    def __init__(self) -> None:
        self.connections: set[WebSocket] = set()
        self.meta: dict[int, dict] = {}  # V5.5: aparelho de cada conexão (id(ws) -> dados)
        self.chaves: dict[int, str] = {}  # V9.6.3 (mobile): chave de aparelho que abriu cada conexão

    @staticmethod
    def is_local(ws: WebSocket) -> bool:
        return is_local_conn(ws)

    async def send_local(self, event: dict) -> int:
        """Envia SOMENTE para conexões deste computador (câmera ao vivo nunca vai para a rede)."""
        targets = [ws for ws in list(self.connections) if self.is_local(ws)]
        results = await asyncio.gather(*(self._send(ws, event) for ws in targets))
        return sum(1 for ok in results if ok)

    async def connect(self, ws: WebSocket, aparelho: str = "") -> None:
        await ws.accept()
        self.connections.add(ws)
        self.chaves[id(ws)] = aparelho
        host = ws.client.host if getattr(ws, "client", None) else ""
        try:
            ua = ws.headers.get("user-agent", "")
        except Exception:  # noqa: BLE001
            ua = ""
        self.meta[id(ws)] = describe_device(host, ua, is_local_conn(ws))
        if is_local_conn(ws):
            from modules import access

            access.central_abriu()  # V9.6.8: por quanto tempo a central ficou fechada

    def disconnect(self, ws: WebSocket) -> None:
        era_daqui = ws in self.connections and self.is_local(ws)
        self.connections.discard(ws)
        if era_daqui and not any(self.is_local(c) for c in self.connections):
            from modules import access

            access.central_fechou()
        self.meta.pop(id(ws), None)
        self.chaves.pop(id(ws), None)

    async def derruba(self, aparelho: str | None = None) -> int:
        """V9.6.3 (mobile): fecha a conexão ao vivo do aparelho removido (None = todos os de fora). Antes a chave parava de
        valer, mas a tela que já estava aberta continuava recebendo as conversas até ser fechada."""
        alvos = [ws for ws in list(self.connections)
                 if not self.is_local(ws) and (aparelho is None or self.chaves.get(id(ws)) == aparelho)]
        for ws in alvos:
            self.disconnect(ws)
        await asyncio.gather(*(_close_quietly(ws) for ws in alvos))
        return len(alvos)

    def devices(self) -> list[dict]:
        """V5.5: aparelhos conectados agora, sem repetir (várias abas do mesmo aparelho contam uma vez)."""
        seen: dict[str, dict] = {}
        for ws in list(self.connections):
            info = self.meta.get(id(ws))
            if not info:
                continue
            key = f"{info['kind']}|{info['ip']}|{info['name']}"
            if key not in seen or info["since"] < seen[key]["since"]:
                seen[key] = info
        order = {"pc": 0, "app": 1, "browser": 2}
        return sorted(seen.values(), key=lambda d: (order.get(d["kind"], 9), d["since"]))

    async def broadcast(self, event: dict) -> int:
        """Envia a todas as telas. Devolve quantas receberam (V9.6.3: o resumo só sai da fila se alguém recebeu).

        Com "so_pc": True no aviso (V9.6.3, mobile), só as telas deste PC. Antes, a resposta do diário de saúde pedida no PC aparecia também
        no celular que estivesse com a central aberta."""
        note_island(event)  # V8.0: a ilha do JARVIS.exe mostra o estado e a última resposta
        targets = list(self.connections)
        from modules import modo_gamer

        if modo_gamer.segura_evento(event):  # V9.6.3: nenhum aviso por cima do jogo; o celular continua recebendo
            targets = [ws for ws in targets if not self.is_local(ws)]
        event = modo_gamer.sem_aviso_junto(event)
        from modules import prefs, so_no_pc

        event = prefs.evento_publico(event)

        fora = so_no_pc.para_fora(event, so_neste_pc())
        envios = [(ws, event if self.is_local(ws) else fora) for ws in targets]
        envios = [(ws, ev) for ws, ev in envios if ev is not None]
        if len(envios) == 1:
            return int(await self._send(*envios[0]))
        if envios:
            # V8.11: todos ao mesmo tempo. Antes um por vez: um celular lento no Wi-Fi atrasava a tela do PC.
            return sum(await asyncio.gather(*(self._send(ws, ev) for ws, ev in envios)))
        return 0

    async def _send(self, ws: WebSocket, event: dict) -> bool:
        """V8.11: envia com prazo. Conexão morta ou travada sai da lista (o aparelho reconecta sozinho)."""
        try:
            await asyncio.wait_for(ws.send_json(event), timeout=SEND_TIMEOUT_S)
            return True
        except asyncio.TimeoutError:
            log.warning("Aparelho %s não recebeu o aviso em %.1f s; desconectando.",
                        (self.meta.get(id(ws)) or {}).get("name", "?"), SEND_TIMEOUT_S)
            self.disconnect(ws)
            track(_close_quietly(ws))
            return False
        except Exception:  # noqa: BLE001 - conexão morta
            self.disconnect(ws)
            return False


# V8.0: o que a ilha do JARVIS.exe mostra (estado e última resposta), sem depender de WebSocket
ISLAND: dict = {"estado": "idle", "estado_em": 0.0, "resposta": "", "resposta_em": 0.0, "so_pc": False}
STUCK_STATE_S = 45  # V8.5.0: "Pensando…"/"Falando…" sem novidade por mais que isso (e nada rodando) = parado


def island_state(now: float | None = None) -> str:
    """O estado da ilha, sem ficar preso: se o aviso de "parado" se perdeu (ex.: a voz falhou no meio), depois
    de STUCK_STATE_S sem nada rodando volta para "idle"."""
    import time as _time

    from core import session

    estado = ISLAND.get("estado", "idle")
    if estado == "idle":
        return estado
    now = _time.time() if now is None else now
    if now - float(ISLAND.get("estado_em") or 0) > STUCK_STATE_S and not session.busy:
        return "idle"
    return estado


def note_island(event: dict) -> None:
    import time as _time

    kind = event.get("type") if isinstance(event, dict) else None
    if kind == "state" and isinstance(event.get("state"), str):
        ISLAND["estado"] = event["state"][:20]
        ISLAND["estado_em"] = _time.time()
    elif kind == "response" and isinstance(event.get("text"), str) and event["text"].strip():
        ISLAND["resposta"] = " ".join(event["text"].split())[:220]
        ISLAND["resposta_em"] = _time.time()
        ISLAND["so_pc"] = bool(event.get("so_pc")) or so_neste_pc()


manager = ConnectionManager()


# V9.6.3 (mobile): o pedido em andamento só pode aparecer neste PC? O turno põe aqui um bilhete que todas as tarefas dele
# enxergam (voz, cartões atrasados, texto da IA chegando aos poucos); a habilidade só marca.
_turno: contextvars.ContextVar[dict | None] = contextvars.ContextVar("turno_so_neste_pc", default=None)


# O bilhete nasce com o pedido (comecar_turno) ou, fora dele, com um trecho (turno_proprio: rotina no horário, missão, botão da
# tela), e morre junto. Antes, marcar sem pedido em andamento deixava a marca no laço de fundo, e tudo o que ele avisasse dali em
# diante deixava de chegar ao celular.
def comecar_turno() -> None:
    _turno.set({"so_pc": False})


def em_pedido() -> bool:
    """Alguém pediu isto agora? Falso para aviso, rotina no horário e missão (o bilhete deles é avulso)."""
    t = _turno.get()
    return t is not None and not t.get("avulso")


def em_turno() -> bool:
    """Há um bilhete (pedido, rotina no horário ou missão) que possa levar a marca de "só neste PC"?"""
    return _turno.get() is not None


def bilhete_avulso() -> None:
    """Para uma tarefa com contexto só dela (uma missão)."""
    _turno.set({"so_pc": False, "avulso": True})


@contextlib.contextmanager
def turno_proprio():
    """Um trecho com o próprio bilhete, se ainda não houver um."""
    if _turno.get() is not None:
        yield
        return
    t = _turno.set({"so_pc": False, "avulso": True})
    try:
        yield
    finally:
        _turno.reset(t)


def marcar_so_neste_pc() -> None:
    t = _turno.get()
    if t is None:
        log.warning("Marca de \"só neste PC\" fora de um pedido: ignorada (use runtime.turno_proprio).")
        return
    t["so_pc"] = True


def so_neste_pc() -> bool:
    return bool((_turno.get() or {}).get("so_pc"))


# ---------------------------------------------------------------- V4.5: avisos para o celular
# Fila curta (em memória) do que vale notificar no app Android: lembretes, água, gatilhos e Modo
# Torcedor. O app consulta /api/mobile/notifications com a chave de pareamento.
import collections  # noqa: E402
import itertools  # noqa: E402
import time  # noqa: E402

_notify_ids = itertools.count(1)
NOTIFY_FEED: collections.deque[dict] = collections.deque(maxlen=50)
_feed_loaded = False


def _ensure_feed() -> None:
    """V6.5.4: na primeira vez, recupera do disco os avisos de antes do reinício (e continua a numeração)."""
    global _feed_loaded, _notify_ids
    if _feed_loaded:
        return
    _feed_loaded = True
    from modules import phone_feed

    saved = phone_feed.load()
    if saved:
        known = {n["id"] for n in NOTIFY_FEED}
        merged = sorted([n for n in saved if n["id"] not in known] + list(NOTIFY_FEED), key=lambda n: n["id"])
        NOTIFY_FEED.clear()
        NOTIFY_FEED.extend(merged[-NOTIFY_FEED.maxlen:])
    top = max((n["id"] for n in NOTIFY_FEED), default=0)
    _notify_ids = itertools.count(top + 1)


# V9.6.3: o celular pareado é do dono. De outro perfil só passam a segurança do PC e o recado mandado para todos.
CELULAR_DE_TODOS = {"security", "system", "announce"}


# V9.6.3 (mobile): de qual lembrete é o aviso. O celular agenda os lembretes nele mesmo e usa isto para não avisar duas vezes
ref_do_aviso: contextvars.ContextVar[str] = contextvars.ContextVar("ref_do_aviso", default="")


def notify(kind: str, title: str, body: str, photo: str | None = None, perfil: str | None = None, categoria: str = "",
           assunto: str = "") -> dict:
    """Guarda um aviso para o celular. kind: reminder | water | trigger | fan | news | handoff (V9.6) | security.

    categoria (V9.6.3, mobile) = a da central de atenção; com ela, modules/celular.py diz se o aviso notifica ou espera o app abrir.
    assunto (V9.6.3, mobile) = a identidade do episódio quando o título não serve (a mesma pessoa na câmera pode ter dois títulos).
    V9.6.2: photo = nome da foto de quem não foi reconhecido (data/intruders); o app abre a foto ao tocar no aviso."""
    from modules import profiles

    # perfil = de quem é o aviso (sem ele, profiles.origem()), que pode não ser quem está na central agora
    if kind not in CELULAR_DE_TODOS and (perfil or profiles.origem()) != profiles.OWNER_ID:
        return {"id": 0, "kind": kind}
    _ensure_feed()
    from modules import celular

    with celular.TRAVA:  # olhar, pôr na fila e anotar é um passo só: dois avisos juntos do mesmo assunto viram um
        return _notify(kind, title, (body or "").strip(), photo, categoria, assunto or ("foto" if photo else ""))


def _notify(kind: str, title: str, corpo: str, photo: str | None, categoria: str, assunto: str) -> dict:
    from modules import celular

    chave = celular.episodio(kind, categoria, title, corpo, assunto)
    if celular.repetido(kind, categoria, chave, ref_do_aviso.get()):
        return {**next((n for n in reversed(NOTIFY_FEED) if n.get("chave") == chave), {"id": 0, "kind": kind}), "repetido": True}
    title, corpo = celular.texto_para_fora(kind, categoria, title, corpo)
    item = {"id": next(_notify_ids), "ts": time.time(), "kind": kind, "title": title, "body": corpo,
            "nivel": celular.nivel(kind, categoria), "chave": chave}
    if ref_do_aviso.get():
        item["ref"] = ref_do_aviso.get()
    acao = celular.pedir(kind, categoria)
    if acao:
        item["pedir"] = acao
    if photo:
        item["photo"] = photo
    NOTIFY_FEED.append(item)
    from modules import phone_feed

    phone_feed.save(NOTIFY_FEED)
    celular.repetido(kind, categoria, chave, ref_do_aviso.get(), anotar=True)
    return item


def notifications_since(since: int) -> dict:
    _ensure_feed()
    fila = list(NOTIFY_FEED)  # uma leitura só: um aviso que chegasse no meio ficava fora da lista e dentro do "último"
    items = [n for n in fila if n["id"] > since]
    latest = fila[-1]["id"] if fila else 0
    return {"items": items, "latest": latest}


background_tasks: set[asyncio.Task] = set()


service_tasks: set[asyncio.Task] = set()


def track(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    background_tasks.add(task)
    task.add_done_callback(background_tasks.discard)
    return task


_mantidas: set[asyncio.Task] = set()


def manter(coro) -> asyncio.Task:
    """V9.6.8: tarefa curta que o Cancelar não corta: ela arruma o que ficou (música, janela dos cartões, pausa do briefing).
    Antes o Cancelar matava também quem ia calar a música, e ela seguia tocando sozinha."""
    task = asyncio.create_task(coro)
    _mantidas.add(task)
    task.add_done_callback(_mantidas.discard)
    return task


def track_service(coro) -> asyncio.Task:
    """Aceita a corrotina ou (V9.6.3) a função do laço: com a função, ele é religado se cair ou travar (modules/recuperacao.py)."""
    from modules import consumo, recuperacao

    if not asyncio.iscoroutine(coro):
        coro = recuperacao.vigiar(coro.__name__, coro)
    ctx = contextvars.copy_context()  # V9.6.3: o medidor sabe de quem é o trabalho
    ctx.run(consumo.marcar, consumo.parte_do_servico(getattr(coro, "__name__", "")))
    task = asyncio.create_task(coro, context=ctx)
    service_tasks.add(task)
    task.add_done_callback(service_tasks.discard)
    return task


async def doing(text: str) -> None:
    """V9.1.2: conta para as telas o que o JARVIS está fazendo ("pensando com a IA", "esperando o pedido anterior").

    Antes a central só mostrava PROCESSANDO e, depois de 25 s, "Está demorando", sem dizer com o quê.
    """
    from core import session

    session.doing = (text or "")[:120]
    try:
        await manager.broadcast({"type": "doing", "text": session.doing})
    except Exception:  # noqa: BLE001 - o aviso na tela nunca atrapalha o pedido
        log.debug("Aviso do que estou fazendo não foi para a tela", exc_info=True)
