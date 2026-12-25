"""V9.6.4: "desliga o tema de Natal", "liga o tema de festas", "tira a neve", "retrospectiva do ano", "deseja feliz Natal para a casa". A regra das datas mora em modules/festas.py."""
from __future__ import annotations

import asyncio
import re
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill
from modules import festas, prefs
from skills import tempo_de_tela as tela

_J = r"^(?:jarvis\s+)?"
_FESTA = r"(?:festas?|natal|natalino|ano\s+novo|reveillon|fim\s+de\s+ano)"
_NOME = rf"(?:(?:o\s+|a\s+)?(?:tema|modo|decoracao|clima|visual)\s+(?:de\s+|do\s+|das?\s+)?{_FESTA}|(?:a\s+)?neve(?:\s+da\s+tela)?)"
_LIGA = re.compile(rf"{_J}(?:liga|ligue|ativa|ative|coloca|coloque|poe|bota|volta\s+com)\s+{_NOME}$")
_DESLIGA = re.compile(rf"{_J}(?:desliga|desligue|desativa|desative|tira|tire|remove|remova)\s+{_NOME}$")


def _parse(norm: str, _original: str = "") -> Optional[dict]:
    if _DESLIGA.search(norm):
        return {"ligar": False}
    return {"ligar": True} if _LIGA.search(norm) else None


def _data(md: str) -> str:
    return f"{int(md[3:])}/{md[:2]}"


@skill(
    name="tema_de_festas",
    title="mudar o tema de festas",
    description="Liga ou desliga o tema temporário de Natal e Ano Novo nas telas (cores, neve e brilho). Não toca som.",
    permission=Permission.ACTION,
    timeout=6,
    parse=_parse,
    params={"type": "object", "required": ["ligar"], "properties": {"ligar": {"type": "boolean"}}},
    examples=["desliga o tema de Natal", "liga o tema de festas"],
)
async def tema_de_festas(ctx: SkillContext, ligar: bool) -> SkillResult:
    cfg = await asyncio.to_thread(festas.ligar, bool(ligar))
    await ctx.broadcast({"type": "prefs_updated", "festas": prefs.get_all()["festas"]})
    t = festas.tema(st=cfg)
    if ligar:
        if t["festa"]:
            return SkillResult(speech=f"Tema de {festas.NOMES[t['festa']]} ligado, senhor. Ele sai sozinho no fim do dia {_data(cfg[t['festa']][1])}.")
        return SkillResult(speech=f"Tema de festas ligado, senhor. Ele aparece sozinho no Natal, dia {_data(cfg['natal'][0])}, "
                                  f"e no Ano Novo, dia {_data(cfg['ano_novo'][0])}.")
    if t["chave"]:
        return SkillResult(speech=f"Tirei o tema de {festas.NOMES[t['chave'].rsplit('-', 1)[0]]}, senhor. O da próxima festa continua marcado.")
    return SkillResult(speech="Tema de festas desligado, senhor. Ele não aparece mais, até o senhor ligar.")


