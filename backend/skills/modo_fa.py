"""V9.6.2: Modo Fã por voz (o estado e as regras ficam em modules/modo_fa.py).

- "liga o modo fã" / "ativa o modo fã" / "desliga o modo fã"
- "minha sessão é sábado às 10:15 no Cinemark Tietê" (+ "sala 5", "assento F12")
- "quanto falta para a sessão?" / "quanto falta pro filme?" / "status do modo fã" / "nível de ameaça"
- "checklist da sessão" / "marca o ingresso no checklist" / "ingresso ok"
- "já assisti o filme" (desliga o modo e para os avisos; "missão cumprida" e "status da missão" são das Missões)

Os marcos (30 dias, 7 dias, 24 h, hora de sair, 1 h e a hora da sessão) são avisados pelo serviço de fundo pelo
mesmo caminho dos outros avisos (core/watchers.deliver_alert): tela, celular e voz fora do silêncio.

Frases que NÃO são desta skill: "liga o modo torcedor" (Modo Torcedor), "contagem regressiva para..." (contagens
comuns, modules/countdowns.py) e "quanto falta para o natal".
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, service, skill
from modules import modo_fa as fa

log = logging.getLogger("jarvis.skills.modo_fa")

INTERVAL_S = 20
_FA = r"(?:o\s+)?modo\s+(?:fa|fan)"
_MISSAO = r"(?:a\s+|o\s+)?(?:sessao|missao|filme|estreia|doomsday|vingadores|doutor\s+destino)"


def card(st: dict) -> dict:
    delta = fa.remaining(st)
    _, nivel = fa.nivel_ameaca(delta)
    rows = [{"label": "Quando", "value": fa.quando_texto(st) or "sem data"}]
    if delta is not None and delta.total_seconds() > 0:
        rows.append({"label": "Falta", "value": fa.falta_texto(delta)})
    if st.get("sala") or st.get("assento"):
        rows.append({"label": "Lugar", "value": " · ".join(x for x in (
            f"sala {st['sala']}" if st.get("sala") else "", f"assento {st['assento']}" if st.get("assento") else "") if x)})
    rows.append({"label": "Ameaça", "value": nivel})
    falta = fa.pendentes(st)
    rows.append({"label": "Checklist", "value": "completo" if not falta else f"falta {len(falta)}"})
    return {"type": "skill", "data": {"tag": "MODO FÃ · MISSÃO", "source": st.get("titulo") or fa.TITULO_PADRAO,
                                      "rows": rows}}


def _para(ctx: SkillContext, st: dict) -> dict:
    """V9.6.3 (mobile): pedido de fora sai sem o lugar; pedido no PC, com o lugar, não aparece nos outros aparelhos."""
    from core import runtime
    from modules import so_no_pc

    if ctx.remote:
        return fa.sem_lugar(st)
    if any(st.get(k) for k in so_no_pc.FA_SO_PC) and runtime.em_turno():
        runtime.marcar_so_neste_pc()
    return st


async def _publish(st: dict) -> None:
    """A central e o bloqueio mudam na hora (mesmo evento das outras preferências ditas por voz)."""
    from core import runtime

    try:
        await runtime.manager.broadcast({"type": "prefs_updated", "modo_fa": st})
    except Exception:
        log.exception("Modo Fã: não consegui avisar a central")


async def _save(st: dict) -> dict:
    saved = await asyncio.to_thread(fa.save, st)
    await _publish(saved)
    return saved


@skill(
    name="modo_fa_ligar",
    title="ligar o Modo Fã",
    description="Liga ou desliga o Modo Fã: o JARVIS entra no clima do filme e mostra a contagem até a sessão.",
    permission=Permission.ACTION,
    timeout=8,
    triggers=[
        r"^(?:jarvis\s+)?(?P<acao>liga|ligue|ativa|ative|ativar|entra\s+no|entrar\s+no|abre|abrir)\s+" + _FA + r"$",
        r"^(?:jarvis\s+)?(?P<acao>desliga|desligue|desativa|desative|sai\s+do|sair\s+do|fecha|encerra)\s+" + _FA + r"$",
    ],
    parse=None,
    params={"type": "object", "properties": {"ligar": {"type": "boolean"}, "acao": {"type": "string"}}},
    examples=["liga o modo fã", "desliga o modo fã"],
)
async def modo_fa_ligar(ctx: SkillContext, ligar: Optional[bool] = None, acao: str = "") -> SkillResult:
    if ligar is None:
        ligar = not acao.startswith(("desl", "desa", "sai", "fecha", "encerra"))
    st = await asyncio.to_thread(fa.get)
    if ligar:
        st["ativo"] = True
        st["assistido"] = False
        if not st.get("inicio"):
            st["inicio"] = datetime.now().strftime("%Y-%m-%dT%H:%M")
        st = await _save(st)
        delta = fa.remaining(st)
        if delta is not None and delta.total_seconds() > 0:
            alvo = "a sessão" if st.get("sessao") else "a estreia"
            speech = (f"Modo Fã ativado, senhor. Faltam {fa.falta_texto(delta)} para {alvo} de {st['titulo']}. "
                      f"{fa.sombria()}")
        else:
            speech = "Modo Fã ativado, senhor. Diga quando é a sua sessão para eu começar a contagem."
        return SkillResult(speech=speech, cards=[card(_para(ctx, st))])
    st["ativo"] = False
    await _save(st)
    return SkillResult(speech="Modo Fã desligado, senhor. O ferro recua. Por enquanto.")


def _parse_sessao(norm: str, original: str) -> Optional[dict]:
    return fa.parse_sessao(norm, original)


@skill(
    name="modo_fa_sessao",
    title="registrar a sessão do filme",
    description="Registra a data, a hora e o cinema da sessão do filme do Modo Fã e liga a contagem regressiva.",
    permission=Permission.ACTION,
    timeout=8,
    parse=_parse_sessao,
    params={"type": "object",
            "properties": {"sessao": {"type": "string", "description": "AAAA-MM-DDTHH:MM"},
                           "cinema": {"type": "string"}, "sala": {"type": "string"},
                           "assento": {"type": "string"}},
            "required": ["sessao"]},
    examples=["minha sessão é sábado às 10:15 no Cinemark Tietê"],
)
async def modo_fa_sessao(ctx: SkillContext, sessao: str, cinema: str = "", sala: str = "",
                         assento: str = "") -> SkillResult:
    try:
        alvo = datetime.strptime(sessao[:16], "%Y-%m-%dT%H:%M")
    except ValueError:
        return SkillResult(speech="Não entendi o dia e a hora da sessão, senhor. Diga, por exemplo: sábado às 10:15.")
    st = await asyncio.to_thread(fa.get)
    if st.get("sessao") != alvo.strftime("%Y-%m-%dT%H:%M"):
        st["marcos"] = []  # sessão nova: os marcos valem de novo
    st.update(sessao=alvo.strftime("%Y-%m-%dT%H:%M"), ativo=True, assistido=False)
    for field, value in (("cinema", cinema), ("sala", sala), ("assento", assento)):
        if value:
            st[field] = " ".join(str(value).split())[:fa.TEXTO_MAX]
    if not st.get("inicio"):
        st["inicio"] = datetime.now().strftime("%Y-%m-%dT%H:%M")
    st = _para(ctx, await _save(st))
    delta = fa.remaining(st)
    falta = f" Faltam {fa.falta_texto(delta)}." if delta is not None and delta.total_seconds() > 0 else ""
    return SkillResult(speech=f"Missão registrada, senhor: {fa.quando_texto(st)}.{falta}", cards=[card(st)])


@skill(
    name="modo_fa_status",
    title="ver a contagem da missão",
    description="Diz quanto falta para a sessão do filme do Modo Fã e o nível de ameaça.",
    permission=Permission.READ,
    timeout=5,
    triggers=[
        r"^(?:jarvis\s+)?(?:quanto\s+(?:tempo\s+)?falta|quantos\s+dias\s+faltam|falta\s+quanto)\s+(?:para|pra|pro|ate)\s+" + _MISSAO
        + r"(?:\s+(?:do|de|dos)\s+(?:filme|vingadores|doomsday))?$",
        # "status da missão" é das Missões (skills/missoes): aqui só com "do modo fã"
        r"^(?:jarvis\s+)?(?:status|relatorio|situacao)\s+do\s+modo\s+(?:fa|fan)$",
        r"^(?:jarvis\s+)?(?:qual\s+(?:e\s+)?o\s+)?nivel\s+de\s+ameaca$",
    ],
    examples=["quanto falta para a sessão?", "status do modo fã", "nível de ameaça"],
)
async def modo_fa_status(ctx: SkillContext) -> SkillResult:
    st = _para(ctx, await asyncio.to_thread(fa.get))
    return SkillResult(speech=fa.status_texto(st), cards=[card(st)])


_ITENS = {"ingresso": "ingresso", "ingressos": "ingresso", "documento": "documento", "documentos": "documento",
          "rg": "documento", "transporte": "transporte", "uber": "transporte", "carona": "transporte",
          "pipoca": "pipoca", "antecedencia": "antecedencia", "silencioso": "silencioso", "celular": "silencioso"}
_ITEM_RX = "|".join(sorted(_ITENS, key=len, reverse=True))


@skill(
    name="modo_fa_checklist",
    title="conferir o checklist da sessão",
    description="Mostra ou marca o checklist da sessão do Modo Fã (ingresso, documento, transporte, pipoca...).",
    permission=Permission.ACTION,
    timeout=5,
    triggers=[
        r"^(?:jarvis\s+)?(?:(?:mostra|ve|confere|qual\s+(?:e\s+)?)\s+)?(?:o\s+)?checklist\s+da\s+(?:sessao|missao)$",
        r"^(?:jarvis\s+)?(?:marca|marque|confirma|risca)\s+(?:o\s+|a\s+)?(?P<item>" + _ITEM_RX + r")\s+(?:no|do)\s+checklist$",
        r"^(?:jarvis\s+)?(?P<item>" + _ITEM_RX + r")\s+(?:ok|confirmado|pronto|conferido)$",
    ],
    params={"type": "object", "properties": {"item": {"type": "string", "enum": sorted(set(_ITENS))}}},
    examples=["checklist da sessão", "marca o ingresso no checklist", "ingresso ok"],
)
async def modo_fa_checklist(ctx: SkillContext, item: str = "") -> SkillResult:
    st = await asyncio.to_thread(fa.get)
    if item:
        key = _ITENS.get(item, item)
        st["checklist"][key] = True
        st = await _save(st)
        rotulo = dict(fa.CHECKLIST)[key]
        resto = fa.pendentes(st)
        fim = "Checklist completo, senhor." if not resto else fa.checklist_texto(st)
        return SkillResult(speech=f"{rotulo} conferido. {fim}", cards=[card(_para(ctx, st))])
    return SkillResult(speech=fa.checklist_texto(st), cards=[card(_para(ctx, st))])


@skill(
    name="modo_fa_escudo",
    title="ligar o escudo anti-spoiler",
    description="Liga ou desliga o escudo anti-spoiler do Modo Fã: esconde as notícias do filme até o senhor assistir.",
    permission=Permission.ACTION,
    timeout=5,
    triggers=[
        r"^(?:jarvis\s+)?(?P<acao>liga|ligue|ativa|ative|desliga|desligue|desativa|desative|tira)\s+(?:o\s+)?"
        r"(?:escudo\s+)?anti\s*-?\s*spoilers?$",
        r"^(?:jarvis\s+)?(?P<acao>liga|ligue|ativa|ative|desliga|desligue|desativa|desative|tira)\s+o\s+escudo"
        r"(?:\s+(?:de|contra)\s+spoilers?)?$",
        r"^(?:jarvis\s+)?(?P<acao>escudo)\s+anti\s*-?\s*spoilers?(?:\s+ligado)?$",
    ],
    params={"type": "object", "properties": {"ligar": {"type": "boolean"}, "acao": {"type": "string"}}},
    examples=["liga o escudo anti-spoiler", "desliga o escudo anti-spoiler"],
)
async def modo_fa_escudo(ctx: SkillContext, ligar: Optional[bool] = None, acao: str = "") -> SkillResult:
    """V9.6.3: até o senhor assistir, manchetes do filme somem das notícias (modules/modo_fa.sem_spoiler)."""
    if ligar is None:
        ligar = not acao.startswith(("desl", "desa", "tira"))
    st = await asyncio.to_thread(fa.get)
    st["escudo_spoiler"] = bool(ligar)
    st = await _save(st)
    if not ligar:
        return SkillResult(speech="Escudo anti-spoiler desligado, senhor. As notícias do filme voltam a aparecer.")
    if not st.get("ativo") or st.get("assistido"):
        return SkillResult(speech="Escudo anti-spoiler ligado, senhor. Ele passa a valer quando o Modo Fã estiver ligado.")
    return SkillResult(speech=f"Escudo anti-spoiler ligado, senhor. Nenhuma notícia de {st['titulo']} passa até o "
                              "senhor assistir.")


@skill(
    name="modo_fa_assisti",
    title="encerrar a missão do filme",
    description="Marca que o senhor já assistiu ao filme do Modo Fã: desliga o modo e para os avisos.",
    permission=Permission.ACTION,
    timeout=5,
    triggers=[
        r"^(?:jarvis\s+)?(?:eu\s+)?ja\s+(?:assisti|vi)\s+(?:o\s+filme|doomsday|vingadores(?:\s+doomsday)?|"
        r"o\s+doomsday|os\s+vingadores|doutor\s+destino)$",
        # V9.6.3: do jeito que se fala ao sair do cinema
        r"^(?:jarvis\s+)?(?:eu\s+)?(?:voltei\s+do\s+cinema|acabei\s+de\s+(?:assistir|ver)\s+o\s+filme|"
        r"sai\s+do\s+cinema|assisti\s+o\s+filme)$",
    ],
    examples=["já assisti o filme", "voltei do cinema"],
)
async def modo_fa_assisti(ctx: SkillContext) -> SkillResult:
    st = await asyncio.to_thread(fa.get)
    # V9.6.3: guarda quando foi (a nota de 0 a 10 vale por 2 dias) e já pergunta a nota
    st.update(assistido=True, ativo=False, assistido_em=datetime.now().strftime("%Y-%m-%dT%H:%M"), nota=None,
              impressao="")
    st = await _save(st)
    await _remember(st)
    return SkillResult(speech=f"Missão {st['titulo']} cumprida, senhor. O senhor sobreviveu ao juízo final. "
                              "Que nota o senhor dá ao filme, de 0 a 10?", cards=[card_pos(_para(ctx, st))])


def card_pos(st: dict) -> dict:
    """V9.6.3: cartão MISSÃO CUMPRIDA (pós-sessão)."""
    rows = [{"label": "Quando", "value": fa.quando_texto(st) or (st.get("assistido_em") or "")[:10]}]
    if st.get("nota") is not None:
        rows.append({"label": "Nota", "value": f"{st['nota']}/10"})
    if st.get("impressao"):
        rows.append({"label": "O que achou", "value": st["impressao"]})
    if st.get("cena"):
        rows.append({"label": "Cena favorita", "value": st["cena"]})
    return {"type": "skill", "data": {"tag": "MISSÃO CUMPRIDA", "source": st.get("titulo") or fa.TITULO_PADRAO,
                                      "rows": rows}}


async def _remember(st: dict) -> None:
    """V9.6.3: vai para a memória pesquisável ("que nota eu dei pro Doomsday?")."""
    try:
        from modules import memory_index

        await asyncio.to_thread(memory_index.add, "filme", fa.lembranca(st), st.get("titulo") or fa.TITULO_PADRAO)
    except Exception:
        log.exception("Modo Fã: não guardei a lembrança do filme na memória")


_NOTA_HINT = re.compile(r"\bnota\b|^(?:10|[0-9]|zero|um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez)\b")


def _parse_nota(norm: str, original: str) -> Optional[dict]:
    if not _NOTA_HINT.search(norm.removeprefix("jarvis ").strip()):
        return None
    st = fa.get()
    nota = fa.parse_nota(norm, st)
    return None if nota is None else {"nota": nota}


@skill(
    name="modo_fa_nota",
    title="dar nota ao filme",
    description="Guarda a nota de 0 a 10 que o senhor deu ao filme do Modo Fã, até 2 dias depois de assistir.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_nota,
    params={"type": "object", "properties": {"nota": {"type": "integer", "minimum": 0, "maximum": 10}},
            "required": ["nota"]},
    llm=False,
    examples=["nota 9", "dou nota 10 pro filme"],
)
async def modo_fa_nota(ctx: SkillContext, nota: int) -> SkillResult:
    st = await asyncio.to_thread(fa.get)
    st["nota"] = int(nota)
    st = await _save(st)
    await _remember(st)
    fim = "" if st.get("impressao") else " E o que o senhor achou? Diga \"achei o filme…\"."
    return SkillResult(speech=f"Nota {st['nota']} registrada. {fa.nota_texto(st['nota'])}{fim}", cards=[card_pos(_para(ctx, st))])


def _parse_impressao(norm: str, original: str) -> Optional[dict]:
    if "filme" not in norm or not ("achei" in norm or "foi" in norm):
        return None
    texto = fa.parse_impressao(norm, original, fa.get())
    return None if texto is None else {"impressao": texto}


@skill(
    name="modo_fa_impressao",
    title="guardar o que achou do filme",
    description="Guarda o que o senhor achou do filme do Modo Fã, até 2 dias depois de assistir.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_impressao,
    params={"type": "object", "properties": {"impressao": {"type": "string", "maxLength": 200}},
            "required": ["impressao"]},
    llm=False,
    examples=["achei o filme incrível"],
)
async def modo_fa_impressao(ctx: SkillContext, impressao: str) -> SkillResult:
    st = await asyncio.to_thread(fa.get)
    st["impressao"] = impressao[: fa.IMPRESSAO_MAX]
    st = await _save(st)
    await _remember(st)
    fim = " E a nota, de 0 a 10?" if st.get("nota") is None else ""
    return SkillResult(speech=f"Anotado, senhor. Fica registrado na memória da missão.{fim}", cards=[card_pos(_para(ctx, st))])


def _parse_cena(norm: str, original: str) -> Optional[dict]:
    if "cena favorita" not in norm:
        return None
    texto = fa.parse_cena(norm, original, fa.get())
    return None if texto is None else {"cena": texto}


@skill(
    name="modo_fa_cena",
    title="guardar a cena favorita do filme",
    description="Guarda a cena favorita do filme do Modo Fã (até 2 dias depois de assistir). Não vai para o roteiro.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_cena,
    params={"type": "object", "properties": {"cena": {"type": "string", "maxLength": 200}}, "required": ["cena"]},
    llm=False,
    examples=["minha cena favorita foi quando o vilão aparece"],
)
async def modo_fa_cena(ctx: SkillContext, cena: str) -> SkillResult:
    """V9.6.3: pós-sessão. A cena fica no Modo Fã e na memória ("qual foi minha cena favorita do Doomsday?")."""
    st = await asyncio.to_thread(fa.get)
    st["cena"] = cena[: fa.IMPRESSAO_MAX]
    st = await _save(st)
    await _remember(st)
    return SkillResult(speech="Cena favorita guardada, senhor. Fica só entre nós: ela não entra no roteiro do canal. "
                              "Quer um roteiro sem spoiler? Diga \"gera o roteiro do filme pro canal\".",
                       cards=[card_pos(_para(ctx, st))])


@skill(
    name="modo_fa_roteiro",
    title="gerar o roteiro do filme para o canal",
    description="Escreve um roteiro curto, sem spoiler, sobre o filme do Modo Fã para um vídeo do canal de gameplays "
                "(título, gancho, meio e fechamento) e copia para a área de transferência.",
    permission=Permission.ACTION,
    timeout=45,
    triggers=[
        r"^(?:jarvis\s+)?(?:(?:gera|gere|cria|crie|faz|faca|faça|escreve|escreva|monta|monte)\s+)?(?:um|o)?\s*roteiro"
        r"(?:\s+sem\s+spoilers?)?\s+(?:d[oe]|sobre\s+o)\s+(?:filme|doomsday|vingadores)"
        r"(?:\s+sem\s+spoilers?)?(?:\s+(?:pro|para\s+o)\s+(?:meu\s+)?canal)?(?:\s+sem\s+spoilers?)?$",
        r"^(?:jarvis\s+)?(?:(?:gera|gere|cria|crie|faz|faca|escreve|escreva|monta|monte)\s+)?(?:um|o)?\s*roteiro"
        r"(?:\s+sem\s+spoilers?)?\s+(?:pro|para\s+o)\s+(?:meu\s+)?canal(?:\s+sobre\s+o\s+filme)?(?:\s+sem\s+spoilers?)?$",
    ],
    llm=False,  # a IA leva alguns segundos: só pelo caminho rápido (frase direta)
    examples=["gera o roteiro do filme pro canal", "roteiro sem spoiler para o canal"],
)
def modo_fa_roteiro(ctx: SkillContext) -> SkillResult:
    """V9.6.3: pós-sessão (ou hype antes dela). Roda numa thread: a IA leva alguns segundos."""
    from services import llm_orchestrator as llm
    from skills.clipboard_ai import write_clipboard

    st = fa.get()
    try:
        texto = llm.ask_text(fa.roteiro_prompt(st), max_tokens=600)
    except Exception as exc:  # noqa: BLE001
        log.exception("Modo Fã: a IA não escreveu o roteiro")
        return SkillResult(ok=False, speech=llm.friendly_error(exc))
    partes = fa.roteiro_partes(texto)
    if not partes:
        return SkillResult(ok=False, speech="A inteligência artificial não devolveu o roteiro desta vez, senhor. "
                                            "Tente de novo.")
    pronto = "\n".join(f"{nome}: {valor}" for nome, valor in partes)
    copiado = write_clipboard(pronto)
    try:
        from modules import memory_index

        memory_index.add("roteiro", pronto, f"Roteiro do canal · {st.get('titulo') or fa.TITULO_PADRAO}")
    except Exception:  # noqa: BLE001
        log.exception("Modo Fã: não guardei o roteiro na memória")
    fim = " Já está na área de transferência." if copiado else " Ficou na tela para o senhor copiar."
    return SkillResult(speech=f"Roteiro pronto, senhor, sem spoilers.{fim}",
                       cards=[{"type": "skill", "data": {"tag": "ROTEIRO DO CANAL · SEM SPOILER",
                                                         "source": st.get("titulo") or fa.TITULO_PADRAO,
                                                         "rows": [{"label": n, "value": v[:600]} for n, v in partes]}}])


@service("modo_fa_marcos")
async def modo_fa_marcos() -> None:
    """A cada 20 s confere os marcos da sessão e avisa cada um uma vez."""
    from core import watchers

    while True:
        try:
            st = await asyncio.to_thread(fa.get)
            due = fa.due_marcos(st)
            if due:
                st["marcos"] = sorted(set(st["marcos"]) | set(due))
                st = await _save(st)
                # Vários marcos de uma vez (PC ligado depois): fala só o mais próximo da sessão.
                # V9.6.3: o "pos" (depois da sessão) é sempre o mais recente.
                antes = dict((m[0], m[1]) for m in fa._marcos(st))
                ultimo = "pos" if "pos" in due else min(due, key=lambda mid: antes[mid])
                await watchers.deliver_alert("modo_fa", fa.marco_texto(ultimo, fa.sem_lugar(st)))  # o aviso vai a todo aparelho
        except Exception:
            log.exception("Modo Fã: falha ao conferir os marcos")
        await asyncio.sleep(INTERVAL_S)
