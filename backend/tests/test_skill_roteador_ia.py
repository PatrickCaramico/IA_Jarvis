"""V9.6.3: roteador de IA (modules/rota_ia.py, skills/roteador_ia.py): classificação, rota forçada, privacidade, teto e reserva."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS

import pytest

from config import settings
from core import session, turn_timing, watchers
from core.skills import registry
from modules import acoes, perfil_vivo, prefs, rota_ia
from modules.quick_replies import _norm
from services import llm_orchestrator as llm
from skills import roteador_ia


@pytest.fixture
def ias(monkeypatch):
    """Gemini e Claude falsos. `ias.fora` = quem está fora do ar; `ias.usos` = [(quem, prompt, histórico)]."""
    e = NS(usos=[], fora=set())

    def falsa(nome):
        def chama(prompt, frame, history, deep=False):
            e.usos.append((nome, prompt, history))
            if nome in e.fora:
                raise RuntimeError("503 service unavailable")
            return f"Resposta do {nome}."
        return chama

    monkeypatch.setattr(llm, "_call_gemini", falsa("gemini"))
    monkeypatch.setattr(llm, "_call_anthropic", falsa("anthropic"))
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "g")
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "a")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "")
    monkeypatch.setattr(settings, "GROQ_API_KEY", "", raising=False)
    monkeypatch.setattr(prefs, "get_llm_config", lambda: ("gemini", "direto"))
    monkeypatch.setattr(llm, "_tool_session", lambda *a, **k: None)
    turn_timing.reset_for_tests()
    return e


def responder(frase, historico=None, **kw):
    async def turno():
        rota_ia.comecar_turno()
        texto, pronta = rota_ia.pedido_forcado(frase)
        return pronta or await llm.generate_jarvis_response(texto, history=historico or [], **kw)
    return asyncio.run(turno())


def quem(e):
    return [u[0] for u in e.usos]


# ------------------------------------------------------------------ classificação
@pytest.mark.parametrize("frase", ["o que é diabetes?", "me conta uma piada", "qual a capital da França?", "quem é o pai da aviação?",
                                   "planeja uma viagem de 5 dias para Gramado", "quanto custa um PS5?", "me conta sobre meu filme favorito"])
def test_pedido_comum_vai_na_rapida(ias, frase):
    responder(frase)
    assert quem(ias) == ["gemini"] and rota_ia.ULTIMA["rota"] == "rapida"


@pytest.mark.parametrize("frase", ["estou com dor de cabeça há dois dias", "como eu negocio minhas dívidas?", "o que dou para minha mãe no Natal?",
                                   "meu exame de sangue deu alterado", "Oi. Gastei demais no cartão, e agora?", "meu CPF está certo?"])
def test_pedido_privado_so_vai_para_o_claude(ias, frase):
    responder(frase)
    assert quem(ias) == ["anthropic"] and rota_ia.ULTIMA["rota"] == "privada"


def test_memoria_privada_e_nome_da_casa_sao_privados(ias, monkeypatch):
    monkeypatch.setattr(perfil_vivo, "facts", lambda *a, **k: [{"id": "1", "texto": "Projeto Atlas em segredo", "privada": True}])
    monkeypatch.setattr(rota_ia, "_nomes_da_casa", lambda: ["lara"])
    assert rota_ia.privado("como vai o projeto Atlas?") and rota_ia.privado("sugere um presente para a Lara")
    assert not rota_ia.privado("sugere um presente")


def test_continuacao_curta_de_assunto_privado_continua_privada(ias):
    hist = [{"role": "user", "content": "estou com dor nas costas"}, {"role": "assistant", "content": "Descanse, senhor."}]
    responder("e amanhã?", hist)
    assert quem(ias) == ["anthropic"] and ias.usos[0][2] == hist


# ------------------------------------------------------------------ privacidade
def test_claude_fora_nao_manda_o_privado_para_outra(ias):
    ias.fora = {"anthropic"}
    with pytest.raises(rota_ia.PrivadoSemResposta) as erro:
        responder("como eu negocio minhas dívidas?")
    fala = llm.friendly_error(erro.value)
    assert quem(ias) == ["anthropic"] and "Não enviei para outra IA" in fala and "continuam funcionando" in fala
    assert not llm.is_quota_error(erro.value) and "dívida" not in str(erro.value)


def test_sem_claude_o_privado_tambem_nao_sai(ias, monkeypatch):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "")
    with pytest.raises(rota_ia.PrivadoSemResposta):
        responder("meu remédio acabou, o que faço?")
    assert ias.usos == []


def test_emergencia_sem_ia_diz_o_192(ias):
    ias.fora = {"anthropic"}
    with pytest.raises(rota_ia.PrivadoSemResposta) as erro:
        responder("estou com dor no peito")
    assert "192" in erro.value.fala


def test_conversa_e_perfil_pessoais_nao_acompanham_o_pedido_comum(ias, monkeypatch):
    monkeypatch.setattr(perfil_vivo, "facts", lambda *a, **k: [
        {"id": "1", "texto": "Toma remédio para pressão", "categoria": "outros"}, {"id": "2", "texto": "Gosta de café sem açúcar", "categoria": "gostos"}])
    monkeypatch.setattr(perfil_vivo, "vencida", lambda f: False)
    monkeypatch.setattr(llm, "get_about", lambda: "Mora em Osasco\nMeu salário é 5 mil")
    monkeypatch.setattr(llm.memory, "prompt_context", lambda: "Conversas recentes:\n- Usuário: minha mãe está doente | JARVIS: Sinto muito.")
    hist = [{"role": "user", "content": "quais contas vencem?"}, {"role": "assistant", "content": "A luz, R$ 200."},
            {"role": "user", "content": "conta uma piada"}, {"role": "assistant", "content": "Era uma vez."}]
    responder("qual a capital da França?", hist)
    _, prompt, h = ias.usos[0]
    assert h == hist[2:] and "café" in prompt and "Osasco" in prompt
    assert not any(x in prompt for x in ("remédio", "salário", "doente"))
    responder("qual remédio eu tomo?", hist)
    _, prompt, h = ias.usos[1]
    assert ias.usos[1][0] == "anthropic" and h == hist and "remédio para pressão" in prompt


def test_pergunta_feita_por_uma_skill_segue_o_proprio_texto(ias):
    llm.ask_text("Resuma: o jogo foi 2 a 1.")
    llm.ask_text("Resuma: meu exame de sangue e a minha fatura do cartão.")
    assert quem(ias) == ["gemini", "anthropic"]


def test_resultado_pessoal_nao_volta_para_a_ia_rapida():
    r = NS(ok=True, speech="", data={"contas": "luz R$ 200"}, pending=False)
    assert "não mandei para a IA" in llm._spoken([r]) and llm._spoken([r], claude=True) is None
    assert llm._spoken([NS(ok=True, speech="", data={"janelas": 2}, pending=False)]) is None


# ------------------------------------------------------------------ rota forçada
@pytest.mark.parametrize("frase,rota,resto", [
    ("Jarvis, usa o modo caprichado nisso: planeja uma viagem", "caprichada", "planeja uma viagem"),
    ("capricha: escreve um convite", "caprichada", "escreve um convite"),
    ("escreve um convite no modo caprichado", "caprichada", "escreve um convite"),
    ("responde rápido: qual a capital do Peru", "rapida", "qual a capital do Peru"),
    ("qual a capital do Peru, responde rápido", "rapida", "qual a capital do Peru")])
def test_comando_junto_do_pedido(frase, rota, resto):
    assert rota_ia._ler(frase) == (rota, resto)


@pytest.mark.parametrize("frase", ["qual o recorde do modo carreira", "abre o spotify", "o carro anda rápido", "responde curto"])
def test_frases_que_nao_sao_comando(frase):
    assert rota_ia._ler(frase) is None


def test_caprichado_nisso_refaz_o_ultimo_pedido(ias):
    responder("planeja uma viagem para Gramado")
    assert responder("usa o modo caprichado nisso") == "Resposta do anthropic."
    assert quem(ias) == ["gemini", "anthropic"] and "viagem para Gramado" in ias.usos[1][1]
    assert "rota caprichada" in acoes._PATH.read_text(encoding="utf-8")


def test_nao_refaz_pedido_que_ja_agiu(ias):
    rota_ia.guardar_pedido("cria um lembrete")
    rota_ia._pedido["agiu"] = True
    assert "não vou repetir" in responder("usa o modo caprichado nisso") and ias.usos == []


def test_comando_sozinho_vale_para_o_proximo_e_so_ele(ias):
    assert "próximo pedido" in responder("usa o modo caprichado")
    responder("escreve um convite de festa")
    responder("escreve outro convite")
    assert quem(ias) == ["anthropic", "gemini"]


def test_responde_rapido_nao_tira_a_privacidade(ias):
    responder("responde rápido: quanto devo guardar do meu salário?")
    assert quem(ias) == ["anthropic"]


def test_acao_critica_pede_o_sim_em_qualquer_rota(real_skills, ias):
    from core import confirm
    from core.skills import executor
    from core.skills.base import SkillContext

    critica = next(s for s in registry.all_skills() if s.permission.value == "critical" and not (s.params or {}).get("required"))

    async def pedir(rota):
        rota_ia.usar(rota_ia.Decisao(rota))
        return await executor.execute(critica.name, {}, SkillContext(message="x", origin="llm"))
    for rota in ("rapida", "caprichada", "privada"):
        r = asyncio.run(pedir(rota))
        assert r.pending and confirm.pending()
        session.pending_action = None


# ------------------------------------------------------------------ reserva
def test_caprichado_fora_do_ar_cai_para_a_rapida_e_diz(ias):
    ias.fora = {"anthropic"}
    r = responder("capricha: escreve um convite")
    assert quem(ias) == ["anthropic", "gemini"] and "caprichado não respondeu" in r


def test_rapida_fora_do_ar_nao_gasta_sem_pedir_e_diz_o_que_funciona(ias):
    ias.fora = {"gemini"}
    with pytest.raises(RuntimeError) as erro:
        responder("escreve um convite")
    fala = llm.friendly_error(erro.value)
    assert quem(ias) == ["gemini"] and "continuam funcionando" in fala and "modo caprichado nisso" in fala
    responder("usa o modo caprichado nisso")
    assert quem(ias) == ["gemini", "anthropic"]


def test_automatico_nao_usa_o_claude_pago(ias):
    assert llm._auto_order(False, False) == ["gemini"]


# ------------------------------------------------------------------ gasto e teto
def gastar(reais):
    rota_ia.anotar_uso("claude-sonnet-5-5", NS(input_tokens=0, output_tokens=int(reais / rota_ia.CAMBIO_RESERVA / 10 * 1_000_000)))


def test_preco_por_modelo():
    assert rota_ia.preco("claude-sonnet-5-5") == (2, 10) and rota_ia.preco("claude-opus-5-6") == (4, 20)
    assert rota_ia.preco("claude-opus-4-8") == (5, 25) and rota_ia.preco("modelo-novo") == rota_ia.PRECO_DESCONHECIDO


def test_gasto_e_dito_como_estimativa():
    assert "não registrei gasto" in rota_ia.fala_gasto()
    gastar(3)
    assert "estimativa, R$ 3" in rota_ia.fala_gasto() and "teto é R$ 20" in rota_ia.fala_gasto()


def test_o_uso_que_o_claude_informa_entra_na_conta(monkeypatch):
    chamadas = []
    resposta = NS(content=[NS(type="text", text="Oi.")], usage=NS(input_tokens=1000, output_tokens=100))
    cliente = NS(messages=NS(create=lambda **kw: (chamadas.append(kw), resposta)[1]))
    assert llm._anthropic_style(cliente, "claude-sonnet-5-5", [], None) == "Oi."
    assert rota_ia.gasto()["pedidos"] == 1 and rota_ia._load()["meses"].popitem()[1]["usd"] == 0.003
    kw = chamadas[0]  # o raciocínio conta no limite: precisa de folga; e o modelo 5 recusa temperatura
    assert kw["max_tokens"] > 4000 and kw["output_config"] == {"effort": "low"} and "temperature" not in kw


def test_avisa_perto_e_no_teto_uma_vez_cada(real_skills, monkeypatch):
    saiu = []

    async def entrega(tipo, texto, **kw):
        saiu.append((tipo, texto))
        return "falado"
    monkeypatch.setattr(watchers, "deliver_alert", entrega)
    for reais, total in ((10, 0), (7, 1), (0.1, 1), (5, 2), (1, 2)):
        gastar(reais)
        asyncio.run(roteador_ia.conferir_gasto())
        assert len(saiu) == total
    assert "80" not in saiu[0][1] and "R$ 17 dos R$ 20" in saiu[0][1] and "chegou ao teto" in saiu[1][1]


def test_no_teto_o_caprichado_vai_na_rapida_e_o_privado_continua(ias):
    gastar(25)
    r = responder("capricha: escreve um convite")
    assert quem(ias) == ["gemini"] and "teto de gasto" in r
    responder("estou com dor no peito")
    assert quem(ias) == ["gemini", "anthropic"]


def test_teto_novo_libera_de_novo(ias):
    gastar(25)
    rota_ia.definir_teto(50)
    assert not rota_ia.no_teto()
    responder("capricha: escreve um convite")
    assert quem(ias) == ["anthropic"]


# ------------------------------------------------------------------ voz
@pytest.mark.parametrize("frase,nome", [("Jarvis, qual IA você usou?", "ia_qual_usou"), ("quanto gastei de IA esse mês?", "ia_quanto_gastei"),
                                        ("muda o teto de IA para 30 reais", "ia_teto"), ("por que demorou?", "saude_do_jarvis")])
def test_frases(real_skills, frase, nome):
    hit = registry.match(_norm(frase), frase)
    assert hit and hit[0].name == nome


@pytest.mark.parametrize("frase", ["quanto gastei de luz", "quanto gastei esse mês", "qual o limite do cartão"])
def test_frases_de_outros(real_skills, frase):
    hit = registry.match(_norm(frase), frase)
    assert not hit or not hit[0].name.startswith("ia_")


def test_qual_ia_diz_rota_e_motivo(ias):
    responder("capricha: escreve um convite")
    assert rota_ia.fala_qual() == "O Claude, senhor, pela rota caprichada: o senhor pediu o modo caprichado."
    turn_timing._recent.append({"ts": rota_ia.time.time() + 5, "caminho": "skill"})
    assert "resolvi aqui no PC" in rota_ia.fala_qual()


def test_historico_guarda_a_rota_sem_o_pedido(ias):
    responder("como eu negocio minhas dívidas?")
    bruto = acoes._PATH.read_text(encoding="utf-8")
    assert "rota privada" in bruto and "dívidas" not in bruto
    responder("conta uma piada")
    assert "Gemini" not in acoes._PATH.read_text(encoding="utf-8")


# ------------------------------------------------------------------ chave do Claude
def recusar(*a, **k):
    raise type("AuthenticationError", (Exception,), {"status_code": 401})("invalid x-api-key")


def test_chave_recusada_e_dita_com_o_proximo_passo(ias, monkeypatch):
    monkeypatch.setattr(llm, "_call_anthropic", recusar)
    with pytest.raises(rota_ia.PrivadoSemResposta) as erro:
        responder("como eu negocio minhas dívidas?")
    assert "recusou a chave" in erro.value.fala and "Configurações, Cérebro" in erro.value.fala and ias.usos == []
    assert rota_ia.fala_qual().startswith("Nenhuma, senhor.")
    assert "recusou a chave" in responder("capricha: escreve um convite") and quem(ias) == ["gemini"]
    assert rota_ia.fala_qual().startswith("O Gemini, senhor. O Claude recusou") and "rota caprichada" not in rota_ia.fala_qual()
    from modules import autodiagnostico, brain_keys
    assert "Claude recusou" in str(asyncio.run(autodiagnostico.ver_ia(False)))
    assert brain_keys.status()["pagas"][0]["recusada"] is True


def test_chave_ruim_do_claude_nao_e_guardada(monkeypatch):
    from fastapi.testclient import TestClient

    import main
    from modules import access, brain_keys, primeiro_uso
    access.reset_for_tests(access.UNLOCKED)
    guardou = []
    monkeypatch.setattr(brain_keys, "save_key", lambda *a: guardou.append(a) or {"ok": True})
    monkeypatch.setattr(primeiro_uso, "testar_chave", lambda *a, **k: {"ok": False, "testada": True, "motivo": "A Anthropic recusou essa chave."})
    c, corpo = TestClient(main.app), {"provedor": "anthropic", "chave": "sk-ant-" + "a" * 40}
    r = c.post("/api/brain/key", json=corpo)
    assert r.status_code == 400 and "recusou" in r.json()["detail"] and guardou == []
    monkeypatch.setattr(primeiro_uso, "testar_chave", lambda *a, **k: {"ok": True, "testada": True, "motivo": ""})
    assert c.post("/api/brain/key", json=corpo).status_code == 200 and len(guardou) == 1


def test_instrucao_de_cuidado_nao_torna_a_tela_privada(ias):
    llm.ask_with_image("Descreva a tela. Não repita dados sensíveis que estejam visíveis (senhas, números de cartão, códigos).", "aGk=")
    assert quem(ias) == ["gemini"]
