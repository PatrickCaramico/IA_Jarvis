"""Servidor FastAPI do JARVIS v4.2: composição do app.

O código foi dividido por área (refatoração 4.2):
- core/: estado, fala, tarefas de fundo, motor de conversa e cartões reativos;
- routes/: uma APIRouter por área (acesso, água, foco, integrações...).
Este arquivo só configura o log, o middleware de segurança, o CORS e inclui as rotas.
"""
import asyncio
import inspect
import logging
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from config import settings
from modules import access, alarms, cloud_sync, reminders, tts

# Configuração de logging em console e arquivo rotativo
_file_handler = RotatingFileHandler(
    settings.LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
)
_file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
_console_handler = logging.StreamHandler()
_console_handler.setFormatter(logging.Formatter("%(asctime)s %(name)s: %(message)s"))
logging.basicConfig(
    level=logging.INFO,
    handlers=[_console_handler, _file_handler],
)
log = logging.getLogger("jarvis.main")
# V9.4.2: o urllib3 registrava cada nova tentativa de rede ("Retrying ...") como aviso; a falha final já é registrada
# pelo módulo que pediu (clima, notícias, nuvem). Só os erros dele continuam no log.
logging.getLogger("urllib3").setLevel(logging.ERROR)

# Importados depois do log para que os módulos já usem a configuração acima.
from core import runtime, watchers  # noqa: E402
from core.runtime import ConnectionManager, manager  # noqa: E402,F401 - reexportados (testes, compatibilidade)
from routes import access as access_routes  # noqa: E402
from routes import fan, health, info, integrations, mobile, productivity, profile, profiles, search, system, water  # noqa: E402
from routes import agent_chat as agent_chat_routes  # noqa: E402
from routes import world as world_routes  # noqa: E402
from routes import desk as desk_routes  # noqa: E402
from routes import desktop as desktop_routes  # noqa: E402
from routes import photo as photo_routes  # noqa: E402
from routes import security as security_routes  # noqa: E402
from routes import skills as skills_routes  # noqa: E402
from routes import setup as setup_routes  # noqa: E402  (V9.6.2: primeiro uso guiado)
from routes import perfil as perfil_routes  # noqa: E402  (V9.6.2: perfil vivo, "O que eu sei de você")
from routes import pdf as pdf_routes  # noqa: E402  (V9.6.2: leitor de PDF da conversa)
from routes import biblioteca as biblioteca_routes  # noqa: E402  (V9.6.2: biblioteca de PDFs)
from routes import familia as familia_routes, hud as hud_routes  # noqa: E402
from routes import anotacoes as anotacoes_routes  # noqa: E402  (V9.6.3: segundo cérebro)
from routes import acoes as acoes_routes  # noqa: E402  (V9.6.3: histórico de ações)
from routes import diario_saude as diario_saude_routes  # noqa: E402  (V9.6.3, Baymax)
from routes import calendario as calendario_routes  # noqa: E402  (V9.6.5)
from routes import telao as telao_routes  # noqa: E402  (V9.6.8: cartões na segunda tela)
from routes import microfone as microfone_routes  # noqa: E402  (V9.6.3)
from version import VERSION  # noqa: E402


def quiet_connection_reset(loop: asyncio.AbstractEventLoop, context: dict) -> None:
    """V9.4.2: no Windows, quando a central, o celular ou o navegador fecham a conexão de repente, o asyncio registra
    "ConnectionResetError [WinError 10054]" como ERRO com o rastro inteiro (era o erro mais repetido do log, centenas
    de vezes, sem nada quebrado). Esse caso vira uma linha de depuração; qualquer outro erro segue como antes."""
    exc = context.get("exception")
    if isinstance(exc, (ConnectionResetError, ConnectionAbortedError)) and "_call_connection_lost" in str(context.get("message", "")) + str(context.get("handle", "")):
        log.debug("Conexão fechada pelo outro lado (%s)", exc)
        return
    loop.default_exception_handler(context)


