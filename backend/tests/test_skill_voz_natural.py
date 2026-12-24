"""V9.6.3: voz mais natural (interromper falando, "sim" seguro, resposta curta, sussurro, offline e correção)."""
import asyncio
import time
from datetime import datetime

import pytest

from core import confirm, fala_curta, runtime, session, speech, turn_timing, turns, watchers
from core.skills import registry
from modules import acoes, atencao, palavra_jarvis, prefs, rede, spotify, tools, tts
from modules.quick_replies import _norm
from skills import voz_natural


def casa(frase):
    hit = registry.match(_norm(frase), frase)
    return (hit[0].name, hit[1]) if hit else None


@pytest.fixture
def mudo(monkeypatch):
    """Sem som e sem telas: guarda o que foi falado (com o volume) e mandado."""
    out = {"falas": [], "sent": []}

    async def broadcast(ev):
        out["sent"].append(ev)

    async def tocar(text, on_playback_start=None):
        if on_playback_start:
            await on_playback_start()
        out["falas"].append((text, tts._current_volume()))

    monkeypatch.setattr(runtime.manager, "broadcast", broadcast)
    monkeypatch.setattr(speech, "generate_and_play_speech", tocar)
    speech._falando.clear()
    speech._ultima.update(texto="", fim=0.0, inicio=0.0)
    session.turn_id, session.busy, session.current_stop, session.pending_action = 0, False, None, None
    yield out
    speech._falando.clear()
    speech._ultima.update(texto="", fim=0.0, inicio=0.0)
    session.busy, session.pending_action = False, None


@pytest.fixture
def pela_voz():
    """O pedido veio do ouvido offline. Devolve como ele foi ouvido (dá para mudar)."""
    voz = {"nome": True, "conf": 1.0, "som": False}
    a, b = palavra_jarvis.ORIGIN.set("ouvido"), palavra_jarvis.VOZ.set(voz)
    yield voz
    palavra_jarvis.VOZ.reset(b)
    palavra_jarvis.ORIGIN.reset(a)


# ------------------------------------------------------------------ interromper falando
def test_jarvis_corta_a_fala_inteira(monkeypatch, tmp_path):
    """Corta o pedaço que toca E os seguintes (antes, a próxima frase do aviso começava)."""
    tocados = []

    async def sintetiza(text, path):
        pass

    def toca(path):
        tocados.append(path)
        tts.cortar_fala()  # o "Jarvis" chega durante o primeiro pedaço

    monkeypatch.setattr(tts, "_synthesize", sintetiza)
    monkeypatch.setattr(tts, "_play_audio_blocking", toca)
    monkeypatch.setattr(tts, "_split_chunks", lambda t: ["um pedaço", "dois pedaços", "três pedaços"])
    asyncio.run(tts.generate_and_play_speech("qualquer coisa"))
    assert len(tocados) == 1


def test_corte_para_o_turno_e_nao_executa_nada(mudo, monkeypatch):
    feitos = []

    async def run_confirmed(data):
        feitos.append(data)
        return "feito"

    from core.skills import executor

    monkeypatch.setattr(executor, "run_confirmed", run_confirmed)
    monkeypatch.setattr(tts, "cortar_fala", lambda: mudo.setdefault("cortes", []).append(1))

    async def cena():
        confirm.offer("skill", {"name": "x", "args": {}})
        session.busy = True
        with speech._dizendo("Apago 12 arquivos, senhor?", turno=True):
            r = await speech.cortar_por_voz()
        return r

    turno = session.turn_id
    assert asyncio.run(cena()) == {"cortou": True, "eco": False}
    assert mudo["cortes"] and session.turn_id == turno + 1 and not session.busy
    assert {"type": "speech_stop"} in mudo["sent"]
    assert not feitos and confirm.pending()  # nem executou nem esqueceu


def test_aviso_cortado_nao_cancela_o_pedido_em_andamento(mudo, monkeypatch):
    monkeypatch.setattr(tts, "cortar_fala", lambda: None)
    session.busy = True
    turno = session.turn_id

    async def cena():
        with speech._dizendo("Senhor, chuva às cinco.", turno=False):
            return await speech.cortar_por_voz()

    assert asyncio.run(cena())["cortou"] and session.busy and session.turn_id == turno


