"""V9.6.3: o JARVIS se cuidando (serviço fora, microfone mudo, causa desconhecida, um aviso por falha, nada sensível)."""
import asyncio
import time
from datetime import datetime, timedelta

import pytest

from core import confirm, runtime, session, speech, turn_timing, watchers
from core.skills import router
from modules import access, atencao, audio_sonda, event_log, health_check, prefs, saude, servicos
from modules import autodiagnostico as ad
from routes import health as rota
from services import llm_orchestrator
from skills import saude_do_jarvis as skill_saude

AGORA = datetime(2026, 12, 22, 15, 0)
SEGREDO = "sk-segredo1234567890"


@pytest.fixture(autouse=True)
def saida(real_skills, monkeypatch):
    out = {"tela": [], "voz": [], "celular": []}

    async def bc(msg):
        out["tela"].append(msg)
        return 1

    async def say(text, forcar=False):
        out["voz"].append(text)
        return True

    monkeypatch.setattr(runtime.manager, "broadcast", bc)
    monkeypatch.setattr(speech, "say_quietly", say)
    monkeypatch.setattr(runtime, "notify", lambda *a, **k: out["celular"].append(a))
    monkeypatch.setattr(session, "busy", False)
    monkeypatch.setattr(session, "pending_action", None)
    turn_timing.reset_for_tests()
    yield out
    turn_timing.reset_for_tests()


def pedir(frase):
    return asyncio.run(router.try_fast_path(frase))


def pecas(monkeypatch, *itens):
    async def fn(_ativo):
        return [dict(i) for i in itens]

    monkeypatch.setattr(ad, "VERIFICACOES", (("x", "X", fn),))


def bom(ident="internet", nome="Internet"):
    return ad.item(ident, nome, ad.OK, "ok")


def ruim(ident="ia", nome="Inteligência artificial", status=ad.FORA, detalhe="não consegui conectar", acao="Confira a internet do PC."):
    return ad.item(ident, nome, status, detalhe, acao)


def sonda(monkeypatch, microfone=None, som=None, desmuta=True):
    chamadas = []

    def rodar(acao, mic="", prazo=12):
        chamadas.append(acao)
        if acao == "estado":
            return {"microfone": microfone, "saida": {"nome": "Caixa", "mudo": False, "volume": 50}}
        if acao == "desmutar":
            return {"mudo": not desmuta}
        if isinstance(som, Exception):
            raise som
        return som

    monkeypatch.setattr(audio_sonda, "rodar", rodar)
    return chamadas


MIC = {"nome": "USB", "mudo": False, "volume": 90}


# ------------------------------------------------------------------ como você está?
def test_tudo_certo_mantem_a_fala_curta(monkeypatch):
    pecas(monkeypatch, bom(), bom("ia", "IA"))
    r = pedir("Jarvis, como você está?")
    assert r.speech.startswith("Tudo em ordem, senhor.") and r.cards[0]["data"]["tag"] == "🩺 COMO EU ESTOU"


def test_servico_fora_aparece_como_fora(monkeypatch):
    pecas(monkeypatch, bom(), ruim())
    r = pedir("como você está?")
    assert r.speech.startswith("Há um problema, senhor. Inteligência artificial: não consegui conectar. Confira a internet")
    assert "Tudo em ordem" not in r.speech and "Sem a IA, continuam" in r.speech
    assert r.cards[0]["data"]["rows"][0]["label"].startswith("❌")


def test_sem_internet_e_um_problema_so_e_diz_o_que_continua(monkeypatch):
    pecas(monkeypatch, ruim("internet", "Internet", detalhe="sem conexão"), ruim(), ruim("agenda", "Agenda"))
    fala = pedir("como você está?").speech
    assert "Sem internet, continuam" in fala and "Inteligência artificial:" not in fala and "Agenda:" not in fala


def test_o_que_nao_deu_para_verificar_nao_passa_por_certo(monkeypatch):
    async def quebra(_ativo):
        raise RuntimeError(SEGREDO)

    async def lenta(_ativo):
        await asyncio.sleep(5)

    monkeypatch.setattr(ad, "PRAZO_S", 0.05)
    monkeypatch.setattr(ad, "VERIFICACOES", (("voz", "Voz", quebra), ("ia", "IA", lenta)))
    r = pedir("como você está?")
    assert "Não consegui verificar: voz, ia." in r.speech and SEGREDO not in r.speech + str(r.cards) + str(r.data)


