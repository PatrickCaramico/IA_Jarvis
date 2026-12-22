"""Roteador de IA (V9.6.3): escolhe a rota de cada pedido, conta o gasto e sabe dizer por quê.

Rotas:
- rapida: a IA escolhida em Configurações, Cérebro (no PC do senhor, o Gemini gratuito). É o padrão de tudo.
- caprichada: o Claude, pago por uso. Só entra quando o senhor pede ("usa o modo caprichado nisso").
- privada: pedido com saúde, dinheiro, família ou memória privada vai só para o Claude. Se ele não responder, o JARVIS
  avisa: nunca manda para outra IA. E o que é privado sai do histórico e do perfil que acompanham os outros pedidos.
Comando simples, timer, lista e confirmação nem chegam aqui: quem resolve são as habilidades, no próprio PC.

A rota não muda permissão nenhuma: ação crítica continua pedindo o "sim" no executor das habilidades.
O gasto é uma estimativa pelos tokens que o Claude informa e pelo preço de tabela. Nada do texto do pedido é gravado.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from config import settings
from core import safe_io
from modules.quick_replies import _norm

log = logging.getLogger("jarvis.rota_ia")
_PATH = settings.DATA_DIR / "gasto_ia.json"
_lock = threading.RLock()

TETO_PADRAO = 20.0       # reais por mês (decisão do senhor)
AVISO_EM = 0.8
CAMBIO_RESERVA = 6.0     # reais por dólar quando a cotação nunca foi lida: de propósito um pouco alto
VALE_S = 600             # "usa o modo caprichado nisso" refaz o último pedido por esse tempo
PROXIMO_S = 300          # "responde rápido" sozinho vale para o próximo pedido, por esse tempo
NOMES = {"gemini": "Gemini", "anthropic": "Claude", "openai": "ChatGPT", "groq": "Groq"}
CONTINUA = "Timers, listas, lembretes, músicas e os comandos do PC continuam funcionando."

# US$ por milhão de tokens (entrada, saída), da tabela oficial em 22/12/2026. Modelo desconhecido usa o mais caro.
PRECOS: tuple[tuple[str, tuple[float, float]], ...] = (
    (r"fable-5-2|mythos-5-2", (8, 40)), (r"fable|mythos", (10, 50)), (r"opus-5-[56]", (4, 20)), (r"opus", (5, 25)),
    (r"sonnet-5", (2, 10)), (r"sonnet", (3, 15)), (r"haiku-5-5", (0.5, 2.5)), (r"haiku", (1, 5)),
)
PRECO_DESCONHECIDO = (10.0, 50.0)


# ------------------------------------------------------------------ o que é privado
_EU = re.compile(r"\b(?:eu|meu|minha|meus|minhas|nosso|nossa|nossos|nossas|estou|to|tenho|tomo|tomei|sinto|sentindo|fui|gastei|"
                 r"devo|ganho|recebo|preciso|mim|comigo|sou|estamos|temos)\b")
_SAUDE = (r"doencas?|doente|dor|dores|febre|remedios?|medicamentos?|medic[oa]s?|psicolog\w*|psiquiatr\w*|terapia|exames?|"
          r"diagnostic\w*|tratamento|gravid\w*|menstru\w*|alergi\w*|pressao|diabet\w*|cancer|depress\w*|ansiedade|cirurgia|"
          r"sintomas?|insonia|gripe|enjoo|saude|humor")
_DINHEIRO = (r"salarios?|dividas?|emprestimos?|financiamento|invest(?:i|imento|imentos|ir)|renda|patrimonio|contas|"
             r"conta (?:de|do|da|no) (?:luz|agua|gas|internet|telefone|celular|banco|casa)|faturas?|cartao|boletos?|extrato|"
             r"saldo|aluguel|pix|gastei|gastos?|impostos?|dinheiro|economias")
_PARENTE = (r"mae|pai|pais|esposa|esposo|marido|mulher|namorad[oa]|noiv[oa]|filh[oa]s?|irma|irmao|irmaos|irmas|avo|avos|ti[oa]s?|"
            r"prim[oa]s?|sogr[oa]|cunhad[oa]|net[oa]s?|sobrinh[oa]s?|familia|enteado|enteada")
_ASSUNTO = re.compile(rf"\b(?:{_SAUDE}|{_DINHEIRO})\b")
_FAMILIA = re.compile(rf"\b(?:meu|minha|meus|minhas|nosso|nossa|nossos|nossas)\s+(?:\w+\s+)?(?:{_PARENTE})\b")
_FAMILIA_SOLTA = re.compile(rf"\b(?:{_PARENTE})\b")
_VALOR = re.compile(r"r\$\s*\d", re.I)
_EMERGENCIA = re.compile(r"\b(?:dor no peito|falta de ar|nao consigo respirar|desmai\w+|infarto|avc|convuls\w+|overdose|"
                         r"sangrando muito|socorro|emergencia|me matar|suicid\w+)\b")


def _nomes_da_casa() -> list[str]:
    try:
        from modules import profiles

        nomes = [_norm(str(p.get("name") or "")).split() for p in profiles.list_profiles() if not p.get("is_owner")]
        return [n[0] for n in nomes if n and len(n[0]) >= 3]
    except Exception:  # noqa: BLE001 - sem a lista, valem as outras regras
        log.exception("Roteador: não li os nomes da casa")
        return []


def _cita_memoria_privada(texto: str) -> bool:
    from modules import perfil_vivo

    return any(f.get("privada") and perfil_vivo.pergunta_sobre(texto, f) for f in perfil_vivo.facts())


def privado(texto: str) -> bool:
    """O PEDIDO fala da vida do senhor? "O que é diabetes?" não; "meu exame de diabetes" sim. Na dúvida, é privado."""
    from modules import perfil_vivo

    partes = [p for p in re.split(r"[.\n;!?\"]+", texto or "") if p.strip()]
    for parte in partes:
        n = _norm(parte)
        if perfil_vivo.is_credential(n) or _EMERGENCIA.search(n) or _FAMILIA.search(n):
            return True
        if _EU.search(n) and (_ASSUNTO.search(n) or perfil_vivo.is_sensitive(n)):
            return True
        if any(re.search(rf"\b{re.escape(nome)}\b", n) for nome in _nomes_da_casa()):
            return True
    return _cita_memoria_privada(texto or "")


def tem_dado_pessoal(texto: str) -> bool:
    """O CONTEXTO (memória, conversa antiga, resultado) toca em algo privado? Mais rígido: tirar demais não faz mal."""
    from modules import perfil_vivo

    n = _norm(texto or "")
    return bool(_VALOR.search(texto or "") or _ASSUNTO.search(n) or _FAMILIA_SOLTA.search(n) or perfil_vivo.is_sensitive(n)
                or perfil_vivo.is_credential(n) or privado(texto))


def sem_privado(historico: list[dict]) -> list[dict]:
    """A conversa sem os pares (pergunta e resposta) que falam de algo privado, para a IA que não é o Claude."""
    fora, i = [], 0
    while i < len(historico):
        par = historico[i:i + 2] if historico[i].get("role") == "user" else historico[i:i + 1]
        if not any(tem_dado_pessoal(str(m.get("content") or "")) for m in par):
            fora.extend(par)
        i += len(par)
    return fora


def linhas_sem_privado(texto: str) -> str:
    return "\n".join(linha for linha in (texto or "").split("\n") if not tem_dado_pessoal(linha))


# ------------------------------------------------------------------ a decisão
@dataclass
class Decisao:
    rota: str = "rapida"      # rapida | caprichada | privada
    motivo: str = ""
    pedida: bool = False      # o senhor pediu esta rota
    nota: str = ""            # o que ele precisa saber (ex.: "o modo caprichado não respondeu")
    ia: str = ""              # quem respondeu de fato
    emergencia: bool = False


class PrivadoSemResposta(RuntimeError):
    """O Claude não respondeu a um pedido privado. `fala` é o que o JARVIS diz; o motivo técnico vai para o log."""

    def __init__(self, fala: str) -> None:
        super().__init__("pedido privado sem resposta")
        self.fala = fala


_atual: ContextVar[Optional[Decisao]] = ContextVar("rota_ia", default=None)
_forcada: ContextVar[str] = ContextVar("rota_ia_forcada", default="")
ULTIMA: dict[str, Any] = {}        # a última resposta de IA: {ts, rota, motivo, ia, segundos}
_pedido: dict[str, Any] = {}       # o último pedido que foi para a IA (só na memória): {texto, em, agiu}
_proximo: dict[str, Any] = {}


def atual() -> Optional[Decisao]:
    return _atual.get()


def usar(d: Optional[Decisao]):
    return _atual.set(d)


def largar(token) -> None:
    _atual.reset(token)


def comecar_turno() -> None:
    _forcada.set("")
    _atual.set(None)


def esquecer() -> None:
    """Troca de pessoa (ou teste): o último pedido e a última rota eram de outra conversa."""
    for d in (ULTIMA, _pedido, _proximo):
        d.clear()
    _claude["recusada"] = False


def forcar(rota: str) -> None:
    _forcada.set(rota)


def decidir(texto: str, historico: Optional[list[dict]] = None) -> Decisao:
    pedida = _forcada.get()
    n = _norm(texto or "")
    segue = bool(historico) and len(n.split()) <= 6 and privado(str((historico[-2:] or [{}])[0].get("content") or ""))
    if privado(texto) or segue:
        return Decisao("privada", "o pedido tem dado pessoal, e isso eu só mando para o Claude", pedida == "caprichada",
                       emergencia=bool(_EMERGENCIA.search(n)))
    if pedida == "caprichada":
        return Decisao("caprichada", "o senhor pediu o modo caprichado", True)
    if pedida == "rapida":
        return Decisao("rapida", "o senhor pediu uma resposta rápida", True)
    return Decisao("rapida", "é a rota padrão; a caprichada só entra quando o senhor pede")


def anotar_ia(provedor: str) -> None:
    d = _atual.get()
    if d is not None:
        d.ia = provedor


CHAVE_RECUSADA = "recusou a chave guardada neste PC. Troque a chave do Claude em Configurações, Cérebro."
_claude: dict[str, bool] = {"recusada": False}


def claude_recusado() -> bool:
    return _claude["recusada"]


def anotar_falha_claude(exc: Exception) -> None:
    """401 = a chave não vale mais: dizer "não respondeu agora" faria o senhor esperar à toa."""
    if type(exc).__name__ == "AuthenticationError" or getattr(exc, "status_code", 0) == 401:
        _claude["recusada"] = True


def conferir_chave() -> None:
    """Pergunta só a lista de modelos (não gasta). Sem resposta, fica o que já se sabia."""
    from modules import primeiro_uso

    if not settings.ANTHROPIC_API_KEY:
        _claude["recusada"] = False
        return
    teste = primeiro_uso.testar_chave("anthropic", settings.ANTHROPIC_API_KEY)
    if teste["testada"]:
        _claude["recusada"] = not teste["ok"]


def fala_privado_fora(d: Decisao, conectado: bool) -> str:
    fala = ("Esse pedido tem dado pessoal, senhor, e só mando isso para o Claude, que "
            + (CHAVE_RECUSADA if conectado and claude_recusado() else "não respondeu agora." if conectado else "não está conectado.")
            + " Não enviei para outra IA. ")
    if d.emergencia:
        return "Se for uma emergência, ligue para o 192 agora, senhor. " + fala.strip()
    return fala + CONTINUA


def guardar_pedido(texto: str) -> None:
    _pedido.clear()
    _pedido.update(texto=texto, em=time.monotonic(), agiu=False)


def registrar(d: Decisao, segundos: float, agiu: bool = False) -> None:
    """Fecha a resposta: guarda a rota para as perguntas e, quando importa, no histórico de ações."""
    ULTIMA.clear()
    ULTIMA.update(ts=time.time(), rota=d.rota, motivo=d.motivo, ia=d.ia, segundos=round(segundos, 1), nota=d.nota)
    _pedido["agiu"] = agiu
    if d.rota == "rapida" and not d.nota:
        return
    try:
        from modules import acoes

        acoes.registrar(titulo=f"resposta com o {NOMES.get(d.ia, d.ia or 'IA')}", nivel="leitura", resultado="sucesso",
                        detalhe=f"rota {ROTULOS[d.rota]}: {d.motivo}")
    except Exception:  # noqa: BLE001 - o histórico nunca atrapalha a resposta
        log.exception("Roteador: não registrei a rota no histórico")


ROTULOS = {"rapida": "rápida", "caprichada": "caprichada", "privada": "privada"}


# ------------------------------------------------------------------ "usa o modo caprichado nisso" / "responde rápido"
_J = r"^(?:jarvis[\s,]+)?"
_MODO_C = r"(?:(?:usa|use|usar|liga|com|no|em|quero)\s+)?(?:o\s+)?modo\s+caprichad[oa]"
_ANTES = (
    ("caprichada", re.compile(_J + rf"(?:{_MODO_C}|capricha|capriche)(?:\s+(?:nisso|nessa|nesse|nisto|a[ií]|nessa resposta))?\s*[:,.]*\s*(.*)$",
                              re.I | re.S)),
    ("rapida", re.compile(_J + r"(?:responde|responda|resposta)\s+(?:mais\s+)?r[aá]pid[oa]\s*[:,.]*\s*(.*)$", re.I | re.S)),
)
_DEPOIS = (
    ("caprichada", re.compile(r"^(.+?)[\s,.;]+(?:usa|use|com|no|em)\s+(?:o\s+)?modo\s+caprichad[oa](?:\s+nisso)?\s*[.!]*$", re.I | re.S)),
    ("rapida", re.compile(r"^(.+?)[\s,.;]+(?:e\s+)?(?:responde|responda)\s+r[aá]pido\s*[.!]*$", re.I | re.S)),
)


def _ler(frase: str) -> Optional[tuple[str, str]]:
    """(rota, o pedido sem o comando) ou None."""
    frase = (frase or "").strip()
    for rota, rx in _ANTES:
        m = rx.match(frase)
        if m:
            return rota, m.group(1).strip(" .!")
    for rota, rx in _DEPOIS:
        m = rx.match(frase)
        if m and len(_norm(m.group(1)).split()) >= 2:
            return rota, m.group(1).strip()
    return None


def pedido_forcado(frase: str) -> tuple[str, str]:
    """(frase a atender, resposta pronta). Força a rota do turno quando o senhor pede."""
    lido = _ler(frase)
    if lido is None:
        if _proximo and time.monotonic() - _proximo["em"] <= PROXIMO_S:
            forcar(_proximo["rota"])
        _proximo.clear()
        return frase, ""
    rota, resto = lido
    _proximo.clear()
    if resto:
        forcar(rota)
        return resto, ""
    if rota == "caprichada" and _pedido and time.monotonic() - _pedido["em"] <= VALE_S:
        if _pedido.get("agiu"):
            return frase, "Esse pedido já executou uma ação, senhor, e não vou repetir. Diga o que quer que eu refaça."
        forcar(rota)
        return _pedido["texto"], ""
    _proximo.update(rota=rota, em=time.monotonic())
    return frase, ("Certo, senhor. O próximo pedido vai no modo caprichado." if rota == "caprichada" else
                   "Certo, senhor. O próximo pedido vai na rota rápida.")


# ------------------------------------------------------------------ gasto
def _load() -> dict[str, Any]:
    try:
        d = safe_io.read_json(_PATH)
    except (OSError, ValueError):  # ainda sem arquivo
        d = {}
    d = d if isinstance(d, dict) else {}
    d.setdefault("meses", {})
    return d


def _mes(d: dict) -> dict[str, Any]:
    return d["meses"].setdefault(f"{datetime.now():%Y-%m}", {"usd": 0.0, "pedidos": 0, "avisos": []})


def preco(modelo: str) -> tuple[float, float]:
    return next((p for rx, p in PRECOS if re.search(rx, modelo or "")), PRECO_DESCONHECIDO)


def anotar_uso(modelo: str, uso: Any) -> None:
    """Soma o que o Claude cobrou por esta chamada (os tokens vêm na resposta dele). Nunca atrapalha a resposta."""
    try:
        def n(campo: str) -> int:
            v = getattr(uso, campo, 0)
            return v if isinstance(v, int) else 0

        entra, sai = preco(modelo)
        usd = (n("input_tokens") * entra + n("cache_creation_input_tokens") * entra * 1.25
               + n("cache_read_input_tokens") * entra * 0.1 + n("output_tokens") * sai) / 1_000_000
        if usd <= 0:
            return
        with _lock:
            d = _load()
            m = _mes(d)
            m["usd"] = round(m["usd"] + usd, 6)
            m["pedidos"] += 1
            for velho in sorted(d["meses"])[:-12]:
                del d["meses"][velho]
            safe_io.write_json(_PATH, d)
    except Exception:  # noqa: BLE001
        log.exception("Roteador: não anotei o gasto da IA")


def gasto() -> dict[str, Any]:
    """O mês até agora, em reais: {reais, pedidos, teto, parte}."""
    d = _load()
    m = d["meses"].get(f"{datetime.now():%Y-%m}") or {"usd": 0.0, "pedidos": 0}
    teto = float(d.get("teto") or TETO_PADRAO)
    reais = float(m["usd"]) * float(d.get("cambio") or CAMBIO_RESERVA)
    return {"reais": reais, "pedidos": m["pedidos"], "teto": teto, "parte": reais / teto}


def definir_teto(reais: float) -> None:
    with _lock:
        d = _load()
        d["teto"] = float(reais)
        _mes(d)["avisos"] = []  # teto novo: os avisos valem de novo
        safe_io.write_json(_PATH, d)


def no_teto() -> bool:
    return gasto()["parte"] >= 1


def dinheiro(v: float) -> str:
    if 0 < v < 0.01:
        return "menos de um centavo"
    return f"R$ {v:.2f}".replace(".", ",") if v % 1 else f"R$ {v:.0f}"


def aviso_pendente() -> Optional[tuple[str, str]]:
    """(marca, texto) do aviso que ainda não saiu neste mês: perto do teto ou no teto."""
    g = gasto()
    feitos = (_load()["meses"].get(f"{datetime.now():%Y-%m}") or {}).get("avisos") or []
    if g["parte"] >= 1 and "teto" not in feitos:
        return "teto", (f"O gasto estimado com IA chegou ao teto de {dinheiro(g['teto'])} do mês, senhor. O modo caprichado fica "
                        "na rota rápida até virar o mês ou o senhor aumentar o teto. Pedido com dado pessoal continua no Claude.")
    if AVISO_EM <= g["parte"] < 1 and "perto" not in feitos:
        return "perto", (f"Já foram cerca de {dinheiro(round(g['reais']))} dos {dinheiro(g['teto'])} do mês com IA, senhor. "
                         "Para economizar, deixe o modo caprichado só para o que importa.")
    return None


def marcar_aviso(marca: str) -> None:
    with _lock:
        d = _load()
        m = _mes(d)
        m["avisos"] = sorted({*(m.get("avisos") or []), marca, *(["perto"] if marca == "teto" else [])})
        safe_io.write_json(_PATH, d)


def atualizar_cambio() -> bool:
    """Lê a cotação do dólar (bloqueante, com prazo). Falhou: vale a última."""
    from services import http_client

    try:
        d = http_client.get_json("https://economia.awesomeapi.com.br/json/last/USD-BRL", timeout=8, ttl=3600)
        valor = float(d["USDBRL"]["bid"])
    except Exception as exc:  # noqa: BLE001
        log.info("Roteador: sem a cotação do dólar agora (%s)", type(exc).__name__)
        return False
    if not 1 < valor < 50:
        return False
    with _lock:
        dados = _load()
        dados["cambio"] = round(valor, 4)
        safe_io.write_json(_PATH, dados)
    return True


# ------------------------------------------------------------------ respostas
def anotar_sem_resposta(d: Decisao) -> None:
    """O pedido privado ficou sem resposta: "qual IA você usou?" não pode falar do pedido anterior."""
    ULTIMA.clear()
    ULTIMA.update(ts=time.time(), rota=d.rota, motivo=d.motivo, ia="", segundos=0.0, nota="")


def fala_qual() -> str:
    from core import turn_timing

    t = turn_timing.ultimo()
    if t and t["caminho"] != "ia" and t["ts"] - (t.get("voz") or 0) > ULTIMA.get("ts", 0):
        return "Nenhuma, senhor. O último pedido eu resolvi aqui no PC."
    if not ULTIMA:
        return "Ainda não usei nenhuma IA desde que liguei, senhor."
    ULTIMA["ts"] = time.time()  # perguntar de novo continua falando da mesma resposta
    if not ULTIMA.get("ia"):
        return "Nenhuma, senhor. O pedido tinha dado pessoal, o Claude não respondeu e não enviei para outra IA."
    if ULTIMA.get("rota") == "caprichada" and ULTIMA.get("ia") != "anthropic":  # pediu uma rota e respondeu outra
        return f"O {NOMES.get(ULTIMA['ia'], ULTIMA['ia'])}, senhor. {ULTIMA.get('nota') or ''}".strip()
    nota = f" {ULTIMA['nota']}" if ULTIMA.get("nota") else ""
    return (f"O {NOMES.get(ULTIMA['ia'], 'modelo configurado')}, senhor, pela rota {ROTULOS[ULTIMA['rota']]}: "
            f"{ULTIMA['motivo']}.{nota}")


def fala_gasto() -> str:
    g = gasto()
    if not g["pedidos"]:
        return "Neste mês não registrei gasto com IA, senhor. O Gemini eu conto como gratuito; só o Claude é pago."
    vezes = "uma chamada" if g["pedidos"] == 1 else f"{g['pedidos']} chamadas"
    return (f"Pela minha estimativa, {dinheiro(round(g['reais'], 2) or g['reais'])} neste mês, senhor, em {vezes} ao Claude. "
            f"O teto é {dinheiro(g['teto'])}. O valor exato está na conta da Anthropic.")
