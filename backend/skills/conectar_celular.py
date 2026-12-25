"""V9.6.5: "como conecto no aplicativo mobile?": abre o passo a passo na tela e fala o resumo curto.

Só mostra: não pareia, não aprova aparelho e não liga microfone nem câmera. Fora do PC, responde sem abrir o código (ele tem a chave).
"""
from __future__ import annotations

from core.skills import Permission, SkillContext, SkillResult, skill
from modules import conectar_celular as ajuda

_APP = r"(?:o\s+|meu\s+|no\s+|ao\s+|do\s+|pelo\s+)?(?:(?:app|aplicativo)(?:\s+(?:mobile|do\s+(?:celular|jarvis)|no\s+celular|de\s+celular))?|celular|telefone)"
_LIGAR = r"(?:conect\w+|pare(?:ar|io|ia)|ligar|ligo|vincul\w+)"


@skill(
    name="ajuda_conectar_celular",
    title="ajudar a conectar o celular",
    description="Mostra o passo a passo para conectar o aplicativo do celular ao JARVIS, com o código e as versões.",
    permission=Permission.READ,
    timeout=10,
    triggers=[rf"^(?:jarvis\s+)?(?:como\s+(?:eu\s+|que\s+eu\s+|faco\s+(?:para|pra)\s+|e\s+que\s+)?|(?:me\s+)?ajud\w+\s+a\s+|quero\s+|preciso\s+){_LIGAR}\s+(?:o\s+jarvis\s+)?{_APP}(?:\s+(?:no|ao|com\s+o)\s+(?:jarvis|pc|computador))?$",
              rf"^(?:jarvis\s+)?(?:meu\s+|o\s+)?(?:celular|aplicativo|app)\s+nao\s+{_LIGAR}$",
              r"^(?:jarvis\s+)?como\s+(?:eu\s+)?(?:instalo|atualizo|instalar|atualizar)\s+(?:o\s+)?(?:app|aplicativo)(?:\s+(?:no|do)\s+(?:celular|jarvis))?$"],
    params={"type": "object", "properties": {}},
    examples=["como conecto no aplicativo mobile?", "como atualizo o aplicativo?"],
)
async def ajuda_conectar_celular(ctx: SkillContext) -> SkillResult:
    import asyncio

    s = await asyncio.to_thread(ajuda.situacao)
    if not ctx.remote:
        await ctx.broadcast({"type": "open_panel", "panel": "celular", "client_id": ctx.device})
    return SkillResult(speech=ajuda.resumo(s, no_celular=ctx.remote))
