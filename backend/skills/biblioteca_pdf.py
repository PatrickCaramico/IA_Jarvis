"""V9.6.2: BIBLIOTECA DE PDFs por voz (o JARVIS aprende com os PDFs que lê). Ver modules/biblioteca_pdf.py.

- "guarda esse PDF na biblioteca" (ou "sim" quando ele oferece no fim da leitura)
- "quais livros eu tenho?" / "abre a minha biblioteca"
- "no livro de RPG, como funciona o combate?" / "segundo o PDF, quanto custa…" / "procura no livro sobre magia"
  -> responde só com o livro, diz a página e abre o leitor ali com o trecho em destaque; "lê esse trecho"
- "marca isso" / "marca a página 42 como regras de magia" / "minhas marcações"
- "cria um personagem com base no livro" -> janela CRIAÇÕES (seções + páginas usadas)
- "melhora o personagem" / "muda a classe para mago" / "volta para a versão anterior" -> nova versão (as antigas ficam)
- "minhas criações"
Sem livro na biblioteca nem PDF aberto, nada é capturado (a frase segue para a IA).
"""
from __future__ import annotations

import asyncio
import re
import time
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill

RECENT_CREATION_S = 30 * 60  # "melhora o personagem" só vale perto de uma criação usada há pouco
_last: dict = {"local": None, "criacao": None, "criacao_em": 0.0}


def reset_for_tests() -> None:
    _last.update({"local": None, "criacao": None, "criacao_em": 0.0})


def _has_books() -> bool:
    from modules import biblioteca_pdf, leitor_pdf

    return leitor_pdf.is_open() or bool(biblioteca_pdf.books())


async def _resolve_book(text: str) -> tuple[Optional[str], str]:
    """O livro do pedido: o citado pelo nome, o PDF aberto (guardado na hora, se preciso) ou o único da biblioteca.
    Devolve (livro_id ou None = todos, aviso para a fala)."""
    from modules import biblioteca_pdf as lib
    from modules import leitor_pdf

    named = await asyncio.to_thread(lib.find_book, text)
    if named:
        return named["id"], ""
    if leitor_pdf.is_open():
        if leitor_pdf.state().get("livro_id"):
            return leitor_pdf.state()["livro_id"], ""
        book, _new = await leitor_pdf.save_to_library()
        return book["id"], f"Guardei {book['nome']} na biblioteca. "
    books = await asyncio.to_thread(lib.books)
    return (books[0]["id"] if len(books) == 1 else None), ""


def _book_rows(items: list[dict]) -> list[dict]:
    return [{"label": b["nome"], "value": f"{b['paginas']} páginas"} for b in items[:8]]


# ----------------------------------------------------------------- guardar e listar

@skill(
    name="guardar_pdf",
    title="guardar o PDF na biblioteca",
    description="Guarda o PDF aberto no leitor na biblioteca do JARVIS, para consultar e criar coisas com base nele depois.",
    permission=Permission.ACTION,
    timeout=30,
    triggers=[r"\b(?:guarda|guarde|salva|salve|coloca|coloque|adiciona|adicione)\s+(?:esse|este|o|a|essa|esta)\s+"
              r"(?:pdf|livro|documento|arquivo|apostila|manual)(?:\s+na\s+(?:minha\s+)?biblioteca)?\b"],
    params={"type": "object", "properties": {}},
    examples=["guarda esse PDF na biblioteca"],
)
async def guardar_pdf(ctx: SkillContext) -> SkillResult:
    from modules import biblioteca_pdf as lib
    from modules import leitor_pdf

    try:
        book, new = await leitor_pdf.save_to_library()
    except (leitor_pdf.PdfError, lib.LibraryError) as err:
        return SkillResult(ok=False, speech=str(err))
    if not new:
        return SkillResult(speech=f"{book['nome']} já está na biblioteca, senhor.")
    return SkillResult(speech=f"Guardei {book['nome']} na biblioteca, senhor. Pode me perguntar sobre ele quando quiser.")


