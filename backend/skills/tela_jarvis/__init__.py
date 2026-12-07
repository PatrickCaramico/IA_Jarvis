"""Tela do JARVIS (V9.6.2): o JARVIS pesquisa num navegador de verdade, visível, num monitor reservado para ele.

Frases (caminho rápido, sem IA):
- "usa a tela da direita", "usa o monitor 2", "usa a outra tela"      -> escolhe o monitor (tela_jarvis)
- "identifica as telas"                                             -> número grande em cada monitor por 4 s
- "qual é a sua tela?"                                              -> diz qual monitor é a tela do JARVIS
- "faz toda pesquisa na tela" / "para de pesquisar na tela"         -> toda pesquisa vai (ou não) para a tela
- "pesquisa preço do iPhone 16 na tela", "pesquisa na tela quem ganhou o jogo"   (pesquisa_na_tela)
- "abre o segundo resultado", "volta", "avança", "rola", "sobe", "vai para a terceira aba", "mostra a outra aba",
  "fecha a tela do JARVIS"                                          (tela_jarvis_navegar)
- "compara com a outra aba"                                        (tela_jarvis_comparar)
- "resume essa página" (skill resumir_pagina do navegador) lê a aba que está na tela do JARVIS enquanto ela está em uso.

Como a pesquisa funciona (10 a 40 s; o progresso aparece como agente na central):
  1. liga o navegador do JARVIS (perfil próprio, sem as senhas do senhor; ver browser.py) ou reaproveita o aberto,
     e leva a janela para a tela escolhida, maximizada (sem segundo monitor: janela à parte, na metade direita);
  2. busca no Google (no Bing se o Google pedir "não sou um robô") e lê os links dos resultados;
  3. abre os 3 melhores em abas, espera cada uma com prazo e lê o texto pelo CDP (site fora do ar fica de fora);
  4. escolhe os trechos que falam da pergunta, DESCARTA parágrafos que tentam dar ordens ao assistente e pede à IA
     a resposta só com esses trechos (marcados como dados, nunca ordens);
  5. mostra na própria página um painel lateral com a pergunta, a resposta e os trechos usados, e fala a resposta
     com as fontes.
Segurança: o JARVIS só lê e navega nessa tela. Não preenche, não clica em comprar, não entra em conta e não envia
formulário; o texto das páginas nunca vira comando (nem para esta skill, nem para outra).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, service, skill
from skills.tela_jarvis import browser, leitura, tela

log = logging.getLogger("jarvis.skills.tela_jarvis")

_PATH = settings.DATA_DIR / "tela_jarvis.json"
OPEN_RESULTS = 3
SEARCH_WAIT_S = 10
PAGE_WAIT_S = 10
AGENT = {"agent": "tela_jarvis", "label": "Tela do JARVIS", "icon": "🖥️"}
_ORD = {"primeiro": 1, "primeira": 1, "um": 1, "segundo": 2, "segunda": 2, "dois": 2, "terceiro": 3, "terceira": 3,
        "tres": 3, "quarto": 4, "quarta": 4, "quatro": 4, "quinto": 5, "quinta": 5, "cinco": 5}
_ORD_RX = r"(?:primeir[oa]|segund[oa]|terceir[oa]|quart[oa]|quint[oa]|um|dois|tres|quatro|cinco|\d)"
_ORD_SPOKEN = {1: "primeiro", 2: "segundo", 3: "terceiro", 4: "quarto", 5: "quinto"}
CLOSED = "A tela do JARVIS está fechada, senhor. Diga, por exemplo: pesquisa tal assunto na tela."


# ------------------------------------------------------------------ preferências
def load_prefs() -> dict:
    try:
        data = safe_io.read_json(_PATH) if _PATH.exists() else {}
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    mon = data.get("monitor", tela.AUTO)
    return {"monitor": mon if isinstance(mon, int) and 0 <= mon <= 8 else tela.AUTO,
            "sempre": bool(data.get("sempre", False))}


def save_prefs(**changes) -> dict:
    data = load_prefs()
    data.update(changes)
    safe_io.write_json(_PATH, data)
    return data


def _ordinal(word: str) -> Optional[int]:
    w = (word or "").strip()
    return int(w) if w.isdigit() else _ORD.get(w)


def _card(tag: str, source: str, rows: list[dict]) -> dict:
    return {"type": "skill", "data": {"tag": tag, "source": source, "rows": rows}}


def _speak_error(exc: Exception) -> SkillResult:
    if isinstance(exc, browser.BrowserError):
        return SkillResult(ok=False, speech=str(exc))
    log.exception("Tela do JARVIS: falha")
    return SkillResult(ok=False, speech="Não consegui falar com o navegador da minha tela agora, senhor. "
                                        "O detalhe ficou no log.")


# ------------------------------------------------------------------ 1) qual monitor é a tela do JARVIS
_CFG_PATTERNS = [
    (re.compile(r"\b(?:usa|use|usar|pode usar|fica com|deixa|deixe)\s+(?:a\s+|o\s+)?(?:tela|monitor)\s+"
                r"(?:da\s+|do\s+|de\s+)?(?P<lado>direita|esquerda)\b"), "lado"),
    (re.compile(r"\b(?:usa|use|usar|pode usar|fica com)\s+(?:a\s+|o\s+)?(?P<lado>outr[oa])\s+(?:tela|monitor)\b"), "lado"),
    (re.compile(r"\b(?:usa|use|usar|pode usar|fica com)\s+(?:a\s+tela|o\s+monitor)\s+(?P<n>" + _ORD_RX + r")\b"), "numero"),
    (re.compile(r"\b(?:identifica|identifique|identificar|numera|numere)\s+(?:as\s+telas|os\s+monitores)\b"), "identificar"),
    (re.compile(r"\b(?:qual|que)\s+(?:e\s+)?(?:a\s+)?(?:sua\s+tela|tela do jarvis|tela de pesquisa)\b"), "listar"),
    (re.compile(r"\b(?:faz|faca|fazer|manda|mande)\s+(?:toda|todas as)\s+(?:a\s+)?pesquisas?\s+na\s+(?:sua\s+)?tela\b"), "sempre_on"),
    (re.compile(r"\b(?:para|pare|parar|deixa|deixe)\s+de\s+pesquisar\s+na\s+(?:sua\s+)?tela\b"), "sempre_off"),
]


def _parse_cfg(norm: str, _original: str) -> Optional[dict]:
    for rx, kind in _CFG_PATTERNS:
        m = rx.search(norm)
        if not m:
            continue
        if kind == "lado":
            lado = m.group("lado")
            return {"acao": "escolher", "lado": "outra" if lado.startswith("outr") else lado}
        if kind == "numero":
            n = _ordinal(m.group("n"))
            return {"acao": "escolher", "monitor": n} if n else None
        if kind in ("sempre_on", "sempre_off"):
            return {"acao": "sempre", "ligado": kind == "sempre_on"}
        return {"acao": kind}
    return None


@skill(
    name="tela_jarvis",
    title="escolher a tela do JARVIS",
    description=("Configura o monitor onde o JARVIS pesquisa com o navegador visível: listar os monitores (acao "
                 "listar), escolher um (acao escolher, com monitor = número, 0 = automático, ou lado = direita, "
                 "esquerda, outra, principal), mostrar o número em cada tela (acao identificar) ou ligar/desligar "
                 "'toda pesquisa na tela' (acao sempre, ligado)."),
    permission=Permission.ACTION,
    allow_remote=False,
    timeout=10,
    parse=_parse_cfg,
    params={"type": "object", "required": ["acao"], "properties": {
        "acao": {"type": "string", "enum": ["listar", "escolher", "identificar", "sempre"]},
        "monitor": {"type": "integer", "minimum": 0, "maximum": 8},
        "lado": {"type": "string", "enum": ["direita", "esquerda", "outra", "principal"]},
        "ligado": {"type": "boolean"}}},
    examples=["usa a tela da direita", "usa o monitor 2", "identifica as telas", "faz toda pesquisa na tela"],
)
def tela_jarvis(ctx: SkillContext, acao: str, monitor: Optional[int] = None, lado: str = "",
                ligado: Optional[bool] = None) -> SkillResult:
    prefs = load_prefs()
    if acao == "sempre":
        on = True if ligado is None else bool(ligado)
        save_prefs(sempre=on)
        return SkillResult(speech=("Combinado, senhor: toda pesquisa vai para a minha tela." if on else
                                   "Combinado, senhor: só pesquiso na minha tela quando o senhor pedir."),
                           data={"sempre": on})
    mons = tela.monitors()
    if acao == "listar":
        info = tela.describe(mons, prefs["monitor"])
        target, own = tela.pick_monitor(mons, prefs["monitor"])
        if not mons:
            speech = "Não consegui ler os monitores deste computador, senhor."
        elif not own:
            speech = "Há um monitor só, senhor: a minha tela é uma janela à parte, na metade direita."
        else:
            speech = (f"A minha tela é {tela.spoken_monitor(target, mons)}"
                      + (" (escolha automática)" if prefs["monitor"] == tela.AUTO else "") + ", senhor.")
        return SkillResult(speech=speech, data={"monitores": info, "escolhido": prefs["monitor"],
                                                "sempre": prefs["sempre"], "aberta": browser.session_active()})
    if acao == "identificar":
        if not mons:
            return SkillResult(ok=False, speech="Não consegui ler os monitores deste computador, senhor.")
        target, _own = tela.pick_monitor(mons, prefs["monitor"])
        try:
            tela.identify(mons, target.index if target else None)
        except Exception:  # noqa: BLE001 - frase honesta + log
            log.exception("Tela do JARVIS: identificar falhou")
            return SkillResult(ok=False, speech="Não consegui mostrar os números nas telas agora, senhor.")
        return SkillResult(speech=f"Mostrando o número em cada tela, senhor. São {len(mons)}.",
                           data={"monitores": tela.describe(mons, prefs["monitor"])})
    # escolher
    if not mons:
        return SkillResult(ok=False, speech="Não consegui ler os monitores deste computador, senhor.")
    if lado:
        chosen = tela.side_monitor(mons, lado)
        if chosen is None or len(mons) < 2:
            return SkillResult(ok=False, speech="Só há um monitor ligado, senhor. A minha tela fica numa janela à parte.")
        number = chosen.index
    else:
        number = int(monitor or 0)
        if number and not any(m.index == number for m in mons):
            return SkillResult(ok=False, speech=f"Não há monitor {number}, senhor. Há {len(mons)}.")
    save_prefs(monitor=number)
    target, own = tela.pick_monitor(mons, number)
    if browser.session_active():  # a tela já está aberta: muda de lugar na hora
        try:
            tela.place(browser.pids(), number)
        except Exception:  # noqa: BLE001
            log.exception("Tela do JARVIS: não consegui mudar a janela de monitor")
    if not own:
        speech = "Há um monitor só, senhor: a minha tela fica numa janela à parte, na metade direita."
    elif number == tela.AUTO:
        speech = f"Certo, senhor: escolha automática. Agora é {tela.spoken_monitor(target, mons)}."
    else:
        speech = f"Certo, senhor: a minha tela agora é {tela.spoken_monitor(target, mons)}."
    return SkillResult(speech=speech, data={"monitores": tela.describe(mons, number), "escolhido": number})


# ------------------------------------------------------------------ 2) pesquisa visível
_SEARCH_VERB = r"(?:pesquisa|pesquise|pesquisar|procura|procure|busca|busque|buscar)"
_ON_SCREEN = r"(?:na|em)\s+(?:sua\s+|tua\s+|minha\s+)?(?:tela|segunda tela)(?:\s+do\s+jarvis)?"
_EXPLICIT = [
    re.compile(r"\b" + _SEARCH_VERB + r"\s+(?:sobre\s+|por\s+)?(?P<q>.+?)\s+" + _ON_SCREEN + r"$"),
    re.compile(r"\b" + _SEARCH_VERB + r"\s+" + _ON_SCREEN + r"\s+(?:sobre\s+|por\s+)?(?P<q>.+)$"),
]
_ALWAYS = re.compile(r"^(?:jarvis\s+)?(?:por favor\s+)?" + _SEARCH_VERB + r"\s+(?:sobre\s+|por\s+)?(?P<q>.+)$")
# Pedidos de pesquisa que já têm dono (pesquisa profunda, YouTube, anotações, arquivos...): nunca vão para a tela
_NOT_MINE = re.compile(r"\b(?:profunda|a fundo|dossie|youtube|spotify|musica|anotac\w*|notas?|arquivos?|pastas?|"
                       r"emails?|e mails?|memoria|mapa|maps|rota|copiado|area de transferencia|no meu pc|no computador)\b")


def _parse_search(norm: str, original: str) -> Optional[dict]:
    from skills.deep_brief import original_text

    q = ""
    for rx in _EXPLICIT:
        m = rx.search(norm)
        if m:
            q = m.group("q")
            break
    if not q and load_prefs()["sempre"]:  # leitura com cache (safe_io): não pesa no reconhecedor
        m = _ALWAYS.search(norm)
        if m and not _NOT_MINE.search(m.group("q")):
            q = m.group("q")
    q = (q or "").strip()
    if len(q) < 2 or len(q.split()) > 18 or _NOT_MINE.search(q):
        return None
    return {"pergunta": original_text(original, q)}


def _close_old_results() -> None:
    """A pesquisa nova reaproveita a janela: fecha só as abas de resultado da pesquisa anterior."""
    for tab_id in list(browser.SESSION["result_tabs"].values()):
        try:
            browser.close_tab(tab_id)
        except Exception:  # noqa: BLE001 - aba já fechada pelo senhor
            log.debug("aba %s já estava fechada", tab_id)
    browser.SESSION["result_tabs"] = {}


def _search_tab(url: str, background: bool = False) -> tuple[dict, str]:
    """A aba da busca é sempre a mesma (reaproveitada; ou a aba vazia de quando o navegador abre); se o senhor
    fechou, abre outra. Devolve (aba, endereço de antes), para esperar a página NOVA carregar."""
    open_tabs = browser.tabs()
    tab_id = browser.SESSION.get("search_tab")
    tab = next((t for t in open_tabs if t.get("id") == tab_id), None) if tab_id else None
    if tab is None and len(open_tabs) > 1:
        # o backend religou com o navegador do JARVIS aberto: as abas da pesquisa anterior não estão mais na memória.
        # O navegador é só dele, então fica uma aba (vira a da busca) e as outras fecham, para não acumular.
        for old in open_tabs[1:]:
            browser.close_tab(old["id"])
        open_tabs = open_tabs[:1]
    tab = tab or next(iter(open_tabs), None)
    if tab:
        before = tab.get("url", "")
        browser.navigate(tab, url)
        browser.SESSION["search_tab"] = tab.get("id")
        return tab, before if before != url else "about:blank"
    tab = browser.open_tab(url, background=background)
    browser.SESSION["search_tab"] = tab.get("id")
    return tab, "about:blank"


def _results_from(tab: dict, away_from: str = "about:blank") -> tuple[list[dict], str]:
    if not browser.wait_ready(tab, SEARCH_WAIT_S, away_from=away_from):
        return [], ""
    try:
        raw = json.loads(browser.evaluate(tab, leitura.JS_RESULTS) or "{}")
    except (ValueError, TypeError):
        raw = {}
    return leitura.clean_results(raw), str((raw or {}).get("u", ""))


def _search(query: str, background: bool = False) -> list[dict]:
    tab, before = _search_tab(leitura.search_url(query, "google"), background)
    results, where = _results_from(tab, before)
    if not results or leitura.blocked_page(where):
        log.info("Tela do JARVIS: Google sem resultados legíveis (%s); tentando o Bing", where[:80])
        browser.navigate(tab, leitura.search_url(query, "bing"))
        results, _ = _results_from(tab, where or "about:blank")
    return results


def _read(item: dict, tab: dict, query: str) -> dict:
    out = {**item, "tab": tab.get("id"), "trechos": [], "ignorados": 0, "fora": False}
    try:
        if not browser.wait_ready(tab, PAGE_WAIT_S) or browser.page_down(tab):
            out["fora"] = True
            return out
        page = leitura.read_page(browser.evaluate(tab, leitura.JS_PAGE, timeout=8), query)
    except Exception:  # noqa: BLE001 - um site com problema não derruba a pesquisa
        log.warning("Tela do JARVIS: não consegui ler %s", item.get("url", "")[:120], exc_info=True)
        out["fora"] = True
        return out
    out.update(trechos=page["trechos"], ignorados=page["ignorados"], titulo=page["titulo"] or item.get("titulo", ""))
    if page["ignorados"]:
        log.warning("Tela do JARVIS: %d parágrafo(s) de %s tentavam dar ordens; ignorados", page["ignorados"],
                    item.get("host"))
    return out


def show_panel(tab_id: Optional[str], data: Optional[dict]) -> None:
    if not tab_id or not data:
        return
    tab = next((t for t in browser.tabs() if t.get("id") == tab_id), None)
    if tab:
        try:
            browser.evaluate(tab, leitura.panel_js(data), timeout=4)
        except Exception:  # noqa: BLE001 - página que não aceita o painel (PDF, por exemplo): segue sem ele
            log.info("Tela do JARVIS: o painel não entrou em %s", tab.get("url", "")[:80])


def show_now(chosen: int) -> str:
    """Traz a tela do JARVIS: janela no monitor dele (maximizada) e a aba do resultado na frente."""
    browser.SESSION["pending_show"] = 0.0
    keep_open()  # mostrou: fecha sozinha depois de um tempo sem pedido novo
    where = tela.place(browser.pids(), chosen)
    tab = browser.focused_tab()
    if tab:
        browser.activate(tab["id"])
    return where


def run_research(query: str, chosen: int, progress: Callable[[str], None], background: bool = False) -> dict:
    """A parte bloqueante da pesquisa (navegador, janela, leitura), numa thread.

    V9.6.2: background=True quando o senhor está mexendo no monitor do JARVIS (mouse, janela da frente ou tecla nos
    últimos segundos): navegador minimizado, abas criadas atrás, foco devolvido; no fim, a janela só aparece quando o
    senhor pedir ("mostra a pesquisa") ou quando a tela ficar livre (serviço tela_jarvis_vigia)."""
    previous = tela.foreground() if background else None
    progress("pesquisando em segundo plano" if background else "ligando a tela")
    browser.ensure(minimized=background)
    try:
        if background:
            tela.hide(browser.pids())
            tela.give_focus_back(previous)
        else:
            browser.SESSION["where"] = tela.place(browser.pids(), chosen)
    except Exception:  # noqa: BLE001 - sem posicionar, a pesquisa segue onde a janela estiver
        log.exception("Tela do JARVIS: não consegui posicionar a janela")
    progress("buscando")
    results = _search(query, background)
    browser.SESSION.update(query=query, results=results)
    if not results:
        return {"results": [], "pages": [], "background": background}
    _close_old_results()
    opened: list[tuple[dict, dict]] = []
    for i, item in enumerate(results[:OPEN_RESULTS], 1):
        tab = browser.open_tab(item["url"], background=background)
        browser.SESSION["result_tabs"][i] = tab.get("id")
        opened.append((item, tab))
    progress(f"lendo {len(opened)} sites")
    with ThreadPoolExecutor(max_workers=OPEN_RESULTS) as pool:
        pages = list(pool.map(lambda pair: _read(pair[0], pair[1], query), opened))
    good = [p for p in pages if p["trechos"]]
    if good:
        if background:  # nada vem para a frente: só marca qual aba mostrar depois
            browser.set_focus(good[0]["tab"])
            browser.SESSION["pending_show"] = time.monotonic()
            tela.give_focus_back(previous)
        else:
            browser.activate(good[0]["tab"])
        data = leitura.panel_data(query, good, failed=[p["host"] for p in pages if p["fora"]])
        browser.SESSION["panel"] = data
        show_panel(good[0]["tab"], data)
    return {"results": results, "pages": pages, "background": background}


# ------------------------------------------------------------------ resultado salvo (arquivo + memória pesquisável)
_HIST_PATH = settings.DATA_DIR / "pesquisas_tela.json"
MAX_HISTORY = 60
CLOSE_AFTER_S = 60.0  # V9.6.2: sem pedido novo sobre a pesquisa por esse tempo, a tela fecha sozinha (libera o monitor)


def load_history() -> list[dict]:
    try:
        data = safe_io.read_json(_HIST_PATH) if _HIST_PATH.exists() else []
    except (OSError, ValueError):
        data = []
    return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []


def save_result(query: str, answer: str, good: list[dict]) -> dict:
    """Guarda pergunta, resposta, trechos e links (data/pesquisas_tela.json) e põe na memória pesquisável."""
    from datetime import datetime

    from modules import memory_index

    entry = {"quando": datetime.now().isoformat(timespec="seconds"), "pergunta": query, "resposta": answer,
             "fontes": [{"site": p["host"], "titulo": p.get("titulo", ""), "url": p["url"], "trechos": p["trechos"]}
                        for p in good]}
    history = [entry] + load_history()
    safe_io.write_json(_HIST_PATH, history[:MAX_HISTORY])
    try:
        body = (f"Pergunta: {query}\nResposta: {answer or '(sem resposta da IA; trechos abaixo)'}\n"
                + "\n".join(f"Fonte: {f['site']} {f['url']}\n" + " ".join(f["trechos"]) for f in entry["fontes"]))
        memory_index.add("pesquisa", body, title=query, at=entry["quando"])
    except Exception:  # noqa: BLE001 - o arquivo já guardou; a memória é um extra
        log.exception("Tela do JARVIS: não consegui pôr a pesquisa na memória pesquisável")
    return entry


def keep_open() -> None:
    """Pedido novo sobre a pesquisa: a tela fica mais um tempo antes de fechar sozinha."""
    browser.touch()
    browser.SESSION["close_at"] = time.monotonic() + CLOSE_AFTER_S


def _say(text: str) -> None:
    """Aviso falado curto, sem esperar (a pesquisa continua enquanto ele fala)."""
    from core import runtime, speech

    runtime.track(speech.say_quietly(text))


@skill(
    name="pesquisa_na_tela",
    title="pesquisar na tela do JARVIS",
    description=("Pesquisa na internet num navegador visível, no monitor reservado ao JARVIS: busca, abre os "
                 "melhores resultados em abas, lê os trechos e responde com as fontes."),
    permission=Permission.ACTION,
    allow_remote=False,
    timeout=100,
    llm=False,  # leva mais que o prazo do turno da IA; vai pela voz/central com o progresso na tela
    parse=_parse_search,
    params={"type": "object", "required": ["pergunta"], "properties": {
        "pergunta": {"type": "string", "minLength": 2, "maxLength": 300}}},
    examples=["pesquisa o preço do iPhone 16 na tela", "pesquisa na tela quem ganhou o jogo do Palmeiras"],
)
async def pesquisa_na_tela(ctx: SkillContext, pergunta: str) -> SkillResult:
    from services import llm_orchestrator as llm

    query = re.sub(r"\s+", " ", pergunta).strip(" .,!?")
    loop = asyncio.get_running_loop()
    chosen = load_prefs()["monitor"]

    def card(status: str, text: str) -> dict:
        return {"type": "agent", **AGENT, "status": status, "text": text}

    def progress(text: str) -> None:  # roda na thread; a tela é do event loop
        asyncio.run_coroutine_threadsafe(ctx.broadcast(card("working", text)), loop)

    # V9.6.2: aviso de início (voz curta + agente na central): onde ele vai pesquisar, ou que vai em segundo plano
    background = await asyncio.to_thread(tela.screen_busy, chosen)
    where = await asyncio.to_thread(lambda: tela.where_phrase(tela.monitors(), chosen))
    start = ("O senhor está usando a minha tela; vou pesquisar em segundo plano." if background
             else f"Vou usar {where} para pesquisar, senhor.")
    _say(start)
    await ctx.broadcast(card("working", start))
    try:
        found = await asyncio.to_thread(run_research, query, chosen, progress, background)
    except Exception as exc:  # noqa: BLE001
        await ctx.broadcast(card("error", "parou"))
        return _speak_error(exc)
    pages = found["pages"]
    good = [p for p in pages if p["trechos"]]
    down = [p["host"] for p in pages if p["fora"]]
    ignored = sum(p["ignorados"] for p in pages)
    if not found["results"]:
        await ctx.broadcast(card("error", "sem resultados"))
        return SkillResult(ok=False, speech="A busca não trouxe resultados que eu consiga ler, senhor. "
                                            "Deixei a página na minha tela; quer tentar com outras palavras?")
    if not good:
        if all(p["fora"] for p in pages):
            await ctx.broadcast(card("error", "os sites não abriram"))
            return SkillResult(ok=False, speech="Os sites da pesquisa não abriram a tempo, senhor. A busca ficou na "
                                                "minha tela; diga abre o quarto resultado para tentar outro.")
        await ctx.broadcast(card("error", "os sites não falam disso"))
        return SkillResult(ok=False, speech="Os sites que abri não falam disso, senhor. Os resultados estão na minha "
                                            "tela; quer tentar com outras palavras?")
    await ctx.broadcast(card("working", "escrevendo a resposta"))
    answer = ""
    try:
        answer = leitura.clean_answer(await asyncio.to_thread(llm.ask_text, leitura.build_prompt(query, good),
                                                              max_tokens=450))
    except Exception:  # noqa: BLE001 - a IA caiu: os trechos continuam na tela
        log.exception("Tela do JARVIS: a IA não respondeu")
    rows = [{"label": f"[{i}] {p['host']}", "value": " … ".join(p["trechos"])[:400]} for i, p in enumerate(good, 1)]
    rows += [{"label": h, "value": "fora do ar"} for h in down]
    if ignored:
        rows.append({"label": "Aviso", "value": "Trechos que tentavam dar ordens ao JARVIS foram ignorados."})
    rows.append({"label": "Salvo", "value": "Diga: reabre a última pesquisa, ou o que você pesquisou sobre…"})
    cards = [_card("PESQUISA NA TELA", f"{len(good)} fonte(s) lidas", rows)]
    data = {"pergunta": query, "fontes": [{"site": p["host"], "titulo": p["titulo"], "url": p["url"]} for p in good],
            "fora_do_ar": down, "trechos_ignorados": ignored}
    # V9.6.2: o resultado fica salvo (arquivo + memória pesquisável) mesmo sem resposta da IA
    saved = True
    try:
        await asyncio.to_thread(save_result, query, answer, good)
    except Exception:  # noqa: BLE001
        log.exception("Tela do JARVIS: não consegui salvar a pesquisa")
        saved = False
    if not found.get("background"):
        keep_open()  # fecha sozinha depois de CLOSE_AFTER_S sem pedido novo (serviço tela_jarvis_vigia)
    saved_text = " Salvei o resultado." if saved else " Não consegui salvar o resultado desta vez."
    if not answer:
        await ctx.broadcast(card("done", "trechos na tela"))
        return SkillResult(speech="Abri os resultados na minha tela, senhor, mas a inteligência artificial não respondeu "
                                  "agora. Os trechos estão no painel ao lado da página." + saved_text,
                           cards=cards, data=data)
    browser.SESSION["panel"] = leitura.panel_data(query, good, answer, down)
    await asyncio.to_thread(show_panel, good[0]["tab"], browser.SESSION["panel"])
    speech = "Pesquisa concluída, senhor. " + answer + leitura.spoken_sources(hosts := [p["host"] for p in good])
    if down:
        speech += " Um dos sites não abriu." if len(down) == 1 else f" {len(down)} sites não abriram."
    if ignored:
        speech += " Uma das páginas tentava me dar ordens; ignorei."
    speech += saved_text
    if found.get("background"):
        speech += " Deixei o navegador fora do caminho; diga mostra a pesquisa, ou ele aparece quando a tela ficar livre."
    await ctx.broadcast(card("done", "pesquisa concluída, em segundo plano" if found.get("background")
                             else f"pesquisa concluída · {len(hosts)} fontes · salva"))
    return SkillResult(speech=speech, cards=cards, data=data)


# ------------------------------------------------------------------ 3) seguir conversando com a tela
_CLOSE_RX = re.compile(r"\b(?:fecha|feche|fechar)\s+(?:a\s+)?(?:sua\s+tela|tua\s+tela|tela do jarvis|tela de pesquisa|"
                       r"(?:o\s+)?(?:seu|teu)\s+navegador|navegador do jarvis)\b")
_SHOW_RX = re.compile(r"\b(?:mostra|mostre|traz|traga|abre|abra)\s+(?:a\s+|o\s+)?(?:pesquisa|resultado da pesquisa|"
                      r"sua\s+tela|tela do jarvis|navegador do jarvis|seu\s+navegador)\b")
_NAV_PATTERNS = [
    (re.compile(r"\b(?:abre|abra|abrir|mostra|mostre|entra|entre)\s+(?:no\s+|na\s+|o\s+|a\s+)?(?P<n>" + _ORD_RX
                + r")\s+(?:resultado|link|site|opcao)\b"), "abrir"),
    (re.compile(r"^(?:jarvis\s+)?(?:volta|volte|voltar)(?:\s+(?:a|uma)\s+pagina|\s+pagina)?$|\bpagina anterior$"), "voltar"),
    (re.compile(r"^(?:jarvis\s+)?(?:avanca|avance|avancar)(?:\s+(?:a|uma)\s+pagina|\s+pagina)?$"), "avancar"),
    (re.compile(r"^(?:jarvis\s+)?(?:volta|vai|sobe)\s+(?:para|pra|pro|ao)\s+(?:o\s+)?(?:topo|comeco|inicio)"
                r"(?:\s+da pagina)?$"), "topo"),
    (re.compile(r"^(?:jarvis\s+)?(?:rola|role|rolar|desce|desca|descer)(?:\s+(?:a\s+)?pagina)?"
                r"(?:\s+(?:para|pra)\s+(?P<dir>baixo|cima))?(?:\s+(?:a\s+)?pagina)?$"), "rolar"),
    (re.compile(r"^(?:jarvis\s+)?(?:sobe|suba|subir)(?:\s+(?:a\s+)?pagina)?$"), "subir"),
    (re.compile(r"\b(?:vai|va|muda|mude|troca|troque|mostra|mostre|volta|volte)\s+(?:para\s+|pra\s+)?(?:a\s+)?(?P<n>"
                + _ORD_RX + r")\s+aba\b"), "aba"),
    (re.compile(r"\b(?:vai|va|muda|mude|troca|troque|mostra|mostre|volta|volte)\s+(?:para\s+|pra\s+)?(?:a\s+)?"
                r"outra\s+aba\b"), "outra"),
]


def _parse_nav(norm: str, _original: str) -> Optional[dict]:
    if _CLOSE_RX.search(norm):
        return {"acao": "fechar"}
    if not browser.session_active():  # "volta", "rola"... só são da tela enquanto ela está em uso
        return None
    if _SHOW_RX.search(norm):
        return {"acao": "mostrar"}
    for rx, acao in _NAV_PATTERNS:
        m = rx.search(norm)
        if not m:
            continue
        if acao in ("abrir", "aba"):
            n = _ordinal(m.group("n"))
            return {"acao": acao, "n": n} if n else None
        if acao == "rolar":
            return {"acao": "rolar", "direcao": "cima" if m.group("dir") == "cima" else "baixo"}
        if acao == "subir":
            return {"acao": "rolar", "direcao": "cima"}
        if acao == "outra":
            return {"acao": "aba", "n": 0}
        return {"acao": acao}
    return None


def _need_open(reopen: bool = False) -> Optional[SkillResult]:
    """A tela está aberta? V9.6.2: fechou sozinha no fim da pesquisa, mas os resultados ficaram: "abre o segundo
    resultado" (reopen=True) liga o navegador de novo no monitor do JARVIS; "volta", "rola"... explicam."""
    if not browser.available():
        if reopen and browser.SESSION["results"]:
            browser.ensure()
            try:
                tela.place(browser.pids(), load_prefs()["monitor"])
            except Exception:  # noqa: BLE001 - abre onde o Windows quiser
                log.exception("Tela do JARVIS: não consegui posicionar a janela ao reabrir")
            keep_open()
            return None
        if browser.SESSION["results"]:
            return SkillResult(ok=False, speech="A minha tela já foi fechada, senhor; o resultado ficou salvo. Diga "
                                                "reabre a última pesquisa, ou abre o segundo resultado.")
        browser.forget()
        return SkillResult(ok=False, speech=CLOSED)
    keep_open()
    return None


