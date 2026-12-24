"""Guardião da caixa de entrada (V9.6.3): separa o que importa do ruído e limpa em lote só o que foi mostrado na prévia.

Usa a mesma conexão da triagem do briefing (modules/email_triage.py, IMAP). Lê só cabeçalhos, sem marcar como lido.
- Importante: conta, prazo, segurança, entrega e pessoa de verdade. Ruído: promoções, vagas, newsletters e notificações.
- Na dúvida, é pessoa. Conta, segurança, entrega e pessoa NUNCA entram numa limpeza, nem com regra do remetente.
- Limpar é mover (arquivo ou lixeira), nunca apagar de vez: "desfaz a última limpeza" traz de volta.
- O conteúdo é de terceiros: vai para a tela, não para a memória, o log, o histórico nem a IA.
"""
from __future__ import annotations

import email
import imaplib
import logging
import re
import threading
from collections import Counter
from datetime import datetime, timedelta
from email.utils import parseaddr, parsedate_to_datetime
from typing import Any, Iterable, Optional

from config import settings
from core import safe_io
from modules import email_triage

log = logging.getLogger("jarvis.caixa_entrada")
_PATH = settings.DATA_DIR / "caixa_regras.json"  # regras e horário: o "desfaz" alcança
_ESTADO = settings.DATA_DIR / "caixa_avisos.json"  # o que já foi avisado: muda sozinho, fora do desfazer
DIAS_LIMPEZA, MAX_LIMPEZA, MAX_LEITURA, LOTE = 30, 200, 600, 50
MAX_NOVOS = 3000  # por conferência; o que passar fica para a próxima, sem se perder
HORA_PADRAO = "18:00"
LIMPEZAS_PARA_SUGERIR, NAO_REPETE_DIAS = 3, 60

IMPORTANTES = {"conta": "conta", "prazo": "prazo", "seguranca": "segurança", "entrega": "entrega", "pessoa": "pessoa"}
RUIDO = {"promocoes": "promoções", "vagas": "vagas", "newsletters": "newsletters", "notificacoes": "notificações de aplicativos"}
INTERROMPEM = ("seguranca", "conta", "prazo")
REGRAS = {"sempre": "sempre avisar", "resumo": "só no resumo", "ruido": "ruído"}

_SEGURANCA = re.compile(
    r"\b(?:senhas?|password|verificacao|verification|login|sign[\s-]?in|autenticacao|suspeit\w+|codigo\s+de\s+(?:acesso|seguranca|"
    r"confirmacao)|(?:alerta|aviso)s?\s+de\s+seguranca|security|(?:novo|confirme\s+o|tentativa\s+de)\s+acesso|novo\s+dispositivo|"
    r"conta\s+(?:bloqueada|invadida|suspensa))\b")
_CONTA = re.compile(r"\b(?:faturas?|boletos?|pagamentos?|cobranca|vencimento|nota\s+fiscal|nf-?e|pix|comprovante|debito|invoice|"
                    r"payment|receipt|recibo|mensalidade|renovacao)\b")
_ENTREGA = re.compile(r"\b(?:saiu\s+para\s+entrega|encomenda|rastre\w+|(?:seu|sua)\s+(?:pedido|entrega|pacote|compra)|pedido\s+"
                      r"(?:enviado|entregue|confirmado|a\s+caminho|n[o\W]?\s*\d+)|foi\s+entregue|shipped|delivered)\b")
_PRAZO = re.compile(r"\b(?:prazo|vence|expira\w*|ultimo\s+dia|ate\s+(?:hoje|amanha)|audiencia|deadline|urgente|"
                    r"(?:confirme|confirmar)\s+(?:sua\s+)?(?:presenca|consulta))\b")
_PROMO = re.compile(r"\b(?:promo\w*|ofertas?|descontos?|cupom|cupons|liquidacao|black\s+friday|frete\s+gratis|cashback|sale|"
                    r"imperdivel|aproveite|\d+\s?off)\b|\d+\s?%")