def test_a_propria_voz_dizendo_jarvis_nao_corta(mudo, monkeypatch):
    monkeypatch.setattr(tts, "cortar_fala", lambda: pytest.fail("cortou a própria voz"))

    async def cena():
        with speech._dizendo("Para confirmar, diga Jarvis, sim.", turno=True):
            durante = await speech.cortar_por_voz()
        return durante, await speech.cortar_por_voz()

    tts.marcar_nomes("Para confirmar, diga Jarvis, sim.", 2.0, time.monotonic() - 1.4)  # o nome acabou de sair da caixa
    durante, logo_depois = asyncio.run(cena())
    assert durante["eco"] and logo_depois["eco"] and not durante["cortou"]
    tts._nomes_no_ar.clear()
    assert asyncio.run(speech.cortar_por_voz()) == {"cortou": False, "eco": False}


def test_so_o_trecho_que_toca_faz_eco(monkeypatch):
    """Item 12: "Jarvis" no começo ou no fim de uma resposta longa não impede de cortar o meio."""
    texto = "Jarvis é o meu nome. " + "Uma explicação comprida sobre outro assunto. " * 6 + "Assina, Jarvis."
    tts.marcar_nomes(texto, 20.0, 100.0)
    assert tts.nome_no_ar(100.5) and tts.nome_no_ar(120.0)
    assert not tts.nome_no_ar(109.0)
    monkeypatch.setattr(tts.time, "monotonic", lambda: 109.0)
    monkeypatch.setattr(tts, "stop_playback", lambda: None)
    tts.cortar_fala()  # o fim não chegou a tocar: também não faz eco
    assert not tts.nome_no_ar(120.0)


def test_eco_na_fala_que_toca_de_verdade(monkeypatch, tmp_path):
    vistos = []

    async def sintetiza(text, path):
        with open(path, "wb") as f:
            f.write(b"x" * 60_000)  # 10 s de MP3 a 48 kbit/s

    monkeypatch.setattr(tts, "_synthesize", sintetiza)
    monkeypatch.setattr(tts, "_split_chunks", lambda t: ["Sem o nome aqui.", "Diga Jarvis."])
    monkeypatch.setattr(tts, "_play_audio_blocking", lambda p: vistos.append(bool(tts._nomes_no_ar)))
    tts._nomes_no_ar.clear()
    asyncio.run(tts.generate_and_play_speech("qualquer coisa"))
    assert vistos == [False, True]
    tts._nomes_no_ar.clear()


def test_na_voz_do_celular_vale_a_fala_inteira(mudo):
    with speech._dizendo("Diga Jarvis.", turno=True, aparelho=True):
        assert speech._eco()
    assert speech._eco()


def test_wake_depois_do_corte_so_escuta(mudo):
    r = asyncio.run(palavra_jarvis.on_wake("jarvis", 0.9, cortou=True))
    assert r["speech"] == "" and not mudo["falas"] and {"type": "state", "state": "listening"} in mudo["sent"]


# ------------------------------------------------------------------ o "sim" pela voz
@pytest.fixture
def oferta(monkeypatch, mudo):
    from core.skills import executor

    feitos = []

    async def run_confirmed(data):
        feitos.append(data["name"])
        return "feito"

    monkeypatch.setattr(executor, "run_confirmed", run_confirmed)
    confirm.offer("skill", {"name": "apagar", "args": {}})
    return feitos


def _dita(texto, cortada=False):
    if texto.startswith("Apago"):
        confirm.registrar(texto)
    confirm.falando(texto)
    if cortada:
        confirm.marcar_cortada(texto)


def test_sim_depois_de_cortar_a_pergunta_pergunta_de_novo(oferta, pela_voz):
    _dita("Apago 12 arquivos, senhor?", cortada=True)
    r = asyncio.run(confirm.answer("sim"))
    assert r.startswith("O senhor me interrompeu") and "Apago 12 arquivos" in r and not oferta
    confirm.falando(r)  # agora foi dita inteira
    assert asyncio.run(confirm.answer("sim")) == "feito" and oferta == ["apagar"]


def test_sim_para_outra_pergunta_nao_confirma(oferta, pela_voz):
    _dita("Apago 12 arquivos, senhor?")
    _dita("Quer que eu detalhe?")
    r = asyncio.run(confirm.answer("sim"))
    assert r.startswith("Só para ter certeza") and "Apago 12 arquivos" in r and not oferta


