"""Estado mutável da conversa (ocupado, turno atual, histórico). Acesse sempre como session.<nome>."""

import time

import asyncio


busy = False  # impede duas solicitações simultâneas (câmera e voz são únicas)


auth_lock = asyncio.Lock()  # impede chamadas simultâneas à webcam sem travar a autenticação


turn_id = 0  # sobe a cada cancelamento: respostas "velhas" (de antes do cancelar) são descartadas


current_stop: asyncio.Event | None = None  # para os avisos "só um minutinho"


history: list[dict] = []


DETALHAR_S = 600  # "mais detalhes" depois disso já é outro assunto


def ultima_curta() -> str:
    """V9.6.3 (mobile): a resposta que "mais detalhes" aprofunda: só a última, se ainda não foi detalhada e tem menos de 10 minutos.
    Antes valia a última guardada, de qualquer hora: de manhã, "mais detalhes" reabria a conversa da noite anterior."""
    from core import voice_route

    h = next((h for h in reversed(history) if h.get("role") == "assistant"), None)
    if not h or h.get("detalhada") or time.time() - h.get("em", 0) > DETALHAR_S or (h.get("so_pc") and voice_route.is_remote()):
        return ""
    return str(h["content"])


def conversa() -> list[dict]:
    """V9.6.3 (mobile): a conversa para quem pediu. O que foi respondido só neste PC (`so_pc`) não volta num pedido do
    celular: "mais detalhes" dali contava a memória que a tela do PC tinha acabado de mostrar."""
    from core import voice_route

    fora = voice_route.is_remote()
    return [{k: v for k, v in h.items() if k in {"role", "content"}} for h in history if not (fora and h.get("so_pc"))]


pending_deep_search_query: str | None = None


last_search_query: str = ""


speaking = 0  # quantas falas estão tocando agora (usado pela música de abertura)


face_ok_at = 0.0  # V5.1: hora (time.monotonic) do último rosto confirmado: libera redefinir o PIN por 3 min
pending_action: dict | None = None  # 4.2: ação esperando "sim" (sugestão da rotina, organizar pasta)


doing = ""  # V9.1.2: o que o JARVIS está fazendo agora (aparece na central embaixo de PROCESSANDO)
