"""Datas especiais (V9.6.5): "marca 10 de maio como data especial: formatura". Voltam todo ano no calendário e na pergunta da manhã.

São só do dono (`so_dono`): com visita, no Modo Família ou pelo celular, recusa sem dizer nada. O nome aparece na tela, nunca na voz,
e a frase não fica no registro, no histórico de ações nem na conversa."""
from __future__ import annotations

import re
from datetime import date
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill
from modules import datas_especiais as de
from modules.quick_replies import _norm

_J = r"^(?:jarvis\s+)?"
_MARCA = re.compile(r"^(?:jarvis,?\s+)?(?:marca|marcar|marque|anota|guarda)\s+(?:o\s+dia\s+)?(?P<d>hoje|amanh[ãa]|\d{1,2}\s+de\s+[a-zç]+|\d{1,2}/\d{1,2})\s+como\s+"
                    r"(?:uma\s+)?data\s+(?:especial|importante)(?:\s*[:,-]\s*|\s+)?(?P<n>.*)$", re.I)
_TIRA = re.compile(_J + r"(?:desmarca|desmarcar|apaga|tira|remove)\s+(?:a\s+)?data\s+(?:especial|importante)\s+(?:d[aeo]\s+)?(?P<n>.+)$")


def _parse_marcar(_norm_: str, original: str) -> Optional[dict]:
    m = _MARCA.match((original or "").strip())
    if not m:
        return None
    from skills.datas import parse_date

    achou = parse_date(_norm(m.group("d")) if "/" not in m.group("d") else m.group("d"))
    return {"data": achou[0].isoformat(), "nome": m.group("n").strip(" .!")[:de.NOME_MAX]} if achou else None


@skill(
    name="data_especial_marcar",
    title="marcar uma data especial",
    description="Marca uma data que volta todo ano (formatura, casamento), para o calendário e a pergunta da manhã.",
    permission=Permission.ACTION,
    timeout=5,
    llm=False,
    so_dono=True,
    parse=_parse_marcar,
    params={"type": "object", "properties": {"data": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}, "nome": {"type": "string", "maxLength": de.NOME_MAX}},
            "required": ["data"]},
    examples=["marca 10 de maio como data especial: formatura"],
)
def data_especial_marcar(ctx: SkillContext, data: str, nome: str = "") -> SkillResult:
    try:
        item = de.marcar(date.fromisoformat(data), nome)
    except ValueError:
        return SkillResult(ok=False, speech="Não consegui marcar essa data, senhor. Nada mudou.")
    return SkillResult(speech=f"Marcado, senhor: dia {data[8:10]}/{data[5:7]}. Lembro todo ano.",
                       cards=[_cartao([item])])


@skill(
    name="data_especial_listar",
    title="ver as datas especiais",
    description="Mostra as datas especiais que o usuário marcou.",
    permission=Permission.READ,
    timeout=5,
    llm=False,
    so_dono=True,
    triggers=[_J + r"(?:quais\s+(?:sao\s+)?|mostra\s+|lista\s+)(?:as\s+)?(?:minhas\s+)?datas\s+(?:especiais|importantes|marcadas)$"],
    examples=["quais são minhas datas especiais?"],
)
def data_especial_listar(ctx: SkillContext) -> SkillResult:
    lista = sorted(de.marcadas(), key=lambda x: x["md"])
    if not lista:
        return SkillResult(speech="Nenhuma data marcada ainda, senhor. Diga, por exemplo: marca 10 de maio como data especial, formatura.")
    return SkillResult(speech=f"{len(lista)} {'data marcada' if len(lista) == 1 else 'datas marcadas'}, senhor. Está na tela.",
                       cards=[_cartao(lista)])


def _cartao(lista: list[dict]) -> dict:
    linhas = [{"label": f"{x['md'][3:]}/{x['md'][:2]}", "value": x["nome"]} for x in lista]
    return {"type": "skill", "data": {"tag": "DATAS ESPECIAIS", "source": "marcadas pelo senhor", "rows": linhas}}


def _parse_tirar(norm: str, _original: str) -> Optional[dict]:
    m = _TIRA.match(norm)
    achada = _achar(m.group("n")) if m else None
    return {"nome": achada["nome"]} if achada else None


def _achar(nome: str) -> Optional[dict]:
    alvo = _norm(nome)
    return next((x for x in de.marcadas() if _norm(x["nome"]) == alvo), None) or next((x for x in de.marcadas() if alvo in _norm(x["nome"])), None)


@skill(
    name="data_especial_tirar",
    title="desmarcar uma data especial",
    description="Tira uma data especial marcada pelo usuário.",
    permission=Permission.CRITICAL,
    timeout=5,
    llm=False,
    so_dono=True,
    parse=_parse_tirar,
    params={"type": "object", "properties": {"nome": {"type": "string", "maxLength": de.NOME_MAX}}, "required": ["nome"]},
    confirm_text=lambda args: _pergunta(_achar(str(args.get("nome") or ""))),
    examples=["desmarca a data especial formatura"],
)
def data_especial_tirar(ctx: SkillContext, nome: str) -> SkillResult:
    x = _achar(nome)
    if not x or not de.desmarcar(x["id"]):
        return SkillResult(ok=False, speech="Não achei essa data entre as marcadas, senhor.")
    return SkillResult(speech="Tirei essa data das datas especiais, senhor.")


def _pergunta(x: Optional[dict]) -> str:
    dia = f"a data de {x['md'][3:]}/{x['md'][:2]}" if x else "essa data"
    return f"Tiro {dia} das datas especiais, senhor? Diga sim para confirmar."
