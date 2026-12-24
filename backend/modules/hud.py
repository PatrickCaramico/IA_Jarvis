"""HUD do segundo monitor (V9.6.3): o que aparece na tela ambiente, em cada contexto.

Só lê o que já existe: o contexto vem da central de atenção (modules/atencao.py), e os dados, da agenda, do clima, do
Spotify, do foco, do estúdio, dos timers e do placar. Nada aqui muda a fila de avisos, a voz ou o histórico: desligado
ou fechado, o HUD só deixa de mostrar.

Privacidade: aviso segurado aparece como contagem e categoria, nunca com o texto (pode ser de terceiros ou pessoal).
Com a central bloqueada, só relógio e clima; em visita, nada com título, tarefa ou nome (nem o da música).
No modo família, só o que é da casa: nem o "Compromisso" sem título nem a contagem de avisos aparecem.
À noite, só o relógio; o foco ou a gravação que o senhor começou ficam, sem placar e sem aviso.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.hud")
_PATH = settings.DATA_DIR / "hud.json"
_PADRAO = {"ligado": True, "so_relogio": False, "placar": False, "mostrar": 0.0}
# Categorias que contam uma coisa pessoal só pelo nome: na tela, viram "aviso pessoal"
PESSOAIS = {"remedio", "conta", "financas", "assinatura", "habito", "sono"}
CHECKLIST = ["Microfone", "Luz", "Cena"]
MAX_MARCAS = 3


# ------------------------------------------------------------------ o que o senhor escolheu
def estado() -> dict[str, Any]:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError):
        log.exception("HUD: não consegui ler %s", _PATH.name)
        data = {}
    return {**_PADRAO, **(data if isinstance(data, dict) else {})}


def mudar(**valores: Any) -> dict[str, Any]:
    novo = {**estado(), **valores}
    safe_io.write_json(_PATH, novo)
    return novo


# ------------------------------------------------------------------ dados de fora, em segundo plano
_cache: dict[str, dict[str, Any]] = {}  # {fonte: {"ts": última leitura boa, "tentou": ..., "valor": ...}}
FONTES_S = {"compromisso": 300, "clima": 900, "musica": 15, "placar": 30}


def _compromisso() -> Optional[dict]:
    from modules import calendar_hub

    agora = datetime.now()
    for ev in calendar_hub.upcoming_events(days=2, limit=10):
        inicio = calendar_hub.event_start(ev)
        if inicio and "T" in str(ev.get("start") or "") and inicio >= agora - timedelta(minutes=5):
            return {"titulo": str(ev.get("title") or ""), "em": inicio.timestamp()}
    return None


def _clima() -> Optional[dict]:
    from modules import tools

    r = tools._fetch_weather(settings.WEATHER_CITY)  # noqa: SLF001
    if not r:
        return None
    agora, dia = r["data"]["current"], r["data"]["daily"]
    return {"temp": round(agora["temperature_2m"]), "texto": tools._WMO.get(agora.get("weather_code"), "tempo variável"),  # noqa: SLF001
            "max": round(dia["temperature_2m_max"][0]), "min": round(dia["temperature_2m_min"][0])}


def _musica() -> Optional[dict]:
    from modules import spotify

    if not spotify.connected():
        return None
    t = spotify.now_playing()
    return {"titulo": t["title"], "artista": t["artist"]} if t.get("state") == "playing" else None


def _placar() -> Optional[dict]:
    from modules import prefs, sports_provider

    time_id = prefs.get_all().get("fan_team") or "palmeiras"
    sports_provider.refresh(time_id)  # só usa a rede se o cache venceu
    m = sports_provider.get_current_or_next_match(time_id)
    if m["status"] not in {"live", "scheduled", "finished"}:
        return None
    nosso = str((sports_provider._team(time_id) or {}).get("name") or "Palmeiras")  # noqa: SLF001
    em_casa = m["home_away"] == "home"
    return {"status": m["status"], "casa": nosso if em_casa else m["opponent"], "fora": m["opponent"] if em_casa else nosso,
            # placar estimado (fonte fora do ar) não é placar: fica sem números
            "gols": None if m["estimated"] or m["status"] == "scheduled" else [m["score"]["home"], m["score"]["away"]],
            "minuto": "" if m["estimated"] else str(m["minute"] or ""), "em": datetime.fromisoformat(m["date"]).timestamp(),
            "hora_certa": bool(m["time_known"])}


_LEITORES: dict[str, Callable[[], Optional[dict]]] = {
    "compromisso": lambda: _compromisso(), "clima": lambda: _clima(), "musica": lambda: _musica(), "placar": lambda: _placar()}


async def _atualizar(nome: str) -> None:
    c = _cache.get(nome)
    if c is None:  # V9.6.3: o perfil trocou antes de a leitura começar
        return
    try:
        c["valor"] = await asyncio.wait_for(asyncio.to_thread(_LEITORES[nome]), timeout=25)
        c["ts"] = time.time()
    except Exception as exc:  # noqa: BLE001 - sem a fonte, o bloco some; não mostro dado velho como atual
        log.warning("HUD: %s não atualizou (%s)", nome, type(exc).__name__)
        if time.time() - c["ts"] > FONTES_S[nome] * 3:
            c["valor"] = None


def pedir_dados(nomes: set[str]) -> None:
    """Dispara a leitura do que venceu e não espera: a tela mostra o último valor e se acerta na próxima volta."""
    from core import runtime

    agora = time.time()
    for nome in nomes:
        c = _cache.setdefault(nome, {"ts": 0.0, "tentou": 0.0, "valor": None})
        if agora - c["tentou"] >= FONTES_S[nome]:
            c["tentou"] = agora
            runtime.track(_atualizar(nome))


def _dado(nome: str) -> Optional[dict]:
    return (_cache.get(nome) or {}).get("valor")


def lido_em(nome: str) -> float:
    """V9.6.3: quando a fonte respondeu, se já devia ter respondido de novo; 0 = está em dia (ou nunca respondeu)."""
    c = _cache.get(nome) or {}
    ts = float(c.get("ts") or 0)
    return ts if ts and time.time() - ts > FONTES_S[nome] * 1.5 else 0.0


# ------------------------------------------------------------------ contexto
def contexto() -> tuple[str, bool]:
    """(contexto do HUD, é noite?). Silêncio pedido não muda a tela; fora de casa, só o relógio."""
    from modules import atencao, focus

    ctx, noite = atencao.contexto(), atencao._noite()  # noqa: SLF001
    if ctx in {"partida", "gamer"}:
        ctx = "jogo"  # V9.6.3: a mesma tela do programa em tela cheia
    if ctx == "silencio":
        ctx = "foco" if focus.holding() else "noite" if noite else "livre"
    return ctx, noite


# ------------------------------------------------------------------ blocos
def _limpo(texto: str, limite: int = 60) -> str:
    """Texto do senhor pronto para a tela; se parecer senha ou documento, não aparece."""
    from modules import anotacoes, desk

    texto = " ".join(str(texto or "").split())
    if not texto or desk.looks_secret(texto) or anotacoes.tem_acesso({"texto": texto}):
        return ""
    return texto if len(texto) <= limite else texto[:limite - 1].rstrip() + "…"


def _avisos(titulo: bool) -> Optional[dict]:
    """Quantos esperam e a categoria do mais importante. Só lê a fila."""
    from modules import atencao

    itens = [r for r in atencao.retidos() if not atencao.venceu(r)]
    if not itens:
        return None
    ordem = {"critica": 0, "alta": 1, "normal": 2, "baixa": 3}
    top = min(itens, key=lambda r: (ordem[atencao.info(r["cat"]).urgencia], -r["ts"]))
    nome = "aviso pessoal" if top["cat"] in PESSOAIS else atencao.info(top["cat"]).rotulo
    return {"tipo": "avisos", "n": len(itens), "titulo": nome if titulo else ""}


def _e_meu(perfil: str) -> bool:
    """O foco e os timers ficam na memória do programa, um só para todos: o texto deles só aparece para quem criou."""
    from modules import profiles

    return (perfil or profiles.OWNER_ID) == profiles.active_id()


def _foco(aberto: bool) -> Optional[dict]:
    from modules import focus

    s = focus.session.status()
    if not s["active"]:
        return None
    return {"tipo": "foco", "tarefa": _limpo(s["tarefa"]) if aberto and _e_meu(s["perfil"]) else "", "resta": s["remaining_seconds"],
            "pausa": s["phase"] == "break"}


def _timer(aberto: bool) -> Optional[dict]:
    from modules import tools

    ativos = [t for t in tools.get_active_timers_list() if not t.get("paused")]
    if not ativos:
        return None
    t = min(ativos, key=lambda t: t["seconds_left"])
    return {"tipo": "timer", "rotulo": _limpo(t.get("label") or "", 30) if aberto and _e_meu(t.get("perfil") or "") else "", "resta": t["seconds_left"]}


def _estudio(aberto: bool) -> dict:
    from skills import estudio

    e = estudio.sessao()
    return {"tipo": "estudio", "etapa": "GRAVANDO" if e["gravando"] else "PREPARAR", "segundos": e["segundos"],
            "checklist": [] if e["gravando"] else CHECKLIST, "clipes": len(e["marcas"]),
            "marcas": [{"em": m["seg"], "nota": _limpo(m.get("nota") or "", 40) if aberto else ""} for m in e["marcas"][-MAX_MARCAS:]]}


def _bloco(nome: str) -> Optional[dict]:
    valor = _dado(nome)
    return {"tipo": nome, **valor} if valor else None


def _bloco_placar(fixado: bool) -> Optional[dict]:
    """Fixado: o jogo ao vivo, o de hoje ou o próximo. Sem fixar, só ao vivo."""
    p = _bloco("placar")
    return p if p and (fixado or p["status"] == "live") else None


def _compromisso_bloco(aberto: bool) -> Optional[dict]:
    c = _bloco("compromisso")
    if not c or c["em"] < time.time() - 300:
        return None
    titulo = _limpo(c["titulo"]) if aberto else ""
    return {**c, "titulo": titulo or "Compromisso"}


def montar() -> dict[str, Any]:
    """O que a tela desenha agora. O relógio é sempre dela."""
    from modules import access, modo_gamer

    e = estado()
    if not e["ligado"]:
        return {"ligado": False, "mostrar": e["mostrar"], "contexto": "", "brilho": "minimo", "blocos": []}
    ctx, noite = contexto()
    acesso = access.effective_state()
    aberto = acesso == access.UNLOCKED
    fontes, blocos = set(), []
    if ctx in {"noite", "fora"} or e["so_relogio"] or (noite and ctx not in {"foco", "estudio"}):
        pass  # só o relógio (V9.6.3: jogando de madrugada também; antes o placar continuava aceso)
    elif acesso == access.LOCKED:
        fontes, blocos = {"clima"}, [_bloco("clima")]
    elif access.familia() == "ligada":  # V9.6.3: nada de um perfil (compromisso, foco, estúdio, aviso), nem o genérico
        from modules import familia

        fontes = {"clima"} | ({"placar"} if e["placar"] else set())
        blocos = [_timer(False), _bloco_placar(True) if e["placar"] else None, _bloco("clima"), familia.para_hud()]
    else:
        if (e["placar"] or ctx == "jogo") and not noite:
            fontes.add("placar")
        placar = _bloco_placar(e["placar"]) if "placar" in fontes else None
        avisos = None if noite or not aberto or modo_gamer.ligado() else _avisos(titulo=ctx == "livre")
        if ctx == "foco":
            blocos = [_foco(aberto), placar, avisos]
        elif ctx == "estudio":
            blocos = [_estudio(aberto), placar, avisos]
        elif ctx == "jogo":
            blocos = [placar or _timer(aberto), avisos]
        else:
            fontes |= {"compromisso", "clima"} | ({"musica"} if aberto else set())
            blocos = [_foco(aberto) or _timer(aberto), _compromisso_bloco(aberto), placar, _bloco("clima"),
                      _bloco("musica") if aberto else None, avisos]
    return {"ligado": True, "mostrar": e["mostrar"], "contexto": ctx, "so_relogio": bool(e["so_relogio"]),
            "brilho": "minimo" if noite else "baixo" if ctx in {"estudio", "jogo"} else "normal",
            "fontes": sorted(fontes), "blocos": [b for b in blocos if b]}


async def para_tela() -> dict[str, Any]:
    dados = await asyncio.to_thread(montar)
    pedir_dados(set(dados.pop("fontes", [])))
    from modules import microfone

    from core import voice_route

    s = microfone.situacao()
    dados["microfone"] = microfone.para_fora(s) if voice_route.is_remote() else s  # V9.6.3: o indicador fica sempre à vista, em qualquer contexto
    return dados


# ------------------------------------------------------------------ em palavras ("o que tem no HUD?")
def _tempo(seg: float) -> str:
    seg = max(0, int(seg))
    h, m, s = seg // 3600, seg % 3600 // 60, seg % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _minutos(seg: float) -> str:
    n = max(1, round(seg / 60))
    return "1 minuto" if n == 1 else f"{n} minutos"


def em_palavras(dados: dict[str, Any]) -> list[str]:
    out = []
    for b in dados["blocos"]:
        t = b["tipo"]
        if t == "foco":
            out.append(f"{'a pausa' if b['pausa'] else 'o foco' + (' em ' + b['tarefa'] if b['tarefa'] else '')}, com {_minutos(b['resta'])} pela frente")
        elif t == "timer":
            out.append(f"o timer{' ' + b['rotulo'] if b['rotulo'] else ''}, com {_minutos(b['resta'])}")
        elif t == "compromisso":
            out.append(f"{b['titulo']} às {datetime.fromtimestamp(b['em']):%H:%M}")
        elif t == "clima":
            out.append(f"{b['temp']} graus, {b['texto']}")
        elif t == "musica":
            out.append(f"{b['titulo']}, de {b['artista']}")
        elif t == "placar":
            out.append(f"{b['casa']} {b['gols'][0]} a {b['gols'][1]} {b['fora']}" if b["gols"] else f"o jogo {b['casa']} e {b['fora']}")
        elif t == "estudio":
            out.append("a gravação" if b["etapa"] == "GRAVANDO" else "o preparo da gravação")
        elif t == "casa":
            out += [f"{b['n']} na lista da casa"] if b["n"] else []
            out += [b["plano"].replace(" · ", ", ")] if b["plano"] else []
        elif t == "avisos":
            out.append("1 aviso guardado" if b["n"] == 1 else f"{b['n']} avisos guardados")
    return out


def reset_for_tests() -> None:
    _cache.clear()
