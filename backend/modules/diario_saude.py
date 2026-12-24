"""V9.6.3 (Atualização Baymax): o diário de saúde. Check-in do dia, relato de dor e o que o senhor quer levar à consulta.

É a evolução do registro de humor (modules/wellbeing.py): o mesmo arquivo por pessoa (data/humor.json), agora CIFRADO para o
usuário deste Windows (config/cofre.py). A cópia que entra no backup também sai cifrada. Decisões do senhor:
- nenhuma IA recebe nada daqui, e só entra o que ele respondeu ou relatou (nada deduzido por câmera, voz ou conversa);
- a voz faz as perguntas, mas nunca repete a resposta: os dados aparecem só na tela, buscados por rota protegida;
- a frase dele não vai para conversa, busca, log, histórico de ações nem para o "desfaz".
Modo Sintoma (24/12): além da dor, cansaço, enjoo, tontura, febre e outro (TIPOS), no mesmo registro (`dores`), com as mesmas regras.
Nunca diz causa, diagnóstico, remédio ou dose. Sinal de emergência tem resposta fixa (``emergencia``), sem perguntar nível.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Optional

from config import cofre
from core import safe_io
from modules.quick_replies import _norm

log = logging.getLogger("jarvis.diario_saude")
_lock = threading.RLock()

GUARDA_DOR_DIAS, GUARDA_DIA_DIAS = 365, 120
ABERTO_S = 600             # o relato de dor sem resposta se desfaz sozinho, sem guardar nada
RESPOSTA_S = 600           # por esse tempo "bem" ou "cansado" respondem ao check-in; depois, só pela tela
PERGUNTA_POR = timedelta(hours=4)
RECUSAS_ESPACA, RECUSAS_PAUSA = 3, 5
VOLTOU_DIAS, VOLTOU_JANELA = 3, 14
SUGESTAO_VALE = timedelta(hours=24)  # ignorada por mais que isso, a sugestão some; se a dor voltar, é calculada de novo
SUGESTAO_VENCEU = "Essa sugestão já não vale, senhor. Não anotei nada."
# Pedido do senhor: nada sai sem aviso. AVISA_DIAS antes; o aviso já junta os do mês, para não voltar todo dia
AVISA_DIAS, AVISA_JUNTO = 15, 45
LEMBRA_DIAS = 3  # sem decisão, o aviso some no dia seguinte e volta uma vez só, a esta distância da saída

REVER_H, REVER_VENCE = 4, timedelta(hours=8)  # "lembrar de rever": quantas horas depois, e até quando ainda faz sentido perguntar

SIGILO = "(assunto de saúde)"


class DiarioFechado(RuntimeError):
    """O arquivo existe, mas este Windows não abre (outro usuário ou PC). Nunca é sobrescrito sozinho."""


# ------------------------------------------------------------------ arquivo
def _caminho():
    from modules import wellbeing

    return wellbeing._PATH  # noqa: SLF001 - muda com o perfil (modules/profiles.py)


def _arrumar(d: Any) -> dict[str, Any]:
    d = dict(d) if isinstance(d, dict) else {}
    for chave in ("days", "checkin", "nao_sugerir"):
        d[chave] = d[chave] if isinstance(d.get(chave), dict) else {}
    for chave in ("dores", "consulta"):
        d[chave] = [x for x in d.get(chave) or [] if isinstance(x, dict) and x.get("id")]
    return d


def ler() -> dict[str, Any]:
    with _lock:
        try:
            bruto = safe_io.read_json(_caminho())
        except FileNotFoundError:
            return _arrumar({})
        except (OSError, ValueError) as exc:
            raise DiarioFechado("não consegui ler o arquivo") from exc
        if isinstance(bruto, dict) and "cifrado" in bruto:
            try:
                return _arrumar(json.loads(cofre.decifrar(bruto["cifrado"], bruto.get("metodo"))))
            except (cofre.CofreErro, ValueError) as exc:
                raise DiarioFechado("este Windows não abre o diário") from exc
        d = _arrumar(bruto)  # o humor de antes, em texto puro: cifra já e joga fora as cópias do "desfaz"
        gravar(d)
        from modules import acoes

        acoes.esquecer_copias({_caminho().name})
        return d


def _sai_em(e: dict[str, Any], dia: str, prazo: int) -> Optional[date]:
    """Quando este registro sai sozinho (None: guardado sem prazo). Nunca antes de AVISA_DIAS depois do aviso na tela."""
    if e.get("guardado"):
        return None
    try:
        aviso = date.fromisoformat(e["avisado"]) if e.get("avisado") else date.today()
        return max(date.fromisoformat(dia[:10]) + timedelta(days=prazo), aviso + timedelta(days=AVISA_DIAS))
    except ValueError:
        return None  # data estranha: não apaga sozinho


def _fica(e: dict[str, Any], dia: str, prazo: int) -> bool:
    sai = _sai_em(e, dia, prazo)
    return sai is None or sai >= date.today()


def gravar(d: dict[str, Any]) -> None:
    d["days"] = {k: v for k, v in d["days"].items() if _fica(v, k, GUARDA_DIA_DIAS)}
    d["dores"] = [x for x in d["dores"] if _fica(x, x["em"], GUARDA_DOR_DIAS)]
    vivas = {x["id"] for x in d["dores"]}
    if (d.get("rever") or {}).get("id") not in vivas:
        d.pop("rever", None)
    d["consulta"] = [c for c in d["consulta"] if vivas & set(c.get("dores") or [])]  # a anotação é feita das dores: sem elas, some
    metodo = cofre._metodo()  # noqa: SLF001
    cifrado = cofre.cifrar(json.dumps(d, ensure_ascii=False), metodo)
    with _lock:
        safe_io.write_json(_caminho(), {"versao": 2, "metodo": metodo, "cifrado": cifrado})


def recomecar() -> None:
    """O diário não abre neste Windows: o arquivo antigo fica guardado ao lado e um novo começa vazio."""
    with _lock:
        try:
            ler()
            return  # abre: não há o que recomeçar
        except DiarioFechado:
            p = _caminho()
            p.replace(p.with_name(f"humor-antigo-{datetime.now():%Y%m%d%H%M%S}.json"))
            gravar(_arrumar({}))


# ------------------------------------------------------------------ emergência (vale em qualquer estado, sem IA e sem gravar)
EMERGENCIA = ("Senhor, isso precisa de ajuda agora. Ligue 192, o SAMU, ou vá ao pronto-socorro mais perto, sem dirigir. "
              "Se houver alguém por perto, chame e não fique sozinho.")


def orientacao(texto: str) -> str:
    """O pedaço fixo de ajuda (192 ou CVV) que há na fala, ou "". É só ele que sai deste PC quando veio junto de dado de saúde."""
    from modules import wellbeing

    return next((f for f in (EMERGENCIA, wellbeing.CRISIS_REPLY) if f in (texto or "")), "")


def e_socorro(texto: str) -> bool:
    """A fala traz uma das orientações fixas de ajuda? Ela sai sempre, mesmo no silencioso; o que veio junto segue a própria regra."""
    return bool(orientacao(texto))


_SINAIS = re.compile(
    r"\b(?:dor(?:es)?\s+(?:\w+\s+){0,2}?(?:no|do|em)\s+(?:meu\s+)?peito|peito\s+(?:\w+\s+){0,2}?(?:doendo|doi|apertad\w|apertando)|"
    r"doi\s+(?:\w+\s+)?(?:o|no)\s+(?:meu\s+)?peito|(?:aperto|pressao|pontada|queimacao)\s+no\s+peito|falta\s+de\s+ar(?!\s+cond)|"
    r"(?:estou|to|tou|fiquei|ficando)\s+sem\s+ar(?!\s+(?:cond|de\s+))|"
    r"nao\s+(?:consigo|estou\s+conseguindo|to\s+conseguindo|estou\s+conseguindo)\s+respirar|desmai\w+|"
    r"(?:fraqueza|dormencia)\s+(?:subita|repentina|de\s+repente|de\s+um\s+lado|(?:em|num)\s+(?:um\s+)?lado)|"
    r"perdi\s+(?:(?:a\s+|as\s+)?forcas?(?!\s+de)|(?:o|os)\s+movimentos?)|(?:rosto|boca|cara)\s+(?:\w+\s+)?tort[oa]|(?:fala|voz)\s+(?:\w+\s+)?enrolada|"
    r"nao\s+consigo\s+(?:falar|me\s+mexer|mexer)(?=\s+(?:direito|nada|(?:o|a|os|as|um|uma)\s+(?:meu\s+|minha\s+)?(?:braco|perna|mao|lado|rosto|boca|bracos|pernas))\b|\s*$)|"
    r"nao\s+consigo\s+levantar\s+(?:(?:o|os|um|meu|meus)\s+)+bracos?|coracao\s+(?:esta\s+|ta\s+)?(?:doendo|doi)|convuls\w+|(?:tendo|sofrendo|ter)\s+(?:um\s+)?(?:infarto|avc|derrame)|"
    r"infartando|(?:sangrando|sangramento)\s+(?:muito|demais|que\s+nao\s+para|sem\s+parar)|nao\s+para\s+de\s+sangrar|"
    r"(?:vomit|tossi|cuspi)\w*\s+(?:com\s+|muito\s+)?sangue|pior\s+dor\s+(?:de\s+cabeca\s+)?da\s+(?:minha\s+)?vida|overdose|"
    r"tomei\s+(?:\w+\s+){0,2}(?:remedios?|comprimidos?)\s+demais|tomei\s+(?:muitos?|varios)\s+(?:remedios?|comprimidos?))\b")
_FICCAO = re.compile(r"\b(?:filme|serie|jogo|personagem|livro|novela|episodio|pneus?|carro|moto|motor|roteiro|video)\b")
_INFORMACAO = re.compile(r"^(?:jarvis\s+)?(?:o\s+que|qual|quais|como|por\s*que|pesquis\w+|explic\w+|me\s+(?:fala|explica)|significado|quando)\b")
_PESSOA = re.compile(r"\b(?:eu|estou|to|tou|meu|minha|senti|sinto|sentindo|tive|tenho|comigo|me)\b")
_NEGADO = re.compile(r"\b(?:nao\s+(?:estou|to|tou|tenho|tive|sinto|senti|e|foi|teve)|sem|nem)\s*(?:(?:mais|com|a|o|uma|um|nenhuma|sentindo)\s*)*$")


def emergencia(texto: str) -> Optional[str]:
    """A orientação fixa, ou None. Na dúvida orienta: aviso a mais incomoda, aviso a menos machuca."""
    n = _norm(texto or "")
    m = next((m for m in _SINAIS.finditer(n) if not _NEGADO.search(n[:m.start()])), None)
    if not m or (_FICCAO.search(n) and not re.search(r"\b(?:estou|to|tou|senti|sinto)\b", n)):
        return None
    if _INFORMACAO.search(n) and not _PESSOA.search(re.sub(r"^(?:jarvis\s+)?me\s+", "", n)):
        return None  # "o que é falta de ar?" é uma pergunta, não um relato
    return EMERGENCIA


# ------------------------------------------------------------------ o corpo
# base: (nome falado na tela, tem lado, jeitos de dizer). A ordem importa: "pé da barriga" antes de "pé".
CORPO: dict[str, tuple[str, bool, str]] = {
    "ventre": ("baixo-ventre", False, r"pe\s+da\s+barriga|baixo\s+ventre|colicas?"),
    "lombar": ("lombar", False, r"lombar|fim\s+das\s+costas|(?:parte\s+de\s+)?baixo\s+das\s+costas"),
    "cabeca": ("cabeça", False, r"cabeca|testa|enxaqueca|temporas?"),
    "olhos": ("olhos", False, r"olhos?|vista"),
    "rosto": ("rosto", False, r"rosto|dentes?|mandibula|queixo|gengiva|boca|nariz"),
    "ouvido": ("ouvido", True, r"ouvidos?|orelhas?"),
    "garganta": ("garganta", False, r"garganta"),
    "nuca": ("nuca", False, r"nuca"),
    "pescoco": ("pescoço", False, r"pescoco"),
    "ombro": ("ombro", True, r"ombros?"),
    "peito": ("peito", False, r"peito|torax"),
    "costas": ("costas", False, r"costas|coluna"),
    "barriga": ("barriga", False, r"barriga|estomago|abdomen"),
    "cotovelo": ("cotovelo", True, r"cotovelos?"),
    "mao": ("mão", True, r"maos?|punhos?|pulsos?|dedos?"),
    "braco": ("braço", True, r"bracos?|antebracos?"),
    "quadril": ("quadril", True, r"quadril|quadris|virilha"),
    "coxa": ("coxa", True, r"coxas?"),
    "joelho": ("joelho", True, r"joelhos?"),
    "perna": ("perna", True, r"pernas?|canelas?|panturrilhas?|tornozelos?"),
    "pe": ("pé", True, r"pes?|dedao|calcanhar(?:es)?"),
    "corpo": ("corpo todo", False, r"corpo(?:\s+(?:todo|inteiro))?"),
}
FEMININO = {"mao", "coxa", "perna"}
REGIOES: dict[str, str] = {}
for _b, (_nome, _lado, _rx) in CORPO.items():
    if _lado:
        a = "a" if _b in FEMININO else "o"
        REGIOES[f"{_b}_d"], REGIOES[f"{_b}_e"] = f"{_nome} direit{a}", f"{_nome} esquerd{a}"
    else:
        REGIOES[_b] = _nome
_ONDE = re.compile(r"\b(?:" + "|".join(f"(?P<{b}>{rx})" for b, (_n, _l, rx) in CORPO.items()) + r")\b")
_DOIS = re.compile(r"\b(?:(?:d|n)?os\s+dois(?:\s+lados)?|dois\s+lados|ambos|(?:n|d)?as\s+duas)\b")
# para onde "mais para cima" e "mais para baixo" levam, sem adivinhar mais que o vizinho
_BAIXO = {"cabeca": "olhos", "olhos": "rosto", "rosto": "garganta", "garganta": "peito", "pescoco": "peito", "peito": "barriga", "barriga": "ventre",
          "nuca": "costas", "costas": "lombar", "ombro": "braco", "braco": "cotovelo", "cotovelo": "mao", "quadril": "coxa", "coxa": "joelho",
          "joelho": "perna", "perna": "pe"}
_CIMA = {"olhos": "cabeca", "rosto": "olhos", "garganta": "rosto", "pescoco": "cabeca", "peito": "garganta", "barriga": "peito", "ventre": "barriga",
         "lombar": "costas", "costas": "nuca", "nuca": "cabeca", "braco": "ombro", "cotovelo": "braco", "mao": "cotovelo", "coxa": "quadril",
         "joelho": "coxa", "perna": "joelho", "pe": "perna"}


def base(regiao: str) -> str:
    return re.sub(r"_[ed]$", "", regiao)


def onde_na_frase(n: str) -> tuple[list[str], str]:
    """(regiões, a base que ficou sem lado). "ombro direito e joelhos" -> (["ombro_d", "joelho_d", "joelho_e"], "")."""
    achados = list(_ONDE.finditer(n))
    out, sem_lado = [], ""
    for i, m in enumerate(achados):
        b = m.lastgroup or ""
        resto = n[m.end():achados[i + 1].start() if i + 1 < len(achados) else len(n)]
        if not CORPO[b][1]:
            out.append(b)
            continue
        lado = re.search(r"\b(direit|esquerd)[oa]s?\b", resto)
        if _DOIS.search(resto) or (not lado and re.search(r"s$", m.group(0)) and m.group(0) != "dedos"):
            out += [f"{b}_d", f"{b}_e"]
        elif lado:
            out.append(f"{b}_{lado.group(1)[0]}")
        else:
            sem_lado = b
    return list(dict.fromkeys(out)), sem_lado


def nomes(regioes: list[str]) -> str:
    """"joelhos direito e esquerdo" fica simples: "joelho direito e joelho esquerdo"."""
    ns = [REGIOES[r] for r in regioes if r in REGIOES]
    return ", ".join(ns[:-1]) + " e " + ns[-1] if len(ns) > 1 else "".join(ns)


# ------------------------------------------------------------------ os sintomas (Modo Sintoma)
# (nome, tem nível de 0 a 10, a pergunta de contexto na tela, o rótulo da resposta). A resposta fica no campo "tomou", que nasceu com a dor.
TIPOS: dict[str, tuple[str, bool, str, str]] = {
    "dor": ("dor", True, "Já tomou alguma coisa que costuma tomar?", "tomou"),
    "cansaco": ("cansaço", True, "Como foi a última noite de sono?", "sono"),
    "enjoo": ("enjoo", True, "Conseguiu comer e beber água?", "comeu e bebeu"),
    "tontura": ("tontura", True, "Aparece mais ao levantar, ao andar ou parado?", "quando aparece"),
    "febre": ("febre", False, "Mediu? Quanto deu?", "medida"),
    "outro": ("outro", True, "Quer contar mais alguma coisa?", "contou"),
}
_TIPO_FALADO = {"cansaco": r"cansac[o]|cansad[oa]|fadiga|exaust[oa]|moleza|fraco|fraca", "enjoo": r"enjoos?|enjoad[oa]|nauseas?|ansia(?:\s+de\s+vomito)?|vomitando",
                "tontura": r"tonturas?|tont[oa]|vertigem|zonz[oa]", "febre": r"febre|febril", "dor": r"dor(?:es)?|enxaqueca|colicas?"}
_COMECO = r"^(?:jarvis\s+)?"
_GERAL = re.compile(_COMECO + r"(?:(?:oi|ai|olha|entao|hoje|agora|ainda|eu)\s+)*(?:estou|to|tou|fiquei|acordei|continuo|sentindo|sinto)\s+(?:(?:muito|muita|meio|um\s+pouco|bem|com|de|uma|um|me|sentindo|bastante)\s+)*"
                    r"(?P<q>enjoos?|enjoad[oa]|nauseas?|ansia\s+de\s+vomito|vomitando|tonturas?|tont[oa]|vertigem|zonz[oa]|febre|febril|cansaco|fadiga)\b"
                    r"(?!\s+(?:de|d[oa]s?|dess[ea]s?|dest[ea]s?|disso|com|por\s+(?:jogar|jogo))\b)")
_ABRE_SINTOMA = re.compile(_COMECO + r"(?:(?:abre|abrir|modo|anota|anotar|registra|registrar|relatar|quero|novo|tenho)\s+)*(?:(?:o|um|meu|modo)\s+)*sintoma(?:\s+novo)?(?:\s+(?:de\s+)?(?P<q>\w.*))?$")


def tipo_na_frase(n: str) -> str:
    """O tipo que a frase nomeia: "enjoo", "dor"... ou "" quando não reconheço."""
    for t, rx in _TIPO_FALADO.items():
        if t != "dor" and re.search(rf"\b(?:{rx})\b", n):
            return t
    return "dor" if re.search(rf"\b(?:{_TIPO_FALADO['dor']}|doendo|doi)\b", n) else ""


def e_sintoma(n: str) -> bool:
    """"Jarvis, sintoma", "sintoma enjoo", "estou com febre". "Sintoma de gripe" é uma pergunta: segue para as outras funções."""
    m = _ABRE_SINTOMA.search(n)
    if m:
        return not m.group("q") or bool(tipo_na_frase(m.group("q")) or n.endswith(" outro"))
    return bool(_GERAL.search(n))


def com_nivel(tipo: Optional[str]) -> bool:
    return TIPOS.get(tipo or "dor", TIPOS["dor"])[1]


def grupos(x: dict[str, Any]) -> list[str]:
    """O que faz dois registros serem "o mesmo sintoma": o lugar, na dor; o tipo, nos outros; o nome dado, em "outro"."""
    t = x.get("tipo") or "dor"
    if t == "dor":
        return list(dict.fromkeys(base(r) for r in x["regioes"])) or ["dor"]
    return [f"outro:{_norm(x.get('qual') or '')}"] if t == "outro" else [t]


def nome_grupo(g: str) -> str:
    if g in CORPO:
        return f"dor ({CORPO[g][0]})"
    return (g[6:] or "outro sintoma") if g.startswith("outro:") else "dor sem lugar marcado" if g == "dor" else TIPOS.get(g, (g,))[0]


def oque(x: dict[str, Any]) -> str:
    t = x.get("tipo") or "dor"
    nome = (x.get("qual") or "outro sintoma") if t == "outro" else TIPOS[t][0]
    return f"{nome} ({nomes(x['regioes'])})" if x["regioes"] else nome


# ------------------------------------------------------------------ o relato aberto (só na memória até ser confirmado)
_NUMEROS = {p: i for i, p in enumerate("zero um dois tres quatro cinco seis sete oito nove dez".split())} | {"uma": 1, "duas": 2}
_N = r"(10|\d|" + "|".join(_NUMEROS) + ")"
_NIVEL = re.compile(rf"\b(?:nivel|nota|intensidade)\s+(?:e\s+|de\s+)?{_N}\b|\b{_N}\s+de\s+(?:10|dez)\b")
_SO_NIVEL = re.compile(rf"^(?:jarvis\s+)?(?:(?:e|uns|acho\s+que|foi|esta\s+em|ta\s+em|um)\s+){{0,2}}{_N}$")
_PULA = {"pular", "pula", "nao sei", "nao lembro", "nao sei dizer", "prefiro nao dizer", "proxima", "tanto faz"}
_TEMPO = re.compile(r"^(?:desde|faz|ha|tem\s+un?s?|uns|umas|agora|hoje|ontem|anteontem|de\s+(?:manha|tarde|noite|madrugada)|comecou|acordei|"
                    r"esta\s+semana|essa\s+semana|segunda|terca|quarta|quinta|sexta|sabado|domingo|a\s+(?:tarde|noite)|\d+\s+(?:dias?|horas?|minutos?|semanas?|meses))\b")
_OUTRA_CONVERSA = re.compile(r"\s(?:tem|vai|qual|quando|horas\s+sao|quero|toca|joga|jogo|passa|abre|lembra)\b")
_aberto: dict[str, Any] = {}


def aberto() -> Optional[dict[str, Any]]:
    with _lock:
        if _aberto and time.monotonic() > _aberto["ate"]:
            _aberto.clear()
        return dict(_aberto) or None


def fechar() -> None:
    with _lock:
        _aberto.clear()


def _passo(a: dict[str, Any]) -> str:
    if not a["tipo"]:
        return "tipo"
    if a["tipo"] == "outro" and a["qual"] is None:
        return "qual"
    if a["nivel"] is None and com_nivel(a["tipo"]) and "nivel" not in a["pulou"]:
        return "nivel"
    if a["sem_lado"]:
        return "lado"
    if a["tipo"] == "dor" and not a["regioes"] and "onde" not in a["pulou"]:
        return "onde"
    if a["desde"] is None:
        return "desde"
    return "tomou" if a["tomou"] is None else "confirmar"


def _mudar(**campos: Any) -> dict[str, Any]:
    with _lock:
        if not _aberto:
            _aberto.update(tipo="dor", qual=None, pulou=(), regioes=[], sem_lado="", nivel=None, desde=None, tomou=None, checkin=False, rever=False)
        _aberto.update(campos)
        _aberto["ate"] = time.monotonic() + ABERTO_S
        _aberto["passo"] = _passo(_aberto)
        return dict(_aberto)


def _limpo(texto: str, limite: int = 80) -> str:
    from modules import perfil_vivo

    t = re.sub(r"^\s*jarvis[\s,]*", "", " ".join((texto or "").split()), flags=re.I).strip(" .,!?")
    return "" if perfil_vivo.is_credential(t) else t[:limite]


def _nivel(n: str) -> Optional[int]:
    m = _NIVEL.search(n)
    if not m:
        return None
    v = next(g for g in m.groups() if g)
    return _NUMEROS.get(v, int(v) if v.isdigit() else None)


_RELATO = re.compile(
    r"^(?:jarvis\s+)?(?:(?:oi|ai|olha|entao|hoje|agora|ainda|eu)\s+)*(?:"
    r"(?:estou|to|tou|continuo|acordei|fiquei|voltei\s+a\s+ficar)\s+(?:\w+\s+){0,2}?com\s+(?:\w+\s+){0,3}?(?:dor(?:es)?|enxaqueca|colicas?)\b|"
    r"(?:estou|to|tou)\s+morrendo\s+de\s+dor(?:es)?\b|(?:estou\s+|to\s+|tou\s+)?sentindo\s+(?:\w+\s+){0,3}?dor(?:es)?\b|sinto\s+(?:\w+\s+){0,3}?dor(?:es)?\b|"
    r"(?:(?:o|a|os|as)\s+)?(?:meu|minha|meus|minhas)\s+[\w ]{2,30}?\s+(?:esta\s+|ta\s+|estao\s+|tao\s+)?(?:\w+\s+)?(?:doendo|doi|doem)\b|"
    r"(?:esta\s+|ta\s+)?(?:doendo|doi)\s+(?:muito\s+)?(?:(?:o|a|no|na|nos|nas|meu|minha)\s+)|"
    r"(?:anota|registra|registrar|anotar)\s+(?:(?:a|uma|minha)\s+)?dor\b|(?:quero\s+)?relatar\s+(?:uma\s+)?dor\b)")
_OUTRO = re.compile(r"\bdor\s+de\s+(?:cotovelo|consciencia|cabeca\s+(?:com|de)\s+(?:trabalho|cliente))\b|\bdoi\s+no\s+(?:bolso|coracao|ouvido\s+ouvir)\b|"
                    r"\bdor\s+de\s+(?:perder|ver)\b")


def e_relato(n: str) -> bool:
    m = _RELATO.search(n)
    if not m or _OUTRO.search(n):
        return False
    # "minha impressora está doendo de lenta": "meu X dói" só vale para uma parte do corpo que eu conheço
    return not re.match(r"^(?:jarvis\s+)?(?:\w+\s+){0,3}?(?:meu|minha|meus|minhas)\b", m.group(0)) or bool(re.search(r"\bcom\b", m.group(0))) or bool(_ONDE.search(n))


def relatar(texto: str) -> dict[str, Any]:
    """Abre um relato com o que a frase já trouxe. O que não veio fica para perguntar: nada é suposto."""
    n = _norm(texto or "")
    regioes, sem_lado = onde_na_frase(n)
    m = re.search(r"\b((?:desde|faz|há|ha)\s+.+)$", texto or "", re.I)
    desde = re.split(r",|\be\s+(?:tomei|já|ja|nível|nivel|com)\b|\bn[íi]vel\b|\bcom\b", m.group(1), maxsplit=1)[0] if m else ""
    m = _ABRE_SINTOMA.search(n)
    tipo = (tipo_na_frase(m.group("q") or "") or ("outro" if n.endswith(" outro") else "")) if m else tipo_na_frase(n) if _GERAL.search(n) else "dor"
    if tipo not in {"dor", ""}:
        regioes, sem_lado = [], ""  # sintoma do corpo todo: o holograma não aparece
    fechar()
    return _mudar(tipo=tipo, regioes=regioes, sem_lado=sem_lado, nivel=_nivel(n), desde=_limpo(desde) or None)


def perguntar_sintoma() -> dict[str, Any]:
    """O check-in ouviu "mal": oferece o Modo Sintoma. "Não" volta ao check-in, sem repetir o que já foi respondido."""
    fechar()
    return _mudar(tipo="", checkin=True)


CORRECAO_PONTO = "Por voz não vejo o ponto, senhor. Toque na tela, ou diga mais para cima, mais para baixo ou o lado."


def _corrigir(a: dict[str, Any], n: str) -> Optional[dict[str, Any]]:
    """O que muda no relato, {"aviso": ...}, ou None (a frase não é uma correção)."""
    regs = a["regioes"]
    if re.search(r"\bmais\s+(?:pra|para)\s+(?:ca|la)\b|^(?:e\s+)?(?:bem\s+)?(?:aqui|ali|nesse\s+ponto|neste\s+ponto)$", n):
        return {"aviso": CORRECAO_PONTO}
    m = re.search(r"\b(?:mais\s+)?(?:(?:pra|para|a|em)\s*)?(cima|baixo)\b", n)
    if m and regs and len(n.split()) <= 7:
        mapa = _CIMA if m.group(1) == "cima" else _BAIXO
        novas = []
        for r in regs:
            b, lado = base(r), r[-2:] if r[-2:] in {"_e", "_d"} else ""
            alvo = mapa.get(b)
            if not alvo:
                return {"aviso": "Daí não dá para ir mais, senhor. Toque no ponto certo na tela."}
            novas.append(alvo + lado if CORPO[alvo][1] else alvo)
        return {"regioes": list(dict.fromkeys(novas))}
    achadas, sem_lado = onde_na_frase(n)
    if (achadas or sem_lado) and re.match(r"^(?:jarvis\s+)?(?:(?:nao|e|eh|na\s+verdade|tambem|foi|aqui|isso|mas|so|agora|mais)\s+)*"
                                          r"(?:(?:no|na|nos|nas|o|a|os|as|em|de|do|da)\s+)?(?:(?:meu|minha|lado)\s+)?", n) and len(n.split()) <= 12:
        soma = "tambem" in n.split()
        return {"regioes": list(dict.fromkeys([*(regs if soma else []), *achadas])), "sem_lado": sem_lado}
    lado = re.search(r"\b(direit|esquerd)[oa]\b", n)
    dois = _DOIS.search(n)
    outro = re.search(r"\boutro\s+lado\b", n)
    if (lado or dois or outro) and len(n.split()) <= 8:
        bases = [a["sem_lado"]] if a["sem_lado"] else [base(r) for r in regs if CORPO[base(r)][1]]
        if not bases:
            return {"aviso": "Esse ponto não tem lado na tela, senhor. Toque no lugar certo."} if regs else None
        centro = [r for r in regs if not CORPO[base(r)][1]]
        if dois:
            novas = [f"{b}_{s}" for b in bases for s in "de"]
        elif lado:
            novas = [f"{b}_{lado.group(1)[0]}" for b in bases]
        else:
            novas = [r[:-1] + ("e" if r.endswith("d") else "d") for r in regs if CORPO[base(r)][1]]
        manter = [r for r in regs if a["sem_lado"]]
        return {"regioes": list(dict.fromkeys([*(manter or centro), *novas])), "sem_lado": ""}
    return None


_ORDEM = re.compile(r"^(?:(?:por\s+favor|agora|entao)\s+)*(?:abr\w+|fech\w+|toca\w*|lig\w+|deslig\w+|paus\w+|par[ae]|coloc\w+|bot\w+|mostr\w+|pesquis\w+|procur\w+|busc\w+|lembr\w+|"
                    r"cri\w+|marc\w+|aument\w+|diminu\w+|abaix\w+|bloque\w+|desbloque\w+|trava|envi\w+|mand\w+|me\s+\w+|bo[am]\s+(?:dia|tarde|noite)|oi|ola|obrigad\w|"
                    r"qual|quais|quem|quando|quanto|quantos|onde|como|por\s*que|o\s+que|que\s+horas|modo|timer|proxima|volume|tira|sai|conta|le|vai|vamos)\b")


def _livre(n: str) -> bool:
    """Resposta em palavras dele, sem virar armadilha para um pedido comum. O que passa daqui não vai para a IA."""
    return 0 < len(n.split()) <= 12 and not _ORDEM.match(n) and not _OUTRA_CONVERSA.search(n)


_SOBRA = re.compile(r"\b(?:o|a|os|as|no|na|nos|nas|em|de|do|da|e|meu|minha|aqui|lado|dois|duas|ambos|direit[oa]s?|esquerd[oa]s?)\b")
PULAVEIS = {"nivel", "onde", "lado"}


def _pular(passo: str) -> dict[str, Any]:
    if passo in PULAVEIS:
        return {"pulou": passo}
    return {"qual": {"qual": ""}, "desde": {"desde": ""}, "tomou": {"tomou": ""}}.get(passo, {})


def interpretar(texto: str) -> Optional[dict[str, Any]]:
    """O que esta frase muda no relato aberto. None = não é com o relato (segue para as outras funções)."""
    a = aberto()
    n = re.sub(r"^jarvis\s+", "", _norm(texto or ""))
    if not a or not n or "?" in (texto or ""):
        return None
    if n in {"cancela", "cancelar", "deixa pra la", "deixa", "esquece", "nao quero mais", "nao anota", "prefiro nao falar"}:
        return {"cancelar": True}
    passo, v = a["passo"], _nivel(n)
    if passo == "tipo":
        if n in _PULA | {"nao", "nenhum", "nenhuma", "nao obrigado", "nada"}:
            return {"cancelar": True}
        if a["checkin"] and _DIA.match(n):
            return None  # contou sobre o dia: é a resposta do check-in
        if e_relato(n) or e_sintoma(n):
            return None  # frase completa: abre o relato inteiro
        tipo = tipo_na_frase(n)
        onde, lado = onde_na_frase(n)
        if (onde or lado) and (tipo == "dor" or (not tipo and not _SOBRA.sub(" ", _ONDE.sub(" ", n)).strip())):
            return {"tipo": "dor", "regioes": onde, "sem_lado": lado}  # só o lugar ("cabeça"): é onde dói; "coceira no braço" é outro
        if tipo or n in {"outro", "outra coisa", "outro sintoma"}:
            return {"tipo": tipo or "outro"}
        return {"tipo": "outro", "qual": _limpo(texto, 60)} if _livre(n) else None
    if n in _PULA and passo in {"nivel", "onde", "lado", "qual"}:
        return _pular(passo)
    if passo == "qual":
        return {"qual": _limpo(re.sub(r"^\s*(?:jarvis[\s,]*)?(?:(?:eu\s+)?(?:estou|tô|to|sinto|sentindo|tenho)\s+(?:com\s+)?(?:uma?\s+)?)?", "", texto, flags=re.I), 60)} if _livre(n) else None
    if v is None and passo == "nivel" and (m := _SO_NIVEL.match(n)):
        v = _NUMEROS.get(m.group(1), int(m.group(1)) if m.group(1).isdigit() else None)
    if v is not None and len(n.split()) <= 8:
        return {"nivel": v}
    if passo == "nivel" and re.fullmatch(r"(?:(?:muito|bem|bastante|meio|e|esta|ta)\s+)*(?:fort\w+|frac\w+|leve|media|moderada|insuportavel)", n):
        return {"aviso": "Em número, senhor: de 0 a 10."}
    if passo == "nivel" and re.search(rf"\b{_N}\s+(?:e\s+mei[oa]|ou\s+{_N}|e\s+{_N})$", n) and len(n.split()) <= 6:
        return {"aviso": "Um número só, senhor: de 0 a 10."}
    if passo == "desde" and (n in _PULA or (_TEMPO.match(n) and not _OUTRA_CONVERSA.search(n))):
        return {"desde": "" if n in _PULA else _limpo(texto)}
    if passo == "tomou":
        if n in _PULA:
            return {"tomou": ""}
        if re.match(r"^(?:nao|nada|ainda\s+nao)\b", n) and len(n.split()) <= 6:
            return {"tomou": "não"}
        if re.match(r"^(?:sim|tomei|ja|so|usei|passei)\b", n) or (a["tipo"] != "dor" and _livre(n)):
            return {"tomou": _limpo(texto)}
    return _corrigir(a, n) if a["tipo"] == "dor" or a["regioes"] or a["sem_lado"] else None


def ajustar(mudanca: dict[str, Any]) -> dict[str, Any]:
    """Aplica uma mudança do relato (voz ou toque), conferindo tudo."""
    campos: dict[str, Any] = {}
    a = aberto() or {}
    if mudanca.get("tipo"):
        if mudanca["tipo"] not in TIPOS:
            raise ValueError("Não conheço esse sintoma.")
        if mudanca["tipo"] != a.get("tipo"):  # trocou: o nível e o tempo já respondidos ficam; o que era só do outro sai
            campos.update(tipo=mudanca["tipo"], qual=None, regioes=[], sem_lado="", tomou=None, pulou=())
            if not com_nivel(mudanca["tipo"]):
                campos["nivel"] = None
    if mudanca.get("qual") is not None:
        campos["qual"] = _limpo(str(mudanca["qual"]), 60)
        campos["regioes"], campos["sem_lado"] = onde_na_frase(_norm(campos["qual"]))  # "coceira no braço direito": aí o holograma ajuda
    if mudanca.get("pulou"):
        if mudanca["pulou"] not in PULAVEIS:
            raise ValueError("Essa pergunta não se pula assim.")
        campos["pulou"] = tuple({*a.get("pulou", ()), mudanca["pulou"]})
        if mudanca["pulou"] == "lado":  # sem saber o lado, o lugar fica em branco: nunca os dois, que ele não disse
            campos.update(sem_lado="", pulou=(*campos["pulou"], "onde"))
    if mudanca.get("nivel") is not None:
        v = mudanca["nivel"]
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 10:
            raise ValueError("O nível vai de 0 a 10.")
        campos["nivel"] = v
    if "regioes" in mudanca:
        rs = list(dict.fromkeys(mudanca["regioes"]))
        if any(r not in REGIOES for r in rs):
            raise ValueError("Não conheço essa região do corpo.")
        campos.update(regioes=rs, sem_lado="")
    if mudanca.get("sem_lado"):
        campos["sem_lado"] = mudanca["sem_lado"]
    for k in ("desde", "tomou"):
        if mudanca.get(k) is not None:
            campos[k] = _limpo(str(mudanca[k]))
    return _mudar(**campos)


def salvar(agora: Optional[datetime] = None) -> dict[str, Any]:
    """Guarda o relato confirmado. Devolve {"id", "sugestao"} (a sugestão é o motivo, ou None)."""
    agora = agora or datetime.now()
    with _lock:
        a = aberto()
        if not a or a["passo"] in {"tipo", "qual", "nivel", "lado", "onde"}:
            raise ValueError("Falta responder ou pular uma pergunta.")
        d = ler()
        d.pop("sugestao", None)  # a anterior ficou sem resposta: vale só o que este relato mostrar
        novo = {"id": "dor-" + uuid.uuid4().hex[:10], "em": agora.isoformat(timespec="minutes"), "regioes": a["regioes"], "nivel": a["nivel"],
                "desde": a["desde"] or "", "tomou": a["tomou"] or ""}
        if a["tipo"] != "dor":  # sem "tipo" é dor, como nos registros de antes
            novo.update(tipo=a["tipo"], **({"qual": a["qual"] or ""} if a["tipo"] == "outro" else {}))
        d["dores"].append(novo)
        gravar(d)
        _fecho.update(id=novo["id"], ate=time.monotonic() + ABERTO_S)
        fechar()
        return {"id": novo["id"], "sugestao": _padrao(d, novo, agora)}


def _padrao(d: dict[str, Any], novo: dict[str, Any], agora: datetime) -> Optional[dict[str, Any]]:
    achado = _calcular(d, grupos(novo), agora)
    if achado:
        d["sugestao"] = {"id": uuid.uuid4().hex[:10], "em": agora.isoformat(timespec="minutes"), **achado}
        gravar(d)
        return d["sugestao"]
    return None


def _calcular(d: dict[str, Any], alvos: list[str], agora: datetime) -> Optional[dict[str, Any]]:
    """O mesmo sintoma voltou em vários dias ou vem subindo? Só conta o que foi relatado; não diz por quê."""
    corte = (agora - timedelta(days=VOLTOU_JANELA)).isoformat()
    ja = {i for c in d["consulta"] for i in c["dores"]}
    for b in dict.fromkeys(alvos):
        if b in d["nao_sugerir"]:
            continue
        iguais = sorted((x for x in d["dores"] if x["em"] >= corte and b in grupos(x)), key=lambda x: x["em"])
        if any(x["id"] in ja for x in iguais):
            continue  # já está anotado para a consulta
        dias = sorted({x["em"][:10] for x in iguais})
        niveis = [x["nivel"] for x in iguais[-3:]]
        motivo = ""
        if len(dias) >= VOLTOU_DIAS:
            motivo = f"o senhor relatou {nome_grupo(b)} em {len(dias)} dias desde {_dia(dias[0])}"
        elif len(niveis) == 3 and None not in niveis and niveis[0] < niveis[1] < niveis[2]:
            motivo = f"o nível que o senhor deu para {'a ' if b in CORPO or b == 'dor' else ''}{nome_grupo(b)} subiu de {niveis[0]} para {niveis[2]}"
        if motivo:
            return {"grupo": b, "motivo": motivo, "dores": [x["id"] for x in iguais]}
    return None


def sugestao_atual(d: dict[str, Any], agora: Optional[datetime] = None) -> Optional[dict[str, Any]]:
    """A sugestão, só se ainda vale: é recente e, refeita a conta agora, dá as mesmas dores e o mesmo motivo que o senhor viu."""
    s, agora = d.get("sugestao"), agora or datetime.now()
    try:
        if not s or not s.get("id") or not timedelta(minutes=-1) <= agora - datetime.fromisoformat(s["em"]) <= SUGESTAO_VALE:
            return None
    except (KeyError, TypeError, ValueError):
        return None  # sugestão gravada antes de ter data
    novo = _calcular(d, [s["grupo"]], agora)
    return s if novo and all(novo[k] == s[k] for k in ("motivo", "dores")) else None


def responder_sugestao(sim: bool, ident: str = "", agora: Optional[datetime] = None) -> bool:
    """"Quer que eu anote para a consulta?" ident: a sugestão que ele viu. False = não vale mais, e nada foi anotado."""
    with _lock:
        d = ler()
        s = d.get("sugestao")
        if not s or (ident and ident != s.get("id")):
            return False
        vale = sugestao_atual(d, agora)
        d.pop("sugestao")
        hoje = (agora or datetime.now()).isoformat(timespec="minutes")
        if sim and not vale:
            gravar(d)
            return False
        if sim:
            d["consulta"].append({"id": "consulta-" + uuid.uuid4().hex[:10], "em": hoje, "grupo": s["grupo"], "dores": s["dores"]})
        else:
            d["nao_sugerir"][s["grupo"]] = hoje[:10]
        gravar(d)
        return True


_ORDINAL = {2: "Segunda", 3: "Terceira", 4: "Quarta", 5: "Quinta", 6: "Sexta", 7: "Sétima"}


def comparar(d: dict[str, Any], x: dict[str, Any], agora: Optional[datetime] = None) -> Optional[dict[str, str]]:
    """{"texto", "fonte"}: este sintoma perto dos que o senhor já contou nos últimos 7 dias. Sem causa; None se não há o que comparar."""
    agora = agora or datetime.now()
    corte, meus = (agora - timedelta(days=7)).isoformat(), set(grupos(x))
    antes = sorted((y for y in d["dores"] if y["em"] >= corte and y["id"] != x.get("id") and meus & set(grupos(y)) and (not x.get("em") or y["em"] <= x["em"])),
                   key=lambda y: y["em"])
    if not antes:
        return None
    n = len(antes) + 1
    texto = f"{_ORDINAL.get(n, f'{n}ª')} vez em 7 dias"
    ult = antes[-1]
    if x.get("nivel") is not None and ult["nivel"] is not None:
        texto += ", nível " + ("igual ao da última" if x["nivel"] == ult["nivel"] else "maior que o da última" if x["nivel"] > ult["nivel"] else "menor que o da última")
    fonte = "; ".join(f"{_dia(y['em'])} às {y['em'][11:16]}" + (f", nível {y['nivel']}" if y["nivel"] is not None else "") for y in antes[-6:])
    return {"texto": texto + ".", "fonte": f"Dos seus registros: {fonte}."}


# ------------------------------------------------------------------ depois de guardar: consulta ou lembrar de rever, só se ele quiser
_fecho: dict[str, Any] = {}  # o registro que acabou de ser guardado, para a tela oferecer o que fazer


def fecho() -> str:
    return _fecho["id"] if _fecho and time.monotonic() < _fecho["ate"] else ""


def encerrar() -> None:
    _fecho.clear()


def para_consulta(ident: str, agora: Optional[datetime] = None) -> None:
    with _lock:
        d = ler()
        x = next((y for y in d["dores"] if y["id"] == ident), None)
        if x is None:
            raise KeyError(ident)
        if not any(ident in c["dores"] for c in d["consulta"]):
            d["consulta"].append({"id": "consulta-" + uuid.uuid4().hex[:10], "em": (agora or datetime.now()).isoformat(timespec="minutes"), "grupo": grupos(x)[0], "dores": [ident]})
            gravar(d)


def quando_rever(iso: str, agora: Optional[datetime] = None) -> str:
    """"15:03", "01:30 de amanhã (25/12)" ou, se ficou para trás na virada do dia, "23:30 de 24/12"."""
    hoje, dia = (agora or datetime.now()).date(), datetime.fromisoformat(iso).date()
    return iso[11:16] + ("" if dia == hoje else f" de amanhã ({_dia(iso)})" if dia == hoje + timedelta(days=1) else f" de {_dia(iso)}")


def _rever_valido(d: dict[str, Any], agora: Optional[datetime] = None) -> Optional[dict[str, Any]]:
    """O lembrete que ainda vai ser perguntado. O vencido (PC desligado na hora) não aparece nem conta como troca."""
    r = d.get("rever")
    return r if r and (agora or datetime.now()) - datetime.fromisoformat(r["em"]) <= REVER_VENCE else None


def rever_marcado(d: Optional[dict[str, Any]] = None, agora: Optional[datetime] = None) -> str:
    r = _rever_valido(d or ler(), agora)
    return quando_rever(r["em"], agora) if r else ""


def marcar_rever(ident: str = "", horas: int = REVER_H, agora: Optional[datetime] = None) -> str:
    """"marcou", "trocou" (havia outro: quem chama diz) ou "" (o registro sumiu). Um lembrete por vez, dentro do diário cifrado (o lembrete comum aparece na tela e no celular, e contaria do que se trata)."""
    if not 1 <= horas <= 24:
        raise ValueError("Escolha de 1 a 24 horas.")
    with _lock:
        d = ler()
        ident = ident or fecho()
        if not any(x["id"] == ident for x in d["dores"]):
            return ""
        antes = _rever_valido(d, agora)
        d["rever"] = {"id": ident, "em": ((agora or datetime.now()) + timedelta(hours=horas)).isoformat(timespec="minutes")}
        gravar(d)
        return "trocou" if antes else "marcou"


def esquecer_rever() -> None:
    with _lock:
        d = ler()
        if d.pop("rever", None):
            gravar(d)


def hora_de_rever(agora: Optional[datetime] = None) -> bool:
    """Chegou a hora combinada? Passou muito dela (PC desligado, fora de casa), o lembrete some sem comentar."""
    agora = agora or datetime.now()
    r = ler().get("rever")
    if not r:
        return False
    if not _rever_valido({"rever": r}, agora):
        esquecer_rever()
        return False
    return agora >= datetime.fromisoformat(r["em"])


def rever_tem_nivel() -> bool:
    d = ler()
    x = next((y for y in d["dores"] if y["id"] == (d.get("rever") or {}).get("id")), None)
    return bool(x and com_nivel(x.get("tipo")))


def abrir_revisao() -> Optional[dict[str, Any]]:
    """Reabre o mesmo sintoma perguntando só o que mudou: o nível (ou a medida, na febre). O resto já foi respondido."""
    with _lock:
        d = ler()
        r = d.pop("rever", None)
        x = next((y for y in d["dores"] if r and y["id"] == r["id"]), None)
        if r:
            gravar(d)
        if x is None:
            return None
        fechar()
        t = x.get("tipo") or "dor"
        return _mudar(tipo=t, qual=x.get("qual"), regioes=list(x["regioes"]), pulou=() if x["regioes"] else ("onde",), desde=x.get("desde") or "",
                      tomou="" if com_nivel(t) else None, rever=True)


def voltar_a_sugerir(grupo: str) -> None:
    with _lock:
        d = ler()
        if d["nao_sugerir"].pop(grupo, None):
            gravar(d)


# ------------------------------------------------------------------ check-in do dia
ESTADOS = {"bem": "bem", "mais_ou_menos": "mais ou menos", "cansado": "cansado", "estressado": "estressado", "com_dor": "com dor", "mal": "nada bem"}
_NOTA = {"bem": 4, "mais_ou_menos": 3, "mal": 2}  # só o que já valia no "meu humor hoje é..."; cansado não vira nota
PERGUNTA = "Como você está se sentindo hoje, senhor?"
PERGUNTA_DIA = "Como foi seu dia? Uma frase basta, ou diga pular."
CONFIRMA_MANHA = "Marquei na tela o que entendi. Guardo no seu diário, senhor?"
PERGUNTA_PAUSA = "O senhor tem deixado o check-in de lado, e tudo bem. Quer que eu pause?"
# V9.6.5: a pergunta da manhã. Um rascunho na memória do programa; só vira registro depois do "sim"
SONO = {"muito bem": 5, "bem": 4, "mais ou menos": 3, "mal": 2, "muito mal": 1}
_SONO_LIDO = (("muito bem", r"muito\s+bem|super\s+bem|otim[oa]|excelente|maravilhos[oa]|como\s+(?:uma\s+)?pedra"), ("muito mal", r"muito\s+mal|pessim[oa]|horrivel|nao\s+dormi(?:\s+nada)?"),
              ("mais ou menos", r"mais\s+ou\s+menos|razoavel|regular|normal|pouco|assim\s+assim"), ("mal", r"nada\s+bem|nao\s+(?:foi|dormi)\s+(?:muito\s+)?(?:bem|boa)|mal|ruim"),
              ("bem", r"bem|bom|boa|tranquil[oa]"))
_SONO_RX = re.compile(r"^(?:jarvis\s+)?(?P<antes>(?:(?:eu|hoje|dormi|foi|a|uma|noite|minha|sim|ate|que|deu|acho|esta|essa)\s+)*)(?P<q>" + "|".join(rx for _q, rx in _SONO_LIDO) + r")"
                      r"(?:\s+(?:hoje|esta\s+noite|essa\s+noite|obrigad[oa]|senhor|mesmo))*(?:\s+(?:e\s+|com\s+)?(?:(?:a\s+)?minha\s+)?energia\s+(?:e\s+|de\s+|em\s+|esta\s+em\s+)?(?P<e>[1-5]))?$")
# Revisão do #266: "dormi mal porque acordei várias vezes" não casava (a frase tinha de acabar ali) e ia para o log, a conversa e a IA.
# Depois da resposta pode vir o motivo; o que muda o sentido ("dormi bem tarde", "dormi mal acomodado") não está nesta lista
_LIGA = (r"(?:\s+(?:ontem(?=\s+(?:foi|estava|tava|ficou|tive|fui)\b)|porque|por|pois|mas|e|so|com|sem|que|hoje|esta|essa|nesta|nessa|de|da|dessa|a|acordei|quando|ate|depois|apesar|entao|como|na|no|ja|nao|tive|fiquei|sonhei|gracas|"
         r"obrigad[oa]|senhor|mesmo|energia|minha|dormi|foi)\b|$)")
_QUALIDADE = (("muito mal", r"bem\s+mal|nao\s+dormi(?:\s+(?:nada|quase\s+nada))?(?!\s+(?:muito|bem|tao))"), ("mal", r"nao\s+dormi\s+(?:muito|tao|nada)\s+bem|(?:muito|bem)\s+pouco|meio\s+mal"), *_SONO_LIDO)
_SONO_ABRE = r"^(?:jarvis\s+)?(?P<antes>(?:(?:eu|hoje|dormi|foi|a|uma|noite|minha|sim|ate|que|deu|acho|esta|essa|tive|um|pouco)\s+)*)"
_SONO_COMECO = re.compile(_SONO_ABRE + r"(?P<q>" + "|".join(rx for _q, rx in _QUALIDADE) + r")" + _LIGA)
_SONO_NO_MEIO = re.compile(r"\b(?P<q>" + "|".join(rx for _q, rx in _QUALIDADE) + r")" + _LIGA)
# De 1 a 5, também por extenso. "Um" só conta sozinho: "minha energia é um pouco baixa" não é nota 1
_DE_1_A_5 = (r"(?P<e>[1-5]|dois|tres|quatro|cinco|um(?=$|\s+(?:de\s+(?:5|cinco)|e|mas|porque|pois|hoje|senhor|dormi|acordei|nao)\b))\b"
             r"(?!\s+(?:d[aeo]s?|n[ao]s?)\s+(?!(?:5|cinco|momento|verdade)\b)\w)")  # "energia 2 da casa, dormi mal": a energia não é dele
_ENERGIA_NO_MEIO = re.compile(r"\benergia\s+(?:hoje\s+)?(?:e\s+|de\s+|em\s+|esta\s+(?:em\s+)?)?" + _DE_1_A_5)
# Contar da noite é assunto de saúde mesmo sem dizer se foi boa ou ruim, com ou sem a pergunta aberta
_FALA_DE_SONO = re.compile(r"^(?:jarvis\s+)?(?:(?:eu|hoje|ontem|ai|olha|nossa|entao|acho|que|essa|esta|a|noite|de|novo|quase|so|mal|nao|sim|bom\s+dia|oi)\s+)*"
                           r"(?:dormi|cochilei|sonhei|acordei\s+(?:(?:umas\s+)?(?:varias|muitas|\w+)\s+vezes|de\s+madrugada|no\s+meio|toda\s+hora|cansad\w|mal|bem|exaust\w|destruid\w|moid\w)|"
                           r"(?:consegui|preguei|peguei)\s+(?:dormir|(?:o\s+)?olho|no\s+sono)|tive\s+(?:muita\s+|um\s+|uma\s+)?(?:insonia|pesadelos?|noite)|passei\s+(?:a|uma)\s+noite|virei\s+a\s+noite|"
                           r"perdi\s+o\s+sono|(?:a\s+)?minha\s+noite|(?:o\s+)?meu\s+sono)\b")
_ENERGIA_RX = re.compile(r"^(?:jarvis\s+)?(?:a\s+)?(?:minha\s+)?energia\s+(?:hoje\s+)?(?:e\s+|esta\s+(?:em\s+)?|de\s+)?" + _DE_1_A_5 + r"(?:\s+de\s+(?:5|cinco))?$")
_ONTEM = re.compile(r"^(?:jarvis\s+)?(?:ontem|(?:o\s+)?(?:meu\s+)?dia|foi|fui|tive|fiquei|passei|vi|corrido|tranquil[oa]|cansativ[oa]|normal|bom|boa|otim[oa]|puxad[oa]|dificil|ruim|legal|nada\s+demais|a\s+gente|\w{3,}ei)\b")
# Contou algo que aconteceu: "abri os presentes" e "me senti ótimo" começam como ordem e não são
_CONTOU = re.compile(r"^(?:(?:hoje|ontem|eu|entao|e|ai|a\s+gente|nos|nao|so)\s+)*(?:\w{2,}(?:ei|amos|emos|imos)|abri|sai\s+(?!d[oa]\s+(?:modo|tela))\w+|vi|li|fui|me\s+(?:\w+i|fez|fizeram|deu)|"
                     r"para\s+(?:mim|ser)|como\s+(?:sempre|uma?|se)|quando\s+(?:eu\s+)?(?:\w+ei|fui|sai|vi)|quem\s+\w+\s+(?:foi|fui|era)|que\s+(?:noite|dia|sono|canseira)|"
                     r"boa\s+noite\s+de|bom\s+dia\s+(?:de|em|com))\b")
_ACONTECEU = re.compile(r"\b(?:foi|foram|estava|estavam|teve|tinha|era|veio|vieram|ficou|ficamos|\w{3,}(?:ei|amos|emos|imos))\b")
_CUMPRIMENTO = re.compile(r"^(?:(?:bom\s+dia|boa\s+tarde|oi|ola|obrigad[oa]|senhor)\s+)+(?!(?:de|em|com)\b)(?=\S)")
_ASSUNTO_DE_PEDIDO = re.compile(r"^(?:(?:o|a|as|os)\s+)?(?:clima|previsao|tempo|noticias?|volume|timer|cronometro|alarme|despertador|agenda|calendario|musica|pausa|play|silencio|tela|placar|briefing|"
                                r"status|ajuda|cancela\w*|repete|continua|mais\s+detalhes|modo|protocolo|desfaz|protocolos)\b")
# Revisão do #268: "?" sozinho não faz pergunta. "Dormi mal porque acordei várias vezes?" e "a ceia foi ótima, né?" são ele contando (o
# reconhecimento de voz põe o "?" pela entonação). Só escapa o que começa como pergunta de verdade
_RABICHO = re.compile(r"\s+(?:ne|viu|hein|sabe|sabia|acredita|entende|certo|ok|nao\s+(?:e|foi|acha))$")
_PERGUNTA_CERTA = re.compile(r"^(?:e\s+)?(?:(?:a\s+)?que\s+horas|que\s+\w+\s+(?:e|sao|cai|vai|tem|esta|passa|da)\b|qual|quais|quant[oa]s?|onde|aonde|cade|o\s+que|por\s*que|sera\s+que)\b")
_PERGUNTA = re.compile(r"^(?:e\s+)?(?:como\s+(?!sempre\b|uma?\b|se\b)|quando\s+(?!eu\b|\w+ei\b|fui\b|vi\b)|quem\s+(?!\w+\s+(?:foi|fui|era)\b)|voce\b|(?:hoje\s+|amanha\s+|ainda\s+)?(?:vai|vou|tem|da\s+para|"
                       r"chove|e\s+feriado)\b|pode\b|consegue\b|posso\b|devo\b|esta\s+(?!noite)\w+|ja\s+(?:e|sao|saiu|comecou|acabou)\b)")
# "A ceia foi ótima", dito sem a pergunta aberta: contar do próprio dia ou da festa também fica aqui
_COMO_FOI = (r"(?:otim[oa]|bo[am]|bom|excelente|maravilhos[oa]|incrivel|perfeit[oa]|lind[oa]|gostos[oa]|delicios[oa]|legal|divertid[oa]|animad[oa]|tranquil[oa]|calm[oa]|corrid[oa]|puxad[oa]|cansativ[oa]|"
             r"dificil|pesad[oa]|ruim|pessim[oa]|horrivel|chat[oa]|triste|normal|mais\s+ou\s+menos|e\s+tanto|daquel[ea]s)\b")
_MUITO = r"(?:(?:muito|bem|tao|meio|um\s+pouco|super|mais\s+ou\s+menos)\s+)*"
_OCASIAO = (r"(?:(?:ceia|natal|vespera|reveillon|ano\s+novo|aniversario|festa|almoco|jantar|dia|noite|domingo|sabado|fim\s+de\s+semana)(?:\s+(?!foi\b)(?:de|do|da|em)\s+\w+(?:\s+(?!foi\b|estava\b|ficou\b)\w+)?)?|"
            r"virada(?:\s+(?:de|do)\s+ano(?:\s+novo)?)?)")  # "a virada do Palmeiras" é futebol
_CAOS = r"(?:uma?\s+)?(?:correria|caos|loucura|delicia|maravilha|desastre|sossego|canseira)\b"
_DE_OUTRA_COISA = r"(?!\s+[oa]s?\s+(?:jogo|filme|partida|treino|serie|live|show|video|episodio|corrida|luta|campeonato)\b)"  # "hoje foi bom o jogo"
_FALA_DO_DIA = re.compile(r"^(?:(?:(?:ontem|hoje)\s+)?(?:a|o|minha|meu|nossa|nosso)\s+" + _OCASIAO + r"(?:\s+(?:ontem|hoje))?|ontem|hoje)\s+(?:nao\s+)?(?:foi|estava|tava|ficou|passou)\s+"
                          r"(?:" + _CAOS + r"|(?:uma?\s+" + _OCASIAO + r"\s+)?" + _MUITO + _COMO_FOI + _DE_OUTRA_COISA + r")|"
                          # 3ª revisão do #270: sem dizer de quem ("foi um dia cansativo", "tive um ótimo dia") também é o dia dele
                          r"^(?:(?:hoje|ontem|eu)\s+)*(?:foi|tive|passei)\s+uma?\s+(?:" + _OCASIAO + r"\s+" + _MUITO + _COMO_FOI + r"|" + _MUITO + _COMO_FOI + r"\s+" + _OCASIAO + r"\b)|"
                          r"^hoje\s+(?:esta|ta)\s+" + _MUITO + r"(?:corrid|puxad|cansativ|pesad)[oa]\b|"
                          r"^que\s+" + _OCASIAO + r"\s+" + _MUITO + _COMO_FOI + r"|^nao\s+foi\s+(?:muito\s+)?(?:boa|facil)\s+(?:a|essa|esta|minha)\s+noite\b")
_FOI_SOLTO = re.compile(r"^foi\s+(?:" + _CAOS + r"|" + _MUITO + _COMO_FOI + r")\s+(?:ontem|hoje)\b" + _DE_OUTRA_COISA)  # só no começo: "o jogo, foi bom ontem" não é
# Logo depois de "energia 2" o assunto já é ele: vale mesmo sem dizer que é o dia
_DEPOIS_DA_ENERGIA = re.compile(r"^(?:(?:hoje|ontem|eu)\s+)*(?:foi\s+(?:" + _CAOS + r"|" + _MUITO + _COMO_FOI + _DE_OUTRA_COISA + r")|(?:um\s+)?dia\s+" + _MUITO + _COMO_FOI + r"|"
                                r"(?:(?:estou|to|tou|fiquei)\s+)?" + _MUITO + r"(?:cansad|exaust|estressad|esgotad|acabad)[oa]\b)")
# Revisão do #270: jeito de contar que parece pergunta ("você acredita que a ceia foi ótima?", "será que dormi mal?"). O que decide é o resto
# Pela voz a frase pode vir sem vírgula: por isso a lista. Com vírgula, _miolos aceita qualquer chamamento ("tio Zé")
_ABERTURA = re.compile(r"^(?:(?:(?:ai\s+)?meu\s+(?:deus(?:\s+do\s+ceu)?|amigo|irmao|filho|chapa|caro|parceiro)|minha\s+(?:nossa(?:\s+senhora)?|amiga|filha)|nossa\s+senhora|deus\s+do\s+ceu|"
                       r"caramba|caraca|po|putz|poxa\s+vida|credo|eita|uau|ufa|vixe|rapaz|velho|vei|amigo|amiga|irmao|parceiro|senhor|ne|hein|tipo|obrigad[oa]|ola|boa\s+tarde|(?:viu|sabe)(?!\s+que)|"
                       r"(?:vou\s+|deixa\s+eu\s+)te\s+(?:contar|falar|dizer)(?:\s+que)?|te\s+(?:conto|falo|digo)(?:\s+que)?|jarvis|cara|mano|gente|ai|ah|olha|nossa|poxa|puxa|puts|entao|bom\s+dia|oi|e|pois\s+e|adivinha|serio(?:\s+que)?|infelizmente|felizmente|acho\s+que|confesso\s+que|na\s+verdade)\s+)+")
_ENFEITE = re.compile(r"^(?:(?P<certo>(?:(?:voce|ce)\s+)?acredita(?:\s+que)?|(?:da|consegue)\s+(?:para|pra)?\s*acreditar(?:\s+que)?|(?:nem|nao)\s+acredito(?:\s+que)?|(?:(?:voce|ce)\s+)?nao\s+vai\s+acreditar(?:\s+que)?|quem\s+diria(?:\s+que)?|imagina(?:\s+so)?(?:\s+que)?)|"
                      r"sera\s+que|(?:(?:voce|ce)\s+)?(?:sabe|sabia|acha|viu)\s+que)\s+")
_ENERGIA_FALADA = re.compile(r"^(?:hoje\s+)?(?:a\s+)?minha\s+energia\s+(?:hoje\s+)?(?:e|esta|ta|anda)\s+(?:(?:muito|bem|tao|meio|um\s+pouco|super|la)\s+)*(?:baix[ao]|embaixo|alta|bo[am]|otima|ruim|pessima|zerada|zero|fraca|no\s+chao)\b")
_ENERGIA_ANTES = re.compile(r"^(?:jarvis\s+)?(?:(?:hoje\s+)?(?:a\s+)?minha\s+energia|energia\s+hoje|(?P<seca>energia)|(?:hoje\s+)?(?:eu\s+)?(?:estou|to|tou|acordei)\s+com\s+(?:a\s+)?energia)\s+(?:hoje\s+)?"
                            r"(?:e\s+|esta\s+(?:em\s+)?|de\s+|em\s+)?" + _DE_1_A_5 + r"(?:\s+de\s+(?:5|cinco)\b)?(?:\s+(?:e|mas|porque|pois|hoje|ja\s+que)\b)*\s*")
_CORRIGE = re.compile(r"^\s*(?:jarvis[\s,]+)?(?:(?:n[ãa]o|na\s+verdade|corrig\w+|quis\s+dizer|muda|troca|ali[áa]s)[\s,:]+)+(?:o\s+(?:dia\s+de\s+)?ontem\s*[,:]\s*)?", re.I)
_PULA_UMA = {"pula", "pular", "pula essa", "nao sei", "nao lembro", "proxima", "passa essa"}
_manha: dict[str, Any] = {}      # sono, energia, ontem, dia (a data de hoje do rascunho), ate
_bom_dia: dict[str, datetime] = {}  # em: quando o "bom dia" terminou de ser falado
MANHA_ESPERA, MANHA_VALE = timedelta(seconds=20), timedelta(hours=2)
_ESTADO = re.compile(r"^(?:jarvis\s+)?(?:(?:hoje|eu|acho\s+que|estou|to|tou|me|sinto|sentindo|senti|ando|muito|meio|um\s+pouco|bem|bastante|so|tudo)\s+)*"
                     r"(?P<e>mais\s+ou\s+menos|bem|otimo|otima|bom|cansad[oa]|exaust[oa]|estressad[oa]|com\s+dor|mal|nada\s+bem|triste|pessimo)"
                     r"(?:\s+(?:hoje|obrigado|senhor|mesmo))*$")
_DIA = re.compile(r"^(?:jarvis\s+)?(?:(?:o\s+)?meu\s+dia|o\s+dia|foi|hoje\s+(?:foi|eu|tive)|tive|fiquei|passei|corrido|tranquilo|cansativo|normal|bom|otimo|puxado|dificil|ruim)\b")
_HOJE_NAO = {"hoje nao", "agora nao", "nao", "pula", "pular", "prefiro nao falar", "prefiro nao dizer", "nao quero falar", "deixa pra la", "nao quero",
             "hoje nao quero", "hoje nao quero falar"}


def estado_na_frase(texto: str) -> str:
    m = _ESTADO.match(_norm(texto or ""))
    if not m:
        return ""
    e = m.group("e")
    for rx, ident in ((r"mais", "mais_ou_menos"), (r"cansad|exaust", "cansado"), (r"estress", "estressado"), (r"com\s", "com_dor"),
                      (r"mal|nada|triste|pessimo", "mal")):
        if re.match(rx, e):
            return ident
    return "bem"


def _checkin(d: dict[str, Any]) -> dict[str, Any]:
    c = d["checkin"]
    return {"data": c.get("data", ""), "estado": c.get("estado", ""), "em": float(c.get("em") or 0), "recusas": int(c.get("recusas") or 0),
            "proximo": c.get("proximo", ""), "pausa": bool(c.get("pausa")), "manha": bool(c.get("manha")), "avulso": bool(c.get("avulso"))}


def _recusou(c: dict[str, Any], hoje: date) -> None:
    c["recusas"] += 1
    c["proximo"] = (hoje + timedelta(days=3 if c["recusas"] >= RECUSAS_ESPACA else 1)).isoformat()


def checkin_aberto(agora: Optional[datetime] = None) -> str:
    """"como", "dia" ou, na pergunta da manhã, "sono", "ontem" e "confirmar", enquanto uma resposta falada ainda vale; "" depois."""
    agora = agora or datetime.now()
    try:
        c = _checkin(ler())
    except DiarioFechado:
        return ""
    vale = c["data"] == agora.date().isoformat() and 0 <= agora.timestamp() - c["em"] < RESPOSTA_S
    return passo_do_checkin(c) if vale else ""


def passo_do_checkin(c: dict[str, Any]) -> str:
    return {"perguntado": "sono" if c.get("manha") else "como", "dia": "dia", "ontem": "ontem",
            "confirmar": "confirmar" if rascunho() else ""}.get(c.get("estado", ""), "")


def manha_pendente(agora: Optional[datetime] = None) -> bool:
    """A pergunta da manhã foi feita hoje e ficou sem resposta."""
    c = _checkin(ler())
    return c["manha"] and c["estado"] in {"perguntado", "ontem", "confirmar"} and c["data"] == (agora or datetime.now()).date().isoformat()


def checkin_pendente(agora: Optional[datetime] = None) -> bool:
    """Perguntei hoje e ainda não houve resposta (o cartão da tela Hoje)."""
    c = _checkin(ler())
    return (c["estado"] == "perguntado" or (c["estado"] == "ontem" and not rascunho())) and c["data"] == (agora or datetime.now()).date().isoformat()


def primeiro_passo(segunda: bool = True, agora: Optional[datetime] = None) -> str:
    """Por onde a pergunta da manhã começa: "sono", "ontem" (o sono de hoje já está anotado) ou "" (já sei tudo)."""
    hoje = (agora or datetime.now()).date().isoformat()
    if not (ler()["days"].get(hoje) or {}).get("sono"):
        return "sono"
    return "ontem" if segunda and not ontem_ja_contado(agora) else ""


def retomar(segunda: bool = True, agora: Optional[datetime] = None) -> str:
    """"Abre o check-in" com a pergunta da manhã no meio: volta para onde parou, com o rascunho. "" = não há o que retomar."""
    with _lock:
        if not manha_pendente(agora):
            return ""
        c = _checkin(ler())
        passo = passo_do_checkin(c) if rascunho() else primeiro_passo(segunda, agora)  # o rascunho venceu: recomeça do que falta
        if passo:
            if rascunho():
                _rascunhar()
            _passo_manha("perguntado" if passo == "sono" else passo, agora)
        return passo


def bom_dia_terminou(agora: Optional[datetime] = None) -> None:
    """V9.6.5: o briefing da manhã acabou de ser falado: a pergunta do dia vem em seguida, sem esperar o horário."""
    agora = agora or datetime.now()
    if agora.hour < 14:
        _bom_dia["em"] = agora


def _logo_apos_o_bom_dia(agora: datetime) -> bool:
    em = _bom_dia.get("em")
    return em is not None and em.date() == agora.date() and MANHA_ESPERA <= agora - em < MANHA_VALE


def hora_de_perguntar(agora: datetime, hora: str, com_bom_dia: bool = False) -> str:
    """"" (não é hora), "como" ou "pausa". Uma vez por dia; passou de 4 h do horário, fica para amanhã."""
    with _lock:
        d = ler()
        c, hoje = _checkin(d), agora.date()
        if c["estado"] == "perguntado" and c["data"] and c["data"] < hoje.isoformat() and not c["avulso"]:
            _recusou(c, date.fromisoformat(c["data"]))  # ficou sem resposta: conta para perguntar menos, sem comentar
            c["estado"] = "sem_resposta"
            d["checkin"] = c
            gravar(d)
        aberto_por_ele = c["avulso"] and not (c["estado"] in {"perguntado", "dia"} and agora.timestamp() - c["em"] < RESPOSTA_S)
        if (c["data"] == hoje.isoformat() and not aberto_por_ele) or c["proximo"] > hoje.isoformat():
            return ""  # V9.6.5 (revisão do #266): o check-in que ELE abriu antes da hora não gasta a pergunta da manhã
    h, m = map(int, hora.split(":"))
    inicio = agora.replace(hour=h, minute=m, second=0, microsecond=0)
    if not inicio <= agora < inicio + PERGUNTA_POR and not (com_bom_dia and _logo_apos_o_bom_dia(agora)):
        return ""
    return "pausa" if c["recusas"] >= RECUSAS_PAUSA and not c["pausa"] else "como"


def marcar_perguntado(agora: Optional[datetime] = None, pausa: bool = False, manha: bool = False, passo: str = "sono", avulso: bool = False) -> None:
    """passo: por onde a da manhã começa. avulso: ele mesmo abriu; não conta como a pergunta do dia (se ela ainda não foi feita)."""
    agora = agora or datetime.now()
    _manha.clear()
    with _lock:
        d = ler()
        c = _checkin(d)
        avulso = avulso and (c["data"] != agora.date().isoformat() or c["avulso"])
        c.update(data=agora.date().isoformat(), em=agora.timestamp(), estado="pausa" if pausa else "ontem" if manha and passo == "ontem" else "perguntado",
                 proximo=c["proximo"] if avulso else "", manha=manha, avulso=avulso)
        if pausa:  # perguntou uma vez só; sem o "sim", volta uma vez por semana
            c.update(pausa=True, proximo=(agora.date() + timedelta(days=7)).isoformat())
        d["checkin"] = c
        gravar(d)


# ------------------------------------------------------------------ a pergunta da manhã (V9.6.5)
def _nota_5(dito: str) -> int:
    return int(dito) if dito.isdigit() else _NUMEROS[dito]


def _sem_enfeite(n: str) -> str:
    """A frase sem o "Jarvis" e sem o jeito de contar ("quem diria", "será que"...). Tira até a frase parar de mudar: com uma passada só,
    "quem diria, cara, dormi mal?" escapava (2ª revisão do #270)."""
    antes = ""
    while n != antes:
        antes, n = n, _ENFEITE.sub("", _ABERTURA.sub("", n))
    return n


def _miolos(texto: str, n: str) -> list[str]:
    """Os pontos de onde ele pode ter começado a contar: a frase, ela sem cada enfeite e o que vem depois de cada vírgula. A lista de enfeites
    nunca fica completa (3 revisões do #270); a vírgula resolve o resto. Depois de uma ordem ou de uma pergunta ("anota: ...") não vale."""
    achados = [n]
    while (menos := _ABERTURA.sub("", achados[-1])) != achados[-1] or (menos := _ENFEITE.sub("", achados[-1])) != achados[-1]:
        achados.append(menos)
    partes = [p for p in (_norm(x) for x in re.split(r"[,;:.!?…–—]+", texto or "")) if p]
    for i in range(1, len(partes)):
        antes = _sem_enfeite(" ".join(partes[:i]) + " ").strip()
        if _ORDEM.match(antes) or re.match(r"(?:anot|registr|escrev|adicion|traduz|corrig|repet)\w*\b", antes) or _PERGUNTA_CERTA.match(antes) or _PERGUNTA.match(antes):
            break
        achados.append(_sem_enfeite(" ".join(partes[i:])))
    return achados


def _energia_antes(n: str) -> Optional[tuple[int, str]]:
    """("minha energia é dois, dormi mal") -> (2, "dormi mal"). "Energia 2" sem "minha" só vale se o resto for da noite, do dia
    ou da festa dele ("energia 2 da casa" é conversa comum)."""
    m = _ENERGIA_ANTES.match(n)
    if not m:
        return None
    resto = _sem_enfeite(n[m.end():])
    dele = _FALA_DE_SONO.match(resto) or _FALA_DO_DIA.match(resto) or _FOI_SOLTO.match(resto) or _DEPOIS_DA_ENERGIA.match(resto)
    return None if m.group("seca") and not dele else (_nota_5(m.group("e")), resto)


def _conta_da_noite(texto: str, n: str) -> bool:
    return any(_FALA_DE_SONO.match(m) or _ENERGIA_FALADA.match(m) or _energia_antes(m) for m in _miolos(texto, n))


def _conta_do_dia(texto: str, n: str) -> bool:
    return bool(_FOI_SOLTO.match(_sem_enfeite(n))) or any(_FALA_DO_DIA.match(m) for m in _miolos(texto, n))


def e_pergunta(texto: str, n: str) -> bool:
    """Tem "?" e é mesmo uma pergunta para o JARVIS (não ele contando, com "né?" ou com a entonação de pergunta)."""
    if "?" not in (texto or ""):
        return False
    if _conta_da_noite(texto, n) or _conta_do_dia(texto, n):  # "sério que dormi mal?"
        return False
    n = re.sub(r"^jarvis\s+", "", n)
    resto = _ABERTURA.sub("", n)
    while m := _ENFEITE.match(resto):  # empilhado também: "quem diria, cara, o Bruno veio jantar?"
        resto = _ABERTURA.sub("", resto[m.end():])
        if m.group("certo") and (_CONTOU.match(resto) or _ACONTECEU.search(resto)):
            return False
    return any(_PERGUNTA_CERTA.match(p) or (_PERGUNTA.match(p) and not _RABICHO.search(p)) for p in (n, _ABERTURA.sub("", n), resto))  # "caramba, que horas são?"


def sono_na_frase(texto: str, solto: bool = False) -> dict[str, Any]:
    """{"sono": "bem", "energia": 4} do que a frase diz, ou {}. solto: fora da pergunta, só vale com "dormi" ou "energia"."""
    n = _RABICHO.sub("", _norm(texto or ""))
    m = _ENERGIA_RX.match(n)
    if m:
        return {"energia": _nota_5(m.group("e"))}
    if e_pergunta(texto, n):
        return {}
    n = _sem_enfeite(n)
    antes = _energia_antes(n)
    if antes:  # revisão do #268: "minha energia é 2, dormi mal" (a energia vem primeiro) não casava e ia para a conversa e a IA
        return {**(sono_na_frase(antes[1], solto=True) if antes[1] else {}), "energia": antes[0]}
    m = _SONO_RX.match(n) or _SONO_COMECO.match(n) or (None if solto else _SONO_NO_MEIO.search(n))
    if not m or (solto and "dormi" not in m.groupdict().get("antes", "") + m.group("q")):
        return {}
    q = next(nome for nome, rx in _QUALIDADE if re.fullmatch(rx, m.group("q")))
    e = _ENERGIA_NO_MEIO.search(n)
    return {"sono": q, **({"energia": _nota_5(e.group("e"))} if e else {})}


def sobrou(texto: str) -> bool:
    """"Energia 2, dormi mal e ontem foi cansativo": o dia não entra no registro da noite, e ele precisa saber disso."""
    n = _sem_enfeite(_RABICHO.sub("", _norm(texto or "")))
    antes = _energia_antes(n)
    if antes and antes[1] and "sono" not in sono_na_frase(texto, solto=True):
        return True
    palavras = n.split()
    restos = (" ".join(palavras[i:]) for i in range(1, len(palavras)))
    return any((_FALA_DO_DIA.match(r) or _FOI_SOLTO.match(r)) and not re.match(r"(?:\w+\s+){0,3}noite\b", r) for r in restos)  # "a noite foi ruim" é o sono, que entrou


def fala_de_sono(texto: str) -> bool:
    """Ele está contando da própria noite? Então é privado, mesmo que eu não entenda se foi boa ou ruim."""
    n = _norm(texto or "")
    return not e_pergunta(texto, n) and (bool(re.search(r"\bdormi\b", n)) or _conta_da_noite(texto, n))


def fala_do_dia(texto: str) -> bool:
    """Ele está contando como foi o próprio dia ou a festa, sem eu ter perguntado? Também fica só no diário."""
    n = _norm(texto or "")
    return not e_pergunta(texto, n) and _conta_do_dia(texto, n)


def e_pedido(texto: str, n: str) -> bool:
    """Com uma pergunta do diário aberta: isto é uma ordem ou uma pergunta para o JARVIS? Na dúvida, não é: a frase fica privada."""
    if e_pergunta(texto, n) or re.fullmatch(r"(?:bom\s+dia|boa\s+(?:tarde|noite)|oi|ola|obrigad[oa])(?:\s+senhor)?", n):
        return True
    n = _CUMPRIMENTO.sub("", n)
    if _CONTOU.match(n) or _conta_da_noite(texto, n) or _conta_do_dia(texto, n):
        return False
    if _ORDEM.match(n) or _ASSUNTO_DE_PEDIDO.match(n):
        return True
    if _ACONTECEU.search(n):
        return False
    from core.skills import registry

    return any(registry.parse_with(sk, n, texto) is not None for sk in registry.available() if not sk.sensivel)


def rascunho() -> Optional[dict[str, Any]]:
    """O que ele já respondeu nesta manhã e ainda não confirmou. Some sozinho, sem guardar nada."""
    with _lock:
        if _manha and time.monotonic() > _manha["ate"]:
            _manha.clear()
        return dict(_manha) or None


def _rascunhar(**campos: Any) -> None:
    with _lock:
        if not rascunho():
            _manha.update(sono="", energia=None, ontem="", dia=date.today().isoformat())
        _manha.update(campos, ate=time.monotonic() + ABERTO_S)


def renovar() -> str:
    """Perguntei de novo: a resposta falada volta a valer pelo tempo todo. Devolve o passo."""
    with _lock:
        d = ler()
        c = _checkin(d)
        passo = passo_do_checkin(c)
        if passo:
            c["em"] = datetime.now().timestamp()
            d["checkin"] = c
            gravar(d)
            if rascunho():
                _rascunhar()
        return passo


def descartar_rascunho() -> None:
    with _lock:
        _manha.clear()


def ontem_ja_contado(agora: Optional[datetime] = None) -> bool:
    ontem = ((agora or datetime.now()).date() - timedelta(days=1)).isoformat()
    return bool((ler()["days"].get(ontem) or {}).get("dia"))


def _passo_manha(estado: str, agora: Optional[datetime] = None, **c_extra: Any) -> None:
    agora = agora or datetime.now()
    with _lock:
        d = ler()
        c = _checkin(d)
        c.update(data=agora.date().isoformat(), em=agora.timestamp(), estado=estado, manha=True, **c_extra)
        d["checkin"] = c
        gravar(d)


def responder_manha(resposta: dict[str, Any], segunda: bool = True) -> str:
    """Anota no rascunho e devolve o próximo passo: "ontem", "confirmar" ou "" (não sobrou nada para guardar)."""
    passo = passo_do_checkin(_checkin(ler()))
    if passo == "ontem" and ("sono" in resposta or "energia" in resposta):  # voltou ao sono no meio da outra pergunta: ela continua
        _rascunhar(**{k: resposta[k] for k in ("sono", "energia") if resposta.get(k)})
        _passo_manha("ontem")
        return "ontem"
    if "sono" in resposta or "energia" in resposta:
        if resposta.get("sono") and resposta["sono"] not in SONO:
            raise ValueError("Não conheço essa resposta.")
        _rascunhar(**{k: resposta[k] for k in ("sono", "energia") if resposta.get(k)})
    elif resposta.get("ontem"):
        _rascunhar(ontem=_limpo(resposta["ontem"], 200))
    if passo == "sono" and segunda and not ontem_ja_contado():
        _passo_manha("ontem", **({"recusas": 0, "proximo": "", "pausa": False} if rascunho() else {}))
        return "ontem"
    if not rascunho():  # pulou as duas: conta como "hoje não"
        hoje_nao()
        return ""
    _passo_manha("confirmar", recusas=0, proximo="", pausa=False)
    return "confirmar"


def guardar_manha(agora: Optional[datetime] = None) -> None:
    """O "sim": o sono entra no dia de hoje, e o relato no dia de ontem, cada um com a data dele e a fonte."""
    agora = agora or datetime.now()
    with _lock:
        r = rascunho()
        if not r:
            raise ValueError("Essas respostas já tinham vencido. Nada foi guardado.")
        dia = date.fromisoformat(r["dia"])
        d = ler()
        fonte = f"pergunta da manhã de {_dia(r['dia'])}"
        if r["sono"] or r["energia"]:
            _por_no_dia(d, dia, agora, fonte, sono=r["sono"], energia=r["energia"])
        if r["ontem"]:
            _por_no_dia(d, dia - timedelta(days=1), agora, fonte, dia=r["ontem"])
        c = _checkin(d)
        c.update(data=r["dia"], estado="respondido", proximo="")
        d["checkin"] = c
        gravar(d)
        _manha.clear()


def _por_no_dia(d: dict[str, Any], quando: date, agora: datetime, fonte: str, **campos: Any) -> None:
    e = d["days"].setdefault(quando.isoformat(), {"at": agora.strftime("%H:%M") if quando == agora.date() else "23:59"})
    novos = {k: v for k, v in campos.items() if v}
    _fonte_de(e, novos, fonte)
    e.update(novos)


_CAMPOS = ("sono", "energia", "estado", "score", "dia")


def _fonte_antiga(e: dict[str, Any]) -> dict[str, str]:
    """A fonte única dos primeiros registros da 9.6.5: só para o campo que ela explica. Na dúvida, nenhum: não invento de onde veio."""
    f = e.get("fonte") or ""
    noite, dia = [k for k in ("sono", "energia") if e.get(k)], ["dia"] if e.get("dia") else []
    if f.startswith(("registro de sono", "o senhor me disse")):
        return {k: f for k in noite}
    if f.startswith("o senhor contou"):  # o check-in pergunta como ele está e como foi o dia: os dois vêm daí (revisão do #270)
        return {k: f for k in (["estado"] if e.get("estado") else []) + dia}
    return {} if noite and dia else {k: f for k in noite or dia if f}  # a da manhã vale para a noite ou para ontem: com os dois, não sei


def _fonte_de(e: dict[str, Any], campos: Any, fonte: str) -> None:
    """V9.6.5 (revisão do #266): a fonte é de cada campo. Uma só para o dia fazia o relato da noite "vir" da pergunta da manhã."""
    antigas = _fonte_antiga(e)
    e.pop("fonte", None)
    e.setdefault("fontes", antigas).update({k: fonte for k in campos})


def _fontes_na_tela(e: dict[str, Any]) -> str:
    """"registro de sono", ou "sono: …; dia: …" quando vieram de lugares diferentes."""
    nomes = {"sono": "sono", "energia": "energia", "estado": "como estava", "score": "humor", "dia": "dia"}
    fontes = e["fontes"] if "fontes" in e else _fonte_antiga(e)
    ha = [k for k in _CAMPOS if e.get(k) and not (k == "score" and e.get("estado"))]  # com o "como estava", a nota é só a conta dele
    tem = {k: fontes[k] for k in ha if fontes.get(k)}
    # revisão do #268: campo sem fonte ganhava "o senhor contou no check-in", que ninguém tinha dito. Agora fica sem
    if len(set(tem.values())) <= 1 and len(tem) == len(ha):
        return next(iter(tem.values()), "")
    junto: dict[str, list[str]] = {}
    for k, f in tem.items():
        junto.setdefault(f, []).append(nomes[k])
    return "; ".join(f"{' e '.join(ks)}: {f}" for f, ks in junto.items())


def anotar_sono(sono: str = "", energia: Optional[int] = None, agora: Optional[datetime] = None) -> None:
    """"Dormi bem, energia 4", dito por conta própria: já é o pedido dele, então entra direto."""
    agora = agora or datetime.now()
    if sono and sono not in SONO:
        raise ValueError("Não conheço essa resposta.")
    with _lock:
        d = ler()
        _por_no_dia(d, agora.date(), agora, f"o senhor me disse às {agora:%H:%M}", sono=sono, energia=energia)
        c = _checkin(d)
        if c["manha"] and c["data"] == agora.date().isoformat() and c["estado"] == "perguntado":
            c.update(estado="respondido", recusas=0, proximo="", pausa=False)  # já contou: a pergunta da manhã não fica pendente
            d["checkin"] = c
        gravar(d)


def trazer_sono(registros_antigos: dict[str, Any]) -> dict[str, Any]:
    """Os registros de sono de antes ficavam em texto puro (data/sono.json): entram no diário cifrado.

    Devolve os que não consegui trazer, para quem chama não apagar. O que o diário já diz daquele dia vale mais e fica."""
    troca = {"otimo": "muito bem", "razoavel": "mais ou menos", "pessimo": "muito mal"}
    ficam: dict[str, Any] = {}
    with _lock:
        d, mudou = ler(), False
        for dia, r in registros_antigos.items():
            try:
                quando = datetime.fromisoformat(dia)
                q = troca.get(r.get("q"), r.get("q")) or ""
                energia = int(r.get("energia") or 0)
            except (AttributeError, TypeError, ValueError):
                ficam[dia] = r
                continue
            if (q and q not in SONO) or not 0 <= energia <= 5 or not (q or energia):
                ficam[dia] = r
                continue
            e = d["days"].get(quando.date().isoformat()) or {}
            novo = {k: v for k, v in (("sono", q), ("energia", energia)) if v and not e.get(k)}
            if novo:
                _por_no_dia(d, quando.date(), quando, "registro de sono", **novo)
                mudou = True
        if mudou:
            gravar(d)
    return ficam


def responder(estado: str, agora: Optional[datetime] = None, segunda: bool = True) -> None:
    if estado not in ESTADOS:
        raise ValueError("Não conheço essa resposta.")
    agora = agora or datetime.now()
    with _lock:
        d = ler()
        dia = agora.date().isoformat()
        e = dict(d["days"].get(dia) or {})
        e.pop("score", None)
        _fonte_de(e, ["estado"], "o senhor contou no check-in")
        e.update(estado=estado, at=agora.strftime("%H:%M"))
        if estado in _NOTA:
            e["score"] = _NOTA[estado]
        d["days"][dia] = e
        c = _checkin(d)
        c["avulso"] = c["avulso"] and c["data"] == dia
        c.update(data=dia, em=agora.timestamp(), estado="dia" if segunda and estado != "com_dor" else "respondido", recusas=0, proximo="", pausa=False)
        d["checkin"] = c
        gravar(d)


def anotar_nota(nota: int, quando: Optional[datetime] = None) -> None:
    """"Meu humor hoje é 3": responde também ao check-in de hoje, sem perguntar de novo."""
    quando = quando or datetime.now()
    with _lock:
        d = ler()
        dia = quando.date().isoformat()
        e = dict(d["days"].get(dia) or {})
        e.pop("estado", None)
        _fonte_de(e, ["score"], f"o senhor me disse às {quando:%H:%M}")
        e["fontes"].pop("estado", None)
        e.update(score=nota, at=quando.strftime("%H:%M"))
        d["days"][dia] = e
        if dia == date.today().isoformat():
            c = _checkin(d)
            c.update(data=dia, estado="respondido", recusas=0, proximo="", pausa=False)
            d["checkin"] = c
        gravar(d)


def contar_dia(texto: str, agora: Optional[datetime] = None) -> None:
    agora = agora or datetime.now()
    limpo = _limpo(texto, 200)
    with _lock:
        d = ler()
        dia = agora.date().isoformat()
        if limpo:
            _por_no_dia(d, agora.date(), agora, "o senhor contou no check-in", dia=limpo)
        c = _checkin(d)
        c.update(data=dia, estado="respondido", proximo="")
        d["checkin"] = c
        gravar(d)


def hoje_nao(agora: Optional[datetime] = None) -> None:
    """Encerra o check-in de hoje. Pular a segunda pergunta não é recusa: a primeira já foi respondida."""
    agora = agora or datetime.now()
    with _lock:
        d = ler()
        c = _checkin(d)
        if c["data"] == agora.date().isoformat() and (c["estado"] == "dia" or (c["estado"] in {"ontem", "confirmar"} and rascunho())):
            c["estado"] = "respondido"
        elif not (c["estado"] == "recusado" and c["data"] == agora.date().isoformat()):
            _recusou(c, agora.date())
            c.update(estado="recusado", avulso=False)  # "hoje não" vale para o dia todo
        c["data"] = agora.date().isoformat()
        d["checkin"] = c
        gravar(d)
        _manha.clear()


def _resposta_da_manha(passo: str, texto: str, n: str) -> Optional[dict[str, Any]]:
    if n in _HOJE_NAO and not (passo != "confirmar" and n in _PULA_UMA):
        return {"nao": "1"}
    if passo != "confirmar" and n in _PULA_UMA:
        return {"pular": "1"}
    if e_relato(n) or e_sintoma(n):
        return None  # é um sintoma: vai para o Modo Sintoma, também privado
    if e_pedido(texto, n):
        return None
    if passo == "sono":  # não entendi se foi bem ou mal: pergunto de novo, e a frase não sai daqui
        return sono_na_frase(texto) or {"repete": "1"}
    if sono := sono_na_frase(texto, solto=True):
        return sono
    if passo == "ontem":
        return {"repete": "1"} if n in {"sim", "nao sei dizer", "foi", "isso"} else {"ontem": _limpo(texto, 200)}
    # na confirmação, contar de novo corrige só o dia de ontem; o sono do rascunho fica. "sim" e "não" são do core/confirm.py
    novo = _limpo(_CORRIGE.sub("", texto), 200)
    m = _norm(novo)
    return {"ontem": novo} if _ONTEM.match(m) or _CONTOU.match(m) or _ACONTECEU.search(m) else {"repete": "1"}


def resposta_ao_checkin(texto: str) -> Optional[dict[str, Any]]:
    """O que a frase responde ao check-in aberto, ou None."""
    passo = checkin_aberto()
    n = re.sub(r"^jarvis\s+", "", _norm(texto or ""))
    if not passo or not n:
        return None
    if passo in {"sono", "ontem", "confirmar"}:
        return None if aberto() else _resposta_da_manha(passo, texto, n)
    if passo == "dia" and aberto() and (n in _HOJE_NAO or not _DIA.match(n)):
        return None  # há um relato aberto: "não" e "pular" são para ele
    if n in _HOJE_NAO:
        return {"nao": "1"}
    e = estado_na_frase(texto) if passo == "como" else ""
    if e:
        return {"estado": e}
    if e_relato(n) or e_sintoma(n) or fala_de_sono(texto) or e_pedido(texto, n):
        return None
    return {"dia": _limpo(texto, 200)} if passo == "dia" else {"repete": "1"}


# ------------------------------------------------------------------ o que aparece na tela (nunca na voz)
def _dia(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}"


def _festa(iso: str) -> str:
    """"Natal", "Aniversário da Ana" ou "": a data especial daquele dia, para a tela."""
    from modules import datas_especiais

    try:
        return datas_especiais.nome(date.fromisoformat(iso), com_pessoas=True)
    except ValueError:
        return ""


def texto_dor(x: dict[str, Any]) -> str:
    nivel = f", nível {x['nivel']}," if x["nivel"] is not None else ""
    return f"Você relatou {oque(x)}{nivel} em {_dia(x['em'])}"


def _prazo_na_tela(e: dict[str, Any], dia: str, prazo: int) -> dict[str, Any]:
    sai = _sai_em(e, dia, prazo)
    return {"vale_ate": sai.isoformat() if sai else "", "guardado": bool(e.get("guardado")), "pode_sair": bool(e.get("pode_sair"))}


def _versao(r: dict[str, Any]) -> str:
    """Muda quando muda algo que a prévia mostra. A data de saída fica fora: ela anda sozinha à meia-noite."""
    return hashlib.sha256(json.dumps({k: v for k, v in r.items() if k != "vale_ate"}, sort_keys=True).encode()).hexdigest()[:16]


def registros(d: Optional[dict[str, Any]] = None) -> list[dict[str, Any]]:
    d = d or ler()
    out = []
    for x in d["dores"]:
        extra = [f"desde: {x['desde']}"] if x.get("desde") else []
        tipo = x.get("tipo") or "dor"
        extra += [f"{TIPOS[tipo][3]}: {x['tomou']}"] if x.get("tomou") else []
        out.append({"id": x["id"], "tipo": "dor", "em": x["em"], "texto": texto_dor(x), "detalhe": " · ".join(extra), "nivel": x["nivel"],
                    "sintoma": tipo, "qual": x.get("qual", ""), "regioes": x["regioes"], "desde": x.get("desde", ""), "tomou": x.get("tomou", ""),
                    **_prazo_na_tela(x, x["em"], GUARDA_DOR_DIAS), "corrigido": bool(x.get("corrigido"))})
    for dia, e in d["days"].items():
        disse = [f"dormiu {e['sono']}"] if e.get("sono") in SONO else []
        disse += [f"estava com energia {e['energia']} de 5"] if e.get("energia") else []
        disse += [f"estava {ESTADOS[e['estado']]}"] if e.get("estado") in ESTADOS else []
        texto = f"Você disse que {' e '.join(disse)}" if disse else f"Você deu nota {e['score']} de 5 para o humor" if e.get("score") else "Você contou sobre o dia"
        out.append({"id": f"dia-{dia}", "tipo": "dia", "em": f"{dia}T{e.get('at') or '00:00'}", "texto": f"{texto} em {_dia(dia)}",
                    "detalhe": f"“{e['dia']}”" if e.get("dia") else "", "estado": e.get("estado", ""), "dia": e.get("dia", ""),
                    "sono": e.get("sono", ""), "energia": e.get("energia"), "fonte": _fontes_na_tela(e), "festa": _festa(dia),
                    **_prazo_na_tela(e, dia, GUARDA_DIA_DIAS), "corrigido": bool(e.get("corrigido"))})
    por_id = {x["id"]: x for x in d["dores"]}
    for c in d["consulta"]:
        xs = sorted((por_id[i] for i in c["dores"] if i in por_id), key=lambda x: x["em"])
        if xs:
            out.append({"id": c["id"], "tipo": "consulta", "em": c["em"], "texto": f"Para a consulta: {nome_grupo(c['grupo'])}",
                        "detalhe": "; ".join(_dia(x["em"]) + (f" nível {x['nivel']}" if x["nivel"] is not None else "") for x in xs), "vale_ate": "", "corrigido": False,
                        "dores": [x["id"] for x in xs]})
    for r in out:
        r["versao"] = _versao(r)
    return sorted(out, key=lambda r: r["em"], reverse=True)


def _originais(d: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {**{f"dia-{k}": e for k, e in d["days"].items()}, **{x["id"]: x for x in d["dores"]}}


def a_vencer(d: dict[str, Any]) -> list[str]:
    """Os que saem sozinhos em breve, o senhor ainda não resolveu e é dia de mostrar.

    Aparecem no dia do aviso (AVISA_DIAS antes, já com os do mês) e, sem decisão, mais uma vez a LEMBRA_DIAS da saída."""
    orig, agora, hoje = _originais(d), date.today(), date.today().isoformat()
    falta = {r["id"]: (date.fromisoformat(r["vale_ate"]) - agora).days for r in registros(d) if r["vale_ate"] and not r["pode_sair"]}
    novos = [i for i in falta if not orig[i].get("avisado")]
    vistos = [i for i in falta if orig[i].get("avisado") and orig[i]["avisado"] < hoje and not orig[i].get("lembrado")]
    mostra = {i for i in falta if hoje in (orig[i].get("avisado"), orig[i].get("lembrado"))}
    for grupo, dias in ((novos, AVISA_DIAS), (vistos, LEMBRA_DIAS)):
        if any(falta[i] <= dias for i in grupo):
            mostra |= {i for i in grupo if falta[i] <= AVISA_JUNTO}
    return [i for i in falta if i in mostra]


def _perto(sai: Optional[date]) -> bool:
    return sai is not None and (sai - date.today()).days <= AVISA_JUNTO


def consultas_junto(d: dict[str, Any], ids: list[str]) -> list[str]:
    """As anotações para a consulta que somem se estes registros saírem: ela é feita das dores, e sem nenhuma não sobra nada.
    As dores já liberadas só contam se também estão de saída (_perto): uma que ainda fica meses segura a anotação."""
    saem = set(ids) | {x["id"] for x in d["dores"] if x.get("pode_sair") and _perto(_sai_em(x, x["em"], GUARDA_DOR_DIAS))}
    return [r["texto"] for r in registros(d) if r["tipo"] == "consulta" and set(ids) & set(r["dores"]) and set(r["dores"]) <= saem]


def _conferir(d: dict[str, Any], versoes: dict[str, str]) -> None:
    """Todos existem e estão como a tela mostrou? Senão KeyError, e quem chama não muda nada."""
    agora = {r["id"]: r["versao"] for r in registros(d)}
    if not versoes or any(agora.get(i) != v for i, v in versoes.items()):
        raise KeyError("a lista mudou")


def prazo(versoes: dict[str, str], acao: str) -> None:
    """"avisado" (a tela mostrou que vão sair), "guardar" (sem prazo), "pode_sair" (na data, sem avisar de novo) ou "desfazer"."""
    with _lock:
        d = ler()
        orig = _originais(d)
        hoje = date.today().isoformat()
        if acao == "avisado":  # marca o dia do aviso e, depois, o do lembrete; o que sumiu nesse meio-tempo não importa
            mudou = False
            for e in (orig[i] for i in versoes if i in orig):
                chave = "avisado" if not e.get("avisado") else "lembrado"
                if not e.get(chave) and e.get("avisado") != hoje:
                    e[chave], mudou = hoje, True
            if mudou:
                gravar(d)
            return
        _conferir(d, versoes)
        if set(versoes) - set(orig):
            raise ValueError("A anotação da consulta não tem prazo próprio.")
        # V9.6.3 (revisão do #229): guardado não tem vale_ate e passava pela trava abaixo; com o prazo já vencido, sairia na mesma hora
        if acao == "pode_sair" and any(orig[i].get("guardado") for i in versoes):
            raise ValueError("Esse registro está guardado sem prazo. Volte ao prazo primeiro.")
        # liberada com meses de folga, a dor sairia sem outro aviso, e a anotação da consulta junto, em silêncio
        vale = {r["id"]: r["vale_ate"] for r in registros(d)}
        if acao == "pode_sair" and any(vale[i] and not _perto(date.fromisoformat(vale[i])) for i in versoes):
            raise ValueError("Ainda falta muito para esse registro sair. Eu aviso quando estiver perto.")
        for i in versoes:
            for k in ("guardado", "pode_sair"):
                orig[i].pop(k, None)
            if acao == "desfazer":  # recomeça do aviso: o prazo vencido enquanto estava guardado não apaga na hora
                orig[i].pop("avisado", None)
                orig[i].pop("lembrado", None)
            else:
                orig[i]["guardado" if acao == "guardar" else "pode_sair"] = True
                orig[i].setdefault("avisado", hoje)
        gravar(d)


def corrigir(ident: str, mudanca: dict[str, Any]) -> None:
    with _lock:
        d = ler()
        if ident.startswith("dia-"):
            e = d["days"].get(ident[4:])
            if e is None:
                raise KeyError(ident)
            if mudanca.get("estado"):
                if mudanca["estado"] not in ESTADOS:
                    raise ValueError("Não conheço essa resposta.")
                e["estado"] = mudanca["estado"]
                e.pop("score", None)
                if e["estado"] in _NOTA:
                    e["score"] = _NOTA[e["estado"]]
            if mudanca.get("sono"):
                if mudanca["sono"] not in SONO:
                    raise ValueError("Não conheço essa resposta.")
                e["sono"] = mudanca["sono"]
            if mudanca.get("energia") is not None:
                if not 1 <= int(mudanca["energia"]) <= 5:
                    raise ValueError("A energia vai de 1 a 5.")
                e["energia"] = int(mudanca["energia"])
            if mudanca.get("dia") is not None:
                e["dia"] = _limpo(mudanca["dia"], 200)
        else:
            e = next((x for x in d["dores"] if x["id"] == ident), None)
            if e is None:
                raise KeyError(ident)
            if mudanca.get("nivel") is not None:
                if not 0 <= int(mudanca["nivel"]) <= 10:
                    raise ValueError("O nível vai de 0 a 10.")
                e["nivel"] = int(mudanca["nivel"])
            if mudanca.get("regioes") is not None:
                if any(r not in REGIOES for r in mudanca["regioes"]) or (e["regioes"] and not mudanca["regioes"]):
                    raise ValueError("Escolha pelo menos um lugar do corpo.")
                e["regioes"] = list(dict.fromkeys(mudanca["regioes"]))
            for k in ("desde", "tomou"):
                if mudanca.get(k) is not None:
                    e[k] = _limpo(mudanca[k])
        e["corrigido"] = datetime.now().isoformat(timespec="minutes")
        d.pop("sugestao", None)  # foi calculada com o dado antigo
        gravar(d)


def apagar(versoes: dict[str, str]) -> int:
    """Apaga exatamente estes registros, como a prévia mostrou; se algum sumiu ou mudou, não apaga nenhum (KeyError)."""
    ids = set(versoes)
    with _lock:
        d = ler()
        _conferir(d, versoes)
        d["days"] = {k: v for k, v in d["days"].items() if f"dia-{k}" not in ids}
        d["dores"] = [x for x in d["dores"] if x["id"] not in ids]
        d["consulta"] = [c for c in d["consulta"] if c["id"] not in ids]
        d.pop("sugestao", None)
        gravar(d)
        return len(ids)


def apagar_tudo() -> int:
    with _lock:
        d = ler()
        n = len(registros(d))
        fechar()
        gravar(_arrumar({"checkin": d["checkin"]}))  # só o relógio do check-in, para não perguntar de novo hoje
        return n


def semana(agora: Optional[datetime] = None) -> str:
    """Resumo simples dos últimos 7 dias, só com o que foi contado. Vai para a tela, nunca para a voz."""
    hoje = (agora or datetime.now()).date()
    inicio = (hoje - timedelta(days=6)).isoformat()
    d = ler()
    dias = [e for k, e in d["days"].items() if inicio <= k <= hoje.isoformat()]
    frases = []
    conta: dict[str, int] = {}
    for e in dias:
        nome = ESTADOS.get(e.get("estado", ""))
        if nome:
            conta[nome] = conta.get(nome, 0) + 1
    if conta:
        total = sum(conta.values())
        frases.append(f"Em {total} {'dia' if total == 1 else 'dias'} de check-in: " + ", ".join(f"{k} em {v}" for k, v in sorted(conta.items(), key=lambda x: -x[1])) + ".")
    notas = [int(e["score"]) for e in dias if e.get("score") and not e.get("estado")]
    if notas:
        media = str(round(sum(notas) / len(notas), 1)).replace(".", ",")
        frases.append(f"Humor anotado em {len(notas)} {'dia' if len(notas) == 1 else 'dias'}, média {media} de 5.")
    noites = [e["sono"] for e in dias if e.get("sono") in SONO]
    energia = [int(e["energia"]) for e in dias if e.get("energia")]
    if noites:
        frases.append(f"Dormiu bem em {sum(SONO[q] >= 4 for q in noites)} de {len(noites)} {'noite anotada' if len(noites) == 1 else 'noites anotadas'}.")
    if energia:
        frases.append(f"Energia média: {str(round(sum(energia) / len(energia), 1)).replace('.', ',')} de 5.")
    dores = [x for x in d["dores"] if inicio <= x["em"][:10] <= hoje.isoformat()]
    outros: dict[str, set[str]] = {}
    for x in dores:
        if x.get("tipo"):
            outros.setdefault(nome_grupo(grupos(x)[0]), set()).add(x["em"][:10])
    dores = [x for x in dores if not x.get("tipo")]
    if dores:
        n = len({x["em"][:10] for x in dores})
        onde = list(dict.fromkeys(CORPO[base(r)][0] for x in dores for r in x["regioes"]))
        frases.append(f"Dor relatada em {n} {'dia' if n == 1 else 'dias'}" + (f": {', '.join(onde)}." if onde else "."))
    if outros:
        frases.append("Também contou: " + ", ".join(f"{k} em {len(v)} {'dia' if len(v) == 1 else 'dias'}" for k, v in outros.items()) + ".")
    festas = [f"{nome} ({_dia(k)})" for k in sorted(d["days"]) if inicio <= k <= hoje.isoformat() and (nome := _festa(k))]
    if frases and festas:  # V9.6.5: só lembra a data; não comenta se foi um dia bom ou ruim
        frases.append(f"Nesses dias: {', '.join(festas)}.")
    return " ".join(frases) or "Ainda não há registros nesta semana."


# ------------------------------------------------------------------ sigilo da frase
def privada(texto: str) -> bool:
    """Esta frase é um relato ou uma resposta do diário? Então não vai para log, conversa nem busca."""
    from modules import wellbeing

    n = _norm(texto or "")
    return bool(sono_na_frase(texto, solto=True) or fala_de_sono(texto) or fala_do_dia(texto) or e_relato(n) or e_sintoma(n) or emergencia(texto) or wellbeing.crisis_reply(texto) or wellbeing.e_humor(n)
                or interpretar(texto) is not None or resposta_ao_checkin(texto))


def para_registro(texto: str) -> str:
    """A frase como pode aparecer em log e eventos: o que é da saúde do senhor vira só "(assunto de saúde)"."""
    from modules import rota_ia

    n = _norm(texto or "")
    if re.search(r"\bdatas?\s+(?:especia|importante|marcada)", n):  # V9.6.5: o nome e o dia não ficam no registro
        return "(data especial)"
    meu = rota_ia._EU.search(n) and re.search(rf"\b(?:{rota_ia._SAUDE})\b", n)  # noqa: SLF001
    return SIGILO if meu or privada(texto) else texto


def com_visita() -> bool:
    """Há outra pessoa usando a central (modo família, mesmo no pedido liberado pelo rosto)?"""
    from modules import access

    return bool(access.familia()) or access.is_restricted()