def test_sim_mal_ouvido_ou_da_tv_nao_confirma(oferta, pela_voz):
    _dita("Apago 12 arquivos, senhor?")
    de_novo = f"{confirm.NAO_OUVI} Apago 12 arquivos, senhor?"
    for conf in (0.5, 0.0, None):  # item 9: zero ou sem confiança é dúvida, não certeza
        pela_voz.update(conf=conf)
        assert asyncio.run(confirm.answer("sim")) == de_novo
    pela_voz.pop("conf")
    assert asyncio.run(confirm.answer("sim")) == de_novo
    pela_voz.update(conf=0.95, nome=False, som=True)  # "sim" solto com vídeo tocando
    assert asyncio.run(confirm.answer("sim")) == de_novo
    assert not oferta and confirm.pending()
    pela_voz.update(nome=True)  # "Jarvis, sim"
    assert asyncio.run(confirm.answer("sim")) == "feito"


def test_sim_sem_pergunta_registrada_nao_confirma(oferta, pela_voz):
    """Item 10: a primeira fala com "?" era tomada como a pergunta, mesmo sendo a de um aviso."""
    _dita("Quer que eu detalhe a previsão?")
    assert asyncio.run(confirm.answer("sim")) == confirm.SEM_PERGUNTA and not oferta
    _dita("Apago 12 arquivos, senhor?")
    assert asyncio.run(confirm.answer("sim")) == "feito"


def test_aviso_entre_a_oferta_e_a_pergunta(oferta, pela_voz):
    confirm.registrar("Apago 12 arquivos, senhor?")
    confirm.falando("Vai chover. Quer levar o guarda-chuva?")
    assert "Apago 12 arquivos" in asyncio.run(confirm.answer("sim")) and not oferta  # a dele ainda não foi dita
    confirm.falando("Apago 12 arquivos, senhor?")
    assert asyncio.run(confirm.answer("sim")) == "feito"


def test_toda_pergunta_de_habilidade_fica_registrada(real_skills, mudo, monkeypatch):
    from core.skills import SkillContext, SkillResult, executor

    def pergunta(ctx, **k):
        confirm.offer("skill", {"name": "x", "args": {}})
        return SkillResult(speech="Fecho o navegador, senhor?")

    monkeypatch.setattr(registry.get("voz_repetir"), "handler", pergunta)
    asyncio.run(executor.execute("voz_repetir", {}, SkillContext(message="repete")))
    assert confirm.pending()["pergunta"] == "Fecho o navegador, senhor?"
    antes = confirm.pending()
    confirm.registrar("Outra coisa?", antes)  # pendência que já existia: a resposta de agora não é a pergunta dela
    assert confirm.pending()["pergunta"] == "Fecho o navegador, senhor?"


def test_no_silencioso_a_pergunta_foi_lida_na_tela(oferta, pela_voz):
    prefs.set_silent_mode(True)
    confirm.registrar("Apago 12 arquivos, senhor?")
    assert asyncio.run(confirm.answer("sim")) == "feito"
    prefs.set_silent_mode(False)


def test_nao_vale_sempre_e_o_sim_digitado_tambem(oferta, pela_voz):
    _dita("Apago 12 arquivos, senhor?", cortada=True)
    pela_voz.update(conf=0.3)
    assert "Não mexi em nada" in asyncio.run(confirm.answer("nao"))
    confirm.offer("skill", {"name": "apagar", "args": {}})
    _dita("Apago 12 arquivos, senhor?", cortada=True)
    palavra_jarvis.ORIGIN.set("")  # digitado na central: o senhor leu a pergunta
    palavra_jarvis.VOZ.set(None)
    assert asyncio.run(confirm.answer("sim")) == "feito"
    palavra_jarvis.ORIGIN.set("ouvido")


def test_a_frase_de_duvida_nao_diz_o_nome():
    assert not speech._NOME.search(confirm.NAO_OUVI)  # senão o eco dela acionaria o ouvido


# ------------------------------------------------------------------ resposta curta
LONGA = " ".join(f"Esta é a frase número {n} de uma explicação bem comprida sobre o assunto." for n in
                 ("um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez"))