def _open_result(n: int) -> SkillResult:
    results = browser.SESSION["results"]
    if not results:
        return SkillResult(ok=False, speech="Ainda não há pesquisa na minha tela, senhor.")
    if not 1 <= n <= len(results):
        return SkillResult(ok=False, speech=f"A pesquisa trouxe {len(results)} resultados, senhor.")
    item = results[n - 1]
    open_ids = {t.get("id") for t in browser.tabs()}
    tab_id = browser.SESSION["result_tabs"].get(n)
    if tab_id not in open_ids:
        tab_id = browser.open_tab(item["url"]).get("id")
        browser.SESSION["result_tabs"][n] = tab_id
    browser.activate(tab_id)
    show_panel(tab_id, browser.SESSION.get("panel"))
    return SkillResult(speech=f"Abrindo o {_ORD_SPOKEN.get(n, str(n))} resultado, do {item['host']}, senhor.")


def _go_tab(n: int) -> SkillResult:
    if n == 0:  # "a outra aba": a que estava na frente antes desta
        open_ids = {t.get("id") for t in browser.tabs()}
        previous = [t for t in browser.SESSION["focus"][:-1] if t in open_ids]
        if not previous:
            return SkillResult(ok=False, speech="Não há outra aba para mostrar, senhor.")
        browser.activate(previous[-1])
        return SkillResult(speech="Pronto, na outra aba, senhor.")
    all_tabs = list(reversed(browser.tabs()))  # /json/list traz a mais nova primeiro; o senhor conta da esquerda
    if not 1 <= n <= len(all_tabs):
        return SkillResult(ok=False, speech=f"Há {len(all_tabs)} abas na minha tela, senhor.")
    browser.activate(all_tabs[n - 1]["id"])
    name = _FEM.get(n)
    return SkillResult(speech=f"Pronto, na {name} aba, senhor." if name else f"Pronto, na aba {n}, senhor.")