def test_registros_ilegiveis_nao_escondem_as_pecas(monkeypatch):
    pecas(monkeypatch, ruim())
    monkeypatch.setattr(saude, "report", lambda: 1 / 0)
    assert "não consegui conectar" in pedir("como você está?").speech


# ------------------------------------------------------------------ as verificações
def test_ia_fora_com_motivo_e_sem_motivo(monkeypatch):
    monkeypatch.setattr(llm_orchestrator, "provider_keys", lambda: {"groq": True})

    def falha(exc):
        def ask(_p):
            raise exc
        return ask

    monkeypatch.setattr(llm_orchestrator, "ask_text", falha(RuntimeError(f"401 invalid api key {SEGREDO}")))
    x = asyncio.run(ad.ver_ia(True))
    assert (x["status"], x["detalhe"]) == (ad.FORA, "o acesso foi recusado") and SEGREDO not in str(x)
    monkeypatch.setattr(llm_orchestrator, "ask_text", falha(RuntimeError(f"zzz {SEGREDO}")))
    x = asyncio.run(ad.ver_ia(True))
    assert x["status"] == ad.FORA and "não sei o motivo" in x["detalhe"] and SEGREDO not in str(x)


def test_rodada_automatica_nao_gasta_a_ia(monkeypatch):
    monkeypatch.setattr(llm_orchestrator, "provider_keys", lambda: {"groq": True})
    monkeypatch.setattr(llm_orchestrator, "ask_text", lambda _p: 1 / 0)
    assert "não testei agora" in asyncio.run(ad.ver_ia(False))["detalhe"]
    servicos.anotar("ia", RuntimeError("429 quota"))
    assert asyncio.run(ad.ver_ia(False))["detalhe"] == "chegou no limite de uso"
    servicos.anotar("ia")
    assert asyncio.run(ad.ver_ia(True))["status"] == ad.OK  # acabou de responder: não pergunta de novo


def test_quem_usa_a_ia_anota_o_resultado(monkeypatch):
    monkeypatch.setattr(llm_orchestrator, "_call_groq", lambda *a: (_ for _ in ()).throw(TimeoutError("timed out")))
    with pytest.raises(TimeoutError):
        llm_orchestrator._call_one("groq", "p", None, [], False)  # noqa: SLF001
    assert servicos.ultimo("ia", 60)["motivo"] == "demorou demais para responder"
    monkeypatch.setattr(llm_orchestrator, "_call_gemini", lambda *a, **k: "ok")
    llm_orchestrator._call_one("gemini", "p", None, [], False)  # noqa: SLF001
    assert servicos.ultimo("ia", 60)["funcionou"]  # a reserva respondeu: a IA está no ar


def test_internet_fora_e_historico_que_nao_grava(monkeypatch):
    monkeypatch.setattr(health_check, "check_internet", lambda: {"status": "fail", "ms": None})
    assert asyncio.run(ad.ver_internet(False))["status"] == ad.FORA
    servicos.anotar("historico", OSError("No space left on device"))
    assert "o disco encheu" in asyncio.run(ad.ver_historico(False))["detalhe"]


def test_arquivo_com_bom_nao_e_dano_e_o_dano_de_verdade_tem_nome(monkeypatch, tmp_path):
    monkeypatch.setattr(health_check.settings, "DATA_DIR", tmp_path)
    (tmp_path / "app.json").write_bytes(b"\xef\xbb\xbf{}")
    assert asyncio.run(ad.ver_dados(False))["status"] == ad.OK
    (tmp_path / "notas.json").write_text("{quebrado", encoding="utf-8")
    x = asyncio.run(ad.ver_dados(False))
    assert x["status"] == ad.FORA and x["detalhe"] == "danificado: notas.json"
    for n in ("a", "b", "c"):
        (tmp_path / f"{n}.json").write_text("{", encoding="utf-8")
    d = asyncio.run(ad.ver_dados(False))["detalhe"]
    assert d.endswith(" e mais 2") and d.count(".json") == 2


def test_fila_de_avisos_presa(monkeypatch):
    monkeypatch.setattr(atencao, "prontos", lambda: [{"id": "1"}])
    assert asyncio.run(ad.ver_avisos(False))["status"] == ad.OK  # acabou de ficar pronta
    ad._fila["desde"] -= ad.FILA_PRESA_S + 1  # noqa: SLF001
    assert asyncio.run(ad.ver_avisos(False))["status"] == ad.ATENCAO
    monkeypatch.setattr(atencao, "prontos", lambda: [])
    assert asyncio.run(ad.ver_avisos(False))["status"] == ad.OK


