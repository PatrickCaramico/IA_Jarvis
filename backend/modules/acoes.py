"""Histórico de ações e desfazer (V9.6.3, camada de confiança, recurso 1).

Antes: o JARVIS só guardava erros e eventos soltos (modules/event_log.py, 200 linhas, sem dizer por quê nem se dava
para voltar atrás). Agora cada ação pedida fica registrada com:
- o que foi feito (título da skill ou a frase atendida pelas funções antigas), quando e por quê (pedido do senhor,
  confirmado com "sim", rotina aprovada ou regra configurada — o contexto ``motivo()``);
- o nível: leitura (registro leve, fora do resumo), ação (cria/edita algo local), externa (envia, publica, apaga em
  lote: só depois do "sim") e irreversível (avisa antes que não tem volta);
- o resultado: sucesso, falha ou parcial (uma ação que falhou nunca aparece como sucesso);
- se dá para desfazer. O desfazer é de verdade: antes da ação, o JARVIS guarda uma foto dos arquivos de dados
  (data/*.json); depois, o que mudou fica numa cópia em data/acoes_desfazer/. "Desfaz a última coisa" devolve os
  arquivos como estavam, desde que ninguém tenha mexido neles depois (senão recusa, para não apagar o que veio depois).
Nada de senha, token ou conteúdo sensível: guarda o nome da ação, parâmetros curtos sem campos de segredo e a frase
cortada. A retenção do histórico é configurável (preferência ``acoes_retencao_dias``).
"""
from __future__ import annotations

import contextvars
import hashlib
import logging
import re
import shutil
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterator, Optional

from config import settings
from core import safe_io
from modules import servicos

log = logging.getLogger("jarvis.acoes")
_PATH = settings.DATA_DIR / "acoes.json"
PASTA = settings.DATA_DIR                     # onde ficam os arquivos que o desfazer protege
SNAP_DIR = settings.DATA_DIR / "acoes_desfazer"
MAX_ENTRADAS = 2000
MAX_DESFAZIVEIS = 40                          # fotos guardadas (as mais antigas deixam de ser desfazíveis)
MAX_ARQUIVO = 400 * 1024
RETENCAO_PADRAO = 30
NIVEIS = ("leitura", "acao", "externa", "irreversivel")
# Arquivos que mudam sozinhos (serviços, caches, telemetria) ou que o próprio histórico usa: fora da foto.
FORA = {"acoes.json", "eventos.json", "tempo_de_tela.json", "health_telemetry.json", "deep_search_usage.json",
        "frases_recentes.json", "gatilhos_avisados.json", "noticias_avisadas.json", "avisos_celular.json",
        "lock_log.json", "ligar_desligar.json", "volume_antes_do_jarvis.json", "timers.json", "jarvis_settings.json",
        "aparelhos.json", "chaves_aparelho.json", "spotify_token.json", "lock_pin.json", "cofre.json",
        "guardiao_dados.json", "olho_avisos.json", "olho_tle.json", "fan_cache.json", "fan_news_cache.json",
        "atencao_fila.json", "piloto_agenda.json", "saude.json", "seguranca.json", "escalacao.json",
        "rotina.json", "rotinas_agenda.json", "rotinas_sugeridas.json",  # V9.6.3: "abre o OBS" conta em rotina.json, e isso o
        # fazia parecer desfazível ("Desfeito, senhor" com o programa aberto)
        "ingles.json",  # V9.6.3: a revisão espaçada; "desfaz" depois de um desafio não apaga o que o senhor praticou
        "humor.json",  # V9.6.3: diário de saúde: apagado é apagado, sem cópia no desfazer
        "gasto_ia.json",  # V9.6.3: o que já foi gasto com IA não se desfaz
        "partida.json",  # V9.6.3: o relógio da partida muda sozinho; marcador e ideia ficam em estudio.json
        "hud.json",  # V9.6.3: só o que a segunda tela mostra; o desfazer não reabriria a janela
        "copiados.json"}  # copiados: muda sozinho e pode ter senha copiada (nunca vai para a cópia do desfazer)
