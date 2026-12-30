"""Gerencia as preferências persistidas do JARVIS: nome da IA, paleta de cores e widgets ativos.

Armazenado em data/jarvis_settings.json.
"""
import logging
import threading
import re
from typing import Any, Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.prefs")

_SETTINGS_PATH = settings.DATA_DIR / "jarvis_settings.json"

_DEFAULTS: dict[str, Any] = {
    "ai_name": "JARVIS",          # nome que o usuário dá à IA
    "color_theme": "blue",        # "blue" | "green" | "purple" | "orange" | "red"
    "background_style": "blueprint",  # V4.4: "blueprint" (planta azul) | "classic" (escuro antigo) | "space" (V5.8: universo)
    "widgets": ["status", "about"],  # widgets visíveis no painel
    "widget_layout": {},             # posição e tamanho persistidos no painel
    "custom_shortcuts": {},       # atalhos personalizados: {"nome": {"apps": [...], "urls": [...]}}
    "camera_index": 0,            # índice da webcam (0 = padrão)
    "llm_provider": "auto",       # V8.2: "auto" = Automático grátis (Groq + Gemini) | groq | gemini | openai | anthropic
    "personality_mode": "direto", # direto | descontraido | formal | alexa (V6.5.14)
    "search_mode": "auto",        # "auto" (como a Alexa: IA + busca no Google) | "browser" | "ask" | "api"
    "default_search_mode": "browser", # modo padrão caso expire timeout (10s)
    "deep_search_allowed": False, # trava geral: pesquisa profunda com IA (Gemini+web) desativada por padrão
    "deep_search_daily_limit": 5, # limite diário máximo de pesquisas profundas
    "silent_mode": False,         # modo silencioso: silencia áudio de respostas
    "fan_mode_enabled": False,     # modo torcedor com glassmorphism do clube
    "fan_team": "palmeiras",       # time selecionado (chave de FAN_TEAMS)
    "fan_auto_on_match_day": True, # V4.4: liga sozinho em dia de jogo (agenda real ESPN + Google Notícias)
    "fan_shout_enabled": True,     # gritar frase de torcida em dia de jogo
    # --- Palmas: saíram na V9.6.3; as chaves ficam aceitas (arquivos antigos) e só a clap_auto_enter ainda vale ---
    "clap_wake_enabled": False,    # (as palmas saíram na V9.6.3)
    "clap_sensitivity": 5,         # 1 (menos sensível) a 10 (mais sensível)
    "clap_auto_enter": False,      # entra sozinho na central ~1,5 s após reconhecer o rosto
    "clap_scope": "always",        # "lock" (só na tela de bloqueio) | "always" (também logado)
    "clap_relock_on_fail": False,  # bloqueia a tela se a reverificação por palma falhar
    # --- Tela de bloqueio (seção 17) ---
    "lock_daily_summary": "first_login",  # "off" | "first_login" | "always"
    "lock_unlock_greeting": "always",  # V9.6.8: "always" (padrão) | "sometimes" (1ª do dia ou após 3 h) | "off"
    "briefing_entry": {},
    "unlock_greeting": {},  # V7.2: quando foi a última saudação do desbloqueio
    "voz_baixa": "auto",                  # V9.6.3: sussurro: "auto" (à noite) | "sempre" | "nunca"
    "voz_baixa_antes": "",                # V9.6.3: a escolha de antes do "fala baixo", para o "volta ao normal"
    "voz_normal_ate": "",                 # V9.6.3: "volta ao normal" de noite vale até esta hora (ISO)
    "resposta_curta": True,               # V9.6.3: fala o começo e deixa o resto na tela ("pode detalhar" fala tudo)
    "voice_style": "natural",             # V6.1: natural | grave | classica | thalita | andrew
    "briefing_curto": True,               # V9.6.3: "bom dia" em ordem de importância; False = todos os assuntos
    "briefing_noticias": True,            # V9.6.3: até 2 notícias no "bom dia" curto
    "briefing_news_themes": [],           # V6.2: temas de notícias do "bom dia" ([] = padrões, com Marvel)
    "voice_listener_enabled": True,       # V6.3: ouvido offline ("Jarvis, ..." sem o navegador)
    "skills_disabled": [],                # V8.11: Skills desligadas pelo usuário (nomes)
    "acoes_retencao_dias": 30,            # V9.6.3: histórico de ações (dias guardados; 1 a 365)
    "always_on": True,                    # V8.12.3: sempre ligado (liga com o Windows e religa o guardião)
    "keep_awake": True,                   # V8.12.3: na tomada, o PC não suspende por inatividade (a tela apaga)
    "abrir_ao_entrar": "bloqueio",        # V9.6.2: ao entrar no Windows, abrir "nada" | "central" | "app" (a ilha) |
                                          # "bloqueio" (o app na tela de bloqueio; padrão desde o pedido do usuário)
    "abrir_bloqueio_migrado": False,      # V9.6.2: o antigo padrão "app" já passou para "bloqueio" (uma vez só)
    "avisar_ligar_desligar": True,        # V9.6.2: "Sistema ligado, senhor" ao entrar e "Sistema desligando" ao desligar
    "news_notify_enabled": True,          # V6.5: manchetes novas dos temas viram aviso no celular
    "audio_output_device": "",            # V6.5.8: caixa de som da voz no PC ("" = padrão do Windows)
    "voice_input_device": "",             # V6.5.8: microfone do ouvido offline ("" = padrão do Windows)
    "site_window_mode": "compact",        # V6.5.8: "abra o youtube" numa janela média ("compact") ou aba ("tab")
    "memory_auto_learn": True,            # V6.7.3: a memória aprende sozinha com as conversas
    "lock_mic_on": True,                  # V6.5.20: o microfone do bloqueio lembra se ficou ligado (P); V6.6.1: começa ligado
    "site_browser": "ask",                # V6.5.11: "ask" (pergunta), "default" ou "chrome"/"edge"/"firefox"/...
    "calendar_ics_url": "",               # V5.6: endereço secreto iCal do Google Agenda (alternativa ao OAuth)
    "countdowns": [],                     # V5.6: contagens regressivas na tela [{id, title, target, all_day}]                 # V5.4: briefing/pergunta do dia já feitos (vale para todos os aparelhos)
    "lock_cards": ["clock", "weather", "spotify"],   # cartões visíveis na tela de bloqueio
    "lock_auto_relock_minutes": 0,        # 0 (desligado), 1, 2 (V8.13.1), 5, 10, 15 ou 30
    "lock_presence_check": False,         # checagem rápida de rosto antes de bloquear
    # V9.4: vem ligado (o relatório de segurança mostra o rosto de quem tentou entrar). Fica só no PC.
    "lock_save_failed_photo": True,       # miniatura de rosto não reconhecido (data/intruders)
    "lock_avatar_enabled": False,         # V9.4: avatar holográfico feito da foto do rosto, no centro do bloqueio
    # V9.6.2: aparência da tela de bloqueio (Configurações › Bloqueio › APARÊNCIA), lida sem a central liberada
    "lock_accent": "ciano",               # LOCK_ACCENTS
    "lock_background": "padrao",          # LOCK_BACKGROUNDS ("padrao" = o fundo da central)
    "lock_background_v": 0,               # muda a cada foto nova (a tela de bloqueio recarrega a imagem)
    "lock_clock_style": "grande",         # LOCK_CLOCK_STYLES
    "lock_phrase": "",                    # frase de boas-vindas (vazio = a de sempre)
    "lock_motion": "normal",              # LOCK_MOTIONS
    # V9.6.2: Modo Fã (modules/modo_fa.py): filme, sessão, cinema, checklist e marcos já avisados
    "modo_fa": {},
    "festas": {},  # V9.6.4: tema de Natal e Ano Novo: datas e se foi desligado (modules/festas.py)
    "telao": "tudo",  # V9.6.8: o que vai para a segunda tela: "tudo" (briefing e novidade importante) | "briefing" | "nunca"
    "telao_animacao": True,
    "telao_lugar": "auto",  # "auto" (tela cheia; canto se houver algo aberto lá) | "canto" | "cheia"
    "modo_gamer": {},  # V9.6.3: silêncio no jogo e preset de janelas (modules/modo_gamer.py)
    "lock_intro_sound": "default",        # "default" | "custom" | "off"
    "lock_intro_playlist_uri": "",        # playlist do Spotify após a saudação
    "intro_song": "Back in Black AC/DC",  # V8.13: música de entrada (busca no Spotify do usuário; nada embutido)
    "intro_song_on_entry": True,          # V8.13: toca a música de entrada ao entrar na central (sem playlist)
    "intro_song_morning": True,           # V8.14.1: toca a música de entrada na inicialização do dia ("bom dia")
    "screen_time_enabled": True,          # V9.0: mede o tempo de tela por programa (só o nome do programa, no PC)
    # V9.3: vigia da câmera (olha a cada ~20 s bloqueada, ~60 s liberada; tudo local). V9.6.2: vem ligado; antes vinha
    # desligado e quem tentava entrar não deixava foto (o usuário pediu o vigia sempre ativo).
    "camera_guard_enabled": True,
    "camera_guard_auto_lock": True,       # V9.3: com o vigia ligado, bloqueia a central se o senhor sair ou se for outra pessoa
    "camera_guard_away_minutes": 5,       # V9.3: minutos sem o senhor na frente do PC para bloquear sozinho
    "checkin_saude": True,                # V9.6.3 (Baymax); V9.6.5: a pergunta da manhã, uma vez por dia
    "checkin_saude_hora": "10:00",
    "checkin_saude_bom_dia": True,        # V9.6.5: pergunta logo depois do "bom dia"; sem ele, na hora acima
    "checkin_saude_dia": True,            # V9.6.3: a segunda pergunta (V9.6.5: "e ontem, como foi?")
    "saude_resumo_semanal": False,        # V9.6.3: só se o senhor quiser
    "saude_cartao_hoje": False,           # V9.6.3: avisa na tela Hoje que há registro recente (sem mostrar o que é)
    "aviso_falado_minutos": 60,           # V9.6.3: o mesmo tipo de aviso fala (e a segurança vai ao celular) 1x neste tempo
    "camera_guard_lock_windows": False,   # V9.3: ao bloquear sozinho, bloqueia também o Windows (Win+L)
    "usb_alert_enabled": True,            # V9.3: avisa quando um pendrive/HD externo é ligado
    "auto_optimize_enabled": True,        # V9.3: 1x por dia, com o PC parado, procura o que dá para limpar (só sugere)
    "music_volume": 60,                   # V8.15.1: volume da música (barra do painel VOZ; o fim do briefing sobe até ele)
    "briefing_pause_music": True,         # V8.15.1: pausa o Spotify enquanto o briefing é lido (e retoma no fim)
    "briefing_end_volume": 80,            # V9.4: no fim do briefing do dia, a música sobe até aqui (se for mais que music_volume)
    "intro_song_morning_day": "",         # V8.14.1: dia (AAAA-MM-DD) em que já tocou de manhã (uma vez por dia)
    "intro_song_morning_ok_day": "",      # V9.5.5: dia em que TOCOU de verdade (a marca antiga era gravada antes de tocar)
    "fan_intro_playlist_uri": "",         # playlist própria com o Modo Torcedor ativo
    "lock_backend_enforce": True,         # bloqueio real: rotas pessoais respondem 403 bloqueado
    "lock_guest_enabled": False,          # botão "Modo visitante" na tela de bloqueio
    # --- Modo Sentinela ---
    "sentinel_enabled": False,            # tela de bloqueio em modo sentinela (escuta palavra de ativação)
    "hands_free_enabled": True,           # como a Alexa: "Jarvis, ..." também com a central aberta
    # V8.11: microfone SÓ no botão 🎙 (padrão). Com o microfone aberto o tempo todo, o Windows trata como chamada:
    # fone Bluetooth vira "modo chamada" (música abafada/distorcida) e os outros sons abaixam. Ligado, nada fica
    # ouvindo sozinho: central, bloqueio e ouvido offline soltam o microfone.
    "mic_push_to_talk": True,
    # V9.6.2: modo do microfone: "botao" | "palavra" (só quando chamar "Jarvis"; o ouvido offline escuta só a
    # palavra, localmente) | "sempre". Vazio = segue o mic_push_to_talk antigo (modules/palavra_jarvis.mode).
    "mic_mode": "",
    "wake_sensitivity": "media",          # V9.6.2: "baixa" | "media" | "alta" (quão fácil o "Jarvis" aciona)
    "wake_pause_meeting": False,          # V9.6.2: não aciona em reunião (Teams, Zoom, modo reunião)
    "wake_pause_game": False,             # V9.6.2: não aciona com jogo em tela cheia
    "wake_pause_recording": False,        # V9.6.2: não aciona gravando (OBS, modo gravar)
    "follow_up_enabled": True,            # conversa contínua: depois de responder, ouve a próxima pergunta
    "timer_voz_final": False,             # V9.6.2: "Dez segundos, senhor." antes de o timer acabar
    "o_que_perdi_auto": True,             # V9.6.2: resumo do que aconteceu quando o senhor volta (skills/o_que_perdi.py)
    "sentinel_wake_words": ["jarvis", "ei jarvis", "ta acordado"],
    "sentinel_show_clock": True,          # relógio e data discretos na tela bloqueada
    "sentinel_night_dim": True,           # orbe mais escuro e voz mais baixa à noite
    # --- Hidratação (seção 18) ---
    "water_vessel": "glass",              # "glass" | "bottle" | "reactor"
    "water_quick_ml": [200, 300, 500],
    "water_sound": False,
    "water_pace_hint": True,
    # --- 4.2: gatilhos condicionais e protocolos ---
    "triggers": {},                       # ajustes sobre os padrões de modules/triggers.py
    "protocols": {},                      # protocolos do usuário (modules/protocols.py)
    "screen_assist_enabled": True,        # "o que é isso na tela?" captura a tela e pergunta à IA
    "routine_suggestions_enabled": True,  # oferece ações que você repete no mesmo horário (sempre pergunta)
    "notifications_enabled": False,       # central de notificações do Windows (experimental, opcional)
    "notifications_read_content": False,  # falar o título das notificações (padrão: só o aplicativo)
    # --- V4.2.2: sons da interface ---
    "sfx_volume": 60,                     # volume geral dos sons (0 a 100)
    "sfx_mode": "all",                    # "all" | "important" (só erro e alerta) | "off"
    # --- V4.5: acessibilidade (valem também na tela de bloqueio) ---
    "a11y_text_scale": 100,               # 100 | 115 | 130 (% do tamanho do texto)
    "a11y_high_contrast": False,          # painéis mais escuros, bordas e textos mais fortes
    "a11y_reduce_motion": False,          # desliga animações (além do "reduzir movimento" do Windows)
}