_VAGAS = re.compile(r"\b(?:vagas?|jobs?|recrutamento|candidat\w+|gupy|indeed|catho|infojobs|glassdoor)\b")
_ROBO = re.compile(r"(?:no-?_?\.?reply|nao-?_?responda|donotreply|notifica|notification|mailer|newsletter|marketing|news@|alert)")
_APPS = re.compile(r"@(?:.*\.)?(?:facebookmail|instagram|linkedin|twitter|x|youtube|tiktok|pinterest|discord|reddit|twitch|github)\.")

# a identificação vai numa busca do servidor: só a comum, sem espaço, aspas nem caractere de controle
_MID = re.compile(r"<[!#-\[\]-~]+>")
ERROS = (imaplib.IMAP4.error, OSError)

_lock = threading.RLock()
_nomes: dict[str, str] = {}  # endereço -> nome, dos últimos lidos (só na memória do programa)
_citados: list[str] = []  # remetentes da última resposta ou aviso: "esse remetente"


# ------------------------------------------------------------------ regras e estado
def _ler(path) -> dict[str, Any]:
    try:
        data = safe_io.read_json(path)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.exception("Caixa de entrada: não consegui ler %s", path.name)
        return {}
    return data if isinstance(data, dict) else {}


def regras() -> dict[str, dict]:
    r = _ler(_PATH).get("regras")
    return {k: v for k, v in r.items() if isinstance(v, dict) and v.get("regra") in REGRAS} if isinstance(r, dict) else {}


def salvar_regra(addr: str, nome: str, regra: str) -> None:
    with _lock:
        data = {**_ler(_PATH), "regras": regras()}
        if regra:
            data["regras"][addr] = {"regra": regra, "nome": nome[:40]}
        else:
            data["regras"].pop(addr, None)
        safe_io.write_json(_PATH, data)


def hora_do_resumo() -> str:
    """ "18:00", ou "" se o senhor desligou o resumo."""
    return str(_ler(_PATH).get("hora", HORA_PADRAO) or "")


def definir_hora(hora: str) -> None:
    with _lock:
        safe_io.write_json(_PATH, {**_ler(_PATH), "hora": hora})


def estado() -> dict[str, Any]:
    return _ler(_ESTADO)


def anotar_estado(**muda: Any) -> None:
    with _lock:
        safe_io.write_json(_ESTADO, {**estado(), **muda})


# ------------------------------------------------------------------ classificação (pura)
def classificar(m: dict, regra: str = "") -> dict[str, Any]:
    """{grupo, protegido}. protegido = nunca entra em limpeza. Só o que é claramente automático pode ser ruído."""
    texto = email_triage._norm(f"{m.get('assunto', '')} {m.get('de', '')}")  # noqa: SLF001
    addr = m.get("addr", "").lower()
    robo = bool(m.get("lista") or m.get("auto") or _ROBO.search(addr) or _APPS.search(addr))
    serio = next((g for g, rx in (("seguranca", _SEGURANCA), ("conta", _CONTA), ("entrega", _ENTREGA)) if rx.search(texto)), "")
    promo = bool(_PROMO.search(texto))
    if serio and not (promo and robo):
        return {"grupo": serio, "protegido": True}
    # prazo vem antes de promoção e vaga ("prazo final da candidatura", "último dia: 50% off"): antes virava ruído
    if robo and _PRAZO.search(texto) and regra != "ruido":
        return {"grupo": "prazo", "protegido": True, **({"promo": True} if promo else {})}
    if not robo:
        return {"grupo": "prazo" if _PRAZO.search(texto) else "pessoa", "protegido": True}
    if promo:
        grupo = "promocoes"
    elif _VAGAS.search(texto) or _VAGAS.search(addr):
        grupo = "vagas"
    elif m.get("lista") and not _APPS.search(addr):
        grupo = "newsletters"
    else:
        grupo = "notificacoes"
    return {"grupo": grupo, "protegido": bool(serio)}  # "50% na fatura": é promoção, mas não arrisco limpar


