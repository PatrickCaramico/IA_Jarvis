"""V9.6.2: Saúde do JARVIS — ligou com o Windows? ficou de pé? está rápido?

Em 26/11 o JARVIS entrou numa avalanche de religadas; em 01/12 e 02/12 não ligou ao entrar no Windows, e só dava para
descobrir pela tela "RECONECTANDO". Os registros existiam, mas ninguém olhava. Este módulo LÊ os registros que já
existem e monta um resumo de uma olhada (aba 🩺 SAÚDE da Central de Agentes, skill saude_do_jarvis, briefing):

  - ligar.log (logs/ e %LOCALAPPDATA%\\JARVIS\\, fora do OneDrive): quais gatilhos o Windows chamou e quem ligou;
  - eventos do Windows (Winlogon 7001) e a hora em que o explorer.exe nasceu: quando houve entrada no Windows;
  - jarvis.log: "Subida do backend: pronto às ..." (subida) e "jarvis.latencia: turno=..." (tempo de cada pedido);
  - guardiao.log / guardiao.religadas: quedas, religadas e a desistência (3 em 10 min);
  - backend-erro.log: o motivo da última queda, numa frase.

Só grava um resumo diário em data/saude.json (safe_io): os minutos no ar (sinal a cada 5 min do serviço da skill),
o resumo do dia e quais avisos já foram dados (para não repetir). Arquivos grandes: só o final é lido, numa thread.
"""
from __future__ import annotations

import logging
import os
import re
import statistics
import subprocess
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterable, Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.saude")

ROOT = Path(__file__).resolve().parents[2]
LOGS = ROOT / "logs"
_PATH = settings.DATA_DIR / "saude.json"

DAYS = 7                    # janela do painel
LOGINS = 7                  # últimos logins mostrados
TAIL_BYTES = 4_000_000      # do jarvis.log só o final (ele não tem rodízio)
SMALL_TAIL = 600_000        # ligar/guardião/erro
LOGIN_WINDOW_S = 20 * 60    # um gatilho conta para a entrada se veio até 20 min depois dela
SAME_LOGIN_S = 180          # duas fontes da mesma entrada (evento do Windows e o explorer.exe)
EPISODE_S = 10 * 60         # religadas em sequência = uma queda só
DOWN_CAP_S = 30 * 60        # tempo fora do ar de uma queda: no máximo 30 min (depois disso o PC pode ter desligado)
QUIET_GAP_S = 3600          # jarvis.log sem linha por mais de 1 h: o trecho no ar recomeça (o sinal do serviço cobre)
EVENTS_TIMEOUT_S = 8
EVENTS_CACHE_S = 3 * 3600  # as entradas antigas não mudam; a atual vem do explorer.exe
KEEP_DAYS = 30
SLOW_RATIO = 1.5            # mediana da semana 50% pior que a da anterior
SLOW_MIN_SAMPLES = 5

TRIGGER_NAMES = {"atalho": "o atalho da Inicialização", "reserva": "o gatilho reserva", "tarefa": "a tarefa agendada"}

_TS = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})")
_DELAY = re.compile(r"\((\d+) s depois de entrar no Windows")
_LIGAR = (
    (re.compile(r"Atalho da Inicializa\S* chamado"), "chamado", "atalho"),
    (re.compile(r"Gatilho reserva chamado"), "chamado", "reserva"),
    (re.compile(r"Tarefa agendada chamada"), "chamado", "tarefa"),
    (re.compile(r"Gatilho reserva: ningu\S* ligou"), "ligou", "reserva"),
    (re.compile(r"Tarefa agendada: ningu\S* ligou"), "ligou", "tarefa"),
    (re.compile(r"Ligando o JARVIS \(entrada no Windows\)"), "ligou", "atalho"),
    (re.compile(r"desativado na inicializa"), "desativado", ""),
    (re.compile(r"O JARVIS já estava ligado\.|já estava ligado ou ligando"), "no_ar", ""),
    (re.compile(r"^caiu:"), "caiu", ""),
)
_CALLED_ARGS = re.compile(r"^chamado: (.*)$")
_READY = re.compile(r"Subida do backend: pronto às")
_LAT = re.compile(r"jarvis\.latencia: turno=\d+ caminho=(\S+)((?: \w+=[\d.]+)*)")
_REVIVE = re.compile(r"parou de responder h\S* \d+ s; ligando de novo")
_GAVE_UP = re.compile(r"não ficou de pé depois de \d+ tentativas")
_CRASH_HEAD = re.compile(r"^===== (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) o JARVIS caiu ao ligar =====")
_WEEKDAYS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]

