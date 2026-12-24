"""Tela Hoje (V9.6.3): de 3 a 5 cartões com o que importa agora.

A central abria com telemetria, serviços, tarefas, clima, música e missões ao mesmo tempo. A tela Hoje mostra o que está
em andamento, o próximo compromisso, a pendência mais urgente, os lembretes do dia e o clima. O painel antigo continua
inteiro em "Painel completo".

Não guarda nada: lê a agenda e o clima do mesmo cache do HUD (modules/hud.py), as contas, os lembretes e a fila da
central de atenção. Quem filtra é o PC, não a tela: em visita ou no modo família nada pessoal sai daqui.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime
from typing import Any, Callable, Optional

log = logging.getLogger("jarvis.hoje")

MAX_CARTOES = 5
MODOS = {"gamer": "Modo Gamer", "estudio": "Modo Estúdio", "foco": "Modo Foco", "silencio": "Silêncio", "fora": "Fora de casa",
         "partida": "Jogando", "jogo": "Tela cheia", "noite": "Horário de silêncio"}
# (o que aparece, o que ele pede): frases que as habilidades já reconhecem
ATALHOS = {
    "gamer": [("Sair do Modo Gamer", "sai do modo gamer")],
    "estudio": [("Comecei a gravar", "comecei a gravar"), ("Marcar clipe", "marca esse clipe"), ("Terminei", "terminei de gravar")],
    "partida": [("Marcar clipe", "marca isso"), ("Parei de jogar", "parei de jogar")],
    "foco": [("O que você segurou?", "o que você segurou para mim?")],
    "silencio": [("Acabou o silêncio", "acabou o silêncio")],
    "noite": [("Vou dormir", "vou dormir")],
}
LIVRE = [("Resumo agora", "resumo"), ("Timer de 5 min", "timer de 5 minutos"), ("Tocar música", "tocar spotify")]
CASA = [("Lista da casa", "o que tem na lista da casa?")]


def _cartao(ident: str, icone: str, titulo: str, valor: str, detalhe: str = "", linhas: Optional[list[str]] = None, pedir: str = "",
            urgente: bool = False) -> dict[str, Any]:
    return {"id": ident, "icone": icone, "titulo": titulo, "valor": valor, "detalhe": detalhe, "linhas": linhas or [], "pedir": pedir,
            "urgente": urgente}


def _agora() -> Optional[dict]:
    """O que está em andamento: foco ou timer."""
    from modules import hud

    f = hud._foco(True)  # noqa: SLF001
    if f:
        return _cartao("agora", "◎", "Pausa do foco" if f["pausa"] else "Em foco", f["tarefa"] or "Sessão de foco", f"faltam {hud._minutos(f['resta'])}")  # noqa: SLF001
    t = hud._timer(True)  # noqa: SLF001
    return _cartao("agora", "⏱", "Timer", t["rotulo"] or "Em andamento", f"faltam {hud._minutos(t['resta'])}") if t else None  # noqa: SLF001


def _dia(d: date, hoje: date) -> str:
    n = (d - hoje).days
    if n < 0:
        return "venceu ontem" if n == -1 else f"venceu há {-n} dias"
    return "vence hoje" if n == 0 else "vence amanhã" if n == 1 else f"vence em {n} dias"


def _compromisso() -> Optional[dict]:
    from modules import hud

    c = hud._compromisso_bloco(True)  # noqa: SLF001
    if not c:
        return None
    em = datetime.fromtimestamp(c["em"])
    n = (em.date() - datetime.now().date()).days
    return _cartao("compromisso", "◷", "Próximo compromisso", c["titulo"], f"{'hoje' if n <= 0 else 'amanhã' if n == 1 else em.strftime('%d/%m')}, às {em:%H:%M}",
                   pedir="minha agenda")


def _pendencia() -> Optional[dict]:
    """A mais urgente: conta vencida ou vencendo; sem conta, o que a central de atenção guardou."""
    from modules import hud
    from skills import contas

    hoje = date.today()
    achadas = []
    for c in contas._load()["contas"]:  # noqa: SLF001
        p = contas._proximo(c, hoje)  # noqa: SLF001
        if p and (p[1] - hoje).days <= 3:
            achadas.append((p[1], str(c["nome"])))
    if achadas:
        achadas.sort()
        venc, nome = achadas[0]
        mais = len(achadas) - 1
        return _cartao("pendencia", "!", "Pendência", nome[:1].upper() + nome[1:], _dia(venc, hoje) + (f" · e mais {mais}" if mais else ""),
                       [f"{n[:1].upper()}{n[1:]}: {_dia(v, hoje)}" for v, n in achadas[:5]], "quais contas vencem essa semana?", (venc - hoje).days <= 0)
    a = hud._avisos(titulo=True)  # noqa: SLF001
    if not a:
        return None
    return _cartao("pendencia", "!", "Guardei para o senhor", "1 aviso" if a["n"] == 1 else f"{a['n']} avisos", a["titulo"], pedir="o que você segurou para mim?")


def _lembretes() -> Optional[dict]:
    from modules import hud, reminders

    hoje, itens = date.today(), []
    for r in reminders.get_reminders(only_pending=True):
        try:
            em = datetime.fromisoformat(str(r.get("data_hora") or "")[:19])
        except ValueError:
            continue
        if em.date() <= hoje:
            itens.append((em, hud._limpo(r.get("texto") or "") or "Lembrete"))  # noqa: SLF001 - o que parece senha não aparece
    if not itens:
        return None
    itens.sort()
    mais = len(itens) - 1
    return _cartao("lembretes", "⏰", "Lembretes de hoje", itens[0][1], f"às {itens[0][0]:%H:%M}" + (f" · e mais {mais}" if mais else ""),
                   [f"{em:%H:%M} · {t}" for em, t in itens[:6]], "quais são meus lembretes?")


def _clima() -> Optional[dict]:
    from modules import hud

    c = hud._bloco("clima")  # noqa: SLF001
    if not c:
        return None
    return _cartao("clima", "☁", "Clima", f"{c['temp']}°", f"{c['texto']} · {c['min']}° a {c['max']}°", pedir="como está o clima?")


def _casa() -> Optional[dict]:
    from modules import familia

    b = familia.para_hud()
    if not b:
        return None
    valor = f"{b['n']} na lista" if b["n"] else b["plano"]
    return _cartao("casa", "⌂", "Casa", valor, b["plano"] if b["n"] else "", pedir="o que tem na lista da casa?")


def _tenta(fn: Callable[[], Optional[dict]]) -> Optional[dict]:
    try:
        return fn()
    except Exception:  # noqa: BLE001 - uma fonte fora do ar tira só o cartão dela
        log.exception("Tela Hoje: o cartão %s falhou", fn.__name__)
        return None


def montar() -> dict[str, Any]:
    from modules import access, atencao

    estado = access.effective_state()
    if access.familia() == "ligada":
        return {"acesso": "familia", "modo": None, "cartoes": [c for c in (_tenta(_casa), _tenta(_clima)) if c], "atalhos": _atalhos(CASA)}
    if estado != access.UNLOCKED:
        return {"acesso": "visita" if estado == access.GUEST else "travada", "modo": None, "cartoes": [c for c in (_tenta(_clima),) if c], "atalhos": []}
    ctx = atencao.contexto()
    cartoes = [c for c in (_tenta(f) for f in (_agora, _pendencia, _compromisso, _lembretes, _clima)) if c]
    # o que já venceu vem antes de tudo; depois, a agenda antes da pendência que ainda pode esperar
    ordem = {"agora": 1, "compromisso": 2, "pendencia": 3, "lembretes": 4, "clima": 5}
    cartoes.sort(key=lambda c: 0 if c["urgente"] else ordem[c["id"]])
    return {"acesso": "aberto", "modo": {"id": ctx, "rotulo": MODOS[ctx]} if ctx in MODOS else None, "cartoes": cartoes[:MAX_CARTOES],
            "atalhos": _atalhos(ATALHOS.get(ctx, LIVRE))}


def _atalhos(itens: list[tuple[str, str]]) -> list[dict[str, str]]:
    return [{"rotulo": r, "pedir": p} for r, p in itens]


async def para_tela() -> dict[str, Any]:
    from modules import hud

    dados = await asyncio.to_thread(montar)
    hud.pedir_dados({"clima", "compromisso"} if dados["acesso"] == "aberto" else {"clima"})
    return dados
