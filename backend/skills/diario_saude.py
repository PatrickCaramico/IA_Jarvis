"""Diário de saúde (V9.6.3, Atualização Baymax): check-in do dia, relato de dor e o resumo da semana.

- V9.6.5: uma vez por dia, depois do "bom dia" (ou às 10h, ou na hora escolhida), só com o senhor livre: como foi a noite e como foi ontem.
  "Hoje não" encerra; só guarda depois do "sim". "Abre o check-in" pergunta como ele está, a qualquer hora.
- "Estou com dor de cabeça": pergunta o nível, o lugar, desde quando e o que já tomou, e mostra o ponto no corpo em holograma.
  Só guarda depois do "é isso". "Mais para cima", "dos dois lados" e o toque corrigem.
- Modo Sintoma (24/12): "Jarvis, sintoma" ou "estou com febre". Poucas perguntas, todas puláveis; holograma só para o que tem lugar.
- A voz pergunta, mas não repete nenhuma resposta; a tela busca os dados por rota protegida. Nada vai para IA nenhuma.
Dados, cifra e regras: modules/diario_saude.py. As skills são `sensivel=True`: a frase não fica em lugar nenhum.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from core.skills import Permission, SkillContext, SkillResult, service, skill
from modules import datas_especiais, diario_saude as ds, phrases, so_no_pc

log = logging.getLogger("jarvis.skills.diario_saude")
OLHA_S = 30
_J = r"^(?:jarvis\s+)?"
SO_SEU = so_no_pc.SO_DONO
FECHADO = "Não consigo abrir o seu diário neste Windows, senhor. A página Memória mostra o que dá para fazer."
PERGUNTAS = {
    "tipo": "O que o senhor está sentindo? Pode tocar na tela.",
    "qual": "O que é, em poucas palavras?",
    "nivel": "De 0 a 10, qual é o nível?",
    "onde": "Onde dói exatamente? Pode tocar no corpo que está na tela.",
    "lado": "De que lado: direito, esquerdo ou nos dois?",
    "desde": "Desde quando, senhor?",
    "confirmar": "Marquei na tela o que entendi. É isso, senhor?",
}
CONSULTA = "Isso já apareceu outras vezes. Vale conversar com um profissional de saúde. Quer que eu anote para a consulta?"
REVER = f"Anotado, senhor. Quer que eu pergunte de novo em {ds.REVER_H} horas?"
REMEDIO = re.compile(r"\b(?:o\s+que|qual|que\s+remedio|posso|devo|preciso)\b.*\b(?:tomar|tomo|remedio|dose)\b")


async def avisar_tela(aba: str = "") -> None:
    """A tela abre (com aba) ou só relê. O aviso nunca leva dado: ela busca em /api/diario-saude."""
    from core import runtime, voice_route

    # client_id: só o aparelho que pediu abre a janela (null = o próprio PC). As outras telas abertas não mostram nada.
    await runtime.manager.broadcast({"type": "diario_saude", "aba": aba, "client_id": voice_route.current()})


def _r(fala: str, ok: bool = True) -> SkillResult:
    return SkillResult(speech=fala, ok=ok)


def _barrado() -> Optional[SkillResult]:
    return _r(SO_SEU, False) if ds.com_visita() else None


def oferecer_confirmacao() -> None:
    from core import confirm

    confirm.offer("skill", {"name": "saude_salvar_dor", "args": {}, "message": "", "saude": "dor"})


def esquecer_confirmacao() -> None:
    """Confirmou, corrigiu ou cancelou pela tela: o "sim" falado não vale mais para a pergunta antiga."""
    from core import confirm, session

    acao = confirm.pending()
    if acao and (acao["data"] or {}).get("saude"):
        session.pending_action = None


async def _seguir(inicio: str = "", aba: str = "dor", so_isso: bool = False) -> SkillResult:
    a = ds.aberto()
    await avisar_tela(aba)
    if not a or so_isso:
        return _r(inicio or "Pronto, senhor.")
    esquecer_confirmacao()
    if a["passo"] == "confirmar":
        oferecer_confirmacao()
    return _r(f"{inicio} {pergunta(a)}".strip())


def pergunta(a: dict[str, Any]) -> str:
    return ds.TIPOS[a["tipo"]][2] if a["passo"] == "tomou" else PERGUNTAS[a["passo"]]


async def guardar() -> str:
    """Salva o relato confirmado e diz a fala (com a oferta da consulta, quando couber)."""
    from core import confirm

    esquecer_confirmacao()
    r = await asyncio.to_thread(ds.salvar)
    await avisar_tela("dor")
    if not r["sugestao"]:
        confirm.offer("skill", {"name": "saude_rever", "args": {}, "message": "", "saude": "rever"})
        antes = await asyncio.to_thread(ds.rever_marcado)
        return f"{REVER} Isso troca o que combinamos para as {antes}." if antes else REVER
    confirm.offer("skill", {"name": "saude_consulta", "args": {"sugestao": r["sugestao"]["id"]}, "message": "", "saude": "consulta"})
    return f"Anotado, senhor. {CONSULTA}"


# ------------------------------------------------------------------ dor
@skill(
    name="saude_relatar_dor",
    title="anotar um sintoma",
    description="Abre o Modo Sintoma: anota dor, cansaço, enjoo, tontura, febre ou outro sintoma que o usuário relatou.",
    permission=Permission.ACTION,
    timeout=8,
    llm=False,
    sensivel=True,
    parse=lambda norm, original: {"relato": original[:300]} if ds.e_relato(norm) or ds.e_sintoma(norm) else None,
    params={"type": "object", "properties": {"relato": {"type": "string", "maxLength": 300}}, "required": ["relato"]},
    examples=["Jarvis, sintoma", "estou com febre", "estou com dor de cabeça", "meu joelho direito está doendo, nível 4"],
)
async def saude_relatar_dor(ctx: SkillContext, relato: str) -> SkillResult:
    if barrado := _barrado():
        return barrado
    a = await asyncio.to_thread(ds.relatar, relato)
    inicio = "Sinto muito, senhor." if a["tipo"] else ""
    if REMEDIO.search(ctx.norm):
        inicio = "Remédio eu não indico, senhor: isso é com médico ou farmacêutico. Posso anotar o que sente."
    return await _seguir(inicio)


def _parse_resposta(norm: str, original: str) -> Optional[dict]:
    return {"resposta": original[:300]} if ds.interpretar(original) is not None else None


@skill(
    name="saude_resposta_dor",
    title="completar o relato de dor",
    description="Completa ou corrige o relato de dor aberto na tela.",
    permission=Permission.ACTION,
    timeout=8,
    llm=False,
    sensivel=True,
    parse=_parse_resposta,
    params={"type": "object", "properties": {"resposta": {"type": "string", "maxLength": 300}}, "required": ["resposta"]},
    examples=["(durante o relato) nível 6", "mais para baixo", "dos dois lados"],
)
async def saude_resposta_dor(ctx: SkillContext, resposta: str) -> SkillResult:
    if barrado := _barrado():
        return barrado
    m = ds.interpretar(resposta)
    if m is None:
        return _r("Esse relato já tinha fechado, senhor. Nada foi guardado.", False)
    if m.get("cancelar"):
        do_checkin = (ds.aberto() or {}).get("checkin")
        ds.fechar()
        if do_checkin and await asyncio.to_thread(ds.checkin_aberto) == "dia":  # "mal", mas sem sintoma: segue o check-in de onde parou
            await avisar_tela("checkin")
            return _r(f"Tudo bem, senhor. {ds.PERGUNTA_DIA}")
        esquecer_confirmacao()
        await avisar_tela()
        return _r("Tudo bem, senhor. Não anotei nada.")
    if m.get("aviso"):
        return _r(m["aviso"])
    corrigiu = (ds.aberto() or {}).get("passo") == "confirmar"
    ds.ajustar(m)
    return await _seguir("Corrigido." if corrigiu else "")


@skill(
    name="saude_salvar_dor",
    title="guardar o relato de dor",
    description="Guarda o relato de dor que o usuário confirmou.",
    permission=Permission.ACTION,
    timeout=8,
    llm=False,
    sensivel=True,
    examples=["(depois de ver na tela) sim"],
)
async def saude_salvar_dor(ctx: SkillContext) -> SkillResult:
    if barrado := _barrado():
        return barrado
    try:
        return _r(await guardar())
    except ValueError:
        return _r("Esse relato já tinha fechado, senhor. Nada foi guardado.", False)


@skill(
    name="saude_consulta",
    title="anotar para a consulta",
    description="Anota para a consulta a dor que voltou várias vezes.",
    permission=Permission.ACTION,
    timeout=8,
    llm=False,
    sensivel=True,
    params={"type": "object", "properties": {"sugestao": {"type": "string", "maxLength": 20}}},
    examples=["(depois da pergunta) sim"],
)
async def saude_consulta(ctx: SkillContext, sugestao: str = "") -> SkillResult:
    if barrado := _barrado():
        return barrado
    feito = await asyncio.to_thread(ds.responder_sugestao, True, sugestao)
    await avisar_tela()
    return _r("Anotado para a consulta, senhor. Está na página Memória." if feito else ds.SUGESTAO_VENCEU, feito)


@skill(
    name="saude_rever",
    title="lembrar de rever o sintoma",
    description="Combina de perguntar de novo, em algumas horas, como o usuário está.",
    permission=Permission.ACTION,
    timeout=8,
    llm=False,
    sensivel=True,
    examples=["(depois da pergunta) sim"],
)
async def saude_rever(ctx: SkillContext) -> SkillResult:
    if barrado := _barrado():
        return barrado
    feito = await asyncio.to_thread(ds.marcar_rever)
    ds.encerrar()
    await avisar_tela()
    trocou = " Esse vale no lugar do anterior." if feito == "trocou" else ""
    return _r(f"Combinado, senhor. Pergunto em {ds.REVER_H} horas, só se o senhor estiver livre.{trocou}" if feito else "Esse registro já não está mais aqui, senhor. Não marquei nada.", bool(feito))


async def recusar(o_que: str, norm: str) -> str:
    """O "não" às perguntas do diário (core/confirm.py chama)."""
    if o_que == "consulta":
        feito = await asyncio.to_thread(ds.responder_sugestao, False)
        await avisar_tela()
        return "Certo, senhor. Não toco mais nesse assunto." if feito else "Certo, senhor. Não anotei."
    if o_que == "rever":
        ds.encerrar()
        await avisar_tela()
        return "Certo, senhor. Melhoras."
    if o_que == "pausa":
        return "Certo, senhor. Pergunto só uma vez por semana."
    if o_que == "manha" and norm in {"nao", "negativo"}:  # revisão do #266: "não" a "é isso?" jogava fora o dia inteiro
        # revisão do #268: o prazo volta ao começo (senão o rascunho vencia no meio da correção) e a tela relê o passo
        tem = await asyncio.to_thread(lambda: bool(ds.rascunho() and ds.renovar()))
        await avisar_tela("checkin")
        if not tem:
            return "Essas respostas já tinham vencido, senhor. Nada foi guardado."
        return "O que eu corrijo, senhor? Diga como dormiu ou conte ontem de novo. Para não guardar nada, diga: deixa pra lá."
    if o_que == "manha":
        await asyncio.to_thread(ds.hoje_nao)
        await avisar_tela()
        return "Tudo bem, senhor. Não guardei nada."
    if norm in {"nao", "negativo"}:  # "não" a "é isso?": o relato continua aberto para corrigir
        return "O que eu corrijo, senhor? Toque na tela, ou diga o nível, o lugar ou o lado."
    ds.fechar()
    await avisar_tela()
    return "Tudo bem, senhor. Não anotei nada."


# ------------------------------------------------------------------ check-in
@skill(
    name="saude_checkin",
    title="check-in do dia",
    description="Abre o check-in do dia: como o usuário está se sentindo.",
    permission=Permission.ACTION,
    timeout=8,
    llm=False,
    sensivel=True,
    triggers=[_J + r"(?:(?:abre|abrir|faz|fazer|vamos\s+fazer|quero\s+fazer|bora\s+fazer|mostra)\s+)?(?:(?:o|um|meu)\s+)?check\s*in(?:\s+(?:do\s+dia|de\s+hoje|diario))?$"],
    examples=["abre o check-in"],
)
async def saude_checkin(ctx: SkillContext) -> SkillResult:
    if barrado := _barrado():
        return barrado
    passo = await asyncio.to_thread(ds.retomar, _segunda())  # a da manhã ficou no meio: volta para onde parou, com o rascunho
    if passo:
        return _r(await _fala_da_manha(passo))
    await asyncio.to_thread(lambda: ds.marcar_perguntado(avulso=True))
    await avisar_tela("checkin")
    return _r(ds.PERGUNTA)


def _segunda() -> bool:
    from modules import prefs

    return bool(prefs.get_all().get("checkin_saude_dia", True))


async def _fala_da_manha(passo: str) -> str:
    """Mostra o passo na tela e devolve a pergunta dele."""
    from core import confirm

    esquecer_confirmacao()
    if passo == "confirmar":
        confirm.offer("skill", {"name": "saude_guardar_manha", "args": {}, "message": "", "saude": "manha"})
    await avisar_tela("checkin")
    return {"sono": phrases.frase("manha_sono"), "ontem": pergunta_de_ontem()}.get(passo, ds.CONFIRMA_MANHA)


NAO_ENTENDI = "Não peguei bem, senhor, e não anotei. {} Para fazer outro pedido agora, diga antes: hoje não."
REPETE = {"sono": "A noite foi boa, mais ou menos ou ruim?", "ontem": "Uma frase sobre ontem basta.", "como": "O senhor está bem, cansado, estressado ou mal?"}


async def _repetir() -> str:
    """A frase não era ordem nem uma resposta que eu entenda: pergunto de novo. Ela não vai para log, conversa nem IA."""
    passo = await asyncio.to_thread(ds.renovar)
    if passo == "confirmar":
        return await _fala_da_manha(passo)
    return NAO_ENTENDI.format(REPETE.get(passo, "Pode tocar na tela."))


def pergunta_de_ontem(agora: Optional[datetime] = None) -> str:
    """"E ontem, Natal, como foi?": lembra a data, sem dizer nome de ninguém."""
    data = datas_especiais.nome((agora or datetime.now()).date() - timedelta(days=1))
    return phrases.frase("manha_ontem_data", data=data) if data else phrases.frase("manha_ontem")


async def _responder_manha(r: dict[str, Any]) -> str:
    """V9.6.5: sono, ontem e a confirmação. A voz nunca repete a resposta; o rascunho aparece só na tela."""
    from modules import wellbeing

    texto = str(r.get("ontem") or "")
    socorro = (wellbeing.crisis_reply(texto) or ds.emergencia(texto)) if texto else None
    if socorro:
        await asyncio.to_thread(ds.hoje_nao)
        esquecer_confirmacao()
        await avisar_tela()
        return socorro
    passo = await asyncio.to_thread(ds.responder_manha, r, _segunda())
    if not passo:
        esquecer_confirmacao()
        await avisar_tela()
        return "Tudo bem, senhor. Hoje não pergunto mais."
    fala = await _fala_da_manha(passo)
    return f"Certo, senhor. {fala}" if passo == "ontem" else fala


@skill(
    name="saude_guardar_manha",
    title="guardar as respostas da manhã",
    description="Guarda no diário as respostas da manhã que o usuário confirmou.",
    permission=Permission.ACTION,
    timeout=8,
    llm=False,
    sensivel=True,
    examples=["(depois de ver na tela) sim"],
)
async def saude_guardar_manha(ctx: SkillContext) -> SkillResult:
    if barrado := _barrado():
        return barrado
    return _r(await guardar_manha())


async def guardar_manha() -> str:
    esquecer_confirmacao()
    try:
        await asyncio.to_thread(ds.guardar_manha)
    except ValueError as exc:
        return f"{exc}"
    await avisar_tela("checkin")
    return "Guardado só aqui, senhor. Obrigado por contar."


async def responder(r: dict[str, Any]) -> str:
    """Aplica uma resposta do check-in (voz ou toque) e devolve a fala. Nenhuma fala repete o que foi respondido."""
    from modules import prefs, wellbeing

    if r.get("repete"):
        return await _repetir()
    if r.get("nao"):
        tinha = bool(ds.rascunho())
        await asyncio.to_thread(ds.hoje_nao)
        esquecer_confirmacao()
        await avisar_tela()
        return "Tudo bem, senhor. Não guardei nada." if tinha else "Tudo bem, senhor. Hoje não pergunto mais."
    if any(k in r for k in ("sono", "energia", "ontem", "pular")):
        return await _responder_manha(r)
    if r.get("estado"):
        segunda = bool(prefs.get_all().get("checkin_saude_dia", True))
        await asyncio.to_thread(ds.responder, r["estado"], None, segunda)
        if r["estado"] == "com_dor":
            await asyncio.to_thread(ds.relatar, "")
            return (await _seguir("Sinto muito, senhor.")).speech
        if r["estado"] == "mal":  # V9.6.3: pode ser um sintoma ou só um dia ruim; quem diz é ele
            await asyncio.to_thread(ds.perguntar_sintoma)
            return (await _seguir("Sinto muito, senhor. Se for um sintoma, toque na tela ou me diga; se não, diga não.", so_isso=True)).speech
        await avisar_tela("checkin")
        inicio = "Obrigado por contar, senhor."
        return f"{inicio} {ds.PERGUNTA_DIA}" if segunda else inicio
    dia = str(r.get("dia") or "")
    if not dia.strip():  # V9.6.3 (revisão do #226): vazio não é resposta; só "pular" fecha sem texto
        return ds.PERGUNTA_DIA if ds.checkin_aberto() == "dia" else ds.PERGUNTA
    socorro = wellbeing.crisis_reply(dia) or ds.emergencia(dia)  # escrito na tela, não passa pela conversa
    await asyncio.to_thread(ds.contar_dia, "" if socorro else dia)
    await avisar_tela("checkin")
    return socorro or "Guardado só aqui, senhor. Obrigado por contar."


@skill(
    name="saude_dia_contado",
    title="ouvir como foi o dia",
    description="O usuário contou como foi o próprio dia ou a festa, sem a pergunta aberta.",
    permission=Permission.READ,
    timeout=5,
    llm=False,
    sensivel=True,
    parse=lambda _norm, original: {} if ds.fala_do_dia(original) and not ds.checkin_aberto() and ("?" in original or not ds.sono_na_frase(original, solto=True)) else None,
    examples=["a ceia foi ótima"],
)
def saude_dia_contado(ctx: SkillContext) -> SkillResult:
    """V9.6.5 (revisão do #268): sem a pergunta aberta, a frase ia para a conversa e a IA. Aqui ela para, e digo como guardar."""
    return _barrado() or _r("Isso fica só entre nós, senhor. Se quiser guardar no diário, diga: abre o check-in.")


@skill(
    name="saude_responder_checkin",
    title="responder o check-in",
    description="Responde o check-in do dia que está aberto.",
    permission=Permission.ACTION,
    timeout=8,
    llm=False,
    sensivel=True,
    parse=lambda _norm, original: ds.resposta_ao_checkin(original),
    params={"type": "object", "properties": {"estado": {"type": "string", "enum": sorted(ds.ESTADOS)}, "dia": {"type": "string", "maxLength": 200},
                                             "nao": {"type": "string"}, "pular": {"type": "string"}, "repete": {"type": "string"}, "sono": {"type": "string", "enum": list(ds.SONO)},
                                             "energia": {"type": "integer", "minimum": 1, "maximum": 5}, "ontem": {"type": "string", "maxLength": 200}}},
    examples=["(depois da pergunta) estou bem", "hoje não"],
)
async def saude_responder_checkin(ctx: SkillContext, **r: Any) -> SkillResult:
    return _barrado() or _r(await responder(r))


_HORARIO = re.compile(_J + r"(?:(?:faz|quero|coloca|marca|muda|me\s+pergunta)\s+)?(?:(?:o|um|meu)\s+)?check\s*in\s+(?:todos?\s+(?:os\s+)?dias?\s+)?(?:para\s+)?(?:as|a|pras)\s+"
                           r"(?P<h>\d{1,2})(?:(?:\s*h(?:oras)?|\s+e|\s)\s*(?P<m>\d{1,2}|meia)?)?(?:\s+todos?\s+(?:os\s+)?dias?)?$")
_PARA = re.compile(_J + r"(?:pausa|pausar|desliga|desligar|para\s+com|para|cancela|nao\s+quero\s+mais)\s+(?:(?:o|os|meu)\s+)?check\s*ins?(?:\s+(?:diario|do\s+dia))?$")
_BOM_DIA = re.compile(_J + r"(?:(?:faz|quero|coloca|muda|me\s+pergunta)\s+)?(?:(?:o|um|meu)\s+)?(?:check\s*in\s+)?(?:para\s+)?(?:logo\s+)?(?:depois|junto)\s+(?:do|com\s+o)\s+bom\s+dia$")
_SONO_AS = re.compile(r"^(jarvis\s+)?(?:me\s+)?(?:pergunta|pergunte)\s+(?:como\s+foi\s+(?:a\s+|minha\s+)?noite|(?:d[oe]\s+)?(?:meu\s+)?sono|como\s+(?:eu\s+)?dormi)\s+(?=(?:as|depois|junto)\b)")
_VOLTA = re.compile(_J + r"(?:volta|voltar|liga|ligar|retoma|ativa)\s+(?:com\s+)?(?:(?:o|os|meu)\s+)?check\s*ins?(?:\s+(?:diario|do\s+dia))?$")


def _parse_horario(norm: str, _original: str) -> Optional[dict]:
    if _PARA.match(norm):
        return {"hora": "desligar"}
    if _VOLTA.match(norm):
        return {"hora": "ligar"}
    norm = _SONO_AS.sub("check in ", norm)  # "me pergunta como foi a noite às 9h"
    if _BOM_DIA.match(norm) and "check" in norm.replace(" ", ""):
        return {"hora": "bom_dia"}
    m = _HORARIO.match(norm)
    if not m:
        return None
    h, mi = int(m.group("h")), 30 if m.group("m") == "meia" else int(m.group("m") or 0)
    return {"hora": f"{h:02d}:{mi:02d}"} if h < 24 and mi < 60 else None


@skill(
    name="saude_checkin_horario",
    title="horário do check-in",
    description="Escolhe o horário do check-in diário, pausa ou volta a perguntar.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_horario,
    params={"type": "object", "properties": {"hora": {"type": "string", "description": "HH:MM, \"bom_dia\", \"ligar\" ou \"desligar\""}}, "required": ["hora"]},
    examples=["check-in todo dia às 9h", "check-in depois do bom dia", "pausa o check-in"],
)
async def saude_checkin_horario(ctx: SkillContext, hora: str) -> SkillResult:
    from core import runtime
    from modules import prefs

    if hora == "desligar":
        patch, fala = {"checkin_saude": False}, "Check-in pausado, senhor. Para voltar, diga: volta com o check-in."
    elif hora == "ligar":
        patch, fala = {"checkin_saude": True}, "Combinado, senhor. Volto a perguntar uma vez por dia, só se o senhor estiver livre."
    elif hora == "bom_dia":
        patch, fala = {"checkin_saude": True, "checkin_saude_bom_dia": True}, "Combinado, senhor. Pergunto logo depois do bom dia. \"Hoje não\" sempre vale."
    elif re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", hora):
        patch, fala = {"checkin_saude": True, "checkin_saude_bom_dia": False, "checkin_saude_hora": hora}, f"Combinado, senhor: pergunto às {hora}, só se o senhor estiver livre. \"Hoje não\" sempre vale."
    else:
        return _r("Não entendi o horário, senhor. Diga, por exemplo: check-in todo dia às 9h.", False)
    await asyncio.to_thread(prefs.update, patch)
    await runtime.manager.broadcast({"type": "prefs_updated", **patch})
    return _r(fala)


# ------------------------------------------------------------------ ver na tela
@skill(
    name="saude_semana",
    title="resumo da semana na tela",
    description="Mostra na tela o resumo simples da semana: check-ins, dor e sono.",
    permission=Permission.READ,
    timeout=5,
    llm=False,
    sensivel=True,
    triggers=[_J + r"(?:(?:me\s+)?(?:mostra|abre|faz|quero\s+ver)\s+)?(?:(?:o|meu)\s+)?resumo\s+(?:da\s+)?(?:(?:minha\s+)?saude\s+(?:da|na|dessa)\s+semana|da\s+semana\s+de\s+saude|de\s+saude(?:\s+da\s+semana)?)$",
              _J + r"como\s+(?:foi|esta|anda)\s+(?:a\s+)?minha\s+saude(?:\s+(?:essa|esta|na|nesta|nessa)\s+semana)?$",
              _J + r"como\s+(?:foi|esta|ta|anda)\s+(?:o\s+)?meu\s+humor(?:\s+(?:essa|esta|na|nesta|nessa)\s+semana)?$", _J + r"(?:resumo|historico)\s+d[oa]\s+meu\s+humor$"],
    examples=["resumo de saúde da semana", "como foi meu humor essa semana?"],
)
async def saude_semana(ctx: SkillContext) -> SkillResult:
    if barrado := _barrado():
        return barrado
    await avisar_tela("semana")
    return _r("Está na tela, senhor.")


@skill(
    name="saude_registros",
    title="diário de saúde na tela",
    description="Abre na tela os registros do diário de saúde, para ver, corrigir ou apagar.",
    permission=Permission.READ,
    timeout=5,
    llm=False,
    sensivel=True,
    triggers=[_J + r"(?:(?:me\s+)?(?:mostra|mostrar|abre|abrir|ver|quero\s+ver|corrige|corrigir|apaga|apagar|exclui)\s+)(?:(?:o|os|as|meu|meus|minhas)\s+){0,2}"
                   r"(?:diario\s+de\s+saude|registros\s+de\s+(?:saude|dor|humor)|dores)$", _J + r"(?:meu\s+)?diario\s+de\s+saude$"],
    examples=["abre meu diário de saúde", "apaga meus registros de dor"],
)
async def saude_registros(ctx: SkillContext) -> SkillResult:
    if barrado := _barrado():
        return barrado
    await avisar_tela("registros")
    apagar = re.search(r"\b(?:apaga|apagar|exclui)\b", ctx.norm)
    return _r("Abri os registros, senhor. Escolha na tela o que sai; eu mostro a lista antes de apagar." if apagar else "Está na tela, senhor.")


# ------------------------------------------------------------------ a pergunta do dia
TENTA_DE_NOVO_S = 660  # a voz falhou: espera passar o prazo em que a central de atenção trata o mesmo texto como repetido
ENTREGA_S = 180
_tentou: dict[str, Any] = {}  # em: quando tentei; dito: a fala que ainda não disse se saiu


async def _entregar(texto: str, tarde: Callable[[], Any], **extra: Any) -> bool:
    """Pergunta e espera a voz terminar. False = o senhor não ouviu (voz falhou, contexto fechou, central travou).

    Passou de ENTREGA_S sem notícia: devolve False, mas tarde() roda se a voz sair depois. Enquanto isso, não pergunto de novo."""
    from core import runtime, watchers

    dito: asyncio.Future = asyncio.get_running_loop().create_future()
    acao = await watchers.deliver_alert("checkin", texto, evento=False, celular=None,
                                        ao_falar=lambda saiu: None if dito.done() else dito.set_result(saiu), **extra)
    if acao != "falar":
        return False
    try:
        return bool(await asyncio.wait_for(asyncio.shield(dito), ENTREGA_S))
    except asyncio.TimeoutError:
        _tentou["dito"] = dito
        dito.add_done_callback(lambda f: runtime.track(tarde()) if not f.cancelled() and f.result() else None)
        return False


async def _perguntei(agora: datetime, o_que: str, hora: str, inicio: float, junto: bool = False) -> bool:
    """A pergunta foi ouvida: só agora o dia conta como perguntado. False: ele já tinha respondido pela tela, ou o dia virou.

    inicio é o relógio DESTA tentativa: a fala pode chegar tarde, quando _tentou já é de outra."""
    ouvida = agora + timedelta(seconds=max(0.0, time.time() - inicio))  # a resposta vale a partir do fim da fala
    if ouvida.date() != agora.date():
        log.info("Check-in: a pergunta de ontem só saiu hoje; não mexi no check-in de hoje.")
        return False
    if await asyncio.to_thread(ds.hora_de_perguntar, agora, hora, junto) != o_que:
        return False
    passo = await asyncio.to_thread(ds.primeiro_passo, _segunda(), agora) if o_que == "como" else "sono"
    if not passo:
        return False  # ele contou tudo enquanto eu perguntava
    await asyncio.to_thread(ds.marcar_perguntado, ouvida, o_que == "pausa", o_que == "como", passo)
    if o_que == "como":
        await avisar_tela("checkin")
    return True


async def rodada(agora: datetime) -> str:
    """Pergunta, se for a hora e o senhor estiver livre no PC. Devolve o que perguntou."""
    from core import confirm, session
    from core.skills import registry
    from modules import atencao, prefs

    p = prefs.get_all()
    if not p.get("checkin_saude") or not registry.is_enabled("saude_checkin") or ds.com_visita() or session.busy or confirm.pending() or ds.aberto():
        return ""
    hora, junto = str(p.get("checkin_saude_hora") or "10:00"), bool(p.get("checkin_saude_bom_dia", True))
    o_que = await asyncio.to_thread(ds.hora_de_perguntar, agora, hora, junto)
    if not o_que or not await asyncio.to_thread(atencao.pode_oferecer, "checkin") or not await asyncio.to_thread(atencao._presente):  # noqa: SLF001
        return ""  # jogo, foco, gravação, silêncio ou longe do PC: espera, e não vai para resumo nenhum
    passo = await asyncio.to_thread(ds.primeiro_passo, _segunda(), agora) if o_que == "como" else "sono"
    if not passo:
        return ""  # o sono de hoje e o dia de ontem já estão no diário: não há o que perguntar
    if _tentou and time.monotonic() - _tentou["em"] < TENTA_DE_NOVO_S:
        return ""
    if _tentou.get("dito") and not _tentou["dito"].done() and _tentou["dia"] == agora.date():
        return ""  # a pergunta anterior ainda está na fila da voz: se sair, conta
    _tentou.clear()
    _tentou.update(em=time.monotonic(), dia=agora.date())
    extra: dict[str, Any] = {}
    fala = phrases.frase("manha_sono") if passo == "sono" else pergunta_de_ontem(agora)
    if o_que == "pausa":
        fala = ds.PERGUNTA_PAUSA
        extra["pergunta"] = ("skill", {"name": "saude_checkin_horario", "args": {"hora": "desligar"}, "message": "", "saude": "pausa"})
    elif p.get("saude_resumo_semanal") and agora.weekday() == 6:
        fala += " O resumo da semana também está na tela."
    # V9.6.3 (revisão do #226): antes marcava ANTES de falar: com a voz fora do ar, o dia se perdia e ainda contava como recusa
    inicio = time.time()
    if not await _entregar(fala, lambda: _perguntei(agora, o_que, hora, inicio, junto), **extra):
        log.info("Check-in: a pergunta não foi ouvida; tento de novo ainda nesta janela.")
        return ""
    return o_que if await _perguntei(agora, o_que, hora, inicio, junto) else ""


_reviu: dict[str, float] = {}


async def rodada_rever(agora: datetime) -> bool:
    """"Pergunte de novo em 4 horas": só com ele livre e sozinho, e a fala não diz qual é o assunto."""
    from core import confirm, session
    from modules import atencao

    if ds.com_visita() or session.busy or confirm.pending() or ds.aberto() or not await asyncio.to_thread(ds.hora_de_rever, agora):
        return False
    if not await asyncio.to_thread(atencao.pode_oferecer, "checkin") or not await asyncio.to_thread(atencao._presente):  # noqa: SLF001
        return False
    if _reviu and time.monotonic() - _reviu["em"] < TENTA_DE_NOVO_S:
        return False
    _reviu.update(em=time.monotonic())

    async def abrir() -> None:
        if ds.aberto() is None and await asyncio.to_thread(ds.abrir_revisao):
            await avisar_tela("dor")

    if not await _entregar("Senhor, combinamos de rever como o senhor está. Abri na tela; de 0 a 10, como está agora?"
                           if await asyncio.to_thread(ds.rever_tem_nivel) else "Senhor, combinamos de rever como o senhor está. Abri na tela.", abrir):
        return False
    await abrir()
    return True


@service("diario_de_saude")
async def checkin_loop() -> None:
    while True:
        await asyncio.sleep(OLHA_S)
        try:
            await rodada(datetime.now())
            await rodada_rever(datetime.now())
        except asyncio.CancelledError:
            raise
        except ds.DiarioFechado as exc:
            log.warning("Diário de saúde: %s; sem check-in até resolver.", exc)
            await asyncio.sleep(3600)
        except Exception:  # noqa: BLE001
            log.exception("Diário de saúde: a rodada do check-in falhou")
