"""V9.6.2: perfil vivo ("O que eu sei de você"): aprender, o que NÃO aprender, editar, apagar, bloquear e privacidade."""
import asyncio
from datetime import date

import pytest

from core.skills import executor, registry, router
from core.skills.base import SkillContext
from modules import access, memory, memory_learn, perfil_vivo
from modules.quick_replies import _norm
from skills import perfil as sk


def say(phrase):
    return asyncio.run(router.try_fast_path(phrase))


def match(phrase):
    return registry.match(_norm(phrase), phrase)


@pytest.fixture
def fake_llm(monkeypatch):
    calls = []

    def answer(text):
        def _ask(prompt):
            calls.append(prompt)
            return text
        monkeypatch.setattr(memory_learn, "_ask_llm", _ask)
        return calls
    return answer


# ------------------------------------------------------------------ frases
@pytest.mark.parametrize("phrase,skill_name,args", [
    ("o que você sabe de mim?", "o_que_sabe_de_mim", {}),
    ("Jarvis, o que você sabe sobre mim", "o_que_sabe_de_mim", {}),
    ("anota que eu gosto de café sem açúcar", "anotar_sobre_mim", {"fato": "eu gosto de café sem açúcar"}),
    ("guarda que minha mãe se chama Ana", "anotar_sobre_mim", {"fato": "minha mãe se chama Ana"}),
    ("lembra que o aniversário da minha mãe é 12/03", "anotar_sobre_mim", {"fato": "o aniversário da minha mãe é 12/03"}),
    ("anota aí que eu treino terça e quinta às 19h", "anotar_sobre_mim", {"fato": "eu treino terça e quinta às 19h"}),
    ("esquece que eu gosto de café", "esquecer_sobre_mim", {"assunto": "eu gosto de café"}),
    ("não guarda mais isso", "nao_guardar_mais", {"assunto": ""}),
    ("não guarda mais nada sobre o meu trabalho", "nao_guardar_mais", {"assunto": "o meu trabalho"}),
])
def test_phrases(real_skills, phrase, skill_name, args):
    hit = match(phrase)
    assert hit and hit[0].name == skill_name, phrase
    assert hit[1] == args


@pytest.mark.parametrize("phrase", [
    "anota que eu preciso comprar pão",  # intenção (oferta de lembrete / ideias), não um fato
    "lembre que o wifi da praia é Praia2026",  # anotação geral: continua na memória de sempre
    "esqueça o dentista",  # "esqueça X" antigo (modules/memory.py)
    "pare de aprender sobre mim",  # desliga o aprendizado todo (memory_learn)
    "o que eu te falei sobre a viagem?",  # busca na memória
    "anota comprar pão",
    "eu gosto de café",  # conversa: quem aprende é a IA, em segundo plano
])
def test_phrases_not_captured(real_skills, phrase):
    hit = match(phrase)
    assert hit is None or hit[0].module != "skills.perfil", (phrase, hit and hit[0].name)


@pytest.mark.parametrize("raw,expected", [
    ("eu gosto de café sem açúcar", "Gosta de café sem açúcar"),
    ("minha mãe se chama Ana", "A mãe se chama Ana"),
    ("o aniversário da minha mãe é 12/03", "O aniversário da mãe é 12/03"),
    ("eu não gosto de cebola", "Não gosta de cebola"),
    ("eu treino terça e quinta às 19h", "Treina terça e quinta às 19h"),
    ("meu time é o Palmeiras", "O time é o Palmeiras"),
])
def test_third_person(raw, expected):
    assert sk.third_person(raw) == expected


# ------------------------------------------------------------------ anotar por voz
def test_save_by_voice_with_category_origin_and_confidence(real_skills):
    r = say("anota que eu gosto de café sem açúcar")
    assert r.speech == "Anotado em gostos, senhor: gosta de café sem açúcar."
    f = perfil_vivo.facts()[0]
    assert f["categoria"] == "gostos" and f["confianca"] == 1.0 and f["confirmado_em"] == date.today().isoformat()
    assert f["origem"]["frase"] == "anota que eu gosto de café sem açúcar" and f["origem"]["como"] == "dito"
    assert say("anota que eu gosto de café sem açúcar").speech.startswith("Eu já sabia, senhor")
    assert len(perfil_vivo.facts()) == 1


def test_birthday_is_understood(real_skills):
    r = say("lembra que o aniversário da minha mãe é 12/03")
    assert "Aviso uns dias antes do aniversário" in r.speech
    f = perfil_vivo.facts()[0]
    assert f["categoria"] == "pessoas" and f["aniversario"] == "03-12"


def test_never_saves_credentials_even_if_asked(real_skills):
    r = say("anota que minha senha do banco é 1234")
    assert not r.ok and "não guardo" in r.speech
    assert perfil_vivo.facts() == []


