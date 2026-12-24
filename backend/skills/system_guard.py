"""Skill System Guard (V8.11): o que está pesando no PC, fechar programas e o vigia que avisa sozinho.

Frases (caminho rápido, sem IA) — a IA também pode chamar cada uma como função:
- "o que está pesando no PC?", "quais programas estão usando mais memória?"
- "como está o uso do processador?", "quanto de memória está usando?" (vale com a central bloqueada)
- "fecha o Discord", "encerra o Spotify", "mata o processo do Chrome" -> pergunta antes (ação crítica) e
  nunca fecha programas do Windows, o antivírus nem o próprio JARVIS (lista do modules/pc_scan.py)
- "desliga o vigia do sistema" / "liga o vigia do sistema"

- V9.6.3: "quanto você está pesando?" e "quais foram os picos do processador?"

Vigia (V9.6.3, um só: antes havia outro em modules/triggers.py): a cada 15 s mede o PC e o JARVIS (modules/consumo.py).
Pico curto só entra no histórico. Processador alto pelo tempo escolhido em Configurações (5 min por padrão), ou picos sempre
do mesmo culpado, gera UM aviso com a causa medida. Memória quase cheia avisa uma vez e só rearma depois de baixar.
No jogo e na gravação, só a memória a ponto de travar o PC avisa; o resto vai para o resumo.
A varredura completa continua em "meu PC está lento" (modules/pc_scan.py).
"""
from __future__ import annotations

import asyncio
import collections
import logging
import re
import time
from typing import Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, service, skill

log = logging.getLogger("jarvis.skills.system_guard")

_PATH = settings.DATA_DIR / "vigia_sistema.json"
SAMPLE_S = 15
RAM_LIMIT, RAM_WINDOW_S = 92.0, 60
RAM_TRAVA = 95.0  # V9.6.3: daqui para cima o Windows pode travar: vale avisar até no jogo
REARMA_FOLGA = 8.0  # a memória precisa baixar tanto assim para um novo aviso
# V9.2: aviso mais cedo e mais calmo (só tela e celular, com a sugestão da auto-análise)
RAM_SOFT_LIMIT, RAM_SOFT_WINDOW_S = 85.0, 180
NAMES_TTL_S = 10


def _norm(text: str) -> str:
    from skills.workspace.layouts import norm

    return norm(text)


def _gb_or_mb(mb: float) -> str:
    return f"{mb / 1024:.1f} GB".replace(".", ",") if mb >= 1024 else f"{round(mb)} MB"


# ------------------------------------------------------------------ programas
def processes() -> list[dict]:
    """Programas agrupados por nome (mesma leitura da varredura: memória e processador de cada um)."""
    import psutil

    from modules import pc_scan

    return pc_scan._processes(psutil)  # noqa: SLF001 - leva ~0,5 s (duas leituras de CPU)


_names_cache: dict = {"at": 0.0, "names": []}


def running_names() -> list[str]:
    """Nomes dos processos abertos (só nomes: rápido), com cache curto para o reconhecimento da frase."""
    if time.monotonic() - _names_cache["at"] < NAMES_TTL_S:
        return list(_names_cache["names"])
    try:
        import psutil

        names = sorted({(p.info.get("name") or "") for p in psutil.process_iter(["name"]) if p.info.get("name")})
    except Exception:  # noqa: BLE001
        names = []
    _names_cache.update(at=time.monotonic(), names=names)
    return names


def match_process(wanted: str, names: list[str]) -> list[str]:
    """Processos que combinam com o nome dito ("chrome" -> chrome.exe; "vs code" -> Code.exe)."""
    from modules.pc_scan import friendly

    w = _norm(wanted)
    if len(w) < 2:
        return []
    compact = w.replace(" ", "")
    exact, partial = [], []
    for name in names:
        stem = _norm(re.sub(r"\.exe$", "", name, flags=re.I))
        label = _norm(friendly(name))
        cands = {stem, label, stem.replace(" ", ""), label.replace(" ", "")}
        if w in cands or compact in cands:
            exact.append(name)
        elif len(w) >= 4 and any(compact in c.replace(" ", "") for c in (stem, label)):
            partial.append(name)
    return exact or partial