# ------------------------------------------------------------------ microfone
def test_microfone_mudo_e_explicado_e_o_sim_resolve(monkeypatch):
    chamadas = sonda(monkeypatch, {**MIC, "mudo": True})
    r = pedir("testa o microfone")
    assert "está no mudo no Windows" in r.speech and "ouvir" not in chamadas
    assert asyncio.run(confirm.answer("sim")) == "Pronto, senhor. O microfone saiu do mudo." and chamadas[-1] == "desmutar"


@pytest.mark.parametrize("microfone,som,trecho", [
    (MIC, {"pico": 0.0, "medio": 0.0}, "só chega silêncio"),
    (MIC, {"pico": 0.02, "medio": 0.004}, "quase não ouvi voz"),
    (MIC, {"pico": 0.4, "medio": 0.05}, "Ouvi o senhor bem"),
    (MIC, RuntimeError("PortAudio"), "não sei o motivo"),
    (None, None, "Não achei nenhum microfone"),
])
def test_microfone_cada_caso(monkeypatch, saida, microfone, som, trecho):
    sonda(monkeypatch, microfone, som)
    assert trecho in pedir("testa o microfone").speech and confirm.pending() is None


def test_nao_conseguiu_tirar_do_mudo_nao_diz_que_tirou(monkeypatch):
    sonda(monkeypatch, MIC, desmuta=False)
    assert "Não consegui" in pedir("tira o microfone do mudo").speech


def test_rodada_automatica_nao_abre_o_microfone(monkeypatch):
    chamadas = sonda(monkeypatch, {**MIC, "mudo": True})
    itens = asyncio.run(ad.ver_som(False))
    assert chamadas == ["estado"] and itens[0]["status"] == ad.ATENCAO and itens[1]["status"] == ad.OK


def test_acha_o_microfone_escolhido():
    ap = [{"name": "Caixa", "max_input_channels": 0}, {"name": "Microfone (USB PnP Audio Devic", "max_input_channels": 1, "hostapi": 0},
          {"name": "Microfone (USB PnP Audio Device)", "max_input_channels": 1, "hostapi": 2}]
    assert audio_sonda.achar_microfone("Microfone (USB PnP Audio Device)", ap) == 1 and audio_sonda.achar_microfone("", ap) is None


# ------------------------------------------------------------------ um aviso por falha
def rodada():
    async def go():
        r = await skill_saude.rodada_pecas()
        await asyncio.sleep(0.02)
        return r
    return asyncio.run(go())


def alertas(saida):
    return [m for m in saida["tela"] if m.get("type") == "alert"]


def test_falha_repetida_avisa_uma_vez(monkeypatch, saida):
    pecas(monkeypatch, bom(), ruim())
    rodada()
    assert alertas(saida) == []  # uma piscada não vira aviso
    for _ in range(6):
        rodada()
    assert len(alertas(saida)) == 1 and len(saida["voz"]) == 1 and len(saida["celular"]) == 1
    assert atencao.ultimo()["cat"] == "falha"
    pecas(monkeypatch, bom(), bom("ia", "Inteligência artificial"))
    rodada()
    assert ad.falhas()[0][0]["fim"]
    pecas(monkeypatch, bom(), ruim())
    for _ in range(3):
        rodada()
    assert len(alertas(saida)) == 1 and len(ad.falhas()[0]) == 2  # caiu de novo no mesmo dia: registra, não repete


def test_varias_falhas_num_aviso_so(monkeypatch, saida):
    pecas(monkeypatch, bom(), ruim(), ruim("microfone", "Microfone"), ruim("agenda", "Agenda"))
    rodada()
    rodada()
    assert len(alertas(saida)) == 1 and "3 coisas pedem atenção" in alertas(saida)[0]["text"]


def test_mudo_e_leve_e_disco_quem_avisa_e_o_guardiao(monkeypatch, saida):
    pecas(monkeypatch, ruim("microfone", "Microfone", ad.ATENCAO, "está no mudo no Windows"), ruim("disco", "Disco", ad.ATENCAO))
    rodada()
    rodada()
    assert saida["voz"] == [] and saida["celular"] == [] and len(alertas(saida)) == 1 and "Disco" not in alertas(saida)[0]["text"]
    assert {f["id"] for f in ad.falhas()[0]} == {"microfone", "disco"}


def test_no_foco_a_falha_espera_o_resumo(monkeypatch, saida):
    atencao.silenciar(3600)
    pecas(monkeypatch, ruim())
    rodada()
    rodada()
    assert alertas(saida) == [] and len(atencao.retidos()) == 1


