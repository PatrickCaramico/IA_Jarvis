"""V9.6.3 (autodiagnóstico): o último resultado de cada serviço que o JARVIS usa, anotado por quem usa.

Assim o diagnóstico sabe que a IA respondeu há 2 minutos sem gastar outra pergunta com ela. Só o tipo da falha é guardado:
o texto do erro pode ter chave ou pedido do senhor.
"""
from __future__ import annotations

import functools
import re
import time
from typing import Any, Optional

ESTADO: dict[str, dict[str, Any]] = {}

# (padrão no erro, motivo em português simples, o que fazer). O que não casar com nada é "não sei".
_MOTIVOS = (
    (r"\b429\b|quota|rate.?limit|resource.?exhausted|too many requests", "chegou no limite de uso", "Espere alguns minutos."),
    (r"\b40[13]\b|unauthorized|forbidden|invalid.{0,12}key|api.?key|permission.?denied|invalid_grant", "o acesso foi recusado",
     "Confira a conexão desse serviço nas Configurações."),
    (r"getaddrinfo|name.?resolution|nodename|network is unreachable|cannot connect|connect(?:ion)?.{0,12}(?:error|refused|reset|aborted)|"
     r"max retries|clientconnector", "não consegui conectar", "Confira a internet do PC."),
    (r"time.?out|timed out|demorou demais", "demorou demais para responder", "Tente de novo daqui a pouco."),
    (r"no space left|disk full|winerror 112", "o disco encheu", "Libere espaço no disco."),
    (r"permissionerror|winerror (?:5|32)\b|access is denied|acesso negado", "o Windows não deixou mexer no arquivo",
     "Veja se outro programa está usando o arquivo."),
    (r"\b50[0234]\b|service unavailable|overloaded|bad gateway", "o serviço está com problema do lado dele", "Tente de novo daqui a pouco."),
)


def classificar(erro: object) -> tuple[str, str]:
    """(motivo, o que fazer) a partir do erro. ("", "") quando não dá para saber: ninguém inventa causa."""
    texto = f"{type(erro).__name__} {erro}" if isinstance(erro, BaseException) else str(erro or "")
    for rx, motivo, acao in _MOTIVOS:
        if re.search(rx, texto, re.I):
            return motivo, acao
    return "", ""


def anotar(nome: str, erro: Optional[BaseException] = None) -> None:
    e = ESTADO.setdefault(nome, {"ok": 0.0, "erro": 0.0, "motivo": "", "acao": ""})
    if erro is None:
        e["ok"] = time.time()
    else:
        e["erro"] = time.time()
        e["motivo"], e["acao"] = classificar(erro)


def anotado(nome: str):
    """Decorador: cada chamada da função diz se o serviço respondeu (a página Fontes de dados lê daqui)."""
    def deco(fn):
        @functools.wraps(fn)
        def chamar(*a: Any, **k: Any):
            try:
                out = fn(*a, **k)
            except Exception as exc:
                anotar(nome, exc)
                raise
            anotar(nome)
            return out
        return chamar
    return deco


def ultimo(nome: str, validade_s: float) -> Optional[dict[str, Any]]:
    """O último resultado, se for recente: {funcionou, ha_s, motivo, acao}. None = ninguém usou nesse prazo."""
    e = ESTADO.get(nome)
    quando = max(e["ok"], e["erro"]) if e else 0.0
    if not e or time.time() - quando > validade_s:
        return None
    return {"funcionou": e["ok"] >= e["erro"], "ha_s": time.time() - quando, "motivo": e["motivo"], "acao": e["acao"]}