def importante(m: dict) -> bool:
    if m["regra"] == "sempre":
        return True
    return m["grupo"] in IMPORTANTES and m["regra"] != "ruido"


def interrompe(m: dict) -> bool:
    """Só conta, prazo e segurança (ou o remetente que o senhor mandou sempre avisar). O resto espera o resumo, e também
    o prazo de uma promoção: é importante e fica fora da limpeza, mas não vale um aviso em voz."""
    return m["regra"] == "sempre" or (m["grupo"] in INTERROMPEM and not m["regra"] and not m.get("promo"))


# ------------------------------------------------------------------ leitura
_CAMPOS = "(UID FLAGS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID LIST-UNSUBSCRIBE LIST-ID PRECEDENCE AUTO-SUBMITTED)])"


def _uids(conn, *criterio: str) -> list[bytes]:
    status, data = conn.uid("SEARCH", None, *criterio)
    if status != "OK":
        raise imaplib.IMAP4.error("busca recusada")
    return data[0].split() if data and data[0] else []


def _desde(quando: datetime) -> str:
    meses = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")  # não depende do idioma do PC
    return f"{quando.day:02d}-{meses[quando.month - 1]}-{quando.year}"


def _cabecalhos(conn, uids: list[bytes], campos: str) -> Iterable[tuple[bytes, Any]]:
    from modules import consumo

    for i in range(0, len(uids), LOTE):
        consumo.batida()  # V9.6.3: caixa grande andando não é caixa travada
        status, rows = conn.uid("FETCH", b",".join(uids[i:i + LOTE]), campos)
        if status != "OK":
            raise imaplib.IMAP4.error("leitura recusada")
        for row in rows:
            if isinstance(row, tuple):
                yield row[0], email.message_from_bytes(row[1])


def _validade(conn) -> str:
    _, v = conn.response("UIDVALIDITY")
    return v[0].decode() if v and v[0] else ""


def _quando(texto: str) -> float:
    try:
        return parsedate_to_datetime(texto).timestamp()
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _limpo(texto: str, limite: int) -> str:
    """Texto de terceiros pronto para mostrar: sem quebras nem caracteres de controle."""
    return re.sub(r"\s+", " ", "".join(c if c.isprintable() else " " for c in texto)).strip()[:limite]


class Lidos(list):
    """Os e-mails lidos e quantos ficaram sem ler pelo limite (antes sumiam sem ninguém dizer)."""

    sobra = 0


def _ler_caixa(conn, *criterio: str) -> Lidos:
    uids = _uids(conn, *criterio)
    out = _montar(conn, uids[-MAX_LEITURA:])
    out.sobra = max(0, len(uids) - MAX_LEITURA)
    return out


def _montar(conn, uids: list[bytes]) -> Lidos:
    regra_de = regras()
    out = []
    for info, h in _cabecalhos(conn, uids, _CAMPOS):
        uid = re.search(rb"UID (\d+)", info)
        if not uid:
            continue
        addr = parseaddr(email_triage._decode(h.get("From", "")))[1].lower()  # noqa: SLF001
        m = {"uid": int(uid.group(1)), "addr": addr, "de": _limpo(email_triage._sender_name(h.get("From", "")), 40),  # noqa: SLF001
             "assunto": _limpo(email_triage._decode(h.get("Subject", "")), 110) or "(sem assunto)",  # noqa: SLF001
             "ts": _quando(h.get("Date", "")), "mid": (h.get("Message-ID") or "").strip(), "lido": b"\\Seen" in info,
             "lista": bool(h.get("List-Unsubscribe") or h.get("List-Id") or (h.get("Precedence") or "").lower() in ("bulk", "list")),
             "auto": (h.get("Auto-Submitted") or "no").lower() != "no"}
        m["regra"] = (regra_de.get(addr) or {}).get("regra", "")
        m.update(classificar(m, m["regra"]))
        _nomes[addr] = m["de"]
        out.append(m)
    return Lidos(sorted(out, key=lambda m: m["ts"] or m["uid"], reverse=True))