def test_fala_o_principal_e_deixa_o_resto_na_tela():
    r = fala_curta.resumir(LONGA)
    assert LONGA.startswith(r.split(" O resto")[0]) and r.endswith("O resto está na tela, senhor.") and len(r) < 420
    assert "pode detalhar" in fala_curta.resumir(LONGA, na_tela=False)  # sem tela aberta, não promete a tela
    assert fala_curta.resumir("Curta, senhor.") == "Curta, senhor."


@pytest.mark.parametrize("frase", ["detalha isso", "me explica melhor", "receita de pão", "conta uma história", "passo a passo"])
def test_quem_pede_detalhe_ouve_tudo(frase):
    assert fala_curta.pede_detalhe(_norm(frase))


@pytest.fixture
def ia(monkeypatch, mudo, real_skills):
    async def responde(message, on_step, **kw):
        mudo.setdefault("ia", []).append(message)
        return LONGA

    async def nada(*a, **k):
        return []

    monkeypatch.setattr(turns, "generate_jarvis_response", responde)
    monkeypatch.setattr(turns.reactive_cards, "detect_reactive_cards", nada)
    monkeypatch.setattr(turns, "get_quota_cooldown", lambda: (False, 0))
    session.history.clear()
    return mudo


def _turno(frase):
    async def cena():
        r = await turns.handle_turn(frase, routine=False)
        for _ in range(100):
            pend = [t for t in runtime.background_tasks if not t.done()]
            if not pend:
                break
            await asyncio.sleep(0.01)
        return r

    return asyncio.run(cena())


def test_turno_fala_curto_mostra_tudo_e_detalha_quando_pede(ia):
    r = _turno("filosofia estoica em linhas gerais")
    assert r["response"] == LONGA and ia["falas"][-1][0].endswith("O resto está na tela, senhor.") or \
        ia["falas"][-1][0].endswith("diga pode detalhar.")
    _turno("pode detalhar")
    assert ia["falas"][-1][0] == LONGA
    prefs.update({"resposta_curta": False})
    _turno("filosofia estoica em linhas gerais")
    assert ia["falas"][-1][0] == LONGA


# ------------------------------------------------------------------ sem internet
def test_offline_recusa_explicando_sem_chamar_a_ia(ia, monkeypatch):
    monkeypatch.setattr(rede, "sem_internet", lambda: True)
    r = _turno("filosofia estoica em linhas gerais")
    assert r["response"] == rede.RECUSA and "ia" not in ia
    for item in ("timer", "volume", "música", "HUD", "foco", "lembretes"):
        assert item in rede.RECUSA


def test_offline_executa_o_pacote_simples(ia, monkeypatch):
    from modules import system_control
    from skills import youtube_controle

    monkeypatch.setattr(rede, "sem_internet", lambda: True)
    volumes, teclas = [], []
    monkeypatch.setattr(system_control, "_set_volume", volumes.append)
    monkeypatch.setattr(youtube_controle, "via_media_key", lambda a: teclas.append(a) or True)
    monkeypatch.setattr(voz_natural, "_saindo_som", lambda: True)
    monkeypatch.setattr(spotify, "connected", lambda: True)
    monkeypatch.setattr(spotify, "pause", lambda: pytest.fail("chamou o Spotify sem internet"))
    assert "timer" in _turno("coloca um timer de 10 minutos")["response"].lower()
    _turno("volume em 30")
    _turno("pausa a música")
    _turno("apaga o HUD")
    r = _turno("me lembra de beber água amanhã às 15h")
    assert volumes == [30] and teclas == ["pausar"] and r["response"] != rede.RECUSA
    assert "ia" not in ia  # nada disso gastou IA
    tools._timers.clear()


def test_offline_a_voz_nem_tenta_a_da_microsoft(monkeypatch, tmp_path):
    rede._cache.update(em=time.monotonic(), fora=True)
    feitas = []
    monkeypatch.setattr(tts, "synthesize_offline", lambda t, p, v="+0%": feitas.append(v) or True)
    monkeypatch.setattr(tts, "_from_cache", lambda *a: False)
    monkeypatch.setattr(tts, "_synthesize_remote", lambda *a: pytest.fail("tentou a internet"))
    monkeypatch.setattr(tts, "volume_provider", lambda: "-50%")
    asyncio.run(tts._synthesize("oi", str(tmp_path / "a.mp3")))
    assert feitas == ["-50%"] and tts._volume_sapi("-50%") == 50 and tts._volume_sapi("+0%") == 100


