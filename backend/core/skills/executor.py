"""V8.11: executa as Skills com as regras do JARVIS (permissão, "sim" nas críticas, prazo, log e disjuntor).

Toda execução passa por aqui, venha do caminho rápido (gatilho), da IA (function calling), da rota de teste
ou de outra skill (ctx.call). A IA nunca contorna estas regras: ela só PEDE a chamada.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable, Optional

from core.skills import registry
from modules import acoes, phrases, rota_ia
from core.skills.base import Permission, Skill, SkillContext, SkillResult

log = logging.getLogger("jarvis.skills")

MAX_DEPTH = 3
_COERCE = {"integer": int, "number": float}


class ArgumentError(ValueError):
    pass


def validate_args(sk: Skill, args: Optional[dict]) -> dict:
    """Confere os parâmetros contra o schema da skill (tipos, enum, obrigatórios) e converte números ditos
    como texto ("10" -> 10). Parâmetros que a skill não declarou são descartados."""
    args = dict(args or {})
    props: dict = sk.params.get("properties", {}) or {}
    out: dict[str, Any] = {}
    for key, spec in props.items():
        if key not in args or args[key] is None:
            continue
        value, kind = args[key], spec.get("type")
        if kind in _COERCE and isinstance(value, str):
            try:
                value = _COERCE[kind](value.replace(",", "."))
            except ValueError as exc:
                raise ArgumentError(f'"{key}" precisa ser um número.') from exc
        if kind == "integer" and isinstance(value, float) and value.is_integer():
            value = int(value)
        if kind == "boolean" and isinstance(value, str):
            value = value.strip().lower() in {"true", "sim", "1", "yes"}
        expected = {"string": str, "integer": int, "number": (int, float), "boolean": bool,
                    "array": list, "object": dict}[kind]
        if not isinstance(value, expected) or (kind in ("integer", "number") and isinstance(value, bool)):
            raise ArgumentError(f'"{key}" precisa ser do tipo {kind}.')
        if "enum" in spec and value not in spec["enum"]:
            raise ArgumentError(f'"{key}" precisa ser um de: {", ".join(map(str, spec["enum"]))}.')
        out[key] = value
    missing = [k for k in sk.params.get("required", []) or [] if k not in out]
    if missing:
        raise ArgumentError(f"Faltou: {', '.join(missing)}.")
    return out


def _restricted() -> bool:
    try:
        from modules import access

        return access.is_restricted()
    except Exception:  # noqa: BLE001
        return True  # na dúvida, trata como bloqueado


def _familia() -> bool:
    from modules import access

    return access.familia() == "ligada"


async def _open_on_device(url: str) -> None:
    from modules import agents

    await agents._open(url)  # noqa: SLF001 - mesmo comportamento dos agentes (abre no aparelho que pediu)


# V9.4: observadores do que o JARVIS fez (o modo gravar ouve daqui). Cada um recebe um dicionário:
# {"kind": "skill", "name", "args", "message", "origin"} quando uma skill pedida pelo usuário termina bem, e
# {"kind": "phrase", "message"} quando uma função local (modules/tools.py) atendeu a frase (core/turns.py avisa).
_observers: list[Callable[[dict], None]] = []


def observe(fn: Callable[[dict], None]) -> Callable[[dict], None]:
    if fn not in _observers:
        _observers.append(fn)
    return fn


def notify(event: dict) -> None:
    for fn in list(_observers):
        try:
            fn(event)
        except Exception:  # noqa: BLE001 - um observador com defeito nunca atrapalha o pedido
            log.exception("Observador de ações falhou")


async def execute(name: str, args: Optional[dict], ctx: Optional[SkillContext] = None) -> SkillResult:
    from core import runtime

    with runtime.turno_proprio():  # V9.6.3 (mobile): fora de um pedido, a marca de "só neste PC" acaba com a habilidade
        return await _execute(name, args, ctx)


async def _execute(name: str, args: Optional[dict], ctx: Optional[SkillContext] = None) -> SkillResult:
    ctx = ctx or SkillContext()
    sk = registry.get(name)
    if sk is None:
        return SkillResult(ok=False, speech="Não conheço essa habilidade, senhor.")
    title = sk.title or sk.name.replace("_", " ")
    if ctx.depth > MAX_DEPTH:
        return SkillResult(ok=False, speech="Essa sequência de ações ficou longa demais; parei por segurança.")
    if not registry.is_enabled(name):
        return SkillResult(ok=False, speech=f"A habilidade {title} está desligada, senhor.")
    wait = registry.paused_for(name)
    if wait:
        return SkillResult(ok=False, speech=f"A habilidade {title} falhou várias vezes e está em pausa por mais "
                                             f"{max(1, wait // 60)} minuto(s), senhor.")
    if _restricted() and not sk.public and not (sk.casa and _familia()):
        return SkillResult(ok=False, speech="Para isso, preciso que a central esteja liberada, senhor.")
    from modules import so_no_pc

    if ctx.remote and so_no_pc.habilidade(sk):  # V9.6.3 (mobile): também quando quem pede é a IA ou um "sim" do celular
        return SkillResult(ok=False, speech=so_no_pc.SAUDE_FORA if sk.sensivel and not sk.so_dono else so_no_pc.FALA, privado=sk.sensivel)
    if sk.so_dono:  # V9.6.5: antes da pergunta do "sim", que já diria do que se trata
        from modules import diario_saude

        if await asyncio.to_thread(diario_saude.com_visita):
            return SkillResult(ok=False, speech=so_no_pc.SO_DONO, privado=True)
    if not ctx.remote and so_no_pc.habilidade(sk):  # V9.6.3 (mobile): pedida no PC, a resposta aparece só no PC (e continua na conversa)
        from core import runtime

        runtime.marcar_so_neste_pc()
    if ctx.remote and not sk.allow_remote:
        return SkillResult(ok=False, speech=f"Por segurança, {title} só pode ser pedido no próprio computador.")
    try:
        clean = validate_args(sk, args)
    except ArgumentError as exc:
        log.info("skill=%s origin=%s status=args_invalid detail=%s", name, ctx.origin, exc)
        return SkillResult(ok=False, speech=f"Não entendi os detalhes para {title}: {exc}")

    if sk.permission is Permission.CRITICAL and not ctx.confirmed:
        from core import confirm

        confirm.offer("skill", {"name": name, "args": clean, "message": ctx.message, "origin": ctx.origin,
                                "remote": ctx.remote})
        log.info("skill=%s origin=%s status=awaiting_confirmation", name, ctx.origin)
        pergunta = sk.ask_confirmation_full(clean)
        confirm.registrar(pergunta)
        return SkillResult(speech=pergunta, pending=True)

    # V9.6.3: histórico de ações. Antes da ação, uma foto dos dados (para o "desfaz a última coisa" de verdade).
    registra = ctx.depth == 0 and not sk.module.startswith("skills.historico")
    antes = await asyncio.to_thread(acoes.foto) if registra and sk.permission is not Permission.READ and not sk.sensivel else None
    marca = acoes.vigiar_registro() if registra else {}
    from core import confirm, session

    pendencia = session.pending_action
    started = time.monotonic()
    if ctx.depth == 0:  # V9.1.2: a central mostra a habilidade que está rodando
        from core import runtime

        await runtime.doing(title)
    try:
        if sk.is_async:
            coro = sk.handler(ctx, **clean)
        else:
            coro = asyncio.to_thread(sk.handler, ctx, **clean)
        result = await asyncio.wait_for(coro, timeout=sk.timeout)
        if isinstance(result, str):
            result = SkillResult(speech=result)
        elif not isinstance(result, SkillResult):
            raise TypeError(f"a skill devolveu {type(result).__name__} (esperado SkillResult ou texto)")
        confirm.registrar(result.speech, pendencia)  # V9.6.3: a skill fez uma pergunta: o "sim" é para ela
    except asyncio.TimeoutError:
        ms = int((time.monotonic() - started) * 1000)
        registry.record(name, False, ms, f"passou de {sk.timeout:.0f} s")
        log.warning("skill=%s origin=%s status=timeout ms=%d", name, ctx.origin, ms)
        _log_event("Habilidade demorou demais", f"{name}: passou de {sk.timeout:.0f} s")
        if registra:
            await _registrar(sk, title, clean, ctx, "falha", antes, f"passou de {sk.timeout:.0f} s")
        return SkillResult(ok=False, speech=phrases.frase("demorou", title=title), privado=sk.sensivel)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        ms = int((time.monotonic() - started) * 1000)
        registry.record(name, False, ms, f"{type(exc).__name__}: {exc}")
        log.exception("skill=%s origin=%s status=error ms=%d", name, ctx.origin, ms)
        _log_event("Falha em uma habilidade", f"{name}: {type(exc).__name__}: {exc}")
        if registra:
            await _registrar(sk, title, clean, ctx, "falha", antes, type(exc).__name__)
        return SkillResult(ok=False, speech=phrases.frase("erro", title=title), privado=sk.sensivel)

    result.privado = result.privado or sk.sensivel  # V9.6.3
    ms = int((time.monotonic() - started) * 1000)
    registry.record(name, True, ms)
    if registra and not result.pending and not marca["feito"]:  # V9.6.3: falhou (ok=False) entra como falha, nunca como sucesso
        await _registrar(sk, title, clean, ctx, "sucesso" if result.ok else "falha", antes)
    if ctx.depth == 0 and result.ok and not result.pending and not sk.sensivel:  # V9.4: só o que o usuário pediu (não as subchamadas)
        # V9.6: com a url aberta, para o "manda isso pro celular" levar o link junto
        notify({"kind": "skill", "name": name, "args": clean, "message": ctx.message, "origin": ctx.origin,
                "url": result.url or "", "acao": marca.get("id")})
    log.info("skill=%s origin=%s permission=%s status=ok ms=%d", name, ctx.origin, sk.permission.value, ms)
    if result.url:
        try:
            await _open_on_device(result.url)
            from modules import agents

            ask = await agents.browser_question()  # V9.6.2: "Em qual navegador, senhor?" (antes ficava calado)
            if ask:
                result.speech = f"{result.speech} {ask}".strip()
        except Exception:  # noqa: BLE001
            log.exception("skill=%s não conseguiu abrir %s", name, result.url)
    return result


async def _registrar(sk, title: str, args: dict, ctx: SkillContext, resultado: str, antes, detalhe: str = "") -> None:
    """V9.6.3: grava a ação no histórico (modules/acoes.py). Nunca atrapalha o pedido se falhar."""
    try:
        alteracoes = await asyncio.to_thread(acoes.mudancas, antes) if antes is not None else {}
        rota = rota_ia.atual()
        if ctx.origin == "llm" and rota is not None and sk.nivel_acao != "leitura":  # V9.6.3: a IA pediu: qual, e por que rota
            detalhe = f"{detalhe} IA: {rota_ia.NOMES.get(rota.ia, rota.ia)}, rota {rota_ia.ROTULOS[rota.rota]}".strip()
        await asyncio.to_thread(lambda: acoes.registrar(
            titulo=title, nivel=sk.nivel_acao, resultado=resultado, origem=ctx.origin, frase="" if sk.sensivel else ctx.message,
            skill=sk.name, args={} if sk.sensivel else args, alteracoes=alteracoes, detalhe=detalhe))
    except Exception:  # noqa: BLE001
        log.exception("Histórico: não registrei %s", sk.name)


def _log_event(title: str, detail: str) -> None:
    try:
        from modules import event_log

        event_log.add("error", title, detail)
    except Exception:  # noqa: BLE001
        pass


async def run_confirmed(data: dict) -> str:
    """O usuário disse "sim" para uma ação crítica pendente (chamado por core/confirm.py)."""
    from core import voice_route

    ctx = SkillContext(message=data.get("message", ""), origin="confirm", confirmed=True,
                       remote=bool(data.get("remote")) or voice_route.is_remote())  # V9.6.3: vale quem diz o "sim"
    result = await execute(data.get("name", ""), data.get("args") or {}, ctx)
    return result.speech or ("Feito, senhor." if result.ok else "Não consegui concluir, senhor.")


def run_from_thread(loop: asyncio.AbstractEventLoop, name: str, args: dict, ctx: SkillContext) -> SkillResult:
    """A IA roda numa thread (asyncio.to_thread): executa a skill no laço principal e espera o resultado."""
    sk = registry.get(name)
    limit = (sk.timeout if sk else 10.0) + 5.0
    future = asyncio.run_coroutine_threadsafe(execute(name, args, ctx), loop)
    try:
        return future.result(timeout=limit)
    except Exception as exc:  # noqa: BLE001
        future.cancel()
        log.warning("skill=%s origin=llm status=thread_error detail=%s", name, exc)
        return SkillResult(ok=False, speech="Não consegui concluir essa ação agora, senhor.")
