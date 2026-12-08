"""V9.6.2: leitor de PDF da conversa (central e Modo Desk). A voz é trocada por uma falsa que só anota as falas."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from core import runtime, session
from modules import leitor_pdf


def run(coro):
    return asyncio.run(coro)


def make_pdf(pages: list[str]) -> bytes:
    """PDF mínimo, válido, com uma linha de texto (Helvetica) por página. Página "" fica sem texto (como um scan)."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 40 700 Td ({safe}) Tj ET" if text else ""
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        content = len(objs)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content} 0 R "
                    "/Resources << /Font << /F1 3 0 R >> >> >>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out = b"%PDF-1.4\n"
    offsets = []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{obj}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


@pytest.fixture(autouse=True)
def _limpo(monkeypatch):
    leitor_pdf.reset_for_tests()
    session.busy = False
    events = []

    async def fake_broadcast(msg):
        events.append(msg)

    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    monkeypatch.setattr(leitor_pdf, "_ask_summary", lambda nome, texto: None)  # sem IA nos testes
    yield events
    leitor_pdf.reset_for_tests()
    session.busy = False


@pytest.fixture
def voz(monkeypatch):
    """Voz falsa: anota cada fala; `on_say` permite reagir (ex.: simular um pedido novo no meio)."""
    from core import speech

    said = []
    hooks = {"on_say": None}

    async def fake_speak(text, release_busy=True, idle_after=True):
        said.append(text)
        await asyncio.sleep(0)
        if hooks["on_say"]:
            hooks["on_say"](text)
        if release_busy:
            session.busy = False
        return True

    monkeypatch.setattr(speech, "speak", fake_speak)
    return said, hooks


# ----------------------------------------------------------------- texto

def test_clean_joins_hyphenated_words_and_spaces():
    assert leitor_pdf.clean("informa-\nção  muito\n\nboa") == "informação muito boa"


def test_split_parts_keeps_whole_sentences_and_cuts_giant_ones():
    text = "Primeira frase. " * 40
    parts = leitor_pdf.split_parts(text, limit=100)
    assert all(len(p) <= 100 for p in parts)
    assert all(p.endswith(".") for p in parts)
    giant = "palavra " * 100
    parts = leitor_pdf.split_parts(giant, limit=80)
    assert all(len(p) <= 80 for p in parts) and len(parts) > 5
    assert leitor_pdf.split_parts("   ") == []


def test_extract_pages_reads_text_and_marks_image_pages():
    pages = leitor_pdf.extract_pages(make_pdf(["Ola senhor.", "", "Fim do texto."]))
    assert pages == ["Ola senhor.", "", "Fim do texto."]


def test_not_a_pdf_and_broken_pdf_give_friendly_errors():
    with pytest.raises(leitor_pdf.PdfError, match="não parece ser um PDF"):
        leitor_pdf.extract_pages(b"GIF89a....")
    with pytest.raises(leitor_pdf.PdfError, match="danificado"):
        leitor_pdf.extract_pages(b"%PDF-1.4\nlixo sem nada")


def test_too_big_is_refused_before_reading(monkeypatch):
    monkeypatch.setattr(leitor_pdf, "MAX_BYTES", 10)
    with pytest.raises(leitor_pdf.PdfError, match="grande demais"):
        run(leitor_pdf.open_pdf("x.pdf", make_pdf(["a"])))


def test_short_name():
    assert leitor_pdf.short_name(r"C:\docs\Contrato_aluguel.PDF") == "Contrato aluguel"
    assert leitor_pdf.short_name("") == "documento"


# ----------------------------------------------------------------- leitura