def ler(dias: float = 1, so_nao_lidos: bool = False) -> Lidos:
    with email_triage.conectar() as conn:
        conn.select("INBOX", readonly=True)
        crit = ["SINCE", _desde(datetime.now() - timedelta(days=dias))] + (["UNSEEN"] if so_nao_lidos else [])
        return _ler_caixa(conn, *crit)


def novos() -> list[dict]:
    """Os que chegaram depois da última conferência (a primeira vez só marca de onde começar). Chame ``vistos`` depois
    de avisar, para um aviso que falhou não se perder."""
    est = estado()
    with email_triage.conectar() as conn:
        conn.select("INBOX", readonly=True)
        validade = _validade(conn)
        if est.get("validade") != validade:  # primeira vez, ou caixa refeita pelo servidor
            todos = _uids(conn, "ALL")
            anotar_estado(validade=validade, ultimo=int(todos[-1]) if todos else 0, celular=0)
            return []
        ultimo = int(est.get("ultimo") or 0)
        # "N:*" sempre devolve ao menos o último, mesmo que ele seja mais antigo que N
        # dos mais antigos para os novos: o que não couber fica depois do marcador e entra na próxima. Antes lia só os 600
        # mais novos e o marcador pulava o resto (um alerta de segurança no meio de um lote grande se perdia)
        return _montar(conn, [u for u in _uids(conn, "UID", f"{ultimo + 1}:*") if int(u) > ultimo][:MAX_NOVOS])


def anotar_importantes(msgs: list[dict]) -> None:
    """V9.6.3: hora de chegada dos importantes, para o "enquanto o senhor esteve fora" contar e-mail sem abrir a internet.
    Só o número e a hora: sem remetente nem assunto."""
    antes = {int(i["uid"]): i for i in estado().get("importantes") or []}
    novos_ = {int(m["uid"]): {"uid": int(m["uid"]), "ts": float(m.get("ts") or 0)} for m in msgs if int(m["uid"]) not in antes}
    if novos_:
        anotar_estado(importantes=sorted({**antes, **novos_}.values(), key=lambda i: i["uid"])[-40:])


def vistos(msgs: list[dict]) -> None:
    if msgs:
        anotar_estado(ultimo=max(m["uid"] for m in msgs))


# ------------------------------------------------------------------ remetentes
def citar(msgs: list[dict]) -> None:
    _citados[:] = list(dict.fromkeys(m["addr"] for m in msgs if m["addr"]))


def achar_remetente(nome: str = "") -> list[tuple[str, str]]:
    """[(endereço, nome)]: os que casam com o nome dito ou, sem nome, os da última resposta."""
    if not nome:
        return [(a, _nomes.get(a, a)) for a in _citados]
    alvo = email_triage._norm(nome).strip()  # noqa: SLF001
    conhecidos = {**{a: r.get("nome", a) for a, r in regras().items()}, **_nomes}
    exatos = [(a, n) for a, n in conhecidos.items() if email_triage._norm(n) == alvo]  # noqa: SLF001
    return exatos or [(a, n) for a, n in conhecidos.items()
                      if re.search(rf"\b{re.escape(alvo)}\b", email_triage._norm(f"{n} {a}"))]  # noqa: SLF001


def anotar_limpeza(msgs: list[dict]) -> Optional[tuple[str, str]]:
    """Conta em quantas limpezas cada remetente entrou. Devolve um (sem regra) que já dá para sugerir como ruído."""
    est = estado()
    vezes = {k: int(v) for k, v in (est.get("limpezas") or {}).items()}
    for a in {m["addr"] for m in msgs if m["addr"]}:
        vezes[a] = vezes.get(a, 0) + 1
    vezes = dict(sorted(vezes.items(), key=lambda x: -x[1])[:300])
    anotar_estado(limpezas=vezes)
    corte = (datetime.now() - timedelta(days=NAO_REPETE_DIAS)).isoformat()
    ja, com_regra = est.get("sugeridos") or {}, regras()
    return next(((a, _nomes.get(a, a)) for a, n in vezes.items()
                 if n >= LIMPEZAS_PARA_SUGERIR and a not in com_regra and str(ja.get(a, "")) < corte), None)


