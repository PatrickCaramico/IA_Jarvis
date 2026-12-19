"""Cozinha mão na massa (V9.6.3, Fase B do roadmap de 17/12).

Os timers com nome ("timer de 10 minutos pro arroz", "quanto falta pro arroz?") e a conversão de volume ("2 xícaras em
ml") já existiam (modules/tools.py e skills/dia_a_dia.py). Aqui entra o que faltava:
- conversão por ingrediente: "2 xícaras de farinha em gramas", "quantas gramas tem 1 xícara de açúcar",
  "100 gramas de manteiga em colheres";
- modo receita guiado: "me ensina a fazer bolo de cenoura" (a IA monta os passos), depois "próximo passo",
  "repete", "passo anterior", "quais os ingredientes?" e "termina a receita". A receita fica só na memória do
  backend, por 3 horas: é coisa do momento.
"""
from __future__ import annotations

import logging
import re
import time
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill

log = logging.getLogger("jarvis.skills.cozinha")

# gramas por xícara (240 ml), valores de cozinha caseira
DENSIDADE = {
    "farinha de trigo": 120, "farinha": 120, "trigo": 120, "acucar": 180, "acucar mascavo": 150, "acucar refinado": 180,
    "acucar de confeiteiro": 120, "arroz": 185, "aveia": 80, "manteiga": 225, "margarina": 225, "chocolate em po": 90,
    "cacau": 90, "cacau em po": 90, "achocolatado": 90, "amido de milho": 120, "maisena": 120, "fuba": 120,
    "polvilho": 150, "leite em po": 100, "coco ralado": 80, "queijo ralado": 90, "farinha de rosca": 120,
    "farinha de mandioca": 150, "mel": 340, "oleo": 210, "leite": 240, "agua": 240, "creme de leite": 240,
    "feijao": 190, "granola": 110, "nozes": 110, "amendoim": 140, "uva passa": 150,
}
MEDIDA_ML = {"xicara": 240, "xicaras": 240, "colher de sopa": 15, "colheres de sopa": 15, "colher de cha": 5,
             "colheres de cha": 5, "copo": 240, "copos": 240}
RECEITA_TTL = 3 * 3600
_NUM = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "meia": 0.5, "meio": 0.5}
_receita: dict = {}


def _num(txt: str) -> Optional[float]:
    txt = txt.strip()
    if txt in _NUM:
        return float(_NUM[txt])
    m = re.fullmatch(r"(\d+)(?:[.,](\d+))?", txt)
    if m:
        return float(f"{m.group(1)}.{m.group(2) or 0}")
    m = re.fullmatch(r"(\d+)\s+(\d+)", txt)  # "1/2" chega normalizado como "1 2"
    if m and int(m.group(2)):
        return int(m.group(1)) / int(m.group(2))
    return None


def _ingrediente(txt: str) -> Optional[str]:
    t = re.sub(r"^(?:de|do|da)\s+", "", txt.strip())
    for nome in sorted(DENSIDADE, key=len, reverse=True):
        if re.search(rf"\b{nome}\b", t):
            return nome
    return None


def _fmt(v: float) -> str:
    if v >= 10:
        return str(int(round(v)))
    s = f"{v:.1f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")


_MEDIDA = r"(?P<medida>xicaras?|colher(?:es)?\s+de\s+(?:sopa|cha)|copos?)"
_CONV = [
    re.compile(rf"^(?:jarvis\s+)?(?:quanto\s+e|quantos?\s+gramas?\s+(?:tem|da|e)|converte|converter)?\s*"
               rf"(?P<qtd>\d+(?:[.,]\d+)?|\d+\s+\d+|um|uma|duas|dois|tres|meia|meio)\s+{_MEDIDA}\s+(?P<ing>(?:de\s+)?.+?)"
               rf"\s+(?:em|para|pra)\s+(?:gramas?|g)$"),
    re.compile(rf"^(?:jarvis\s+)?quant[ao]s?\s+gramas?\s+(?:tem|da|dao|e|sao)\s+"
               rf"(?P<qtd>\d+(?:[.,]\d+)?|\d+\s+\d+|um|uma|duas|dois|tres|meia|meio)\s+{_MEDIDA}\s+(?P<ing>(?:de\s+)?.+)$"),
    re.compile(rf"^(?:jarvis\s+)?(?:quanto\s+e|converte|converter)?\s*(?P<gramas>\d+(?:[.,]\d+)?)\s+(?:gramas?|g)\s+"
               rf"(?P<ing>(?:de\s+)?.+?)\s+(?:em|para|pra)\s+{_MEDIDA}$"),
]


