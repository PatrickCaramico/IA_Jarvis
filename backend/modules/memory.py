"""Memória local do JARVIS: a conversa recente e a porta de entrada das memórias.

V9.6.3 (camada de confiança, recurso 2): os fatos não ficam mais aqui. Eles moram só no perfil vivo
(modules/perfil_vivo.py), com fonte, validade e privacidade; remember/facts/forget/get_memory repassam para lá."""
import json
from datetime import datetime
from typing import Any, Optional

Optional_str = Optional[str]

from config import settings
from core import safe_io

_PATH = settings.DATA_DIR / "memoria.json"
_DEFAULTS = {"facts": [], "preferences": {}, "routine": [], "conversation": []}


def _fresh() -> dict[str, Any]:
    # V6.7.3: cópia nova a cada vez. Antes, _DEFAULTS.copy() (rasa) devolvia as MESMAS listas, e o primeiro
    # "lembre que..." sem arquivo de memória gravava dentro do próprio padrão.
    return json.loads(json.dumps(_DEFAULTS))


def _load() -> dict[str, Any]:
    if not _PATH.exists():
        return _fresh()
    try:
        data = safe_io.read_json(_PATH)  # V8.11: cache enquanto o arquivo não muda
        return {**_fresh(), **data} if isinstance(data, dict) else _fresh()
    except (OSError, ValueError):
        return _fresh()


def _save(data: dict[str, Any]) -> None:
    safe_io.write_json(_PATH, data)  # V8.11: gravação atômica


def listas_antigas() -> list[dict[str, Any]]:
    """O que versões anteriores deixaram em memoria.json (o perfil vivo importa e depois limpa)."""
    data = _load()
    out = [dict(x) for x in data["facts"] if isinstance(x, dict)]
    out += [{**x, "category": "rotina"} for x in data["routine"] if isinstance(x, dict)]
    out += [{"text": f"{k}: {v}", "category": "jarvis"} for k, v in (data["preferences"] or {}).items() if v]
    return out


def limpar_listas_antigas() -> None:
    data = _load()
    data.update(facts=[], routine=[], preferences={})
    _save(data)


def get_memory(com_privadas: bool = True) -> dict[str, Any]:
    """A conversa recente (daqui) e os fatos (do perfil vivo), no formato de sempre."""
    from modules import perfil_vivo

    fatos = [f for f in perfil_vivo.facts() if com_privadas or not f.get("privada")]
    data = _load()

    def item(f: dict) -> dict:
        return {"text": f["texto"], "created_at": f.get("criado_em", ""), "source": f["origem"].get("como", "")}

    data["facts"] = [item(f) for f in fatos if f.get("categoria") != "rotina"]
    data["routine"] = [item(f) for f in fatos if f.get("categoria") == "rotina"]
    return data


def remember(text: str, category: str = "facts", source: str = "", phrase: str = "") -> dict[str, Any]:
    """Guarda no perfil vivo. `status` no item: novo | confirmado | credencial | bloqueado | vazio | sensivel."""
    from modules import perfil_vivo

    how = {"auto": "conversa", "missao": "missao"}.get(source, "dito")
    fact, status = perfil_vivo.add(text, category="rotina" if category == "routine" else None, phrase=phrase, how=how,
                                   confidence=1.0 if how == "missao" else None)
    if status == "novo":
        from modules import desk

        desk.xp_quietly("memoria")  # V8.0: XP do Modo Desk
    return {"text": fact["texto"] if fact else text.strip(), "status": status,
            "prazo_saiu": bool(fact and fact.get("prazo_saiu")), "created_at": fact["criado_em"] if fact else ""}


def set_preference(key: str, value: str) -> None:
    from modules import perfil_vivo

    perfil_vivo.add(f"{key}: {value.strip()}", category="jarvis", how="dito")


def esquecer_conversas(gone: list[dict[str, Any]]) -> None:
    """V9.6.3: tira da conversa guardada (e da sessão aberta) as trocas que falam de um fato apagado."""
    from core import session
    from modules import perfil_vivo

    def fala(text: str) -> bool:
        return any(perfil_vivo.fala_de(f, text) for f in gone)

    data = _load()
    left = [c for c in data["conversation"] if not fala(f"{c.get('user', '')} . {c.get('assistant', '')}")]
    if len(left) != len(data["conversation"]):
        data["conversation"] = left
        _save(data)
    session.history[:] = [h for h in session.history if not fala(str(h.get("content") or ""))]


def add_conversation(user: str, assistant: str, so_pc: bool = False) -> None:
    from modules import perfil_vivo

    if perfil_vivo.recem_apagado(f"{user} . {assistant}"):
        # V9.6.3: o próprio "esquece que ..." (e o "Esqueci: ...") traria de volta para a busca o que acabou de sair
        from core import session

        session.history[:] = [h for h in session.history if not perfil_vivo.recem_apagado(str(h.get("content") or ""))]
        user, assistant = "(pedido para esquecer uma memória)", "Feito, senhor."
    data = _load()
    data["conversation"].append({"user": user, "assistant": assistant, "at": datetime.now().isoformat(timespec="seconds"),
                                 "so_pc": bool(so_pc)})  # V9.6.3 (mobile): guardada, mas não vai a outro aparelho
    data["conversation"] = data["conversation"][-20:]
    _save(data)
    from modules import memory_index  # V9.0: e no arquivo pesquisável (todas as conversas, não só as 20 últimas)

    memory_index.add_conversation(user, assistant, so_pc=so_pc)


def last_exchange() -> Optional[dict[str, Any]]:
    """V9.6: a última troca gravada ({"user", "assistant", "at"}) ou None. O turno só grava a troca no fim, então
    durante um pedido isto é a resposta ANTERIOR (usado pelo "manda isso pro celular")."""
    items = _load().get("conversation") or []
    last = items[-1] if items else None
    return dict(last) if isinstance(last, dict) else None


