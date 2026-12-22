"""V9.6.3 (rotinas sugeridas): acha no histórico de ações o que o senhor costuma pedir junto e lembra as recusas.

Só entram pedidos feitos pelo senhor que deram certo (modules/acoes.py): nada de rotina, regra, notificação ou texto de
outras pessoas. Um conjunto de 2 ou mais pedidos vira sugestão depois de aparecer em 3 dias diferentes. Nada é criado aqui:
a sugestão vira uma prévia (modules/rotina_previa.py) e só existe depois do "sim".

data/rotinas_sugeridas.json guarda as recusas (só a impressão digital de cada passo, sem as frases), quando cada sugestão
saiu e a preferência de ver a prévia sempre.
"""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime, timedelta
from typing import Any, Optional

from config import settings
from core import safe_io
from modules import acoes

log = logging.getLogger("jarvis.rotinas_sugeridas")
_PATH = settings.DATA_DIR / "rotinas_sugeridas.json"
MIN_DIAS = 3
JANELA_MIN = 15        # pedidos com menos que isso entre um e outro são "juntos"
OLHAR_DIAS = 30
RECUSA_DIAS = 30       # "não": só volta a sugerir depois disso; o segundo "não" é para sempre
ENTRE_SUGESTOES_DIAS = 7   # a mesma sugestão, sem resposta
PARECIDO = 0.5
MAX_JANELAS = 200
MAX_CANDIDATOS = 1500

_VERBOS = (("abrir", r"abr(?:e|a|ir)"), ("tocar", r"to(?:ca|que|car)"), ("fechar", r"fech(?:a|e|ar)"),
           ("colocar", r"(?:coloca|coloque|colocar|bota|bote|botar|poe|ponha|por)"), ("ligar", r"lig(?:a|ue|ar)"),
           ("desligar", r"deslig(?:a|ue|ar)"), ("organizar", r"(?:organiz|arrum)(?:a|e|ar)"), ("iniciar", r"inici(?:a|e|ar)"))
_ENCHE = re.compile(r"\b(?:por favor|pra mim|para mim|agora|ai|o|a|os|as|um|uma|no|na|em)\b")
_VOCATIVO = re.compile(r"^\s*(?:(?:ei|ok|oi)\s+)?jarvis\b[\s,:]*", re.I)
# habilidades que cuidam das próprias rotinas, do histórico ou da memória não são passo de rotina
_NAO_E_PASSO = ("skills.rotinas", "skills.historico", "skills.modo_gravar", "skills.memoria", "skills.perfil",
                "skills.central_de_atencao", "skills.autodiagnostico", "skills.segundo_cerebro", "skills.habilidades")


# ------------------------------------------------------------------ arquivo
def _load() -> dict[str, Any]:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError):
        log.exception("Rotinas sugeridas: não consegui ler %s", _PATH.name)
        data = {}
    data = dict(data) if isinstance(data, dict) else {}
    return {"recusas": list(data.get("recusas") or []), "sugeridas": list(data.get("sugeridas") or []),
            "sempre_previa": bool(data.get("sempre_previa"))}


def _save(data: dict[str, Any]) -> None:
    safe_io.write_json(_PATH, {**data, "recusas": data["recusas"][-100:], "sugeridas": data["sugeridas"][-50:]})


def sempre_previa(ligar: Optional[bool] = None) -> bool:
    data = _load()
    if ligar is not None:
        data["sempre_previa"] = ligar
        _save(data)
    return data["sempre_previa"]


# ------------------------------------------------------------------ do histórico para um passo
def passo_da_frase(frase: str) -> tuple[str, dict]:
    """(chave, passo do protocolo). "abre o OBS" e "Jarvis, abra OBS por favor" têm a mesma chave."""
    from skills import rotinas

    limpa = _VOCATIVO.sub("", frase or "").strip(" .!?")
    norm = acoes._norm(limpa)  # noqa: SLF001
    passo = rotinas.step_for(rotinas.soft_norm(limpa))
    if passo["action"] != "command":
        return f"{passo['action']}:{passo['value']}", passo
    for verbo, rx in _VERBOS:
        norm = re.sub(rf"^{rx}\b", verbo, norm)
    chave = re.sub(r"\s+", " ", _ENCHE.sub(" ", norm)).strip()
    return f"command:{chave}", {"action": "command", "value": limpa[:200]}