def parse_conversao(norm: str, original: str) -> Optional[dict]:
    for i, rx in enumerate(_CONV):
        m = rx.match(norm)
        if not m:
            continue
        ing = _ingrediente(m.group("ing"))
        if not ing:
            return None  # ingrediente desconhecido: o conversor de volume ou a IA respondem
        medida = re.sub(r"\s+", " ", m.group("medida"))
        if i < 2:
            qtd = _num(m.group("qtd"))
            return {"ingrediente": ing, "medida": medida, "quantidade": qtd, "para": "gramas"} if qtd else None
        return {"ingrediente": ing, "medida": medida, "quantidade": float(m.group("gramas").replace(",", ".")),
                "para": "medida"}
    return None


def converter(ingrediente: str, medida: str, quantidade: float, para: str) -> tuple[float, str]:
    g_por_ml = DENSIDADE[ingrediente] / 240
    ml = MEDIDA_ML.get(medida, MEDIDA_ML.get(medida.rstrip("s"), 240))
    if para == "gramas":
        return quantidade * ml * g_por_ml, "gramas"
    return quantidade / (ml * g_por_ml), medida


_ACENTO = {"acucar": "açúcar", "fuba": "fubá", "feijao": "feijão", "oleo": "óleo", "agua": "água", "po": "pó",
           "maisena": "maisena", "cha": "chá", "xicara": "xícara", "xicaras": "xícaras"}


def _falar(txt: str) -> str:
    return " ".join(_ACENTO.get(w, w) for w in txt.split())


@skill(
    name="cozinha_converter",
    title="converter medida de ingrediente",
    description="Converte xícaras, colheres e copos de um ingrediente (farinha, açúcar, manteiga, arroz...) em gramas, "
                "e gramas em xícaras ou colheres.",
    permission=Permission.READ,
    timeout=3,
    parse=parse_conversao,
    params={"type": "object", "properties": {
        "ingrediente": {"type": "string", "enum": sorted(DENSIDADE)},
        "medida": {"type": "string"}, "quantidade": {"type": "number", "minimum": 0},
        "para": {"type": "string", "enum": ["gramas", "medida"]}},
        "required": ["ingrediente", "medida", "quantidade", "para"]},
    examples=["2 xícaras de farinha em gramas", "quantas gramas tem 1 xícara de açúcar", "100 gramas de manteiga em colheres de sopa"],
)
def cozinha_converter(ctx: SkillContext, ingrediente: str, medida: str, quantidade: float, para: str) -> SkillResult:
    valor, unidade = converter(ingrediente, medida, quantidade, para)
    ing = _falar(ingrediente)
    if para == "gramas":
        fala = f"{_fmt(quantidade)} {_falar(medida)} de {ing} dá uns {_fmt(valor)} gramas, senhor."
    else:
        fala = f"{_fmt(quantidade)} gramas de {ing} dá umas {_fmt(valor)} {_falar(unidade)}, senhor."
    return SkillResult(speech=fala + " É uma medida caseira, aproximada.")


# ------------------------------------------------------------------ modo receita
def _ativa() -> Optional[dict]:
    if _receita and time.time() - _receita.get("em", 0) < RECEITA_TTL:
        return _receita
    _receita.clear()
    return None