def test_rede_confere_uma_vez_e_guarda(monkeypatch):
    import importlib.util

    spec = importlib.util.spec_from_file_location("rede_teste", rede.__file__)  # o conftest troca o sem_internet do módulo
    r = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(r)
    chamadas = []
    monkeypatch.setattr(r, "_conecta", lambda h, p: chamadas.append(h) and False)
    monkeypatch.setattr(r, "_pelo_proxy", lambda: False)
    assert r.sem_internet() and r.sem_internet() and len(chamadas) == len(r.ALVOS) + len(r.ALVOS_IA)
    assert r.fora_recente()


def _rede_de_verdade():
    import importlib.util

    spec = importlib.util.spec_from_file_location("rede_teste", rede.__file__)  # o conftest troca o sem_internet do módulo
    r = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(r)
    return r


def test_firewall_que_deixa_a_ia_passar_nao_e_sem_internet(monkeypatch):
    """Item 14."""
    r = _rede_de_verdade()
    monkeypatch.setattr(r, "_pelo_proxy", lambda: False)
    monkeypatch.setattr(r, "_conecta", lambda h, p: h == "api.groq.com")
    assert not r.sem_internet()


def test_rede_que_so_sai_pelo_proxy_nao_e_sem_internet(monkeypatch):
    import io
    import urllib.error

    r = _rede_de_verdade()
    monkeypatch.setattr(r, "_conecta", lambda h, p: False)
    monkeypatch.setattr(r.urllib.request, "getproxies", lambda: {"https": "http://proxy:8080"})
    monkeypatch.setattr(r.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b""))
    assert not r.sem_internet()

    def fora(*a, **k):
        raise urllib.error.HTTPError("u", 502, "x", {}, None)

    r._cache["em"] = 0.0
    monkeypatch.setattr(r.urllib.request, "urlopen", fora)  # o proxy responde que não alcança a internet
    assert r.sem_internet()
    monkeypatch.setattr(r.urllib.request, "getproxies", dict)
    assert not r._pelo_proxy()


# ------------------------------------------------------------------ sussurro
def _hora(monkeypatch, h, dia=22):
    monkeypatch.setattr(atencao, "_agora_sp", lambda: datetime(2026, 12, dia, h, 0))


def test_sussurro_liga_sozinho_a_noite(monkeypatch, real_skills):
    _hora(monkeypatch, 14)
    assert speech.volume_da_fala() == "+0%"
    _hora(monkeypatch, 23)
    assert speech.volume_da_fala() == speech.SUSSURRO


def test_volta_ao_normal_de_noite_vale_ate_de_manha(monkeypatch, real_skills):
    from core.skills import router

    _hora(monkeypatch, 23)
    assert "até de manhã" in asyncio.run(router.try_fast_path("volta ao normal")).speech
    assert speech.volume_da_fala() == "+0%"
    _hora(monkeypatch, 6, 23)
    assert speech.volume_da_fala() == "+0%"
    _hora(monkeypatch, 23, 23)
    assert speech.volume_da_fala() == speech.SUSSURRO  # na noite seguinte, baixo de novo


def test_fala_baixo_de_dia(monkeypatch, real_skills):
    from core.skills import router

    _hora(monkeypatch, 14)
    asyncio.run(router.try_fast_path("Jarvis, fala baixo"))
    assert speech.volume_da_fala() == speech.SUSSURRO
    asyncio.run(router.try_fast_path("volta ao normal"))
    assert speech.volume_da_fala() == "+0%"


@pytest.mark.parametrize("antes", ["nunca", "auto"])
def test_volta_ao_normal_devolve_a_escolha_das_configuracoes(monkeypatch, real_skills, antes):
    from core.skills import router

    _hora(monkeypatch, 14)
    prefs.update({"voz_baixa": antes})
    asyncio.run(router.try_fast_path("fala baixo"))
    asyncio.run(router.try_fast_path("fala baixo"))  # repetir não faz esquecer a escolha
    asyncio.run(router.try_fast_path("volta ao normal"))
    assert prefs.get_all()["voz_baixa"] == antes
    _hora(monkeypatch, 23)
    assert (speech.volume_da_fala() == speech.SUSSURRO) == (antes == "auto")


