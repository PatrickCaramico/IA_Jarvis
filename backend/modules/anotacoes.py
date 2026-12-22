"""Segundo cérebro (V9.6.3): as anotações do senhor, organizadas por assunto e ligadas entre si.

É o mesmo bloco de anotações de sempre (data/anotacoes.json, um por perfil), que antes era uma lista solta em
modules/tools.py: sem assunto, fora da busca e com "apaga todas" sem perguntar. Cada nota ganhou `assunto`, `em` (data
completa; as antigas só têm "22/12 às 10:00", sem ano, e continuam assim) e `ligadas`.

As ligações automáticas são calculadas na hora, sem IA: duas notas que dividem pelo menos duas palavras importantes. As
que o senhor cria ficam gravadas. `sobre()` junta tudo o que ele tem de um assunto: notas, memórias, ideias, tarefas,
lembretes e pesquisas.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime
from typing import Any, Optional

from config import settings
from core import safe_io
from modules.perfil_vivo import is_credential, norm, tokens

log = logging.getLogger("jarvis.anotacoes")

_PATH = settings.DATA_DIR / "anotacoes.json"
_lock = threading.RLock()
MAX_TEXTO, MAX_ASSUNTO = 4000, 40
_VAZIAS = {"comprar", "fazer", "preciso", "precisa", "lembrar", "coisa", "coisas", "hoje", "amanha", "dia", "sobre", "nota",
           "ver", "ter", "tem", "vou", "quero", "mais", "muito", "isso", "esse", "essa", "quando", "depois", "antes"}


class Recusada(ValueError):
    """A nota não pode ser guardada (o texto da exceção é a frase para o senhor)."""


def _load() -> list[dict[str, Any]]:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        log.exception("Não consegui ler as anotações")
        return []
    return [n for n in data if isinstance(n, dict) and n.get("texto")] if isinstance(data, list) else []


def _save(notas: list[dict[str, Any]]) -> None:
    safe_io.write_json(_PATH, notas)


def tem_acesso(nota: dict[str, Any]) -> bool:
    """Nota com senha, documento ou dado de banco. As novas são recusadas; as antigas, de antes dessa regra, ficam no
    bloco (só o senhor apaga), mas fora da busca, do "o que eu sei sobre", das ligações e da IA."""
    return is_credential(f"{nota.get('assunto') or ''} {nota['texto']}") or is_credential(nota["texto"])


def _raizes(text: str) -> set[str]:
    """Palavras importantes, sem o plural ("viagens" fica fora do alcance disto; "malas" = "mala")."""
    return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in tokens(text)} - _VAZIAS


def listar() -> list[dict[str, Any]]:
    """Da mais nova para a mais antiga."""
    return sorted(_load(), key=lambda n: -int(n.get("id") or 0))


def pegar(ident: int) -> Optional[dict[str, Any]]:
    return next((n for n in _load() if n.get("id") == ident), None)


def assuntos() -> list[tuple[str, int]]:
    """(assunto, quantas notas), do mais usado para o menos; "" = sem assunto, sempre no fim."""
    conta: dict[str, int] = {}
    for n in _load():
        a = n.get("assunto") or ""
        conta[a] = conta.get(a, 0) + 1
    return sorted(conta.items(), key=lambda x: (not x[0], -x[1], norm(x[0])))


def assunto_existente(nome: str) -> str:
    """O assunto já usado com esse nome (sem ligar para acento e plural), ou "" se for novo."""
    alvo = _raizes(nome) or {norm(nome)}
    return next((a for a, _q in assuntos() if a and (_raizes(a) or {norm(a)}) == alvo), "")


def _limpar_assunto(nome: str) -> str:
    nome = re.sub(r"^(?:o|a|os|as|meu|minha|do|da|de)\s+", "", " ".join((nome or "").split()), flags=re.I).strip(" .,:;!?")[:MAX_ASSUNTO]
    return assunto_existente(nome) or (nome[:1].upper() + nome[1:])


def adivinhar_assunto(texto: str) -> str:
    """Um assunto que o senhor já usa e que aparece inteiro na nota; na dúvida, nenhum."""
    r = _raizes(texto)
    acha = [a for a, _q in assuntos() if a and _raizes(a) and _raizes(a) <= r]
    return max(acha, key=lambda a: len(_raizes(a))) if acha else ""


def adicionar(texto: str, assunto: str = "") -> dict[str, Any]:
    texto = " ".join((texto or "").split()).strip()[:MAX_TEXTO]
    if len(texto) < 2:
        raise Recusada("Não entendi o que anotar, senhor.")
    if is_credential(texto):
        raise Recusada("Senha, documento ou dado de banco eu não guardo nas anotações, senhor. Para isso, use o cofre nas "
                       "Configurações.")
    with _lock:
        notas = _load()
        agora = datetime.now()
        nota = {"id": max((int(n.get("id") or 0) for n in notas), default=0) + 1, "texto": texto,
                "quando": agora.strftime("%d/%m às %H:%M"), "em": agora.isoformat(timespec="seconds"),
                "assunto": _limpar_assunto(assunto) if assunto else adivinhar_assunto(texto), "ligadas": []}
        notas.append(nota)
        _save(notas)
    focar(nota["id"])
    return nota


def mudar(ident: int, texto: Optional[str] = None, assunto: Optional[str] = None) -> Optional[dict[str, Any]]:
    with _lock:
        notas = _load()
        nota = next((n for n in notas if n.get("id") == ident), None)
        if not nota:
            return None
        if texto is not None:
            texto = texto.strip()[:MAX_TEXTO]
            if len(texto) < 2 or is_credential(texto):
                raise Recusada("Esse texto não pode ser guardado (curto demais ou com dado de acesso).")
            nota["texto"] = texto
        if assunto is not None:
            nota["assunto"] = _limpar_assunto(assunto) if assunto.strip() else ""
        _save(notas)
        return dict(nota)


def apagar(idents: set[int]) -> list[dict[str, Any]]:
    with _lock:
        notas = _load()
        fora = [n for n in notas if n.get("id") in idents]
        if fora:
            left = [n for n in notas if n.get("id") not in idents]
            for n in left:
                n["ligadas"] = [i for i in n.get("ligadas") or [] if i not in idents]
            _save(left)
        return fora


def ligar(a: int, b: int, junto: bool = True) -> bool:
    """Liga (ou solta) duas notas, nos dois sentidos."""
    with _lock:
        notas = _load()
        par = {n["id"]: n for n in notas if n.get("id") in {a, b}}
        if a == b or len(par) != 2:
            return False
        for x, y in ((a, b), (b, a)):
            ids = [i for i in par[x].get("ligadas") or [] if i != y]
            par[x]["ligadas"] = ids + [y] if junto else ids
        _save(notas)
        return True


# ------------------------------------------------------------------ ligações e busca
def relacionadas(nota: dict[str, Any], notas: Optional[list[dict[str, Any]]] = None, limite: int = 5) -> list[dict[str, Any]]:
    """As notas ligadas a esta: primeiro as que o senhor ligou, depois as que dividem 2 palavras importantes ou mais."""
    notas = _load() if notas is None else notas
    minhas, manuais = _raizes(nota["texto"]), set(nota.get("ligadas") or [])
    out = []
    for n in notas:
        if n["id"] == nota["id"] or tem_acesso(n):
            continue
        comum = minhas & _raizes(n["texto"])
        if n["id"] in manuais or len(comum) >= 2:
            out.append((n["id"] in manuais, len(comum), n["id"], {**n, "comum": sorted(comum), "manual": n["id"] in manuais}))
    out.sort(key=lambda x: x[:3], reverse=True)
    return [x[3] for x in out[:limite]]


def buscar(consulta: str) -> list[dict[str, Any]]:
    """Notas que têm todas as palavras importantes da consulta, no texto ou no assunto (aceita o começo da palavra)."""
    quer = _raizes(consulta) or {w for w in re.findall(r"\w{2,}", norm(consulta))}
    if not quer:
        return []
    out = []
    for n in listar():
        tem = re.findall(r"\w+", norm(f"{n.get('assunto') or ''} {n['texto']}"))
        if all(any(p.startswith(q) for p in tem) for q in quer):
            out.append(n)
    return out


ROTULO = {"nota": "📝 Nota", "memoria": "🧠 Memória", "ideia": "💡 Ideia", "tarefa": "✅ Tarefa", "lembrete": "⏰ Lembrete",
          "pesquisa": "🔎 Pesquisa", "conversa": "💬 Conversa"}


def sobre(assunto: str) -> list[dict[str, Any]]:
    """Tudo o que o senhor tem sobre um assunto: [{tipo, texto, quando, id?, vencida?, privada?}], notas primeiro."""
    from modules import memory_index, perfil_vivo

    itens = [{"tipo": "nota", "id": n["id"], "texto": n["texto"], "quando": n.get("quando", "")} for n in buscar(assunto) if not tem_acesso(n)]
    itens += [{"tipo": "memoria", "texto": f["texto"], "quando": "", "vencida": perfil_vivo.vencida(f),
               "privada": bool(f.get("privada"))}
              for f in perfil_vivo.achar(assunto) if not is_credential(f["texto"])]
    for r in memory_index.search(assunto, 12, ["ideia", "tarefa", "lembrete", "pesquisa"], todas=True):
        trecho = re.sub(r"\s+", " ", r["snippet"].replace("[", "").replace("]", "")).strip()
        itens.append({"tipo": r["kind"], "texto": trecho, "quando": r["at"]})
    return itens


# ------------------------------------------------------------------ "essa nota"
_foco: dict[str, float] = {"id": 0, "ts": 0.0}


def focar(ident: int) -> None:
    _foco.update(id=ident, ts=time.time())


def em_foco() -> Optional[dict[str, Any]]:
    """A nota que acabou de ser anotada ou mostrada sozinha (10 minutos)."""
    return pegar(int(_foco["id"])) if _foco["id"] and time.time() - _foco["ts"] < 600 else None
