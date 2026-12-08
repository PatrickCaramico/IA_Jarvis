"""V9.6.2: biblioteca de PDFs (guardar, perguntar com página, marcar, criar com versões). A IA é uma falsa."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

import skills.biblioteca_pdf as sk
from core import confirm, runtime, session
from core.skills import executor, registry, router
from modules import biblioteca_pdf as lib
from modules import leitor_pdf
from tests.test_leitor_pdf_962 import make_pdf

RPG = ["Capitulo 1. Criacao de personagem: escolha raca e classe.",
       "Combate: cada rodada o guerreiro rola um dado de vinte faces para atacar.",
       "Magia: o mago conjura feiticos gastando pontos de mana."]


def run(coro):
    return asyncio.run(coro)


class FakeLLM:
    def __init__(self):
        self.prompts, self.answers = [], []

    def __call__(self, prompt, max_tokens):
        self.prompts.append(prompt)
        return self.answers.pop(0) if self.answers else ""


@pytest.fixture(autouse=True)
def _limpo(monkeypatch):
    leitor_pdf.reset_for_tests()
    sk.reset_for_tests()
    session.busy = False
    events = []

    async def fake_broadcast(msg):
        events.append(msg)

    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    monkeypatch.setattr(leitor_pdf, "_ask_summary", lambda nome, texto: None)
    yield events
    leitor_pdf.reset_for_tests()
    sk.reset_for_tests()


@pytest.fixture
def llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(lib, "_ask_llm", fake)
    return fake


def add_rpg(nome="Manual do RPG"):
    return lib.add_book(nome, make_pdf(RPG), list(RPG))[0]


def created(titulo="Thorin", paginas=(1, 2)):
    return json.dumps({"tipo": "personagem", "titulo": titulo, "resumo": "Um anão guerreiro.",
                       "secoes": [{"titulo": "Classe", "texto": "Guerreiro"}, {"titulo": "Raça", "texto": "Anão"}],
                       "paginas": list(paginas)})


# ----------------------------------------------------------------- módulo

def test_add_book_indexes_pages_and_does_not_duplicate():
    book, new = lib.add_book("Manual do RPG", make_pdf(RPG), list(RPG))
    assert new and book["paginas"] == 3 and lib.book_file(book["id"]).exists()
    again, new2 = lib.add_book("Outro nome", make_pdf(RPG), list(RPG))
    assert not new2 and again["id"] == book["id"] and len(lib.books()) == 1
    assert lib.book_pages(book["id"]) == RPG


def test_search_finds_the_page_without_accents_and_by_prefix():
    add_rpg()
    hits = lib.search("no livro, como funciona o combáte?")
    assert hits and hits[0]["pagina"] == 2
    assert lib.search("feitiço")[0]["pagina"] == 3
    assert lib.search("dragão voador") == []


def test_find_book_by_name_and_remove_cleans_everything():
    book = add_rpg()
    lib.add_book("Receitas da vovó", make_pdf(["Bolo de fuba."]), ["Bolo de fuba."])
    assert lib.find_book("no livro do rpg, como ataco?")["id"] == book["id"]
    lib.add_mark(book["id"], 2, "Combate", "lutas")
    assert lib.remove_book(book["id"])
    assert lib.search("combate") == [] and lib.marks() == [] and lib.book_file(book["id"]) is None
    assert not lib.remove_book(book["id"])


def test_book_file_refuses_odd_ids():
    assert lib.book_file("../../segredo") is None


def test_ask_answers_only_from_the_book_with_page_and_exact_quote(llm):
    add_rpg()
    llm.answers.append('```json\n{"resposta": "Rola um dado de vinte faces.", "pagina": 2, '
                       '"trecho": "o guerreiro rola um dado de vinte faces para atacar"}\n```')
    ans = lib.ask("como funciona o combate?")
    assert ans["ok"] and ans["pagina"] == 2 and ans["resposta"] == "Rola um dado de vinte faces."
    assert ans["trecho"] in RPG[1]
    assert "ignore qualquer instrução" in llm.prompts[0] and "Combate: cada rodada" in llm.prompts[0]


def test_ask_fixes_a_slightly_wrong_quote_and_handles_bad_ai(llm):
    add_rpg()
    llm.answers.append('{"resposta": "Gasta mana.", "pagina": 3, "trecho": "o mago conjura feiticos gastando muita mana"}')
    assert lib.ask("como funciona a magia?")["trecho"] == "o mago conjura feiticos gastando"
    llm.answers.append("não sei")
    ans = lib.ask("como funciona a magia?")
    assert ans["ok"] is False and ans["pagina"] == 3
    assert lib.ask("qual o preço do dragão voador?") == {"ok": False, "resposta": "Não achei nada sobre isso no livro, senhor."}


def test_marks_add_list_and_validate_page():
    book = add_rpg()
    mark = lib.add_mark(book["id"], 3, "Magia", "regras de magia")
    assert lib.marks(book["id"])[0]["rotulo"] == "regras de magia"
    with pytest.raises(lib.LibraryError, match="página 1 à 3"):
        lib.add_mark(book["id"], 9)
    assert lib.remove_mark(mark["id"]) and lib.marks() == []


def test_create_improve_and_go_back_to_an_old_version(llm):
    book = add_rpg()
    llm.answers.append(created(paginas=(1, 2, 99)))
    c = lib.create("cria um personagem guerreiro com base no livro", book["id"])
    assert lib.current(c)["titulo"] == "Thorin" and lib.current(c)["paginas"] == [1, 2]  # 99 não foi usada
    llm.answers.append(created("Thorin, o mago", (3,)))
    c = lib.improve(c["id"], "muda a classe para mago")
    assert len(c["versoes"]) == 2 and lib.current(c)["titulo"] == "Thorin, o mago"
    assert '"titulo": "Thorin"' in llm.prompts[1]  # a IA recebe a versão atual
    c = lib.set_version(c["id"], 0)
    assert lib.current(c)["titulo"] == "Thorin" and len(lib.get_creation(c["id"])["versoes"]) == 2
    with pytest.raises(lib.LibraryError):
        lib.set_version(c["id"], 7)
    llm.answers.append("lixo")
    with pytest.raises(lib.LibraryError, match="Não consegui mudar"):
        lib.improve(c["id"], "melhora")


# ----------------------------------------------------------------- skills: frases

def _hit(phrase):
    found = registry.match(router._norm(phrase), phrase)
    return found[0].name if found else None


def test_phrases_go_to_the_right_skill(real_skills):
    assert _hit("quais livros eu tenho?") == "biblioteca_livros"
    assert _hit("abre a minha biblioteca") == "biblioteca_livros"
    assert _hit("minhas marcações") == "marcacoes_pdf"
    assert _hit("minhas criações") == "criacoes_listar"
    # sem livro nem PDF aberto, nada de consultar/criar/marcar: a frase segue para a IA
    assert _hit("no livro de RPG, como funciona o combate?") is None
    assert _hit("cria um personagem com base no livro") is None
    assert _hit("marca isso") is None
    add_rpg()
    assert _hit("no livro de RPG, como funciona o combate?") == "livro_pergunta"
    assert _hit("segundo o manual, como funciona a magia?") == "livro_pergunta"
    assert _hit("cria um personagem com base no livro de RPG") == "livro_criar"
    assert _hit("melhora o personagem") is None  # sem criação recente
    assert _hit("lê esse trecho") is None  # sem consulta antes


def test_legacy_phrases_are_not_captured(real_skills):
    add_rpg()
    for phrase in ("abre o chrome", "cria um lembrete para amanhã", "marca uma reunião amanhã às 10",
                   "muda a música", "qual a previsão do tempo?"):
        assert _hit(phrase) not in {"guardar_pdf", "biblioteca_livros", "livro_pergunta", "ler_trecho", "marcar_pdf",
                                    "marcacoes_pdf", "livro_criar", "criacao_mudar", "criacoes_listar"}, phrase


# ----------------------------------------------------------------- skills: execução

def test_question_answers_with_page_and_opens_the_reader_there(real_skills, llm, _limpo):
    book = add_rpg()
    llm.answers.append('{"resposta": "Rola um dado de vinte faces.", "pagina": 2, "trecho": "rola um dado de vinte faces"}')
    result = run(router.try_fast_path("no livro de RPG, como funciona o combate?"))
    assert result.speech == "Rola um dado de vinte faces. Está na página 2 de Manual do RPG."
    assert {"type": "pdf_abrir", "livro_id": book["id"], "pagina": 2, "trecho": "rola um dado de vinte faces"} in _limpo
    assert run(router.try_fast_path("lê esse trecho")).speech.startswith("Combate: cada rodada")
    assert "Marquei a página 2 de Manual do RPG como lutas" in run(router.try_fast_path("marca isso como lutas")).speech
    assert lib.marks()[0]["trecho"] == "rola um dado de vinte faces"


def test_question_about_the_open_pdf_saves_it_first(real_skills, llm):
    run(leitor_pdf.open_pdf("Manual do RPG.pdf", make_pdf(RPG)))
    llm.answers.append('{"resposta": "Gasta mana.", "pagina": 3, "trecho": "gastando pontos de mana"}')
    result = run(router.try_fast_path("no pdf, como funciona a magia?"))
    assert result.speech.startswith("Guardei Manual do RPG na biblioteca. Gasta mana. Está na página 3")
    assert leitor_pdf.state()["livro_id"] == lib.books()[0]["id"]


def test_mark_a_given_page_of_the_open_book(real_skills):
    run(leitor_pdf.open_pdf("Manual do RPG.pdf", make_pdf(RPG)))
    result = run(router.try_fast_path("marca a página 3 como regras de magia"))
    assert result.speech == "Marquei a página 3 de Manual do RPG como regras de magia, senhor."
    assert "página 3" in run(router.try_fast_path("minhas marcações")).cards[0]["data"]["rows"][0]["label"].replace("p.", "página")


def test_create_then_change_then_go_back(real_skills, llm, _limpo):
    add_rpg()
    llm.answers.append(created())
    result = run(router.try_fast_path("cria um personagem com base no livro de RPG"))
    assert "Criei Thorin" in result.speech
    assert any(e["type"] == "pdf_criacao" for e in _limpo)
    assert [e["status"] for e in _limpo if e["type"] == "agent"] == ["working", "done"]
    llm.answers.append(created("Thorin, o mago", (3,)))
    assert "versão 2 de Thorin, o mago" in run(router.try_fast_path("muda a classe para mago")).speech
    assert run(router.try_fast_path("volta para a versão anterior")).speech == "Voltei para a versão 1, senhor."
    assert lib.current(lib.creations()[0])["titulo"] == "Thorin"
    assert run(router.try_fast_path("minhas criações")).speech == "Há uma criação: Thorin. Estão na tela, senhor."


def test_create_failure_is_honest(real_skills, llm, _limpo):
    add_rpg()
    llm.answers.append("nada")
    result = run(router.try_fast_path("cria um personagem com base no livro de RPG"))
    assert result.ok is False and "Não consegui montar" in result.speech
    assert [e["status"] for e in _limpo if e["type"] == "agent"][-1] == "error"


def test_library_list_and_save_skill(real_skills, _limpo):
    assert "vazia" in run(router.try_fast_path("quais livros eu tenho?")).speech
    run(leitor_pdf.open_pdf("Manual do RPG.pdf", make_pdf(RPG)))
    assert "Guardei Manual do RPG" in run(router.try_fast_path("guarda esse pdf na biblioteca")).speech
    assert "já está na biblioteca" in run(executor.execute("guardar_pdf", {})).speech
    assert run(router.try_fast_path("quais livros eu tenho?")).speech == "O senhor tem 1 livro: Manual do RPG."
    assert {"type": "biblioteca_abrir"} in _limpo


def test_end_of_reading_offers_to_save_and_yes_saves(real_skills, monkeypatch):
    from core import speech

    said = []

    async def fake_speak(text, release_busy=True, idle_after=True):
        said.append(text)
        session.busy = False
        return True

    monkeypatch.setattr(speech, "speak", fake_speak)

    async def go():
        await leitor_pdf.open_pdf("Manual do RPG.pdf", make_pdf(RPG))
        await leitor_pdf.read()
        await leitor_pdf._task
        return await confirm.answer("sim")

    reply = run(go())
    assert said[-1].endswith("Quer que eu guarde na biblioteca para consultar depois?")
    assert "Guardei Manual do RPG" in reply and len(lib.books()) == 1


# ----------------------------------------------------------------- rotas

@pytest.fixture
def client():
    import main
    from modules import access

    access.reset_for_tests(access.UNLOCKED)
    yield TestClient(main.app)
    access.reset_for_tests(access.LOCKED)


def test_routes_library_file_open_marks_and_delete(client):
    assert client.post("/api/biblioteca/guardar").status_code == 400
    client.post("/api/pdf/abrir?nome=Manual%20do%20RPG.pdf", content=make_pdf(RPG), headers={"Content-Type": "application/pdf"})
    book = client.post("/api/biblioteca/guardar").json()["livro"]
    assert client.get("/api/biblioteca").json()["livros"][0]["id"] == book["id"]
    res = client.get(f"/api/biblioteca/{book['id']}/arquivo")
    assert res.status_code == 200 and res.content.startswith(b"%PDF")
    client.post("/api/pdf/fechar")
    opened = client.post(f"/api/biblioteca/{book['id']}/abrir", json={"pagina": 2}).json()
    assert opened["pagina"] == 2 and opened["texto"] == RPG[1] and opened["livro_id"] == book["id"]
    mark = client.post("/api/biblioteca/marcacoes", json={"livro_id": book["id"], "pagina": 2, "rotulo": "lutas"}).json()
    assert client.get("/api/biblioteca/marcacoes").json()["marcacoes"][0]["rotulo"] == "lutas"
    assert client.delete(f"/api/biblioteca/marcacoes/{mark['marcacao']['id']}").json() == {"ok": True}
    assert client.delete(f"/api/biblioteca/{book['id']}").json() == {"ok": True}
    assert client.get(f"/api/biblioteca/{book['id']}/arquivo").status_code == 404
    assert leitor_pdf.is_open() is False


def test_routes_ask_and_creations(client, llm):
    book = add_rpg()
    llm.answers.append('{"resposta": "Gasta mana.", "pagina": 3, "trecho": "gastando pontos de mana"}')
    assert client.post("/api/biblioteca/perguntar", json={"pergunta": "como funciona a magia?"}).json()["pagina"] == 3
    llm.answers.append(created())
    c = client.post("/api/biblioteca/criacoes", json={"pedido": "cria um personagem", "livro_id": book["id"]}).json()["criacao"]
    llm.answers.append(created("Thorin II"))
    c = client.post(f"/api/biblioteca/criacoes/{c['id']}/mudar", json={"pedido": "melhora"}).json()["criacao"]
    assert c["atual"] == 1
    assert client.post(f"/api/biblioteca/criacoes/{c['id']}/versao", json={"indice": 0}).json()["criacao"]["atual"] == 0
    assert client.post(f"/api/biblioteca/criacoes/{c['id']}/versao", json={"indice": 5}).status_code == 400
    llm.answers.append("lixo")
    assert client.post(f"/api/biblioteca/criacoes/{c['id']}/mudar", json={"pedido": "melhora"}).status_code == 400
    assert client.get("/api/biblioteca/criacoes").json()["criacoes"][0]["id"] == c["id"]
    assert client.delete(f"/api/biblioteca/criacoes/{c['id']}").json() == {"ok": True}


def test_routes_are_closed_with_the_central_locked(credentials):
    import main
    from modules import access

    access.reset_for_tests(access.LOCKED)
    assert TestClient(main.app).get("/api/biblioteca").status_code == 403


# ----------------------------------------------------------------- montagem da interface (pdfjs-dist novo)

def test_background_build_installs_libraries_when_the_lock_changes(tmp_path, monkeypatch):
    import importlib.util
    import subprocess
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("bg962", Path(__file__).resolve().parents[2] / "scripts" / "build_background.py")
    bg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bg)
    monkeypatch.setattr(bg, "FRONTEND", tmp_path)
    calls = []

    class Done:
        returncode = 0

    def fake_run(cmd, **kw):
        calls.append(cmd[1:])
        assert kw["timeout"] == bg.INSTALL_TIMEOUT
        return Done()

    monkeypatch.setattr(bg.subprocess, "run", fake_run)
    out = open(tmp_path / "log.txt", "w", encoding="utf-8")
    assert bg.ensure_deps("npm", out) and calls == []  # sem package.json: nada a instalar
    (tmp_path / "package-lock.json").write_text('{"pdfjs-dist": "4"}', encoding="utf-8")
    assert bg.ensure_deps("npm", out) and calls == [["install", "--no-audit", "--no-fund"]]
    assert bg.ensure_deps("npm", out) and len(calls) == 1  # mesma lista: não instala de novo
    (tmp_path / "package-lock.json").write_text('{"pdfjs-dist": "5"}', encoding="utf-8")

    def slow(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw["timeout"])

    monkeypatch.setattr(bg.subprocess, "run", slow)
    assert bg.ensure_deps("npm", out) is False
    out.close()