@skill(
    name="biblioteca_livros",
    title="ver a biblioteca",
    description="Lista os livros e PDFs guardados na biblioteca do JARVIS e abre a biblioteca na tela.",
    permission=Permission.READ,
    timeout=8,
    triggers=[r"\b(?:quais|que)\s+(?:sao\s+)?(?:os\s+)?(?:meus\s+)?(?:livros|pdfs)\s+(?:eu\s+)?(?:tenho|guardei|tem na biblioteca)\b",
              r"\b(?:abre|abra|mostra|mostre)\s+(?:a\s+)?(?:minha\s+)?biblioteca(?:\s+de\s+(?:pdfs?|livros))?\b",
              r"\bo que (?:tem|ha) na (?:minha\s+)?biblioteca\b"],
    params={"type": "object", "properties": {}},
    examples=["quais livros eu tenho?", "abre a minha biblioteca"],
)
async def biblioteca_livros(ctx: SkillContext) -> SkillResult:
    from modules import biblioteca_pdf as lib

    items = await asyncio.to_thread(lib.books)
    await ctx.broadcast({"type": "biblioteca_abrir"})
    if not items:
        return SkillResult(speech="A biblioteca ainda está vazia, senhor. Anexe um PDF pelo botão de documento e peça para guardar.")
    names = ", ".join(b["nome"] for b in items[:4])
    more = f" e mais {len(items) - 4}" if len(items) > 4 else ""
    return SkillResult(speech=f"O senhor tem {len(items)} {'livro' if len(items) == 1 else 'livros'}: {names}{more}.",
                       cards=[{"type": "skill", "data": {"tag": "BIBLIOTECA", "source": f"{len(items)} na biblioteca",
                                                         "rows": _book_rows(items)}}],
                       data={"livros": [b["nome"] for b in items]})


# ----------------------------------------------------------------- perguntar

_ASK_RX = re.compile(
    r"^(?:jarvis\s+)?(?:(?:no|na|segundo o|segundo a|de acordo com o|de acordo com a|pelo|pela|conforme o|conforme a)\s+"
    r"(?:livro|pdf|documento|apostila|manual)\b|(?:procura|procure|busca|busque|pesquisa|pesquise)\s+no\s+"
    r"(?:livro|pdf|documento|apostila|manual)\b|o que o (?:livro|pdf|documento|manual) (?:diz|fala)\b)")


def _parse_ask(norm: str, original: str) -> Optional[dict]:
    if not _ASK_RX.search(norm) or not _has_books():
        return None
    return {"pergunta": original.strip()}


@skill(
    name="livro_pergunta",
    title="consultar o livro",
    description=("Responde perguntas sobre os livros e PDFs da biblioteca do usuário (ou o PDF aberto), só com o que "
                 "está neles, dizendo a página; a tela abre o livro na página com o trecho em destaque. Use quando ele "
                 "perguntar algo sobre um livro, manual, apostila ou PDF dele."),
    permission=Permission.READ,
    timeout=45,
    parse=_parse_ask,
    params={"type": "object", "required": ["pergunta"], "properties": {
        "pergunta": {"type": "string", "description": "A pergunta, com o nome do livro se ele disse."}}},
    examples=["no livro de RPG, como funciona o combate?", "segundo o manual, como troco o filtro?"],
)
async def livro_pergunta(ctx: SkillContext, pergunta: str) -> SkillResult:
    from modules import biblioteca_pdf as lib
    from modules import leitor_pdf

    try:
        book_id, note = await _resolve_book(pergunta)
    except (leitor_pdf.PdfError, lib.LibraryError) as err:
        return SkillResult(ok=False, speech=str(err))
    if book_id is None and not await asyncio.to_thread(lib.books):
        return SkillResult(ok=False, speech="A biblioteca ainda está vazia, senhor.")
    ans = await asyncio.to_thread(lib.ask, pergunta, book_id)
    if not ans.get("pagina"):
        return SkillResult(ok=False, speech=note + ans["resposta"])
    _last["local"] = {k: ans[k] for k in ("livro_id", "nome", "pagina", "trecho")}
    await ctx.broadcast({"type": "pdf_abrir", "livro_id": ans["livro_id"], "pagina": ans["pagina"], "trecho": ans["trecho"]})
    speech = note + ans["resposta"]
    if ans["ok"]:
        speech += f" Está na página {ans['pagina']} de {ans['nome']}."
    return SkillResult(ok=ans["ok"], speech=speech,
                       data={"resposta": ans["resposta"], "livro": ans["nome"], "pagina": ans["pagina"]})


