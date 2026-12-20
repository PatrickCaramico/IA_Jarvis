"""V9.6.3: Modo Criador/Estúdio — modo estúdio, banco de ideias de vídeo, títulos pela IA e checklist."""
import asyncio

import pytest

from core.skills import router
from modules import focus
from skills import estudio as est


def say(phrase):
    return asyncio.run(router.try_fast_path(phrase))


@pytest.fixture(autouse=True)
def limpa():
    focus.session.__init__()
    yield
    focus.session.__init__()


@pytest.fixture
def pc_falso(monkeypatch):
    from core import runtime
    from modules import prefs, spotify

    estado = {"silencio": False, "pausou": False, "obs": 0}
    monkeypatch.setattr(prefs, "is_silent_mode", lambda: estado["silencio"])
    monkeypatch.setattr(prefs, "set_silent_mode", lambda v: estado.__setitem__("silencio", v) or True)
    monkeypatch.setattr(spotify, "connected", lambda: True)
    monkeypatch.setattr(spotify, "pause", lambda: estado.__setitem__("pausou", True))
    monkeypatch.setattr(est, "abrir_obs", lambda: estado.__setitem__("obs", estado["obs"] + 1) or "abrindo")
    monkeypatch.setattr(runtime, "track", lambda coro: coro.close())
    return estado


def test_entrar_e_sair(real_skills, pc_falso):
    async def run():
        r1 = await router.try_fast_path("modo estúdio")
        st = focus.session.status()
        r2 = await router.try_fast_path("terminei de gravar")
        return r1, st, r2

    r1, st, r2 = asyncio.run(run())
    assert r1.speech.startswith("Estúdio pronto, senhor. Música pausada e avisos guardados. Abrindo o OBS.")
    assert pc_falso["pausou"] and pc_falso["obs"] == 1
    assert st["tarefa"] == "gravação" and st["active"]
    assert r2.speech.startswith("Fim da gravação, senhor.")
    assert not focus.session.active and est._load()["ativo"] is False
    assert pc_falso["silencio"] is False  # volta como estava


def test_sair_sem_estar(real_skills, pc_falso):
    assert say("sai do modo estúdio").speech == "O modo estúdio não está ligado, senhor."


def test_silencia_depois(pc_falso, monkeypatch):
    est._save({"ativo": True})

    async def sem_espera(_s):
        return None

    monkeypatch.setattr(est.asyncio, "sleep", sem_espera)
    asyncio.run(est._silenciar_depois())
    assert pc_falso["silencio"] is True


@pytest.mark.parametrize("frase,titulo", [
    ("ideia de vídeo: tier list dos jogos de 2026", "tier list dos jogos de 2026"),
    ("anota uma ideia de vídeo sobre o setup novo", "o setup novo"),
    ("nova ideia pra vídeo reagindo ao trailer", "reagindo ao trailer"),
])
def test_parse_ideia(frase, titulo):
    assert est._parse_ideia(router._norm(frase), frase) == {"titulo": titulo}


def test_banco_de_ideias(real_skills):
    r = say("ideia de vídeo: tier list dos jogos de 2026")
    assert r.speech == "Ideia de vídeo anotada, senhor: Tier list dos jogos de 2026. É a primeira do banco."
    say("ideia de vídeo: review do setup novo")
    assert say("ideia de vídeo: review do setup novo").speech.startswith("Essa ideia já está no banco")
    assert say("gravei o vídeo da tier list").speech == ("Anotado, senhor: Tier list dos jogos de 2026 está gravado. "
                                                         "Próxima etapa: editado.")
    assert "checklist de publicação" in say("o vídeo da tier list está editado").speech
    r = say("quais são minhas ideias de vídeo?")
    assert r.speech.startswith("São 2 vídeos em andamento, senhor:")
    assert "O mais adiantado é Tier list dos jogos de 2026, editado." in r.speech
    assert say("publiquei o vídeo da tier list").speech == "Parabéns, senhor: Tier list dos jogos de 2026 publicado."
    assert r.cards[0]["data"]["rows"][0] == {"label": "EDITADO", "value": "Tier list dos jogos de 2026"}


def test_ideia_comum_continua_no_bloco(real_skills):
    r = say("anota uma ideia: app de receitas com a câmera")
    assert r is None or "vídeo" not in (r.speech or "")


def test_etapa_de_video_desconhecido_segue(real_skills):
    assert est._parse_etapa(router._norm("gravei o vídeo do casamento"), "") is None


def test_checklist(real_skills):
    r = say("checklist de publicação")
    assert r.speech.startswith("Antes de publicar, senhor:")
    assert r.cards[0]["data"]["rows"][0]["label"] == "Miniatura"


RESPOSTA = """TÍTULOS:
1. Tier list dos jogos de 2026
2. Os melhores jogos de 2026
3. Ranqueei todos os jogos de 2026
4. 2026 foi o ano dos games?
5. Do pior ao melhor de 2026
DESCRIÇÃO: Ranqueei os jogos que mais joguei em 2026. Concorda com a lista?
TAGS: tier list, jogos 2026, games"""