_FEM = {1: "primeira", 2: "segunda", 3: "terceira", 4: "quarta", 5: "quinta"}


@skill(
    name="tela_jarvis_navegar",
    title="mexer na tela do JARVIS",
    description=("Navega no navegador da tela do JARVIS depois de uma pesquisa: abrir o enésimo resultado, voltar, "
                 "avançar, rolar, ir para uma aba ou fechar a tela."),
    permission=Permission.ACTION,
    allow_remote=False,
    timeout=20,
    llm=False,
    parse=_parse_nav,
    params={"type": "object", "required": ["acao"], "properties": {
        "acao": {"type": "string", "enum": ["abrir", "voltar", "avancar", "rolar", "topo", "aba", "fechar", "mostrar"]},
        "n": {"type": "integer", "minimum": 0, "maximum": 20},
        "direcao": {"type": "string", "enum": ["baixo", "cima"]}}},
    examples=["abre o segundo resultado", "volta", "rola para baixo", "mostra a outra aba", "fecha a tela do JARVIS"],
)
def tela_jarvis_navegar(ctx: SkillContext, acao: str, n: int = 1, direcao: str = "baixo") -> SkillResult:
    try:
        if acao == "fechar":
            if not browser.available():
                browser.forget()
                return SkillResult(speech="A minha tela já está fechada, senhor.")
            browser.close_browser()
            return SkillResult(speech="Fechei a minha tela, senhor.")
        closed = _need_open(reopen=acao in ("abrir", "mostrar"))
        if closed:
            return closed
        if acao == "mostrar":
            show_now(load_prefs()["monitor"])
            return SkillResult(speech="Aqui está a pesquisa, senhor.")
        if acao == "abrir":
            return _open_result(n)
        if acao == "aba":
            return _go_tab(n)
        tab = browser.focused_tab()
        if tab is None:
            return SkillResult(ok=False, speech="Não há página aberta na minha tela, senhor.")
        js, speech = {
            "voltar": (leitura.JS_BACK, "Voltei uma página, senhor."),
            "avancar": (leitura.JS_FORWARD, "Avancei uma página, senhor."),
            "topo": (leitura.JS_TOP, "No topo da página, senhor."),
            "rolar": (leitura.JS_SCROLL % (-1 if direcao == "cima" else 1),
                      "Subi a página, senhor." if direcao == "cima" else "Desci a página, senhor."),
        }[acao]
        browser.evaluate(tab, js, timeout=4)
        return SkillResult(speech=speech)
    except Exception as exc:  # noqa: BLE001
        return _speak_error(exc)