def test_alarme_fala_no_modo_silencioso(mudo):
    prefs.set_silent_mode(True)
    assert asyncio.run(speech.falar_alarme("Hora de acordar.")) and mudo["falas"] == [("Hora de acordar.", "+0%")]
    assert not asyncio.run(speech.say_quietly("Fala comum."))
    prefs.set_silent_mode(False)


def test_no_celular_so_o_que_nao_e_emergencia_sai_baixo(monkeypatch, mudo):
    from routes import system

    prefs.update({"voz_baixa": "sempre"})
    volumes = []

    async def sintetiza(text, path):
        volumes.append(tts._current_volume())
        with open(path, "wb") as f:
            f.write(b"mp3")

    monkeypatch.setattr(tts, "_synthesize", sintetiza)

    async def cena():
        await system.tts_audio(system.TtsRequest(text="Oi, senhor."))
        await system.tts_audio(system.TtsRequest(text="Timer terminou.", alto=True))
        await system.tts_audio(system.TtsRequest(text="Oi, senhor."))
        await speech.announce("Timer terminou, senhor.", "lembrete")

    asyncio.run(cena())
    assert volumes == [speech.SUSSURRO, "+0%", speech.SUSSURRO]
    assert next(e for e in mudo["sent"] if e["type"] == "speak_everywhere")["alto"] is True


def test_emergencia_e_alarme_nao_sussurram(monkeypatch, mudo, real_skills):
    _hora(monkeypatch, 23)
    atencao.permitir_emergencia_noite(True)
    critica = next(k for k, c in atencao.CATEGORIAS.items() if c.urgencia == "critica" and not c.marcado)

    async def cena():
        assert await watchers.deliver_alert(critica, "Senhor, emergência de teste.", celular=None) == "falar"
        await speech.falar_alarme("Hora de acordar.")
        await speech.say_quietly("Fala comum.")
        await asyncio.gather(*[t for t in runtime.background_tasks if not t.done()])

    asyncio.run(cena())
    volumes = dict(mudo["falas"])
    assert volumes["Senhor, emergência de teste."] == "+0%" and volumes["Hora de acordar."] == "+0%"
    assert volumes["Fala comum."] == speech.SUSSURRO


# ------------------------------------------------------------------ "um momento"
def test_um_momento_uma_vez_so_e_fica_no_autodiagnostico(monkeypatch, mudo):
    from config import settings
    from modules import autodiagnostico

    monkeypatch.setattr(settings, "FILLER_FIRST_DELAY", 0.02)
    turn_timing.reset_for_tests()

    async def cena():
        tok = turn_timing.start(1)
        stop = asyncio.Event()
        tarefa = asyncio.create_task(speech.filler_loop(stop))
        await asyncio.sleep(0.2)
        stop.set()
        await tarefa
        turn_timing.mark("ia")
        turn_timing.voice_started()
        turn_timing.finish()
        turn_timing.reset(tok)

    asyncio.run(cena())
    assert [f for f, _ in mudo["falas"]] == ["Um momento, senhor."]
    assert turn_timing.ultimo()["avisou"] and turn_timing.summary()["avisos_de_demora"] == 1
    fala = autodiagnostico.fala_ultima_resposta({"ts": 0, "caminho": "ia", "avisou": True, "skill": 0.1, "ia": 30.0, "voz": 31.0})
    assert fala.endswith("eu pedi um momento.") and "IA" in fala
    turn_timing.reset_for_tests()


def test_sem_um_momento_se_a_habilidade_ja_falou(monkeypatch, mudo):
    from config import settings

    monkeypatch.setattr(settings, "FILLER_FIRST_DELAY", 0.05)

    async def cena():
        tarefa = asyncio.create_task(speech.filler_loop(asyncio.Event()))
        await asyncio.sleep(0.01)
        await speech.say_quietly("Fale agora, senhor.")
        await tarefa

    asyncio.run(cena())
    assert [f for f, _ in mudo["falas"]] == ["Fale agora, senhor."]