def _parse_read_quote(norm: str, _original: str) -> Optional[dict]:
    if _last["local"] and re.search(r"\b(?:le|leia)\s+(?:esse|este|o|essa|esta|aquele)\s+(?:trecho|parte|pedaco)\b", norm):
        return {}
    return None


@skill(
    name="ler_trecho",
    title="ler o trecho do livro",
    description="Lê em voz alta o trecho do livro da última resposta sobre ele (com um pouco do texto em volta).",
    permission=Permission.READ,
    timeout=10,
    parse=_parse_read_quote,
    llm=False,
    params={"type": "object", "properties": {}},
    examples=["lê esse trecho"],
)
async def ler_trecho(ctx: SkillContext) -> SkillResult:
    from modules import biblioteca_pdf as lib

    where = _last["local"]
    if not where:
        return SkillResult(ok=False, speech="Ainda não consultei nenhum trecho, senhor.")
    pages = await asyncio.to_thread(lib.book_pages, where["livro_id"])
    text = pages[where["pagina"] - 1] if 0 < where["pagina"] <= len(pages) else ""
    if not text:
        return SkillResult(ok=False, speech="Não achei o texto dessa página, senhor.")
    i = text.find(where["trecho"]) if where["trecho"] else 0
    j = text.rfind(". ", 0, max(0, i - 250)) if i > 0 else -1
    start = j + 2 if j >= 0 else 0
    end = text.find(". ", i + len(where["trecho"]) + 250)
    return SkillResult(speech=text[start:end + 1 if end > 0 else start + 700].strip())


# ----------------------------------------------------------------- marcações

_MARK_RX = re.compile(r"^(?:jarvis\s+)?(?:marca|marque|salva|salve)\s+(?:isso|isto|esse trecho|este trecho|essa parte|esta parte|"
                      r"essa pagina|esta pagina|a pagina\s+(?P<pagina>\d{1,4}))(?:\s+como\s+(?P<rotulo>.+))?$")


def _parse_mark(norm: str, _original: str) -> Optional[dict]:
    from modules import leitor_pdf

    m = _MARK_RX.search(norm)
    if not m or not (leitor_pdf.is_open() or _last["local"]):
        return None
    out: dict = {}
    if m.group("pagina"):
        out["pagina"] = int(m.group("pagina"))
    if m.group("rotulo"):
        out["rotulo"] = m.group("rotulo").strip()
    return out


@skill(
    name="marcar_pdf",
    title="marcar o trecho",
    description="Marca a página/trecho atual do livro (ou uma página dada), com um rótulo opcional, para achar depois.",
    permission=Permission.ACTION,
    timeout=30,
    parse=_parse_mark,
    params={"type": "object", "properties": {
        "pagina": {"type": "integer", "minimum": 1}, "rotulo": {"type": "string"}}},
    examples=["marca isso", "marca a página 42 como regras de magia"],
)
async def marcar_pdf(ctx: SkillContext, pagina: Optional[int] = None, rotulo: str = "") -> SkillResult:
    from modules import biblioteca_pdf as lib
    from modules import leitor_pdf

    try:
        where = leitor_pdf.location() or _last["local"]
        if leitor_pdf.is_open() and not leitor_pdf.state().get("livro_id"):
            await leitor_pdf.save_to_library()
            where = leitor_pdf.location()
        if not where:
            return SkillResult(ok=False, speech="Abra um livro primeiro, senhor.")
        page = pagina or where["pagina"]
        quote = where["trecho"] if page == where["pagina"] else ""
        mark = await asyncio.to_thread(lib.add_mark, where["livro_id"], page, quote, rotulo)
    except (leitor_pdf.PdfError, lib.LibraryError) as err:
        return SkillResult(ok=False, speech=str(err))
    await ctx.broadcast({"type": "biblioteca_mudou", "livro_id": mark["livro_id"]})
    label = f" como {mark['rotulo']}" if mark["rotulo"] else ""
    return SkillResult(speech=f"Marquei a página {mark['pagina']} de {mark['nome']}{label}, senhor.")