_events_cache: dict = {"at": 0.0, "items": []}


# ------------------------------------------------------------------ leitura (só o final dos arquivos)
def tail_lines(path: Optional[Path], max_bytes: int = SMALL_TAIL) -> list[str]:
    """As últimas linhas de um arquivo (no máximo max_bytes do fim). Arquivo que não existe = lista vazia."""
    if path is None:
        return []
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - max_bytes))
            data = fh.read()
    except FileNotFoundError:
        return []
    except OSError:
        log.exception("Saúde: não consegui ler %s", path)
        return []
    lines = data.decode("utf-8", errors="replace").splitlines()
    return lines[1:] if size > max_bytes and lines else lines  # a primeira pode ter vindo cortada


def parse_ts(line: str) -> Optional[datetime]:
    m = _TS.match(line or "")
    if not m:
        return None
    try:
        return datetime.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def local_ligar_log() -> Optional[Path]:
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "JARVIS" / "ligar.log" if base else None


# ------------------------------------------------------------------ ligar.log
def parse_ligar(lines: Iterable[str]) -> list[dict]:
    """Eventos dos gatilhos: chamado/ligou/desativado/no_ar/caiu (com o gatilho), em ordem e sem repetição.

    O ligar.log tem cópias (logs/ e %LOCALAPPDATA%) e, em versões antigas, cada linha saía duas vezes: a mesma
    (hora, tipo, gatilho) em até 60 s conta uma vez só."""
    out: list[dict] = []
    for raw in lines:
        ts = parse_ts(raw)
        if ts is None:
            continue
        text = raw[19:].lstrip(",0123456789 ")
        found = None
        called = _CALLED_ARGS.match(text)
        if called:  # anotação de último recurso do próprio script ("chamado: --logon --via run")
            args = called.group(1)
            if "--logon" not in args:
                continue
            via = "tarefa" if "--via tarefa" in args else "reserva" if "--via run" in args else "atalho"
            found = ("chamado", via)
        else:
            for rx, kind, via in _LIGAR:
                if rx.search(text):
                    found = (kind, via)
                    break
        if not found:
            continue
        ev = {"ts": ts.timestamp(), "kind": found[0], "via": found[1]}
        delay = _DELAY.search(text)
        if delay:
            ev["logon"] = ts.timestamp() - int(delay.group(1))
        if any(o["kind"] == ev["kind"] and o["via"] == ev["via"] and abs(o["ts"] - ev["ts"]) <= 60 for o in out[-12:]):
            prev = next(o for o in reversed(out) if o["kind"] == ev["kind"] and o["via"] == ev["via"])
            if "logon" in ev and "logon" not in prev:
                prev["logon"] = ev["logon"]
            continue
        out.append(ev)
    out.sort(key=lambda e: e["ts"])
    return out


# ------------------------------------------------------------------ entradas no Windows
def windows_logons(days: int = 14) -> list[float]:
    """Horas das entradas no Windows (evento Winlogon 7001), com prazo e cache de 3 h. Fora do Windows: []."""
    if os.name != "nt":
        return []
    now = time.time()
    if now - _events_cache["at"] < EVENTS_CACHE_S:
        return list(_events_cache["items"])
    script = ("Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Winlogon';Id=7001;"
              f"StartTime=(Get-Date).AddDays(-{int(days)})}} -MaxEvents 60 -ErrorAction Stop | "
              "ForEach-Object { $_.TimeCreated.ToString('yyyy-MM-dd HH:mm:ss') }")
    items: list[float] = []
    try:
        res = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                             capture_output=True, text=True, timeout=EVENTS_TIMEOUT_S,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for line in (res.stdout or "").splitlines():
            ts = parse_ts(line.strip())
            if ts:
                items.append(ts.timestamp())
    except (OSError, subprocess.SubprocessError):
        log.warning("Saúde: não consegui ler as entradas no Windows nos eventos", exc_info=True)
    _events_cache.update(at=now, items=items)
    return list(items)


def current_logon() -> Optional[float]:
    """Hora em que o explorer.exe desta sessão nasceu (a entrada atual no Windows)."""
    try:
        import psutil

        starts = [p.info["create_time"] for p in psutil.process_iter(["name", "create_time"])
                  if (p.info.get("name") or "").lower() == "explorer.exe" and p.info.get("create_time")]
        return min(starts) if starts else None
    except Exception:  # noqa: BLE001 - sem a hora, o painel usa as outras fontes
        log.debug("Saúde: sem a hora do explorer.exe", exc_info=True)
        return None


