"""V9.6.2: receitas prontas de Missão (o plano que a IA usa quando reconhece o pedido).

Cada receita é um plano no mesmo formato que o planejador valida (Skill, parâmetros e porquê). A IA recebe as
receitas no pedido do plano e pode escolher uma pelo nome; sem IA (fora do ar ou sem chave), a frase ainda casa
com a receita pelo `match` local.

Campos de um passo:
- skill, args, porque: o que rodar, com quais parâmetros e por quê (aparece no cartão MISSÃO);
- alternativa (opcional): outro {skill, args} tentado UMA vez se o passo falhar;
- opcional (opcional): se falhar, a missão segue (ex.: e-mail não conectado não estraga o "pronto para trabalhar").
Parâmetro com o texto "{{anterior}}" recebe a resposta do último passo que deu certo (ex.: o dossiê que vai
para o celular).
"""
from __future__ import annotations

import copy
import re
from typing import Optional

PREVIOUS = "{{anterior}}"

RECIPES: dict[str, dict] = {
    "noite_de_jogo": {
        "titulo": "Noite de jogo",
        "descricao": "Deixa tudo pronto para assistir ao jogo do time: modo torcedor, lembrete e música do esquenta.",
        "passos": [
            {"skill": "ligar_modo_torcedor", "args": {},
             "porque": "Deixa a central no clima do jogo, com as notícias e o placar."},
            {"skill": "lembrete_do_jogo", "args": {"minutos_antes": 30},
             "porque": "Avisa meia hora antes do apito inicial.", "opcional": True},
            {"skill": "tocar_playlist", "args": {"busca": "esquenta Palmeiras"},
             "porque": "Música para o esquenta.", "opcional": True,
             "alternativa": {"skill": "tocar_playlist", "args": {"busca": "hinos do Palmeiras"}}},
        ],
    },
    "pronto_para_trabalhar": {
        "titulo": "Pronto para trabalhar",
        "descricao": "Prepara o PC para o trabalho: workspace, janelas organizadas, playlist de foco e resumo dos e-mails.",
        "passos": [
            {"skill": "abrir_workspace", "args": {"nome": "trabalho"},
             "porque": "Abre os programas do workspace de trabalho, se ele estiver salvo.", "opcional": True},
            {"skill": "organizar_janelas", "args": {"layout": "grade"},
             "porque": "Arruma as janelas abertas em grade."},
            {"skill": "tocar_playlist", "args": {"busca": "foco profundo"},
             "porque": "Música para concentrar.", "opcional": True,
             "alternativa": {"skill": "tocar_playlist", "args": {"busca": "lo-fi para estudar"}}},
            {"skill": "resumo_dos_emails", "args": {},
             "porque": "Diz o que chegou e o que pede uma ação sua.", "opcional": True},
        ],
    },
    "pesquisa_no_celular": {
        "titulo": "Pesquisa com resumo no celular",
        "descricao": "Pesquisa um tema a fundo (dossiê com fontes) e manda o resumo para o celular. Precisa do tema.",
        "precisa": ["tema"],
        "passos": [
            {"skill": "deep_brief", "args": {"tema": "{tema}"},
             "porque": "Pesquisa o tema a fundo, com fontes."},
            {"skill": "manda_pro_celular", "args": {"texto": PREVIOUS, "titulo": "Dossiê: {tema}"},
             "porque": "Leva o resumo para o celular."},
        ],
    },
}

# "modo trabalho" fica de fora de propósito: é frase do modules/system_control.py (foco total).
_MATCH = (
    ("noite_de_jogo", re.compile(
        r"\bnoite de (?:jogo|futebol)\b|\bprepara(?:r|e)? (?:tudo |o pc )?(?:pro|para o) jogo\b")),
    ("pronto_para_trabalhar", re.compile(
        r"\bpronto (?:pra|para) (?:trabalhar|o trabalho)\b"
        r"|\bprepara(?:r|e)? (?:tudo |o pc )?(?:pra|para) (?:trabalhar|o trabalho)\b")),
    ("pesquisa_no_celular", re.compile(
        r"\bpesquis\w*\s+(?:sobre\s+|a fundo\s+(?:sobre\s+)?)?(?P<tema>.+?)\s+e\s+(?:me\s+)?(?:manda|mande|envia|envie)"
        r"\b.*\b(?:celular|telefone)\b")),
)


def describe() -> str:
    """As receitas para o pedido do plano (a IA lê)."""
    lines = []
    for name, r in RECIPES.items():
        need = f" Parâmetros: {', '.join(r['precisa'])}." if r.get("precisa") else ""
        lines.append(f"- {name}: {r['descricao']}{need}")
    return "\n".join(lines)


def _fill(value, params: dict):
    if isinstance(value, str) and value != PREVIOUS:
        try:
            return value.format(**params)
        except (KeyError, IndexError, ValueError):
            return value
    if isinstance(value, dict):
        return {k: _fill(v, params) for k, v in value.items()}
    return value


def build(name: str, params: Optional[dict] = None) -> Optional[dict]:
    """O plano da receita com os parâmetros preenchidos (None: receita desconhecida ou faltou parâmetro)."""
    r = RECIPES.get(name or "")
    if not r:
        return None
    params = {k: str(v).strip() for k, v in (params or {}).items() if str(v or "").strip()}
    if any(k not in params for k in r.get("precisa", [])):
        return None
    steps = [_fill(copy.deepcopy(s), params) for s in r["passos"]]
    return {"titulo": r["titulo"], "receita": name, "passos": steps}


def match(norm: str) -> Optional[tuple[str, dict]]:
    """Reconhece a receita pela frase normalizada, sem IA. Devolve (nome, parâmetros) ou None."""
    for name, rx in _MATCH:
        m = rx.search(norm or "")
        if m:
            return name, {k: v.strip(" .,!?") for k, v in m.groupdict().items() if v}
    return None
