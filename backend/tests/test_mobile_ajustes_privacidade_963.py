"""V9.6.3 (mobile, revisão dos PRs 248 a 251): o que é só do PC não escapa por outra porta."""
import asyncio
import time

import pytest

import main
from core import runtime, session, speech, turns, voice_route
from core.skills import executor, registry
from core.skills.base import SkillContext
from modules import access, anotacoes, cloud_sync, memory, perfil_vivo, prefs, so_no_pc
from routes.profile import PrefsRequest
from tests.test_mobile_so_no_pc_963 import celular, de_fora  # noqa: F401 - fixtures


class Tela:
    def __init__(self, host):
        self.client, self.headers, self.recebeu = type("C", (), {"host": host})(), {}, []

    async def send_json(self, evento):
        self.recebeu.append(evento)

    def textos(self):
        return " ".join(str(e) for e in self.recebeu)


@pytest.fixture
def telas(monkeypatch, real_skills):
    async def fala(texto, *a, **k):
        with speech._dizendo(texto, turno=True):  # noqa: SLF001 - a última fala fica registrada, sem tocar som
            pass
        session.busy = False

    monkeypatch.setattr(turns.speech, "speak", fala)
    access.reset_for_tests(access.UNLOCKED)
    session.history.clear()
    session.busy = False
    pc, fone = Tela("127.0.0.1"), Tela("192.168.0.77")
    monkeypatch.setattr(runtime.manager, "connections", {pc, fone})
    yield pc, fone
    session.history.clear()
    session.pending_action = None


def _pede(frase):
    async def go():
        r = await turns.handle_turn(frase, routine=False)
        await asyncio.sleep(0.05)
        return r
    return asyncio.run(go())


# ------------------------------------------------------------------ 1. a ilha
def test_a_ilha_nao_conta_a_resposta_privada_nem_o_microfone(celular):  # noqa: F811
    from fastapi.testclient import TestClient

    runtime.note_island({"type": "response", "text": "O cofre fica no armário azul", "so_pc": True})
    pc = TestClient(main.app).get("/api/desk/island").json()
    fone = celular.get("/api/desk/island").json()
    assert "armário" in pc["resposta"] and "microfone" in pc
    assert fone["resposta"] == "" and "microfone" not in fone
    runtime.note_island({"type": "response", "text": "São dez horas"})
    assert celular.get("/api/desk/island").json()["resposta"] == "São dez horas"


def test_o_estado_do_microfone_vai_sem_o_nome_do_aparelho(celular):  # noqa: F811
    dados = celular.get("/api/voice/mic").json()
    assert set(dados) == {"estado", "rotulo", "espera_ligada", "ouvido", "neste_pc"}
    fora = so_no_pc.para_fora({"type": "microfone", "estado": "espera", "nome": "Fone do quarto", "peso": 3})
    assert fora["estado"] == "espera" and "nome" not in fora and "peso" not in fora


@pytest.mark.parametrize("metodo,rota", [("GET", "/api/face/present"), ("POST", "/api/auth/verify"), ("GET", "/api/notifications")])
def test_o_celular_nao_liga_a_camera_da_casa_nem_le_os_avisos_do_windows(celular, metodo, rota):  # noqa: F811
    r = celular.request(metodo, rota)
    assert r.status_code == 403 and r.json()["code"] == "so_no_pc"


def test_o_celular_nao_liga_habilidade_do_pc_nem_escolhe_o_microfone(real_skills, celular):  # noqa: F811
    assert celular.post("/api/skills/modo_microfone/toggle", json={"enabled": False}).status_code == 403
    assert celular.post("/api/audio", json={"input": "x"}).status_code == 403


def test_historico_no_celular_sem_as_frases_privadas(real_skills, celular, monkeypatch):  # noqa: F811
    from modules import acoes

    linhas = [{"id": "a", "skill": "memoria_sobre", "frase": "o que você sabe da viagem", "titulo": "lembrar"},
              {"id": "b", "skill": "", "frase": "paguei a dívida do banco", "titulo": "ação"},
              {"id": "c", "skill": "converter", "frase": "5 milhas em km", "titulo": "converter"}]
    monkeypatch.setattr(acoes, "lista", lambda *a, **k: list(linhas))
    assert [e["id"] for e in celular.get("/api/acoes").json()["acoes"]] == ["c"]
    assert celular.post("/api/acoes/a/desfazer").status_code == 403