def _is_protected(name: str) -> bool:
    from modules.pc_scan import PROTECTED

    return name.lower() in PROTECTED


def _label(name: str) -> str:
    from modules.pc_scan import friendly

    return friendly(name)


# ------------------------------------------------------------------ o que está pesando
@skill(
    name="programas_pesados",
    title="ver o que está pesando",
    description="Diz quais programas estão usando mais memória e processador agora, com o uso geral do PC.",
    permission=Permission.READ,
    timeout=10,
    triggers=[r"^(?!.*\b(?:no|do)\s+jarvis\b)(?!.*\bem\s+voce\b).*\b(?:o que|quem|qual programa|quais programas|que programa|que programas)\b.{0,25}?\b(?:pesando|pesa mais|"
              r"consumindo|gastando|usando mais|comendo|puxando)\b",
              r"\b(?:quais|que)\s+programas?\s+(?:estao\s+|esta\s+)?(?:usando|gastando|consumindo)\s+mais\b"],
    examples=["o que está pesando no PC?", "quais programas estão usando mais memória?"],
)
def programas_pesados(ctx: SkillContext) -> SkillResult:
    import psutil

    procs = [p for p in processes() if not p["protected"]]
    cpu, ram = psutil.cpu_percent(interval=None), psutil.virtual_memory().percent
    if not procs:
        return SkillResult(speech=f"Nada pesado aberto agora, senhor. Processador em {cpu:.0f}% e memória em {ram:.0f}%.")
    top = sorted(procs, key=lambda p: p["mem_mb"] + p["cpu_percent"] * 40, reverse=True)[:5]
    first = top[0]
    parts = [f"{first['label']} ({_gb_or_mb(first['mem_mb'])} de memória"
             + (f", {first['cpu_percent']:.0f}% do processador)" if first["cpu_percent"] >= 5 else ")")]
    parts += [f"{p['label']} ({_gb_or_mb(p['mem_mb'])})" for p in top[1:3]]
    from skills.workspace.layouts import spoken_list

    speech = (f"O que mais pesa agora: {spoken_list(parts)}. Processador em {cpu:.0f}% e memória em {ram:.0f}%.")
    rows = [{"label": p["label"], "value": f"{_gb_or_mb(p['mem_mb'])} · CPU {p['cpu_percent']:.0f}%"} for p in top]
    return SkillResult(speech=speech, data={"cpu": cpu, "memoria": ram, "programas": top},
                       cards=[{"type": "skill", "data": {"tag": "O QUE ESTÁ PESANDO", "source": f"CPU {cpu:.0f}% · RAM {ram:.0f}%",
                                                         "rows": rows}}])


@skill(
    name="recursos_do_pc",
    title="ver o uso do PC",
    description="Diz o uso atual do processador, da memória, do disco e a bateria (sem dados pessoais).",
    permission=Permission.READ,
    public=True,
    timeout=6,
    triggers=[r"\b(?:uso|consumo)\s+d[ao]\s+(?:cpu|processador|memoria|ram)\b",
              r"\bquanto\s+(?:de\s+)?(?:memoria|ram|cpu|processador)\s+(?:esta|ta)\s+(?:usando|em uso|livre)\b",
              r"\bcomo\s+(?:esta|ta)\s+(?:o\s+|a\s+)?(?:processador|memoria|cpu|ram)\b"],
    examples=["como está o uso do processador?"],
)
def recursos_do_pc(ctx: SkillContext) -> SkillResult:
    import shutil

    import psutil

    cpu = psutil.cpu_percent(interval=0.3)
    vm = psutil.virtual_memory()
    parts = [f"processador em {cpu:.0f}%", f"memória em {vm.percent:.0f}% ({vm.available / 1024 ** 3:.1f} GB livres)".replace(".", ",", 1)]
    try:
        du = shutil.disk_usage(settings.BASE_DIR.anchor or "/")
        parts.append(f"disco com {du.free / 1024 ** 3:.0f} GB livres")
    except OSError:
        pass
    try:
        bat = psutil.sensors_battery()
        if bat is not None:
            parts.append(f"bateria em {bat.percent:.0f}%" + (" na tomada" if bat.power_plugged else ""))
    except Exception:  # noqa: BLE001
        pass
    from skills.workspace.layouts import spoken_list

    return SkillResult(speech=f"Agora: {spoken_list(parts)}, senhor.", data={"cpu": cpu, "memoria": vm.percent})


