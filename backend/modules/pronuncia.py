"""V9.6.1: como o JARVIS PRONUNCIA siglas (só na voz; a tela continua mostrando o texto original).

Antes a voz lia "IA" como a palavra "ia" (do verbo ir), "PC" como "pc" engolido e "CPU" de jeitos estranhos,
principalmente no briefing (as manchetes vêm cheias de siglas). Aqui fica uma tabela fácil de ampliar: a sigla
em MAIÚSCULAS e como ela deve soar. Só a forma em maiúsculas é trocada, e só como palavra inteira, então "ia",
"dia", "via", "Ia chover" e "OpenAI" ficam como estão. O plural com "s" minúsculo ("IAs", "PCs") também vale.
"""

from __future__ import annotations

import re

# Sigla (sempre em maiúsculas) -> como a voz deve ler. Para ampliar, é só acrescentar uma linha.
# Siglas que a voz já lê bem como palavra (ONU, SUS, RAM, Detran) não entram.
SIGLAS: dict[str, str] = {
    "IA": "I.A",
    "PC": "P.C",
    "CPU": "C.P.U",
    "GPU": "G.P.U",
    "USB": "U.S.B",
    "API": "A.P.I",
    "SSD": "S.S.D",
    "HD": "H.D",
    "TI": "T.I",
    "TV": "T.V",
    "CEO": "C.E.O",
    "EUA": "E.U.A",
    "STF": "S.T.F",
    "STJ": "S.T.J",
    "PIB": "P.I.B",
    "INSS": "I.N.S.S",
    "FGTS": "F.G.T.S",
    "IBGE": "I.B.G.E",
    "IPTU": "I.P.T.U",
    "IPVA": "I.P.V.A",
    "CPF": "C.P.F",
    "CNPJ": "C.N.P.J",
    "PF": "P.F",
    "PM": "P.M",
}

# Letra (com acento) ou dígito colado à sigla = faz parte de outra palavra; aí não troca.
_LETRA = r"0-9A-Za-zÀ-ÖØ-öø-ÿ"


def _compilar(tabela: dict[str, str]) -> re.Pattern:
    # As mais longas primeiro, para "CPU" não ser lida como "C" + "PU" se um dia houver uma sigla prefixo.
    nomes = sorted(tabela, key=len, reverse=True)
    alternativas = "|".join(re.escape(n) for n in nomes)
    # Sem re.IGNORECASE de propósito: "ia" e "Ia" (verbo) nunca são siglas.
    return re.compile(rf"(?<![{_LETRA}.])({alternativas})(s?)(?![{_LETRA}])")


_PADRAO = _compilar(SIGLAS)


def _trocar(m: re.Match) -> str:
    falada = SIGLAS[m.group(1)]
    return falada + m.group(2)


def para_fala(texto: str) -> str:
    """Troca as siglas da tabela pela forma falada. Texto sem sigla volta igual."""
    if not texto:
        return texto
    return _PADRAO.sub(_trocar, texto)