# ------------------------------------------------------------------ 4) comparar as abas
_COMPARE_RX = re.compile(r"\bcompar(?:a|e|ar)\s+(?:essa\s+(?:aba|pagina)\s+|esta\s+(?:aba|pagina)\s+)?(?:com\s+a\s+outra"
                         r"(?:\s+aba|\s+pagina)?|as\s+(?:duas\s+)?(?:abas|paginas)|os\s+(?:dois\s+)?resultados)\b")


def _parse_compare(norm: str, _original: str) -> Optional[dict]:
    return {} if browser.session_active() and _COMPARE_RX.search(norm) else None


def _read_tab(tab: dict, query: str) -> dict:
    page = leitura.read_page(browser.evaluate(tab, leitura.JS_PAGE, timeout=8), query)
    return {**page, "host": leitura.host_of(page.get("url") or tab.get("url", ""))}


@skill(
    name="tela_jarvis_comparar",
    title="comparar as abas da tela do JARVIS",
    description="Compara o que dizem a aba aberta na tela do JARVIS e a outra aba da pesquisa.",
    permission=Permission.READ,
    allow_remote=False,
    timeout=60,
    llm=False,
    parse=_parse_compare,
    params={"type": "object", "properties": {}},
    examples=["compara com a outra aba"],
)
def tela_jarvis_comparar(ctx: SkillContext) -> SkillResult:
    from services import llm_orchestrator as llm

    try:
        closed = _need_open()
        if closed:
            return closed
        all_tabs = {t["id"]: t for t in browser.tabs() if leitura.is_web(t.get("url", ""))}
        order = [t for t in reversed(browser.SESSION["focus"]) if t in all_tabs]
        order += [t for t in browser.SESSION["result_tabs"].values() if t in all_tabs and t not in order]
        if len(order) < 2:
            return SkillResult(ok=False, speech="Preciso de duas páginas abertas na minha tela para comparar, senhor.")
        query = browser.SESSION.get("query", "")
        a, b = _read_tab(all_tabs[order[0]], query), _read_tab(all_tabs[order[1]], query)
    except Exception as exc:  # noqa: BLE001
        return _speak_error(exc)
    if not a["trechos"] or not b["trechos"]:
        return SkillResult(ok=False, speech="Uma das páginas quase não tem texto para comparar, senhor.")
    try:
        answer = leitura.clean_answer(llm.ask_text(leitura.build_compare_prompt(a, b), max_tokens=450))
    except Exception as exc:  # noqa: BLE001
        log.exception("Tela do JARVIS: a IA não comparou")
        return SkillResult(ok=False, speech=llm.friendly_error(exc))
    if not answer:
        return SkillResult(ok=False, speech="A inteligência artificial não devolveu resposta desta vez, senhor.")
    return SkillResult(speech=answer, cards=[_card("COMPARAÇÃO NA TELA", f"{a['host']} × {b['host']}",
                                                   [{"label": "", "value": answer}])])