def merge_logons(*sources: Iterable[Optional[float]]) -> list[float]:
    """Junta as fontes; horas a menos de 3 min uma da outra são a mesma entrada (fica a mais cedo)."""
    out: list[float] = []
    for t in sorted(t for src in sources for t in (src or []) if t):
        if out and t - out[-1] <= SAME_LOGIN_S:
            continue
        out.append(t)
    return out


# ------------------------------------------------------------------ jarvis.log
def parse_jarvis(lines: Iterable[str]) -> dict:
    """Do jarvis.log: as subidas (pronto às), o tempo de cada pedido e os trechos no ar (de cada subida até a
    última linha antes da próxima)."""
    ready: list[float] = []
    turns: list[dict] = []
    runs: list[list[float]] = []
    for raw in lines:
        ts = parse_ts(raw)
        if ts is None:
            continue
        t = ts.timestamp()
        if _READY.search(raw):
            ready.append(t)
            runs.append([t, t])
            continue
        if runs:
            if t - runs[-1][1] > QUIET_GAP_S:
                runs.append([t, t])  # V9.6.2: horas sem linha (PC dormindo?) não contam como no ar
            else:
                runs[-1][1] = t
        m = _LAT.search(raw)
        if m:
            marks = {k: float(v) for k, v in re.findall(r"(\w+)=([\d.]+)", m.group(2))}
            if marks:
                turns.append({"ts": t, "caminho": m.group(1), **marks})
    return {"ready": ready, "turns": turns, "runs": [tuple(r) for r in runs]}


def turn_total(t: dict) -> float:
    """Tempo do pedido como o usuário sente: até a voz começar (sem voz, a última etapa)."""
    if "voz" in t:
        return t["voz"]
    vals = [v for k, v in t.items() if k not in ("ts", "caminho", "avisou")]
    return max(vals) if vals else 0.0


def turn_stages(t: dict) -> dict:
    """Etapas de um pedido: entender (skills e funções locais), IA e falar."""
    entender = max(t.get("skill", 0.0), t.get("legado", 0.0))
    out = {"entender": round(entender, 2)}
    base = entender
    if "ia" in t:
        out["ia"] = round(max(0.0, t["ia"] - entender), 2)
        base = t["ia"]
    if "voz" in t:
        out["falar"] = round(max(0.0, t["voz"] - base), 2)
    return out


STAGE_NAMES = {"entender": "entender o pedido", "ia": "a IA", "falar": "começar a falar"}


def slowest_stage(t: dict) -> str:
    stages = turn_stages(t)
    return max(stages, key=stages.get) if stages else "entender"


# ------------------------------------------------------------------ guardião e quedas
def parse_guardian(lines: Iterable[str]) -> dict:
    revives, gave_up = [], []
    for raw in lines:
        ts = parse_ts(raw)
        if ts is None:
            continue
        if _REVIVE.search(raw):
            revives.append(ts.timestamp())
        elif _GAVE_UP.search(raw):
            gave_up.append(ts.timestamp())
    return {"revives": revives, "gave_up": gave_up}


def parse_crashes(lines: list[str]) -> list[dict]:
    """Blocos do backend-erro.log: hora e o texto da queda."""
    out: list[dict] = []
    for raw in lines:
        m = _CRASH_HEAD.match(raw.strip())
        if m:
            try:
                ts = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").timestamp()
            except ValueError:
                continue
            out.append({"ts": ts, "text": []})
        elif out and raw.strip():
            out[-1]["text"].append(raw.strip())
    return [{"ts": c["ts"], "text": "\n".join(c["text"])} for c in out]


def crash_reason(text: str) -> str:
    """O motivo de uma queda numa frase, sem detalhe técnico (o detalhe fica no backend-erro.log)."""
    t = text or ""
    m = re.search(r"No module named '([\w.]+)'", t)
    if m:
        return f"faltava a biblioteca {m.group(1).split('.')[0]}"
    if re.search(r"porta 8000|address already in use|WinError 10048", t, re.I):
        return "a porta 8000 estava ocupada por outro programa"
    if re.search(r"WinError 8|MemoryError|mem[óo]ria", t, re.I):
        return "faltou memória no PC"
    if re.search(r"Could not import module|ImportError|ImportFromStringError", t):
        return "uma biblioteca do servidor não carregou"
    if re.search(r"PermissionError|Acesso negado|WinError 5\b", t, re.I):
        return "o Windows bloqueou um arquivo de que eu preciso"
    if re.search(r"parou de responder", t):
        return "parei de responder e o guardião me religou"
    return "um erro ao ligar"