# ------------------------------------------------------------------ fechar programa (crítica)
_CLOSE_RE = re.compile(r"^(?:jarvis\s+)?(?:por favor\s+)?(?:fecha|feche|fechar|encerra|encerre|encerrar|mata|mate|matar|"
                       r"finaliza|finalize|finalizar)\s+(?:o\s+|a\s+)?(?:programa\s+|processo\s+|aplicativo\s+|app\s+)?"
                       r"(?:d[oa]\s+)?(?P<app>[a-z0-9 .]{2,40})$")
_NOT_APPS = {"aba", "abas", "guia", "guias", "janela", "janelas", "timer", "timers", "alarme", "alarmes", "modo", "tela",
             "painel", "cartao", "lembrete", "lembretes", "foco", "pomodoro", "isso", "tudo", "porta", "olho", "olhos",
             "a boca", "boca", "reuniao", "o jarvis", "jarvis", "central", "navegador"}


def _parse_close(norm_text: str, _original: str) -> Optional[dict]:
    m = _CLOSE_RE.search(norm_text)
    if not m:
        return None
    app = m.group("app").strip()
    if app in _NOT_APPS or app.split()[0] in _NOT_APPS:
        return None
    # só assume o pedido se o programa estiver aberto (senão a frase segue para as outras funções)
    if not match_process(app, running_names()):
        return None
    return {"programa": app}


def _close_question(args: dict) -> str:
    hits = match_process(args.get("programa", ""), running_names())
    if hits and all(_is_protected(h) for h in hits):  # já avisa: o "sim" não vai fechar mesmo
        return f"Por segurança, não fecho o {_label(hits[0])}, senhor: ele é do Windows ou do próprio JARVIS."
    label = _label(hits[0]) if hits else args.get("programa", "esse programa")
    return f"Fecho o {label}, senhor? O que não estiver salvo nele pode se perder. Diga sim para confirmar."


@skill(
    name="fechar_programa",
    title="fechar o programa",
    nivel="irreversivel",  # V9.6.3: o que não foi salvo se perde (avisa antes)
    description="Fecha um programa aberto no computador (todas as janelas dele). Pede confirmação antes.",
    permission=Permission.CRITICAL,
    timeout=15,
    parse=_parse_close,
    params={"type": "object", "required": ["programa"], "properties": {
        "programa": {"type": "string", "description": "Nome do programa (ex.: chrome, discord, spotify)."}}},
    confirm_text=_close_question,
    examples=["fecha o Discord", "encerra o Spotify"],
)
def fechar_programa(ctx: SkillContext, programa: str) -> SkillResult:
    from modules import pc_scan

    _names_cache["at"] = 0.0  # lê de novo: o programa pode ter fechado enquanto esperava o "sim"
    hits = match_process(programa, running_names())
    if not hits:
        return SkillResult(ok=False, speech=f"Não encontrei o {programa} aberto, senhor.")
    blocked = [h for h in hits if _is_protected(h)]
    allowed = [h for h in hits if not _is_protected(h)]
    if not allowed:
        return SkillResult(ok=False, speech=f"Por segurança, não fecho o {_label(blocked[0])}: ele é do Windows ou do próprio JARVIS.")
    result = pc_scan.close_programs(allowed)
    closed = result.get("closed") or []
    if not closed:
        return SkillResult(ok=False, speech=f"Não consegui fechar o {_label(allowed[0])}, senhor. Talvez precise de permissão de administrador.")
    names = ", ".join(c["label"] for c in closed)
    total = sum(int(c.get("count") or 1) for c in closed)
    tail = f" ({total} processos)" if total > 1 else ""
    return SkillResult(speech=f"Fechei o {names}{tail}, senhor.")