def test_nao_consegui_verificar_nao_fecha_a_falha():
    ad.registrar([ruim()], AGORA)
    ad.registrar([ruim(status=ad.NAO_SEI)], AGORA + timedelta(minutes=10))
    assert not ad.falhas(agora=AGORA)[0][0].get("fim")


def test_sem_uso_recente_nao_fecha_a_falha_da_ia(monkeypatch):
    monkeypatch.setattr(llm_orchestrator, "provider_keys", lambda: {"groq": True})
    monkeypatch.setattr(ad, "VERIFICACOES", (("ia", "Inteligência artificial", ad.ver_ia),))
    servicos.anotar("ia", RuntimeError("429 quota"))
    rodada()
    servicos.ESTADO["ia"]["erro"] -= ad.USO_RECENTE_S + 60  # 11 min sem ninguém usar
    rodada()
    f = ad.falhas()[0]
    assert len(f) == 1 and not f[0].get("fim") and ad.ULTIMA["itens"][0]["status"] == ad.NAO_SEI
    servicos.anotar("ia")  # agora respondeu de verdade
    rodada()
    assert ad.falhas()[0][0]["fim"]


@pytest.mark.parametrize("ver", [ad.ver_ia, ad.ver_voz, ad.ver_historico, ad.ver_nuvem])
def test_sem_uso_nunca_e_ok_nem_polui_a_fala(monkeypatch, ver):
    from modules import cloud_sync

    monkeypatch.setattr(llm_orchestrator, "provider_keys", lambda: {"groq": True})
    monkeypatch.setattr(cloud_sync, "enabled", lambda: True)
    monkeypatch.setattr(cloud_sync, "STATE", {})
    x = asyncio.run(ver(False))
    assert x["status"] == ad.NAO_SEI and ad.fala_geral([x], "Tudo em ordem, senhor.", "ok") == "Tudo em ordem, senhor."


def test_quebrada_por_mais_de_24h_avisa_de_novo():
    assert ad.registrar([ruim()], AGORA) == []
    avisos = []
    for m in range(10, 60 * 50, 10):  # 50 h, uma rodada a cada 10 min
        t = AGORA + timedelta(minutes=m)
        if ad.registrar([ruim()], t):
            avisos.append(m)
            ad.marcar_avisado({"ia"}, t)
    assert avisos == [10, 10 + 24 * 60, 10 + 48 * 60]


def test_skill_desligada_nao_gasta_o_aviso(monkeypatch, saida):
    from core.skills import registry

    pecas(monkeypatch, ruim())
    registry.set_enabled("saude_do_jarvis", False)
    for _ in range(3):
        rodada()
    assert alertas(saida) == [] and ad.falhas()[0][0]["avisado"] == ""
    registry.set_enabled("saude_do_jarvis", True)
    rodada()
    rodada()
    assert len(alertas(saida)) == 1 and ad.falhas()[0][0]["avisado"]


def test_entrega_que_falhou_tenta_de_novo(monkeypatch, saida):
    pecas(monkeypatch, ruim())
    certo, respostas = watchers.deliver_alert, [RuntimeError("caiu"), "repetido"]

    async def falha(*a, **k):
        r = respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    rodada()
    monkeypatch.setattr(watchers, "deliver_alert", falha)
    with pytest.raises(RuntimeError):
        rodada()
    rodada()
    assert ad.falhas()[0][0]["avisado"] == ""
    monkeypatch.setattr(watchers, "deliver_alert", certo)
    rodada()
    rodada()
    assert len(alertas(saida)) == 1


def test_voz_que_falhou_e_testada_de_novo_quando_o_senhor_pergunta(monkeypatch):
    from modules import tts

    testes = []

    async def sintetiza(*_a):
        testes.append(1)
        servicos.anotar("voz")

    monkeypatch.setattr(tts, "_synthesize_remote", sintetiza)
    servicos.anotar("voz", RuntimeError("timed out"))
    assert asyncio.run(ad.ver_voz(False))["status"] == ad.ATENCAO and testes == []
    servicos.ESTADO["voz"]["erro"] -= 1
    assert asyncio.run(ad.ver_voz(True))["status"] == ad.OK and testes == [1]
    asyncio.run(ad.ver_voz(True))
    assert testes == [1]  # acabou de funcionar


