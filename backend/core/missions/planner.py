"""V9.6.2: planejador das Missões — a IA transforma o objetivo do usuário num plano de Skills.

A IA recebe o catálogo de Skills como funções (nome, descrição e o mesmo JSON Schema do function calling) e as
receitas prontas, e devolve SÓ um JSON com os passos. Aqui o plano é conferido como o executor confere uma
chamada da IA: passo com Skill inexistente/desligada ou com parâmetro inválido é DESCARTADO. A IA nunca roda um
comando solto: ela só escolhe Skills do catálogo, que depois passam pelo executor (permissão, "sim", prazo).

Sem IA (fora do ar, sem chave ou resposta sem JSON), a frase ainda vale se casar com uma receita pronta.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Optional

from core.missions import recipes

log = logging.getLogger("jarvis.missions")

MAX_STEPS = 12
# Skills que controlam a própria missão: nunca entram num plano (evita missão dentro de missão)
CONTROL = {"iniciar_missao", "status_da_missao", "cancelar_missao", "pausar_missao", "retomar_missao"}
# Parâmetros que liberam algo "só desta vez" depois de um "sim": a IA nunca pode preencher por conta própria
# (ex.: deep_brief.uma_vez pularia a pergunta da pesquisa profunda desligada).
RESERVED_ARGS = {"uma_vez"}
STEPS_MODULE = "skills.missoes.passos"


@dataclass
class Plan:
    titulo: str = ""
    receita: str = ""
    passos: list[dict] = field(default_factory=list)
    descartados: list[str] = field(default_factory=list)  # motivo de cada passo jogado fora (vai para o log)
    cortados: int = 0  # passos acima do limite de 12
    origem: str = "ia"  # ia | receita

    @property
    def ok(self) -> bool:
        return bool(self.passos)


def plannable() -> list:
    """Skills que a missão pode usar: as ligadas que a IA ou a voz já acionam, mais os passos próprios de missão
    (skills/missoes/passos.py, fora da conversa comum). Ficam de fora as de controle da missão e as que só rodam
    depois de um "sim" vindo de outro código (sem gatilho e fora da IA)."""
    from core.skills import registry

    out = []
    for sk in registry.available():
        if sk.name in CONTROL:
            continue
        if sk.llm or sk.triggers or sk.parse is not None or sk.module == STEPS_MODULE:
            out.append(sk)
    return out


def _catalog_text(skills: list) -> str:
    funcs = [{"nome": s.name, "permissao": s.permission.value, "descricao": s.description,
              "parametros": s.params} for s in skills]
    return json.dumps(funcs, ensure_ascii=False, separators=(",", ":"))


PROMPT = """Você é o planejador de MISSÕES do JARVIS. O usuário deu um objetivo; monte um plano usando SOMENTE as
funções do catálogo abaixo, em ordem. Regras:
- No máximo {max_steps} passos; use o mínimo necessário. Nada de passo que não esteja no catálogo.
- "args" segue o JSON Schema "parametros" da função (tipos e enum exatos). Não invente parâmetros.
- "porque": uma frase curta em português dizendo para que serve o passo.
- "alternativa" (opcional): outra função do catálogo para tentar UMA vez se o passo falhar.
- "opcional": true quando a missão pode seguir mesmo se o passo falhar.
- Para usar a resposta do passo anterior num texto, escreva exatamente {{{{anterior}}}}.
- Se o objetivo for uma das RECEITAS, responda {{"receita": "<nome>", "params": {{...}}}} em vez dos passos.
- Se nada no catálogo resolve o objetivo, responda {{"passos": []}}.
Responda APENAS com JSON, sem texto em volta, neste formato:
{{"titulo": "nome curto da missão", "passos": [{{"skill": "nome", "args": {{}}, "porque": "...",
"alternativa": {{"skill": "nome", "args": {{}}}}, "opcional": false}}]}}

RECEITAS:
{recipes}

CATÁLOGO (funções):
{catalog}