A11Y_TEXT_SCALES = (100, 115, 130)

# Chaves que a tela de bloqueio pode ler sem acesso liberado (nada pessoal).
PUBLIC_KEYS = {
    "ai_name", "color_theme", "background_style", "theme_colors", "available_themes", "silent_mode",
    "fan_mode_enabled",  # V9.6.3: só se está ligado; o time é gosto do dono e saiu
    "clap_wake_enabled", "clap_sensitivity", "clap_auto_enter", "clap_scope", "clap_relock_on_fail",
    "lock_cards", "lock_avatar_enabled", "lock_intro_sound", "lock_daily_summary", "lock_unlock_greeting", "lock_auto_relock_minutes", "lock_guest_enabled",
    "sentinel_enabled", "sentinel_wake_words", "sentinel_show_clock", "sentinel_night_dim",
    "water_vessel", "sfx_volume", "sfx_mode",
    "a11y_text_scale", "a11y_high_contrast", "a11y_reduce_motion",
    "voice_listener_enabled",  # V6.3: o ouvido offline lê sem a chave (nada pessoal)
    "lock_mic_on",  # V6.5.20
    "lock_accent", "lock_background", "lock_background_v", "lock_clock_style", "lock_motion",  # V9.6.2 (a frase é texto do senhor: V9.6.3, não sai bloqueado)
    "modo_fa",  # V9.6.2: só o resumo (public_view tira cinema, sala, assento e checklist)
    "mic_push_to_talk",  # V8.11: o ouvido offline lê sem a chave
    "festas",  # V9.6.4: só datas e ligado/desligado (o tema também vale no bloqueio)
    "mic_mode", "wake_sensitivity", "wake_pause_meeting", "wake_pause_game", "wake_pause_recording",  # V9.6.2
}

