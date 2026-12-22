"""V9.6.3 (Modo Família): o que é da casa e o que é de cada um.

Da casa (data/familia.json, um só para todos os perfis): lista de compras, filmes e séries para ver juntos e combinados.
Todo item diz quem pôs e qualquer um da casa corrige. Só entra aqui o que alguém mandou para a casa, item a item.

De cada um (data/so_meu.json, um por perfil): surpresas e o que foi marcado "isso é só meu". Fica na pasta da pessoa, então
quem estiver em outro perfil, ou com o modo família ligado, não tem caminho até ele.

O modo família é o modo visitante com o que é da casa liberado (modules/access.py): a voz não diz quem está falando, então
todo pedido vale como visita até o rosto dizer de quem é.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import date, datetime, timedelta
from typing import Any, Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.familia")
_PATH = settings.DATA_DIR / "familia.json"   # da casa: não muda com o perfil
_MEUS = settings.DATA_DIR / "so_meu.json"    # de cada um: modules/profiles.PERSONAL_FILES
_lock = threading.RLock()

TIPOS = {"compras": "lista da casa", "filmes": "filmes e séries da casa", "planos": "combinados"}
MAX_ITENS = 100        # por tipo
MAX_TEXTO = 120
VALE_DIAS = 30         # combinado sem data: depois disso, pede para confirmar de novo
FOCO_S = 300           # "isso é só meu" fala do último item por 5 minutos
SEM_DONO_DIAS = 7      # escondido por quem não mostrou o rosto: espera uma semana
ANONIMO = "alguém da casa"

_foco: dict[str, float] = {"id": 0, "ts": 0.0}


class Recusado(ValueError):
    """O texto não pode ir para a casa; a mensagem já vem pronta para a fala."""


def _load() -> dict[str, Any]:
    try:
        d = safe_io.read_json(_PATH)
    except FileNotFoundError:
        d = {}
    except (OSError, ValueError):
        log.exception("Família: não consegui ler %s", _PATH.name)
        d = {}
    d = d if isinstance(d, dict) else {}
    return {"seq": int(d.get("seq") or 0), "itens": [i for i in d.get("itens") or [] if isinstance(i, dict) and i.get("texto")],
            "sem_dono": [i for i in d.get("sem_dono") or [] if isinstance(i, dict)]}


def _save(d: dict[str, Any]) -> None:
    limite = time.time() - SEM_DONO_DIAS * 86400
    d["sem_dono"] = [i for i in d["sem_dono"] if float(i.get("escondido_em") or 0) >= limite]
    safe_io.write_json(_PATH, d)


# ------------------------------------------------------------------ quem
def quem_fala() -> str:
    """Id do perfil de quem pede; "" quando não dá para saber (modo família: a voz não identifica ninguém)."""
    from modules import access, profiles

    return "" if access.is_restricted() else profiles.active_id()


def nome(pid: str) -> str:
    from modules import profiles

    if not pid:
        return ANONIMO
    achado = next((p["name"] for p in profiles.list_profiles() if p["id"] == pid), "")
    if pid == profiles.OWNER_ID and achado in {"", "Principal"}:
        achado = settings.USER_NAME or "dono da casa"
    return achado or ANONIMO


# ------------------------------------------------------------------ datas dos combinados
_FDS = re.compile(r"\b(?:n?[oe]sse\s+|neste\s+|no\s+|pro\s+|para\s+o\s+)?(?:fim|final)\s+de\s+semana\b")


def dias_de(norm: str, hoje: Optional[date] = None) -> Optional[tuple[date, date]]:
    """("sabado") -> (sábado, sábado); ("fim de semana") -> (sábado, domingo); sem dia na frase, None."""
    from modules import when

    hoje = hoje or date.today()
    if _FDS.search(norm):
        sab = hoje + timedelta(days=(5 - hoje.weekday()) % 7) if hoje.weekday() != 6 else hoje - timedelta(days=1)
        return sab, sab + timedelta(days=1)
    for rx, soma in ((r"\bdepois de amanha\b", 2), (r"\bamanha\b", 1), (r"\bhoje\b", 0)):
        if re.search(rx, norm):
            return hoje + timedelta(days=soma), hoje + timedelta(days=soma)
    _rep, dia, _resto = when._days(norm)  # noqa: SLF001 - o mesmo leitor de dias dos lembretes
    if dia is not None:
        d = hoje + timedelta(days=(dia - hoje.weekday()) % 7)
        return d, d
    if m := re.search(r"\bdia\s+(\d{1,2})\b", norm):
        n = int(m.group(1))
        for meses in range(3):
            ano, mes = hoje.year + (hoje.month - 1 + meses) // 12, (hoje.month - 1 + meses) % 12 + 1
            try:
                d = date(ano, mes, n)
            except ValueError:
                continue
            if d >= hoje:
                return d, d
    return None


def _norm(t: str) -> str:
    from modules.quick_replies import _norm as n

    return n(t)


def vencido(i: dict[str, Any], hoje: Optional[date] = None) -> bool:
    return i["tipo"] == "planos" and str(i.get("ate") or "9999") < (hoje or date.today()).isoformat()


# ------------------------------------------------------------------ itens da casa
def itens(tipo: str = "", com_vencidos: bool = False, com_feitos: bool = False) -> list[dict[str, Any]]:
    return [dict(i) for i in _load()["itens"] if (not tipo or i["tipo"] == tipo) and (com_vencidos or not vencido(i))
            and (com_feitos or not i.get("feito"))]


def focar(ident: int) -> None:
    _foco.update(id=ident, ts=time.time())


def em_foco() -> Optional[dict[str, Any]]:
    if time.time() - _foco["ts"] > FOCO_S:
        return None
    d = _load()
    return next((i for i in [*d["itens"], *d["sem_dono"]] if i["id"] == _foco["id"]), None)


def _conferir(texto: str) -> str:
    from modules.perfil_vivo import is_credential

    texto = " ".join((texto or "").split()).strip(" .,;:!?")[:MAX_TEXTO]
    if len(texto) < 2:
        raise Recusado("Não entendi o item, senhor.")
    if is_credential(texto):
        raise Recusado("Senha, documento ou dado de banco eu não coloco no que é da casa, senhor.")
    return texto[:1].upper() + texto[1:]


def _montar(tipo: str, texto: str, autor: str) -> dict[str, Any]:
    from modules import shopping

    agora = datetime.now()
    item: dict[str, Any] = {"tipo": tipo, "autor": autor, "em": agora.isoformat(timespec="seconds")}
    if tipo == "compras":
        texto, qtd = shopping.split_qtd(texto)
        item.update(qtd=qtd, setor=shopping.setor_de(texto))
    item["texto"] = _conferir(texto)
    if tipo == "planos":
        _datar(item, dias_de(_norm(texto)))
    return item


def _datar(item: dict[str, Any], dias: Optional[tuple[date, date]]) -> None:
    item["de"] = dias[0].isoformat() if dias else ""
    item["ate"] = (dias[1] if dias else date.today() + timedelta(days=VALE_DIAS)).isoformat()


def adicionar(tipo: str, textos: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(novos, os que já estavam). Repetido não duplica nem troca o autor."""
    autor, novos, ja = quem_fala(), [], []
    with _lock:
        d = _load()
        for t in textos:
            item = _montar(tipo, t, autor)
            igual = next((i for i in d["itens"] if i["tipo"] == tipo and not i.get("feito") and not vencido(i)
                          and _norm(i["texto"]) == _norm(item["texto"])), None)
            if igual:
                ja.append(igual)
                continue
            if sum(i["tipo"] == tipo for i in d["itens"]) >= MAX_ITENS:
                raise Recusado(f"A parte de {TIPOS[tipo]} está cheia, senhor. Tire alguma coisa antes.")
            d["seq"] += 1
            item["id"] = d["seq"]
            d["itens"].append(item)
            novos.append(item)
        if novos:
            _save(d)
    if novos or ja:
        focar((novos or ja)[-1]["id"])
    return novos, ja


