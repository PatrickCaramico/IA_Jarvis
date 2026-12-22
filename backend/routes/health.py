"""Rotas de saúde: biometria e relógios Bluetooth."""

import asyncio
import logging

from fastapi import Query
from pydantic import BaseModel
from modules import health as health_module
from modules import access
from fastapi import APIRouter
from core import runtime, speech

router = APIRouter()
log = logging.getLogger("jarvis.routes.health")


class BiometricsUpdateRequest(BaseModel):
    bpm: int | None = None
    spo2: float | None = None
    hrv: float | None = None
    stress: int | None = None
    steps: int | None = None
    battery: int | None = None
    sleep_hours: float | None = None
    sleep_efficiency: int | None = None
    sleep_performance: int | None = None
    skin_temp: float | None = None
    respiration: float | None = None
    recovery: int | None = None
    device_name: str | None = None
    speak_confirmation: bool = True


@router.get("/api/health/biometrics")
async def get_health_biometrics() -> dict:
    """Retorna os dados biométricos atuais persistidos."""
    return health_module.load_telemetry()


@router.post("/api/health/biometrics")
async def update_health_biometrics(req: BiometricsUpdateRequest) -> dict:
    """Atualiza a telemetria do smartwatch recebida via Android Sync / Webhook ou BLE."""
    updated = health_module.update_biometrics(
        bpm=req.bpm,
        spo2=req.spo2,
        hrv=req.hrv,
        stress=req.stress,
        steps=req.steps,
        battery=req.battery,
        sleep_hours=req.sleep_hours,
        sleep_efficiency=req.sleep_efficiency,
        sleep_performance=req.sleep_performance,
        skin_temp=req.skin_temp,
        respiration=req.respiration,
        recovery=req.recovery,
        device_name=req.device_name,
        connection_type="android_sync",
    )

    # Notifica via WebSocket em tempo real para os modais e widgets abertos
    await runtime.manager.broadcast({"type": "health_telemetry_updated", "data": updated})

    # Confirmação vocal do Jarvis se solicitado (nunca com a central bloqueada: são dados de saúde)
    if req.speak_confirmation and not access.is_restricted():
        bpm_str = f"{updated['bpm']} batimentos por minuto" if updated.get("bpm") else ""
        msg = f"Sinais vitais do relógio sincronizados com sucesso, senhor. Deu bom! Batimentos em {bpm_str} e oxigenação em {updated.get('spo2', 98)} porcento."
        runtime.track(speech.speak(msg, release_busy=True))

    return {"status": "ok", "telemetry": updated}


@router.get("/api/health/ble-scan")
async def scan_ble_smartwatches(timeout: float = 4.0) -> dict:
    """Escaneia o ambiente Bluetooth buscando relógios ou sensores BLE."""
    devices = await health_module.scan_ble_devices(timeout=timeout)
    return {"devices": devices}


@router.post("/api/health/connect-ble")
async def connect_ble_device(address: str = Query(...), name: str = Query("Smartwatch")) -> dict:
    """Conecta ou associa um dispositivo Bluetooth escaneado."""
    updated = health_module.update_biometrics(device_name=name, connection_type="ble")
    await runtime.manager.broadcast({"type": "health_telemetry_updated", "data": updated})
    runtime.track(
        speech.speak(
            f"Dispositivo Bluetooth {name} pareado com o sistema Jarvis. Sinais vitais ativos, senhor.",
            release_busy=True,
        )
    )
    return {"status": "connected", "telemetry": updated}


@router.get("/api/health/autodiagnostico")
async def jarvis_self_check(agora: bool = False) -> dict:
    """V9.6.3: as peças do JARVIS (última verificação, ou agora=true para verificar) e as falhas dos últimos 7 dias.
    Sem texto de erro, chave ou conteúdo do usuário."""
    from modules import autodiagnostico

    if agora or not autodiagnostico.ULTIMA["itens"]:
        await autodiagnostico.verificar(agora)
    lista, desde = await asyncio.to_thread(autodiagnostico.falhas)
    return {**autodiagnostico.ULTIMA, "falhas": [{**f, "duracao": autodiagnostico.duracao(f)} for f in lista[:30]], "desde": desde}


@router.get("/api/health/report")
async def jarvis_health_report(registros: bool = False) -> dict:
    """V9.6.2: Saúde do JARVIS (aba 🩺 SAÚDE): ligou com o Windows, ficou de pé, está rápido. Só lê os registros.
    registros=true junta as últimas linhas que importam de cada registro (botão VER REGISTROS)."""
    from modules import saude

    try:
        report = await asyncio.wait_for(asyncio.to_thread(saude.report), timeout=20)
        if registros:
            report["registros"] = await asyncio.wait_for(asyncio.to_thread(saude.records), timeout=10)
    except Exception:  # noqa: BLE001 - registro ilegível ou lento: a aba mostra a frase e o log guarda o detalhe
        log.exception("Saúde do JARVIS: não consegui montar o relatório")
        return {"erro": "Não consegui ler os registros agora. Tente de novo em instantes."}
    return report