def episodes(times: list[float]) -> list[list[float]]:
    """Religadas e quedas em sequência (até 10 min uma da outra) viram um episódio só."""
    out: list[list[float]] = []
    for t in sorted(times):
        if out and t - out[-1][-1] <= EPISODE_S:
            out[-1].append(t)
        else:
            out.append([t])
    return out


# ------------------------------------------------------------------ resumo diário (data/saude.json)
def _load() -> dict:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.exception("Saúde: não consegui ler %s", _PATH)
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict) -> None:
    keep = (date.today() - timedelta(days=KEEP_DAYS)).isoformat()
    for key in ("dias", "resumos"):
        if isinstance(data.get(key), dict):
            data[key] = {d: v for d, v in data[key].items() if d >= keep}
    safe_io.write_json(_PATH, data)


def heartbeat(minutes: int, now: Optional[datetime] = None) -> None:
    """O serviço da skill avisa que o JARVIS esteve no ar nos últimos `minutes` minutos."""
    now = now or datetime.now()
    data = _load()
    day = data.setdefault("dias", {}).setdefault(now.date().isoformat(), {})
    day["no_ar_min"] = int(day.get("no_ar_min", 0)) + int(minutes)
    day["ultimo_sinal"] = now.isoformat(timespec="seconds")
    _save(data)


def mark_notice(kind: str, key: str) -> bool:
    """Guarda que o aviso `kind` foi dado para `key`. Devolve False se já tinha sido dado (não repete)."""
    data = _load()
    sent = data.setdefault("avisos", {})
    if sent.get(kind) == key:
        return False
    sent[kind] = key
    _save(data)
    return True


def save_daily(report: dict, now: Optional[datetime] = None) -> None:
    """Resumo do dia (para comparar semanas sem depender do tamanho dos registros)."""
    now = now or datetime.now()
    data = _load()
    data.setdefault("resumos", {})[now.date().isoformat()] = {
        "logins": [{"hora": i["hora"], "status": i["status"], "gatilho": i.get("gatilho")}
                   for i in report["logins"]["items"] if i["dia_iso"] == now.date().isoformat()],
        "quedas": report["no_ar"]["quedas"],
        "pedidos_mediana_s": report["pedidos"].get("mediana_hoje_s"),
    }
    _save(data)


# ------------------------------------------------------------------ montagem do relatório
def _split_by_day(start: float, end: float) -> dict[str, float]:
    out: dict[str, float] = {}
    cur = start
    while cur < end:
        d = datetime.fromtimestamp(cur)
        nxt = datetime.combine(d.date() + timedelta(days=1), datetime.min.time()).timestamp()
        piece = min(end, nxt) - cur
        out[d.date().isoformat()] = out.get(d.date().isoformat(), 0.0) + piece
        cur = min(end, nxt)
    return out


def classify_login(logon: float, until: float, ligar: list[dict], ready: list[float]) -> dict:
    """Uma entrada no Windows: quem ligou o JARVIS (ou por que não ligou) e quanto tempo levou."""
    end = min(until, logon + LOGIN_WINDOW_S)
    evs = [e for e in ligar if logon - 60 <= e["ts"] < end]
    calls = [e for e in evs if e["kind"] == "chamado"]
    starts = [e for e in evs if e["kind"] == "ligou"]
    ready_at = next((r for r in ready if logon <= r < end), None)
    d = datetime.fromtimestamp(logon)
    item = {"at": d.isoformat(timespec="seconds"), "dia_iso": d.date().isoformat(), "dia": d.strftime("%d/%m"),
            "hora": d.strftime("%H:%M"), "semana": _WEEKDAYS[d.weekday()], "gatilho": None,
            "chamados": sorted({e["via"] for e in calls}), "motivo": ""}
    if calls:
        item["chamado_s"] = round(max(0.0, calls[0]["ts"] - logon))
    if ready_at:
        item["pronto_s"] = round(ready_at - logon)
    if starts:
        winner = starts[0]
        item["gatilho"] = winner["via"]
        item["status"] = "ok" if winner["via"] == "atalho" else "reserva"
        if item["status"] == "reserva":
            item["motivo"] = f"o atalho não ligou; quem ligou foi {TRIGGER_NAMES[winner['via']]}"
        return item
    if any(e["kind"] == "no_ar" for e in evs) and calls:
        item["status"] = "ok"  # o JARVIS já estava no ar (não desligou entre as entradas)
        item["gatilho"] = calls[0]["via"]
        return item
    item["status"] = "falhou"
    if any(e["kind"] == "desativado" for e in evs):
        item["motivo"] = "o atalho estava desativado na inicialização do Windows"
    elif any(e["kind"] == "caiu" for e in evs):
        item["motivo"] = "o gatilho foi chamado, mas caiu antes de me ligar"
    elif calls:
        item["motivo"] = "os gatilhos foram chamados, mas nenhum me ligou"
    else:
        item["motivo"] = "o Windows não abriu nenhum gatilho"
    if ready_at:
        item["motivo"] += f"; liguei depois, às {datetime.fromtimestamp(ready_at).strftime('%H:%M')}"
    return item