# ------------------------------------------------------------------ por que demorou, o que quebrou, último erro
def test_por_que_demorou_aponta_a_etapa(monkeypatch):
    turn_timing._recent.append({"ts": time.time(), "caminho": "ia", "skill": 0.1, "ia": 8.1, "voz": 9.0})  # noqa: SLF001
    assert pedir("por que você demorou para responder?").speech.startswith("A última resposta levou 9,0 s, senhor: 8,0 s foram para a IA responder.")


def test_por_que_demorou_sem_culpado_claro_diz_que_nao_sabe():
    fala = ad.fala_ultima_resposta({"skill": 3.0, "ia": 6.0, "voz": 9.0})
    assert "não sei apontar um culpado" in fala and "3,0 s" in fala
    assert "dentro do normal" in ad.fala_ultima_resposta({"skill": 0.1, "voz": 1.0})


def test_o_que_quebrou_na_semana(monkeypatch):
    assert "Não registrei nada quebrado" in pedir("o que quebrou essa semana?").speech
    agora = datetime.now()
    ad.registrar([ruim()], agora - timedelta(minutes=30))
    ad.registrar([bom("ia", "Inteligência artificial")], agora - timedelta(minutes=10))
    r = pedir("o que quebrou essa semana?")
    assert "Inteligência artificial (1 vez)" in r.speech and "voltou em 20 min" in r.speech and "Só guardo esse registro desde" in r.speech


def test_ultimo_erro_com_e_sem_causa(monkeypatch):
    pecas(monkeypatch, bom())
    assert "nenhum erro" in pedir("qual foi o último erro?").speech
    event_log.add("error", "A leitura parou.", f"Comando: conversa privada\nconnection refused token={SEGREDO}")
    fala = pedir("qual foi o último erro?").speech
    assert "O motivo: não consegui conectar. Confira a internet" in fala and SEGREDO not in fala and "privada" not in fala
    event_log.add("error", f"Falhou key={SEGREDO}", "zzz")
    fala = pedir("explica esse erro").speech
    assert "Falhou" not in fala and "Não sei a causa. A única peça que verifiquei agora está em ordem" in fala and SEGREDO not in fala


@pytest.mark.parametrize("detalhe", ["zzz", "PermissionError"])
def test_titulo_do_erro_nunca_e_falado(monkeypatch, detalhe):
    pecas(monkeypatch, bom())
    event_log.add("error", r"Não li C:\Users\fulano\Exame de sangue.pdf: consulta com a doutora", detalhe)
    r = pedir("qual foi o último erro?")
    tudo = (r.speech + str(r.cards) + str(r.data)).lower()
    assert not any(x in tudo for x in ("c:", "fulano", "exame", ".pdf", "doutora", "não li"))


# ------------------------------------------------------------------ painel, bloqueio e frases alheias
def test_rota_sem_dado_sensivel(monkeypatch):
    pecas(monkeypatch, ruim())
    servicos.anotar("ia", RuntimeError(f"401 {SEGREDO}"))
    ad.registrar([ruim()])
    d = asyncio.run(rota.jarvis_self_check(True))
    assert d["itens"][0]["status"] == "fora" and d["falhas"][0]["duracao"] == "ainda não voltou" and SEGREDO not in str(d)


def test_bloqueada_nao_testa_o_microfone(monkeypatch, credentials):
    chamadas = sonda(monkeypatch, MIC, {"pico": 0.5, "medio": 0.1})
    access.reset_for_tests(access.LOCKED)
    pedir("testa o microfone")
    assert chamadas == []


@pytest.mark.parametrize("frase", ["mostra só o que deu erro essa semana", "o que você fez por mim hoje?", "desliga o microfone",
                                   "o que quebrou no jogo do palmeiras?", "testa a voz"])
def test_frases_que_nao_sao_daqui(frase):
    from core.skills import registry

    minhas = {"testar_microfone", "microfone_tirar_do_mudo", "o_que_quebrou", "ultimo_erro"}
    achou = registry.match(router._norm(frase), frase)  # noqa: SLF001
    assert (achou[0].name if achou else "") not in minhas and minhas <= {s.name for s in registry.all_skills()}


def test_preferencia_do_microfone_vai_para_a_sonda(monkeypatch):
    monkeypatch.setattr(prefs, "get_all", lambda: {"voice_input_device": "Mic B"})
    vistos = []
    monkeypatch.setattr(audio_sonda, "rodar", lambda a, m="", p=12: vistos.append(m) or {"microfone": None, "saida": None})
    asyncio.run(ad.ver_som(False))
    assert vistos == ["Mic B"] and watchers is not None