def receita_partes(texto: str) -> tuple[list[str], list[str]]:
    """Separa a resposta da IA em ingredientes e passos (linhas "INGREDIENTES:" e "1. ...")."""
    ingredientes, passos, parte = [], [], ""
    for linha in (texto or "").replace("*", "").splitlines():
        lin = linha.strip(" -•\t")
        if not lin:
            continue
        low = lin.lower()
        if low.startswith("ingredientes"):
            parte = "i"
            resto = lin.split(":", 1)[1].strip() if ":" in lin else ""
            ingredientes += [x.strip() for x in resto.split(";") if x.strip()]
            continue
        if low.startswith(("modo de preparo", "passos", "preparo")):
            parte = "p"
            continue
        m = re.match(r"^(\d{1,2})[.)-]\s*(.+)$", lin)
        if m:
            passos.append(m.group(2).strip())
        elif parte == "i":
            ingredientes += [x.strip() for x in lin.split(";") if x.strip()]
        elif parte == "p":
            passos.append(lin)
    return ingredientes[:20], passos[:15]


def _prompt_receita(prato: str) -> str:
    return (f"Receita caseira e simples de {prato}, em português do Brasil, para ser lida em voz alta passo a passo. "
            "Responda só neste formato, sem markdown:\nINGREDIENTES: item 1; item 2; item 3\nPASSOS:\n1. ...\n2. ...\n"
            "Cada passo com 1 ou 2 frases curtas e o tempo, quando houver (ex.: 'asse por 40 minutos'). No máximo 10 passos.")


def _passo_fala(r: dict) -> str:
    i, n = r["i"], len(r["passos"])
    fim = " Esse é o último. Quando terminar, diga \"termina a receita\"." if i == n - 1 else " Diga \"próximo passo\" quando quiser."
    tempo = re.search(r"\b(\d{1,3})\s+minutos?\b", r["passos"][i])
    dica = f" Se quiser, diga \"timer de {tempo.group(1)} minutos pro {r['prato']}\"." if tempo else ""
    return f"Passo {i + 1} de {n}: {r['passos'][i]}{fim}{dica}"


def _card(r: dict) -> dict:
    rows = [{"label": f"{k + 1}" + (" ▸" if k == r["i"] else ""), "value": p} for k, p in enumerate(r["passos"])]
    return {"type": "skill", "data": {"tag": f"RECEITA · {r['prato'].upper()}"[:60],
                                      "source": f"passo {r['i'] + 1} de {len(r['passos'])}",
                                      "rows": ([{"label": "Ingredientes", "value": "; ".join(r["ingredientes"])}]
                                               if r["ingredientes"] else []) + rows}}


@skill(
    name="receita_comecar",
    title="começar uma receita guiada",
    description="Monta uma receita caseira passo a passo para o senhor cozinhar junto (próximo passo, repete, anterior).",
    permission=Permission.READ,
    timeout=45,
    # "me ensina a fazer um site" não é receita: só com "cozinhar", "preparar" ou a palavra "receita"
    triggers=[r"^(?:jarvis\s+)?(?:me\s+)?(?:ensina|ensine)(?:\s+a)?\s+(?:cozinhar|preparar)\s+(?:um\s+|uma\s+|o\s+|a\s+)?(?P<prato>.+)$",
              r"^(?:jarvis\s+)?(?:me\s+)?(?:ensina|ensine|passa|me\s+passa|me\s+da|me\s+de)\s+(?:a\s+)?receita\s+(?:de|do|da)\s+(?P<prato>.+)$",
              r"^(?:jarvis\s+)?(?:modo\s+receita|receita\s+guiada|receita\s+passo\s+a\s+passo)\s+(?:de|do|da)\s+(?P<prato>.+)$",
              r"^(?:jarvis\s+)?vamos\s+cozinhar\s+(?:um\s+|uma\s+|o\s+|a\s+)?(?P<prato>.+)$"],
    params={"type": "object", "properties": {"prato": {"type": "string", "maxLength": 60}}, "required": ["prato"]},
    llm=False,
    examples=["me ensina a receita de bolo de cenoura", "modo receita de strogonoff", "vamos cozinhar arroz"],
)
def receita_comecar(ctx: SkillContext, prato: str) -> SkillResult:
    from services import llm_orchestrator as llm

    prato = prato.strip(" ?.!")[:60]
    try:
        texto = llm.ask_text(_prompt_receita(prato), max_tokens=900)
    except Exception as exc:  # noqa: BLE001
        log.exception("Cozinha: a IA não montou a receita")
        return SkillResult(ok=False, speech=llm.friendly_error(exc))
    ingredientes, passos = receita_partes(texto)
    if len(passos) < 2:
        return SkillResult(ok=False, speech="Não consegui montar essa receita desta vez, senhor. Tente de novo.")
    _receita.clear()
    _receita.update({"prato": prato, "ingredientes": ingredientes, "passos": passos, "i": 0, "em": time.time()})
    ing = f" Vai precisar de: {'; '.join(ingredientes[:8])}." if ingredientes else ""
    return SkillResult(speech=f"Vamos lá, senhor: {prato}, em {len(passos)} passos.{ing} " + _passo_fala(_receita),
                       cards=[_card(_receita)])