def _median(values: list[float]) -> Optional[float]:
    return round(statistics.median(values), 1) if values else None


def build_report(*, now: Optional[float] = None, ligar_lines: Iterable[str] = (), jarvis_lines: Iterable[str] = (),
                 guardian_lines: Iterable[str] = (), crash_lines: Optional[list[str]] = None,
                 logons: Iterable[float] = (), gave_up_file: bool = False, daily: Optional[dict] = None,
                 process: Optional[dict] = None) -> dict:
    """Parte pura: o relatório a partir das linhas dos registros (os testes usam registros de exemplo)."""
    now = time.time() if now is None else now
    since = now - DAYS * 86400
    ligar = parse_ligar(ligar_lines)
    jl = parse_jarvis(jarvis_lines)
    guard = parse_guardian(guardian_lines)
    crashes = parse_crashes(crash_lines or [])

    # ---------------------------------------------------------- ligou com o Windows?
    all_logons = merge_logons(logons, [e.get("logon") for e in ligar])
    all_logons = [t for t in all_logons if t <= now]
    recent = all_logons[-LOGINS:]
    items = []
    for i, t in enumerate(recent):
        nxt = recent[i + 1] if i + 1 < len(recent) else now + 1
        items.append(classify_login(t, nxt, ligar, jl["ready"]))
    ok = sum(1 for i in items if i["status"] == "ok")
    backup = sum(1 for i in items if i["status"] == "reserva")
    times = [i["pronto_s"] for i in items if "pronto_s" in i and i["status"] != "falhou"]
    worst = max((i for i in items if "pronto_s" in i and i["status"] != "falhou"), key=lambda i: i["pronto_s"], default=None)
    logins = {"items": items, "total": len(items), "sozinho": ok, "reserva": backup,
              "falhou": len(items) - ok - backup, "mediana_pronto_s": _median(times),
              "pior_pronto_s": worst["pronto_s"] if worst else None, "pior_dia": worst["dia"] if worst else None,
              "ultima": items[-1] if items else None}

    # ---------------------------------------------------------- ficou de pé?
    per_day: dict[str, float] = {}
    for start, end in jl["runs"]:
        if (start, end) == jl["runs"][-1] and process and now - end <= QUIET_GAP_S:
            end = now  # o trecho atual: este backend está no ar agora
        a, b = max(start, since), min(end, now)
        if b > a:
            for d, s in _split_by_day(a, b).items():
                per_day[d] = per_day.get(d, 0.0) + s
    for d, v in ((daily or {}).get("dias") or {}).items():
        if d >= datetime.fromtimestamp(since).date().isoformat():
            per_day[d] = max(per_day.get(d, 0.0), float(v.get("no_ar_min", 0)) * 60)
    up_s = sum(per_day.values())
    revives = [t for t in guard["revives"] if t >= since]
    crash_recent = [c for c in crashes if c["ts"] >= since]
    eps = episodes(revives + [c["ts"] for c in crash_recent])
    down_s = 0.0
    falls = []
    for ep in eps:
        back = next((r for r in jl["ready"] if r > ep[-1]), None)
        out_s = min(DOWN_CAP_S, (back - ep[0]) if back else DOWN_CAP_S)
        down_s += out_s
        d = datetime.fromtimestamp(ep[0])
        falls.append({"at": d.isoformat(timespec="seconds"), "dia": d.strftime("%d/%m"), "hora": d.strftime("%H:%M"),
                      "semana": _WEEKDAYS[d.weekday()], "religadas": sum(1 for t in ep if t in revives),
                      "voltou_s": round(back - ep[-1]) if back else None})
    last_crash = crashes[-1] if crashes else None
    last_reason = None
    if last_crash and (not revives or last_crash["ts"] >= revives[-1]):
        d = datetime.fromtimestamp(last_crash["ts"])
        last_reason = {"at": d.isoformat(timespec="seconds"), "dia": d.strftime("%d/%m"), "hora": d.strftime("%H:%M"),
                       "motivo": crash_reason(last_crash["text"]),
                       "detalhe": (last_crash["text"].splitlines() or [""])[-1][:160]}
    elif revives:
        d = datetime.fromtimestamp(revives[-1])
        last_reason = {"at": d.isoformat(timespec="seconds"), "dia": d.strftime("%d/%m"), "hora": d.strftime("%H:%M"),
                       "motivo": crash_reason("parou de responder"), "detalhe": ""}
    gave_up = [t for t in guard["gave_up"] if t >= since]
    no_ar = {"horas": round(up_s / 3600, 1), "fora_min": round(down_s / 60),
             "percentual": round(100 * up_s / (up_s + down_s), 1) if up_s + down_s > 0 else None,
             "quedas": len(eps), "religadas": len(revives), "lista": falls[-5:],
             "desistiu": bool(gave_up) or gave_up_file,
             "desistiu_em": datetime.fromtimestamp(gave_up[-1]).strftime("%d/%m %H:%M") if gave_up else None,
             "ultima_queda": last_reason}

    # ---------------------------------------------------------- está rápido?
    today = datetime.fromtimestamp(now).date()
    turns_week = [t for t in jl["turns"] if t["ts"] >= since]
    turns_prev = [t for t in jl["turns"] if since - DAYS * 86400 <= t["ts"] < since]
    turns_today = [t for t in turns_week if datetime.fromtimestamp(t["ts"]).date() == today]
    slow = max(turns_today, key=turn_total, default=None)
    week_med = _median([turn_total(t) for t in turns_week])
    prev_med = _median([turn_total(t) for t in turns_prev])
    pedidos = {"hoje": len(turns_today), "semana": len(turns_week),
               "mediana_hoje_s": _median([turn_total(t) for t in turns_today]),
               "mediana_semana_s": week_med, "mediana_anterior_s": prev_med,
               "ficando_lento": bool(week_med and prev_med and len(turns_week) >= SLOW_MIN_SAMPLES
                                     and len(turns_prev) >= SLOW_MIN_SAMPLES and week_med >= SLOW_RATIO * prev_med),
               "etapas_medias": _stage_means(turns_week),
               "mais_lento": None}
    if slow:
        stage = slowest_stage(slow)
        pedidos["mais_lento"] = {"s": round(turn_total(slow), 1), "hora": datetime.fromtimestamp(slow["ts"]).strftime("%H:%M"),
                                 "caminho": slow["caminho"], "etapas": turn_stages(slow), "etapa": stage,
                                 "motivo": STAGE_NAMES[stage]}

    return {"gerado_em": datetime.fromtimestamp(now).isoformat(timespec="seconds"), "dias": DAYS,
            "logins": logins, "no_ar": no_ar, "pedidos": pedidos, "processo": process or {},
            "nivel": _level(logins, no_ar, pedidos)}


