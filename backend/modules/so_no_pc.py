"""V9.6.3 (mobile): o que só este PC abre.

O app do celular mostra a mesma central do PC. Esconder um botão não basta: com a chave do aparelho dava para pedir o diário
de saúde, a memória ou a lista de câmeras direto na rota. Decisão do senhor (24/12): diário de saúde, memória, fontes, câmera e
microfone da casa só abrem no próprio PC. Qualquer outro aparelho (celular, tablet, outro notebook), em casa ou fora, recebe a
recusa AQUI, no servidor. Quem é "este PC" vem da conexão (runtime.is_local_conn), nunca do que o aparelho diz ser.

Quatro portas usam este arquivo: as rotas (main.py), as habilidades (core/skills/executor.py), os avisos pela conexão ao vivo
(core/runtime.py) e as preferências (routes/profile.py).
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

CODIGO = "so_no_pc"
FALA = "Isso fica só no seu PC, senhor. Daqui eu não abro."
# o mesmo texto da nuvem (HEALTH_DIARY_REPLY em netlify/nuvem/core.mjs; há teste)
SAUDE_FORA = "Sinto muito não poder anotar daqui, senhor: sintomas e humor ficam só no diário do seu PC. Me conte quando estiver nele."

# (começo do caminho, assunto). Vale para o caminho e tudo abaixo dele, em qualquer método
ROTAS: tuple[tuple[str, str], ...] = (
    ("/api/diario-saude", "O diário de saúde"),
    ("/api/health/biometrics", "Os dados do relógio"),
    ("/api/health/ble-scan", "Os dados do relógio"),
    ("/api/health/connect-ble", "Os dados do relógio"),
    ("/api/perfil", "A memória"),
    ("/api/memory", "A memória"),
    ("/api/about", "A memória"),
    ("/api/desk/memory-map", "A memória"),
    ("/api/desk/memory", "A memória"),
    ("/api/search/local", "A busca na memória"),
    ("/api/notas", "O caderno de anotações"),
    ("/api/desk/clips", "O que foi copiado no PC"),
    ("/api/datasources", "A página Fontes de dados"),
    ("/api/brain", "As chaves das IAs"),
    ("/api/calendar/ics", "O endereço da agenda"),
    ("/api/prefs/export", "O backup das preferências"),
    ("/api/prefs/import", "O backup das preferências"),
    ("/api/logs", "O registro do JARVIS"),
    ("/api/cameras", "A câmera do PC"),
    ("/api/webcam", "A câmera do PC"),
    ("/api/voice/wake", "O microfone do PC"),
    ("/api/lock/mic", "O microfone do PC"),
)
# do microfone, o celular só lê o estado (GET /api/voice/mic): nunca liga, nunca ouve
_SO_LEITURA = (("/api/voice/mic", "O microfone do PC"),)

# Todas as habilidades destes módulos, menos as que só anotam, param algo ou dizem um estado
MODULOS = ("skills.diario_saude", "skills.memoria_controle", "skills.memoria_busca", "skills.perfil", "skills.segundo_cerebro",
           "skills.copiados", "skills.microfone")
HABILIDADES = {"vigia_da_camera", "pendencias_esquecidas"}
LIBERADAS = {"anotar_sobre_mim", "nao_guardar_mais", "cerebro_anotar", "parar_de_ouvir", "estado_microfone"}

EVENTOS = {"diario_saude", "health_telemetry_updated"}
_PREFS = ("mic_", "wake_", "camera_", "checkin_", "saude_", "lock_mic")


def _dentro(caminho: str, raiz: str) -> bool:
    return caminho == raiz or caminho.startswith(raiz + "/")


def recusa_rota(metodo: str, caminho: str) -> Optional[str]:
    """Texto da recusa para um aparelho que não é este PC, ou None se a rota pode ser usada."""
    limpo = "/" + "/".join(p for p in (caminho or "").lower().split("/") if p)
    for raiz, assunto in ROTAS:
        if _dentro(limpo, raiz):
            return f"{assunto} só abre no próprio PC, senhor."
    if metodo.upper() not in {"GET", "HEAD"}:
        for raiz, assunto in _SO_LEITURA:
            if _dentro(limpo, raiz):
                return f"{assunto} só abre no próprio PC, senhor."
    return None


def habilidade(sk: Any) -> bool:
    """True = esta habilidade não roda a pedido de outro aparelho."""
    if sk.name in LIBERADAS:
        return False
    return sk.sensivel or sk.name in HABILIDADES or any(_dentro(sk.module.replace(".", "/"), m.replace(".", "/")) for m in MODULOS)


def preferencias(chaves: Iterable[str]) -> list[str]:
    """As que mexem na câmera, no microfone ou no diário de saúde: antes, um PATCH do celular ligava o microfone do PC."""
    return sorted(k for k in chaves if k.startswith(_PREFS))


def para_fora(evento: Any) -> Any:
    """O aviso da conexão ao vivo como os outros aparelhos o recebem. None = não sai deste PC."""
    if not isinstance(evento, dict):
        return evento
    if evento.get("so_pc") or evento.get("type") in EVENTOS or (evento.get("type") == "alert" and evento.get("trigger") == "checkin"):
        return None
    if evento.get("readiness"):  # os números do relógio no fim do briefing
        return {**evento, "readiness": None}
    return evento