FORA_RX = re.compile(r"(?:_cache|_avisos|_avisados)\.json$")
_SEGREDO = re.compile(r"senha|password|token|segredo|secret|chave|key|pin|codigo|code|cvv|cartao", re.I)
_lock = threading.RLock()
_motivo: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("acoes_motivo", default=None)


# ------------------------------------------------------------------ motivo
@contextmanager
def motivo(texto: str) -> Iterator[None]:
    """Marca o porquê das ações feitas dentro do bloco (ex.: "rotina aprovada: Dormir", "regra: me avisa quando")."""
    tok = _motivo.set(texto)
    try:
        yield
    finally:
        _motivo.reset(tok)


# V9.6.3: quem já registrou a própria ação (a rotina, com todos os passos) avisa quem a chamou para não registrar de novo.
# É um dicionário compartilhado porque a skill roda em outra tarefa, e o valor posto lá não voltaria.
_marca: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar("acoes_marca", default=None)


def vigiar_registro() -> dict:
    m = {"feito": False}
    _marca.set(m)
    return m


def ja_registrei() -> None:
    m = _marca.get()
    if m is not None:
        m["feito"] = True


def motivo_atual() -> Optional[str]:
    return _motivo.get()


def porque(origem: str, frase: str = "") -> str:
    m = motivo_atual()
    if m:
        return m
    if origem == "confirm":
        return "confirmado por você com \"sim\""
    if origem == "llm":
        return "pedido seu (pela conversa)"
    if origem == "api":
        return "pedido seu pela central"
    return "pedido seu"


# ------------------------------------------------------------------ fotos (desfazer)
def _vigiados() -> list[Path]:
    try:
        arquivos = [p for p in PASTA.glob("*.json") if p.is_file()]
    except OSError:
        return []
    da_casa = _da_casa()  # V9.6.3: fica fora da pasta de quem não é o dono, mas o "desfaz" também vale para ela
    if da_casa.is_file() and da_casa not in arquivos:
        arquivos.append(da_casa)
    return [p for p in arquivos if p.name not in FORA and not FORA_RX.search(p.name)]


def _da_casa() -> Path:
    from modules import familia

    return familia._PATH  # noqa: SLF001


def _destino(nome: str) -> Path:
    return _da_casa() if nome == _da_casa().name else PASTA / nome


def foto() -> dict[str, Optional[bytes]]:
    """Conteúdo atual dos arquivos de dados vigiados (antes de uma ação)."""
    from modules import familia

    out: dict[str, Optional[bytes]] = {}
    da_casa = _da_casa()
    for p in _vigiados():
        try:
            if p.stat().st_size <= MAX_ARQUIVO:
                out[p.name] = p.read_bytes()
                if p == da_casa:  # V9.6.3: sem o que alguém escondeu da casa (a cópia fica na pasta de quem agiu)
                    out[p.name] = familia.visao_do_desfazer(out[p.name])
        except OSError:
            continue
    return out


def _h(b: Optional[bytes]) -> Optional[str]:
    return hashlib.sha1(b).hexdigest() if b is not None else None


def mudancas(antes: dict[str, Optional[bytes]]) -> dict[str, dict]:
    """O que mudou desde a foto: {arquivo: {"antes": texto|None, "depois": hash|None}}."""
    agora = foto()
    out: dict[str, dict] = {}
    for nome in set(antes) | set(agora):
        a, d = antes.get(nome), agora.get(nome)
        if nome not in agora and _destino(nome).exists():
            continue  # cresceu além do limite: não dá para comparar, fica fora
        if a != d:
            out[nome] = {"antes": a.decode("utf-8", "surrogateescape") if a is not None else None, "depois": _h(d)}
    return out


# ------------------------------------------------------------------ registro
def _load() -> list[dict]:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        log.exception("Histórico: não consegui ler %s", _PATH.name)
        return []
    return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []


def _save(entradas: list[dict]) -> None:
    safe_io.write_json(_PATH, entradas[-MAX_ENTRADAS:])