@asynccontextmanager
async def lifespan(app: FastAPI):
    asyncio.get_running_loop().set_exception_handler(quiet_connection_reset)
    from modules import consumo

    consumo.instalar(asyncio.get_running_loop())  # V9.6.3: as tarefas em segundo plano contam quanto cada parte gasta
    try:  # V8.12.2: voltando de uma atualização com a central liberada: continua liberada
        await asyncio.to_thread(access.resume_after_restart)
    except Exception:  # noqa: BLE001 - na dúvida, liga bloqueado (como sempre)
        log.exception("Falha ao retomar o acesso depois da atualização")
    runtime.track_service(reminders.reminder_worker_loop)
    runtime.track_service(alarms.worker_loop)  # V5.1: alarmes (despertador)
    runtime.track_service(watchers.fan_watcher_loop)
    runtime.track_service(watchers.water_watcher_loop)
    runtime.track_service(watchers.triggers_watcher_loop)
    runtime.track_service(watchers.notifications_watcher_loop)
    runtime.track_service(watchers.news_watcher_loop)  # V6.5: notícias novas no celular
    runtime.track_service(cloud_sync.sync_loop)  # V6.6: modo nuvem (celular com o notebook desligado)
    from modules import fin_control

    runtime.track_service(fin_control.alerts_loop)  # V7.10: vencimentos (3 dias antes e no dia) e orçamento
    from modules import world_data

    runtime.track_service(world_data.alerts_loop)  # V7.11: chuva forte, queimada/terremoto perto e ISS visível
    from modules import desk

    runtime.track_service(desk.habits_loop)  # V8.0: lembretes dos hábitos (Modo Desk)
    runtime.track_service(desk.clipboard_loop)  # V8.0: Copiados (só no Windows)
    from modules import auto_update

    runtime.track_service(auto_update.auto_update_loop)  # V8.5.0: atualiza sozinho com o JARVIS parado
    from modules import always_on

    runtime.track_service(access.vigiar_prazo)  # V9.6.8: a sessão vence também com a central aberta e parada
    runtime.track_service(always_on.always_on_loop)  # V8.12.3: liga com o Windows, PC acordado e guardião
    from modules import ligar_desligar

    # V9.6.2: "Sistema ligado, senhor" (só ao entrar no Windows, com a central bloqueada) e a despedida ao desligar
    runtime.track_service(ligar_desligar.servico())  # espera o Windows desligar: não religa
    from modules import microfone

    runtime.track_service(microfone.servico)  # V9.6.3: começa fechado; estado honesto e um aviso só

    async def back_to_normal_priority() -> None:  # V8.7.2: depois de ligado, o JARVIS volta à prioridade normal
        await asyncio.sleep(60)
        from core import priority

        priority.set_self("normal")

    runtime.track(back_to_normal_priority())
    runtime.track(tts.preload())  # V4.4: voz carrega depois que o servidor já está no ar
    from core import speech
    from modules import phrases, tools

    runtime.track(tts.adiantar(phrases.POOLS["unlock_hello"], volumes=speech.volumes_da_saudacao()))  # V9.6.8: a saudação do desbloqueio sai na hora
    runtime.track(tools.restore_timers())  # V6.7.1: timers que estavam correndo antes do reinício
    from core.skills import registry as skills_registry

    skills_registry.load()  # V8.11: Skills plug-and-play (backend/skills/)
    skills_registry.start_services(runtime.track_service)

    async def warm_camera_libs() -> None:
        """V9.4.1: OpenCV e numpy carregam em segundo plano, com o servidor já respondendo (antes seguravam a subida)."""
        await asyncio.sleep(3)
        from core.lazy import warm
        from modules import face

        try:
            await asyncio.to_thread(warm, face.np, face.cv2)
        except Exception:  # noqa: BLE001 - sem OpenCV: o rosto avisa quando for usado
            log.exception("Não consegui pré-carregar o OpenCV")
            return
        # V9.6.2: modelos, aquecimento das redes e vetores das fotos também já ficam prontos. Antes, o primeiro
        # escaneamento ao abrir a central pagava tudo isso (5,6 s medidos no PC; agora 2,2 s).
        try:
            from modules import profiles

            refs = profiles.face_refs() if profiles.count() > 1 else None
            await asyncio.wait_for(asyncio.to_thread(face.preload, refs), timeout=180)
        except Exception:  # noqa: BLE001 - sem o pré-carregamento, o escaneamento prepara tudo na hora, como antes
            log.exception("Não consegui deixar o reconhecimento facial pronto em segundo plano")

    runtime.track(warm_camera_libs())

    async def refresh_launcher() -> None:
        """V9.5.3: o atalho jarvis:// antigo vira o novo (que entende o ⟳ ATUALIZAR E LIGAR da central)."""
        from modules import launcher_protocol

        try:
            await asyncio.to_thread(launcher_protocol.refresh)
        except Exception:  # noqa: BLE001 - sem o atalho novo, o LIGAR continua funcionando como antes
            log.exception("Não consegui atualizar o atalho jarvis://")

    runtime.track(refresh_launcher())
    from core import startup_timing

    startup_timing.mark_ready()  # V9.4.1: quanto tempo levou para ligar (vai para o log e para o /api/health)
    yield
    for task in list(runtime.service_tasks):
        if not task.done():
            task.cancel()


