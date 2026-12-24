"""V9.0: MEMÓRIA PESQUISÁVEL. Busca instantânea, local e sem IA, em tudo o que o JARVIS guarda de você.

Antes, a conversa guardada eram só as últimas 20 trocas (memory.add_conversation) e não havia como procurar
"o que eu te falei sobre a viagem?". Agora:
  - TODA troca de conversa também entra num arquivo pesquisável (SQLite + FTS5, em data/memoria_busca.db);
  - as memórias ("lembre que…"), tarefas, lembretes e os copiados entram como "retrato" (reindexados quando o
    arquivo deles muda);
  - a busca ignora acentos e maiúsculas, aceita o começo das palavras ("viag" acha "viagem") e ordena pela
    relevância (bm25), com o trecho em destaque.
Usado pela skill buscar_memoria (voz e IA) e pela paleta Ctrl+K (/api/search/local).
"""
from __future__ import annotations

import logging
import re
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

from config import settings

log = logging.getLogger("jarvis.memory_index")

_DB_PATH = settings.DATA_DIR / "memoria_busca.db"
MAX_CONVERSAS = 20000  # ~anos de conversa; o arquivo fica pequeno (texto puro)
# V9.6.2: "pesquisa" = resultado salvo da tela do JARVIS (pergunta, resposta e fontes; skills/tela_jarvis)
KINDS = ("conversa", "nota", "ideia", "memoria", "tarefa", "lembrete", "copiado", "pesquisa")
KIND_LABEL = {"conversa": "Conversa", "memoria": "Memória", "tarefa": "Tarefa", "lembrete": "Lembrete", "copiado": "Copiado", "nota": "Anotação", "ideia": "Ideia",
              "pesquisa": "Pesquisa"}
# de fora só se acham conversa, tarefa e lembrete, e sem assunto pessoal. A pesquisa guardada é a tela do PC (pergunta e fontes)
SO_PC_KINDS = {"memoria", "nota", "ideia", "copiado", "pesquisa"}
_LEGADO = "marca:so_pc"  # em `sources`: as conversas de antes da marca já foram tratadas
_lock = threading.Lock()


def _connect() -> sqlite3.Connection:
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(_DB_PATH), timeout=5)
    con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS docs USING fts5(kind UNINDEXED, title, body, at UNINDEXED, "
                "tokenize = 'unicode61 remove_diacritics 2')")
    con.execute("CREATE TABLE IF NOT EXISTS sources (kind TEXT PRIMARY KEY, stamp TEXT)")
    # V9.6.3 (mobile): as trocas que só este PC mostra (tabela à parte: a de busca não aceita coluna nova)
    con.execute("CREATE TABLE IF NOT EXISTS so_pc (id INTEGER PRIMARY KEY)")
    # as conversas guardadas antes da marca não dizem se eram só do PC: na dúvida, todas ficam aqui (uma vez; nada é apagado)
    if not con.execute("SELECT 1 FROM sources WHERE kind = ?", (_LEGADO,)).fetchone():
        con.execute("INSERT OR IGNORE INTO so_pc (id) SELECT rowid FROM docs WHERE kind = 'conversa'")
        con.execute("INSERT INTO sources (kind, stamp) VALUES (?, ?)", (_LEGADO, datetime.now().isoformat(timespec="seconds")))
        con.commit()
    return con


def _limpar_marcas(con: sqlite3.Connection) -> None:
    """O SQLite reaproveita o número de uma linha apagada: a marca dela não pode cair em outra."""
    con.execute("DELETE FROM so_pc WHERE id NOT IN (SELECT rowid FROM docs)")


def add(kind: str, body: str, title: str = "", at: Optional[str] = None, so_pc: bool = False) -> None:
    """Guarda um documento (usado para as conversas, que vão se acumulando)."""
    body = (body or "").strip()
    if not body:
        return
    at = at or datetime.now().isoformat(timespec="seconds")
    with _lock:
        con = _connect()
        try:
            novo = con.execute("INSERT INTO docs (kind, title, body, at) VALUES (?, ?, ?, ?)", (kind, title[:200], body[:4000], at)).lastrowid
            if so_pc:
                con.execute("INSERT OR REPLACE INTO so_pc (id) VALUES (?)", (novo,))
            if kind == "conversa":
                total = con.execute("SELECT count(*) FROM docs WHERE kind = 'conversa'").fetchone()[0]
                if total > MAX_CONVERSAS:
                    con.execute("DELETE FROM docs WHERE rowid IN (SELECT rowid FROM docs WHERE kind = 'conversa' "
                                "ORDER BY at LIMIT ?)", (total - MAX_CONVERSAS,))
                    _limpar_marcas(con)
            con.commit()
        finally:
            con.close()