def achar(texto: str, tipo: str = "") -> list[dict[str, Any]]:
    """O item dito: igual, ou o único que tem todas as palavras. Mais de um: quem chama pergunta qual."""
    alvo = _norm(re.sub(r"^(?:o|a|os|as)\s+", "", _norm(texto)))
    if not alvo:
        return []
    todos = itens(tipo)
    iguais = [i for i in todos if _norm(i["texto"]) == alvo]
    return iguais or [i for i in todos if set(alvo.split()) <= set(_norm(i["texto"]).split())]


def corrigir(ident: int, novo: str) -> Optional[dict[str, Any]]:
    """Qualquer um da casa corrige. Quem pôs continua sendo o autor; quem mexeu fica anotado."""
    with _lock:
        d = _load()
        item = next((i for i in d["itens"] if i["id"] == ident), None)
        if not item:
            return None
        dias = dias_de(_norm(novo)) if item["tipo"] == "planos" else None
        if dias and _so_dia(novo):  # "muda o cinema para domingo": troca o dia, não o combinado
            _datar(item, dias)
        else:
            feito = _montar(item["tipo"], novo, item["autor"])
            item.update({k: v for k, v in feito.items() if k not in {"em", "tipo", "autor"}})
        item.update(por=quem_fala(), mexido=datetime.now().isoformat(timespec="seconds"))
        _save(d)
    focar(ident)
    return dict(item)