def test_reads_every_page_in_order_and_says_when_done(voz, _limpo):
    said, _ = voz

    async def go():
        info = await leitor_pdf.open_pdf("relatorio.pdf", make_pdf(["Primeira pagina.", "", "Terceira pagina."]))
        assert info == {"aberto": True, "nome": "relatorio", "paginas": 3, "pagina": 1, "lendo": False, "com_texto": 2,
                        "livro_id": None}
        await leitor_pdf.read()
        await leitor_pdf._task

    run(go())
    assert said == ["Primeira pagina.", "A página 2 não tem texto que eu consiga ler, senhor. Parece uma imagem.",
                    "Página 3. Terceira pagina.", "Terminei o documento, senhor. Quer que eu guarde na biblioteca para consultar depois?"]
    leituras = [e for e in _limpo if e["type"] == "pdf_leitura"]
    assert [e["pagina"] for e in leituras if e["status"] == "lendo"] == [1, 2, 3]
    assert leituras[-1]["status"] == "fim"
    assert {"type": "state", "state": "idle"} in _limpo


def test_new_request_pauses_and_continue_resumes_where_it_stopped(voz, _limpo):
    said, hooks = voz
    text = " ".join(f"Frase numero {i}." for i in range(60))  # várias partes na mesma página

    def new_request(spoken):
        if len(said) == 2:
            session.turn_id += 1  # o que speech.interrupt / o PARAR fazem

    hooks["on_say"] = new_request

    async def go():
        await leitor_pdf.open_pdf("a.pdf", make_pdf([text, "Outra pagina."]))
        await leitor_pdf.read()
        await leitor_pdf._task
        assert leitor_pdf.state()["lendo"] is False
        assert [e["status"] for e in _limpo if e["type"] == "pdf_leitura"][-1] == "parado"
        stopped_at = len(said)
        hooks["on_say"] = None
        await leitor_pdf.read()
        await leitor_pdf._task
        return stopped_at

    stopped_at = run(go())
    assert stopped_at == 2
    assert said[2] == said[1]  # relê só o trecho que foi cortado (não volta ao começo da página)
    assert said[2] != said[0]
    assert said[-1] == "Terminei o documento, senhor. Quer que eu guarde na biblioteca para consultar depois?"


def test_stop_cancels_and_keeps_position(voz, _limpo):
    said, _ = voz

    async def go():
        from core import speech

        started = asyncio.Event()
        hold = asyncio.Event()

        async def slow_speak(text, release_busy=True, idle_after=True):
            said.append(text)
            started.set()
            await hold.wait()
            return True

        speech.speak = slow_speak
        await leitor_pdf.open_pdf("a.pdf", make_pdf(["Uma.", "Duas.", "Tres."]))
        await leitor_pdf.read(2)
        await started.wait()
        assert leitor_pdf.reading()
        assert await leitor_pdf.stop() is True
        assert not leitor_pdf.reading()
        assert session.busy is False
        return leitor_pdf.state()

    st = run(go())
    assert st["pagina"] == 2 and said == ["Página 2. Duas."]
    assert [e["status"] for e in _limpo if e["type"] == "pdf_leitura"][-1] == "parado"


def test_read_waits_for_the_reply_of_the_request_before_starting(voz):
    said, _ = voz

    async def go():
        await leitor_pdf.open_pdf("a.pdf", make_pdf(["Texto."]))
        session.busy = True  # o turno ainda fala "Lendo, senhor."
        await leitor_pdf.read()
        await asyncio.sleep(0.3)
        assert said == []
        session.busy = False
        await leitor_pdf._task

    run(go())
    assert said[0] == "Texto."


def test_read_errors(voz):
    async def go():
        with pytest.raises(leitor_pdf.PdfError, match="Nenhum PDF"):
            await leitor_pdf.read()
        await leitor_pdf.open_pdf("a.pdf", make_pdf(["Texto."]))
        with pytest.raises(leitor_pdf.PdfError, match="página 1 à 1"):
            await leitor_pdf.read(5)
        await leitor_pdf.open_pdf("scan.pdf", make_pdf(["", ""]))
        with pytest.raises(leitor_pdf.PdfError, match="só de imagens"):
            await leitor_pdf.read()

    run(go())


def test_after_the_end_reading_again_starts_from_the_beginning(voz):
    said, _ = voz

    async def go():
        await leitor_pdf.open_pdf("a.pdf", make_pdf(["Um.", "Dois."]))
        await leitor_pdf.read()
        await leitor_pdf._task
        said.clear()
        await leitor_pdf.read()
        await leitor_pdf._task

    run(go())
    assert said[0] == "Um."