def add_conversation(user: str, assistant: str, so_pc: bool = False) -> None:
    """Uma troca da conversa (chamada por memory.add_conversation). Nunca atrapalha a conversa."""
    try:
        add("conversa", f"Você: {user.strip()}\nJARVIS: {assistant.strip()}", title=user.strip()[:120], so_pc=so_pc)
    except (sqlite3.Error, OSError):
        log.exception("Não consegui guardar a conversa na memória pesquisável")


def esquecer(gone: list[dict]) -> int:
    """V9.6.3: apaga da busca as conversas e pesquisas que falam de um fato esquecido."""
    from modules import perfil_vivo

    n = 0
    with _lock:
        con = _connect()
        try:
            for f in gone:
                buscas = [f'"{t}"' for t in perfil_vivo._trechos(f)]  # noqa: SLF001
                palavras = perfil_vivo.tokens(f["texto"])
                if len(palavras) >= 3:
                    buscas.append(" AND ".join(f'"{w}"' for w in sorted(palavras)))
                for q in buscas:
                    n += con.execute("DELETE FROM docs WHERE rowid IN (SELECT rowid FROM docs WHERE docs MATCH ? "
                                     "AND kind IN ('conversa', 'pesquisa', 'memoria'))", (q,)).rowcount
            _limpar_marcas(con)
            con.commit()
        finally:
            con.close()
    return n


# ------------------------------------------------------------------ retratos (reindexados quando mudam)
def _snapshot_sources() -> dict:
    from modules import anotacoes, desk, ideas, perfil_vivo, reminders, tasks

    perfil_vivo.facts()  # traz o que ainda estiver na memória antiga antes de olhar a data do arquivo

    def mem_docs():  # V9.6.3: a memória é uma só (perfil vivo); a vencida aparece com o aviso
        return [(f["texto"], f["texto"] + (" (venceu: confirmar se ainda vale)" if perfil_vivo.vencida(f) else ""),
                 f.get("criado_em", "")) for f in perfil_vivo.facts()
                if not f.get("privada") and not perfil_vivo.is_credential(f["texto"])]  # essas ficam fora da busca

    def task_docs():
        return [(t.get("texto", ""), t.get("texto", "") + (" (feita)" if t.get("concluida") else ""), t.get("criada_em", "") or "")
                for t in tasks.get_tasks(True)]

    def rem_docs():
        return [(r.get("texto", ""), f"{r.get('texto', '')} — {r.get('data_hora', '')}", r.get("data_hora", "") or "")
                for r in reminders.get_reminders(False)]

    def clip_docs():
        return [(i["texto"][:120], i["texto"], i.get("em", "")) for i in desk.clips().get("itens", [])]

    def nota_docs():  # V9.6.3: as anotações não entravam na busca ("o que eu anotei sobre X" não as achava)
        return [(n.get("assunto") or n["texto"], f"{n.get('assunto') or ''} {n['texto']}".strip(), n.get("em") or n.get("quando", ""))
                for n in anotacoes.listar() if not anotacoes.tem_acesso(n)]

    def ideia_docs():
        return [(i.get("titulo", ""), " ".join(dict.fromkeys([i.get("titulo", ""), i.get("texto", "")])), "") for i in ideas.list_ideas()]

    return {
        "nota": (anotacoes._PATH, nota_docs),
        "ideia": (ideas._PATH, ideia_docs),
        "memoria": (perfil_vivo._PATH, mem_docs),
        "tarefa": (tasks._TASKS_PATH, task_docs),
        "lembrete": (reminders._REMINDERS_PATH, rem_docs),
        "copiado": (desk._CLIP_PATH, clip_docs),
    }


def _stamp(path: Path) -> str:
    try:
        st = path.stat()
        return f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        return "missing"