LOCK_CARD_KEYS = ("clock", "weather", "spotify", "fan_match", "water")
# V9.6.2: aparência da tela de bloqueio
LOCK_ACCENTS = ("ciano", "azul", "roxo", "vermelho", "dourado", "verde")
LOCK_BACKGROUNDS = ("padrao", "grade", "estrelas", "liso", "foto")
LOCK_CLOCK_STYLES = ("grande", "compacto", "escondido")
LOCK_MOTIONS = ("forte", "normal", "leve")
LOCK_PHRASE_MAX = 60
WATER_VESSELS = ("glass", "bottle", "reactor")


def public_view(data: dict[str, Any]) -> dict[str, Any]:
    """Subconjunto das preferências seguro para exibir antes do acesso liberado."""
    out = {k: v for k, v in data.items() if k in PUBLIC_KEYS}
    if "modo_fa" in out:  # V9.6.2: o bloqueio mostra a contagem, nunca o cinema nem o assento
        from modules import modo_fa

        out["modo_fa"] = modo_fa.public(out["modo_fa"])
    if "festas" in out:
        from modules import festas

        out["festas"] = festas.normalize(out["festas"])
    return out


def evento_publico(evento: dict[str, Any]) -> dict[str, Any]:
    """V9.6.3: o aviso ao vivo de preferência segue a mesma regra da rota: com a central bloqueada, só as chaves públicas (o time e o
    "Hoje tem Palmeiras" ficavam na tela). Ao entrar, a tela lê tudo de novo."""
    if evento.get("type") != "prefs_updated":
        return evento
    from modules import access

    return {"type": "prefs_updated", **public_view(evento)} if access.is_restricted() else evento


