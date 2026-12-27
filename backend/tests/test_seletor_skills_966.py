"""V9.6.6: a IA recebe só as Skills que têm a ver com o pedido (core/skills/selector.py)."""
import asyncio
from types import SimpleNamespace

import pytest

from core.skills import SkillResult, registry, selector
from core.skills.base import build_skill
from modules.quick_replies import _norm
from services import llm_orchestrator as llm

FIXAS = {"ver_habilidades", "criar_vigia", "pausar_timer", "continuar_timer"}


def _nomes(frase, skills=None):
    return [s.name for s in selector.escolher(frase, registry.llm_skills() if skills is None else skills)]


def _falsa(nome, **opcoes):
    async def f(ctx):
        return SkillResult(speech="ok")

    return build_skill(f, name=nome, **{"description": "Faz algo.", **opcoes})


# Frases ditas de outro jeito: nenhuma é cópia de um exemplo da skill
@pytest.mark.parametrize("frase, skill", [
    ("bota as janelas dividindo a tela", "organizar_janelas"),
    ("cadê a minha chave do carro?", "onde_esta_objeto"),
    ("tem algum programa deixando o PC lento?", "programas_pesados"),
    ("joga uma moeda pra mim", "sortear"),
    ("me avise assim que o download acabar", "criar_vigia"),
    ("dá um pause no timer do macarrão", "pausar_timer"),
    ("escreve um zap pra Ana falando que atraso", "enviar_whatsapp"),
    ("deixa o Jarvis mais leve pra economizar bateria", "modo_leve"),
    ("pula essa música", "musica_do_pc"),
    ("tomei meu remédio agora há pouco", "remedio_tomei"),
    ("feche o navegador e os outros programas", "fechar_programa"),
    ("quais as próximas reuniões de hoje?", "proxima_reuniao"),
    ("quanto dá 12 milhas em quilômetros?", "converter_unidades"),
    ("quero saber das minhas assinaturas", "assinaturas_consultar"),
    ("o que tem vencendo na minha despensa?", "despensa_consultar"),
])
def test_frase_chega_na_skill_certa(real_skills, frase, skill):
    escolhidas = _nomes(frase)
    assert skill in escolhidas
    assert len(escolhidas) <= selector.LIMITE


def test_todo_exemplo_do_catalogo_acha_a_propria_skill(real_skills):
    """O que não achar tem de ser resolvido pelo caminho rápido, que nem chega à IA."""
    skills = registry.llm_skills()
    perdidos = []
    for sk in skills:
        for ex in sk.examples:
            if sk.name in _nomes(ex, skills):
                continue
            hit = registry.match(_norm(ex), ex)
            if hit is None or hit[0].name != sk.name:
                perdidos.append((sk.name, ex))
    assert perdidos == []


def test_nunca_passa_do_limite_da_openai(real_skills):
    skills = registry.llm_skills()
    assert len(skills) > selector.TETO  # é por isto que o seletor existe
    # todas as palavras do catálogo, em ordem alfabética (assim quase nenhum nome aparece inteiro)
    tudo = " ".join(sorted({p for s in skills for ex in s.examples for p in _norm(ex).split()}))
    assert len(_nomes(tudo, skills)) == selector.LIMITE
    # todas pedidas pelo nome na mesma frase: passa do LIMITE, mas nunca do que a OpenAI aceita
    por_nome = _nomes(" ".join(s.name for s in skills), skills)
    assert len(por_nome) == len(set(por_nome)) == selector.TETO


def test_pedida_pelo_nome_ou_pelo_titulo_sempre_entra(real_skills):
    skills = registry.llm_skills()
    for sk in skills:
        for jeito in (sk.name, sk.name.replace("_", " "), sk.title):
            assert sk.name in _nomes(f"Jarvis, usa {jeito} agora", skills), jeito


def test_pedida_pelo_nome_entra_mesmo_com_muitas_de_nota_maior():
    iguais = [_falsa(f"relogio_{i}", examples=["relógio azul grande"]) for i in range(40)]
    alvo = _falsa("zz")  # sem nada em comum com o resto da frase
    escolhidas = _nomes("relógio azul grande zz", [*iguais, alvo])
    assert "zz" in escolhidas and len(escolhidas) == selector.LIMITE


def test_grupo_fixo_vai_sempre_e_sozinho_quando_nada_combina(real_skills):
    assert {s.name for s in registry.llm_skills() if s.sempre} == FIXAS
    for frase in ("quem foi Napoleão?", "qual a capital da França?", "oi", "", "?!"):
        assert set(_nomes(frase)) == FIXAS, frase
    assert FIXAS <= set(_nomes("organiza as janelas lado a lado na tela"))


def test_skill_desligada_nao_volta_pelo_nome(real_skills):
    registry.set_enabled("sortear", False)
    try:
        assert "sortear" not in _nomes("usa sortear")
    finally:
        registry.set_enabled("sortear", True)


def test_a_raiz_junta_as_formas_da_palavra():
    for formas in (("organiza", "organizar", "organizando"), ("janela", "janelas"), ("liga", "ligue", "ligar"),
                   ("toca", "toque"), ("reunião", "reuniões")):
        assert len({selector._raiz(_norm(f)) for f in formas}) == 1, formas  # noqa: SLF001


def test_sessao_da_ia_so_leva_as_escolhidas(real_skills):
    async def sessao(frase):
        return llm._tool_session(frase, routine=False, deep=False, frame=False)

    ts = asyncio.run(sessao("organiza as janelas"))
    assert "organizar_janelas" in {s.name for s in ts.skills} and len(ts.skills) <= selector.LIMITE
    assert {s.name for s in asyncio.run(sessao("quem foi Napoleão?")).skills} == FIXAS


def test_openai_e_groq_respondem_em_uma_chamada_so(real_skills, monkeypatch):
    """O defeito de antes: com 190 funções a chamada era recusada e repetida sem nenhuma skill."""
    chamadas = []

    def create(**kw):
        chamadas.append(kw)
        if len(kw.get("tools") or []) > 128:
            raise RuntimeError("Invalid 'tools': array too long. Expected an array with maximum length 128")
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Pronto.", tool_calls=None))])

    cliente = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

    async def turno():
        ts = llm._tool_session("organiza as janelas", routine=False, deep=False, frame=False)
        return llm._openai_style(cliente, "modelo", [{"role": "user", "content": "organiza as janelas"}], ts)

    assert asyncio.run(turno()) == "Pronto."
    assert len(chamadas) == 1
    assert "organizar_janelas" in {t["function"]["name"] for t in chamadas[0]["tools"]}