def clear_conversation(scope: str = "today") -> int:
    """V6.5.16: apaga a conversa guardada ("today" = só a de hoje; "all" = todo o período).
    Fatos, preferências e rotina (o que o JARVIS sabe sobre você) ficam. Devolve quantas trocas saíram."""
    data = _load()
    before = len(data["conversation"])
    if scope == "all":
        data["conversation"] = []
    else:
        today = datetime.now().strftime("%Y-%m-%d")
        data["conversation"] = [c for c in data["conversation"] if not str(c.get("at", "")).startswith(today)]
    _save(data)
    return before - len(data["conversation"])


# V4.5: hora em que o JARVIS abriu; conversas antes disso são "de sessões anteriores"
_BOOT = datetime.now().isoformat(timespec="seconds")


def forget(text: str) -> int:
    """Esquece as memórias que falam de `text`. Devolve quantas saíram."""
    from modules import perfil_vivo

    return len(perfil_vivo.forget(text))


def facts(limit: int = 10) -> list[str]:
    """Os fatos que podem sair daqui (nuvem, missões): sem os vencidos e sem os privados."""
    from modules import perfil_vivo

    return [f["texto"] for f in perfil_vivo.validos() if not f.get("privada")][-limit:]


def prompt_context() -> str:
    data = _load()
    parts = []
    # V9.6.3: os fatos entram pelo perfil vivo (perfil_vivo.prompt_context), que respeita validade e privacidade
    # V4.5: o que foi conversado nas sessões anteriores (o histórico da sessão atual já vai junto)
    from core import voice_route

    fora = voice_route.is_remote()
    # sem a marca = guardada antes de ela existir: não se sabe, então fica aqui
    previous = [c for c in data["conversation"] if c.get("at", "") < _BOOT and not (fora and c.get("so_pc", True))][-6:]
    if previous:
        lines = [f"- Usuário: {c['user'][:160]} | JARVIS: {c['assistant'][:200]}" for c in previous]
        parts.append("Conversas recentes de sessões anteriores:\n" + "\n".join(lines))
    # V9.6.3: o humor registrado não vai mais para IA nenhuma (o diário de saúde fica no PC)
    return "\n".join(parts)


# ------------------------------------------------------------------ V4.5: comandos de voz
import re as _re  # noqa: E402

_REMEMBER_RE = _re.compile(r"^(?:jarvis\s+)?(?:lembre|lembra|lembrar|aprenda|aprende|guarde|guarda|grave|grava|anote|anota)"
                           r"(?:\s+(?:na|em)\s+(?:sua\s+)?memoria)?\s+(?:que|disso:?)\s+(.+)$")
_RECALL_RE = _re.compile(r"^(?:jarvis\s+)?(?:o que (?:voce|vc) (?:lembra|sabe|aprendeu)(?: de mim| sobre mim)?|"
                         r"(?:mostra|mostre|quais sao) (?:as )?(?:suas )?memorias)\??$")
_FORGET_RE = _re.compile(r"^(?:jarvis\s+)?(?:esqueca|esquece|esquecer|apague da memoria|apaga da memoria)\s+(?:que\s+|de\s+|sobre\s+)?(.+)$")


def handle_voice(norm: str, original: str) -> Optional_str:
    """'lembre que meu time é o Palmeiras' / 'o que você lembra de mim?' / 'esqueça o dentista'."""
    m = _REMEMBER_RE.match(norm)
    if m:
        # Guarda o texto como foi dito (com acentos), sem o "lembre que"
        raw = _re.split(r"\b(?:que|disso:?)\s+", original, maxsplit=1, flags=_re.IGNORECASE)
        fact = (raw[1] if len(raw) > 1 else m.group(1)).strip().rstrip(".!")
        if not fact:
            return None
        item = remember(fact[0].upper() + fact[1:], phrase=original)
        status = item["status"]
        if status == "credencial":
            return "Senha, documento ou dado de banco eu não guardo na memória, senhor. Para isso, use o cofre nas Configurações."
        if status == "bloqueado":
            return "O senhor pediu para eu não guardar esse assunto, então não anotei."
        if status == "vazio":
            return None
        prazo = " O prazo antigo já tinha passado, então ela ficou sem prazo." if item["prazo_saiu"] else ""
        return f"Guardado na memória, senhor: {fact}. Vou lembrar disso nas próximas conversas.{prazo}"
    from core import voice_route
    from modules import so_no_pc

    if voice_route.is_remote() and (_RECALL_RE.match(norm) or _FORGET_RE.match(norm)):  # V9.6.3 (mobile)
        return so_no_pc.FALA
    if _RECALL_RE.match(norm):
        items = facts(12)
        if not items:
            return "Ainda não tenho memórias suas, senhor. Diga, por exemplo: lembre que eu treino às 18h."
        return ("Eu lembro que: " + "; ".join(items) + ". Se algo estiver errado ou o senhor preferir que eu "
                "não guarde, diga esqueça e o assunto.")
    m = _FORGET_RE.match(norm)
    if m:
        from modules import perfil_vivo

        achados = perfil_vivo.achar(m.group(1))
        if len(achados) > perfil_vivo.LOTE:  # V9.6.3: apagar em lote mostra antes e espera o "sim"
            return perfil_vivo.perguntar_lote(m.group(1), achados)
        removed = forget(m.group(1))
        return (f"Pronto, esqueci {removed} memória{'s' if removed != 1 else ''} sobre isso, senhor."
                if removed else "Não achei nada sobre isso na memória, senhor.")
    return None