app = FastAPI(title="JARVIS Assistant", version=VERSION, lifespan=lifespan)


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    if request.method == "OPTIONS":
        return await call_next(request)

    is_local = runtime.is_local_conn(request)  # V6.3: túnel não conta como "este PC"

    dev = None
    if not is_local:
        if not settings.NETWORK_MODE:
            return JSONResponse(
                status_code=403,
                content={"detail": "Acesso externo não permitido. O modo rede está desativado."},
            )
        # V7.7: com https ligado, a chave de acesso não viaja por http na rede (só as páginas públicas)
        from modules import tls

        if request.url.scheme == "http" and tls.enabled():
            plain_ok = request.url.path.rstrip("/") in mobile.HTTP_OK_WITH_HTTPS
            if not plain_ok:
                host = request.url.hostname or "IP-DO-PC"
                return JSONResponse(status_code=403, content={
                    "detail": f"Conexão sem criptografia recusada. Abra o JARVIS por https://{host}:{tls.FRONT_HTTPS_PORT}.",
                    "code": "https_required"})
        from modules import device_access

        ip = request.client.host if request.client else "?"
        # V7.6: endereço bloqueado por tentativas suspeitas
        wait = device_access.blocked_for(ip)
        if wait:
            return JSONResponse(status_code=429, content={
                "detail": f"Aparelho bloqueado por tentativas suspeitas. Tente de novo em {max(1, wait // 60)} min.",
                "code": "blocked"})
        token = request.headers.get("X-Jarvis-Token") or request.query_params.get("token")
        # V4.5: página de download do app e o APK abrem no celular antes do pareamento (sem token).
        # Não dão acesso a nada do JARVIS; o pareamento (/api/mobile/pair) continua exigindo o token.
        path = request.url.path.rstrip("/")
        no_token_ok = (request.method == "GET" and path in mobile.NO_TOKEN_PATHS) or (
            request.method == "POST" and path in mobile.NO_TOKEN_POST
        )
        if not no_token_ok:
            # V7.6: chave do aparelho (cada um tem a sua) ou chave de pareamento (a do QR code)
            kind, dev = device_access.classify(token or "")
            if kind == "device":
                device_access.touch(dev, ip, device_access.versao_do_app(request.headers.get("user-agent", "")))
            elif kind == "pairing":
                if not device_access.pairing_allowed(request.method, path):
                    return JSONResponse(status_code=401, content={
                        "detail": "Este aparelho precisa da própria chave. Abra o JARVIS de novo para pedir acesso.",
                        "code": "device_required"})
            else:
                if kind == "expired":  # V9.6.3 (mobile): 30 dias sem usar; não é tentativa suspeita
                    return JSONResponse(status_code=401, content={
                        "detail": "O acesso deste aparelho venceu por falta de uso. Peça de novo e permita no PC.",
                        "code": "device_expired"})
                if kind in ("invalid", "revoked"):
                    device_access.record_failure(ip, "aparelho removido" if kind == "revoked" else "chave errada")
                return JSONResponse(status_code=401, content={
                    "detail": ("Este aparelho foi removido do JARVIS. Peça acesso de novo pelo QR code."
                               if kind == "revoked" else "Não autorizado. Token de acesso ausente ou inválido."),
                    "code": "device_revoked" if kind == "revoked" else "unauthorized"})

        # V9.6.3 (mobile): saúde, memória, fontes, câmera e microfone da casa só abrem neste PC. O caminho vem do
        # próprio pedido já decodificado, para "%70erfil" não passar por outro nome
        from modules import so_no_pc

        motivo = so_no_pc.recusa_rota(request.method, request.scope.get("path") or request.url.path)
        if motivo:
            return JSONResponse(status_code=403, content={"detail": motivo, "code": so_no_pc.CODIGO})

    request.state.aparelho = dev  # V9.6.8: em que aparelho o PIN ou a digital entrou (None = este PC)

    # Bloqueio real (tela de bloqueio, Sentinela e modo visitante): rotas pessoais exigem acesso liberado.
    if not access.is_allowed(request.method, request.url.path):
        return JSONResponse(status_code=403, content=access.denial_detail())

    # V5.7: a voz da resposta sai no aparelho que pediu (celular) e não na caixa do PC
    from core import voice_route

    token_ctx = voice_route.set_target(voice_route.target_for(
        request.headers.get("X-Jarvis-Client", ""), request.headers.get("X-Jarvis-Device", ""), is_local))
    remote_ctx = voice_route.set_remote(not is_local)  # V8.11: Skills críticas só no próprio PC
    try:
        response = await call_next(request)
        if dev and request.method == "POST" and request.url.path == "/api/chat" and response.status_code < 400:
            device_access.anotar_pedido(dev)
        return response
    finally:
        voice_route.reset_remote(remote_ctx)
        voice_route.reset(token_ctx)


