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
from datetime import date, datetime, timedelta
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
# Modo Fã e Modo Torcedor não são contextos da central de atenção: valem quando nada acima está em andamento
FA = [("Quanto falta?", "quanto falta para a sessão?"), ("Checklist da sessão", "checklist da sessão")]
TORCEDOR = [("Escalação", "escalação do {time}")]
LIVRE = [("Resumo agora", "resumo"), ("Timer de 5 min", "timer de 5 minutos"), ("Tocar música", "tocar spotify")]
CASA = [("Lista da casa", "o que tem na lista da casa?")]


def _cartao(ident: str, icone: str, titulo: str, valor: str, detalhe: str = "", linhas: Optional[list[str]] = None, pedir: str = "",
            urgente: bool = False, fonte: str = "") -> dict[str, Any]:
    from modules import hud

    lido = hud.lido_em(fonte) if fonte else 0.0  # V9.6.3: a fonte parou de responder: o cartão diz de quando é
    quando = datetime.fromtimestamp(lido)
    velho = f"Não atualizou desde {quando:%H:%M}" if lido else ""
    if lido and quando.date() != datetime.now().date():
        velho = f"Não atualizou desde {quando:%d/%m %H:%M}"  # só a hora fazia o dado de ontem parecer de hoje
    return {"velho": velho, "id": ident, "icone": icone, "titulo": titulo, "valor": valor, "detalhe": detalhe, "linhas": linhas or [], "pedir": pedir,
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


def _quando(em: datetime, hoje: date) -> str:
    return f"{'ontem' if (hoje - em.date()).days == 1 else em.strftime('%d/%m')}, às {em:%H:%M}"


def _compromisso() -> Optional[dict]:
    from modules import hud

    c = hud._compromisso_bloco(True)  # noqa: SLF001
    if not c:
        return None
    em = datetime.fromtimestamp(c["em"])
    n = (em.date() - datetime.now().date()).days
    return _cartao("compromisso", "◷", "Próximo compromisso", c["titulo"], f"{'hoje' if n <= 0 else 'amanhã' if n == 1 else em.strftime('%d/%m')}, às {em:%H:%M}",
                   pedir="minha agenda", fonte="compromisso")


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
    # V9.6.3: o de ontem aparecia como "às 21:00", igual ao de hoje. Agora os de hoje vêm primeiro e o vencido leva a data
    itens.sort()
    de_hoje = [i for i in itens if i[0].date() == hoje]
    vencidos = [i for i in itens if i[0].date() < hoje][::-1]
    n, v = len(de_hoje) - 1, len(vencidos)
    linhas = [f"{em:%H:%M} · {t}" for em, t in de_hoje] + [f"Venceu {_quando(em, hoje)} · {t}" for em, t in vencidos]
    if de_hoje:
        em, texto = de_hoje[0]
        detalhe = f"às {em:%H:%M}" + (f" · e mais {n}" if n else "") + (f" · {v} {'vencido' if v == 1 else 'vencidos'}" if v else "")
        return _cartao("lembretes", "⏰", "Lembretes de hoje", texto, detalhe, linhas[:6], "quais são meus lembretes?")
    em, texto = vencidos[0]
    return _cartao("lembretes", "⏰", "Lembrete vencido", texto, f"venceu {_quando(em, hoje)}" + (f" · e mais {v - 1}" if v > 1 else ""), linhas[:6],
                   "quais são meus lembretes?")


def _clima() -> Optional[dict]:
    from modules import hud

    c = hud._bloco("clima")  # noqa: SLF001
    if not c:
        return None
    return _cartao("clima", "☁", "Clima", f"{c['temp']}°", f"{c['texto']} · {c['min']}° a {c['max']}°", pedir="como está o clima?", fonte="clima")


def _casa() -> Optional[dict]:
    from modules import familia

    b = familia.para_hud()
    if not b:
        return None
    valor = f"{b['n']} na lista" if b["n"] else b["plano"]
    return _cartao("casa", "⌂", "Casa", valor, b["plano"] if b["n"] else "", pedir="o que tem na lista da casa?")


def _saude() -> Optional[dict]:
    """V9.6.3 (Baymax): só diz que há um check-in ou um registro; o que é fica na tela do diário."""
    from modules import diario_saude, prefs

    from core import voice_route

    if diario_saude.com_visita() or voice_route.is_remote():  # V9.6.3 (mobile): nem que existe um registro
        return None
    p = prefs.get_all()
    try:
        diario_saude.ler()
    except diario_saude.DiarioFechado:
        return None  # a página Memória explica; aqui, um erro por minuto só encheria o log
    if p.get("checkin_saude") and diario_saude.checkin_pendente():
        titulo = {"sono": "Como foi a noite?", "ontem": "E ontem, como foi?"}[diario_saude.primeiro_passo() or "ontem"] if diario_saude.manha_pendente() else "Como você está?"  # V9.6.5
        return _cartao("checkin", "♡", "Check-in", titulo, "leva dez segundos", pedir="abre o check-in")
    if p.get("saude_cartao_hoje"):
        ontem = (datetime.now() - timedelta(days=1)).isoformat()
        n = sum(1 for r in diario_saude.registros() if r["em"] >= ontem)
        if n:
            return _cartao("checkin", "♡", "Seu diário", "1 registro recente" if n == 1 else f"{n} registros recentes", pedir="abre meu diário de saúde")
    return None


def _tenta(fn: Callable[[], Optional[dict]]) -> Optional[dict]:
    try:
        return fn()
    except Exception:  # noqa: BLE001 - uma fonte fora do ar tira só o cartão dela
        log.exception("Tela Hoje: o cartão %s falhou", fn.__name__)
        return None


def _pc_no_celular() -> Optional[dict[str, str]]:
    """V9.6.3 (mobile): a linha do estado do PC. Só para outro aparelho: na tela do próprio PC seria óbvio."""
    from core import voice_route

    if not voice_route.is_remote():
        return None
    texto = "PC ligado"
    try:
        import psutil

        texto += f" · memória em {psutil.virtual_memory().percent:.0f}%"
    except Exception:  # noqa: BLE001 - sem a medida, a linha diz só o que se sabe
        log.exception("Tela Hoje: não li a memória do PC")
    return {"estado": "ligado", "texto": f"{texto} · {datetime.now():%H:%M}"}


def montar() -> dict[str, Any]:
    from modules import access, atencao

    estado = access.effective_state()
    if access.familia() == "ligada":
        return {"acesso": "familia", "modo": None, "cartoes": [c for c in (_tenta(_casa), _tenta(_clima)) if c], "atalhos": _atalhos(CASA)}
    if estado != access.UNLOCKED:
        return {"acesso": "visita" if estado == access.GUEST else "travada", "modo": None, "cartoes": [c for c in (_tenta(_clima),) if c], "atalhos": []}
    ctx = atencao.contexto()
    cartoes = [c for c in (_tenta(f) for f in (_agora, _pendencia, _compromisso, _lembretes, _saude, _clima)) if c]
    # o que já venceu vem antes de tudo; depois, a agenda antes da pendência que ainda pode esperar
    ordem = {"agora": 1, "compromisso": 2, "pendencia": 3, "lembretes": 4, "checkin": 5, "clima": 6}
    cartoes.sort(key=lambda c: 0 if c["urgente"] else ordem[c["id"]])
    return {"acesso": "aberto", "modo": {"id": ctx, "rotulo": MODOS[ctx]} if ctx in MODOS else None, "cartoes": cartoes[:MAX_CARTOES],
            "atalhos": _atalhos(_com_o_ano(ATALHOS.get(ctx) or _do_modo())), "pc": _tenta(_pc_no_celular)}


def _fim_de_ano() -> list[tuple[str, str]]:
    """V9.6.4: no dia 31/12, um botão para a retrospectiva. Só botão: ela não fala nem aparece sozinha."""
    from modules import festas

    hoje = date.today()
    return [("Retrospectiva do ano", "retrospectiva do ano")] if (hoje.month, hoje.day) == (12, 31) and festas.tema(hoje)["festa"] else []


def _com_o_ano(lista: list) -> list:
    """O que está em andamento continua na frente."""
    return [*lista[:2], *(_tenta(_fim_de_ano) or []), *lista[2:]]


def _do_modo() -> list[tuple[str, str]]:
    from modules import prefs, sports_provider

    p = prefs.get_all()
    fa = p.get("modo_fa") or {}
    if fa.get("ativo") and not fa.get("assistido"):
        return FA + LIVRE[:1]
    if p.get("fan_mode_enabled"):
        itens = [(r, f.format(time=sports_provider._team(p.get("fan_team") or "palmeiras")["name"])) for r, f in TORCEDOR]  # noqa: SLF001
        return itens + LIVRE[:2]
    return LIVRE


def _atalhos(itens: list[tuple[str, str]]) -> list[dict[str, str]]:
    return [{"rotulo": r, "pedir": p} for r, p in itens]


async def para_tela() -> dict[str, Any]:
    from modules import hud

    dados = await asyncio.to_thread(montar)
    hud.pedir_dados({"clima", "compromisso"} if dados["acesso"] == "aberto" else {"clima"})
    return dados
