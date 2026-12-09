"""V9.6.2: escalação do time no dia de jogo, pelo ge.globo.com (Modo Torcedor).

  - vigia (@service "vigia_escalacao"): com o Modo Torcedor ligado e jogo hoje, confere a página do jogo no ge a cada
    5 min, de 2 h antes do início até 30 min depois. Na primeira vez que a escalação aparece, avisa UMA vez: voz
    ("Senhor, saiu a escalação do Palmeiras para hoje."), a central (cartão com titulares por setor, reservas e
    técnico), o celular e o registro de eventos;
  - voz: "qual a escalação do Palmeiras?", "já saiu a escalação?", "mostra a escalação do Verdão".

De onde vem: o jogo do dia (adversário, hora) é o do Modo Torcedor (modules/sports_provider, agenda da ESPN em cache).
A página do jogo sai da agenda do time no ge (/futebol/times/<time>/agenda-de-jogos-do-<time>/), que traz o link de
cada jogo (".../jogo/DD-MM-AAAA/mandante-visitante.ghtml"). A escalação é o dado estruturado que a própria página
embute no bloco `window.trv2` (transmission.match.squads: lineUp, bench, coach, formation), não o texto da página.

Só a OFICIAL (V9.6.2): antes da escalação confirmada o ge já mostra a PROVÁVEL na mesma lista (em 06/12, às 14h, duas
horas antes do jogo, a skill leu e falou a provável como se fosse a escalação). O que separa as duas é
`match.squads.isConfirmed`: só com `true` a escalação é falada, mostrada e avisada; a provável conta como "a escalação
oficial ainda não saiu". O Instagram do clube não serve de fonte: sem login a página não traz as postagens, e o
robots.txt do Instagram proíbe coleta automática sem permissão escrita.

Falhas: site fora do ar ou formato mudado = log com o motivo (log.exception), nenhum aviso falso e, na voz, uma frase
calma ("ainda não saiu" ou "não consegui ver agora"). Toda chamada de rede tem prazo (HTTP_TIMEOUT_S).

Frases que NÃO são desta skill: "escalação do Flamengo" (outro time: segue para a IA com pesquisa), "como está o
jogo", "qual o placar" (Modo Torcedor/IA). V9.6.2: qualquer frase com "escalação" e o nome do time (ou "do jogo de
hoje") fica aqui e nunca vai para a pesquisa da IA, que achava a escalação provável em site de notícias.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, service, skill

log = logging.getLogger("jarvis.skills.escalacao")

_PATH: Path = settings.DATA_DIR / "escalacao.json"

GE_AGENDA = "https://ge.globo.com/futebol/times/{slug}/agenda-de-jogos-do-{slug}/"
BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
HTTP_TIMEOUT_S = 10
AGENDA_TTL_S = 1800          # a agenda muda pouco: no máximo uma busca a cada 30 min
LOOP_S = 60                  # o laço acorda a cada minuto, mas só vai ao site no intervalo abaixo
CHECK_EVERY_S = 300          # uma conferida a cada 5 min dentro da janela
RETRY_AFTER_ERROR_S = 600    # site com problema: espera 10 min antes de tentar de novo
WINDOW_BEFORE = timedelta(hours=2)
WINDOW_AFTER = timedelta(minutes=30)
UNKNOWN_TIME_HOURS = (9, 23)  # horário a confirmar: confere das 9h às 23h

# Apelidos que o usuário fala -> id do time no Modo Torcedor
_ALIASES = {"palmeiras": "palmeiras", "verdao": "palmeiras", "palestra": "palmeiras", "porco": "palmeiras"}

_last_check: dict[str, float] = {}  # time -> monotonic da última ida ao site (só o vigia usa)


class GeError(Exception):
    """O ge não respondeu ou a página veio num formato que não sabemos ler."""


# ------------------------------------------------------------------ texto
def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", text.lower()).strip()


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _norm(text)).strip("-")


def _join(names: list[str]) -> str:
    """['A', 'B', 'C'] -> 'A, B e C' (como se fala)."""
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " e " + names[-1]


# ------------------------------------------------------------------ leitura do ge (funções puras, testáveis)
_GAME_LINK_RE = re.compile(r"https?://ge\.globo\.com/(?:[a-z0-9\-]+/)*jogo/(\d{2}-\d{2}-\d{4})/([a-z0-9\-]+)\.ghtml")


def find_game_url(agenda_html: str, team_slug: str, day: date, opponent: str = "") -> Optional[str]:
    """Link da página do jogo de `day` na agenda do time no ge (None se a agenda não tem jogo nesse dia).

    Levanta GeError se a página não traz link de jogo nenhum (o ge mudou o formato)."""
    html = agenda_html.replace("\\/", "/")
    links = {m.group(0): (m.group(1), m.group(2)) for m in _GAME_LINK_RE.finditer(html)}
    if not links:
        raise GeError("a agenda do ge não tem nenhum link de jogo (o formato da página mudou?)")
    wanted = day.strftime("%d-%m-%Y")
    today = [url for url, (d, slug) in links.items() if d == wanted and team_slug in slug.split("-") + [slug]]
    if not today:
        today = [url for url, (d, slug) in links.items() if d == wanted and team_slug in slug]
    if len(today) > 1 and opponent:
        rival = [t for t in _slug(opponent).split("-") if len(t) > 2]
        best = [url for url in today if any(t in links[url][1] for t in rival)]
        today = best or today
    return sorted(today)[0] if today else None


def _transmission(page_html: str) -> dict:
    """O objeto `transmission` do bloco `window.trv2` da página do jogo."""
    start = page_html.find("window.trv2")
    if start < 0:
        raise GeError("a página do jogo não tem o bloco window.trv2")
    key = page_html.find("transmission:", start)
    if key < 0:
        raise GeError("o bloco window.trv2 não tem a chave transmission")
    raw = page_html[key + len("transmission:"):].lstrip()
    try:
        obj, _end = json.JSONDecoder().raw_decode(raw)
    except ValueError as exc:
        raise GeError(f"o JSON da transmissão não abriu: {exc}") from exc
    if not isinstance(obj, dict) or not isinstance(obj.get("match"), dict):
        raise GeError("a transmissão não traz o jogo (match)")
    return obj


def _player(p: dict) -> dict:
    pos = p.get("position") or {}
    return {
        "name": str(p.get("popularName") or p.get("nickName") or p.get("name") or "").strip(),
        "number": str(p.get("shirtNumber") or "").strip(),
        "position": str(pos.get("description") or "").strip(),
        "initials": str(pos.get("initials") or "").strip().upper(),
    }


def _middle_labels(count: int) -> list[str]:
    return {1: ["Meio-campo"], 2: ["Volantes", "Meias"], 3: ["Volantes", "Meio-campo", "Meias"]}.get(
        count, ["Meio-campo"] * count)


_BY_INITIALS = {
    "GOL": "Goleiro",
    "ZAG": "Defesa", "ZAD": "Defesa", "ZAE": "Defesa", "LAD": "Defesa", "LAE": "Defesa", "LAT": "Defesa",
    "VOL": "Meio-campo", "MEC": "Meio-campo", "MEI": "Meio-campo", "MAD": "Meio-campo", "MAE": "Meio-campo",
    "ATA": "Ataque", "CA": "Ataque", "PD": "Ataque", "PE": "Ataque", "PON": "Ataque", "SA": "Ataque",
}


def lines_of(starters: list[dict], formation: str) -> list[tuple[str, list[dict]]]:
    """Titulares por setor. O ge lista o time na ordem do esquema (goleiro, defesa ... ataque), então o esquema
    ("3-4-3") divide a lista; sem esquema que feche com 11, agrupa pela posição de cada um."""
    sizes = [int(n) for n in re.findall(r"\d+", formation or "")]
    if len(starters) == 11 and len(sizes) >= 2 and sum(sizes) == 10 and starters[0]["initials"] in ("GOL", ""):
        labels = ["Defesa", *_middle_labels(len(sizes) - 2), "Ataque"]
        out, i = [("Goleiro", starters[:1])], 1
        for label, size in zip(labels, sizes):
            out.append((label, starters[i:i + size]))
            i += size
        return out
    groups: dict[str, list[dict]] = {}
    for p in starters:
        groups.setdefault(_BY_INITIALS.get(p["initials"], "Outros"), []).append(p)
    order = ["Goleiro", "Defesa", "Meio-campo", "Ataque", "Outros"]
    return [(g, groups[g]) for g in order if g in groups]


def parse_lineup(page_html: str, team_slug: str, team_name: str = "") -> Optional[dict[str, Any]]:
    """Escalação do time na página do jogo do ge. None = ainda não saiu. GeError = formato desconhecido.

    V9.6.2: `official` diz se o ge confirmou (squads.isConfirmed = true); False = é a provável."""
    tr = _transmission(page_html)
    match = tr["match"]
    sides = {}
    for side in ("homeTeam", "awayTeam"):
        info = match.get(side) or {}
        sides[side] = info
    ours = None
    for side, info in sides.items():
        if _slug(info.get("slug") or "") == team_slug or (team_name and _norm(info.get("popularName")) == _norm(team_name)):
            ours = side
    if ours is None:
        raise GeError(f"nenhum dos dois times da página é {team_slug}")
    other = "awayTeam" if ours == "homeTeam" else "homeTeam"
    squads = match.get("squads") or {}
    squad = squads.get(ours) or {}
    starters = [_player(p) for p in (squad.get("lineUp") or []) if isinstance(p, dict)]
    starters = [p for p in starters if p["name"]]
    if len(starters) < 11:
        return None  # antes da escalação o ge deixa a lista vazia (ou só parte dela)
    bench = [_player(p) for p in (squad.get("bench") or []) if isinstance(p, dict)]
    formation = str(squad.get("formation") or "").strip()
    coach = squad.get("coach") or {}
    phase = match.get("phase") or {}
    champ = ((phase.get("championshipEdition") or {}).get("championship") or {}).get("name") or ""
    if "isConfirmed" not in squads:
        log.warning("Escalação: a página do ge não diz se a escalação é a oficial (isConfirmed sumiu?)")
    return {
        "official": squads.get("isConfirmed") is True,  # sem a marca: não dá para dizer que é oficial
        "team": sides[ours].get("popularName") or team_name,
        "opponent": sides[other].get("popularName") or "",
        "home": ours == "homeTeam",
        "date": match.get("startDate") or "",
        "hour": (match.get("startHour") or "")[:5],
        "championship": champ,
        "formation": formation,
        "coach": str(coach.get("popularName") or coach.get("name") or "").strip(),
        "starters": starters[:11],
        "bench": [p for p in bench if p["name"]],
        "url": tr.get("url") or "",
    }


# ------------------------------------------------------------------ como mostrar e falar
def _named(p: dict) -> str:
    return f"{p['name']} ({p['number']})" if p.get("number") else p["name"]


def card(lineup: dict) -> dict:
    """Cartão genérico de skill: setor por linha, reservas e técnico."""
    rows = []
    if lineup.get("formation"):
        rows.append({"label": "Esquema", "value": lineup["formation"]})
    for label, players in lines_of(lineup["starters"], lineup.get("formation", "")):
        rows.append({"label": label, "value": ", ".join(_named(p) for p in players)})
    bench = lineup.get("bench") or []
    rows.append({"label": "Reservas", "value": ", ".join(_named(p) for p in bench) if bench else "ainda não divulgados"})
    if lineup.get("coach"):
        rows.append({"label": "Técnico", "value": lineup["coach"]})
    hour = lineup.get("hour", "").replace(":00", "h").replace(":", "h")
    source = " · ".join(x for x in (f"x {lineup['opponent']}" if lineup.get("opponent") else "", hour, "ge") if x)
    source = f"{source} · confirmada"  # V9.6.2: o cartão só sai com a escalação oficial
    return {"type": "skill", "data": {"tag": f"ESCALAÇÃO OFICIAL · {lineup['team'].upper()}"[:40], "source": source,
                                      "rows": rows, "url": lineup.get("url", "")}}


def spoken_lineup(lineup: dict) -> str:
    """'O Palmeiras vai de 3-4-3: Lomba; Martínez, Benedetti e Koné; ...' (setores separados por ponto e vírgula)."""
    parts = [_join([p["name"] for p in players]) for _label, players in lines_of(lineup["starters"], lineup.get("formation", ""))]
    scheme = f" de {lineup['formation']}" if lineup.get("formation") else ""
    return f"O {lineup['team']} vai{scheme}: " + "; ".join(parts) + "."


def plain_lineup(lineup: dict) -> str:
    """Texto do aviso no celular (sem markdown)."""
    names = ", ".join(p["name"] for p in lineup["starters"])
    coach = f" Técnico: {lineup['coach']}." if lineup.get("coach") else ""
    scheme = f" ({lineup['formation']})" if lineup.get("formation") else ""
    return f"Titulares{scheme}: {names}.{coach}"


# ------------------------------------------------------------------ rede (sempre fora do event loop)
def _get_html(url: str, ttl: float = 0) -> str:
    from services import http_client

    try:
        raw = http_client.get_bytes(url, timeout=HTTP_TIMEOUT_S, ttl=ttl,
                                    headers={"User-Agent": BROWSER_UA, "Accept-Language": "pt-BR,pt;q=0.9"})
    except Exception as exc:  # noqa: BLE001 - qualquer falha de rede vira GeError com o motivo
        raise GeError(f"o ge não respondeu ({url}): {exc}") from exc
    return raw.decode("utf-8", errors="replace")


def _team(team_id: str) -> dict:
    from modules import fan_mode

    return fan_mode.get_team_info(team_id) or fan_mode.FAN_TEAMS["palmeiras"]


def _load() -> dict:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.exception("Não consegui ler %s", _PATH)
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict) -> None:
    safe_io.write_json(_PATH, data)


def _key(team_id: str, day: date) -> str:
    return f"{team_id}:{day.isoformat()}"


def game_url(team_id: str, day: date, opponent: str = "") -> Optional[str]:
    """Página do jogo do dia no ge (guardada em data/escalacao.json para não reler a agenda)."""
    data = _load()
    cached = (data.get("paginas") or {}).get(_key(team_id, day))
    if cached:
        return cached
    slug = _team(team_id).get("ge_slug") or team_id
    url = find_game_url(_get_html(GE_AGENDA.format(slug=slug), ttl=AGENDA_TTL_S), slug, day, opponent)
    if url:
        data = _load()
        pages = {k: v for k, v in (data.get("paginas") or {}).items() if k.split(":")[-1] >= (day - timedelta(days=7)).isoformat()}
        pages[_key(team_id, day)] = url
        data["paginas"] = pages
        _save(data)
    return url


def check(team_id: str, day: date, opponent: str = "") -> dict[str, Any]:
    """Confere o ge uma vez. status: "out" (com lineup oficial) | "not_yet" | "no_page" | "error" (motivo no log).

    V9.6.2: a provável (isConfirmed = false) devolve "not_yet" com probable=True, e nunca o lineup."""
    team = _team(team_id)
    slug = team.get("ge_slug") or team_id
    try:
        url = game_url(team_id, day, opponent)
        if not url:
            log.warning("Escalação: a agenda do ge não tem jogo do %s em %s", team.get("name"), day.isoformat())
            return {"status": "no_page"}
        lineup = parse_lineup(_get_html(url), slug, team.get("name", ""))
    except GeError:
        log.exception("Escalação: não consegui ler o ge (%s, %s)", team.get("name"), day.isoformat())
        return {"status": "error"}
    if lineup is None:
        return {"status": "not_yet", "url": url}
    if not lineup.get("official"):
        log.info("Escalação: o ge só tem a provável do %s (%s); aguardando a oficial", team.get("name"), day.isoformat())
        return {"status": "not_yet", "url": url, "probable": True}
    lineup["url"] = lineup.get("url") or url
    return {"status": "out", "lineup": lineup, "url": url}


def already_announced(team_id: str, day: date) -> bool:
    return bool((_load().get("avisados") or {}).get(_key(team_id, day)))


def mark_announced(team_id: str, day: date) -> None:
    data = _load()
    seen = {k: v for k, v in (data.get("avisados") or {}).items() if k.split(":")[-1] >= (day - timedelta(days=7)).isoformat()}
    seen[_key(team_id, day)] = datetime.now().isoformat(timespec="seconds")
    data["avisados"] = seen
    _save(data)


# ------------------------------------------------------------------ jogo do dia (Modo Torcedor)
def _today_match(team_id: str) -> Optional[dict]:
    """O jogo de hoje do Modo Torcedor (só cache, sem rede), ou None."""
    from modules import sports_provider

    match = sports_provider.get_current_or_next_match(team_id)
    if match.get("is_match_day") and match.get("status") not in {"postponed", "unknown"}:
        return match
    # V9.6.2: o jogo de hoje sai do cartão umas 4 h depois do início (entra o próximo), mas continua sendo o jogo do
    # dia para a escalação ("qual foi a escalação de hoje?" à noite não pode ouvir "hoje não tem jogo").
    today = sports_provider._now_sp().date()
    for item in sports_provider.get_schedule(team_id):
        try:
            if datetime.fromisoformat(item["date"]).date() == today:
                return {**item, "time_known": True, "is_match_day": True}
        except (KeyError, ValueError):
            continue
    return None


def _now() -> datetime:
    from modules import sports_provider

    return datetime.now(sports_provider.SP_TZ)


def in_window(match: dict, now: datetime) -> bool:
    """Janela do vigia: 2 h antes até 30 min depois do início (horário a confirmar: 9h às 23h)."""
    if not match.get("time_known", True):
        return UNKNOWN_TIME_HOURS[0] <= now.hour < UNKNOWN_TIME_HOURS[1]
    try:
        kickoff = datetime.fromisoformat(match["date"])
    except (KeyError, ValueError):
        return False
    return kickoff - WINDOW_BEFORE <= now <= kickoff + WINDOW_AFTER


# ------------------------------------------------------------------ vigia
async def _announce(team: dict, lineup: dict) -> None:
    """Aviso único: registro, central (cartão), celular e voz (fora do modo silencioso; é dado público do jogo)."""
    from core import runtime, speech
    from modules import event_log

    text = f"Senhor, saiu a escalação do {team.get('name', lineup['team'])} para hoje."
    await asyncio.to_thread(event_log.add, "fan", text, plain_lineup(lineup))
    await runtime.manager.broadcast({"type": "response", "text": text, "cards": [card(lineup)], "local": True})
    from core import watchers
    from modules import access

    if access.is_restricted():  # V9.6.2: com a central travada o cartão some atrás do bloqueio; volta ao liberar
        watchers.hold("fan", text, card(lineup))
    runtime.notify("fan", "⚽ Escalação", f"{text} {plain_lineup(lineup)}")
    runtime.track(speech.say_quietly(text))


async def check_once(now: Optional[datetime] = None) -> str:
    """Uma passada do vigia. Devolve o que fez (para os testes): off | no_match | outside | wait | done | <status>."""
    from modules import prefs

    p = prefs.get_all()
    if not p.get("fan_mode_enabled"):
        return "off"
    team_id = p.get("fan_team", "palmeiras")
    match = await asyncio.to_thread(_today_match, team_id)
    if not match:
        return "no_match"
    now = now or _now()
    if not in_window(match, now):
        return "outside"
    day = now.date()
    if await asyncio.to_thread(already_announced, team_id, day):
        return "done"
    last = _last_check.get(team_id)
    if last is not None and time.monotonic() - last < CHECK_EVERY_S:
        return "wait"
    _last_check[team_id] = time.monotonic()
    result = await asyncio.to_thread(check, team_id, day, match.get("opponent", ""))
    if result["status"] == "error":
        _last_check[team_id] = time.monotonic() - CHECK_EVERY_S + RETRY_AFTER_ERROR_S  # espera mais com o site ruim
    if result["status"] != "out":
        return result["status"]
    await asyncio.to_thread(mark_announced, team_id, day)  # marca antes: nunca avisa duas vezes
    await _announce(_team(team_id), result["lineup"])
    return "out"


@service("vigia_escalacao")
async def vigia_escalacao() -> None:
    while True:
        await asyncio.sleep(LOOP_S)
        try:
            await check_once()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Erro no vigia da escalação")


# ------------------------------------------------------------------ voz: "qual a escalação do Palmeiras?"
_ASK_RE = re.compile(
    r"^(?:jarvis\s+)?(?:(?:(?:e\s+)?qual\s+(?:e\s+|vai\s+ser\s+|sera\s+)?a|como\s+(?:vai\s+|esta\s+|ta\s+|vem\s+|sera\s+)?(?:ser\s+|vir\s+)?a|"
    r"(?:me\s+)?(?:mostra|mostre|fala|diz|diga|manda)(?:\s+pra\s+mim)?\s+a|(?:ja\s+)?saiu\s+a|cade\s+a|tem\s+a)\s+)?"
    r"escalacao(?:\s+(?:do|da)\s+(?P<time>[a-z ]+?))?(?:\s+(?:de\s+hoje|para\s+hoje|pra\s+hoje|hoje|do\s+jogo(?:\s+de\s+hoje)?))?\s*\??$"
)


# V9.6.2: frases soltas ("escalação do Palmeiras contra o Grêmio", "me passa a escalação oficial do Verdão pro jogo de
# hoje", "pesquisa a escalação do Palmeiras"). Antes, o que fugia do _ASK_RE ia para a IA com pesquisa na internet, que
# respondia com a escalação provável de site de notícias.
_LINEUP_WORD_RE = re.compile(r"\bescala(?:cao|coes|do|dos)\b|\btime titular\b|\btitulares\b")
_TEAM_AFTER_RE = re.compile(r"\b(?:escalacao|escalacoes|escalado|escalados|titular|titulares)\s+(?:oficial\s+)?(?:do|da|de)\s+([a-z]+)")
_NOT_A_TEAM = {"jogo", "hoje", "time", "partida", "dia", "verdao", "palestra", "palmeiras", "porco"}
_MATCH_WORD_RE = re.compile(r"\b(?:jogo|partida|hoje|oficial)\b")


def parse_ask(norm: str, _message: str) -> Optional[dict]:
    m = _ASK_RE.search(norm)
    if m:
        who = (m.group("time") or "").strip()
        if who == "jogo":
            who = ""
        if not who or who in _ALIASES:
            return {"clube": _ALIASES[who]} if who else {}
        # V9.6.2: "palmeiras contra o gremio" não é nome de time: decide abaixo pela primeira palavra depois do "do"
        # ("escalação do Flamengo" continua indo para a IA).
    if not _LINEUP_WORD_RE.search(norm):
        return None
    after = _TEAM_AFTER_RE.search(norm)
    if after and after.group(1) not in _NOT_A_TEAM and after.group(1) not in _ALIASES:
        return None  # "escalação do Flamengo contra o Palmeiras": o time pedido é outro
    words = set(norm.split())
    ours = next((_ALIASES[w] for w in ("palmeiras", "verdao", "palestra") if w in words), "")
    if ours:
        return {"clube": ours}
    if "escalacao" in words and _MATCH_WORD_RE.search(norm):
        return {}  # "escalação do jogo de hoje", "a escalação oficial já saiu?"
    return None


@skill(
    name="escalacao_time",
    title="ver a escalação",
    description=("Mostra a escalação OFICIAL do time do Modo Torcedor (Palmeiras) no jogo de hoje, lida no ge.globo.com: "
                 "titulares por setor, reservas e técnico. Use para qualquer pergunta sobre a escalação do Palmeiras; "
                 "nunca pesquise escalação provável na internet. Não serve para outros times."),
    permission=Permission.READ,
    timeout=25,
    parse=parse_ask,
    params={"type": "object", "properties": {
        "clube": {"type": "string", "description": "Time (só o do Modo Torcedor, ex.: palmeiras). Vazio = o do Modo Torcedor."}}},
    public=True,  # dado público do jogo, nada pessoal
    examples=["qual a escalação do Palmeiras?", "já saiu a escalação?", "mostra a escalação do Verdão"],
)
async def escalacao_time(ctx: SkillContext, clube: str = "") -> SkillResult:
    from modules import prefs

    p = prefs.get_all()
    team_id = p.get("fan_team", "palmeiras")
    team = _team(team_id)
    name = team.get("name", "Palmeiras")
    if clube and _ALIASES.get(_norm(clube), _norm(clube)) != team_id:
        return SkillResult(speech=f"Por enquanto eu só acompanho a escalação do {name}, senhor.")
    match = await asyncio.to_thread(_today_match, team_id)
    if not match:
        return SkillResult(speech=f"Hoje não tem jogo do {name}, senhor. A escalação só sai no dia da partida.")
    day = _now().date()
    result = await asyncio.to_thread(check, team_id, day, match.get("opponent", ""))
    if result["status"] == "out":
        lineup = result["lineup"]
        await asyncio.to_thread(mark_announced, team_id, day)  # já viu: o vigia não repete o aviso
        return SkillResult(speech=spoken_lineup(lineup) + " A escalação completa está na tela, senhor.",
                           cards=[card(lineup)], data={"escalacao": lineup})
    if result["status"] == "not_yet":
        # V9.6.2: com a provável no ge, a resposta é a mesma: só a oficial vale (nada de nome provável na voz).
        tail = " Eu aviso quando sair." if p.get("fan_mode_enabled") else " Costuma sair cerca de uma hora antes do jogo."
        return SkillResult(speech=f"A escalação oficial ainda não saiu, senhor.{tail}")
    if result["status"] == "no_page":
        return SkillResult(speech="Ainda não achei a página do jogo de hoje no ge, senhor. Tente de novo daqui a pouco.")
    return SkillResult(speech="Não consegui ver a escalação no ge agora, senhor. Tente de novo daqui a pouco.")