def marcar_sugerido(addr: str) -> None:
    anotar_estado(sugeridos={**(estado().get("sugeridos") or {}), addr: datetime.now().isoformat(timespec="seconds")})


# ------------------------------------------------------------------ limpeza
def montar_limpeza(grupo: str) -> dict[str, Any]:
    """O conjunto exato: {itens, fora: {motivo: quantos}, validade, sobra}. grupo = um do RUIDO ou "ruido" (todos).
    sobra: os mais antigos do período que não foram lidos."""
    with email_triage.conectar() as conn:
        conn.select("INBOX", readonly=True)
        validade = _validade(conn)
        msgs = _ler_caixa(conn, "SINCE", _desde(datetime.now() - timedelta(days=DIAS_LIMPEZA)))
    alvo = [m for m in msgs if m["grupo"] in RUIDO and grupo in ("ruido", m["grupo"])]
    fora: dict[str, int] = {}
    itens = []
    for m in alvo:
        motivo = ("parece conta, segurança ou entrega" if m["protegido"] else "remetente que sempre avisa" if m["regra"] == "sempre"
                  else "sem identificação, não daria para desfazer" if not _MID.fullmatch(m["mid"]) else
                  f"passou do limite de {MAX_LIMPEZA}" if len(itens) >= MAX_LIMPEZA else "")
        if motivo:
            fora[motivo] = fora.get(motivo, 0) + 1
        else:
            itens.append(m)
    return {"grupo": grupo, "itens": itens, "fora": fora, "validade": validade, "sobra": msgs.sobra}


def _pasta(conn, acao: str) -> Optional[tuple[str, bool]]:
    """(nome da pasta entre aspas, é a "Todos os e-mails" do Gmail?) pelo papel da pasta, que não depende do idioma."""
    status, linhas = conn.list()
    achadas: dict[str, str] = {}
    for ln in linhas if status == "OK" else []:
        m = re.match(rb'\((?P<f>[^)]*)\)\s+(?:"[^"]*"|NIL)\s+(?P<n>.+)$', ln) if isinstance(ln, bytes) else None
        if m:
            nome = m.group("n").decode("ascii", "replace").strip()
            for f in m.group("f").decode("ascii", "replace").lower().split():
                achadas.setdefault(f, nome if nome.startswith('"') else f'"{nome}"')
    if acao == "apagar":
        return (achadas["\\trash"], False) if "\\trash" in achadas else None
    if "\\archive" in achadas:
        return achadas["\\archive"], False
    return (achadas["\\all"], True) if "\\all" in achadas else None


def _mover(conn, uids: list[bytes], destino: str) -> None:
    """Move sem nunca apagar de vez o que não é do conjunto (um EXPUNGE comum levaria outros marcados)."""
    alvo = b",".join(uids)
    if "MOVE" in conn.capabilities:
        status, _ = conn.uid("MOVE", alvo, destino)
    elif "UIDPLUS" in conn.capabilities:
        status, _ = conn.uid("COPY", alvo, destino)
        if status == "OK":
            _tirar_da_caixa(conn, [int(u) for u in uids])
    else:
        raise SemComoMover
    if status != "OK":
        raise imaplib.IMAP4.error("o servidor recusou mover")


class SemComoMover(Exception):
    """O servidor de e-mail não tem a pasta ou o comando para mover com segurança."""


def _mids(conn, uids: list[bytes]) -> dict[int, str]:
    """{número: Message-ID}. Pelo número, porque duas cópias do mesmo e-mail têm o mesmo Message-ID."""
    out = {}
    for info, h in _cabecalhos(conn, uids, "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])"):
        uid = re.search(rb"UID (\d+)", info)
        if uid:
            out[int(uid.group(1))] = (h.get("Message-ID") or "").strip()
    return out