def test_sensitive_only_when_said_clearly(real_skills, fake_llm):
    # pela conversa (a IA deduzindo), assunto de saúde NÃO entra
    fake_llm('[{"fato": "Tem diabetes", "categoria": "outros", "confianca": 0.8}, '
             '{"fato": "Mora em Campinas", "categoria": "lugares", "confianca": 0.9}]')
    assert asyncio.run(memory_learn.learn_from("eu moro em Campinas e tomo remédio pra diabetes")) == ["Mora em Campinas"]
    assert [f["texto"] for f in perfil_vivo.facts()] == ["Mora em Campinas"]
    # dito com clareza pelo senhor, entra
    assert say("anota que eu tenho diabetes tipo 2").ok
    assert "Tem diabetes tipo 2" in perfil_vivo.texts()


# ------------------------------------------------------------------ aprender pela conversa (IA falsa)
def test_learns_from_conversation_with_category_and_origin(real_skills, fake_llm):
    fake_llm('```json\n[{"fato": "Treina às 18h de segunda a sexta", "categoria": "rotina", "confianca": 0.95},'
             ' "Gosta de rock dos anos 80"]\n```')
    got = asyncio.run(memory_learn.learn_from("eu treino às 18h de segunda a sexta e adoro rock dos anos 80"))
    assert got == ["Treina às 18h de segunda a sexta", "Gosta de rock dos anos 80"]
    by_text = {f["texto"]: f for f in perfil_vivo.facts()}
    treino = by_text["Treina às 18h de segunda a sexta"]
    assert treino["categoria"] == "rotina" and treino["confianca"] == 0.9  # a IA nunca passa de 0,9
    assert treino["origem"]["como"] == "conversa" and "treino às 18h" in treino["origem"]["frase"]
    assert treino["confirmado_em"] is None
    assert by_text["Gosta de rock dos anos 80"]["categoria"] == "gostos"


def test_does_not_learn_passing_things_or_from_other_topics(real_skills, fake_llm):
    calls = fake_llm('["Gosta de café"]')
    for text in ("que horas são", "qual a capital da França?", "minha senha do cartão é 1234"):
        assert asyncio.run(memory_learn.learn_from(text)) == []
    assert calls == [] and perfil_vivo.facts() == []


def test_blocked_subject_never_comes_back(real_skills, fake_llm):
    say("anota que eu trabalho na Acme como analista")
    assert say("não guarda mais isso").speech.startswith("Certo, senhor. Apaguei e não guardo mais")
    assert perfil_vivo.facts() == []
    fake_llm('["Trabalha na Acme como analista"]')
    assert asyncio.run(memory_learn.learn_from("eu trabalho na Acme como analista há anos")) == []
    r = say("anota que eu trabalho na Acme como analista")
    assert not r.ok and "pediu para eu não guardar" in r.speech


def test_forget_by_voice(real_skills):
    say("anota que eu gosto de café sem açúcar")
    say("anota que eu adoro pizza de calabresa")
    assert say("esquece que eu gosto de café").speech == "Pronto, senhor. Esqueci: gosta de café sem açúcar."
    assert perfil_vivo.texts() == ["Adora pizza de calabresa"]
    assert say("esquece que eu jogo xadrez").speech.startswith("Não achei isso")


def test_what_do_you_know(real_skills):
    assert say("o que você sabe de mim?").speech.startswith("Ainda não sei nada do senhor")
    say("anota que eu gosto de café sem açúcar")
    say("guarda que minha esposa se chama Ana")
    r = say("o que você sabe de mim?")
    assert r.speech.startswith("Sei 2 coisas do senhor, sobre gostos, pessoas")
    assert r.cards[0]["data"]["tag"] == "O QUE EU SEI DE VOCÊ"


# ------------------------------------------------------------------ editar, apagar e buscar (módulo e rotas)
def test_edit_confirm_delete_and_search():
    f, _ = perfil_vivo.add("Gosta de chá verde", how="conversa", confidence=0.6)
    assert f["confirmado_em"] is None
    edited = perfil_vivo.update(f["id"], text="Gosta de chá mate", category="gostos")
    assert edited["texto"] == "Gosta de chá mate" and edited["confianca"] == 1.0 and edited["confirmado_em"]
    perfil_vivo.add("A irmã se chama Bia", how="tela")
    assert [x["texto"] for x in perfil_vivo.facts(query="mate")] == ["Gosta de chá mate"]
    assert [g["id"] for g in perfil_vivo.grouped()] == ["gostos", "pessoas"]  # na ordem das categorias
    with pytest.raises(ValueError):
        perfil_vivo.update(f["id"], text="a senha é 123")
    assert perfil_vivo.delete(f["id"])["texto"] == "Gosta de chá mate"
    assert perfil_vivo.texts() == ["A irmã se chama Bia"]


def test_old_auto_memory_moves_to_the_profile_once():
    # V9.6.3: uma memória só. As anotações ditas também vêm (antes ficavam em memoria.json), com a fonte que se sabe.
    memory._save({**memory._fresh(), "facts": [  # noqa: SLF001
        {"text": "Torce para o Palmeiras", "created_at": "2026-05-01T10:00:00", "source": "auto"},
        {"text": "O wifi da praia é Praia2026", "created_at": "2026-05-02T10:00:00"}], "preferences": {"cidade": "Campinas"}})
    todos = ["Torce para o Palmeiras", "O wifi da praia é Praia2026", "Cidade: Campinas"]
    assert perfil_vivo.texts() == todos
    assert [f["origem"]["como"] for f in perfil_vivo.facts()] == ["memoria", "antiga", "desconhecida"]
    assert memory._load()["facts"] == [] and memory._load()["preferences"] == {}  # noqa: SLF001
    assert perfil_vivo.texts() == todos  # não duplica


