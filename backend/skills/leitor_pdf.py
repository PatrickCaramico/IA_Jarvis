"""V9.6.2: leitor de PDF por voz. O PDF é anexado na conversa (📄 na central e no Modo Desk); ver modules/leitor_pdf.py.

Com um PDF aberto:
- "lê o PDF", "lê pra mim", "continua lendo"          -> lê em voz alta de onde parou
- "para de ler", "pausa a leitura"                    -> para (a posição fica guardada)
- "lê a página 5", "vai para a página cinco"          -> lê a partir daquela página
- "próxima página", "página anterior"
- "resume esse PDF", "do que fala o documento?"       -> a IA chama `pdf_conteudo` e responde com o texto dele
Sem PDF aberto, as frases seguem o caminho normal (nada é capturado).
"""
from __future__ import annotations

import re
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill

_NUMS = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8,
         "nove": 9, "dez": 10, "onze": 11, "doze": 12, "treze": 13, "quatorze": 14, "catorze": 14, "quinze": 15,
         "dezesseis": 16, "dezessete": 17, "dezoito": 18, "dezenove": 19, "vinte": 20, "primeira": 1}
_NUM = r"(?P<n>\d{1,3}|" + "|".join(sorted(_NUMS, key=len, reverse=True)) + r")"
_DOC = r"(?:o |esse |este |meu |do |da )?(?:pdf|documento|arquivo|texto)"

_PATTERNS = [
    (re.compile(r"\b(?:para|pare|parar|pausa|pause|pausar|interrompe|interrompa)\s+(?:de\s+ler|a\s+leitura|o\s+pdf|de\s+ler\s+" + _DOC + r")\b"), "parar"),
    (re.compile(r"\b(?:le|leia|ler|vai|va|pula|pule|volta|volte)\s+(?:para\s+|pra\s+|a\s+)?(?:a\s+)?pagina\s+(?:numero\s+)?" + _NUM + r"\b"), "pagina"),
    (re.compile(r"\b(?:proxima|pula a|pule a|passa a|passa para a|vai para a)\s+pagina\b|\bpagina seguinte\b"), "proxima"),
    (re.compile(r"\bpagina anterior\b|\b(?:volta|volte)\s+(?:uma|a)\s+pagina\b"), "anterior"),
    (re.compile(r"\b(?:continua|continue|continuar|retoma|retome|segue|siga)\s+(?:a\s+)?(?:ler|lendo|leitura)\b"), "ler"),
    (re.compile(r"\b(?:le|leia|ler|pode ler|comeca a ler|comece a ler|leia de novo|le de novo)\s+" + _DOC + r"\b"), "ler"),
    (re.compile(r"\b(?:le|leia)\s+(?:isso\s+|ele\s+)?(?:pra|para)\s+mim\b"), "ler"),
]


def _number(word: str) -> Optional[int]:
    return int(word) if word.isdigit() else _NUMS.get(word)


def _parse(norm: str, _original: str) -> Optional[dict]:
    from modules import leitor_pdf

    if not leitor_pdf.is_open():
        return None
    for rx, acao in _PATTERNS:
        m = rx.search(norm)
        if m:
            out: dict = {"acao": acao}
            if acao == "pagina":
                n = _number(m.group("n"))
                if n is None:
                    return None
                out["pagina"] = n
            return out
    return None


@skill(
    name="leitor_pdf",
    title="ler o PDF",
    description=("Controla a leitura em voz alta do PDF que o usuário anexou na conversa: ler/continuar (acao ler), "
                 "parar (acao parar), ir para uma página (acao pagina, com pagina), próxima ou anterior. Só funciona "
                 "com um PDF aberto. Para resumir ou responder sobre o conteúdo, use pdf_conteudo."),
    permission=Permission.ACTION,
    allow_remote=True,
    timeout=8,
    parse=_parse,
    params={"type": "object", "required": ["acao"], "properties": {
        "acao": {"type": "string", "enum": ["ler", "parar", "pagina", "proxima", "anterior"]},
        "pagina": {"type": "integer", "minimum": 1}}},
    examples=["lê o PDF", "para de ler", "lê a página 5", "próxima página"],
)
async def leitor_pdf_skill(ctx: SkillContext, acao: str, pagina: Optional[int] = None) -> SkillResult:
    from modules import leitor_pdf

    if not leitor_pdf.is_open():
        return SkillResult(ok=False, speech="Nenhum PDF aberto, senhor. Anexe um pelo botão de documento da conversa.")
    try:
        if acao == "parar":
            await leitor_pdf.stop()
            st = leitor_pdf.state()
            return SkillResult(speech=f"Leitura pausada na página {st['pagina']}, senhor. Diga continua lendo quando quiser.")
        if acao == "pagina":
            if pagina is None:
                return SkillResult(ok=False, speech="Qual página, senhor?")
            await leitor_pdf.read(pagina)
            return SkillResult(speech=f"Página {pagina}, senhor.")
        if acao in ("proxima", "anterior"):
            st = await leitor_pdf.next_page(1 if acao == "proxima" else -1)
            return SkillResult(speech=f"Página {st['pagina']}, senhor.")
        st = await leitor_pdf.read()
        return SkillResult(speech=f"Lendo {st['nome']}, senhor.")
    except leitor_pdf.PdfError as err:
        return SkillResult(ok=False, speech=str(err))


@skill(
    name="pdf_conteudo",
    title="consultar o PDF",
    description=("Devolve o texto do PDF que o usuário anexou na conversa (nome, número de páginas e o texto, com a "
                 "página de cada trecho). Use para resumir o documento ou responder perguntas sobre ele."),
    permission=Permission.READ,
    timeout=5,
    params={"type": "object", "properties": {}},
    examples=["resume esse PDF", "do que fala o documento?"],
)
def pdf_conteudo(ctx: SkillContext) -> SkillResult:
    from modules import leitor_pdf

    if not leitor_pdf.is_open():
        return SkillResult(ok=False, speech="Nenhum PDF aberto, senhor. Anexe um pelo botão de documento da conversa.")
    st = leitor_pdf.state()
    text = leitor_pdf.summary_text()
    if not text:
        return SkillResult(ok=False, speech="Esse PDF não tem texto que eu consiga ler, senhor. Parece feito só de imagens.")
    return SkillResult(data={"nome": st["nome"], "paginas": st["paginas"], "texto": text})
