"""A ilha em outro monitor, por voz ou texto (V9.6.8): "joga a ilha para a outra tela", "ilha no monitor 2".

Só guarda a escolha (modules/ilha_telas.py); a janela anda no app do Windows em até 3 segundos.
"""
from __future__ import annotations

import re
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill

_NUM = {"um": 1, "dois": 2, "tres": 3, "quatro": 4, "primeiro": 1, "primeira": 1, "segundo": 2, "segunda": 2, "terceiro": 3, "terceira": 3}
_VERBO = (r"(?:joga|jogue|leva|leve|move|mova|manda|mande|passa|passe|poe|ponha|coloca|coloque|bota|bote|muda|mude|traz|traga|volta|volte|"
          r"deixa|deixe|quero|usa|use)")
_LUGAR = (r"(?:(?P<outra>outr[oa])\s+(?:tela|monitor)|(?:tela|monitor)\s+(?:d[aoe]\s+)?(?P<lado>direita|esquerda|meio|principal)|"
          r"(?:tela|monitor)\s+(?P<n>[1-9]|um|dois|tres|quatro)|(?P<ord>primeir[oa]|segund[oa]|terceir[oa])\s+(?:tela|monitor))")
_FRASE = re.compile(rf"^(?:jarvis[\s,]+)?(?:{_VERBO}\s+)?(?:a\s+)?ilha\s+(?:de\s+volta\s+)?(?:para|pra|pro|no|na|ao|a)\s+(?:a\s+|o\s+)?{_LUGAR}$")


_VOLTA = re.compile(rf"^(?:jarvis[\s,]+)?{_VERBO}\s+a\s+ilha\s+(?:de\s+volta(?:\s+(?:para|pra)\s+ca)?|(?:para|pra)\s+ca)$")


def _parse(norm: str, _original: str) -> Optional[dict]:
    if _VOLTA.match(norm.strip(" .!?")):  # "traz a ilha de volta"
        return {"lado": "principal"}
    m = _FRASE.match(norm.strip(" .!?"))
    if not m:
        return None
    if m["n"] or m["ord"]:
        n = m["n"] or m["ord"]
        return {"monitor": int(n) if n.isdigit() else _NUM[n]}
    return {"lado": "outra" if m["outra"] else m["lado"]}


def _achar(mons: list, atual, monitor: Optional[int], lado: str):
    ordem = sorted(mons, key=lambda m: (m.left, m.top))
    if monitor:
        return next((m for m in mons if m.index == monitor), None)
    if lado == "outra":  # a seguinte à da ilha, da esquerda para a direita
        aqui = next((i for i, m in enumerate(ordem) if atual and m.index == atual.index), None)
        return None if aqui is None else ordem[(aqui + 1) % len(ordem)]
    if lado == "principal":
        return next((m for m in mons if m.primary), None)
    if lado == "meio":
        return ordem[1] if len(ordem) == 3 else None
    return {"esquerda": ordem[0], "direita": ordem[-1]}.get(lado)


@skill(
    name="ilha_tela",
    title="mudar a ilha de tela",
    description="Leva a ilha do JARVIS (a barrinha no topo da tela) para outro monitor.",
    permission=Permission.ACTION,
    timeout=8,
    parse=_parse,
    params={"type": "object",
            "properties": {"monitor": {"type": "integer", "minimum": 1, "maximum": 8, "description": "Número do monitor (1 é o principal)."},
                           "lado": {"type": "string", "enum": ["outra", "direita", "esquerda", "meio", "principal"]}}},
    examples=["joga a ilha para a outra tela", "ilha no monitor 2", "volta a ilha para a tela principal", "traz a ilha de volta"],
)
def ilha_tela(ctx: SkillContext, monitor: Optional[int] = None, lado: str = "") -> SkillResult:
    from modules import desk, ilha_telas, modo_gamer
    from skills.tela_jarvis import tela

    mons, ilha = ilha_telas.monitores(), desk.config()["ilha"]
    if not mons:
        return SkillResult(ok=False, speech="Não consegui ver os monitores deste computador agora, senhor.")
    if len(mons) == 1:
        return SkillResult(ok=False, speech="Só há um monitor ligado, senhor. A ilha fica nele.")
    if not monitor and not lado:
        lado = "outra"
    alvo = _achar(mons, ilha_telas.atual(ilha), monitor, lado)
    if alvo is None:
        return SkillResult(ok=False, speech=f"Não achei esse monitor, senhor. Há {len(mons)} ligados.")
    onde, estava = tela.spoken_monitor(alvo, mons), ilha_telas.mesma(alvo, ilha_telas.atual(ilha))
    if not ilha_telas.escolher(alvo, mons):
        return SkillResult(ok=False, speech=f"Não consegui guardar {onde}, senhor. A ilha continua onde estava.")
    if ilha["ligada"] is False:
        return SkillResult(speech=f"Guardei {onde}, senhor, mas a ilha está desligada nas configurações.")
    if not ilha_telas.aberta():
        return SkillResult(speech=f"Guardei {onde}, senhor. A ilha não está aberta agora; ela vai para lá quando abrir.")
    if estava:  # só depois das duas de cima: fechada ou desligada, ela não está em lugar nenhum. A escolha fica guardada do mesmo jeito
        return SkillResult(speech=f"A ilha já está n{onde}, senhor.")
    if modo_gamer.ligado():
        return SkillResult(speech=f"Levei a ilha para {onde}, senhor. Ela segue recolhida no Modo Gamer.")
    return SkillResult(speech=f"Levando a ilha para {onde}, senhor.")