def test_prompt_context_is_short_relevant_and_only_unlocked(credentials):
    access.reset_for_tests(access.UNLOCKED)
    try:
        perfil_vivo.add("Prefere respostas curtas do JARVIS", category="jarvis", how="tela")
        for i in range(40):
            perfil_vivo.add(f"Gosta da banda número {i} de rock progressivo", how="tela")
        perfil_vivo.add("A mãe se chama Ana", how="tela")
        ctx = perfil_vivo.prompt_context("o que eu dou de presente pra minha mãe Ana?")
        assert len(ctx) <= perfil_vivo.PROMPT_CHARS
        assert "Prefere respostas curtas" in ctx and "A mãe se chama Ana" in ctx
        assert "sem inventar" in ctx
        access.reset_for_tests(access.GUEST)
        assert perfil_vivo.prompt_context("minha mãe") == ""
        access.reset_for_tests(access.LOCKED)
        assert perfil_vivo.prompt_context("minha mãe") == ""
    finally:
        access.reset_for_tests(access.LOCKED)


def test_prompt_keeps_grounding_rules(monkeypatch):
    from services import grounding, llm_orchestrator

    access.reset_for_tests(access.UNLOCKED)
    try:
        perfil_vivo.add("Gosta de café sem açúcar", how="tela")
        prompt = llm_orchestrator._build_prompt("me indica um café", routine=False, frame=False, camera_asked=False,
                                                news_asked=False, news=[], web=False)
        assert "Gosta de café sem açúcar" in prompt
        assert grounding.RULES.strip()[:40] in llm_orchestrator.SYSTEM_PROMPT
    finally:
        access.reset_for_tests(access.LOCKED)


# ------------------------------------------------------------------ privacidade: visitante e central bloqueada
@pytest.mark.parametrize("state", [access.GUEST, access.LOCKED])
def test_visitor_and_locked_get_nothing(real_skills, credentials, state):
    perfil_vivo.add("Gosta de café sem açúcar", how="tela")
    access.reset_for_tests(state)
    res = asyncio.run(executor.execute("o_que_sabe_de_mim", {}, SkillContext(message="o que você sabe de mim")))
    assert not res.ok and "Gosta" not in res.speech
    res = asyncio.run(executor.execute("anotar_sobre_mim", {"fato": "eu gosto de chá"}, SkillContext()))
    assert not res.ok and len(perfil_vivo.facts()) == 1
    for method, path in [("GET", "/api/perfil"), ("POST", "/api/perfil"), ("DELETE", "/api/perfil/f_1"),
                         ("PATCH", "/api/perfil/f_1"), ("POST", "/api/perfil/f_1/bloquear")]:
        assert not access.is_allowed(method, path, state), (method, path)


def test_routes(isolated_data):
    from fastapi.testclient import TestClient

    import main

    access.reset_for_tests(access.UNLOCKED)
    try:
        c = TestClient(main.app)
        body = c.post("/api/perfil", json={"texto": "Gosta de café sem açúcar"}).json()
        assert body["status"] == "novo" and body["total"] == 1
        fid = body["fato"]["id"]
        assert c.post("/api/perfil", json={"texto": "minha senha é 1234"}).status_code == 400
        got = c.patch(f"/api/perfil/{fid}", json={"texto": "Gosta de café com canela"}).json()
        assert got["fato"]["texto"] == "Gosta de café com canela"
        assert c.get("/api/perfil", params={"q": "canela"}).json()["grupos"][0]["fatos"][0]["id"] == fid
        assert c.get("/api/perfil", params={"q": "xadrez"}).json()["grupos"] == []
        blocked = c.post(f"/api/perfil/{fid}/bloquear").json()
        assert blocked["total"] == 0 and blocked["bloqueios"][0]["texto"] == "Gosta de café com canela"
        assert c.post("/api/perfil", json={"texto": "Gosta de café com canela"}).status_code == 409
        bid = blocked["bloqueios"][0]["id"]
        assert c.delete(f"/api/perfil/bloqueios/{bid}").json()["bloqueios"] == []
        assert c.post("/api/perfil", json={"texto": "Gosta de café com canela"}).status_code == 200
        fid = c.get("/api/perfil").json()["grupos"][0]["fatos"][0]["id"]
        assert c.delete(f"/api/perfil/{fid}").json()["total"] == 0
        assert c.delete(f"/api/perfil/{fid}").status_code == 404
        off = c.post("/api/perfil/sugestoes", json={"ligado": False}).json()
        assert off["sugestoes"]["ligado"] is False
    finally:
        access.reset_for_tests(access.LOCKED)