# ------------------------------------------------------------------ 2. não transmitir é diferente de não guardar
def test_resposta_do_pc_fica_no_pc_e_na_conversa(telas):
    pc, fone = telas
    perfil_vivo.add("Gosto de café sem açúcar")
    r = _pede("o que você sabe sobre mim?")
    assert "café" in r["response"] and "café" in pc.textos()
    assert "café" not in fone.textos()
    assert fone.recebeu[-1]["type"] in {"state", "step", "reset"}  # a tela dele não fica presa em "pensando"
    assert any("café" in h["content"] for h in session.history)  # guardada, só não transmitida
    assert memory.last_exchange()["so_pc"] is True


def test_o_celular_nao_puxa_depois_a_resposta_que_ficou_no_pc(telas):
    perfil_vivo.add("Gosto de café sem açúcar")
    _pede("o que você sabe sobre mim?")
    token = voice_route.set_remote(True)
    try:
        assert session.conversa() == [] and speech.ultima_fala() == ""
        assert "Sobre qual assunto" in _pede("mais detalhes")["response"]
        assert "café" not in _pede("repete a última coisa")["response"]
    finally:
        voice_route.reset_remote(token)
    assert any("café" in h["content"] for h in session.conversa())


def test_a_resposta_privada_nao_vai_ao_celular_nem_a_pedido(telas):
    perfil_vivo.add("Gosto de café sem açúcar")
    _pede("o que você sabe sobre mim?")
    assert "só no seu PC" in _pede("manda isso pro celular")["response"]


def test_a_marca_vale_quando_quem_chama_a_habilidade_e_a_ia(telas):
    pc, fone = telas
    perfil_vivo.add("Gosto de café sem açúcar")

    async def go():
        runtime.comecar_turno()
        loop = asyncio.get_running_loop()
        await asyncio.to_thread(executor.run_from_thread, loop, "o_que_sabe_de_mim", {}, SkillContext(origin="llm"))
        assert runtime.so_neste_pc()
        await runtime.manager.broadcast({"type": "response_delta", "text": "O senhor gosta de café"})

    asyncio.run(go())
    assert "café" in pc.textos() and "café" not in fone.textos()


def test_pedido_comum_continua_aparecendo_no_celular(telas):
    _, fone = telas
    _pede("quanto é 5 milhas em km")
    assert any(e["type"] == "response" for e in fone.recebeu)


# ------------------------------------------------------------------ 3. habilidades de memória pelo celular
def test_nao_guardar_mais_pelo_celular_nao_apaga_nem_revela(real_skills, de_fora):  # noqa: F811
    perfil_vivo.add("Gosto de café sem açúcar")
    r = asyncio.run(executor.execute("nao_guardar_mais", {}, SkillContext(remote=True)))
    assert not r.ok and "café" not in r.speech and perfil_vivo.facts()


def test_anotar_pelo_celular_so_confirma(real_skills, de_fora):  # noqa: F811
    anotacoes.adicionar("O piso da reforma custa 80 o metro", "reforma")
    r = asyncio.run(executor.execute("cerebro_anotar", {"texto": "piso da reforma em cinza", "assunto": "reforma"}, SkillContext(remote=True)))
    assert r.speech == "Anotado, senhor." and not r.cards
    perfil_vivo.add("Gosto de café sem açúcar")
    r = asyncio.run(executor.execute("anotar_sobre_mim", {"fato": "eu gosto de café sem açúcar"}, SkillContext(remote=True)))
    assert "já sabia" not in r.speech or "café" not in r.speech