@skill(
    name="marcacoes_pdf",
    title="ver as marcações",
    description="Lista as marcações feitas nos livros da biblioteca (de um livro, se ele disser qual).",
    permission=Permission.READ,
    timeout=8,
    triggers=[r"\b(?:minhas\s+marcacoes|(?:mostra|mostre|abre|abra|quais sao|quais)\s+(?:as\s+)?(?:minhas\s+)?marcacoes)\b"],
    params={"type": "object", "properties": {}},
    examples=["minhas marcações", "mostra as marcações do livro de RPG"],
)
async def marcacoes_pdf(ctx: SkillContext) -> SkillResult:
    from modules import biblioteca_pdf as lib

    book = await asyncio.to_thread(lib.find_book, ctx.norm or ctx.message)
    items = await asyncio.to_thread(lib.marks, book["id"] if book else None)
    await ctx.broadcast({"type": "biblioteca_abrir", "aba": "marcacoes", "livro_id": book["id"] if book else None})
    if not items:
        return SkillResult(speech="Ainda não há marcações, senhor. Com um livro aberto, diga marca isso.")
    rows = [{"label": f"{m['nome']} · p. {m['pagina']}", "value": m["rotulo"] or (m["trecho"][:60] or "—")} for m in items[:8]]
    return SkillResult(speech=("Há uma marcação. Está na tela, senhor." if len(items) == 1 else f"São {len(items)} marcações. Estão na tela, senhor."),
                       cards=[{"type": "skill", "data": {"tag": "MARCAÇÕES", "source": "biblioteca", "rows": rows}}])


# ----------------------------------------------------------------- criações

_CREATE_RX = re.compile(
    r"\b(?:cria|crie|criar|monta|monte|montar|desenvolve|desenvolva|gera|gere|inventa|invente|faz|faca|elabora|elabore)\b"
    r".*\b(?:com base|baseado|baseada|a partir|usando|seguindo|pelas regras|segundo)\b.*\b(?:livro|pdf|documento|apostila|manual|regras)\b")


def _parse_create(norm: str, original: str) -> Optional[dict]:
    if not _CREATE_RX.search(norm) or not _has_books():
        return None
    return {"pedido": original.strip()}


async def _agent(ctx: SkillContext, status: str, text: str) -> None:
    await ctx.broadcast({"type": "agent", "agent": "biblioteca", "label": "CRIAÇÕES", "icon": "✦", "status": status, "text": text})


def _remember(creation: dict) -> None:
    _last["criacao"] = creation["id"]
    _last["criacao_em"] = time.time()


@skill(
    name="livro_criar",
    title="criar com base no livro",
    description="Cria algo (personagem, missão, cidade, item, plano…) com base num livro/PDF da biblioteca.",
    permission=Permission.ACTION,
    timeout=100,
    llm=False,
    parse=_parse_create,
    params={"type": "object", "required": ["pedido"], "properties": {"pedido": {"type": "string"}}},
    examples=["cria um personagem com base no livro de RPG"],
)
async def livro_criar(ctx: SkillContext, pedido: str) -> SkillResult:
    from modules import biblioteca_pdf as lib
    from modules import leitor_pdf

    try:
        book_id, note = await _resolve_book(pedido)
        if book_id is None:
            return SkillResult(ok=False, speech="Com base em qual livro, senhor? Diga o nome dele.")
        await _agent(ctx, "working", "Lendo as regras do livro e montando…")
        creation = await asyncio.to_thread(lib.create, pedido, book_id)
    except (leitor_pdf.PdfError, lib.LibraryError) as err:
        await _agent(ctx, "error", str(err))
        return SkillResult(ok=False, speech=str(err))
    _remember(creation)
    ver = lib.current(creation)
    await _agent(ctx, "done", ver["titulo"])
    await ctx.broadcast({"type": "pdf_criacao", "criacao": creation})
    return SkillResult(speech=f"{note}Pronto, senhor. Criei {ver['titulo']}. {ver['resumo']} Está na tela; "
                              "peça mudanças quando quiser.".replace("  ", " "))