def validate_patch(patch: dict[str, Any]) -> Optional[str]:
    """Valida as preferências novas (seções 14 a 18 e Sentinela). Devolve a mensagem de erro ou None."""
    bools = (
        "clap_wake_enabled", "clap_auto_enter", "clap_relock_on_fail", "lock_presence_check",
        "lock_save_failed_photo", "lock_backend_enforce", "lock_guest_enabled", "sentinel_enabled", "sentinel_show_clock",
        "hands_free_enabled", "follow_up_enabled", "mic_push_to_talk", "timer_voz_final", "o_que_perdi_auto",
        "sentinel_night_dim", "water_sound", "water_pace_hint", "screen_assist_enabled",
        "routine_suggestions_enabled", "notifications_enabled", "notifications_read_content",
        "always_on", "keep_awake",  # V8.12.3
        "intro_song_on_entry", "intro_song_morning", "briefing_pause_music",  # V8.13 / V8.14.1 / V8.15.1
        "briefing_curto", "briefing_noticias",  # V9.6.3
        "screen_time_enabled",  # V9.0
        "camera_guard_enabled", "camera_guard_auto_lock", "camera_guard_lock_windows", "usb_alert_enabled",
        "auto_optimize_enabled",  # V9.3
        "lock_avatar_enabled",  # V9.4
        "avisar_ligar_desligar",  # V9.6.2
        "resposta_curta",  # V9.6.3
        "checkin_saude_bom_dia",  # V9.6.5
    )
    for key in bools:
        if key in patch and not isinstance(patch[key], bool):
            return f"{key} deve ser um booleano."
    from modules import palavra_jarvis  # V9.6.2: modo do microfone e palavra "Jarvis"

    wake_error = palavra_jarvis.validate(patch)
    if wake_error:
        return wake_error
    if "voz_baixa" in patch and patch["voz_baixa"] not in {"auto", "sempre", "nunca"}:  # V9.6.3
        return "voz_baixa inválida. Use 'auto', 'sempre' ou 'nunca'."
    if "clap_sensitivity" in patch:
        v = patch["clap_sensitivity"]
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 10:
            return "clap_sensitivity deve ser um inteiro de 1 a 10."
    if "clap_scope" in patch and patch["clap_scope"] not in {"lock", "always"}:
        return "clap_scope inválido. Use 'lock' ou 'always'."
    if "lock_unlock_greeting" in patch and patch["lock_unlock_greeting"] not in {"sometimes", "always", "off"}:
        return "lock_unlock_greeting inválido. Use 'sometimes', 'always' ou 'off'."
    if "lock_daily_summary" in patch and patch["lock_daily_summary"] not in {"off", "first_login", "always"}:
        return "lock_daily_summary inválido. Use 'off', 'first_login' ou 'always'."
    if "lock_cards" in patch:
        v = patch["lock_cards"]
        if not isinstance(v, list) or any(c not in LOCK_CARD_KEYS for c in v):
            return f"lock_cards inválido. Use itens de {list(LOCK_CARD_KEYS)}."
        patch["lock_cards"] = list(dict.fromkeys(v))
    if "lock_auto_relock_minutes" in patch:
        v = patch["lock_auto_relock_minutes"]
        # V8.13.1: 1 e 2 minutos para bloquear mais rápido quando você sai de perto
        if isinstance(v, bool) or v not in {0, 1, 2, 5, 10, 15, 30}:
            return "lock_auto_relock_minutes deve ser 0, 1, 2, 5, 10, 15 ou 30."
    if "aviso_falado_minutos" in patch and patch["aviso_falado_minutos"] not in {0, 30, 60, 120, 240}:  # V9.6.3
        return "aviso_falado_minutos deve ser 0, 30, 60, 120 ou 240."
    if "checkin_saude_hora" in patch and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", str(patch["checkin_saude_hora"])):  # V9.6.3
        return "checkin_saude_hora deve ser um horário, como 10:00."
    if "camera_guard_away_minutes" in patch:  # V9.3
        v = patch["camera_guard_away_minutes"]
        if isinstance(v, bool) or v not in {2, 3, 5, 10, 15}:
            return "camera_guard_away_minutes deve ser 2, 3, 5, 10 ou 15."
    for key, allowed in (("lock_accent", LOCK_ACCENTS), ("lock_background", LOCK_BACKGROUNDS),
                         ("lock_clock_style", LOCK_CLOCK_STYLES), ("lock_motion", LOCK_MOTIONS)):  # V9.6.2
        if key in patch and patch[key] not in allowed:
            return f"{key} inválido. Use {list(allowed)}."
    if "telao" in patch and patch["telao"] not in {"tudo", "briefing", "nunca"}:  # V9.6.8
        return "telao inválido. Use 'tudo', 'briefing' ou 'nunca'."
    if "telao_lugar" in patch and patch["telao_lugar"] not in {"auto", "canto", "cheia"}:
        return "telao_lugar inválido. Use 'auto', 'canto' ou 'cheia'."
    if "telao_animacao" in patch and not isinstance(patch["telao_animacao"], bool):
        return "telao_animacao deve ser um booleano."
    if "modo_fa" in patch:  # V9.6.2
        from modules import modo_fa

        err, clean = modo_fa.validate(patch["modo_fa"])
        if err:
            return err
        old = modo_fa.normalize(_load().get("modo_fa"))
        if not modo_fa.same_session(old, clean):
            clean["marcos"] = []  # sessão nova: os marcos valem de novo
        else:
            clean["marcos"] = old["marcos"]  # a tela não apaga os marcos já avisados
        patch["modo_fa"] = clean
    if "festas" in patch:  # V9.6.4
        from modules import festas

        err, clean = festas.validate(patch["festas"])
        if err:
            return err
        patch["festas"] = clean
    if "modo_gamer" in patch:  # V9.6.3
        from modules import modo_gamer

        err, clean = modo_gamer.validate(patch["modo_gamer"])
        if err:
            return err
        patch["modo_gamer"] = clean
    if "lock_phrase" in patch:  # V9.6.2
        v = patch["lock_phrase"]
        if not isinstance(v, str):
            return "lock_phrase deve ser um texto."
        v = " ".join(v.split())
        if len(v) > LOCK_PHRASE_MAX:
            return f"lock_phrase deve ter no máximo {LOCK_PHRASE_MAX} letras."
        patch["lock_phrase"] = v
    if "lock_intro_sound" in patch and patch["lock_intro_sound"] not in {"default", "custom", "off"}:
        return "lock_intro_sound inválido. Use 'default', 'custom' ou 'off'."
    for key in ("lock_intro_playlist_uri", "fan_intro_playlist_uri"):
        if key in patch:
            v = patch[key]
            if not isinstance(v, str) or len(v) > 200:
                return f"{key} deve ser um texto curto."
            v = v.strip()
            if v and not (v.startswith("spotify:playlist:") or "open.spotify.com/playlist/" in v):
                return f"{key} deve ser um link ou URI de playlist do Spotify."
            patch[key] = v
    if "sentinel_wake_words" in patch:
        v = patch["sentinel_wake_words"]
        if not isinstance(v, list) or not v or any(not isinstance(w, str) or not w.strip() or len(w) > 40 for w in v):
            return "sentinel_wake_words deve ser uma lista de frases curtas."
        patch["sentinel_wake_words"] = [w.strip().lower() for w in v][:8]
    if "triggers" in patch:
        from modules import triggers

        err = triggers.validate(patch["triggers"])
        if err:
            return err
        current = _load().get("triggers") or {}
        merged = {k: {**current.get(k, {}), **v} for k, v in patch["triggers"].items()}
        patch["triggers"] = {**current, **merged}
    if "protocols" in patch:
        from modules import protocols

        err = protocols.validate(patch["protocols"])
        if err:
            return err
    if "music_volume" in patch:  # V8.15.1
        v = patch["music_volume"]
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 100:
            return "music_volume deve ser um número de 0 a 100."
    if "briefing_end_volume" in patch:  # V9.4
        v = patch["briefing_end_volume"]
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 100:
            return "briefing_end_volume deve ser um número de 0 a 100."
    if "intro_song" in patch:  # V8.13: o nome da música (busca no Spotify)
        v = patch["intro_song"]
        if not isinstance(v, str) or len(v.strip()) > 120:
            return "intro_song deve ser o nome curto de uma música."
        patch["intro_song"] = v.strip()
    if "sfx_volume" in patch:
        v = patch["sfx_volume"]
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 100:
            return "sfx_volume deve ser um número de 0 a 100."
    if "sfx_mode" in patch and patch["sfx_mode"] not in {"all", "important", "off"}:
        return "sfx_mode inválido. Use 'all', 'important' ou 'off'."
    if "water_vessel" in patch and patch["water_vessel"] not in WATER_VESSELS:
        return f"water_vessel inválido. Use {list(WATER_VESSELS)}."
    if "water_quick_ml" in patch:
        v = patch["water_quick_ml"]
        if (not isinstance(v, list) or not 1 <= len(v) <= 4
                or any(isinstance(x, bool) or not isinstance(x, int) or not 20 <= x <= 3000 for x in v)):
            return "water_quick_ml deve ter de 1 a 4 valores entre 20 e 3000 ml."
    return None

