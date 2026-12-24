"""Estado mutável da conversa (ocupado, turno atual, histórico). Acesse sempre como session.<nome>."""

import asyncio


busy = False  # impede duas solicitações simultâneas (câmera e voz são únicas)


auth_lock = asyncio.Lock()  # impede chamadas simultâneas à webcam sem travar a autenticação


turn_id = 0  # sobe a cada cancelamento: respostas "velhas" (de antes do cancelar) são descartadas


current_stop: asyncio.Event | None = None  # para os avisos "só um minutinho"


history: list[dict] = []


def conversa() -> list[dict]:
    """V9.6.3 (mobile): a conversa para quem pediu. O que foi respondido só neste PC (`so_pc`) não volta num pedido do
    celular: "mais detalhes" dali contava a memória que a tela do PC tinha acabado de mostrar."""
    from core import voice_route

    fora = voice_route.is_remote()
    return [{k: v for k, v in h.items() if k != "so_pc"} for h in history if not (fora and h.get("so_pc"))]


pending_deep_search_query: str | None = None


last_search_query: str = ""


speaking = 0  # quantas falas estão tocando agora (usado pela música de abertura)


face_ok_at = 0.0  # V5.1: hora (time.monotonic) do último rosto confirmado: libera redefinir o PIN por 3 min
pending_action: dict | None = None  # 4.2: ação esperando "sim" (sugestão da rotina, organizar pasta)


doing = ""  # V9.1.2: o que o JARVIS está fazendo agora (aparece na central embaixo de PROCESSANDO)