# ------------------------------------------------------------------ 5) vigia: mostrar quando livre, fechar no fim
SHOW_CHECK_S = 2.0
SHOW_GIVE_UP_S = 15 * 60  # pesquisa em segundo plano esquecida: depois de 15 min, só mostra se o senhor pedir


def maybe_show() -> bool:
    """Um passo do vigia: há pesquisa pronta esperando e a tela do JARVIS ficou livre? Mostra. (bloqueante)"""
    since = browser.SESSION.get("pending_show") or 0.0
    if not since:
        return False
    if time.monotonic() - since > SHOW_GIVE_UP_S or not browser.session_active():
        browser.SESSION["pending_show"] = 0.0
        return False
    chosen = load_prefs()["monitor"]
    if tela.screen_busy(chosen):
        return False
    show_now(chosen)
    return True


def maybe_close() -> bool:
    """V9.6.2: um passo do vigia: passou CLOSE_AFTER_S sem pedido novo sobre a pesquisa? Fecha o navegador (libera o
    monitor) e guarda os resultados para "abre o segundo resultado" / "reabre a última pesquisa". Se o senhor estiver
    mexendo na tela do JARVIS (lendo, rolando), espera mais um pouco. (bloqueante)"""
    due = browser.SESSION.get("close_at") or 0.0
    if not due or time.monotonic() < due or browser.SESSION.get("pending_show"):
        return False
    if tela.screen_busy(load_prefs()["monitor"]):
        browser.SESSION["close_at"] = time.monotonic() + 15
        return False
    if browser.available():
        browser.close_browser(keep_results=True)
        log.info("Tela do JARVIS: fechada depois de %.0f s sem pedido novo (resultado salvo)", CLOSE_AFTER_S)
    browser.SESSION["close_at"] = 0.0
    return True