def serve(e: dict) -> bool:
    """Este item do histórico pode virar passo? (pedido direto do senhor, deu certo, não criou nem apagou dados)"""
    from core.skills import Permission, registry
    from modules import protocols

    frase = e.get("frase") or ""
    if (not str(e.get("porque", "")).startswith("pedido seu") or e.get("nivel") != "acao" or e.get("resultado") != "sucesso"
            or e.get("desfeito") or not frase or frase.startswith("(") or len(frase) >= 120
            or set(e.get("arquivos") or []) - acoes.FORA):
        return False
    if e.get("skill"):
        sk = registry.get(e["skill"])
        if sk is None or sk.permission is not Permission.ACTION or sk.module.startswith(_NAO_E_PASSO):
            return False
    norm = acoes._norm(_VOCATIVO.sub("", frase))  # noqa: SLF001
    return not protocols._MODE_RE.match(norm) and not protocols._RUN_RE.match(norm)  # noqa: SLF001


def janelas(entradas: list[dict]) -> list[dict]:
    """[{dia, passos: {chave: passo}, fim, fora: [títulos que não servem]}], na ordem do tempo."""
    out: list[dict] = []
    ultimo: Optional[datetime] = None
    for e in sorted(entradas, key=lambda x: x.get("em", "")):
        if e.get("nivel") == "leitura" or not str(e.get("porque", "")).startswith("pedido seu"):
            continue
        try:
            t = datetime.fromisoformat(e["em"])
        except (KeyError, ValueError):
            continue
        if ultimo is None or t - ultimo > timedelta(minutes=JANELA_MIN):  # a leva que passa da meia-noite é uma só
            out.append({"dia": t.date().isoformat(), "passos": {}, "fora": []})
        ultimo = out[-1]["fim"] = t
        if serve(e):
            chave, passo = passo_da_frase(e["frase"])
            out[-1]["passos"].setdefault(chave, passo)
        else:
            out[-1]["fora"].append(e.get("titulo") or "pedido")
    return out


# ------------------------------------------------------------------ recusas
def _digital(chave: str) -> str:
    return hashlib.sha1(chave.encode("utf-8")).hexdigest()[:12]


def _parecido(a: set[str], b: set[str]) -> bool:
    return bool(a and b) and len(a & b) / len(a | b) >= PARECIDO


def recusada(chaves: list[str], agora: Optional[datetime] = None) -> bool:
    d, hoje = {_digital(c) for c in chaves}, (agora or datetime.now()).isoformat(timespec="seconds")
    return any(_parecido(d, set(r["passos"])) and (r.get("sempre") or r.get("ate", "") > hoje) for r in _load()["recusas"])


def recusar(chaves: list[str], sempre: bool = False, agora: Optional[datetime] = None) -> str:
    """Guarda a recusa e devolve a fala. O segundo "não" ao mesmo padrão (ou a um parecido) vale para sempre."""
    agora = agora or datetime.now()
    d, data = {_digital(c) for c in chaves}, _load()
    r = next((x for x in data["recusas"] if _parecido(d, set(x["passos"]))), None)
    if r is None:
        r = {"passos": sorted(d), "vezes": 0}
        data["recusas"].append(r)
    r["vezes"] += 1
    r["ate"] = (agora + timedelta(days=RECUSA_DIAS)).isoformat(timespec="seconds")
    r["sempre"] = bool(r.get("sempre")) or sempre or r["vezes"] >= 2
    _save(data)
    return "Entendido, senhor. Não sugiro mais essa rotina." if r["sempre"] else \
        f"Certo, senhor. Não criei nada, e não sugiro essa rotina de novo por {RECUSA_DIAS} dias."


# ------------------------------------------------------------------ padrões
def _ja_existe(chaves: set[str]) -> bool:
    """Uma rotina que o senhor já tem faz tudo isso?"""
    from skills import rotinas

    for proto in rotinas._protos().values():  # noqa: SLF001
        tem = set()
        for s in proto.get("steps", []):
            tem.add(passo_da_frase(f"abre {s['value']}" if s["action"] == "open" else str(s["value"]))[0]
                    if s["action"] in ("open", "command") else f"{s['action']}:{s.get('value')}")
        if chaves <= tem:
            return True
    return False