# ------------------------------------------------------------------ retrospectiva do ano e saudação para a casa
def _n(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def fala_retrospectiva(r: dict) -> str:
    feitos = [t for n, t in ((r["tarefas"], _n(r["tarefas"], "tarefa concluída", "tarefas concluídas")),
                             (r["ofensiva"], f"recorde de {_n(r['ofensiva'], 'dia seguido', 'dias seguidos')} de missões"),
                             (r["ideias"], _n(r["ideias"], "ideia anotada", "ideias anotadas"))) if n]
    lazer = []
    if r["filme"]:
        nota = r["filme"]["nota"]
        lazer.append(f"o senhor viu {r['filme']['titulo']}" + (f" e deu nota {nota}" if nota is not None else ""))
    if r["jogos"]:
        lazer.append(f"acompanhei com o senhor {_n(r['jogos'], 'jogo', 'jogos')} do Palmeiras")
    partes = []
    if feitos:
        partes.append(f"Seu {r['ano']}, pelo que eu registrei: {', '.join(feitos[:-1]) + ' e ' + feitos[-1] if len(feitos) > 1 else feitos[0]}.")
    if lazer:
        texto = "; ".join(lazer)
        partes.append(texto[0].upper() + texto[1:] + ".")
    if r["tela"]:
        partes.append(f"De tela, {tela.fmt(r['tela'])} desde {r['tela_desde']}" + (f", mais no {r['apps'][0][0]}." if r["apps"] else "."))
    return " ".join(partes) or f"Ainda não tenho registro de {r['ano']} para uma retrospectiva, senhor."


@skill(
    name="retrospectiva_do_ano",
    title="mostrar a retrospectiva do ano",
    description="Retrospectiva leve do ano: tarefas, missões, ideias, filme, jogos do Palmeiras e tempo de tela.",
    permission=Permission.READ,
    timeout=8,
    llm=False,  # os números ficam no PC: a frase abaixo basta, nenhuma IA precisa ler
    triggers=[rf"{_J}(?:(?:mostra|abre|faz|quero|me\s+mostra)\s+)?(?:a\s+|uma\s+)?(?:minha\s+)?(?:retrospectiva|resumo|balanco)\s+(?:do|deste|desse)\s+(?:meu\s+)?ano$",
              rf"{_J}como\s+foi\s+(?:o\s+)?meu\s+ano$"],
    params={"type": "object", "properties": {}},
    examples=["retrospectiva do ano", "como foi meu ano?"],
)
def retrospectiva_do_ano(ctx: SkillContext) -> SkillResult:
    r = festas.retrospectiva(festas.ano_da_retrospectiva())
    linhas = [("Tarefas concluídas", r["tarefas"]), ("Recorde de dias seguidos", r["ofensiva"]), ("XP somado até hoje", r["xp"]), ("Ideias anotadas", r["ideias"])]
    if r["filme"]:
        nota = r["filme"]["nota"]
        linhas.append(("Filme", r["filme"]["titulo"] + (f" · {nota}/10" if nota is not None else "")))
    linhas.append(("Jogos do Palmeiras", r["jogos"]))
    if r["tela"]:
        linhas += [(f"Tempo de tela desde {r['tela_desde']}", tela.fmt(r["tela"])), *((f"  {a}", tela.fmt(s)) for a, s in r["apps"])]
    rows = [{"label": a, "value": str(v)} for a, v in linhas if v]
    cartao = {"type": "skill", "data": {"tag": f"SEU {r['ano']}", "source": "só o que eu registrei", "rows": rows}}
    return SkillResult(speech=fala_retrospectiva(r), cards=[cartao] if rows else [])


@skill(
    name="saudacao_da_casa",
    title="saudar a casa",
    description="Deseja Feliz Natal, Feliz Ano Novo ou Boas Festas em voz alta para todos da casa. Só quando o usuário pedir.",
    permission=Permission.READ,
    timeout=5,
    llm=False,
    casa=True,  # vale no modo família: a frase é genérica e não lê nada
    triggers=[rf"{_J}(?:deseja|deseje|desejar|fala|fale|diz|diga)\s+(?:um\s+)?(?P<qual>feliz\s+natal|feliz\s+ano\s+novo|boas\s+festas)\s+"
              r"(?:para|pra|a|pro)\s+(?:o\s+|a\s+)?(?:todos|todo\s+mundo|casa|familia|pessoal|galera|visitas?|gente)$"],
    params={"type": "object", "required": ["qual"], "properties": {"qual": {"type": "string"}}},
    examples=["deseja feliz Natal para a casa"],
)
def saudacao_da_casa(ctx: SkillContext, qual: str) -> SkillResult:
    frase = {"natal": "Feliz Natal", "novo": "Feliz Ano Novo"}.get(qual.split()[-1], "Boas festas")
    return SkillResult(speech=f"{frase} a todos desta casa.")