_NAV = re.compile(r"^(?:jarvis\s+)?(?P<acao>proximo\s+passo|proximo|pode\s+seguir|feito|pronto|"
                  r"repete(?:\s+o\s+passo)?|repita|passo\s+anterior|volta\s+(?:um\s+)?passo|"
                  r"quais\s+(?:sao\s+)?os\s+ingredientes|(?:termina|encerra|finaliza)\s+a\s+receita)$")


def _parse_navegar(norm: str) -> Optional[dict]:
    """Só com receita em andamento: sem ela, "próximo" e "pronto" seguem para a música e o resto."""
    m = _NAV.match(norm)
    if not m or not _ativa():
        return None
    return {"acao": m.group("acao")}


@skill(
    name="receita_navegar",
    title="seguir a receita guiada",
    description="Avança, repete ou volta um passo da receita guiada, lê os ingredientes ou termina a receita.",
    permission=Permission.READ,
    timeout=3,
    parse=lambda norm, original: _parse_navegar(norm),
    params={"type": "object", "properties": {"acao": {"type": "string"}}, "required": ["acao"]},
    llm=False,
    examples=["próximo passo", "repete", "passo anterior", "quais os ingredientes?", "termina a receita"],
)
def receita_navegar(ctx: SkillContext, acao: str) -> SkillResult:  # noqa: C901
    r = _ativa()
    if not r:
        return SkillResult(ok=False, speech="Não há receita em andamento, senhor. Diga, por exemplo: "
                                            "\"me ensina a fazer bolo de cenoura\".")
    a = re.sub(r"\s+", " ", acao)
    r["em"] = time.time()
    if a.startswith(("termina", "encerra", "finaliza")):
        prato = r["prato"]
        _receita.clear()
        return SkillResult(speech=f"Receita encerrada, senhor. Bom apetite com o {prato}.")
    if "ingrediente" in a:
        return SkillResult(speech=("Ingredientes: " + "; ".join(r["ingredientes"]) + ".") if r["ingredientes"]
                           else "A receita não trouxe a lista de ingredientes, senhor.", cards=[_card(r)])
    if a.startswith(("repete", "repita")):
        return SkillResult(speech=_passo_fala(r), cards=[_card(r)])
    if "anterior" in a or a.startswith("volta"):
        if r["i"] == 0:
            return SkillResult(speech="Já estamos no primeiro passo, senhor. " + _passo_fala(r), cards=[_card(r)])
        r["i"] -= 1
        return SkillResult(speech=_passo_fala(r), cards=[_card(r)])
    if r["i"] >= len(r["passos"]) - 1:
        return SkillResult(speech="Esse era o último passo, senhor. Diga \"termina a receita\" para encerrar.",
                           cards=[_card(r)])
    r["i"] += 1
    return SkillResult(speech=_passo_fala(r), cards=[_card(r)])