def limpar_args(args: Optional[dict]) -> dict:
    """Parâmetros sem segredo e curtos (o histórico nunca guarda senha nem texto longo)."""
    out = {}
    for k, v in (args or {}).items():
        if _SEGREDO.search(str(k)):
            continue
        if isinstance(v, str):
            out[k] = frase_segura(v)[:80]
        elif isinstance(v, (int, float, bool)) or v is None:
            out[k] = v
        elif isinstance(v, list):
            out[k] = [str(x)[:40] for x in v[:6]]
    return out


APAGADA = "(memória apagada a pedido)"


def esquecer_frases(gone: list[dict]) -> None:
    """V9.6.3: a memória apagada também sai das frases e parâmetros do histórico (a ação continua registrada)."""
    from modules import perfil_vivo

    def fala(t) -> bool:
        return any(perfil_vivo.fala_de(f, str(t)) for f in gone)

    with _lock:
        entradas = _load()
        mudou = False
        for e in entradas:
            for campo in ("titulo", "frase", "detalhe"):
                if fala(e.get(campo) or ""):
                    e[campo], mudou = APAGADA, True
            if any(fala(v) for v in (e.get("args") or {}).values()):
                e["args"], mudou = {}, True
        if mudou:
            _save(entradas)


def esquecer_copias(nomes: set[str]) -> None:
    """Joga fora as cópias de desfazer que contêm esses arquivos ("apagar tudo" não deixa cópia para trás)."""
    with _lock:
        entradas = _load()
        for e in entradas:
            if e.get("reversivel") and nomes & set(e.get("arquivos") or []):
                e["reversivel"] = False
        _save(entradas)
        _podar_fotos(entradas)


def _pastas_de_todos() -> list[Path]:
    from modules import profiles

    return [profiles._base(p["id"]) for p in profiles.list_profiles()]  # noqa: SLF001


def esquecer_da_casa(texto: str = "") -> None:
    """V9.6.3: um item da casa virou só de alguém. Quem mexeu na casa antes, em qualquer perfil, tem a frase no histórico e a
    lista na cópia do "desfaz": o texto sai das duas. Sem texto, só apaga as cópias antigas que levavam os escondidos."""
    alvo = _norm(texto)
    casa = _da_casa().name
    with _lock:
        for pasta in _pastas_de_todos():
            arquivo, copias = pasta / _PATH.name, pasta / SNAP_DIR.name
            try:
                entradas = safe_io.read_json(arquivo)
            except FileNotFoundError:
                continue
            except (OSError, ValueError):
                log.exception("Histórico: não consegui limpar %s", arquivo)
                continue
            mudou = False
            for e in entradas if isinstance(entradas, list) else []:
                if casa in (e.get("arquivos") or []) and (e.get("reversivel") or (copias / f"{e.get('id')}.json").exists()):
                    copia = copias / f"{e.get('id')}.json"
                    if alvo or _tem_escondidos(copia, casa):
                        copia.unlink(missing_ok=True)
                        e["reversivel"], mudou = False, True
                if alvo and str(e.get("skill") or "").startswith("familia_"):
                    tudo = " ".join([str(e.get("frase") or ""), str(e.get("detalhe") or ""), *map(str, (e.get("args") or {}).values())])
                    if f" {alvo} " in f" {_norm(tudo)} ":
                        e.update(frase=ITEM_PRIVADO, args={}, detalhe="")
                        mudou = True
            if mudou:
                safe_io.write_json(arquivo, entradas)


ITEM_PRIVADO = "(item que deixou de ser da casa)"


def _tem_escondidos(copia: Path, casa: str) -> bool:
    try:
        return "sem_dono" in str((safe_io.read_json(copia).get(casa) or {}).get("antes") or "")
    except (OSError, ValueError, AttributeError):
        return False


def frase_segura(texto: str) -> str:
    t = re.sub(r"\s+", " ", texto or "").strip()
    from modules import perfil_vivo

    if t and perfil_vivo.recem_apagado(t):
        return APAGADA
    if _SEGREDO.search(t) and re.search(r"\d{4,}", t):
        return "(frase com dado sensível omitida)"
    return t[:120]