def test_titulos(real_skills, monkeypatch):
    from services import llm_orchestrator
    from skills import clipboard_ai

    copiado = {}
    monkeypatch.setattr(llm_orchestrator, "ask_text", lambda p, **kw: RESPOSTA)
    monkeypatch.setattr(clipboard_ai, "write_clipboard", lambda t: copiado.setdefault("t", t) or True)
    say("ideia de vídeo: tier list dos jogos de 2026")
    r = say("títulos para o vídeo da tier list")
    assert r.speech == ("5 títulos prontos, senhor. O primeiro: Tier list dos jogos de 2026. Já está tudo na área de "
                        "transferência.")
    assert r.cards[0]["data"]["source"] == "Tier list dos jogos de 2026"
    assert copiado["t"].startswith("1. Tier list dos jogos de 2026") and "Tags: tier list" in copiado["t"]


def test_partes():
    t, d, g = est.titulos_partes(RESPOSTA)
    assert len(t) == 5 and d.startswith("Ranqueei") and g == "tier list, jogos 2026, games"


# ------------------------------------------------------------------ revisão da Muse (PR #187)
def test_banco_cheio_conta_so_em_andamento(real_skills, monkeypatch):
    monkeypatch.setattr(est, "MAX_IDEIAS", 2)
    est._save({"ideias": [{"titulo": f"Publicado {n}", "etapa": "publicado"} for n in range(5)]})
    assert say("ideia de vídeo: primeira").ok
    assert say("ideia de vídeo: segunda").ok
    r = say("ideia de vídeo: terceira")
    assert r.ok is False and r.speech == ("O banco já tem 2 vídeos em andamento, senhor. Marque alguns como publicados "
                                          "para abrir espaço.")
    say("publiquei o vídeo primeira")
    assert say("ideia de vídeo: terceira").ok


def test_publicados_antigos_saem(real_skills, monkeypatch):
    monkeypatch.setattr(est, "MAX_PUBLICADOS", 3)
    est._save({"ideias": [{"titulo": f"Velho {n}", "etapa": "publicado", "publicado": f"2026-0{n + 1}-01"}
                          for n in range(5)]})
    say("ideia de vídeo: nova")
    titulos = [i["titulo"] for i in est._load()["ideias"]]
    assert "Velho 0" not in titulos and "Velho 4" in titulos and "Nova" in titulos


def test_ja_ligado_nao_mexe(real_skills, pc_falso):
    async def run():
        await router.try_fast_path("modo estúdio")
        desde = est._load()["desde"]
        r = await router.try_fast_path("modo estúdio")
        return desde, r

    desde, r = asyncio.run(run())
    assert r.speech == "O modo estúdio já está ligado, senhor. Para sair, diga \"terminei de gravar\"."
    assert est._load()["desde"] == desde and pc_falso["obs"] == 1


def test_spotify_desconectado_e_obs_sem(real_skills, pc_falso, monkeypatch):
    from modules import spotify

    monkeypatch.setattr(spotify, "connected", lambda: False)
    monkeypatch.setattr(est, "abrir_obs", lambda: "sem")
    r = say("modo estúdio")
    assert r.speech.startswith("Estúdio pronto, senhor. Avisos guardados. Não encontrei o OBS instalado")
    assert "pausada" not in r.speech and not pc_falso["pausou"]


def test_falha_na_pausa_e_obs_erro(real_skills, pc_falso, monkeypatch):
    from modules import spotify

    def falha():
        raise RuntimeError("sem dispositivo")

    monkeypatch.setattr(spotify, "pause", falha)
    monkeypatch.setattr(est, "abrir_obs", lambda: "erro")
    r = say("modo estúdio")
    assert "pausada" not in r.speech
    assert "Não consegui pausar a música; pause pelo Spotify." in r.speech
    assert "O OBS não abriu; abra pelo menu Iniciar." in r.speech


def test_casamento_ambiguo_pergunta(real_skills):
    est._save({"ideias": [{"titulo": "Review do setup gamer", "etapa": "ideia"},
                          {"titulo": "Review do teclado gamer", "etapa": "ideia"},
                          {"titulo": "Tier list dos jogos de 2026", "etapa": "ideia"}]})
    r = say("gravei o vídeo da review gamer")
    assert r.speech == ("Qual deles, senhor: Review do setup gamer ou Review do teclado gamer? Diga o nome mais "
                        "completo.")
    assert all(i["etapa"] == "ideia" for i in est._load()["ideias"])
    # uma palavra só em comum não basta mais
    assert est.candidatos(est._load(), "jogos do ano passado retrô") == []


def test_regressao_pede_sim(real_skills):
    from core import confirm

    est._save({"ideias": [{"titulo": "Tier list dos jogos de 2026", "etapa": "publicado"}]})
    r = say("gravei o vídeo da tier list")
    assert r.speech == ("Tier list dos jogos de 2026 está publicado, senhor. Volto para gravado? Diga sim para "
                        "confirmar.")
    assert est._load()["ideias"][0]["etapa"] == "publicado"
    out = asyncio.run(confirm.answer("sim"))
    assert "está gravado" in out
    assert est._load()["ideias"][0]["etapa"] == "gravado"


def test_mesma_etapa(real_skills):
    est._save({"ideias": [{"titulo": "Tier list dos jogos de 2026", "etapa": "gravado"}]})
    assert say("gravei o vídeo da tier list").speech == "Tier list dos jogos de 2026 já está gravado, senhor."


def test_titulos_e_acao_e_regra_do_canal(real_skills):
    from core.skills import registry

    assert registry.get("estudio_titulos").permission.name == "ACTION"
    p = est.titulos_prompt("tier list")
    assert "só entretenimento de games" in p and "suporte técnico" in p and "carreira" in p