# Paletas disponíveis (nome -> {primária, secundária, fundo})
THEMES = {
    "blue":   {"primary": "#22d3ee", "secondary": "#0e7490", "bg": "#05070d"},  # Branding 4.2
    "green":  {"primary": "#22c55e", "secondary": "#15803d", "bg": "#021308"},
    "purple": {"primary": "#a855f7", "secondary": "#7c3aed", "bg": "#0c0213"},
    "orange": {"primary": "#f97316", "secondary": "#c2410c", "bg": "#130801"},
    "red":    {"primary": "#ef4444", "secondary": "#b91c1c", "bg": "#130202"},
}


def _load() -> dict[str, Any]:
    if not _SETTINGS_PATH.exists():
        novo = {**_DEFAULTS, "_v965_manha": True, "_v965_hora_escolhida": True, "_v968_saudacao": True}  # instalação nova já nasce com a pergunta de manhã: um 20h aqui é escolha dele
        _save(novo)
        return novo
    try:
        data = safe_io.read_json(_SETTINGS_PATH)  # V8.11: cache enquanto o arquivo não muda
        if not isinstance(data, dict):
            return _DEFAULTS.copy()
        # garante que todas as chaves padrão existem
        merged = {**_DEFAULTS, **data}
        # V4.2.2: o cartão "Tocando agora" (Spotify) entra ligado uma vez em quem já tinha cartões salvos
        if not merged.get("_v422_spotify_card"):
            cards = list(merged.get("lock_cards") or [])
            if "spotify" not in cards:
                cards.append("spotify")
            merged["lock_cards"] = cards
            merged["_v422_spotify_card"] = True
            _save(merged)
        # V4.4: com a agenda real, "entrar no Modo Torcedor em dia de jogo" passa a vir ligado uma vez
        # para quem já tinha configurações salvas (dá para desligar na aba Torcedor).
        if not merged.get("_v44_fan_auto"):
            merged["fan_auto_on_match_day"] = True
            merged["_v44_fan_auto"] = True
            _save(merged)
        # V9.6.2: o vigia da câmera e a foto de quem tenta entrar passam a vir ligados uma vez para quem já tinha
        # configurações salvas. Antes os dois estavam desligados no PC do usuário e a tentativa de entrar das 09:40 de
        # 16/12 ficou sem foto. O "bloquear sozinho quando eu sair" fica desligado aqui para o vigia não travar a
        # central de surpresa (dá para ligar em Configurações › Bloqueio).
        if not merged.get("_v962_vigia"):
            if not data.get("camera_guard_enabled"):
                merged["camera_guard_auto_lock"] = False
            merged["camera_guard_enabled"] = True
            merged["lock_save_failed_photo"] = True
            merged["_v962_vigia"] = True
            _save(merged)
        # V9.6.3: quem escondia o relógio no Modo Sentinela ("sentinel_show_clock") continua sem ele na tela única.
        # Uma vez só, e nunca por cima de um relógio que a pessoa já escolheu na aparência.
        if not merged.get("_v963_relogio"):
            if data.get("sentinel_enabled") and data.get("sentinel_show_clock") is False and data.get("lock_clock_style", "grande") == "grande":
                merged["lock_clock_style"] = "escondido"
            merged["_v963_relogio"] = True
            _save(merged)
        # V9.6.5: a pergunta da manhã (sono e ontem) entrou no lugar da das 20h. Só troca o horário que veio de fábrica.
        if not merged.get("_v965_manha"):
            if data.get("checkin_saude_hora") == "20:00":
                merged["checkin_saude_hora"] = "10:00"
            merged["_v965_manha"] = True
            _save(merged)
        # Escolheu a hora: é nela que pergunto, e não depois do bom dia. Marca própria (revisão do #268): quem já tinha passado pela de cima
        # ficou com o bom dia ligado sem pedir. Uma vez só; se ele ligar de novo, fica ligado.
        if not merged.get("_v965_hora_escolhida"):
            if merged.get("checkin_saude_hora") != "10:00":
                merged["checkin_saude_bom_dia"] = False
            merged["_v965_hora_escolhida"] = True
            _save(merged)
        # V9.6.8: a saudação passa a vir em toda entrada. "Às vezes" era o de fábrica e ficou gravado no arquivo: muda uma vez.
        # Quem desligou continua sem ela; quem voltar para "Às vezes" depois fica com "Às vezes".
        if not merged.get("_v968_saudacao"):
            if merged.get("lock_unlock_greeting") == "sometimes":
                merged["lock_unlock_greeting"] = "always"
            merged["_v968_saudacao"] = True
            _save(merged)
        return merged
    except (OSError, ValueError) as exc:
        log.warning("jarvis_settings.json inválido (%s); usando padrões.", exc)
        return _DEFAULTS.copy()