def registrar(*, titulo: str, nivel: str, resultado: str, origem: str = "voice", frase: str = "", skill: str = "",
              args: Optional[dict] = None, alteracoes: Optional[dict] = None, detalhe: str = "",
              reversivel: Optional[bool] = None, volta: Optional[list[dict]] = None, resta: str = "") -> str:
    """Grava uma ação. ``alteracoes`` (de mudancas()) torna a ação desfazível. Devolve o id.
    ``volta``: volume, silêncio e foco de antes (protocols.voltar); ``resta``: o que dizer que não voltou ao desfazer."""
    if nivel not in NIVEIS:
        nivel = "acao"
    if resultado not in ("sucesso", "falha", "parcial"):
        resultado = "falha"
    ident = uuid.uuid4().hex[:10]
    alteracoes = alteracoes or {}
    # só o que mexeu nos dados locais volta atrás: mensagem enviada e programa fechado não têm desfazer
    # (a limpeza do e-mail só move: volta com protocols.voltar)
    move = nivel == "externa" and any(v.get("action") == "email" for v in volta or [])
    pode = bool(alteracoes or volta) and (nivel == "acao" or move) and resultado != "falha" and reversivel is not False
    entrada = {"id": ident, "em": datetime.now().isoformat(timespec="seconds"), "titulo": titulo[:80],
               "nivel": nivel, "resultado": resultado, "porque": porque(origem, frase), "frase": frase_segura(frase),
               "skill": skill, "args": limpar_args(args), "arquivos": sorted(alteracoes)[:12],
               "reversivel": pode, "desfeito": False}
    if volta:
        entrada["volta"] = volta
    if resta:
        entrada["resta"] = resta
    if detalhe:
        entrada["detalhe"] = detalhe[:160]
    with _lock:
        if pode:
            try:
                SNAP_DIR.mkdir(parents=True, exist_ok=True)
                safe_io.write_json(SNAP_DIR / f"{ident}.json", alteracoes, indent=None)
            except (OSError, ValueError):
                log.exception("Histórico: não guardei a cópia para desfazer %s", titulo)
                entrada["reversivel"] = False
        entradas = _load()
        entradas.append(entrada)
        try:
            _save(entradas)
        except Exception as exc:
            servicos.anotar("historico", exc)  # V9.6.3: "como você está?" avisa que o histórico parou de gravar
            raise
        servicos.anotar("historico")
        _podar_fotos(entradas)
    m = _marca.get()
    if m is not None:
        m["id"] = ident  # quem pediu fica sabendo qual registro é o dele (a correção "não, X" desfaz só ele)
    return ident


def _podar_fotos(entradas: list[dict]) -> None:
    vivos = [e["id"] for e in entradas if e.get("reversivel") and not e.get("desfeito")][-MAX_DESFAZIVEIS:]
    if not SNAP_DIR.exists():
        return
    for f in SNAP_DIR.glob("*.json"):
        if f.stem not in vivos:
            try:
                f.unlink()
            except OSError:
                log.exception("Histórico: não apaguei a cópia antiga %s", f.name)
    vivos_set = set(vivos)
    mudou = False
    for e in entradas:
        if e.get("reversivel") and not e.get("desfeito") and e["id"] not in vivos_set:
            e["reversivel"] = False
            mudou = True
    if mudou:
        _save(entradas)


# ------------------------------------------------------------------ desfazer
def ultima_desfazivel() -> Optional[dict]:
    for e in reversed(_load()):
        if e.get("reversivel") and not e.get("desfeito") and e.get("resultado") != "falha":
            return e
    return None


def por_id(ident: Optional[str]) -> Optional[dict]:
    return next((e for e in _load() if e.get("id") == ident), None) if ident else None