def _stage_means(turns: list[dict]) -> dict:
    out: dict = {}
    for key in ("entender", "ia", "falar"):
        vals = [turn_stages(t)[key] for t in turns if key in turn_stages(t)]
        if vals:
            out[key] = round(sum(vals) / len(vals), 2)
    return out


def _level(logins: dict, no_ar: dict, pedidos: dict) -> str:
    """ok | atencao | problema (a cor do painel)."""
    last2 = logins["items"][-2:]
    if no_ar["desistiu"] or (len(last2) == 2 and all(i["status"] == "falhou" for i in last2)):
        return "problema"
    if logins["falhou"] or logins["reserva"] or no_ar["quedas"] or pedidos["ficando_lento"]:
        return "atencao"
    return "ok"


def process_info() -> dict:
    """Memória e CPU do backend agora (psutil)."""
    try:
        import psutil

        p = psutil.Process(os.getpid())
        return {"mem_mb": round(p.memory_info().rss / 1_048_576), "cpu": round(p.cpu_percent(interval=0.2), 1),
                "desde": datetime.fromtimestamp(p.create_time()).isoformat(timespec="seconds")}
    except Exception:  # noqa: BLE001 - sem psutil o painel mostra o resto
        log.debug("Saúde: sem os números do processo", exc_info=True)
        return {}