def refresh() -> int:
    """Reindexa os retratos cujo arquivo mudou desde a última vez. Devolve quantos tipos foram refeitos."""
    changed = 0
    with _lock:
        con = _connect()
        try:
            for kind, (path, fetch) in _snapshot_sources().items():
                # a marca refaz uma vez o índice de antes, que tinha as privadas e as notas com dado de acesso
                stamp = _stamp(path) + {"memoria": ":sem-privada", "nota": ":sem-acesso"}.get(kind, "")
                row = con.execute("SELECT stamp FROM sources WHERE kind = ?", (kind,)).fetchone()
                if row and row[0] == stamp:
                    continue
                try:
                    docs = fetch()
                except Exception:  # noqa: BLE001 - uma fonte quebrada não derruba a busca nas outras
                    log.exception("Memória pesquisável: não consegui ler %s", kind)
                    continue
                con.execute("DELETE FROM docs WHERE kind = ?", (kind,))
                _limpar_marcas(con)
                con.executemany("INSERT INTO docs (kind, title, body, at) VALUES (?, ?, ?, ?)",
                                [(kind, str(t)[:200], str(b)[:4000], str(a)) for t, b, a in docs if str(b).strip()])
                con.execute("INSERT OR REPLACE INTO sources (kind, stamp) VALUES (?, ?)", (kind, stamp))
                changed += 1
            con.commit()
        finally:
            con.close()
    return changed


# ------------------------------------------------------------------ busca
_TOKEN = re.compile(r"[0-9A-Za-zÀ-ÿ]+")
_STOP = {"a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "em", "no", "na", "nos", "nas", "um", "uma",
         "que", "sobre", "pra", "para", "com", "por", "eu", "te", "me", "meu", "minha", "isso", "aquilo"}


def fts_query(text: str, mode: str = "AND") -> str:
    """'viagem pro Rio' -> '"viagem"* AND "rio"*' (prefixo: "viag" acha "viagem"; aspas: nada vira operador)."""
    words = [w.lower() for w in _TOKEN.findall(text or "") if len(w) > 1 and w.lower() not in _STOP]
    return f" {mode} ".join(f'"{w}"*' for w in words[:8])


def search(text: str, limit: int = 8, kinds: Optional[list[str]] = None, todas: bool = False) -> list[dict]:
    """Os documentos que mais combinam com o texto (mais relevantes primeiro). todas=True: só os que têm todas as palavras."""
    try:
        refresh()
    except (sqlite3.Error, OSError):
        log.exception("Memória pesquisável: falha ao atualizar o índice")
    limit = max(1, min(50, int(limit)))
    kinds = [k for k in (kinds or []) if k in KINDS]
    from core import voice_route

    fora = voice_route.is_remote()  # V9.6.3 (mobile): outro aparelho não acha o que só este PC mostra
    if fora:
        permitidos = [k for k in KINDS if k not in SO_PC_KINDS]
        kinds = [k for k in kinds if k in permitidos] if kinds else permitidos
        if not kinds:
            return []
    results: list[dict] = []
    from modules import perfil_vivo, rota_ia

    def esconde(texto: str) -> bool:
        return perfil_vivo.cita_privada(texto) or (fora and rota_ia.tem_dado_pessoal(texto))

    with _lock:
        con = _connect()
        try:
            for mode in ("AND",) if todas else ("AND", "OR"):  # todas as palavras; se nada vier, qualquer uma delas
                q = fts_query(text, mode)
                if not q:
                    return []
                sql = ("SELECT kind, title, snippet(docs, 2, '[', ']', '…', 14), at, title || ' ' || body FROM docs "
                       "WHERE docs MATCH ?" + (f" AND kind IN ({','.join('?' * len(kinds))})" if kinds else "") +
                       (" AND rowid NOT IN (SELECT id FROM so_pc)" if fora else "") +
                       " ORDER BY bm25(docs) LIMIT ?")
                # a conversa em que o senhor contou algo privado também não aparece na busca
                rows = [r for r in con.execute(sql, (q, *kinds, limit + 20)).fetchall() if not esconde(r[4])][:limit]
                if rows:
                    results = [{"kind": k, "label": KIND_LABEL.get(k, k), "title": t, "snippet": s, "at": a} for k, t, s, a, _ in rows]
                    break
        except sqlite3.OperationalError:
            log.exception("Memória pesquisável: consulta inválida (%s)", text)
            return []
        finally:
            con.close()
    return results


def stats() -> dict:
    with _lock:
        con = _connect()
        try:
            rows = con.execute("SELECT kind, count(*) FROM docs GROUP BY kind").fetchall()
        finally:
            con.close()
    return {k: n for k, n in rows}