# ------------------------------------------------------------------ 4. preferências
LIVRES = set("""ai_name color_theme background_style widgets widget_layout llm_provider personality_mode search_mode
default_search_mode deep_search_allowed deep_search_daily_limit silent_mode fan_mode_enabled fan_team fan_auto_on_match_day fan_shout_enabled
briefing_entry unlock_greeting voz_baixa voz_baixa_antes voz_normal_ate resposta_curta voice_style briefing_curto briefing_noticias
briefing_news_themes acoes_retencao_dias always_on keep_awake abrir_ao_entrar abrir_bloqueio_migrado avisar_ligar_desligar news_notify_enabled
audio_output_device site_window_mode site_browser countdowns festas modo_fa intro_song intro_song_on_entry intro_song_morning
aviso_falado_minutos auto_optimize_enabled music_volume briefing_pause_music briefing_end_volume intro_song_morning_day intro_song_morning_ok_day
fan_intro_playlist_uri timer_voz_final o_que_perdi_auto water_vessel water_quick_ml water_sound water_pace_hint
routine_suggestions_enabled sfx_volume sfx_mode a11y_text_scale a11y_high_contrast a11y_reduce_motion""".split())


def test_toda_preferencia_foi_classificada():
    """Preferência nova: diga se só o PC muda (so_no_pc.PREFS_SO_PC) ou se o celular também pode (LIVRES, aqui)."""
    todas = set(prefs._DEFAULTS) | set(PrefsRequest.model_fields)  # noqa: SLF001
    assert todas - so_no_pc.PREFS_SO_PC - LIVRES == set()
    assert so_no_pc.PREFS_SO_PC & LIVRES == set()
    assert so_no_pc.PREFS_SO_PC - todas == set() and so_no_pc.PREFS_LEITURA <= so_no_pc.PREFS_SO_PC


@pytest.mark.parametrize("corpo", [{"voice_listener_enabled": True}, {"sentinel_enabled": True}, {"clap_auto_enter": True},
                                   {"lock_backend_enforce": False}, {"lock_guest_enabled": True}, {"hands_free_enabled": True}])
def test_o_celular_nao_muda_o_que_e_so_do_pc(celular, corpo):  # noqa: F811
    assert celular.patch("/api/prefs", json=corpo).status_code == 403


def test_o_celular_le_as_preferencias_sem_as_sensiveis(celular):  # noqa: F811
    prefs.update(calendar_ics_url="https://exemplo.invalid/segredo.ics")
    for dados in (celular.get("/api/prefs").json(), celular.patch("/api/prefs", json={"color_theme": "blue"}).json()):
        assert not {"triggers", "protocols", "custom_shortcuts", "calendar_ics_url", "mic_mode", "camera_index", "voice_listener_enabled", "checkin_saude", "memory_auto_learn"} & set(dados)
        assert "segredo" not in str(dados)
    dados = celular.get("/api/prefs").json()
    assert dados["color_theme"] == "blue" and "lock_accent" in dados
    fora = so_no_pc.para_fora({"type": "prefs_updated", "mic_mode": "palavra", "silent_mode": True})
    assert fora == {"type": "prefs_updated", "silent_mode": True}


# ------------------------------------------------------------------ 5. memória para a nuvem e para o celular
def test_nuvem_e_celular_so_recebem_o_que_pode_sair():
    for fato in ("Torço pelo Palmeiras", "Tomo remédio para pressão", "Minha dívida no banco é de R$ 900"):
        perfil_vivo.add(fato)
    perfil_vivo.add("Escondo o presente no armário")
    perfil_vivo.ajustar(perfil_vivo.facts()[-1]["id"], privada=True)
    foto = str(cloud_sync.snapshot()["perfil"]["memorias"])
    token = voice_route.set_remote(True)
    try:
        contexto = perfil_vivo.prompt_context("me fala do remédio, da dívida e do presente")
    finally:
        voice_route.reset_remote(token)
    for texto in (foto, contexto):
        assert "Palmeiras" in texto
        assert not any(p in texto for p in ("remédio", "dívida", "presente"))


def test_conversa_marcada_nao_vai_ao_contexto_do_celular(monkeypatch):
    memory.add_conversation("o que sabe de mim", "Gosta de café", so_pc=True)
    monkeypatch.setattr(memory, "_BOOT", time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() + 60)))
    assert "café" in memory.prompt_context()
    token = voice_route.set_remote(True)
    try:
        assert "café" not in memory.prompt_context()
    finally:
        voice_route.reset_remote(token)


def test_o_catalogo_real_foi_conferido(real_skills):
    assert registry.get("o_que_sabe_de_mim") and so_no_pc.habilidade(registry.get("nao_guardar_mais"))
