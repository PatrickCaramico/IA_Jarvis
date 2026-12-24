"""Skill do microfone: ligar a espera pelo nome ("me espera chamar") e desligar o microfone ("desliga o microfone").

V9.6.3: são só dois modos. Fechado (padrão): nada ouve; o microfone abre no 🎙, no espaço ou na tecla do app, para um
pedido. Espera: só o nome "Jarvis" é reconhecido, no próprio PC. O antigo "sempre ouvindo" saiu: transcrevia a conversa
antes do chamado. Desligado, só volta por botão, tecla ou pedido por outro canal: com ele fechado, a voz não chega.
"""
from __future__ import annotations

import re

from core.skills import Permission, SkillContext, SkillResult, skill
from modules import microfone

_MIC = r"(?:o\s+)?(?:seu\s+|meu\s+)?(?:microfone|mic)"
_DESLIGA = re.compile(rf"^(?:jarvis\s+)?(?:por\s+favor\s+)?(?:(?:desliga|desligue|desligar|desativa|desative|fecha|feche)\s+{_MIC}"
                      r"|(?:para|pare|parar)\s+de\s+(?:me\s+)?(?:ouvir|escutar)(?:\s+(?:por\s+enquanto|agora|o\s+tempo\s+todo|toda\s+hora|sempre))?"
                      r"|(?:desliga|desligue|desativa|desative)\s+(?:a\s+)?(?:escuta(?:\s+continua)?|espera|palavra\s+(?:de\s+)?ativacao)"
                      r"|(?:microfone|mic)\s+(?:so|somente|apenas)\s+(?:no|pelo|quando\s+eu\s+apertar\s+o)\s+botao)(?:\s+por\s+favor)?$")
_LIGA = re.compile(rf"^(?:jarvis\s+)?(?:por\s+favor\s+)?(?:(?:liga|ligue|ligar|ativa|ative|abre|abra)\s+(?:{_MIC}|(?:a\s+)?(?:escuta(?:\s+continua)?|espera|palavra\s+(?:de\s+)?ativacao))"
                   r"|(?:pode\s+)?(?:me\s+)?(?:espera|espere|esperar)\s+(?:eu\s+)?(?:te\s+)?chamar"
                   r"|(?:pode\s+)?(?:fica|ficar|fique)\s+(?:me\s+)?(?:ouvindo|escutando)(?:\s+(?:o\s+tempo\s+todo|sempre|toda\s+hora))?"
                   r"|(?:microfone|mic)\s+sempre\s+(?:ligado|ativo|ouvindo))(?:\s+por\s+favor)?$"
                   r"|\b(?:(?:so|somente|apenas)\s+(?:me\s+)?(?:ou[cv]a|escuta|escute|ouve|ouvir|escutar|responda|responde)"
                   r"|(?:microfone|mic|me\s+ou[cv]a|me\s+escuta|me\s+escute|ouve|ouvir|escuta|escutar)\s+(?:so|somente|apenas))\s+"
                   r"quando\s+eu\s+(?:chamar|falar|disser)(?:\s+(?:o\s+)?(?:seu\s+nome|jarvis))?\b")

DESLIGADO = "Microfone desligado, senhor. Para voltar, use o botão, a tecla ou me escreva."
LIGADO = "Certo, senhor. Espero o senhor dizer Jarvis; antes disso, nada é gravado nem transcrito."


@skill(
    name="modo_microfone",
    title="ligar a espera pelo nome",
    description="Liga a espera: o microfone do PC fica aberto só para reconhecer o nome 'Jarvis', localmente. Use só quando o usuário pedir.",
    permission=Permission.ACTION,
    timeout=8,
    parse=lambda norm, _o: {} if _LIGA.search(norm) else None,
    params={"type": "object", "properties": {}},
    examples=["liga o microfone", "me espera chamar", "só me ouça quando eu chamar Jarvis"],
)
async def modo_microfone(ctx: SkillContext) -> SkillResult:
    s = await microfone.mudar_modo("palavra")
    if not s["ouvido"]:  # não diz que está ouvindo se ninguém está
        return SkillResult(speech=f"Liguei a espera, senhor, mas ainda não ouço: {s['motivo']}. {s['acao']}")
    return SkillResult(speech=LIGADO)


@skill(
    name="parar_de_ouvir",
    title="desligar o microfone",
    description="Desliga o microfone do JARVIS: ele fecha e só abre de novo pelo botão, pela tecla ou a pedido escrito.",
    permission=Permission.ACTION,
    timeout=8,
    parse=lambda norm, _o: {} if _DESLIGA.match(norm) else None,
    params={"type": "object", "properties": {}},
    public=True,  # nada pessoal e só FECHA o microfone: vale com a central bloqueada
    examples=["Jarvis, desliga o microfone", "Jarvis, para de ouvir"],
)
async def parar_de_ouvir(ctx: SkillContext) -> SkillResult:
    await microfone.mudar_modo("botao")
    return SkillResult(speech=DESLIGADO)


@skill(
    name="estado_microfone",
    title="dizer como está o microfone",
    description="Diz se o microfone do JARVIS está desligado, esperando o nome, ouvindo ou com erro, e quanto pesa no PC.",
    permission=Permission.READ,
    timeout=5,
    triggers=[r"^(?:jarvis\s+)?(?:o\s+)?(?:seu\s+)?microfone\s+(?:esta|ta)\s+(?:desligado|aberto|ativo|ouvindo)$",
              r"^(?:jarvis\s+)?como\s+(?:esta|ta)\s+o\s+(?:seu\s+)?microfone$"],
    params={"type": "object", "properties": {}},
    examples=["como está o microfone?", "o microfone está desligado?"],
)
def estado_microfone(ctx: SkillContext) -> SkillResult:
    from modules import microfone

    return SkillResult(speech=frase(microfone.situacao()))


def frase(s: dict) -> str:
    base = {"desligado": "O microfone está desligado, senhor. Ele só abre pelo botão ou pela tecla.",
            "espera": "O microfone está em espera, senhor: só reconheço o meu nome.",
            "ouvindo": "Estou ouvindo o senhor agora.",
            "pausado": f"A espera está pausada {s['motivo']}, senhor.",
            "erro": f"O microfone está com erro, senhor: {s['motivo']}. {s['acao']}"}[s["estado"]]
    if s["estado"] in ("espera", "pausado") and s["peso"] is not None:
        base += " Está pesado para o PC." if s["pesado"] else " Está leve para o PC."
    return base.strip()
