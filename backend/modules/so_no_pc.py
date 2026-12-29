"""V9.6.3 (mobile): o que só este PC abre.

O app do celular mostra a mesma central do PC. Esconder um botão não basta: com a chave do aparelho dava para pedir o diário
de saúde, a memória ou a lista de câmeras direto na rota. Decisão do senhor (24/12): diário de saúde, memória, fontes, câmera e
microfone da casa só abrem no próprio PC. Qualquer outro aparelho (celular, tablet, outro notebook), em casa ou fora, recebe a
recusa AQUI, no servidor. Quem é "este PC" vem da conexão (runtime.is_local_conn), nunca do que o aparelho diz ser.

Quatro portas usam este arquivo: as rotas (main.py), as habilidades (core/skills/executor.py), os avisos pela conexão ao vivo
(core/runtime.py) e as preferências (routes/profile.py).

São duas coisas diferentes: "não transmitir" (a resposta de uma habilidade daqui aparece só neste PC, mas entra na conversa
guardada, marcada com `so_pc`) e "não guardar" (dado de saúde, `privado`: nem na conversa). Quem liga a primeira é o executor.
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

CODIGO = "so_no_pc"
FALA = "Isso fica só no seu PC, senhor. Daqui eu não abro."
# o mesmo texto da nuvem (HEALTH_DIARY_REPLY em netlify/nuvem/core.mjs; há teste)
SAUDE_FORA = "Sinto muito não poder anotar daqui, senhor: sintomas e humor ficam só no diário do seu PC. Me conte quando estiver nele."
SO_DONO = "Isso é só seu, senhor. Fica para quando o Modo Família estiver desligado."

# (começo do caminho, assunto). Vale para o caminho e tudo abaixo dele, em qualquer método
ROTAS: tuple[tuple[str, str], ...] = (
    ("/api/diario-saude", "O diário de saúde"),
    ("/api/telao", "Os cartões da segunda tela"),  # V9.6.8
    ("/api/desk/telas", "A lista de monitores"),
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
    ("/api/voice/mic/eventos", "O microfone do PC"),
    ("/api/voice/mic/ordem", "O microfone do PC"),
    ("/api/face", "A câmera do PC"),
    ("/api/auth/verify", "A câmera do PC"),  # ligava a câmera da casa a pedido do celular; ali a entrada é pelo PIN
    ("/api/notifications", "Os avisos do Windows"),
    ("/api/auth/lock-key", "A tecla de acesso"),
    ("/api/lock/log", "O registro do bloqueio"),  # quem tentou entrar e quando: a leitura também fica aqui
    ("/api/lock/background", "A foto do bloqueio"),  # é uma foto pessoal; o celular usa o fundo padrão
    ("/api/triggers", "Os gatilhos"),
    ("/api/routine", "Os hábitos"),
)
# do microfone, o celular só lê o estado (GET /api/voice/mic): nunca liga, nunca ouve
# e dos atalhos, só os nomes: gravar um era escolher, de longe, o que o PC abre
_SO_LEITURA = (("/api/voice/mic", "O microfone do PC"), ("/api/shortcuts", "Mudar atalho"))

# Todas as habilidades destes módulos, menos as que só anotam, param algo ou dizem um estado
MODULOS = ("skills.diario_saude", "skills.memoria_controle", "skills.memoria_busca", "skills.perfil", "skills.segundo_cerebro",
           "skills.copiados", "skills.microfone")
# as rotinas: criar e mudar já era só daqui (PREFS_SO_PC), e a prévia e "o que tem na rotina" leem os passos em voz alta
HABILIDADES = {"vigia_da_camera", "pendencias_esquecidas", "criar_rotina", "ver_rotina", "agendar_rotina", "gatilho_rotina",
               "autorizar_rotina", "apagar_rotina", "rotina_salvar", "rotina_agendar_previa",
               "cartoes_segunda_tela", "tudo_de_volta", "ilha_tela"}  # V9.6.8: elas mexem na tela de quem está no PC
# "nao_guardar_mais" saiu daqui: ela apaga e diz em voz alta o que estava anotado
LIBERADAS = {"anotar_sobre_mim", "cerebro_anotar", "parar_de_ouvir", "estado_microfone"}

EVENTOS = {"diario_saude", "health_telemetry_updated"}
# o que ainda sai enquanto a resposta é só deste PC: sem isto a tela do celular ficava presa em "Pensando"
_NEUTROS = {"state", "reset", "step", "speech_stop", "access_state", "devices"}

# Preferências que só este PC muda. Lista por nome, de propósito: por prefixo, "voice_listener_enabled" (o ouvido inteiro) passava.
# Chave nova precisa ser classificada (tests/test_mobile_ajustes_privacidade_963.py)
PREFS_SO_PC = frozenset({
    # microfone e ouvido
    "voice_listener_enabled", "voice_input_device", "hands_free_enabled", "follow_up_enabled", "mic_push_to_talk", "mic_mode", "lock_mic_on",
    "wake_sensitivity", "wake_pause_meeting", "wake_pause_game", "wake_pause_recording",
    "clap_wake_enabled", "clap_sensitivity", "clap_auto_enter", "clap_scope", "clap_relock_on_fail",
    "sentinel_enabled", "sentinel_wake_words", "sentinel_show_clock", "sentinel_night_dim",
    # câmera, tela e segurança
    "camera_index", "camera_guard_enabled", "camera_guard_auto_lock", "camera_guard_away_minutes", "camera_guard_lock_windows",
    "usb_alert_enabled", "screen_assist_enabled", "screen_time_enabled", "notifications_enabled", "notifications_read_content",
    # bloqueio
    "lock_daily_summary", "lock_unlock_greeting", "lock_cards", "lock_auto_relock_minutes", "lock_presence_check", "lock_save_failed_photo",
    "lock_avatar_enabled", "lock_accent", "lock_background", "lock_background_v", "lock_clock_style", "lock_phrase", "lock_motion",
    "lock_intro_sound", "lock_intro_playlist_uri", "lock_backend_enforce", "lock_guest_enabled",
    "telao", "telao_animacao", "telao_lugar",  # V9.6.8: o que aparece na segunda tela deste PC
    # saúde, memória e fontes
    "checkin_saude", "checkin_saude_hora", "checkin_saude_bom_dia", "checkin_saude_dia", "saude_resumo_semanal", "saude_cartao_hoje",
    "memory_auto_learn", "calendar_ics_url", "skills_disabled",
    # o que o PC abre ou roda sozinho: um protocolo gravado pelo celular podia ter o passo "liga o microfone"
    "triggers", "protocols", "custom_shortcuts", "modo_gamer",
})
# destas, a aparência: a própria tela de bloqueio do celular precisa ler para se desenhar
PREFS_LEITURA = frozenset({
    "lock_cards", "lock_avatar_enabled", "lock_accent", "lock_background", "lock_background_v", "lock_clock_style", "lock_phrase",
    "lock_motion", "lock_intro_sound", "lock_guest_enabled", "lock_auto_relock_minutes", "lock_daily_summary", "lock_unlock_greeting",
    "sentinel_enabled", "sentinel_show_clock", "sentinel_night_dim",
})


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
    """As que só este PC muda: antes, um PATCH do celular ligava o microfone do PC."""
    return sorted(set(chaves) & PREFS_SO_PC)


def contagens(itens: Iterable[dict]) -> list[dict]:
    """As contagens regressivas sem as de assunto pessoal ("cirurgia", "audiência do meu irmão")."""
    from modules import rota_ia

    return [c for c in itens or [] if not rota_ia.tem_dado_pessoal(str(c.get("title") or ""))]


# Onde o senhor vai estar. A hora (`sessao`) fica fora desta lista de propósito: é dela que sai a contagem regressiva, que o
# bloqueio já mostra a qualquer um (modo_fa.public)
FA_SO_PC = frozenset({"cinema", "sala", "assento"})


def prefs_para_fora(dados: dict[str, Any]) -> dict[str, Any]:
    """As preferências como outro aparelho as lê. Antes iam todas, até o endereço secreto da agenda. As que guardam texto livre
    ou outras coisas dentro saem filtradas: a chave ser inofensiva não diz nada do conteúdo."""
    from modules import perfil_vivo, rota_ia

    fora = {k: v for k, v in dados.items() if k not in PREFS_SO_PC or k in PREFS_LEITURA}
    if "modo_gamer" in dados:
        fora["modo_gamer"] = {"ativo": bool((dados["modo_gamer"] or {}).get("ativo"))}
    if isinstance(fora.get("modo_fa"), dict):
        fora["modo_fa"] = {k: v for k, v in fora["modo_fa"].items() if k not in FA_SO_PC}
    if "countdowns" in fora:
        fora["countdowns"] = contagens(fora["countdowns"])
    frase = str(fora.get("lock_phrase") or "")
    if frase and (rota_ia.tem_dado_pessoal(frase) or perfil_vivo.birthday_of(frase)):
        fora["lock_phrase"] = ""  # volta a de sempre
    if fora.get("lock_background") == "foto":
        fora["lock_background"] = "padrao"
    return fora


def ajuste_de_fora(patch: dict[str, Any], atual: dict[str, Any]) -> dict[str, Any]:
    """O outro aparelho devolve o Modo Fã inteiro, sem o que não lhe foi mostrado: sem isto, marcar um item apagava o cinema."""
    if isinstance(patch.get("modo_fa"), dict):
        novo = {k: v for k, v in patch["modo_fa"].items() if k not in FA_SO_PC}
        return {**patch, "modo_fa": {**(atual.get("modo_fa") or {}), **novo}}
    return patch


def acao(entrada: dict[str, Any]) -> bool:
    """True = esta linha do histórico de ações não aparece em outro aparelho (traz a frase dita no PC)."""
    from core.skills import registry
    from modules import rota_ia

    sk = registry.get(entrada.get("skill") or "")
    return bool(sk and habilidade(sk)) or rota_ia.tem_dado_pessoal(f"{entrada.get('frase') or ''} {entrada.get('titulo') or ''}")


def para_fora(evento: Any, so_aqui: bool = False) -> Any:
    """O aviso da conexão ao vivo como os outros aparelhos o recebem. None = não sai deste PC.
    so_aqui = o pedido em andamento é de uma habilidade que só responde neste PC (runtime.so_neste_pc)."""
    if not isinstance(evento, dict):
        return evento
    from modules import diario_saude

    fixa = diario_saude.orientacao(str(evento.get("text") or "")) if evento.get("type") == "response" else ""
    if fixa:
        if so_aqui or evento.get("so_pc"):  # o 192 e o CVV nunca são segurados; o resto da resposta é
            return {"type": "response", "text": fixa, "cards": [], "local": True}
        return evento
    if so_aqui and evento.get("type") not in _NEUTROS:
        return None
    if evento.get("so_pc") or evento.get("type") in EVENTOS or (evento.get("type") == "alert" and evento.get("trigger") == "checkin"):
        return None
    tipo = evento.get("type")
    if tipo == "microfone":
        from modules import microfone

        return {"type": tipo, **microfone.para_fora(evento)}
    if tipo == "prefs_updated":
        return prefs_para_fora(evento)
    if tipo == "countdowns":
        return {**evento, "items": contagens(evento.get("items"))}
    if evento.get("readiness"):  # os números do relógio no fim do briefing
        return {**evento, "readiness": None}
    return evento