def padroes(entradas: Optional[list[dict]] = None, agora: Optional[datetime] = None) -> list[dict]:
    """[{chaves, passos, dias, nome}], do mais completo para o menor. Só o que se repetiu em dias diferentes, não foi
    recusado e ainda não é uma rotina."""
    agora = agora or datetime.now()
    entradas = acoes.lista(dias=OLHAR_DIAS, com_leitura=False, limite=acoes.MAX_ENTRADAS) if entradas is None else entradas
    js = [j for j in janelas(entradas) if len(j["passos"]) >= 2][-MAX_JANELAS:]
    conjuntos = [frozenset(j["passos"]) for j in js]
    candidatos: set[frozenset] = set(conjuntos)
    fila = list(candidatos)
    while fila and len(candidatos) < MAX_CANDIDATOS:  # o que há em comum entre os dias
        c = fila.pop()
        for w in set(conjuntos):
            i = c & w
            if len(i) >= 2 and i not in candidatos:
                candidatos.add(i)
                fila.append(i)
    achados = []
    for c in candidatos:
        com = [j for j, w in zip(js, conjuntos) if c <= w]
        dias = len({j["dia"] for j in com})
        if dias >= MIN_DIAS:
            achados.append((c, dias, com[-1]))
    achados.sort(key=lambda x: (-len(x[0]), -x[1], sorted(x[0])))
    out: list[dict] = []
    for c, dias, recente in achados:
        if any(c < set(o["chaves"]) for o in out) or recusada(sorted(c), agora) or _ja_existe(set(c)):
            continue
        ordem = [k for k in recente["passos"] if k in c][:10]
        passos = [recente["passos"][k] for k in ordem]
        out.append({"chaves": ordem, "passos": passos, "dias": dias, "nome": nome_para(passos)})
    return out


def nome_para(passos: list[dict]) -> str:
    """Um nome curto que ainda não existe."""
    from skills import rotinas

    apps = []
    for p in passos:
        m = re.match(r"(?:abr(?:e|a|ir)|to(?:ca|que|car))\s+(?:o\s+|a\s+|os\s+|as\s+)?(.{2,16})$", str(p.get("value") or ""), re.I)
        if m:
            apps.append(m.group(1).strip())
    if any(a.lower().startswith("obs") for a in apps):
        base = "Preparar gravação"
    else:
        base = (" e ".join(apps[:2]) or "Minha rotina")[:36]
        base = base[0].upper() + base[1:]
    nome, n = base, 2
    while rotinas._find(nome):  # noqa: SLF001
        nome, n = f"{base} {n}", n + 1
    return nome


def evidencia(p: dict) -> str:
    from skills import rotinas

    return f"em {p['dias']} dias dos últimos {OLHAR_DIAS}, o senhor pediu junto: {rotinas.join_pt([rotinas.describe(s) for s in p['passos']])}"


def para_sugerir(agora: Optional[datetime] = None) -> Optional[dict]:
    """A sugestão para agora: no máximo uma por dia, e a mesma só depois de 7 dias."""
    agora = agora or datetime.now()
    sug = _load()["sugeridas"]
    if any(s["em"][:10] == agora.date().isoformat() for s in sug):
        return None
    corte = (agora - timedelta(days=ENTRE_SUGESTOES_DIAS)).isoformat()
    for p in padroes(agora=agora):
        d = {_digital(c) for c in p["chaves"]}
        if not any(_parecido(d, set(s["passos"])) and s["em"] > corte for s in sug):
            return p
    return None


def marcar_sugerida(p: dict, agora: Optional[datetime] = None) -> None:
    data = _load()
    data["sugeridas"].append({"passos": sorted(_digital(c) for c in p["chaves"]),
                              "em": (agora or datetime.now()).isoformat(timespec="seconds")})
    _save(data)


def acabei_de_fazer(agora: Optional[datetime] = None) -> Optional[dict]:
    """Os pedidos da última leva (até 30 min atrás): {passos, chaves, nome, fora}."""
    agora = agora or datetime.now()
    js = janelas(acoes.lista(dias=1, com_leitura=False))
    if not js or agora - js[-1]["fim"] > timedelta(minutes=30):
        return None
    j = js[-1]
    passos = list(j["passos"].values())[:10]
    return {"passos": passos, "chaves": list(j["passos"])[:10], "nome": nome_para(passos), "fora": j["fora"]}