def report() -> dict:
    """Relatório a partir dos registros de verdade (bloqueante: chame com asyncio.to_thread)."""
    ligar_lines = tail_lines(LOGS / "ligar.log") + tail_lines(local_ligar_log())
    logons = windows_logons() + [current_logon()]
    return build_report(
        ligar_lines=ligar_lines,
        jarvis_lines=tail_lines(LOGS / "jarvis.log", TAIL_BYTES),
        guardian_lines=tail_lines(LOGS / "guardiao.log"),
        crash_lines=tail_lines(LOGS / "backend-erro.log", 200_000),
        logons=logons,
        gave_up_file=(LOGS / "guardiao.desistiu").exists(),
        daily=_load(),
        process=process_info(),
    )


def records(limit: int = 40) -> dict:
    """VER REGISTROS: as últimas linhas que importam de cada registro (sem o resto do jarvis.log)."""
    def last(lines: list[str], rx: Optional[re.Pattern] = None) -> list[str]:
        picked = [ln for ln in lines if ln.strip() and (rx is None or rx.search(ln))]
        return picked[-limit:]

    ligar = sorted(set(tail_lines(LOGS / "ligar.log") + tail_lines(local_ligar_log())))
    rx_ligar = re.compile("|".join(r.pattern for r, _k, _v in _LIGAR) + r"|chamado: --logon|Ao entrar no Windows")
    return {
        "ligar": last(ligar, rx_ligar),
        "subida": last(tail_lines(LOGS / "subida.log")),
        "guardiao": last(tail_lines(LOGS / "guardiao.log"), re.compile(r"^\d{4}-")),
        "erro": last(tail_lines(LOGS / "backend-erro.log", 200_000), re.compile(r"=====|Erro|Error|código")),
        "jarvis": last(tail_lines(LOGS / "jarvis.log", TAIL_BYTES), re.compile(r"Subida do backend|jarvis\.latencia")),
    }


# ------------------------------------------------------------------ frases (voz, briefing, avisos)
def _secs(s: float) -> str:
    s = round(s)
    if s < 90:
        return "1 segundo" if s == 1 else f"{s} segundos"
    m = round(s / 60)
    return "1 minuto" if m == 1 else f"{m} minutos"


def _sec_dec(s: float) -> str:
    return f"{s:.1f}".replace(".", ",") + " segundos"


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _on(weekday: str) -> str:
    return f"no {weekday}" if weekday in ("sábado", "domingo") else f"na {weekday}"


def _vezes(n: int) -> str:
    return {1: "uma vez", 2: "duas vezes"}.get(n, f"{n} vezes")


def speech_status(r: dict) -> str:
    lg, na, pd = r["logins"], r["no_ar"], r["pedidos"]
    parts = []
    if not lg["total"]:
        parts.append("Ainda não tenho registro das entradas no Windows")
    elif lg["sozinho"] == lg["total"]:
        where = "na última entrada" if lg["total"] == 1 else f"nas últimas {lg['total']} entradas"
        parts.append(f"Liguei sozinho {where} no Windows")
    else:
        bits = [f"liguei sozinho em {lg['sozinho']} de {lg['total']} entradas no Windows"]
        if lg["reserva"]:
            bits.append(f"{lg['reserva']} pela reserva ou pela tarefa")
        if lg["falhou"]:
            bits.append(f"em {lg['falhou']} não liguei")
        parts.append(_cap(", ".join(bits)))
    if na["quedas"]:
        parts.append(f"caí {_vezes(na['quedas'])} em {DAYS} dias")
    else:
        parts.append("não caí nenhuma vez")
    first = " e ".join(parts) + "."
    lead = "Tudo em ordem, senhor." if r["nivel"] == "ok" else "Quase tudo em ordem, senhor." if r["nivel"] == "atencao" else "Há um problema, senhor."
    tail = ""
    if pd.get("mediana_semana_s"):
        tail = f" Respondo em {_sec_dec(pd['mediana_semana_s'])}, na mediana da semana."
    return f"{lead} {first}{tail}"