def _so_dia(texto: str) -> bool:
    from modules import when

    n = _FDS.sub(" ", _norm(texto))
    n = re.sub(r"\b(?:depois de amanha|amanha|hoje|dia \d{1,2})\b", " ", when._days(n)[2])  # noqa: SLF001
    return not [p for p in n.split() if p not in {"o", "a", "no", "na", "para", "pra", "pro", "de", "que", "vem"}]


def marcar_feito(ident: int) -> Optional[dict[str, Any]]:
    """Comprado ou já visto: sai da lista (fica guardado como feito)."""
    with _lock:
        d = _load()
        item = next((i for i in d["itens"] if i["id"] == ident), None)
        if not item:
            return None
        item.update(feito=True, por=quem_fala())
        feitos = [i for i in d["itens"] if i.get("feito")]
        for velho in feitos[:-MAX_ITENS // 2]:  # os feitos não enchem a lista
            d["itens"].remove(velho)
        _save(d)
    return dict(item)


def apagar(idents: set[int]) -> list[dict[str, Any]]:
    with _lock:
        d = _load()
        fora = [i for i in d["itens"] if i["id"] in idents]
        if fora:
            d["itens"] = [i for i in d["itens"] if i["id"] not in idents]
            _save(d)
    return fora


# ------------------------------------------------------------------ só meu
def _caminho_de(pid: str):
    from modules import profiles

    return _MEUS if pid == profiles.active_id() else profiles._base(pid) / "so_meu.json"  # noqa: SLF001


def _ler_meus(caminho) -> list[dict[str, Any]]:
    try:
        d = safe_io.read_json(caminho)
    except FileNotFoundError:
        return []
    return [i for i in d if isinstance(i, dict) and i.get("texto")] if isinstance(d, list) else []


def meus(tipo: str = "") -> list[dict[str, Any]]:
    """O que é só de quem está dentro. Com o modo família ligado não há "quem está dentro": nada."""
    return [i for i in _ler_meus(_MEUS) if not tipo or i["tipo"] == tipo] if quem_fala() else []


def _guardar_meu(pid: str, item: dict[str, Any]) -> None:
    with _lock:
        caminho = _caminho_de(pid)
        lista = _ler_meus(caminho)
        novo = {k: v for k, v in item.items() if k not in {"id", "escondido_em"}}
        novo["id"] = max((int(i.get("id") or 0) for i in lista), default=0) + 1
        caminho.parent.mkdir(parents=True, exist_ok=True)
        safe_io.write_json(caminho, [*lista, novo])


def tirar_meu(ident: int) -> Optional[dict[str, Any]]:
    with _lock:
        lista = _ler_meus(_MEUS)
        item = next((i for i in lista if i["id"] == ident), None)
        if item and quem_fala():
            safe_io.write_json(_MEUS, [i for i in lista if i["id"] != ident])
            return item
    return None


def surpresa(para: str, texto: str) -> None:
    pid = quem_fala()
    if not pid:
        raise Recusado("Para guardar uma surpresa, preciso saber de quem ela é, senhor.")
    _guardar_meu(pid, {"tipo": "surpresa", "para": para.strip().title()[:40], "texto": _conferir(texto),
                       "em": datetime.now().isoformat(timespec="seconds")})


def tornar_meu() -> tuple[str, Optional[dict[str, Any]]]:
    """"Isso é só meu" sobre o último item. Devolve (situação, item):

    guardado: saiu da casa para o perfil do dono; escondido: saiu da casa, mas falta o rosto para saber de quem é;
    de_outro: quem pôs foi outra pessoa; nada: não há item recente.
    """
    with _lock:
        d, item, pid = _load(), em_foco(), quem_fala()
        if not item:
            return "nada", None
        autor = item.get("autor") or pid
        if pid and item.get("autor") and item["autor"] != pid:
            return "de_outro", item
        d["itens"] = [i for i in d["itens"] if i["id"] != item["id"]]
        d["sem_dono"] = [i for i in d["sem_dono"] if i["id"] != item["id"]]
        if autor:  # primeiro guarda, depois tira: uma falha no meio não perde o item
            _guardar_meu(autor, {**item, "autor": autor})
        else:
            d["sem_dono"].append({**item, "escondido_em": time.time()})
        _save(d)
        return ("guardado" if autor else "escondido"), item


def compartilhar(texto: str) -> list[dict[str, Any]]:
    """Leva um item meu para a casa (só ele). Surpresa nunca é candidata. Mais de um: quem chama pergunta."""
    alvo = set(_norm(re.sub(r"^(?:o|a|os|as)\s+", "", _norm(texto))).split())
    achados = [i for i in meus() if i["tipo"] in TIPOS and alvo and alvo <= set(_norm(i["texto"]).split())]
    if len(achados) != 1:
        return achados
    item = achados[0]
    t = f"{item['qtd']} de {item['texto']}" if item["tipo"] == "compras" and item.get("qtd") else item["texto"]
    adicionar(item["tipo"], [t])
    tirar_meu(item["id"])
    return achados


# ------------------------------------------------------------------ tela
def _dia(i: dict[str, Any]) -> str:
    if not i.get("de"):
        return ""
    d = date.fromisoformat(i["de"])
    from modules.when import WEEKDAY_NAMES

    return "fim de semana" if i["ate"] > i["de"] else f"{WEEKDAY_NAMES[d.weekday()]}, {d:%d/%m}"


def para_tela() -> dict[str, Any]:
    """Tudo o que a casa pode ver, com o autor de cada item. Nada de so_meu.json passa por aqui."""
    from modules import access

    nomes: dict[str, str] = {}
    out: dict[str, Any] = {"ligado": access.familia() == "ligada"}
    for tipo in TIPOS:
        out[tipo] = [{"id": i["id"], "texto": i["texto"], "qtd": i.get("qtd") or "", "dia": _dia(i),
                      "autor": nomes.setdefault(i.get("autor") or "", nome(i.get("autor") or "")),
                      "mudado": nomes.setdefault(i["por"], nome(i["por"])) if i.get("mexido") else ""} for i in itens(tipo)]
    return out


def para_hud() -> Optional[dict[str, Any]]:
    planos = sorted((i for i in itens("planos") if i.get("de")), key=lambda i: i["de"])
    n = len(itens("compras"))
    if not n and not planos:
        return None
    return {"tipo": "casa", "n": n, "plano": f"{planos[0]['texto']} · {_dia(planos[0])}" if planos else ""}


async def avisar_telas() -> None:
    """Só diz que mudou: cada tela busca o que pode ver."""
    from core import runtime

    await runtime.manager.broadcast({"type": "familia"})


# ------------------------------------------------------------------ voltar ao modo família depois do rosto
QUIETO_S = 8
PAUSA_MAX_S = 300


async def voltar_depois(passo: float = 1.0) -> None:
    """O rosto liberou UM pedido pessoal. Terminada a conversa (sem fala nem pergunta pendente), a casa volta a ser
    visita: a próxima voz pode ser de outra pessoa."""
    import asyncio

    from core import confirm, session, speech
    from modules import access

    quieto = 0.0
    fim = time.monotonic() + PAUSA_MAX_S
    while quieto < QUIETO_S and time.monotonic() < fim:
        await asyncio.sleep(passo)
        if access.familia() != "pausada":
            return
        quieto = 0.0 if session.busy or session.speaking or confirm.pending() else quieto + 1.0
    if access.familia() == "pausada":
        access.enter_family()
        await speech.broadcast_access()