_CHANGE_RX = re.compile(
    r"\b(?:melhora|melhore|muda|mude|troca|troque|deixa|deixe|adiciona|adicione|acrescenta|acrescente|coloca|coloque|"
    r"aumenta|aumente|diminui|diminua|reescreve|reescreva|ajusta|ajuste|refaz|refaca|da|de|tira|tire)\b.*"
    r"\b(?:personagem|ficha|criacao|historia|classe|raca|nome|atributos?|habilidades?|equipamentos?|missao|cidade|item|"
    r"aventura|vilao|heroi|ele|ela|dele|dela|plano)\b")
_BACK_RX = re.compile(r"\b(?:volta|volte|voltar)\s+(?:para\s+|pra\s+)?(?:a\s+)?versao\s+(?:anterior|(?P<n>\d{1,2}))\b")


def _parse_change(norm: str, original: str) -> Optional[dict]:
    if not _last["criacao"] or time.time() - _last["criacao_em"] > RECENT_CREATION_S:
        return None
    m = _BACK_RX.search(norm)
    if m:
        return {"pedido": "", "versao": int(m.group("n")) if m.group("n") else 0}
    if _CHANGE_RX.search(norm):
        return {"pedido": original.strip()}
    return None


@skill(
    name="criacao_mudar",
    title="mudar a criação",
    description="Melhora ou muda a última criação feita com base num livro (gera uma versão nova; as antigas ficam).",
    permission=Permission.ACTION,
    timeout=100,
    llm=False,
    parse=_parse_change,
    params={"type": "object", "properties": {"pedido": {"type": "string"}, "versao": {"type": "integer", "minimum": 0}},
            "required": ["pedido"]},
    examples=["melhora o personagem", "muda a classe para mago", "volta para a versão anterior"],
)
async def criacao_mudar(ctx: SkillContext, pedido: str, versao: Optional[int] = None) -> SkillResult:
    from modules import biblioteca_pdf as lib

    cid = _last["criacao"]
    try:
        if versao is not None and not pedido:
            creation = await asyncio.to_thread(lib.get_creation, cid)
            if not creation:
                return SkillResult(ok=False, speech="Não achei a criação, senhor.")
            index = versao - 1 if versao else max(0, creation.get("atual", 0) - 1)
            creation = await asyncio.to_thread(lib.set_version, cid, index)
            speech = f"Voltei para a versão {index + 1}, senhor."
        else:
            await _agent(ctx, "working", "Aplicando a mudança…")
            creation = await asyncio.to_thread(lib.improve, cid, pedido)
            ver = lib.current(creation)
            await _agent(ctx, "done", ver["titulo"])
            speech = f"Feito, senhor. Esta é a versão {len(creation['versoes'])} de {ver['titulo']}. As anteriores continuam guardadas."
    except lib.LibraryError as err:
        await _agent(ctx, "error", str(err))
        return SkillResult(ok=False, speech=str(err))
    _remember(creation)
    await ctx.broadcast({"type": "pdf_criacao", "criacao": creation})
    return SkillResult(speech=speech)


@skill(
    name="criacoes_listar",
    title="ver as criações",
    description="Mostra as criações feitas com base nos livros (personagens, missões…), com as versões.",
    permission=Permission.READ,
    timeout=8,
    triggers=[r"\b(?:minhas\s+criacoes|(?:mostra|mostre|abre|abra|quais sao|quais)\s+(?:as\s+)?(?:minhas\s+)?criacoes)\b"],
    params={"type": "object", "properties": {}},
    examples=["minhas criações"],
)
async def criacoes_listar(ctx: SkillContext) -> SkillResult:
    from modules import biblioteca_pdf as lib

    items = await asyncio.to_thread(lib.creations)
    if not items:
        return SkillResult(speech="Ainda não há criações, senhor. Diga, por exemplo, cria um personagem com base no livro.")
    _remember(items[0])
    await ctx.broadcast({"type": "pdf_criacao", "criacao": items[0], "lista": True})
    head = "Há uma criação: " if len(items) == 1 else f"São {len(items)} criações. A mais recente é "
    return SkillResult(speech=f"{head}{lib.current(items[0])['titulo']}. Estão na tela, senhor.")