_mudando = threading.RLock()


def _save(data: dict[str, Any]) -> None:
    safe_io.write_json(_SETTINGS_PATH, data)  # V8.11: gravação atômica


def get_all() -> dict[str, Any]:
    from modules.fan_mode import get_team_info, FAN_TEAMS
    prefs = _load()
    theme = prefs.get("color_theme", "blue")
    prefs["theme_colors"] = THEMES.get(theme, THEMES["blue"])
    prefs["available_themes"] = list(THEMES.keys())
    team_id = prefs.get("fan_team", "palmeiras")
    prefs["fan_team_info"] = get_team_info(team_id) or FAN_TEAMS["palmeiras"]
    prefs["available_fan_teams"] = list(FAN_TEAMS.keys())
    from modules import festas

    prefs["festas"] = festas.normalize(prefs.get("festas"))
    return prefs


def update(patch: Optional[dict[str, Any]] = None, **kwargs) -> dict[str, Any]:
    """Atualiza parcialmente as preferências e devolve o estado atual.
    
    Aceita um dicionário `patch` ou argumentos nomeados como `prefs.update(fan_mode_enabled=True)`.
    """
    with _mudando:  # V9.6.3: ler, mudar e gravar de uma vez. Duas mudanças juntas: a segunda apagava a primeira, ou gravava os padrões por cima
        prefs = _load()
        allowed_keys = set(_DEFAULTS.keys())
        data_to_update = dict(patch or {})
        data_to_update.update(kwargs)
        for key, value in data_to_update.items():
            if key in allowed_keys:
                if key == "silent_mode":
                    prefs["_silent_por"] = ""  # mudou pela central: não é mais o silêncio da rotina
                prefs[key] = value
        _save(prefs)
    return get_all()