def test_summary_text_marks_pages_and_skips_empty_ones():
    run(leitor_pdf.open_pdf("a.pdf", make_pdf(["Alfa.", "", "Gama."])))
    assert leitor_pdf.summary_text() == "[página 1] Alfa.\n[página 3] Gama."


# ----------------------------------------------------------------- resumo

def test_parse_summary_accepts_fenced_json_and_rejects_junk():
    raw = '```json\n{"resumo": "Fala de contas.", "assuntos": ["Aluguel", "", "Multa por atraso"]}\n```'
    assert leitor_pdf.parse_summary(raw) == {"resumo": "Fala de contas.", "assuntos": ["Aluguel", "Multa por atraso"]}
    assert leitor_pdf.parse_summary("não sei") is None
    assert leitor_pdf.parse_summary('{"resumo": "", "assuntos": []}') is None


def test_at_the_end_it_speaks_the_summary_and_shows_the_topics(voz, _limpo, monkeypatch):
    said, _ = voz
    asked = []

    def fake_ask(nome, texto):
        asked.append((nome, texto))
        return {"resumo": "O contrato trata do aluguel.", "assuntos": ["Valor do aluguel", "Multa"]}

    monkeypatch.setattr(leitor_pdf, "_ask_summary", fake_ask)

    async def go():
        await leitor_pdf.open_pdf("contrato.pdf", make_pdf(["Valor do aluguel.", "Multa de atraso."]))
        await leitor_pdf.read()
        await leitor_pdf._task
        await leitor_pdf.read()  # ler de novo não pede outro resumo à IA
        await leitor_pdf._task

    run(go())
    assert asked == [("contrato", "[página 1] Valor do aluguel.\n[página 2] Multa de atraso.")]
    assert said[2] == "Terminei o documento, senhor. Em resumo: O contrato trata do aluguel. Os principais assuntos estão na tela. Quer que eu guarde na biblioteca para consultar depois?"
    resumo = [e for e in _limpo if e["type"] == "pdf_resumo"][0]
    assert resumo == {"type": "pdf_resumo", "nome": "contrato", "resumo": "O contrato trata do aluguel.",
                      "assuntos": ["Valor do aluguel", "Multa"]}
    assert "resumindo" in [e["status"] for e in _limpo if e["type"] == "pdf_leitura"]


def test_summary_failure_is_retried_later(monkeypatch):
    calls = []

    def flaky(nome, texto):
        calls.append(1)
        return None if len(calls) == 1 else {"resumo": "Ok.", "assuntos": []}

    monkeypatch.setattr(leitor_pdf, "_ask_summary", flaky)

    async def go():
        await leitor_pdf.open_pdf("a.pdf", make_pdf(["Texto."]))
        assert await leitor_pdf.summary() is None
        return await leitor_pdf.summary()

    assert run(go()) == {"resumo": "Ok.", "assuntos": []}


def test_summary_route(client, monkeypatch):
    assert client.post("/api/pdf/resumo").status_code == 400
    client.post("/api/pdf/abrir", content=make_pdf(["Texto."]), headers={"Content-Type": "application/pdf"})
    assert client.post("/api/pdf/resumo").status_code == 503
    monkeypatch.setattr(leitor_pdf, "_ask_summary", lambda n, t: {"resumo": "Curto.", "assuntos": ["A"]})
    assert client.post("/api/pdf/resumo").json() == {"resumo": "Curto.", "assuntos": ["A"]}


# ----------------------------------------------------------------- skill (voz)

def _skill_parse(norm):
    from skills import leitor_pdf as skill_mod

    return skill_mod._parse(norm, norm)


@pytest.mark.parametrize("frase,esperado", [
    ("le o pdf", {"acao": "ler"}),
    ("jarvis le pra mim", {"acao": "ler"}),
    ("continua lendo", {"acao": "ler"}),
    ("para de ler", {"acao": "parar"}),
    ("pausa a leitura", {"acao": "parar"}),
    ("le a pagina 5", {"acao": "pagina", "pagina": 5}),
    ("vai para a pagina cinco", {"acao": "pagina", "pagina": 5}),
    ("proxima pagina", {"acao": "proxima"}),
    ("volta uma pagina", {"acao": "anterior"}),
])
def test_phrases_with_a_pdf_open(frase, esperado):
    run(leitor_pdf.open_pdf("a.pdf", make_pdf(["Texto."])))
    assert _skill_parse(frase) == esperado