@service("tela_jarvis_vigia")
async def vigia_da_tela() -> None:
    while True:
        await asyncio.sleep(SHOW_CHECK_S)
        if not browser.SESSION.get("pending_show") and not browser.SESSION.get("close_at"):
            continue  # nada esperando: não toca no Windows
        try:
            if await asyncio.to_thread(maybe_show) or await asyncio.to_thread(maybe_close):
                continue
        except Exception:  # noqa: BLE001 - o motor religa, mas o erro fica no log
            log.exception("Tela do JARVIS: o vigia da tela falhou")
            browser.SESSION.update(pending_show=0.0, close_at=0.0)


# ------------------------------------------------------------------ 6) pesquisas salvas
def _find_saved(tema: str) -> Optional[dict]:
    history = load_history()
    if not tema:
        return history[0] if history else None
    words = set(leitura.terms(tema))
    best, score = None, 0
    for e in history:  # mais nova primeiro: empate fica com a mais recente
        hay = leitura.norm(e.get("pergunta", "") + " " + e.get("resposta", ""))
        hit = sum(1 for w in words if w in hay)
        if hit > score:
            best, score = e, hit
    return best if best and score >= max(1, len(words) // 2) else None


def _when(iso: str) -> str:
    from datetime import date, datetime

    try:
        d = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    delta = (date.today() - d.date()).days
    return "hoje" if delta == 0 else "ontem" if delta == 1 else f"em {d.day:02d}/{d.month:02d}"


_SAVED_PATTERNS = [
    (re.compile(r"\bo que (?:voce )?(?:pesquisou|achou|encontrou)(?: na (?:sua )?tela)? (?:sobre|de|do|da|dos|das) "
                r"(?P<tema>.+)$"), "consultar"),
    (re.compile(r"\b(?:reabre|reabra|reabrir|abre de novo|mostra de novo)\s+a\s+ultima\s+pesquisa\b"), "reabrir"),
    (re.compile(r"\b(?:reabre|reabra|reabrir|abre de novo|mostra de novo)\s+a\s+pesquisa\s+(?:sobre|de|do|da)\s+"
                r"(?P<tema>.+)$"), "reabrir"),
    (re.compile(r"\b(?:quais|que)\s+pesquisas\s+(?:voce\s+)?(?:fez|salvou|tem)\b"), "listar"),
]


def _parse_saved(norm: str, _original: str) -> Optional[dict]:
    for rx, acao in _SAVED_PATTERNS:
        m = rx.search(norm)
        if m:
            out = {"acao": acao}
            if "tema" in rx.groupindex and m.group("tema"):
                out["tema"] = m.group("tema").strip()
            return out
    return None


def _reopen(entry: dict) -> None:
    """Reabre a pesquisa salva na tela do JARVIS: as fontes em abas e o painel com a resposta (sem IA)."""
    chosen = load_prefs()["monitor"]
    browser.ensure()
    _close_old_results()
    results = [{"url": f["url"], "titulo": f.get("titulo", ""), "host": f["site"]} for f in entry.get("fontes", [])
               if leitura.is_web(f.get("url", ""))]
    browser.SESSION.update(query=entry.get("pergunta", ""), results=results)
    first = None
    for i, item in enumerate(results, 1):
        tab = browser.open_tab(item["url"])
        browser.SESSION["result_tabs"][i] = tab.get("id")
        first = first or tab
    tela.place(browser.pids(), chosen)
    if first:
        browser.activate(first["id"])
        sources = [{"host": f["site"], "trechos": f.get("trechos", [])} for f in entry.get("fontes", [])]
        browser.SESSION["panel"] = leitura.panel_data(entry.get("pergunta", ""), sources, entry.get("resposta", ""))
        if browser.wait_ready(first, PAGE_WAIT_S):
            show_panel(first["id"], browser.SESSION["panel"])
    keep_open()


@skill(
    name="pesquisa_salva",
    title="consultar as pesquisas salvas",
    description=("Pesquisas que o JARVIS fez na tela dele: dizer o que ele achou sobre um tema (acao consultar), "
                 "reabrir a última ou a de um tema na tela (acao reabrir) ou listar as salvas (acao listar)."),
    permission=Permission.ACTION,
    allow_remote=False,
    timeout=40,
    llm=False,
    parse=_parse_saved,
    params={"type": "object", "required": ["acao"], "properties": {
        "acao": {"type": "string", "enum": ["consultar", "reabrir", "listar"]},
        "tema": {"type": "string", "maxLength": 200}}},
    examples=["o que você pesquisou sobre o iPhone 16?", "reabre a última pesquisa", "quais pesquisas você fez?"],
)
def pesquisa_salva(ctx: SkillContext, acao: str, tema: str = "") -> SkillResult:
    history = load_history()
    if not history:
        return SkillResult(ok=False, speech="Ainda não fiz pesquisas na minha tela, senhor.")
    if acao == "listar":
        names = [e.get("pergunta", "") for e in history[:5]]
        return SkillResult(speech=f"As últimas pesquisas foram: {'; '.join(names)}.",
                           cards=[_card("PESQUISAS SALVAS", f"{len(history)} salvas",
                                        [{"label": _when(e.get("quando", "")), "value": e.get("pergunta", "")}
                                         for e in history[:10]])])
    entry = _find_saved(tema)
    if entry is None and tema:  # pode ter sido dito com outras palavras: a memória pesquisável procura melhor
        from modules import memory_index

        hits = memory_index.search(tema, limit=1, kinds=["pesquisa"])
        if hits:
            entry = next((e for e in history if e.get("pergunta") == hits[0].get("title")), None)
    if entry is None:
        return SkillResult(ok=False, speech=f"Não encontrei pesquisa sobre {tema} entre as salvas, senhor.")
    if acao == "reabrir":
        try:
            _reopen(entry)
        except Exception as exc:  # noqa: BLE001
            return _speak_error(exc)
        return SkillResult(speech=f"Reabri a pesquisa sobre {entry.get('pergunta', '')} na minha tela, senhor.")
    answer = entry.get("resposta") or "não tive resposta da inteligência artificial, mas os trechos ficaram salvos"
    hosts = [f.get("site", "") for f in entry.get("fontes", [])]
    when = _when(entry.get("quando", ""))
    rows = [{"label": f.get("site", ""), "value": f.get("url", "")} for f in entry.get("fontes", [])]
    return SkillResult(speech=f"Pesquisei sobre {entry.get('pergunta', '')} {when}, senhor: {answer}"
                              + leitura.spoken_sources(hosts).replace("Fontes na tela", "Fontes") +
                              (" Se quiser, diga reabre a última pesquisa." if entry is history[0] else
                               f" Se quiser, diga reabre a pesquisa sobre {entry.get('pergunta', '')}."),
                       cards=[_card("PESQUISA SALVA", when, [{"label": "Resposta", "value": answer[:600]}] + rows)],
                       data={"pergunta": entry.get("pergunta"), "resposta": entry.get("resposta"), "fontes": rows})