# ------------------------------------------------------------------ vigia
def _load() -> dict:
    try:
        data = safe_io.read_json(_PATH) if _PATH.exists() else {}
    except (OSError, ValueError):
        data = {}
    return {"enabled": True, **data} if isinstance(data, dict) else {"enabled": True}


def watch_enabled() -> bool:
    return bool(_load().get("enabled", True))


class Watch:
    """Parte pura do vigia da memória: limite sustentado e um aviso por vez, até a memória baixar."""

    def __init__(self) -> None:
        self.samples: collections.deque = collections.deque(maxlen=64)

    def add(self, ts: float, ram: float) -> None:
        self.samples.append((ts, ram))

    def _sustained(self, limit: float, window: float, now: float) -> bool:
        recent = [s for s in self.samples if now - s[0] <= window + SAMPLE_S / 2]
        need = max(2, int(window // SAMPLE_S))
        if len(recent) < need or now - recent[0][0] < window - SAMPLE_S:
            return False
        return all(s[1] >= limit for s in recent)

    def check(self, now: float, dados: dict) -> Optional[str]:
        """dados (gravados: antes, reiniciar o JARVIS repetia o aviso) guarda o que já foi avisado: {tipo: quando}."""
        ram = self.samples[-1][1] if self.samples else 0.0
        for tipo, limite in (("ram", RAM_LIMIT), ("ram_suave", RAM_SOFT_LIMIT)):
            if ram < limite - REARMA_FOLGA:
                dados.pop(tipo, None)
        if self._sustained(RAM_LIMIT, RAM_WINDOW_S, now) and "ram" not in dados:
            dados["ram"] = dados["ram_suave"] = now
            return "ram"
        if self._sustained(RAM_SOFT_LIMIT, RAM_SOFT_WINDOW_S, now) and "ram_suave" not in dados:
            dados["ram_suave"] = now
            return "ram_suave"
        return None


def ram_text(top: list[dict], ram: float) -> tuple[str, Optional[str]]:
    """Frase do aviso de memória e o programa que dá para fechar (None = nenhum que seja seguro fechar)."""
    text = f"Senhor, a memória está quase cheia: {ram:.0f}% em uso."
    hog = max(top, key=lambda p: p["mem_mb"]) if top else None
    if hog is None or hog["mem_mb"] < 300:
        return text, None
    return text + f" O que mais gasta é o {hog['label']}, com {_gb_or_mb(hog['mem_mb'])}.", hog["name"]


async def _soft_alert(ram: float) -> None:
    """V9.2: memória acima de 85% há uns minutos: aviso calmo na tela e no celular, com a dica da auto-análise."""
    from core import watchers
    from skills import auto_analise

    snap = await asyncio.to_thread(auto_analise.snapshot)
    result = auto_analise.diagnose(snap)
    tip = result["tips"][0] if result["tips"] else ""
    text = f"Senhor, a memória está em {snap['ram']:.0f}% há alguns minutos.{(' ' + tip) if tip else ''} Diga 'faz uma auto análise' para ver tudo."
    await watchers.deliver_alert("pc", text, evento=False, publico=True, celular=("system", "🧠 Memória alta", ""))
    log.info("Vigia do sistema (aviso calmo): %s", text)


ACAO_FECHAR = "Se não estiver usando, feche esse programa para aliviar."


async def _entregar(text: str, victim: Optional[str], titulo: str, ctx: str, risco: bool) -> None:
    from core import confirm, session, watchers
    from modules import access, atencao, consumo

    # a ação vai no texto: a pergunta de fechar só existe na voz, e o resumo, a tela e o celular ficavam sem saber o que fazer
    aviso, text = text, f"{text} {ACAO_FECHAR}" if victim else text
    if ctx in consumo.CALADO and not risco:  # V9.6.3: no jogo e na gravação, silêncio: sai no resumo da volta
        await asyncio.to_thread(atencao.reter, "pc", text, ctx)
        log.info("Vigia do sistema (guardado para o resumo): %s", text)
        return
    # V9.6.3: a pergunta e o "sim" só existem se a voz sair (watchers.deliver_alert); sem voz, vai só o aviso
    pergunta = fala = None
    if victim and confirm.pending() is None and not session.busy:
        pergunta = ("skill", {"name": "fechar_programa", "args": {"programa": re.sub(r"\.exe$", "", victim, flags=re.I)},
                              "origin": "vigia", "message": ""})
        fala = aviso + " Quer que eu feche? Diga sim para fechar."
    await watchers.deliver_alert("cpu_high", text, evento=False, publico=True, celular=("system", titulo, ""),
                                 falar=not access.is_restricted() and not session.busy, fala=fala, pergunta=pergunta)
    log.info("Vigia do sistema: %s", text)


DURANTE = {"gamer": "enquanto o senhor jogava", "partida": "enquanto o senhor jogava", "estudio": "durante a gravação",
           "jogo": "com um programa em tela cheia"}


async def _alert_ram(kind: str, ram: float, ctx: str) -> None:
    from modules import consumo

    if kind == "ram_suave":
        if ctx in consumo.CALADO:  # antes, ia para o resumo com a frase da memória quase cheia, que não era o caso
            await _entregar(f"Senhor, a memória ficou em {ram:.0f}% {DURANTE[ctx]}. Nada urgente; "
                            "diga 'faz uma auto análise' para ver o que ocupa mais.", None, "🧠 Memória alta", ctx, False)
        else:
            await _soft_alert(ram)
        return
    top = [p for p in await asyncio.to_thread(processes) if not p["protected"]]
    text, victim = ram_text(top, ram)
    await _entregar(text, victim if kind == "ram" else None, "🧠 Memória quase cheia", ctx, kind == "ram" and ram >= RAM_TRAVA)


async def _alert_cpu(aviso: dict, ctx: str, agora: float) -> None:
    from core import watchers
    from modules import consumo, modo_leve

    text, victim = consumo.frase(aviso, agora, await asyncio.to_thread(modo_leve.o_que_fiz))
    if aviso["motivo"] == "padrao" and ctx not in consumo.CALADO:  # um padrão não é urgente: só na tela
        await watchers.deliver_alert("pc", text, evento=False, publico=True, celular=None)
        log.info("Vigia do sistema (padrão): %s", text)
        return
    await _entregar(text, victim, "⚠️ PC sobrecarregado", ctx, False)


_watch = Watch()


class _Rodada:
    """Uma leitura do vigia a cada SAMPLE_S. Bloqueante: roda numa thread."""

    def __init__(self) -> None:
        from modules import consumo

        self.medidor, self.n = consumo.Medidor(), 0

    def ler(self, vigiar: bool, regra: dict) -> dict:
        import psutil

        from modules import consumo

        agora, m = time.time(), self.medidor.medir()
        if m is None:  # a primeira foto só prepara a conta
            return {}
        ctx, ram, d = consumo.contexto(), psutil.virtual_memory().percent, consumo.ler()
        consumo.ULTIMA.update(em=agora, m=m)
        marca = (d["aberto"] is not None, len(d["avisos"]), dict(d["memoria"]))
        consumo.somar_media(d, agora, consumo.situacao(ctx, m), m)
        aviso = consumo.passo(d, agora, m, ctx, float(regra["threshold"]), float(regra["minutes"]), avisar=vigiar and regra["enabled"])
        _watch.add(agora, ram)
        mem = _watch.check(agora, d["memoria"]) if vigiar else None
        self.n += 1
        # as médias esperam (o arquivo não é gravado a cada 15 s); o que evita repetir aviso, não
        if d["aberto"] or aviso or mem or marca != (d["aberto"] is not None, len(d["avisos"]), d["memoria"]) or self.n % consumo.GRAVA_CADA == 0:
            consumo.gravar(d)
        else:
            consumo.guardar(d)
        return {"agora": agora, "ctx": ctx, "ram": ram, "mem": mem, "cpu": aviso}


@service("vigia_sistema")
async def watch_loop() -> None:
    from core.skills import registry
    from modules import modo_leve, prefs, triggers

    rodada = _Rodada()
    while True:
        await asyncio.sleep(SAMPLE_S)
        try:
            vigiar = registry.is_enabled("vigia_do_sistema") and await asyncio.to_thread(watch_enabled)
            regra = triggers.merged_config(prefs.get_all().get("triggers"))["cpu_high"]
            r = await asyncio.to_thread(rodada.ler, vigiar, regra)  # desligado, continua medindo: só não avisa
            await modo_leve.anunciar()  # antes do aviso: ele conta o que já foi feito
            if r.get("cpu"):
                await _alert_cpu(r["cpu"], r["ctx"], r["agora"])
            if r.get("mem"):
                await _alert_ram(r["mem"], r["ram"], r["ctx"])
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Vigia do sistema: a rodada falhou")


# ------------------------------------------------------------------ V9.6.3: quanto o JARVIS pesa e o histórico de picos
def linhas_do_peso(m: dict) -> list[dict]:
    from modules import consumo

    rows = [{"label": consumo.PARTES[k][:1].upper() + consumo.PARTES[k][1:], "value": consumo.pct(v)}
            for k, v in sorted(m["partes"].items(), key=lambda x: -x[1]) if v >= 0.05]
    return rows + [{"label": f"Fora do JARVIS: {consumo.rotulo(p['name'])}", "value": consumo.pct(p["cpu"])} for p in m["programas"][:3] if p["cpu"] >= 1]


@skill(
    name="peso_do_jarvis",
    title="medir o peso do JARVIS",
    description="Mede agora quanto o próprio JARVIS usa do processador, parte por parte, separado do que os outros programas usam.",
    permission=Permission.READ,
    timeout=12,
    triggers=[r"\bquanto\s+(?:de\s+processador\s+)?(?:voce|vc|o\s+jarvis)\s+(?:esta\s+|ta\s+)?(?:pesando|pesa|gastando|gasta|consumindo|consome|usando)(?:\s+d[oe]\s+(?:pc|computador|processador|cpu))?(?:\s+agora)?$",
              r"\bo\s+que\s+(?:esta\s+|ta\s+)?(?:pesando|pesa)(?:\s+mais)?\s+(?:no\s+jarvis|em\s+voce)\b",
              r"^(?:voce|vc|o\s+jarvis)\s+(?:esta|ta)\s+(?:muito\s+)?(?:pesado|pesando)(?:\s+(?:no|o)\s+(?:pc|computador))?$"],
    examples=["quanto você está pesando?", "o que está pesando no Jarvis?"],
)
def peso_do_jarvis(ctx: SkillContext) -> SkillResult:
    from modules import consumo

    m = consumo.agora_mesmo()
    if m.get("degradado"):  # V9.6.3: dizia "0% do processador"
        return SkillResult(speech="Não consegui medir agora, senhor. O autodiagnóstico diz o motivo.")
    partes = sorted(m["partes"].items(), key=lambda x: -x[1])
    fala = f"Estou usando {consumo.pct(m['jarvis'])} do processador, senhor, e o PC inteiro, {m['pc']:.0f}%."
    if partes and partes[0][1] >= 0.5:
        fala += f" O que mais pesa em mim: {consumo.PARTES[partes[0][0]]}."
    if m["programas"] and m["programas"][0]["cpu"] > max(5.0, m["jarvis"]):
        fala += f" Fora de mim, é {consumo.rotulo(m['programas'][0]['name'])}, com {consumo.pct(m['programas'][0]['cpu'])}."
    return SkillResult(speech=fala, data={"pc": m["pc"], "jarvis": m["jarvis"], "partes": m["partes"]},
                       cards=[{"type": "skill", "data": {"tag": "QUANTO EU PESO", "source": f"JARVIS {consumo.pct(m['jarvis'])} · PC {m['pc']:.0f}%",
                                                         "rows": linhas_do_peso(m)}}])


@skill(
    name="picos_do_processador",
    title="ver os picos do processador",
    description="Histórico dos picos de processador da semana: horário, quanto durou, quem pesou e o que o usuário fazia (jogo, gravação).",
    permission=Permission.READ,
    timeout=6,
    triggers=[r"\bpicos?\s+(?:d[oe]\s+|no\s+)?(?:processador|cpu|pc|consumo)\b", r"\bpor\s*que\s+o\s+(?:processador|pc)\s+(?:sobe|subiu|fica\s+alto|ficou\s+alto)\b"],
    examples=["quais foram os picos do processador?", "por que o processador subiu?"],
)
def picos_do_processador(ctx: SkillContext) -> SkillResult:
    from datetime import datetime

    from modules import consumo

    eps = consumo.resumo_dos_picos(consumo.ler())
    if not eps:
        return SkillResult(speech="Não registrei nenhum pico de processador nos últimos sete dias, senhor.")
    conta = collections.Counter(consumo.nome_da_causa(e["causa"]) for e in eps)
    quem, vezes = conta.most_common(1)[0]
    ultimo = eps[-1]
    quando = datetime.fromtimestamp(ultimo["ini"])
    dia = "hoje" if quando.date() == datetime.now().date() else quando.strftime("em %d/%m")
    n = f"{len(eps)} picos" if len(eps) > 1 else "1 pico"
    fala = f"Foram {n} de processador em sete dias, senhor. O último foi {dia}, às {quando.strftime('%H:%M')}, com {consumo.nome_da_causa(ultimo['causa'])}."
    if vezes >= 2 and vezes > len(eps) / 2:
        fala += f" Quase sempre é {quem}."
    rows = []
    for e in eps[-10:][::-1]:
        ctxt = consumo.contexto_do_pico(e)
        rows.append({"label": datetime.fromtimestamp(e["ini"]).strftime("%d/%m %H:%M"),
                     "value": f"{e['pc']}% por {max(1, round(e['dur'] / 60))} min · {consumo.nome_da_causa(e['causa'])}" + (f" · {ctxt}" if ctxt else "")})
    return SkillResult(speech=fala, cards=[{"type": "skill", "data": {"tag": "PICOS DO PROCESSADOR", "source": "últimos 7 dias", "rows": rows}}])


_TOGGLE_RE = re.compile(r"\b(?P<verb>liga|ligue|ativa|ative|desliga|desligue|desativa|desative|pausa|pause)\s+"
                        r"(?:o\s+|os\s+)?(?:vigia|alertas?|avisos?)\s+(?:do\s+sistema|do\s+pc|de\s+(?:cpu|processador|memoria))\b")


def _parse_toggle(norm_text: str, _original: str) -> Optional[dict]:
    m = _TOGGLE_RE.search(norm_text)
    if not m:
        return None
    return {"ativo": not m.group("verb").startswith(("desl", "desat", "paus"))}


@skill(
    name="vigia_do_sistema",
    title="ajustar o vigia do sistema",
    description="Liga ou desliga os avisos automáticos de processador ou memória sobrecarregados.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_toggle,
    params={"type": "object", "required": ["ativo"], "properties": {"ativo": {"type": "boolean"}}},
    examples=["desliga o vigia do sistema"],
)
def vigia_do_sistema(ctx: SkillContext, ativo: bool) -> SkillResult:
    data = _load()
    data["enabled"] = bool(ativo)
    safe_io.write_json(_PATH, data)
    if ativo:
        return SkillResult(speech="Vigia do sistema ligado: aviso se o processador ou a memória ficarem no limite, senhor.")
    return SkillResult(speech="Vigia do sistema desligado, senhor. Não aviso mais sobre processador e memória.")