def _por(nome: str, conteudo: Optional[bytes]) -> None:
    """Grava os bytes exatos (write_text trocaria \\n por \\r\\n no Windows e o hash não bateria)."""
    destino = _destino(nome)
    if destino == _da_casa():
        from modules import familia

        familia.devolver(conteudo.decode("utf-8", "surrogateescape") if conteudo is not None else None)
    elif conteudo is None:
        destino.unlink(missing_ok=True)
    else:
        tmp = destino.with_suffix(destino.suffix + ".tmp")
        tmp.write_bytes(conteudo)
        safe_io.replace_file(tmp, destino)


def copia_para_refazer(ident: str) -> Optional[dict]:
    """V9.6.3: o que a ação deixou, antes de desfazê-la. Se o pedido corrigido não der certo, refazer() devolve tudo."""
    try:
        alteracoes = safe_io.read_json(SNAP_DIR / f"{ident}.json")
    except (OSError, ValueError):
        return None
    atual = foto()
    return {"id": ident, "alteracoes": alteracoes, "arquivos": {n: atual.get(n) for n in alteracoes}}


def refazer(copia: dict) -> bool:
    """O contrário do desfazer. Só mexe se ninguém mudou os arquivos nesse meio tempo."""
    with _lock:
        atual = foto()
        for nome, info in copia["alteracoes"].items():
            antes = info.get("antes")
            if nome != _da_casa().name and _h(atual.get(nome)) != _h(antes.encode("utf-8", "surrogateescape") if antes is not None else None):
                return False
        try:
            for nome, conteudo in copia["arquivos"].items():
                _por(nome, conteudo)
            safe_io.forget_json_cache()
            entradas = _load()
            alvo = next((e for e in entradas if e.get("id") == copia["id"]), None)
            if alvo is not None:
                alvo["desfeito"] = False
                alvo.pop("desfeito_em", None)
                safe_io.write_json(SNAP_DIR / f"{copia['id']}.json", copia["alteracoes"], indent=None)
                _save(entradas)
        except (OSError, ValueError):
            log.exception("Histórico: não consegui refazer %s", copia["id"])
            return False
    return True


def desfazer(ident: Optional[str] = None, anotar: bool = True) -> tuple[bool, str]:
    """Devolve os arquivos ao estado de antes da ação. (ok, fala)."""
    with _lock:
        entradas = _load()
        if not ident:
            ultima = ultima_desfazivel()
            ident = ultima["id"] if ultima else None
        # a entrada da MESMA lista que será gravada (antes, a marca de "desfeito" se perdia numa cópia)
        alvo = next((e for e in entradas if e.get("id") == ident), None) if ident else None
        if alvo is None:
            return False, "Não há nada que eu possa desfazer agora, senhor."
        if alvo.get("desfeito"):
            return False, f"\"{alvo['titulo']}\" já foi desfeito, senhor."
        if not alvo.get("reversivel"):
            return False, f"\"{alvo['titulo']}\" não tem como desfazer, senhor."
        try:
            alteracoes = safe_io.read_json(SNAP_DIR / f"{alvo['id']}.json")
        except (OSError, ValueError):
            log.exception("Histórico: a cópia para desfazer %s sumiu", alvo["id"])
            return False, "Perdi a cópia necessária para desfazer isso, senhor."
        atual = foto()
        for nome, info in alteracoes.items():
            if _h(atual.get(nome)) != info.get("depois"):
                return False, (f"Depois de \"{alvo['titulo']}\", esses dados mudaram de novo, senhor. Desfazer agora "
                               "apagaria o que veio depois; desfaça primeiro as ações mais recentes.")
        for nome, info in alteracoes.items():
            antes = info.get("antes")
            try:
                _por(nome, antes.encode("utf-8", "surrogateescape") if antes is not None else None)
            except (OSError, ValueError):
                log.exception("Histórico: não consegui devolver %s", nome)
                return False, "Não consegui desfazer por completo, senhor. O detalhe ficou no log."
        safe_io.forget_json_cache()
        if alvo.get("volta"):
            from modules import protocols

            if not protocols.voltar(alvo["volta"]):
                return False, "Não consegui desfazer por completo, senhor. O detalhe ficou no log."
        alvo["desfeito"] = True
        alvo["desfeito_em"] = datetime.now().isoformat(timespec="seconds")
        _save(entradas)
        try:
            (SNAP_DIR / f"{alvo['id']}.json").unlink(missing_ok=True)
        except OSError:
            log.exception("Histórico: não apaguei a cópia de %s", alvo["id"])
    if anotar:
        anotar_desfeito(alvo["titulo"])
    return True, f"Desfeito, senhor: {alvo['titulo']}. {alvo.get('resta', '')}".strip()


