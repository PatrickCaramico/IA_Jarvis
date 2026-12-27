"""V9.6.6: escolhe quais Skills vão para a IA em cada pedido.

Antes iam todas (190, uns 60 mil caracteres com os parâmetros) em toda pergunta. A OpenAI aceita no máximo 128 funções: recusava, e o
pedido era refeito sem nenhuma (duas chamadas e nenhuma skill). No Groq e no Gemini eram milhares de tokens a mais.

A conta é local e rápida, sem IA: as palavras da frase contra o nome, o título, os exemplos e a descrição de cada
skill. Palavra rara no catálogo ("despensa") vale mais que palavra comum ("abre"). Vão, nesta ordem:
1. as pedidas pelo nome ("pausar timer", "modo_leve") ou pelo título: sempre;
2. o grupo fixo (`sempre=True` no @skill): sempre;
3. as de maior nota, até completar LIMITE.
Sem nenhuma palavra em comum, vai só o grupo fixo.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache

from core.skills.base import Skill

LIMITE = 20  # skills por pedido
TETO = 128  # o máximo de funções que a OpenAI aceita: nunca passa disto, nem com muitas pedidas pelo nome

_PESO_NOME, _PESO_TITULO, _PESO_EXEMPLO, _PESO_DESCRICAO = 3.0, 3.0, 2.0, 1.0

# Palavras que aparecem em qualquer frase e não dizem qual é o assunto
_VAZIAS = frozenset(
    "a o as os um uma uns umas de do da dos das em no na nos nas num numa ao aos por pelo pela pelos pelas para pra pro "
    "pras pros com sem e ou mas se que qual quais quem quando onde como quanto quanta quantos quantas porque eu tu ele "
    "ela eles elas voce voces me te lhe nos mim meu minha meus minhas seu sua seus suas isso isto esse essa esses essas "
    "este esta estes estas aquilo aquele aquela la ai aqui ja so nao sim mais muito tambem entao ate ser sou era foi "
    "sao estou estava estao to ta tem tenho ter tinha ha vai vou ir pode posso quero queria favor jarvis senhor "
    "usuario use sobre algo coisa ex".split())

# Terminações tiradas para "organiza", "organizar" e "organizando" virarem a mesma palavra (da maior para a menor)
_FINAIS = ("ando", "endo", "indo", "ar", "er", "ir", "ou", "ei", "am", "em", "a", "e", "i", "o")


def _norm(texto: str) -> str:
    from modules.quick_replies import _norm as norm

    return norm(texto or "")


def _raiz(palavra: str) -> str:
    """A palavra sem plural e sem a terminação do verbo: "janelas" -> "janel", "desligue" -> "deslig"."""
    if palavra.isdigit():
        return palavra
    if len(palavra) > 4 and palavra.endswith("oes"):
        palavra = palavra[:-3] + "ao"
    elif len(palavra) > 3 and palavra.endswith("s"):
        palavra = palavra[:-1]
    for fim in _FINAIS:
        if palavra.endswith(fim) and len(palavra) - len(fim) >= 3:
            palavra = palavra[:-len(fim)]
            break
    if len(palavra) > 3 and palavra.endswith(("gu", "qu")):  # ligue/liga, toque/toca
        palavra = palavra[:-2] + ("g" if palavra.endswith("gu") else "c")
    return palavra


def _raizes(texto: str) -> set[str]:
    return {_raiz(p) for p in _norm(texto).split() if p not in _VAZIAS and (len(p) > 1 and not p.isdigit())}


@lru_cache(maxsize=1024)
def _pesos(name: str, title: str, description: str, examples: tuple[str, ...]) -> dict[str, float]:
    """Cada palavra da skill com o peso do melhor lugar em que ela aparece."""
    pesos: dict[str, float] = {}
    for texto, peso in ((description, _PESO_DESCRICAO), (" ".join(examples), _PESO_EXEMPLO), (title, _PESO_TITULO),
                        (name, _PESO_NOME)):
        for raiz in _raizes(texto):
            pesos[raiz] = max(peso, pesos.get(raiz, 0.0))
    return pesos


def _da_skill(sk: Skill) -> dict[str, float]:
    return _pesos(sk.name, sk.title, sk.description, tuple(sk.examples))


def pontuar(frase: str, skills: list[Skill]) -> dict[str, float]:
    """A nota de cada skill para a frase (só as que têm alguma palavra em comum)."""
    palavras = _raizes(frase)
    if not palavras:
        return {}
    pesos = {s.name: _da_skill(s) for s in skills}
    em_quantas = Counter(raiz for p in pesos.values() for raiz in p)
    notas = {}
    for nome, p in pesos.items():
        nota = sum(p[r] * math.log(1 + len(skills) / em_quantas[r]) for r in palavras if r in p)
        if nota > 0:
            notas[nome] = nota
    return notas


def pedida_pelo_nome(frase: str, sk: Skill) -> bool:
    norm = _norm(frase)
    return any(alvo and re.search(rf"\b{re.escape(alvo)}\b", norm) for alvo in (_norm(sk.name), _norm(sk.title)))


def escolher(frase: str, skills: list[Skill]) -> list[Skill]:
    """As Skills que vão para a IA neste pedido, da mais para a menos provável."""
    notas = pontuar(frase, skills)
    por_nota = sorted(skills, key=lambda s: (-notas.get(s.name, 0.0), s.name))
    pelo_nome = [s for s in por_nota if pedida_pelo_nome(frase, s)]
    obrigatorias = pelo_nome + [s for s in por_nota if s.sempre and s not in pelo_nome]
    nomes = {s.name for s in obrigatorias}
    vagas = max(0, LIMITE - len(obrigatorias))
    outras = [s for s in por_nota if s.name in notas and s.name not in nomes][:vagas]
    return (pelo_nome + outras + obrigatorias[len(pelo_nome):])[:TETO]