def get_ai_name() -> str:
    return _load().get("ai_name", "JARVIS")


def get_camera_index() -> int:
    return int(_load().get("camera_index", settings.CAMERA_INDEX))


def get_llm_config() -> tuple[str, str]:
    prefs = _load()
    provider = str(prefs.get("llm_provider") or settings.LLM_PROVIDER).lower()
    configured = {
        "openai": bool(settings.OPENAI_API_KEY),
        "anthropic": bool(settings.ANTHROPIC_API_KEY),
        "gemini": bool(settings.GEMINI_API_KEY),
        "groq": bool(getattr(settings, "GROQ_API_KEY", "")),
    }
    configured["auto"] = configured["groq"] or configured["gemini"]
    if not configured.get(provider, False):
        provider = next((name for name in ("auto", "gemini", "openai", "anthropic") if configured[name]), provider)
    mode = str(prefs.get("personality_mode") or "direto").lower()
    return provider, mode


def get_shortcuts() -> dict:
    return _load().get("custom_shortcuts", {})


def save_shortcut(name: str, apps: list[str], urls: list[str]) -> None:
    prefs = _load()
    prefs.setdefault("custom_shortcuts", {})[name] = {"apps": apps, "urls": urls}
    _save(prefs)


def delete_shortcut(name: str) -> bool:
    prefs = _load()
    shortcuts = prefs.get("custom_shortcuts", {})
    if name not in shortcuts:
        return False
    del shortcuts[name]
    prefs["custom_shortcuts"] = shortcuts
    _save(prefs)
    return True


# "auto": pergunta factual é respondida pela IA com busca no Google (sem abrir navegador, sem perguntar)
SEARCH_MODES = {"auto", "ask", "api", "browser"}


def get_search_mode() -> str:
    mode = str(_load().get("search_mode", "auto")).lower()
    return mode if mode in SEARCH_MODES else "auto"


def get_default_search_mode() -> str:
    mode = str(_load().get("default_search_mode", "api")).lower()
    return mode if mode in {"api", "browser"} else "api"


def set_search_mode(mode: str) -> None:
    if mode in SEARCH_MODES:
        p = _load()
        p["search_mode"] = mode
        _save(p)


def is_silent_mode() -> bool:
    return bool(_load().get("silent_mode", False))


def silent_por() -> str:
    """V9.6.3: a execução de rotina que deixou o silêncio como está ("" = foi o senhor, ou outra coisa)."""
    return str(_load().get("_silent_por") or "")


def set_silent_mode(active: bool, por: str = "") -> bool:
    p = _load()
    p["silent_mode"] = bool(active)
    p["_silent_por"] = por
    _save(p)
    return bool(active)