OBJETIVO DO USUÁRIO: {goal}"""


def _parse_json(text: str) -> Any:
    if not text:
        return None
    cleaned = re.sub(r"```(?:json)?", "", text)
    start = cleaned.find("{")
    if start < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(cleaned[start:])
        return obj
    except ValueError:
        return None


def _check_call(raw: Any, by_name: dict) -> tuple[Optional[dict], str]:
    """Confere uma chamada {skill, args}. Devolve (chamada limpa, "") ou (None, motivo)."""
    from core.skills.executor import ArgumentError, validate_args

    if not isinstance(raw, dict):
        return None, "passo sem formato"
    name = str(raw.get("skill") or raw.get("nome") or "").strip()
    sk = by_name.get(name)
    if sk is None:
        return None, f"skill inexistente ou indisponível: {name or '?'}"
    args = raw.get("args") if isinstance(raw.get("args"), dict) else {}
    args = {k: v for k, v in args.items() if k not in RESERVED_ARGS}
    declared = set((sk.params.get("properties") or {}).keys())
    extra = [k for k in args if k not in declared]
    if extra:
        return None, f"{name}: parâmetro desconhecido ({', '.join(extra)})"
    # o marcador {{anterior}} só é resolvido na hora de rodar: confere o resto do schema com um texto qualquer
    probe = {k: ("x" if v == recipes.PREVIOUS else v) for k, v in args.items()}
    try:
        validate_args(sk, probe)
    except ArgumentError as exc:
        return None, f"{name}: {exc}"
    return {"skill": name, "args": args}, ""


def validate(raw: Any, max_steps: int = MAX_STEPS) -> Plan:
    """Transforma a resposta da IA (já como objeto) num plano seguro."""
    plan = Plan()
    if not isinstance(raw, dict):
        return plan
    if raw.get("receita"):
        built = recipes.build(str(raw["receita"]), raw.get("params") if isinstance(raw.get("params"), dict) else {})
        if built is None:
            plan.descartados.append(f"receita desconhecida ou incompleta: {raw.get('receita')}")
            return plan
        out = validate({k: v for k, v in built.items() if k != "receita"}, max_steps)
        out.receita = built["receita"]
        return out
    plan.titulo = str(raw.get("titulo") or "").strip()[:60]
    steps = raw.get("passos")
    if not isinstance(steps, list):
        return plan
    by_name = {s.name: s for s in plannable()}
    for item in steps:
        call, why = _check_call(item, by_name)
        if call is None:
            plan.descartados.append(why)
            continue
        step = {**call, "porque": str(item.get("porque") or "").strip()[:140],
                "opcional": bool(item.get("opcional"))}
        if item.get("alternativa"):
            alt, why_alt = _check_call(item["alternativa"], by_name)
            if alt is not None:
                step["alternativa"] = alt
            else:
                plan.descartados.append(f"alternativa: {why_alt}")
        plan.passos.append(step)
    if len(plan.passos) > max_steps:
        plan.cortados = len(plan.passos) - max_steps
        plan.passos = plan.passos[:max_steps]
    return plan


def _ask_ai(goal: str, skills: list) -> str:
    from services import llm_orchestrator

    prompt = PROMPT.format(max_steps=MAX_STEPS, recipes=recipes.describe(), catalog=_catalog_text(skills),
                           goal=goal.strip()[:400])
    return llm_orchestrator.ask_text(prompt, max_tokens=1400)


def _budget_s() -> float:
    try:
        from config import settings

        return float(getattr(settings, "LLM_TURN_BUDGET_S", 50) or 50)
    except Exception:  # noqa: BLE001
        return 50.0


def from_recipe(norm: str) -> Optional[Plan]:
    hit = recipes.match(norm)
    if not hit:
        return None
    built = recipes.build(*hit)
    if built is None:
        return None
    plan = validate({k: v for k, v in built.items() if k != "receita"})
    plan.receita, plan.origem = built["receita"], "receita"
    return plan if plan.ok else None


async def make_plan(goal: str, norm: str = "") -> Plan:
    """Monta o plano: a IA (com prazo) e, se ela falhar ou não devolver nada útil, a receita pela frase."""
    skills = plannable()
    plan = Plan()
    if skills:
        try:
            text = await asyncio.wait_for(asyncio.to_thread(_ask_ai, goal, skills), timeout=_budget_s())
            plan = validate(_parse_json(text))
        except asyncio.TimeoutError:
            log.warning("Missão: a IA não respondeu o plano dentro do prazo")
        except Exception:  # noqa: BLE001 - sem IA, a receita ainda pode valer
            log.exception("Missão: falha ao pedir o plano para a IA")
    if plan.descartados:
        log.info("Missão: passos descartados do plano: %s", "; ".join(plan.descartados))
    if not plan.ok:
        fallback = from_recipe(norm)
        if fallback is not None:
            return fallback
    return plan