def anotar_desfeito(titulo: str) -> None:
    registrar(titulo=f"desfazer: {titulo}", nivel="acao", resultado="sucesso", origem="voice", reversivel=False)


# ------------------------------------------------------------------ consulta
def lista(dias: Optional[int] = None, so_erros: bool = False, busca: str = "", com_leitura: bool = True,
          limite: int = 200) -> list[dict]:
    corte = (datetime.now() - timedelta(days=dias)).isoformat() if dias else ""
    q = _norm(busca)
    out = []
    for e in reversed(_load()):
        if corte and e.get("em", "") < corte:
            continue
        if so_erros and e.get("resultado") == "sucesso":
            continue
        if not com_leitura and e.get("nivel") == "leitura":
            continue
        if q and q not in _norm(f"{e.get('titulo', '')} {e.get('frase', '')} {e.get('porque', '')}"):
            continue
        out.append(e)
        if len(out) >= limite:
            break
    return out


def hoje(com_leitura: bool = False) -> list[dict]:
    dia = datetime.now().date().isoformat()
    return [e for e in lista(dias=2, com_leitura=com_leitura) if e.get("em", "").startswith(dia)]


def _norm(t: str) -> str:
    from modules.quick_replies import _norm as n

    return n(t or "")


def retencao() -> int:
    try:
        from modules import prefs

        v = int(prefs.get_all().get("acoes_retencao_dias") or RETENCAO_PADRAO)
    except Exception:  # noqa: BLE001
        v = RETENCAO_PADRAO
    return max(1, min(v, 365))


def podar(agora: Optional[datetime] = None) -> int:
    """Apaga o histórico mais velho que a retenção. Devolve quantas entradas saíram."""
    corte = ((agora or datetime.now()) - timedelta(days=retencao())).isoformat()
    with _lock:
        entradas = _load()
        ficam = [e for e in entradas if e.get("em", "") >= corte]
        if len(ficam) != len(entradas):
            _save(ficam)
            _podar_fotos(ficam)
        return len(entradas) - len(ficam)


def apagar_tudo() -> None:
    with _lock:
        _save([])
        if SNAP_DIR.exists():
            shutil.rmtree(SNAP_DIR, ignore_errors=True)


# ------------------------------------------------------------------ nível das funções antigas
_VERBO_ACAO = re.compile(r"\b(?:abre|abra|abrir|fecha|feche|toca|toque|tocar|liga|ligue|desliga|desligue|aumenta|"
                         r"diminui|abaixa|baixa|sobe|manda|mande|envia|envie|apaga|apague|remove|tira|coloca|adiciona|"
                         r"anota|marca|cria|lembra|lembre|pausa|para|pula|volume|bloqueia|minimiza|maximiza)\b")
_FALHOU = re.compile(r"^(?:nao\s+consegui|nao\s+encontrei|nao\s+achei|erro|falhou|houve\s+um\s+problema)")


def resultado_da_fala(texto: str) -> str:
    return "falha" if _FALHOU.search(_norm(texto)) else "sucesso"


def nivel_da_frase(frase: str, alteracoes: dict) -> str:
    if alteracoes:
        return "acao"
    return "acao" if _VERBO_ACAO.search(_norm(frase)) else "leitura"


def tempo_curto(iso: str) -> str:
    t = datetime.fromisoformat(iso)
    return f"{t.hour}h{t.minute:02d}" if t.minute else f"{t.hour}h"

