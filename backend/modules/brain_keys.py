"""V8.2: Cérebro (IA) › Conectar as IAs grátis. A chave colada no app fica SÓ neste PC.

Nunca devolve a chave (só "conectada"), nunca escreve a chave no log e não vai para a nuvem.

V9.6.2: a chave vai para o cofre (config/cofre.py: cifrada com a DPAPI do Windows), não mais em texto puro no .env;
a linha antiga dela no .env é apagada. Também aceita as IAs pagas (OpenAI e Anthropic), usadas pelo primeiro uso.
"""
from __future__ import annotations

import re
import threading

from config import settings
from core import safe_io
from modules import rota_ia

PROVIDERS = {
    "groq": {"env": "GROQ_API_KEY", "attr": "GROQ_API_KEY", "nome": "Groq", "papel": "A principal: muito rápida.",
             "link": "https://console.groq.com/keys", "formato": re.compile(r"^gsk_[A-Za-z0-9]{20,120}$")},
    "gemini": {"env": "GEMINI_API_KEY", "attr": "GEMINI_API_KEY", "nome": "Gemini", "papel": "A reserva: entra quando a Groq chega no limite do dia (e pesquisa no Google).",
               "link": "https://aistudio.google.com/apikey", "formato": re.compile(r"^AIza[A-Za-z0-9_-]{30,60}$")},
}
# V9.6.2: as pagas (não aparecem na lista do Cérebro, que é das grátis, mas o primeiro uso aceita colar a chave)
PAGAS = {
    "openai": {"env": "OPENAI_API_KEY", "attr": "OPENAI_API_KEY", "nome": "OpenAI",
               "link": "https://platform.openai.com/api-keys", "formato": re.compile(r"^sk-[A-Za-z0-9_-]{20,200}$")},
    "anthropic": {"env": "ANTHROPIC_API_KEY", "attr": "ANTHROPIC_API_KEY", "nome": "Anthropic (Claude)",
                  "link": "https://console.anthropic.com/settings/keys",
                  "formato": re.compile(r"^sk-ant-[A-Za-z0-9_-]{20,200}$")},
}
EXEMPLO = {"groq": "gsk_…", "gemini": "AIza…", "openai": "sk-…", "anthropic": "sk-ant-…"}
_lock = threading.Lock()


def info(provider: str) -> dict:
    """V9.6.2: os dados de uma IA (grátis ou paga). KeyError se não existir."""
    found = PROVIDERS.get(provider) or PAGAS.get(provider)
    if not found:
        raise KeyError(provider)
    return found


def clean(provider: str, key: str) -> str:
    """V9.6.2: tira espaços/aspas e confere o formato (ValueError com uma frase calma, sem a chave)."""
    data = info(provider)
    key = (key or "").strip().strip('"').strip("'")
    if not data["formato"].match(key):
        raise ValueError(f"Essa não parece uma chave da {data['nome']} (ela começa com {EXEMPLO[provider]}).")
    return key


def _write_env(name: str, value: str) -> None:
    path = settings.ENV_FILE
    if not path.exists() and not value:
        return  # V9.6.2: nada para apagar (a instalação nova nem tem .env)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out, done = [], False
    for line in lines:
        if re.match(rf"^\s*{name}\s*=", line):
            if value and not done:
                out.append(f"{name}={value}")
                done = True
            continue
        out.append(line)
    if value and not done:
        out.append(f"{name}={value}")
    if out != lines:
        safe_io.write_text(path, "\n".join(out) + "\n")  # V9.6.2: gravação segura e só quando muda


def _drop_client(provider: str) -> None:
    try:
        from services import llm_orchestrator

        with llm_orchestrator._clients_lock:
            for k in [k for k in llm_orchestrator._clients if k[0] == provider]:
                llm_orchestrator._clients.pop(k, None)
        llm_orchestrator._provider_rest.pop(provider, None)
    except Exception:  # noqa: BLE001
        pass


def save_key(provider: str, key: str) -> dict:
    """Valida o formato, guarda no cofre e já passa a usar (sem reiniciar)."""
    from config import cofre

    data = info(provider)
    key = clean(provider, key)
    with _lock:
        cofre.guardar(data["env"], key)
        _write_env(data["env"], "")  # V9.6.2: a cópia antiga em texto puro sai do .env
        setattr(settings, data["attr"], key)
    _drop_client(provider)
    if provider == "anthropic":  # V9.6.3: chave nova: a recusa era da antiga
        rota_ia._claude["recusada"] = False  # noqa: SLF001
    return status()


def remove_key(provider: str) -> dict:
    from config import cofre

    data = info(provider)
    with _lock:
        cofre.apagar(data["env"])
        _write_env(data["env"], "")
        setattr(settings, data["attr"], "")
    _drop_client(provider)
    return status()


def status() -> dict:
    from modules import prefs
    from services import llm_orchestrator

    chosen = str(prefs._load().get("llm_provider") or "auto")
    keys = llm_orchestrator.provider_keys()
    itens = []
    for pid, info in PROVIDERS.items():
        rest = llm_orchestrator.provider_rest(pid)
        itens.append({"id": pid, "nome": info["nome"], "papel": info["papel"], "link": info["link"],
                      "conectada": keys[pid], "descansando": rest})
    # V9.6.3: o Claude (pago) aparece à parte: é dele o modo caprichado e o pedido com dado pessoal
    pagas = [{"id": "anthropic", "nome": "Claude", "link": PAGAS["anthropic"]["link"], "paga": True, "conectada": keys["anthropic"],
              "recusada": keys["anthropic"] and rota_ia.claude_recusado(), "descansando": 0,
              "papel": "Pago por uso: responde no modo caprichado e nos pedidos com dado pessoal."}]
    auto_ok = chosen == "auto" and (keys["groq"] or keys["gemini"])
    return {"modo": chosen, "automatico": auto_ok, "ativa": llm_orchestrator.last_provider(), "provedores": itens, "pagas": pagas,
            "outras": {k: v for k, v in keys.items() if k not in PROVIDERS}}