# O CORS é registrado DEPOIS do middleware de segurança para ficar por fora dele: assim as
# respostas 401/403 (token, bloqueio, visitante) também levam os cabeçalhos CORS e o frontend
# consegue ler o motivo, em vez de receber um erro de rede.
# Central aberta pelo site (https) falando com 127.0.0.1: o Chrome pede licença de "rede local".
# Starlette antigo não tem a opção; aí só a central local (localhost:5173) funciona.
_PRIVATE_NETWORK = (
    {"allow_private_network": True}
    if "allow_private_network" in inspect.signature(CORSMiddleware.__init__).parameters
    else {}
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    # rede de casa (192.168, 10, 172.16-31), Tailscale (100.64-127, V6.0) e nomes do Tailscale (*.ts.net)
    allow_origin_regex=(r"^https?://(192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(1[6-9]|2\d|3[0-1])\.\d+\.\d+"
                        r"|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+|[a-z0-9-]+(\.[a-z0-9-]+)*\.ts\.net):(5173|5443)$"),  # V7.7: 5443 = https
    allow_methods=["*"],
    allow_headers=["*"],
    **_PRIVATE_NETWORK,
)


for _module in (system, access_routes, profile, fan, water, search, productivity, info, integrations, health, mobile, profiles, security_routes, photo_routes, agent_chat_routes, world_routes, desk_routes, desktop_routes, skills_routes, setup_routes, perfil_routes, pdf_routes, biblioteca_routes, acoes_routes, anotacoes_routes, hud_routes, familia_routes, microfone_routes, diario_saude_routes, calendario_routes, telao_routes):
    app.include_router(_module.router)