# ------------------------------------------------------------------ frases
@pytest.mark.parametrize("frase,nome,args", [
    ("Jarvis, responde curto", "voz_resposta", {"modo": "curta"}),
    ("respostas completas", "voz_resposta", {"modo": "completa"}),
    ("fala baixo", "voz_baixa", {"ligar": True}),
    ("volta ao normal", "voz_baixa", {"ligar": False}),
    ("repete a última coisa", "voz_repetir", {}),
    ("repita", "voz_repetir", {}),
    ("o que você disse?", "voz_repetir", {}),
    ("pausa a música", "musica_do_pc", {"acao": "pausar"}),
    ("próxima música", "musica_do_pc", {"acao": "proxima"}),
    ("pula essa música", "musica_do_pc", {"acao": "proxima"}),
    ("música anterior", "musica_do_pc", {"acao": "anterior"}),
])
def test_frases(real_skills, frase, nome, args):
    assert casa(frase) == (nome, args)


@pytest.mark.parametrize("frase", ["baixa o volume", "toca música do Coldplay", "não sei", "não, o outro", "não precisa",
                                   "pausa o vídeo", "fala sobre o Brasil", "repita bom dia", "volume normal"])
def test_frases_que_nao_sao_daqui(real_skills, frase):
    hit = casa(frase)  # "não, o outro" sem um pedido antes também não é
    assert hit is None or hit[0] not in {"voz_resposta", "voz_baixa", "voz_repetir", "musica_do_pc", "corrigir_pedido"}


def test_repete_a_ultima_fala_ate_um_aviso(real_skills, mudo):
    from core.skills import router

    asyncio.run(speech.say_quietly("Senhor, chuva às cinco."))
    r = asyncio.run(router.try_fast_path("repete a última coisa"))
    assert r.speech == "Eu disse: Senhor, chuva às cinco."
    asyncio.run(speech.say_quietly(r.speech))
    assert asyncio.run(router.try_fast_path("repete")).speech == "Eu disse: Senhor, chuva às cinco."


# ------------------------------------------------------------------ "não, o outro"
@pytest.mark.parametrize("antes,alvo,args,depois", [
    ("Jarvis, coloca um timer de 10 minutos", "15", {}, "coloca um timer de 15 minutos"),
    ("coloca um timer de 10 minutos", "2 horas", {}, "coloca um timer de 2 horas"),
    ("volume em 30", "50", {}, "volume em 50"),
    ("abre a calculadora", "o bloco de notas", {}, "abre o bloco de notas"),
    ("organiza as janelas lado a lado", "foco", {"layout": "lado a lado"}, "organiza as janelas foco"),
])
def test_nova_frase(antes, alvo, args, depois):
    assert voz_natural.nova_frase(antes, alvo, args) == depois


def test_correcao_do_timer_troca_em_vez_de_somar(ia):
    tools._timers.clear()

    async def cena():  # num laço só: o fim do laço cancelaria o timer
        await turns.handle_turn("coloca um timer de 10 minutos", routine=False)
        antes = [j["total_seconds"] for j in tools._timers.values()]
        r = await turns.handle_turn("não, 15 minutos", routine=False)
        return antes, [j["total_seconds"] for j in tools._timers.values()], r["response"]

    antes, depois, fala = asyncio.run(cena())
    assert antes == [600] and depois == [900] and "15" in fala
    ultima = acoes.lista(dias=1)[0]
    assert ultima["porque"] == "correção do seu pedido anterior" and "15" in ultima["frase"]
    tools._timers.clear()


def test_correcao_desfaz_a_acao_anterior(ia, monkeypatch, tmp_path):
    """O item errado sai da lista e o certo entra, sem recomeçar a conversa."""
    from modules import shopping

    monkeypatch.setattr(acoes, "PASTA", tmp_path)
    monkeypatch.setattr(shopping, "_PATH", tmp_path / "compras.json")
    monkeypatch.setattr(shopping, "HIST_PATH", tmp_path / "compras_historico.json")
    _turno("coloca leite na lista de compras")
    assert [i["texto"] for i in shopping._load()] == ["Leite"]
    voz_natural._ultimo["args"] = {"item": "leite"}
    _turno("não, era café")
    assert [i["texto"] for i in shopping._load()] == ["Café"]


def _compras(monkeypatch, tmp_path):
    from modules import shopping

    monkeypatch.setattr(acoes, "PASTA", tmp_path)
    monkeypatch.setattr(shopping, "_PATH", tmp_path / "compras.json")
    monkeypatch.setattr(shopping, "HIST_PATH", tmp_path / "compras_historico.json")
    _turno("coloca leite na lista de compras")
    voz_natural._ultimo["args"] = {"item": "leite"}
    return lambda: [i["texto"] for i in shopping._load()]