def _marco(conn, pasta: str) -> dict[str, str]:
    """O próximo número da pasta antes de mover: o que tiver um número daí para a frente foi esta limpeza que pôs lá."""
    status, linhas = conn.status(pasta, "(UIDNEXT UIDVALIDITY)")
    texto = b" ".join(x for x in linhas or [] if isinstance(x, bytes)).decode("ascii", "replace") if status == "OK" else ""
    return {k: (re.search(rf"{k} (\d+)", texto) or [None, ""])[1] for k in ("UIDNEXT", "UIDVALIDITY")}


def _na_pasta(conn, mids: Iterable[str], a_partir: int = 0) -> dict[str, list[int]]:
    """Onde está cada e-mail na pasta aberta, procurando pelo Message-ID (a data do cabeçalho é de quem enviou e mente)."""
    from modules import consumo

    out: dict[str, list[int]] = {}
    for mid in dict.fromkeys(mids):
        consumo.batida()
        if not _MID.fullmatch(mid):
            continue
        achados = [u for u in _uids(conn, "HEADER", "MESSAGE-ID", f'"{mid}"') if int(u) >= a_partir]
        exatos = sorted(u for u, x in _mids(conn, achados).items() if x == mid) if achados else []  # a busca é por pedaço
        if exatos:
            out[mid] = exatos
    return out


def _tirar_da_caixa(conn, uids: list[int]) -> None:
    alvo = ",".join(map(str, uids)).encode()
    for cmd, *args in (("STORE", alvo, "+FLAGS.SILENT", r"(\Deleted)"), ("EXPUNGE", alvo)):
        status, _ = conn.uid(cmd, *args)
        if status != "OK":
            raise imaplib.IMAP4.error("o servidor recusou mover")


def _reconciliar(lote: list[dict], destino: str, a_partir: int, validade: str) -> tuple[list[dict], list[dict]]:
    """A conexão caiu ou o servidor recusou no meio de um lote: o que aconteceu de fato? (movidos, sem saber).

    Abre outra conexão e olha as duas pastas. Quem saiu da caixa e está no destino foi movido. Quem ficou nas duas (copiou e
    não tirou) é terminado aqui, para não virar cópia dobrada quando o senhor pedir de novo."""
    try:
        with email_triage.conectar() as conn:
            if conn.select(destino, readonly=True)[0] != "OK":
                return [], lote
            la = _na_pasta(conn, [m["mid"] for m in lote], a_partir)
            conn.select("INBOX")
            if _validade(conn) != validade:
                return [], lote
            aqui = _mids(conn, [str(m["uid"]).encode() for m in lote])
            ficou = [m for m in lote if aqui.get(m["uid"]) == m["mid"]]
            movidos = [m for m in lote if m not in ficou and m["mid"] in la]
            # só tira da caixa com a cópia desta limpeza confirmada no destino, uma cópia para cada
            sobram = {mid: len(us) - sum(1 for m in movidos if m["mid"] == mid) for mid, us in la.items()}
            dobrados = []
            for m in ficou:
                if a_partir and sobram.get(m["mid"], 0) > 0:
                    sobram[m["mid"]] -= 1
                    dobrados.append(m)
            if dobrados:
                try:
                    _tirar_da_caixa(conn, [m["uid"] for m in dobrados])
                except ERROS:
                    return movidos, dobrados
            return movidos + dobrados, []
    except ERROS as exc:
        log.warning("Caixa de entrada: não consegui conferir o que foi movido (%s)", type(exc).__name__)
        return [], lote


def _terminar_pendentes(itens: list[dict]) -> list[dict]:
    """Uma limpeza anterior caiu sem dar para conferir: antes de mover de novo, vê se estes já têm cópia no destino."""
    p = estado().get("pendente") or {}
    alvo = [m for m in itens if m["mid"] in (p.get("mids") or [])]
    if not alvo:
        return []
    movidos, duvida = _reconciliar(alvo, p["pasta"], int(p.get("a_partir") or 0), str(p.get("validade") or ""))
    if duvida:
        raise imaplib.IMAP4.error("a limpeza anterior ainda não pôde ser conferida")
    anotar_estado(pendente=None)
    return movidos