def speech_startup(r: dict) -> str:
    last = r["logins"]["ultima"]
    if not last:
        return "Não encontrei a última entrada no Windows nos registros, senhor."
    when = "hoje" if last["dia_iso"] == r["gerado_em"][:10] else _on(last["semana"])
    if last["status"] == "falhou":
        return f"{_cap(when)} eu não liguei sozinho com o Windows, senhor: {last['motivo']}."
    if "chamado_s" in last and "pronto_s" in last:
        mine = max(0, last["pronto_s"] - last["chamado_s"])
        s = f"O Windows levou {_secs(last['chamado_s'])} para me chamar e eu levei {_secs(mine)} para ficar pronto, senhor."
        if last["status"] == "reserva":
            s += f" Quem me ligou foi {TRIGGER_NAMES[last['gatilho']]}."
        return s
    if "pronto_s" in last:
        return f"{_cap(when)} fiquei pronto {_secs(last['pronto_s'])} depois de o senhor entrar no Windows."
    return f"{_cap(when)} liguei com o Windows, senhor, mas não achei a hora em que fiquei pronto."


def speech_falls(r: dict) -> str:
    na = r["no_ar"]
    if not na["quedas"]:
        return f"Não, senhor. Fiquei de pé nos últimos {DAYS} dias, {round(na['horas'])} horas no ar."
    last = na["lista"][-1] if na["lista"] else None
    s = f"{_cap(_vezes(na['quedas']))}, senhor"
    if last:
        hora = last["hora"].replace(":00", "h") if last["hora"].endswith(":00") else last["hora"].replace(":", "h")
        s += f"; a última {_on(last['semana'])} às {hora}"
        if last["voltou_s"] is not None:
            s += f", e o guardião me religou em {_secs(last['voltou_s'])}"
    s += "."
    if na["ultima_queda"] and na["ultima_queda"]["motivo"] not in ("um erro ao ligar", crash_reason("parou de responder")):
        s += f" O motivo: {na['ultima_queda']['motivo']}."
    if na["desistiu"]:
        s += " O guardião chegou a desistir de me religar."
    return s


def speech_speed(r: dict) -> str:
    pd = r["pedidos"]
    if not pd["semana"]:
        return "Ainda não tenho pedidos medidos esta semana, senhor."
    s = f"Na mediana da semana respondo em {_sec_dec(pd['mediana_semana_s'])}, senhor."
    slow = pd.get("mais_lento")
    if slow:
        s += f" O pedido mais lento de hoje levou {_sec_dec(slow['s'])}, às {slow['hora']}, quase todo em {slow['motivo']}."
    if pd["ficando_lento"]:
        s += f" Estou mais lento que na semana anterior, que tinha {_sec_dec(pd['mediana_anterior_s'])}."
    return s


def briefing_line(r: dict, today: Optional[date] = None) -> Optional[str]:
    """Uma linha para o "bom dia", só quando há algo a dizer (a primeira entrada de hoje não foi pelo atalho, ou os
    pedidos ficaram 50% mais lentos que na semana anterior)."""
    today = today or date.today()
    out = []
    first = next((i for i in r["logins"]["items"] if i["dia_iso"] == today.isoformat()), None)
    if first and first["status"] == "reserva":
        quando = f", {_secs(first['pronto_s'])} depois" if "pronto_s" in first else ""
        out.append(f"hoje o Windows não me abriu sozinho; liguei pel{'a' if first['gatilho'] == 'tarefa' else 'o'} "
                   f"{'tarefa agendada' if first['gatilho'] == 'tarefa' else 'gatilho reserva'}{quando}")
    elif first and first["status"] == "falhou":
        out.append(f"hoje eu não liguei sozinho com o Windows: {first['motivo']}")
    pd = r["pedidos"]
    if pd["ficando_lento"]:
        out.append(f"os pedidos ficaram mais lentos esta semana: {_sec_dec(pd['mediana_semana_s'])} na mediana, "
                   f"contra {_sec_dec(pd['mediana_anterior_s'])} na anterior")
    return ("Senhor, " + "; e ".join(out) + ".") if out else None


def failed_two_days(r: dict) -> Optional[dict]:
    """Não ligou com o Windows nos dois últimos dias com entrada? Devolve a entrada mais recente que falhou."""
    by_day: dict[str, list[dict]] = {}
    for i in r["logins"]["items"]:
        by_day.setdefault(i["dia_iso"], []).append(i)
    days = sorted(by_day)[-2:]
    if len(days) < 2:
        return None
    if all(all(i["status"] == "falhou" for i in by_day[d]) for d in days):
        return by_day[days[-1]][-1]
    return None


def alert_text(item: dict) -> str:
    return (f"Senhor, há dois dias eu não ligo sozinho com o Windows. Motivo provável: {item['motivo']}. "
            "Veja a aba Saúde da Central de Agentes.")


def reset_for_tests() -> None:
    _events_cache.update(at=0.0, items=[])
