"""V9.6.3 (prévia antes de agir): mostra exatamente o que uma rotina vai fazer e executa só o que foi mostrado.

Uma prévia é uma cópia congelada dos passos, guardada sob um número. O "sim" leva esse número: se a rotina mudar entre a
pergunta e a resposta, vale o que foi mostrado, e o que entrou depois fica de fora. Editar ("hoje sem o Spotify") gera
outra prévia e invalida a anterior.

Pedem prévia: a rotina nova (criada por voz), a que mudou depois do último "sim", a que tem passo que não roda dentro de
rotina ou que sai do PC, e todas, se o senhor pediu "mostra a prévia antes de executar". As que já existiam rodam direto.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import time
import uuid
from typing import Any, Optional

VALE_S = 180  # o mesmo prazo do "sim" (core/confirm.TTL_S)
_previas: dict[str, dict[str, Any]] = {}

_FECHA = re.compile(r"^(?:fecha|feche|fechar|encerra|encerre|desliga|desligue|para|pare|pausa|pause)\b")
_ABRE = re.compile(r"^(?:abre|abra|abrir|toca|toque|tocar|inicia|inicie|entra|entre)\b")
GRUPOS = {"abrir": "ABRE", "fechar": "FECHA OU PARA", "enviar": "SAI DO PC", "mudar": "MUDA", "falar": "FALA"}


def marca(steps: list[dict]) -> str:
    return hashlib.sha1(json.dumps(steps, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def analisar(step: dict) -> dict[str, str]:
    """{texto, grupo, fora (motivo, se este passo não vai rodar), volta ("" = o desfazer não alcança)}"""
    from core.skills import Permission, registry
    from modules import protocols
    from skills import rotinas

    a, v = step.get("action"), step.get("value")
    out = {"texto": rotinas.describe(step), "grupo": "mudar", "fora": "", "volta": ""}
    if a in ("volume", "silent", "focus"):
        out["volta"] = "sim"
    elif a in ("open", "playlist"):
        out["grupo"] = "abrir"
    elif a in ("pause_music", "focus_stop", "lock_pc"):
        out["grupo"] = "fechar"
    elif a in ("say", *protocols.SPEAKING_ACTIONS):
        out.update(grupo="falar", volta="sim")
    elif a == "command":
        norm = rotinas.soft_norm(str(v))
        if protocols._MODE_RE.match(norm) or protocols._RUN_RE.match(norm):  # noqa: SLF001
            out["fora"] = "uma rotina não chama outra"
            return out
        out["grupo"] = "abrir" if _ABRE.match(norm) else "fechar" if _FECHA.match(norm) else "mudar"
        hit = registry.match(norm, str(v))
        if hit:
            sk = hit[0]
            if sk.nivel_acao == "externa":
                out["grupo"] = "enviar"
            if sk.permission is Permission.CRITICAL:
                out["fora"] = "pede o seu sim na hora; diga sozinho"
    return out


def sem_ok(proto: dict) -> bool:
    """Nova, ou mudou depois do último "sim". As que já existiam antes da prévia não têm marca e valem como estão."""
    return bool(proto.get("previa") or (proto.get("aprovada") and proto["aprovada"] != marca(proto.get("steps") or [])))


def precisa(proto: dict) -> bool:
    from modules import rotinas_sugeridas

    steps = proto.get("steps") or []
    if sem_ok(proto) or rotinas_sugeridas.sempre_previa():
        return True
    return any(x["fora"] or x["grupo"] == "enviar" for x in map(analisar, steps))


def externos(steps: list[dict]) -> list[str]:
    """Os passos que saem do PC (mensagem, agenda)."""
    return [x["texto"] for x in map(analisar, steps) if x["grupo"] == "enviar" and not x["fora"]]


def pode_sozinha(proto: dict) -> bool:
    """Pode rodar sem o senhor pedir (horário ou gatilho)? Passo que sai do PC exige um "sim" dado para isso."""
    steps = proto.get("steps") or []
    return not sem_ok(proto) and (proto.get("sozinha") == marca(steps) or not externos(steps))


def aprovar(entry: dict) -> dict:
    """O senhor viu estes passos e disse sim."""
    entry = {k: v for k, v in entry.items() if k != "previa"}
    entry["aprovada"] = marca(entry["steps"])
    return entry


# ------------------------------------------------------------------ prévia
def congelar(tipo: str, **dados: Any) -> str:
    """Guarda uma cópia do conjunto exato sob um número, que vai no "sim" (também usada pela limpeza do e-mail)."""
    agora = time.time()
    for k in [k for k, p in _previas.items() if agora - p["em"] > VALE_S]:
        _previas.pop(k)
    token = uuid.uuid4().hex[:10]
    _previas[token] = {"tipo": tipo, "em": agora, **copy.deepcopy(dados)}
    return token


def criar(tipo: str, label: str, steps: list[dict], **mais: Any) -> str:
    """tipo = "salvar" (rotina nova), "executar" ou "agendar" (deixar rodar sozinha). Devolve o número da prévia."""
    return congelar(tipo, **{"label": label, "itens": [{"step": s, **analisar(s)} for s in steps], "tirados": [], "frases": [],
                             "key": "", "chaves": [], **mais})


def pegar(token: str) -> Optional[dict]:
    p = _previas.get(token)
    return p if p and time.time() - p["em"] <= VALE_S else None


def usar(token: str) -> Optional[dict]:
    """Uma prévia só serve uma vez."""
    p = pegar(token)
    _previas.pop(token, None)
    return p


SKILL_DO_SIM = {"salvar": "rotina_salvar", "executar": "rotina_rodar_previa", "agendar": "rotina_agendar_previa"}


def ativa() -> Optional[tuple[str, dict]]:
    """A prévia que está esperando o "sim" agora e que dá para editar (a de agendar não: vale a rotina como está)."""
    from core import confirm

    a = confirm.pending()
    if not a or a["kind"] != "skill" or a["data"].get("name") not in ("rotina_salvar", "rotina_rodar_previa"):
        return None
    token = (a["data"].get("args") or {}).get("previa", "")
    p = pegar(token)
    return (token, p) if p else None


def passos(p: dict) -> list[dict]:
    """O conjunto exato que vai rodar."""
    return [copy.deepcopy(i["step"]) for i in p["itens"] if not i["fora"]]


def oferecer(token: str) -> tuple[str, list[dict]]:
    """Deixa o "sim" valendo para esta prévia. (fala, cartões)"""
    from core import confirm

    p = _previas[token]
    p["em"] = time.time()
    if passos(p):
        data: dict[str, Any] = {"name": SKILL_DO_SIM[p["tipo"]],
                                "args": {"previa": token}, "message": ""}
        if p["tipo"] == "salvar" and p["chaves"]:
            data["rotina_sugerida"] = p["chaves"]  # o "não" é lembrado (core/confirm)
        confirm.offer("skill", data)
    return fala(p), [cartao(p)]


def fala(p: dict) -> str:
    from skills.rotinas import join_pt

    vai = [i["texto"] for i in p["itens"] if not i["fora"]]
    fora = [i for i in p["itens"] if i["fora"]]
    if not vai:
        return f"Nada da rotina {p['label']} pode rodar sozinho, senhor: {fora[0]['texto']} {fora[0]['fora']}." if fora else \
            "Não sobrou nenhum passo, senhor."
    t = f"Prévia da rotina {p['label']}: {join_pt(vai)}."
    de_fora = [f"{i['texto']} ({i['fora']})" for i in fora] + p["tirados"]
    if de_fora:
        t += f" Fica de fora: {join_pt(de_fora)}."
    if any(not i["volta"] for i in p["itens"] if not i["fora"]):
        t += " O que abrir ou fechar não volta com o desfazer."
    if p["tipo"] == "agendar":
        saem = externos(passos(p))
        t += f" Atenção: {join_pt(saem)} sai do PC sem perguntar de novo." if saem else ""
        return t + f" Deixo rodar sozinha {p['quando']}, senhor?"
    return t + (" Salvo assim, senhor?" if p["tipo"] == "salvar" else " Posso executar, senhor?")


def cartao(p: dict) -> dict:
    rows = [{"label": GRUPOS[i["grupo"]], "value": i["texto"] + ("" if i["volta"] else " · não desfaz")}
            for g in GRUPOS for i in p["itens"] if i["grupo"] == g and not i["fora"]]
    rows += [{"label": "FICA DE FORA", "value": f"{i['texto']} · {i['fora']}"} for i in p["itens"] if i["fora"]]
    rows += [{"label": "FICA DE FORA", "value": t} for t in p["tirados"]]
    if p["tipo"] == "agendar":
        rows.append({"label": "SOZINHA", "value": p["quando"]})
    if p["tipo"] == "salvar":
        rows.append({"label": "PARA CHAMAR", "value": " · ".join([f"modo {p['label'].lower()}", *p["frases"]])})
    return {"type": "skill", "data": {"tag": "PRÉVIA", "source": p["label"], "rows": rows}}


# ------------------------------------------------------------------ pedir uma rotina que já existe
def achar_passo(itens: list[dict], alvo: str) -> Optional[int]:
    """ "o spotify", "passo 2", "volume" -> posição, só se um único passo casar."""
    from skills.rotinas import soft_norm

    t = re.sub(r"^(?:o|a|os|as|passo)\s+", "", re.sub(r"^(?:o|a)\s+", "", soft_norm(alvo).strip()))
    if t.isdigit():
        return int(t) - 1 if 1 <= int(t) <= len(itens) else None
    casam = [i for i, x in enumerate(itens) if t and re.search(rf"\b{re.escape(t)}\b", soft_norm(x["texto"]))]
    return casam[0] if len(casam) == 1 else None


def previa_da_rotina(key: str, proto: dict, sem: str = "") -> Optional[str]:
    """Número da prévia de uma rotina salva. None = o passo a tirar não existe nela."""
    label, steps = proto.get("label", key), proto["steps"]
    token = criar("executar", label, steps, key=key, aprova=marca(steps))
    return tirar(token, sem) if sem else token


def _refeita(p: dict, itens: list[dict], **muda: Any) -> str:
    novo = criar(p["tipo"], p["label"], [i["step"] for i in itens],
                 **{k: p[k] for k in ("key", "chaves", "frases", "tirados") if k in p}, **muda)
    return novo


def tirar(token: str, alvo: str) -> Optional[str]:
    """Outra prévia sem esse passo; a anterior deixa de valer."""
    p = pegar(token)
    n = achar_passo(p["itens"], alvo) if p else None
    if n is None:
        return None
    _previas.pop(token, None)
    novo = _refeita(p, [x for i, x in enumerate(p["itens"]) if i != n])  # sem "aprova": é só desta vez
    if p["tipo"] == "executar":
        _previas[novo]["tirados"].append(f"{p['itens'][n]['texto']} (só hoje)")
    return novo


def adicionar(token: str, step: dict) -> Optional[str]:
    from modules import protocols

    p = pegar(token)
    if not p or len(p["itens"]) >= protocols.MAX_STEPS:
        return None
    _previas.pop(token, None)
    return _refeita(p, [*p["itens"], {"step": step}])


def reset_for_tests() -> None:
    _previas.clear()