def limpar(plano: dict[str, Any], acao: str) -> dict[str, Any]:
    """Move exatamente os e-mails da prévia. {feitos, movidos, duvida, volta}: o que chegou depois não entra; o que já saiu
    não conta; duvida = quantos não deu para conferir depois de uma queda."""
    itens = plano["itens"]
    duvida: list[dict] = []
    movidos = _terminar_pendentes(itens)
    prontos = {m["uid"] for m in movidos}
    with email_triage.conectar() as conn:
        destino = _pasta(conn, acao)
        if not destino:
            raise SemComoMover
        marco = {} if destino[1] else _marco(conn, destino[0])  # no "Todos os e-mails" do Gmail a mensagem já estava lá
        a_partir = int(marco.get("UIDNEXT") or 0)
        conn.select("INBOX")
        if _validade(conn) != plano["validade"]:
            raise imaplib.IMAP4.error("a caixa foi refeita pelo servidor")
        agora = _mids(conn, [str(m["uid"]).encode() for m in itens if m["uid"] not in prontos])
        for i in range(0, len(itens), LOTE):
            lote = [m for m in itens[i:i + LOTE] if agora.get(m["uid"]) == m["mid"]]
            if not lote:
                continue
            try:
                _mover(conn, [str(m["uid"]).encode() for m in lote], destino[0])
            except ERROS as exc:
                certos, duvida = _reconciliar(lote, destino[0], a_partir, plano["validade"])
                movidos += certos
                if not movidos and not duvida:
                    raise
                log.warning("Caixa de entrada: a limpeza parou no meio (%d de %d, %s)", len(movidos), len(itens), type(exc).__name__)
                break
            movidos += lote
    if duvida:
        anotar_estado(pendente={"pasta": destino[0], "a_partir": a_partir, "validade": plano["validade"], "mids": [m["mid"] for m in duvida]})
    volta = {"action": "email", "pasta": destino[0], "copia": destino[1], "mids": [m["mid"] for m in movidos],
             "talvez": [m["mid"] for m in duvida], "a_partir": 0 if prontos else a_partir, "validade": marco.get("UIDVALIDITY", "")}
    return {"feitos": len(movidos), "movidos": movidos, "duvida": len(duvida), "volta": volta}


def devolver(item: dict[str, Any]) -> bool:
    """Desfaz uma limpeza: traz de volta para a caixa os que ainda estão na pasta. True = voltaram todos."""
    with email_triage.conectar() as conn:
        status, _ = conn.select(item["pasta"])
        if status != "OK":
            raise imaplib.IMAP4.error("pasta não encontrada")
        a_partir = int(item.get("a_partir") or 0) if _validade(conn) == item.get("validade") else 0
        quantos = Counter([*item["mids"], *(item.get("talvez") or [])])
        la = _na_pasta(conn, quantos, a_partir)
        # sem o marco, os números mais altos são os que chegaram por último (os desta limpeza); com ele, os primeiros
        escolhe = {x: (us[:quantos[x]] if a_partir else us[-quantos[x]:]) for x, us in la.items()}
        uids = [str(u).encode() for us in escolhe.values() for u in us]
        for i in range(0, len(uids), LOTE):
            if item.get("copia"):  # Gmail: pôr de volta na caixa é ganhar a etiqueta; mover tiraria do "Todos os e-mails"
                status, _ = conn.uid("COPY", b",".join(uids[i:i + LOTE]), '"INBOX"')
                if status != "OK":
                    raise imaplib.IMAP4.error("o servidor recusou devolver")
            else:
                _mover(conn, uids[i:i + LOTE], '"INBOX"')
    certos = Counter(item["mids"])
    return all(len(escolhe.get(x, [])) >= (1 if item.get("copia") else n) for x, n in certos.items())


def reset_for_tests() -> None:
    _nomes.clear()
    _citados.clear()