@pytest.mark.parametrize("como", ["falha", "excecao", "sim"])
def test_correcao_que_nao_da_certo_mantem_o_anterior(ia, monkeypatch, tmp_path, como):
    """Item 11: antes o leite saía da lista e o café não entrava."""
    lista = _compras(monkeypatch, tmp_path)
    ident = voz_natural._ultimo["acao"]
    assert ident and acoes.por_id(ident)["reversivel"]

    async def nao_da(ctx, nome, args, frase):
        assert lista() == []
        if como == "excecao":
            raise RuntimeError("quebrou")
        return voz_natural.SkillResult(ok=como != "falha", pending=como == "sim", speech="Não deu, senhor."), False

    monkeypatch.setattr(voz_natural, "_refazer_pedido", nao_da)
    _turno("não, era café")
    assert lista() == ["Leite"]
    e = acoes.por_id(ident)
    assert not e["desfeito"] and acoes.desfazer(ident)[0] and lista() == []  # e o desfazer dele continua valendo


def test_correcao_desfaz_o_pedido_certo_e_nao_outro_igual(ia, monkeypatch, tmp_path):
    lista = _compras(monkeypatch, tmp_path)
    certo = voz_natural._ultimo["acao"]
    outro = acoes.registrar(titulo="outra", nivel="acao", resultado="sucesso", frase="coloca leite na lista de compras")
    _turno("não, era café")
    assert lista() == ["Café"] and acoes.por_id(certo)["desfeito"] and not acoes.por_id(outro)["desfeito"]


def test_correcao_do_timer_so_mexe_no_timer_do_pedido(ia):
    tools._timers.clear()

    async def cena():
        await turns.handle_turn("coloca um timer de 5 minutos", routine=False)
        await turns.handle_turn("coloca um timer de 10 minutos", routine=False)
        await turns.handle_turn("coloca um timer de 20 minutos", routine=False)
        await turns.handle_turn("não, 15 minutos", routine=False)
        return sorted(j["total_seconds"] for j in tools._timers.values())

    assert asyncio.run(cena()) == [300, 600, 900]
    tools._timers.clear()


def test_o_outro_com_duas_opcoes_e_pergunta_quando_nao_sabe(real_skills, mudo):
    from core.skills import router

    asyncio.run(router.try_fast_path("responde curto"))
    asyncio.run(router.try_fast_path("não, o outro"))
    assert prefs.get_all()["resposta_curta"] is False
    voz_natural._lembrar({"kind": "phrase", "message": "abre a calculadora"})
    assert asyncio.run(router.try_fast_path("não, o outro")).speech == "Qual, senhor?"
    assert casa("o bloco de notas") == ("corrigir_pedido", {"alvo": "o bloco de notas"})


def test_correcao_vence_em_dois_minutos(real_skills):
    voz_natural._lembrar({"kind": "phrase", "message": "abre a calculadora"})
    voz_natural._ultimo["em"] -= voz_natural.VALE_S + 1
    assert casa("não, o bloco de notas") is None


# ------------------------------------------------------------------ música
def test_musica_parada_nao_liga_ao_pedir_pausa(real_skills, monkeypatch):
    from core.skills import router
    from skills import youtube_controle

    monkeypatch.setattr(spotify, "connected", lambda: False)
    monkeypatch.setattr(voz_natural, "_saindo_som", lambda: False)
    monkeypatch.setattr(youtube_controle, "via_media_key", lambda a: pytest.fail("apertou a tecla"))
    assert "Não ouço nada" in asyncio.run(router.try_fast_path("pausa a música")).speech


def test_musica_pelo_spotify_e_reserva_na_tecla(real_skills, monkeypatch):
    from core.skills import router
    from skills import youtube_controle

    monkeypatch.setattr(spotify, "connected", lambda: True)
    monkeypatch.setattr(spotify, "next_track", lambda: None)
    assert asyncio.run(router.try_fast_path("próxima música")).data["via"] == "spotify"

    def falha():
        raise RuntimeError("sem aparelho")

    monkeypatch.setattr(spotify, "next_track", falha)
    monkeypatch.setattr(voz_natural, "_saindo_som", lambda: None)
    monkeypatch.setattr(youtube_controle, "via_media_key", lambda a: True)
    assert asyncio.run(router.try_fast_path("próxima música")).data["via"] == "tecla"
