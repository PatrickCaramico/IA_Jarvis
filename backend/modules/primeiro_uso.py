"""V9.6.2: primeiro uso guiado (a tela de boas-vindas da central, que substitui os .bat e a edição do .env).

Cinco passos, cada um pode ser pulado e refeito em Configurações:
  1. nome      — como o JARVIS chama o usuário e a voz dele;
  2. rosto     — a foto do rosto (a mesma rota de sempre, /api/profile);
  3. ia        — escolher a IA, colar a chave, testar na hora (a chave vai para o cofre, config/cofre.py);
  4. ligar     — Spotify e Google Agenda pelo botão "Conectar" (OAuth), Modo Torcedor e ligar com o Windows;
  5. celular   — parear o celular pelo QR (precisa do PIN).

O estado fica em data/primeiro_uso.json. Quem já usa o JARVIS (rosto cadastrado e uma IA com chave) não vê a tela:
``status()["mostrar"]`` só é verdadeiro numa instalação nova.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path

import requests

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.primeiro_uso")

_PATH: Path = settings.DATA_DIR / "primeiro_uso.json"
INSTALL_MARKER: Path = settings.BASE_DIR / "instalacao.json"

PASSOS = (
    ("nome", "Nome e voz"),
    ("rosto", "Seu rosto"),
    ("ia", "Inteligência artificial"),
    ("ligar", "O que ligar"),
    ("celular", "Celular"),
)
ESTADOS = ("feito", "pulado", "pendente")
# V9.6.2 (pedido do usuário): o que abre ao entrar no Windows, depois que o JARVIS liga (scripts/ligar_jarvis.py)
# V9.6.2: "bloqueio" (o app já na tela de bloqueio, com a ilha) virou o padrão, a pedido do usuário
ABRIR_OPCOES = {"bloqueio": "O app na tela de bloqueio (recomendado)", "app": "O app só com a ilha",
                "central": "A central, numa janela sem barra", "nada": "Nada (o JARVIS liga em segundo plano)"}
ABRIR_PADRAO = "bloqueio"
APP_PYW = settings.BASE_DIR / "desktop" / ".venv" / "Scripts" / "pythonw.exe"
TESTE_TIMEOUT_S = 10

# Onde conseguir a chave (o link "onde consigo uma chave?") e o endereço usado no teste (lista de modelos: não gasta
# cota nem tokens). A chave vai num cabeçalho, nunca no endereço (não aparece em log de proxy nem no histórico).
IAS = {
    "groq": {"nome": "Groq", "gratis": True, "papel": "Grátis e muito rápida (recomendada).",
             "link": "https://console.groq.com/keys", "teste": "https://api.groq.com/openai/v1/models"},
    "gemini": {"nome": "Gemini (Google)", "gratis": True, "papel": "Grátis; pesquisa no Google e entende imagens.",
               "link": "https://aistudio.google.com/apikey",
               "teste": "https://generativelanguage.googleapis.com/v1beta/models"},
    "openai": {"nome": "OpenAI (ChatGPT)", "gratis": False, "papel": "Paga, por uso.",
               "link": "https://platform.openai.com/api-keys", "teste": "https://api.openai.com/v1/models"},
    "anthropic": {"nome": "Anthropic (Claude)", "gratis": False, "papel": "Paga, por uso.",
                  "link": "https://console.anthropic.com/settings/keys", "teste": "https://api.anthropic.com/v1/models"},
}
# Os apps OAuth (botão "Conectar"): quando a instalação não traz o Client ID, o usuário cola o do app dele
OAUTH = {
    "spotify": {"nome": "Spotify", "id": "SPOTIFY_CLIENT_ID", "segredo": "SPOTIFY_CLIENT_SECRET",
                "link": "https://developer.spotify.com/dashboard",
                "callback": "http://127.0.0.1:8000/api/integrations/spotify/callback"},
    "google": {"nome": "Google Agenda", "id": "GOOGLE_CLIENT_ID", "segredo": "GOOGLE_CLIENT_SECRET",
               "link": "https://console.cloud.google.com/apis/credentials",
               "callback": "http://127.0.0.1:8000/api/integrations/google-calendar/callback"},
}


# --------------------------------------------------------------------------- estado
def _load() -> dict:
    data = safe_io.read_json(_PATH) if _PATH.is_file() else None
    if not isinstance(data, dict):
        data = {}
    passos = data.get("passos") if isinstance(data.get("passos"), dict) else {}
    return {"versao": 1, "passos": {k: v for k, v in passos.items() if v in ESTADOS},
            "concluido": bool(data.get("concluido")), "concluido_em": data.get("concluido_em")}


def _save(data: dict) -> None:
    _PATH.parent.mkdir(parents=True, exist_ok=True)
    safe_io.write_json(_PATH, data)


def marcar(passo: str, estado: str) -> dict:
    """Marca um passo como feito, pulado ou pendente (refazer)."""
    if passo not in dict(PASSOS) or estado not in ESTADOS:
        raise ValueError("Passo ou estado desconhecido.")
    data = _load()
    data["passos"][passo] = estado
    _save(data)
    return status()


def concluir() -> dict:
    data = _load()
    for pid, _ in PASSOS:
        data["passos"].setdefault(pid, "pulado")
    data.update(concluido=True, concluido_em=time.strftime("%Y-%m-%d %H:%M"))
    _save(data)
    log.info("Primeiro uso concluído (%s).", ", ".join(f"{k}={v}" for k, v in data["passos"].items()))
    return status()


def refazer(passo: str | None = None) -> dict:
    """Refazer em Configurações: um passo (volta a pendente) ou a tela inteira."""
    data = _load()
    if passo:
        if passo not in dict(PASSOS):
            raise ValueError("Passo desconhecido.")
        data["passos"][passo] = "pendente"
    else:
        data["passos"] = {}
    data["concluido"] = False
    _save(data)
    return status()


# --------------------------------------------------------------------------- o que já está pronto de verdade
def _ia_status() -> dict:
    from services import llm_orchestrator

    keys = llm_orchestrator.provider_keys()
    itens = [{"id": pid, "nome": i["nome"], "gratis": i["gratis"], "papel": i["papel"], "link": i["link"],
              "conectada": bool(keys.get(pid))} for pid, i in IAS.items()]
    return {"provedores": itens, "alguma": any(x["conectada"] for x in itens)}


def _oauth_status() -> dict:
    from modules import google_calendar, spotify

    mods = {"spotify": spotify, "google": google_calendar}
    out = {}
    for sid, info in OAUTH.items():
        mod = mods[sid]
        out[sid] = {"nome": info["nome"], "configurado": bool(mod.configured()), "conectado": bool(mod.connected()),
                    "link": info["link"], "callback": info["callback"]}
    return out


def _celular_status() -> dict:
    from modules import device_keys, lock_pin

    try:
        aparelhos = len(device_keys.list_keys())
    except Exception:  # noqa: BLE001 - só informativo
        log.exception("Não consegui contar os aparelhos pareados")
        aparelhos = 0
    return {"pin": lock_pin.has_pin(), "rede": bool(settings.NETWORK_MODE), "aparelhos": aparelhos}


def _torcedor_status() -> dict:
    from modules import fan_mode, prefs

    p = prefs.get_all()
    times = [{"id": k, "nome": v.get("name", k)} for k, v in fan_mode.FAN_TEAMS.items()]
    return {"ligado": bool(p.get("fan_mode_enabled")), "time": p.get("fan_team") or "", "times": times}


def abrir_ao_entrar() -> dict:
    """V9.6.2: a opção "Ao entrar no Windows, abrir" e se o app com a ilha está instalado neste PC."""
    from modules import prefs

    p = prefs.get_all()
    valor = str(p.get("abrir_ao_entrar") or ABRIR_PADRAO)
    return {"valor": valor if valor in ABRIR_OPCOES else ABRIR_PADRAO, "opcoes": ABRIR_OPCOES,
            "app_instalado": APP_PYW.is_file(),
            "avisar": p.get("avisar_ligar_desligar", True) is not False}  # V9.6.2: voz ao ligar e ao desligar


def salvar_abrir_ao_entrar(valor: str) -> dict:
    from modules import prefs

    if valor not in ABRIR_OPCOES:
        raise ValueError("Opção desconhecida.")
    prefs.update({"abrir_ao_entrar": valor})
    log.info("Ao entrar no Windows, abrir: %s", valor)
    return abrir_ao_entrar()


def _pronto(ia: dict) -> dict:
    from modules import face

    return {"nome": bool(face.get_name()), "rosto": face.has_profile(), "ia": ia["alguma"]}


def ja_configurado(ia: dict | None = None) -> bool:
    """Quem já usa o JARVIS (rosto e uma IA) não precisa da tela de boas-vindas."""
    from modules import face

    ia = ia or _ia_status()
    return face.has_profile() and ia["alguma"]


def segredos_no_env() -> list[str]:
    """Os segredos que ainda estão em texto puro no .env (a central oferece guardar no cofre)."""
    import re

    from config import cofre

    path = settings.ENV_FILE
    if not path.is_file():
        return []
    achados = []
    for linha in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^\s*([A-Z0-9_]+)\s*=\s*(.*)$", linha)
        if m and m.group(1) in cofre.NOMES:
            if cofre.valor_env(m.group(2)):
                achados.append(m.group(1))
    return achados


def status() -> dict:
    from config import cofre
    from modules import face

    data = _load()
    ia = _ia_status()
    pronto = _pronto(ia)
    passos = [{"id": pid, "titulo": titulo, "estado": data["passos"].get(pid, "pendente"),
               "pronto": pronto.get(pid, False)} for pid, titulo in PASSOS]
    return {
        "mostrar": not data["concluido"] and not ja_configurado(ia),
        "concluido": data["concluido"],
        "instalado": INSTALL_MARKER.is_file(),
        "passos": passos,
        "nome": face.get_name(),
        "tem_rosto": face.has_profile(),
        "ia": ia,
        "integracoes": _oauth_status(),
        "torcedor": _torcedor_status(),
        "celular": _celular_status(),
        "abrir_ao_entrar": abrir_ao_entrar(),
        "cofre": {"guardadas": cofre.guardadas(), "no_env": segredos_no_env()},
    }


# --------------------------------------------------------------------------- passos que gravam
def salvar_nome(nome: str) -> str:
    from modules import face

    nome = " ".join(str(nome or "").split())[:40]
    if not nome:
        raise ValueError("Diga como prefere ser chamado.")
    face.set_name(nome)
    return nome


def testar_chave(provedor: str, chave: str, get=None) -> dict:
    """Testa a chave na hora, pedindo a lista de modelos da IA (não gasta cota). Nunca põe a chave no log.

    Devolve {"ok": bool, "testada": bool, "motivo": str}: ok=False e testada=True = a IA recusou a chave;
    testada=False = não deu para falar com a IA agora (sem internet): a chave é guardada mesmo assim."""
    info = IAS.get(provedor)
    if not info:
        raise KeyError(provedor)
    get = get or requests.get
    headers = {"Authorization": f"Bearer {chave}"}
    if provedor == "gemini":
        headers = {"x-goog-api-key": chave}
    elif provedor == "anthropic":
        headers = {"x-api-key": chave, "anthropic-version": "2023-06-01"}
    try:
        resp = get(info["teste"], headers=headers, timeout=TESTE_TIMEOUT_S)
    except requests.RequestException as exc:
        log.warning("Teste da chave da %s: sem resposta (%s)", info["nome"], type(exc).__name__)
        return {"ok": False, "testada": False,
                "motivo": f"Não consegui falar com a {info['nome']} agora. Guardei a chave; teste de novo depois."}
    code = getattr(resp, "status_code", 0)
    if code == 200:
        return {"ok": True, "testada": True, "motivo": f"Chave da {info['nome']} funcionando."}
    if code == 429:
        return {"ok": True, "testada": True,
                "motivo": f"A chave da {info['nome']} vale, mas chegou no limite por agora."}
    if code in (400, 401, 403):
        return {"ok": False, "testada": True,
                "motivo": f"A {info['nome']} recusou essa chave. Confira se copiou a chave inteira."}
    log.warning("Teste da chave da %s: resposta %s", info["nome"], code)
    return {"ok": False, "testada": False,
            "motivo": f"A {info['nome']} não respondeu direito agora. Guardei a chave; teste de novo depois."}


def salvar_ia(provedor: str, chave: str, get=None) -> dict:
    """Confere o formato, testa e guarda no cofre. Chave recusada não é guardada (ValueError)."""
    from modules import brain_keys, prefs

    if provedor not in IAS:
        raise KeyError(provedor)
    chave = brain_keys.clean(provedor, chave)
    teste = testar_chave(provedor, chave, get=get)
    if teste["testada"] and not teste["ok"]:
        raise ValueError(teste["motivo"])
    brain_keys.save_key(provedor, chave)
    # Grátis = o Automático (Groq + Gemini com reserva); paga = a IA escolhida
    prefs.update({"llm_provider": "auto" if IAS[provedor]["gratis"] else provedor})
    log.info("Primeiro uso: IA %s conectada (testada=%s).", provedor, teste["testada"])
    return {"teste": teste, "ia": _ia_status()}


def salvar_app_oauth(servico: str, client_id: str, client_secret: str) -> dict:
    """Para quem não recebeu o app pronto: cola o Client ID/Secret do app dele (vai para o cofre)."""
    import re

    from config import cofre

    info = OAUTH.get(servico)
    if not info:
        raise KeyError(servico)
    client_id, client_secret = (client_id or "").strip(), (client_secret or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{8,200}", client_id) or not re.fullmatch(r"[A-Za-z0-9._-]{8,200}", client_secret):
        raise ValueError("Confira o Client ID e o Client Secret (copie os dois inteiros).")
    cofre.guardar(info["id"], client_id)
    cofre.guardar(info["segredo"], client_secret)
    setattr(settings, info["id"], client_id)
    setattr(settings, info["segredo"], client_secret)
    log.info("Primeiro uso: app do %s configurado.", info["nome"])
    return _oauth_status()


def proteger_env() -> list[str]:
    """Move os segredos do .env para o cofre (botão "Guardar no cofre")."""
    from config import cofre

    return cofre.migrar_env(settings.ENV_FILE)
