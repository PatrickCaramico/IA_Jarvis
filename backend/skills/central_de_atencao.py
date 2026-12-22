"""Central de atenção por voz (V9.6.3, camada de confiança, recurso 3): o que foi segurado, por que avisou e as regras.

As decisões ficam em modules/atencao.py e a entrega em core/watchers.deliver_alert. O serviço daqui entrega o resumo
quando o senhor volta a ficar livre e, no máximo uma vez por mês por categoria, pergunta se quer rebaixar um tipo de aviso
que nunca tem reação (só vira regra com o "sim").
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, service, skill
from modules import atencao

log = logging.getLogger("jarvis.central_de_atencao")
_J = r"^(?:jarvis\s+)?"
INTERVALO_S = 20
_SEM_AVISO = "Não sei de qual aviso o senhor fala. Diga o tipo, por exemplo: avisos de contas só no resumo."


@skill(
    name="atencao_segurados",
    title="mostrar os avisos segurados",
    description="Diz e mostra os avisos que o JARVIS segurou (no foco, na gravação, no silêncio ou por regra).",
    permission=Permission.READ,
    timeout=6,
    triggers=[_J + r"(?:o\s+que|quais\s+avisos|que\s+avisos)\s+(?:e\s+que\s+)?(?:voce|vc)\s+(?:segurou|guardou)"
              r"(?:\s+(?:para|pra)\s+mim)?$",
              _J + r"(?:tem|quais\s+sao\s+os|mostra\s+os|le\s+os)\s+(?:algum\s+)?avisos?\s+(?:segurados?|guardados?)$"],
    examples=["o que você segurou para mim?"],
)
def atencao_segurados(ctx: SkillContext) -> SkillResult:
    itens = atencao.reservar()
    if itens:
        r = SkillResult(speech=atencao.frase(itens, "Segurei"), cards=[atencao.cartao(itens)])
        atencao.concluir(itens)
        return r
    antes = atencao.entregues_recentes()
    if antes:
        return SkillResult(speech=f"Nada segurado agora, senhor. O último resumo, com {len(antes)} "
                                  f"{'aviso' if len(antes) == 1 else 'avisos'}, está na tela.",
                           cards=[atencao.cartao(antes, "último resumo")])
    return SkillResult(speech="Não segurei nenhum aviso, senhor.")


@skill(
    name="atencao_porque",
    title="explicar o último aviso",
    description="Explica por que o JARVIS deu o último aviso naquele momento.",
    permission=Permission.READ,
    timeout=5,
    triggers=[_J + r"por\s*que\s+(?:e\s+que\s+)?(?:voce|vc)\s+me\s+(?:avisou|interrompeu)(?:\s+(?:isso|disso))?(?:\s+agora)?$"],
    examples=["por que você me avisou isso agora?"],
)
def atencao_porque(ctx: SkillContext) -> SkillResult:
    r = atencao.ultimo(12 * 3600)
    if not r:
        return SkillResult(speech="Não dei nenhum aviso nas últimas horas, senhor.")
    hora = datetime.fromtimestamp(r["ts"]).strftime("%H:%M")
    return SkillResult(speech=f"Avisei às {hora} porque {r['motivo']}.", cards=[{"type": "skill", "data": {
        "tag": "POR QUE AVISEI", "source": hora, "rows": [{"label": atencao.info(r["cat"]).rotulo, "value": r["texto"]}]}}])


# ------------------------------------------------------------------ regras
_DESSE = r"(?:isso|esse\s+(?:tipo\s+de\s+)?aviso|esses\s+avisos|esse\s+tipo)"
_REGRAS = (
    ("sempre", re.compile(_J + r"(?:isso\s+e\s+urgente(?:\s+(?:sempre\s+me\s+(?:interrompe|avisa)|me\s+(?:interrompe|avisa)\s+sempre))?|"
                          rf"sempre\s+me\s+(?:interrompe|avisa)\s+(?:com|de|sobre)\s+(?P<c>{_DESSE}|.+)|"
                          r"avisos?\s+(?:de|da|do|das|dos)\s+(?P<c2>.+?)\s+(?:e\s+urgente|sao\s+urgentes|sempre\s+me\s+interrompem?))$")),
    ("resumo", re.compile(_J + rf"(?:(?P<c>{_DESSE})|avisos?\s+(?:de|da|do|das|dos)\s+(?P<c2>.+?))\s+(?:so|somente|apenas)\s+no\s+resumo$")),
    ("descartar", re.compile(_J + rf"(?:ignora|ignore|nao\s+me\s+(?:avisa|avise)\s+mais)\s+(?:(?:de|com|sobre)\s+)?"
                             rf"(?:(?P<c>{_DESSE})|(?:os\s+)?avisos?\s+(?:de|da|do|das|dos)\s+(?P<c2>.+))$")),
    ("", re.compile(_J + rf"(?:volta|volte|deixa|deixe)\s+(?:(?P<c>{_DESSE})|(?:os\s+)?avisos?\s+(?:de|da|do|das|dos)\s+(?P<c2>.+?))"
                    r"\s+(?:ao|como)\s+normal$")),
)


def _parse_regra(norm: str, _original: str) -> Optional[dict]:
    for regra, rx in _REGRAS:
        m = rx.match(norm.strip())
        if not m:
            continue
        nome = next((v for v in m.groupdict().values() if v), "")
        if not nome or re.fullmatch(_DESSE, nome):
            return {"regra": regra or "normal", "categoria": ""}
        cat = atencao.categoria_por_nome(nome)
        return {"regra": regra or "normal", "categoria": cat} if cat else None
    return None


def _excecoes(cat: str) -> str:
    onde = atencao.sem_voz_mesmo_com_sempre(cat)
    lista = ", ".join(onde[:-1]) + f" e {onde[-1]}"
    dica = " Para falar também à noite, diga: pode me acordar em emergência." if "à noite" in onde else ""
    return f"Só {lista}, mostro sem voz.{dica}"


@skill(
    name="atencao_regra",
    title="mudar a regra de um tipo de aviso",
    description="Define se um tipo de aviso sempre interrompe, fica só no resumo, é ignorado ou volta ao normal.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_regra,
    llm=False,
    params={"type": "object", "properties": {"regra": {"type": "string", "enum": ["sempre", "resumo", "descartar", "normal"]},
                                             "categoria": {"type": "string"}}, "required": ["regra"]},
    examples=["isso é urgente, sempre me interrompe", "esse tipo de aviso só no resumo", "avisos de contas só no resumo"],
)
def atencao_regra(ctx: SkillContext, regra: str, categoria: str = "") -> SkillResult:
    if not categoria:
        r = atencao.ultimo()
        if not r:
            return SkillResult(ok=False, speech=_SEM_AVISO)
        categoria = r["cat"]
    try:
        atencao.definir_regra(categoria, "" if regra == "normal" else regra)
    except ValueError as exc:
        return SkillResult(ok=False, speech=str(exc))
    nome = atencao.info(categoria).rotulo
    return SkillResult(speech={
        "sempre": f"Certo, senhor. {nome[:1].upper()}{nome[1:]}: sempre interrompo, até no foco e na gravação. {_excecoes(categoria)}",
        "resumo": f"Certo, senhor. {nome[:1].upper()}{nome[1:]}: só no resumo.",
        "descartar": f"Certo, senhor. Não aviso mais de {nome}. Para voltar: avisos de {nome} ao normal.",
        "normal": f"Certo, senhor. {nome[:1].upper()}{nome[1:]}: voltei à regra normal."}[regra].replace(
            f"voltar: avisos de {nome} ao", f"voltar, diga: volta os avisos de {nome} ao"))


@skill(
    name="atencao_regras",
    title="mostrar as regras dos avisos",
    description="Mostra as regras de aviso que o usuário definiu.",
    permission=Permission.READ,
    timeout=5,
    triggers=[_J + r"(?:quais\s+(?:sao\s+)?(?:as\s+)?|mostra\s+as\s+)(?:minhas\s+)?regras\s+(?:de|dos)\s+avisos?$"],
    examples=["quais são as regras dos avisos?"],
)
def atencao_regras(ctx: SkillContext) -> SkillResult:
    nomes = {"sempre": "sempre interrompe", "resumo": "só no resumo", "descartar": "ignorado"}
    vistas = {atencao.info(c).rotulo: nomes[r] for c, r in atencao.regras().items() if r in nomes}
    if not vistas:
        return SkillResult(speech="Nenhuma regra sua, senhor. Uso as normais: só o que é crítico passa no foco e na gravação.")
    return SkillResult(speech=f"São {len(vistas)}, senhor. Estão na tela." if len(vistas) > 1 else
                       "Uma, senhor: " + "; ".join(f"{n}, {r}" for n, r in vistas.items()) + ".",
                       cards=[{"type": "skill", "data": {"tag": "REGRAS DOS AVISOS", "source": "definidas pelo senhor",
                                                         "rows": [{"label": n, "value": r} for n, r in vistas.items()]}}])


# ------------------------------------------------------------------ silêncio, noite e fora de casa
_NUM = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "meia": 0.5}
_SILENCIO = re.compile(_J + r"(?:faz\s+|fica\s+em\s+|quero\s+)?silencio\s+(?:por|durante)\s+(?P<n>\d{1,3}|" + "|".join(_NUM) +
                       r")\s+(?P<u>horas?|minutos?|min|h)(?P<meia>\s+e\s+meia)?(?:\s+(?:so|somente|apenas)\s+(?:em\s+)?(?:emergencias?|urgencias?))?$")
_FIM_SILENCIO = re.compile(_J + r"(?:pode\s+(?:voltar\s+a\s+)?(?:avisar|falar)\s+(?:de\s+novo|normalmente)|acabou\s+o\s+silencio|"
                           r"(?:cancela|encerra)\s+o\s+silencio)$")


def _parse_silencio(norm: str, _original: str) -> Optional[dict]:
    m = _SILENCIO.match(norm.strip())
    if m:
        n = float(m.group("n")) if m.group("n").isdigit() else _NUM[m.group("n")]
        minutos = n * 60 + (30 if m.group("meia") else 0) if m.group("u").startswith("h") else n
        return {"minutos": round(minutos)}
    return {"minutos": 0} if _FIM_SILENCIO.match(norm.strip()) else None


def _e_sempre() -> str:
    """O que passa além do crítico, porque o senhor mandou "sempre me interrompe"."""
    nomes = atencao.rotulos_sempre()
    return f" ou da sua regra de sempre interromper ({', '.join(nomes)})" if nomes else ""


@skill(
    name="atencao_silencio",
    title="silêncio por um tempo",
    description="Segura todos os avisos por um tempo, menos os críticos. 0 minutos encerra o silêncio.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_silencio,
    params={"type": "object", "properties": {"minutos": {"type": "integer"}}, "required": ["minutos"]},
    examples=["silêncio por 1 hora, só emergência", "acabou o silêncio"],
)
def atencao_silencio(ctx: SkillContext, minutos: int) -> SkillResult:
    if minutos <= 0:
        atencao.silenciar(0)
        return SkillResult(speech="Certo, senhor. Volto a avisar normalmente.")
    minutos = min(minutos, 24 * 60)
    atencao.silenciar(minutos * 60)
    ate = datetime.fromtimestamp(time.time() + minutos * 60).strftime("%H:%M")
    return SkillResult(speech=f"Silêncio até {ate}, senhor. Só o que for crítico{_e_sempre()} interrompe; o resto conto no fim.")


@skill(
    name="atencao_emergencia_noite",
    title="permitir emergência à noite",
    description="Liga ou desliga a permissão para um aviso crítico falar no horário de silêncio da noite.",
    permission=Permission.ACTION,
    timeout=5,
    llm=False,
    parse=lambda n, _o: ({"ligar": not m.group("nao")} if (m := re.match(
        _J + r"(?P<nao>nao\s+)?(?:pode\s+)?me\s+(?:acordar|acorda|acorde)\s+(?:(?:so\s+|nem\s+)?(?:em|se\s+for)\s+(?:caso\s+de\s+)?)"
        r"(?:uma\s+)?emergencias?$", n.strip())) else None),
    params={"type": "object", "properties": {"ligar": {"type": "boolean"}}, "required": ["ligar"]},
    examples=["pode me acordar em emergência", "não me acorda nem em emergência"],
)
def atencao_emergencia_noite(ctx: SkillContext, ligar: bool) -> SkillResult:
    atencao.permitir_emergencia_noite(ligar)
    return SkillResult(speech=f"Certo, senhor. À noite, só um aviso crítico{_e_sempre()} fala em voz alta." if ligar else
                       "Certo, senhor. À noite não falo aviso nenhum, só mostro. Timer e lembrete que o senhor marcar continuam tocando.")


@skill(
    name="atencao_fora",
    title="marcar que o senhor saiu",
    description="O usuário já saiu de casa: segura os avisos não críticos até ele dizer que chegou.",
    permission=Permission.ACTION,
    timeout=5,
    llm=False,
    triggers=[_J + r"(?:ja\s+)?sai\s+de\s+casa$", _J + r"(?:eu\s+)?(?:to|tou|estou)\s+fora\s+de\s+casa$"],
    examples=["saí de casa"],
)
def atencao_fora(ctx: SkillContext) -> SkillResult:
    atencao.marcar_fora(True)
    return SkillResult(speech="Certo, senhor. Guardo os avisos e mando ao celular. Quando voltar, diga: cheguei.")


# ------------------------------------------------------------------ serviço
async def entregar_resumo(cabeca: str = "Senhor, segurei") -> bool:
    """Mostra e fala o que estava segurado. False = nada, ou a central está bloqueada (fica guardado)."""
    from core import runtime, speech
    from modules import access

    if access.is_restricted():
        return False
    itens = await asyncio.to_thread(lambda: atencao.reservar(itens=atencao.prontos()))
    if not itens:
        return False
    entregue = False
    try:
        fala = atencao.frase(itens, cabeca)
        entregue = await runtime.manager.broadcast({"type": "response", "text": fala, "local": True,
                                                    "cards": [atencao.cartao(itens)]}) != 0
        if entregue:
            runtime.track(speech.say_quietly(fala))
        elif len(itens) <= 3:  # nenhuma tela aberta: a voz sozinha só dá conta quando cabe tudo na fala
            entregue = await speech.say_quietly(fala) is not False
    except Exception:  # noqa: BLE001 - os avisos continuam na fila e a próxima rodada tenta de novo
        log.exception("Central de atenção: não consegui entregar o resumo")
    finally:
        await asyncio.to_thread(atencao.concluir, itens, entregue)
    return entregue


def _ultima_conversa() -> float:
    from modules import memory

    last = memory.last_exchange()
    try:
        return datetime.fromisoformat(str(last["at"])).timestamp() if last else 0.0
    except (KeyError, ValueError):
        return 0.0


async def rodada() -> None:
    from core import confirm, session, watchers
    from modules import access

    if access.is_restricted() or session.busy or getattr(session, "speaking", 0):
        return
    if await asyncio.to_thread(atencao.hora_do_resumo):
        await entregar_resumo()
        return
    ultima = await asyncio.to_thread(_ultima_conversa)
    await asyncio.to_thread(atencao.observar_reacoes, ultima)
    if confirm.pending():
        return
    cat = await asyncio.to_thread(atencao.sugestao_rebaixar)
    if cat and await asyncio.to_thread(atencao.pode_oferecer, "sugestao"):
        acao = await watchers.deliver_alert("sugestao", f"Senhor, os últimos avisos de {atencao.info(cat).rotulo} passaram sem resposta. "
                                     "Quer que eles venham só no resumo? Diga sim.", celular=None, pergunta=("skill", {
                                         "name": "atencao_regra", "args": {"regra": "resumo", "categoria": cat}, "message": "",
                                         "origin": "atencao"}))
        if acao == "falar":
            await asyncio.to_thread(atencao.marcar_sugerida, cat)


@service("central_de_atencao")
async def central_de_atencao_loop() -> None:
    while True:
        await asyncio.sleep(INTERVALO_S)
        try:
            await rodada()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Central de atenção: a rodada falhou")
