"""V9.6.3: resposta curta por padrão. A resposta inteira fica na tela; a voz fala o começo e avisa que o resto está lá.

Antes, uma resposta longa da IA era lida inteira, mesmo com o texto na central. Quem pede detalhe ("detalha", "explica
melhor", "passo a passo", uma receita, uma história) ouve tudo.
"""
from __future__ import annotations

import re

from core.early_voice import _END, _NOT_END, _clean

LIMITE = 320  # caracteres falados: umas 3 frases, perto de 20 s
_DETALHE = re.compile(
    r"\b(?:detalh\w+|aprofund\w+|expli(?:ca|que)\s+(?:melhor|mais|tudo|direito)|passo\s+a\s+passo|complet[oa]|por\s+extenso"
    r"|na\s+integra|(?:conta|conte|cria|crie|escreve|inventa)\s+(?:uma?\s+)?(?:historia|poema|piada|conto)|receita|le\s+tudo)\b")


def pede_detalhe(norm: str) -> bool:
    return bool(_DETALHE.search(norm or ""))


def resumir(texto: str, na_tela: bool = True) -> str:
    """O que a voz fala: as primeiras frases inteiras até LIMITE e o aviso. Texto curto sai como veio."""
    limpo = _clean(texto)
    if len(limpo) <= LIMITE + 80:  # sobra pequena: cortar daria mais trabalho do que ouvir o fim
        return texto
    fim = 0
    for m in _END.finditer(limpo):
        if _NOT_END.search(limpo[:m.start()]):
            continue
        if m.end() > LIMITE and fim:
            break
        fim = m.end()
        if fim >= LIMITE:
            break
    if not fim or fim > LIMITE * 2:
        return texto  # uma frase só, enorme: melhor inteira do que cortada no meio
    from modules import phrases

    return f"{limpo[:fim]} {phrases.frase('resto_tela') if na_tela else 'Se quiser o resto, diga pode detalhar.'}"