@pytest.mark.parametrize("frase", ["para", "le minhas mensagens", "que horas sao", "abre o pdf do contrato",
                                   "toca a proxima musica"])
def test_phrases_that_must_not_be_captured(frase):
    run(leitor_pdf.open_pdf("a.pdf", make_pdf(["Texto."])))
    assert _skill_parse(frase) is None


def test_nothing_is_captured_without_a_pdf_open():
    assert _skill_parse("le o pdf") is None
    assert _skill_parse("proxima pagina") is None


def test_skill_fast_path_reads_and_stops(real_skills, voz, monkeypatch):
    from core.skills import router

    said, _ = voz
    calls = []

    async def fake_read(page=None):
        calls.append(("ler", page))
        return {"aberto": True, "nome": "contrato", "paginas": 3, "pagina": page or 1, "lendo": True, "com_texto": 3}

    async def fake_stop():
        calls.append(("parar", None))
        return True

    run(leitor_pdf.open_pdf("contrato.pdf", make_pdf(["A.", "B.", "C."])))
    monkeypatch.setattr(leitor_pdf, "read", fake_read)
    monkeypatch.setattr(leitor_pdf, "stop", fake_stop)
    assert run(router.try_fast_path("le o pdf")).speech == "Lendo contrato, senhor."
    assert run(router.try_fast_path("le a pagina 3")).speech == "Página 3, senhor."
    assert "pausada na página 1" in run(router.try_fast_path("para de ler")).speech
    assert calls == [("ler", None), ("ler", 3), ("parar", None)]


def test_pdf_conteudo_gives_the_text_to_the_ai(real_skills):
    from core.skills import registry

    run(leitor_pdf.open_pdf("manual.pdf", make_pdf(["Ligue o aparelho.", "Aperte o botao."])))
    skill = registry.get("pdf_conteudo")
    result = skill.handler(None)
    assert result.data == {"nome": "manual", "paginas": 2,
                           "texto": "[página 1] Ligue o aparelho.\n[página 2] Aperte o botao."}
    leitor_pdf.reset_for_tests()
    assert skill.handler(None).ok is False


# ----------------------------------------------------------------- rotas

@pytest.fixture
def client(monkeypatch):
    import main
    from modules import access

    access.reset_for_tests(access.UNLOCKED)
    yield TestClient(main.app)
    access.reset_for_tests(access.LOCKED)


def test_routes_open_state_page_and_close(client):
    res = client.post("/api/pdf/abrir?nome=Ata%20da%20reuniao.pdf", content=make_pdf(["Pauta do dia.", "Encerramento."]),
                      headers={"Content-Type": "application/pdf"})
    assert res.status_code == 200
    body = res.json()
    assert body["nome"] == "Ata da reuniao" and body["paginas"] == 2 and body["texto"] == "Pauta do dia."
    assert client.get("/api/pdf/estado").json()["aberto"] is True
    assert client.get("/api/pdf/pagina/2").json()["texto"] == "Encerramento."
    assert client.post("/api/pdf/fechar").json() == {"aberto": False}
    assert client.get("/api/pdf/pagina/1").status_code == 404


def test_routes_refuse_bad_files_with_a_friendly_message(client):
    res = client.post("/api/pdf/abrir", content=b"nao sou pdf", headers={"Content-Type": "application/pdf"})
    assert res.status_code == 400 and "não parece ser um PDF" in res.json()["detail"]
    res = client.post("/api/pdf/ler", json={})
    assert res.status_code == 400 and "Nenhum PDF" in res.json()["detail"]


def test_routes_are_closed_with_the_central_locked(credentials):
    import main
    from modules import access

    access.reset_for_tests(access.LOCKED)
    res = TestClient(main.app).post("/api/pdf/abrir", content=make_pdf(["x"]), headers={"Content-Type": "application/pdf"})
    assert res.status_code == 403
