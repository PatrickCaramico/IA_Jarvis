"""Histórico de ações por voz (V9.6.3, camada de confiança, recurso 1).

"O que você fez por mim hoje?", "desfaz a última coisa", "por que você abriu esse programa?" e "mostra só o que deu
erro essa semana". O registro em si fica em modules/acoes.py (o executor das skills e as funções antigas gravam lá);
estas skills só leem e desfazem. Elas mesmas não entram no histórico (o executor pula este módulo).
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, service, skill
from modules import acoes

log = logging.getLogger("jarvis.skills.historico")
RESULTADO = {"sucesso": "ok", "falha": "falhou", "parcial": "parcial"}


def _linha(e: dict) -> dict:
    extra = " · desfeito" if e.get("desfeito") else (" · dá para desfazer" if e.get("reversivel") else "")
    return {"label": f"{acoes.tempo_curto(e['em'])} {e['titulo']}"[:60],
            "value": f"{RESULTADO.get(e.get('resultado'), e.get('resultado'))}{extra}"}


def _card(tag: str, entradas: list[dict], fonte: str) -> dict:
    return {"type": "skill", "data": {"tag": tag, "source": fonte, "rows": [_linha(e) for e in entradas[:8]]}}


def _lista_falada(titulos: list[str]) -> str:
    if len(titulos) == 1:
        return titulos[0]
    return ", ".join(titulos[:-1]) + " e " + titulos[-1]


@skill(
    name="historico_hoje",
    title="contar o que fiz hoje",
    description="Diz o que o JARVIS fez pelo usuário hoje (ações pedidas, rotinas e regras), quantas falharam e o que "
                "ainda dá para desfazer. Consultas simples (clima, agenda) ficam fora do resumo.",
    permission=Permission.READ,
    timeout=6,
    triggers=[r"^(?:jarvis\s+)?o\s+que\s+(?:voce|vc)\s+(?:fez|tem\s+feito)\s+(?:por\s+mim|pra\s+mim|para\s+mim)?\s*hoje$",
              r"^(?:jarvis\s+)?(?:o\s+que\s+(?:voce|vc)\s+fez\s+hoje|historico\s+de\s+(?:hoje|acoes))$"],
    examples=["o que você fez por mim hoje?"],
)
def historico_hoje(ctx: SkillContext) -> SkillResult:
    feitas = list(reversed(acoes.hoje(com_leitura=False)))  # na ordem em que aconteceram
    if not feitas:
        return SkillResult(speech="Hoje ainda não fiz nenhuma ação pelo senhor, só consultas.")
    falhas = [e for e in feitas if e.get("resultado") == "falha"]
    certas = [e for e in feitas if e.get("resultado") != "falha"]
    titulos = list(dict.fromkeys(e["titulo"] for e in certas))[:3]
    fala = f"Hoje fiz {len(certas)} {'ação' if len(certas) == 1 else 'ações'}, senhor"
    fala += f": {_lista_falada(titulos)}." if titulos else "."
    if len(certas) > len(titulos):
        fala = fala[:-1] + ", entre outras."
    if falhas:
        fala += f" {len(falhas)} {'falhou' if len(falhas) == 1 else 'falharam'}: a primeira foi {falhas[0]['titulo']}."
    if acoes.ultima_desfazivel():
        fala += " Se quiser voltar a última, diga \"desfaz a última coisa\"."
    return SkillResult(speech=fala, cards=[_card("O QUE EU FIZ HOJE", feitas[::-1],
                                                 f"{len(feitas)} ações · sem as consultas")])


@skill(
    name="historico_desfazer",
    title="desfazer a última ação",
    description="Desfaz de verdade a última ação do JARVIS que mexeu nos dados (lembrete, item de lista, nota, conta). "
                "Mensagem enviada e programa fechado não têm volta.",
    permission=Permission.ACTION,
    timeout=10,
    triggers=[r"^(?:jarvis\s+)?(?:desfaz|desfaca|desfazer)(?:\s+(?:a\s+)?(?:ultima\s+(?:coisa|acao)|isso|o\s+que\s+"
              r"(?:voce|vc)\s+(?:fez|acabou\s+de\s+fazer)))?$"],
    examples=["desfaz a última coisa", "desfaz isso"],
)
def historico_desfazer(ctx: SkillContext) -> SkillResult:
    ok, fala = acoes.desfazer()
    return SkillResult(ok=ok, speech=fala)


def _alvo_porque(norm: str) -> Optional[str]:
    m = re.search(r"por\s*que\s+(?:voce|vc)\s+(?P<o>.+?)\??$", norm)
    return m.group("o") if m else None


_VERBOS = {"abriu": "abrir", "fechou": "fechar", "tocou": "tocar", "mandou": "envi", "enviou": "envi",
           "apagou": "apag", "marcou": "marc", "criou": "cri", "ligou": "lig", "desligou": "deslig",
           "colocou": "coloc", "adicionou": "adicion", "anotou": "anot", "pausou": "paus", "avisou": "avis",
           "fez": ""}


def achar_porque(pergunta: str, entradas: list[dict]) -> Optional[dict]:
    """A ação mais recente que bate com "por que você <verbo> <coisa>"."""
    palavras = pergunta.split()
    verbo = _VERBOS.get(palavras[0], palavras[0][:5]) if palavras else ""
    resto = [p for p in palavras[1:] if len(p) > 3 and p not in {"isso", "esse", "essa", "aquilo", "programa",
                                                                 "agora", "hoje", "mensagem"}]
    for e in entradas:
        if e.get("nivel") == "leitura":
            continue
        texto = acoes._norm(f"{e.get('titulo', '')} {e.get('skill', '')} {e.get('frase', '')} "
                            f"{' '.join(str(v) for v in (e.get('args') or {}).values())}")
        if verbo and verbo not in texto and not (verbo == "abrir" and "abr" in texto):
            continue
        if resto and not any(p in texto for p in resto):
            continue
        return e
    return None


def _parse_porque(norm: str, original: str) -> Optional[dict]:
    alvo = _alvo_porque(norm)
    if not alvo or alvo.split()[0] not in _VERBOS:
        return None
    return {"pergunta": alvo}


@skill(
    name="historico_porque",
    title="explicar por que fiz algo",
    description="Explica por que o JARVIS fez uma ação (pedido do usuário, rotina aprovada ou regra), quando e com que "
                "resultado. Ex.: 'por que você abriu esse programa?'.",
    permission=Permission.READ,
    timeout=6,
    parse=_parse_porque,
    params={"type": "object", "properties": {"pergunta": {"type": "string"}}, "required": ["pergunta"]},
    examples=["por que você abriu esse programa?", "por que você fez isso?"],
)
def historico_porque(ctx: SkillContext, pergunta: str) -> SkillResult:
    e = achar_porque(acoes._norm(pergunta), acoes.lista(dias=2, com_leitura=False))
    if e is None:
        return SkillResult(speech="Não encontrei essa ação no meu histórico recente, senhor. Pode ter sido feita "
                                  "fora de mim ou antes de eu começar a registrar.")
    quando = acoes.tempo_curto(e["em"])
    dia = "" if e["em"][:10] == datetime.now().date().isoformat() else " de ontem"
    frase = f" Foi o que o senhor disse: \"{e['frase']}\"." if e.get("frase") and "pedido seu" in e.get("porque", "") else ""
    res = {"sucesso": "deu certo", "falha": "falhou", "parcial": "deu certo em parte"}.get(e.get("resultado"), "")
    return SkillResult(speech=f"Às {quando}{dia} eu fiz {e['titulo']} porque foi {e['porque']}.{frase} "
                              f"E {res}.", cards=[_card("POR QUE EU FIZ", [e], e.get("porque", ""))])


@skill(
    name="historico_erros",
    title="mostrar o que deu erro",
    description="Mostra as ações do JARVIS que falharam hoje ou nesta semana.",
    permission=Permission.READ,
    timeout=6,
    triggers=[r"^(?:jarvis\s+)?(?:mostra|mostre|quais|o\s+que)\s+(?:so\s+)?(?:o\s+que\s+)?(?:deu|deram|foram|teve)\s+"
              r"(?:de\s+)?(?:erro|errad[oa]s?|falha)s?(?:\s+(?P<periodo>hoje|essa\s+semana|nesta\s+semana|na\s+semana))?$",
              r"^(?:jarvis\s+)?(?:quais\s+)?(?:acoes|coisas)\s+(?:que\s+)?falharam(?:\s+(?P<periodo>hoje|essa\s+semana))?$"],
    params={"type": "object", "properties": {"periodo": {"type": "string"}}},
    examples=["mostra só o que deu erro essa semana", "o que deu erro hoje?"],
)
def historico_erros(ctx: SkillContext, periodo: str = "") -> SkillResult:
    hoje = periodo == "hoje"
    erros = acoes.lista(dias=1 if hoje else 7, so_erros=True)
    if hoje:
        dia = datetime.now().date().isoformat()
        erros = [e for e in erros if e["em"].startswith(dia)]
    quando = "hoje" if hoje else "nesta semana"
    if not erros:
        return SkillResult(speech=f"Nada deu erro {quando}, senhor.")
    titulos = list(dict.fromkeys(e["titulo"] for e in erros))[:3]
    fala = (f"{len(erros)} {'ação falhou' if len(erros) == 1 else 'ações falharam'} {quando}, senhor: "
            f"{_lista_falada(titulos)}. A lista está na tela.")
    return SkillResult(speech=fala, cards=[_card("O QUE DEU ERRO", erros, quando)])


PODA_DEPOIS_S = 15 * 60


@service("historico_poda")
async def historico_poda() -> None:
    """Uma vez por dia, apaga o histórico mais velho que a retenção escolhida (padrão 30 dias)."""
    from modules import modo_leve

    await asyncio.sleep(PODA_DEPOIS_S)  # V9.6.3: a subida já pesa bastante
    while True:
        saiu = 0
        try:
            async with modo_leve.trabalho("historico", "leve") as pode:
                if pode:
                    saiu = await asyncio.to_thread(acoes.podar)
            if saiu:
                log.info("Histórico: %d ações antigas apagadas (retenção de %d dias)", saiu, acoes.retencao())
        except Exception:  # noqa: BLE001
            log.exception("Histórico: a poda falhou")
        await modo_leve.descansar("historico", 24 * 3600)
