"""V9.6.2: Modo Fã — o JARVIS entra no clima de um filme e conta o tempo até a sessão do senhor.

Primeiro uso: Vingadores: Doomsday (no Brasil, "Vingadores: Doutor Destino"), sessão no sábado 19/12/2026 às 10:15
no Cinemark Tietê. O modo é reutilizável: o título, a data e o cinema mudam por voz ou em Configurações › Modo Fã.

O estado fica nas preferências (chave "modo_fa"), para valer no PC, no site e no celular. A tela de bloqueio só vê
o mínimo (ligado, título e horário: public_view), nunca o cinema, a sala nem o assento.

Marcos avisados uma vez cada: 30 dias, 7 dias, 24 horas, hora de sair de casa, 1 hora e a hora da sessão. Um marco
que já passou quando o modo foi ligado não é falado atrasado (só vale dentro da janela de cada um).
"""
from __future__ import annotations

import copy
import logging
import random
import re
from datetime import date, datetime, timedelta
from typing import Any, Optional

log = logging.getLogger("jarvis.modo_fa")

KEY = "modo_fa"
TITULO_PADRAO = "Vingadores: Doomsday"
ESTREIA_PADRAO = "2026-12-17"  # estreia no Brasil (nos EUA, 18/12)
SAIR_OPCOES = (0, 30, 45, 60, 90, 120)
TEXTO_MAX = 60
IMPRESSAO_MAX = 200

CHECKLIST = (
    ("ingresso", "Ingresso"),
    ("documento", "Documento"),
    ("transporte", "Transporte"),
    ("pipoca", "Pipoca"),
    ("antecedencia", "Chegar com antecedência"),
    ("silencioso", "Celular no silencioso"),
)
_CHECK_KEYS = tuple(k for k, _ in CHECKLIST)

DEFAULT: dict[str, Any] = {
    "ativo": False,
    "titulo": TITULO_PADRAO,
    "estreia": ESTREIA_PADRAO,
    "sessao": "",            # "AAAA-MM-DDTHH:MM" (vazio = conta até a estreia)
    "cinema": "",
    "sala": "",
    "assento": "",
    "sair_antes_min": 60,    # aviso "hora de sair" (0 = sem aviso)
    "checklist": {k: False for k in _CHECK_KEYS},
    "inicio": "",            # quando o modo foi ligado (barra de progresso da missão)
    "marcos": [],            # marcos já avisados para ESTA sessão
    "assistido": False,
    "voz_sombria": True,     # V9.6.3: voz mais grave e lenta enquanto o modo está ligado
    "escudo_spoiler": True,  # V9.6.3: esconde manchetes do filme até o senhor assistir
    # V9.6.3: pós-sessão (quando o senhor disse "já assisti", a nota de 0 a 10 e o que achou)
    "assistido_em": "",
    "nota": None,
    "impressao": "",
    "cena": "",              # V9.6.3: a cena favorita (fica só aqui e na memória; nunca vai para o roteiro)
}

# (id, segundos antes da sessão, janela em que ainda vale avisar)
MARCOS = (
    ("30d", 30 * 86400, 12 * 3600),
    ("7d", 7 * 86400, 6 * 3600),
    ("24h", 86400, 2 * 3600),
    ("1h", 3600, 10 * 60),
    ("agora", 0, 15 * 60),
)

NIVEIS = ((30 * 86400, 1, "baixo"), (7 * 86400, 2, "moderado"), (86400, 3, "elevado"), (3600, 4, "crítico"))

_WEEK = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]

# V9.6.2: tom do tema Doomsday. O senhor pediu o JARVIS "meio de terror, pra colocar medo": frases próprias (nada
# copiado do filme), curtas e sem perder o "senhor". Uma delas entra no fim das falas de contagem.
# V9.6.3: "ele não tá com o tom ameaçador": as frases eram mais de suspense do que de ameaça. Agora falam como um
# tirano de ferro que já decidiu o destino de todos (ordem, sentença, nenhuma saída), e a voz fica mais grave e
# lenta enquanto o modo está ligado (voice_shift, usado pelo modules/tts.py).
SOMBRIAS = (
    "Ajoelhe-se. O fim já tem data marcada.",
    "Nenhum herói estará a salvo. Nenhum.",
    "O ferro não esquece. E o ferro não perdoa.",
    "Cada segundo que passa é um passo para a ruína.",
    "Quando o relógio zerar, não haverá misericórdia.",
    "Os fracos já começaram a fugir.",
    "O mundo vai se curvar. E o senhor, na primeira fila.",
    "Resistir é inútil. A sentença já foi dada.",
    "A máscara de ferro observa cada segundo.",
    "O trono aguarda. E ele não tolera atrasos.",
)


def sombria(rng: Optional[random.Random] = None) -> str:
    return (rng or random).choice(SOMBRIAS)


# V9.6.3: quanto a voz desce com o modo ligado (velocidade multiplicada e tom em Hz somado ao do estilo escolhido)
# Primeiro foi 0,9 e -10 Hz: no PC do senhor (voz Antonio, estilo natural) ficou em -13 Hz e 14% mais lenta e a voz
# soou "estranha", meio robótica. Agora desce pouco: -5 Hz e 9% mais lenta no estilo natural; o medo fica nas frases.
VOZ_SOMBRIA_VELOCIDADE = 0.95
VOZ_SOMBRIA_TOM_HZ = -2


def voice_shift(all_prefs: Optional[dict]) -> Optional[tuple[float, int]]:
    """(velocidade, tom em Hz) da voz sombria, ou None quando o modo está desligado, já assistido ou sem a voz."""
    raw = (all_prefs or {}).get(KEY)
    if not isinstance(raw, dict) or not raw.get("ativo") or raw.get("assistido"):
        return None
    if raw.get("voz_sombria", True) is False:
        return None
    return VOZ_SOMBRIA_VELOCIDADE, VOZ_SOMBRIA_TOM_HZ


# ------------------------------------------------------------------ estado
def normalize(raw: Optional[dict]) -> dict:
    """Junta com o padrão e calcula o "alvo" (sessão, ou a estreia à meia-noite)."""
    st = copy.deepcopy(DEFAULT)
    for k, v in (raw or {}).items():
        if k in st:
            st[k] = v
    check = {k: bool((raw or {}).get("checklist", {}).get(k, False)) for k in _CHECK_KEYS} \
        if isinstance((raw or {}).get("checklist"), dict) else {k: False for k in _CHECK_KEYS}
    st["checklist"] = check
    st["marcos"] = [m for m in st.get("marcos") or [] if isinstance(m, str)]
    alvo = target(st)
    st["alvo"] = alvo.strftime("%Y-%m-%dT%H:%M") if alvo else ""
    st["dia_todo"] = not st.get("sessao")
    return st


def target(st: dict) -> Optional[datetime]:
    for field, fmt in (("sessao", "%Y-%m-%dT%H:%M"), ("estreia", "%Y-%m-%d")):
        value = (st.get(field) or "").strip()
        if value:
            try:
                return datetime.strptime(value[:16] if field == "sessao" else value[:10], fmt)
            except ValueError:
                continue
    return None


def get() -> dict:
    from modules import prefs

    return normalize(prefs.get_all().get(KEY))


def save(st: dict) -> dict:
    from modules import prefs

    clean = {k: v for k, v in normalize(st).items() if k in DEFAULT}
    prefs.update(**{KEY: clean})
    return normalize(clean)


def public(raw: Optional[dict]) -> dict:
    """O que a tela de bloqueio pode ver: sem cinema, sala, assento nem checklist."""
    st = normalize(raw)
    return {k: st[k] for k in ("ativo", "titulo", "alvo", "dia_todo", "assistido")}


def validate(value: Any) -> tuple[Optional[str], Optional[dict]]:
    """Valida o que vem da tela (PATCH /api/prefs). Devolve (erro, estado limpo)."""
    if not isinstance(value, dict):
        return "modo_fa deve ser um objeto.", None
    st = normalize(value)
    for field in ("titulo", "cinema", "sala", "assento"):
        v = st.get(field)
        if not isinstance(v, str):
            return f"modo_fa.{field} deve ser um texto.", None
        st[field] = " ".join(v.split())[:TEXTO_MAX]
    if not st["titulo"]:
        st["titulo"] = TITULO_PADRAO
    if st["sessao"]:
        try:
            datetime.strptime(str(st["sessao"])[:16], "%Y-%m-%dT%H:%M")
        except ValueError:
            return "modo_fa.sessao deve ser data e hora (AAAA-MM-DDTHH:MM).", None
        st["sessao"] = str(st["sessao"])[:16]
    try:
        datetime.strptime(str(st["estreia"])[:10], "%Y-%m-%d")
    except ValueError:
        return "modo_fa.estreia deve ser uma data (AAAA-MM-DD).", None
    if st["sair_antes_min"] not in SAIR_OPCOES or isinstance(st["sair_antes_min"], bool):
        return f"modo_fa.sair_antes_min deve ser {list(SAIR_OPCOES)}.", None
    st["ativo"] = bool(st["ativo"])
    st["assistido"] = bool(st["assistido"])
    st["voz_sombria"] = bool(st["voz_sombria"])
    st["escudo_spoiler"] = bool(st["escudo_spoiler"])
    nota = st.get("nota")
    if nota is not None and (isinstance(nota, bool) or not isinstance(nota, int) or not 0 <= nota <= 10):
        return "modo_fa.nota deve ser um número de 0 a 10.", None
    if not isinstance(st.get("impressao"), str) or not isinstance(st.get("assistido_em"), str):
        return "modo_fa.impressao e modo_fa.assistido_em devem ser textos.", None
    st["impressao"] = " ".join(st["impressao"].split())[:IMPRESSAO_MAX]
    if not isinstance(st.get("cena"), str):
        return "modo_fa.cena deve ser um texto.", None
    st["cena"] = " ".join(st["cena"].split())[:IMPRESSAO_MAX]
    if st["ativo"] and not st["inicio"]:
        st["inicio"] = datetime.now().strftime("%Y-%m-%dT%H:%M")
    return None, {k: v for k, v in st.items() if k in DEFAULT}


def same_session(old: dict, new: dict) -> bool:
    return (old.get("sessao"), old.get("estreia")) == (new.get("sessao"), new.get("estreia"))


# ------------------------------------------------------------------ textos
def remaining(st: dict, now: Optional[datetime] = None) -> Optional[timedelta]:
    alvo = target(st)
    return None if alvo is None else alvo - (now or datetime.now())


def falta_texto(delta: timedelta) -> str:
    s = max(0, int(delta.total_seconds()))
    d, h, m = s // 86400, (s % 86400) // 3600, (s % 3600) // 60

    def n(v: int, um: str, varios: str) -> str:
        return f"{v} {um if v == 1 else varios}"

    if d >= 2:
        return n(d, "dia", "dias") + (f" e {n(h, 'hora', 'horas')}" if h else "")
    if d == 1:
        return f"1 dia e {n(h, 'hora', 'horas')}" if h else "1 dia"
    if h:
        return n(h, "hora", "horas") + (f" e {n(m, 'minuto', 'minutos')}" if m else "")
    return n(max(m, 1), "minuto", "minutos")


def nivel_ameaca(delta: Optional[timedelta]) -> tuple[int, str]:
    if delta is None:
        return 1, "baixo"
    s = delta.total_seconds()
    for limite, nivel, nome in NIVEIS:
        if s > limite:
            return nivel, nome
    return 5, "máximo"


def quando_texto(st: dict, today: Optional[date] = None) -> str:
    alvo = target(st)
    if alvo is None:
        return ""
    today = today or date.today()
    dia = alvo.date()
    if dia == today:
        rotulo = "hoje"
    elif dia == today + timedelta(days=1):
        rotulo = "amanhã"
    else:
        rotulo = f"{_WEEK[dia.weekday()]}, {dia.strftime('%d/%m')}"
    if st.get("sessao"):
        rotulo += f", às {alvo.strftime('%H:%M')}"
    if st.get("cinema"):
        rotulo += f", no {st['cinema']}"
    return rotulo


def status_texto(st: dict, now: Optional[datetime] = None) -> str:
    now = now or datetime.now()
    delta = remaining(st, now)
    titulo = st.get("titulo") or TITULO_PADRAO
    if delta is None:
        return f"Senhor, a missão {titulo} ainda não tem data. Diga, por exemplo: minha sessão é sábado às 10:15."
    if st.get("assistido"):
        return f"Missão {titulo} cumprida, senhor."
    if delta.total_seconds() <= 0:
        return f"Senhor, a missão {titulo} já começou. Bom filme."
    _, nome = nivel_ameaca(delta)
    alvo_txt = "a sessão" if st.get("sessao") else "a estreia"
    return f"Senhor, faltam {falta_texto(delta)} para {alvo_txt} de {titulo}. {sombria()} Nível de ameaça: {nome}."


def sem_lugar(st: dict) -> dict:
    """V9.6.3 (mobile): o que pode aparecer fora deste PC: a hora sim; o cinema, a sala e o assento não."""
    from modules import so_no_pc

    return {k: v for k, v in st.items() if k not in so_no_pc.FA_SO_PC}


def pendentes(st: dict) -> list[str]:
    return [rotulo for k, rotulo in CHECKLIST if not st["checklist"].get(k)]


def checklist_texto(st: dict) -> str:
    falta = pendentes(st)
    if not falta:
        return "Checklist da missão completo, senhor. Tudo pronto."
    lista = ", ".join(falta[:-1]) + (" e " if len(falta) > 1 else "") + falta[-1]
    return f"Falta conferir: {lista.lower()}."


# ------------------------------------------------------------------ marcos
def _sair_junto_1h(st: dict) -> bool:
    """V9.6.3: o aviso de sair cai a até 10 min do de 1 hora (o padrão é sair 60 min antes)."""
    sair = int(st.get("sair_antes_min") or 0)
    return bool(sair and st.get("sessao") and abs(sair * 60 - 3600) <= 10 * 60)


def _marcos(st: dict) -> list[tuple[str, int, int]]:
    out = list(MARCOS)
    sair = int(st.get("sair_antes_min") or 0)
    if sair and st.get("sessao"):
        out.append(("sair", sair * 60, 10 * 60))
    # V9.6.3: antes os dois avisos chegavam no mesmo minuto, o serviço falava só o de 1 hora e o "hora de sair,
    # leve o ingresso" se perdia. Agora vira um aviso só: o de sair, com o nível de ameaça junto.
    if _sair_junto_1h(st):
        out = [m for m in out if m[0] != "1h"]
    return out


def marco_texto(mid: str, st: dict) -> str:
    titulo = st.get("titulo") or TITULO_PADRAO
    alvo = target(st)
    hora = alvo.strftime("%H:%M") if alvo and st.get("sessao") else ""
    cinema = f" no {st['cinema']}" if st.get("cinema") else ""
    textos = {
        "30d": f"Senhor, faltam 30 dias para a missão {titulo}. A sentença já foi escrita. Só falta cumpri-la.",
        "7d": f"Senhor, faltam 7 dias para a missão {titulo}. Os céus escurecem e os fracos já fogem. "
        "Nível de ameaça: moderado.",
        "24h": f"Senhor, a missão {titulo} começa em 24 horas" + (f", às {hora}{cinema}." if hora else ".")
        + " Durma enquanto ainda pode. Amanhã, ninguém dorme.",
        "sair": f"Senhor, hora de sair para a missão: a sessão{cinema} começa às {hora}. Leve o ingresso. "
        "O trono não tolera atrasos." + (" Nível de ameaça: crítico." if _sair_junto_1h(st) else ""),
        "1h": f"Senhor, falta 1 hora para a missão {titulo}. As runas estão acesas e não há mais volta. "
        "Nível de ameaça: crítico.",
        "agora": "Chegou a hora, senhor. Ajoelhem-se todos. Que comece o juízo final. Bom filme.",
        "pos": f"Senhor, a missão {titulo} já terminou. O senhor sobreviveu? Quando quiser, diga "
        "\"já assisti o filme\" e me dê uma nota de 0 a 10.",
    }
    return textos.get(mid, "")


def due_marcos(st: dict, now: Optional[datetime] = None) -> list[str]:
    """Marcos que devem ser avisados agora (cada um uma vez, só dentro da sua janela)."""
    if not st.get("ativo") or st.get("assistido"):
        return []
    delta = remaining(st, now)
    if delta is None:
        return []
    s = delta.total_seconds()
    feitos = set(st.get("marcos") or [])
    if st.get("dia_todo") or not st.get("sessao"):
        candidatos = [m for m in _marcos(st) if m[0] in ("30d", "7d")]
    else:
        candidatos = _marcos(st)
    out = [mid for mid, antes, janela in candidatos
           if mid not in feitos and antes - janela < s <= antes]
    # V9.6.3: pós-sessão. 3 horas depois da sessão (o filme acabou), se o senhor ainda não disse "já assisti",
    # o JARVIS pergunta como foi. Vale até 12 horas depois; depois disso não fala atrasado.
    if st.get("sessao") and "pos" not in feitos and -POS_ATE_S < s <= -POS_DEPOIS_S:
        out.append("pos")
    return out


POS_DEPOIS_S = 3 * 3600
POS_ATE_S = 12 * 3600
NOTA_JANELA = timedelta(hours=48)       # "nota 9" vale até 2 dias depois do "já assisti"
NOTA_SOLTA_JANELA = timedelta(minutes=10)  # o número sozinho ("nove") só logo depois da pergunta
_NUMEROS = {"zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6,
            "sete": 7, "oito": 8, "nove": 9, "dez": 10}
_NUM = r"(?P<n>10|[0-9]|" + "|".join(sorted(_NUMEROS, key=len, reverse=True)) + r")"


def _assistido_ha(st: dict, now: Optional[datetime] = None) -> Optional[timedelta]:
    if not st.get("assistido") or not st.get("assistido_em"):
        return None
    try:
        quando = datetime.strptime(st["assistido_em"][:16], "%Y-%m-%dT%H:%M")
    except ValueError:
        return None
    return (now or datetime.now()) - quando


def nota_pendente(st: dict, now: Optional[datetime] = None) -> bool:
    ha = _assistido_ha(st, now)
    return ha is not None and timedelta(0) <= ha <= NOTA_JANELA and st.get("nota") is None


def parse_nota(norm: str, st: dict, now: Optional[datetime] = None) -> Optional[int]:
    """ "nota 9", "dou nota nove pro filme", "o filme foi nota 8", ou só "9" logo depois da pergunta."""
    ha = _assistido_ha(st, now)
    if ha is None or not timedelta(0) <= ha <= NOTA_JANELA:
        return None
    norm = norm.strip()
    m = re.fullmatch(r"(?:jarvis\s+)?(?:(?:eu\s+)?(?:dou|daria|vou\s+dar)\s+(?:uma\s+)?|(?:o\s+)?filme\s+(?:foi|e|merece)\s+"
                     r"(?:uma\s+)?|minha\s+)?nota\s+" + _NUM + r"(?:\s+(?:pro|para\s+o|ao)\s+filme)?", norm)
    if not m and st.get("nota") is None and ha <= NOTA_SOLTA_JANELA:
        m = re.fullmatch(_NUM + r"(?:\s+de\s+10)?", norm)
    if not m:
        return None
    raw = m.group("n")
    return int(raw) if raw.isdigit() else _NUMEROS[raw]


def nota_texto(nota: int) -> str:
    if nota >= 9:
        return "Uma nota digna do trono, senhor."
    if nota >= 7:
        return "O ferro aprova, senhor."
    if nota >= 5:
        return "Nem o tirano ficou satisfeito, senhor."
    return "Até o Destino lamenta, senhor."


def parse_impressao(norm: str, original: str, st: dict, now: Optional[datetime] = None) -> Optional[str]:
    """ "achei o filme incrível", "o filme foi uma obra-prima": o que o senhor achou (até 2 dias depois)."""
    ha = _assistido_ha(st, now)
    if ha is None or not timedelta(0) <= ha <= NOTA_JANELA:
        return None
    m = re.match(r"^(?:jarvis\s+)?(?:eu\s+)?achei\s+o\s+filme\s+(?P<o>.{3,})$", norm) or \
        re.match(r"^(?:jarvis\s+)?o\s+filme\s+foi\s+(?!nota\b)(?P<o>.{3,})$", norm)
    if not m:
        return None
    texto = re.sub(r"^(?:jarvis[,\s]+)?", "", (original or "").strip(), flags=re.I)
    return " ".join(texto.split())[:IMPRESSAO_MAX] or m.group("o")


def lembranca(st: dict) -> str:
    """O texto que vai para a memória pesquisável ("que nota eu dei pro Doomsday?")."""
    alvo = target(st)
    quando = alvo.strftime("%d/%m/%Y às %H:%M") if alvo and st.get("sessao") else (st.get("assistido_em") or "")[:10]
    partes = [f"Filme {st.get('titulo') or TITULO_PADRAO} assistido em {quando}"]
    if st.get("cinema"):
        partes.append(f"no {st['cinema']}")
    texto = " ".join(partes) + "."
    if st.get("nota") is not None:
        texto += f" Nota do senhor: {st['nota']} de 10."
    if st.get("impressao"):
        texto += f" O que achou: {st['impressao']}"
    if st.get("cena"):
        texto += f" Cena favorita: {st['cena']}"
    return texto


def parse_cena(norm: str, original: str, st: dict, now: Optional[datetime] = None) -> Optional[str]:
    """V9.6.3: "minha cena favorita foi quando…" (até 2 dias depois do "já assisti")."""
    ha = _assistido_ha(st, now)
    if ha is None or not timedelta(0) <= ha <= NOTA_JANELA:
        return None
    rx = r"^(?:jarvis[,\s]+)?(?:a\s+)?(?:minha\s+)?cena\s+favorita\s*(?:foi|e|é|:)?\s+(?P<c>.{3,})$"
    if not re.match(rx, norm):
        return None
    m = re.match(rx, " ".join((original or "").split()), flags=re.I)
    texto = (m.group("c") if m else re.match(rx, norm).group("c")).strip(" .")
    return texto[:IMPRESSAO_MAX] or None


# V9.6.3: roteiro curto para o canal de gameplays do senhor, SEM spoiler. A cena favorita não entra no pedido à
# IA (ela não tem como saber o que é spoiler); entram o título, a nota e a impressão, que o senhor disse em voz alta.
ROTEIRO_PARTES = ("TÍTULO", "GANCHO", "MEIO", "FECHAMENTO")


def roteiro_prompt(st: dict) -> str:
    titulo = st.get("titulo") or TITULO_PADRAO
    if st.get("assistido"):
        situacao = "O criador do canal acabou de assistir ao filme no cinema."
        if st.get("nota") is not None:
            situacao += f" A nota dele: {st['nota']} de 10."
        if st.get("impressao"):
            situacao += f" O que ele disse: \"{st['impressao']}\"."
        objetivo = "um vídeo curto de reação, sem spoiler, para quem ainda não viu"
    else:
        situacao = "O criador do canal ainda vai assistir ao filme."
        objetivo = "um vídeo curto de expectativa (hype) antes da sessão"
    return (
        f"Escreva o roteiro de {objetivo} sobre o filme \"{titulo}\" para um canal de gameplays do YouTube "
        "(Shorts de 45 a 60 segundos, fala em primeira pessoa, português do Brasil, tom animado e um pouco sombrio). "
        f"{situacao}\n"
        "Regras: NENHUM spoiler (nada de enredo além do trailer, mortes, reviravoltas, participações surpresa ou "
        "final). Não invente fatos sobre o filme; fale de sensações e da experiência no cinema. "
        "Responda só com 4 linhas, exatamente neste formato, sem markdown:\n"
        "TÍTULO: (até 60 caracteres)\nGANCHO: (1 frase para os 3 primeiros segundos)\n"
        "MEIO: (3 a 4 frases)\nFECHAMENTO: (1 frase com chamada para comentar)"
    )


def roteiro_partes(texto: str) -> list[tuple[str, str]]:
    """Separa a resposta da IA nas 4 partes (o que faltar fica de fora; sem nenhuma, o texto inteiro vira "ROTEIRO")."""
    partes = []
    for linha in (texto or "").replace("*", "").splitlines():
        m = re.match(r"^\s*(T[ÍI]TULO|GANCHO|MEIO|FECHAMENTO)\s*:\s*(.+)$", linha.strip(), flags=re.I)
        if m:
            nome = m.group(1).upper().replace("TITULO", "TÍTULO")
            partes.append((nome, m.group(2).strip()))
    if not partes and (texto or "").strip():
        partes = [("ROTEIRO", " ".join(texto.split()))]
    return partes


# ------------------------------------------------------------------ V9.6.3: escudo anti-spoiler
# Até o senhor assistir, as manchetes que falam do filme somem das notícias (cartões, briefing, bloqueio, avisos e o
# resumo da IA). Termos: as palavras do título e, para o Doomsday, os nomes que a imprensa usa.
ESCUDO_EXTRAS = {
    "doomsday": ("avengers", "doutor destino", "doctor doom", "dr. destino", "marvel", "mcu"),
}
_STOP = {"de", "do", "da", "dos", "das", "the", "and", "o", "a", "os", "as", "e", "parte", "part", "filme", "para", "com", "uma"}


def _plain(text: str) -> str:
    import unicodedata

    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9. ]+", " ", t).split())


def spoiler_terms(st: dict) -> list[str]:
    titulo = _plain(st.get("titulo") or TITULO_PADRAO)
    terms = [w for w in titulo.replace(".", " ").split() if len(w) >= 4 and w not in _STOP]
    for chave, extras in ESCUDO_EXTRAS.items():
        if chave in titulo:
            terms.extend(extras)
    return list(dict.fromkeys(terms))


def escudo(all_prefs: Optional[dict] = None) -> Optional[dict]:
    """O estado do Modo Fã quando o escudo está valendo (modo ligado, filme não assistido); senão None."""
    if all_prefs is None:
        try:
            from modules import prefs

            all_prefs = prefs._load()
        except Exception:  # noqa: BLE001
            log.exception("escudo anti-spoiler: não li as preferências")
            return None
    raw = (all_prefs or {}).get(KEY)
    if not isinstance(raw, dict) or not raw.get("ativo") or raw.get("assistido"):
        return None
    if raw.get("escudo_spoiler", True) is False:
        return None
    return normalize(raw)


def is_spoiler(text: str, terms: list[str]) -> bool:
    plain = f" {_plain(text)} "
    return any(f" {t} " in plain or (" " in t and t in plain) for t in terms)


def sem_spoiler(items: list[dict], all_prefs: Optional[dict] = None) -> list[dict]:
    """Tira das notícias as que falam do filme (título ou resumo). Sem escudo, devolve igual."""
    st = escudo(all_prefs)
    if not st or not items:
        return items
    terms = spoiler_terms(st)
    out = [it for it in items if not is_spoiler(f"{it.get('title', '')} {it.get('summary', '')}", terms)]
    if len(out) != len(items):
        log.info("Escudo anti-spoiler: %d manchete(s) escondida(s).", len(items) - len(out))
    return out


# ------------------------------------------------------------------ voz
def parse_sessao(norm: str, original: str = "", now: Optional[datetime] = None) -> Optional[dict]:
    """ "minha sessão é sábado às 10:15 no cinemark tietê sala 5 assento F12" -> {sessao, cinema, sala, assento}."""
    from modules import when

    now = now or datetime.now()
    if original:  # a frase normalizada troca "10:15" por "10 15": lê a original sem acentos, mantendo ":" e "/"
        norm = re.sub(r"[^a-z0-9:/ ]+", " ", _plain_same_length(original))
        norm = " ".join(norm.split())
    m = re.search(r"\b(?:minha\s+)?sessao(?:\s+d[oe]\s+(?:filme|cinema|[a-z0-9: ]{2,40}?))?\s+(?:e|vai\s+ser|sera|fica|ficou)\s+(?P<resto>.+)$",
                  norm)
    if not m:
        return None
    resto = m.group("resto")
    sala = assento = ""
    s = re.search(r"\bsala\s+([a-z0-9]{1,6})\b", resto)
    if s:
        sala, resto = s.group(1).upper(), (resto[:s.start()] + resto[s.end():])
    a = re.search(r"\b(?:assento|poltrona|cadeira|lugar)\s+([a-z]{0,2}\s?\d{1,3}|[a-z]\d{0,3})\b", resto)
    if a:
        assento, resto = a.group(1).replace(" ", "").upper(), (resto[:a.start()] + resto[a.end():])
    resto = " ".join(resto.split())
    day = None
    d = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b", resto)
    if d:
        ano = int(d.group(3)) if d.group(3) else now.year
        ano = ano + 2000 if ano < 100 else ano
        try:
            day = date(ano, int(d.group(2)), int(d.group(1)))
            if not d.group(3) and day < now.date():
                day = date(ano + 1, day.month, day.day)
        except ValueError:
            return None
        resto = (resto[:d.start()] + resto[d.end():]).strip()
    w = when.parse(resto, now=datetime.combine(day, datetime.min.time()) if day else now)
    if w.at is None:
        return None
    inicio = datetime.combine(day, w.at.time()) if day else w.at
    cinema = ""
    c = re.search(r"\b(?:no|na|em)\s+(?P<cine>[a-z0-9][a-z0-9 ]{1,50})$", w.rest.strip())
    if c:
        cinema = _from_original(c.group("cine").strip(), original) or c.group("cine").strip().title()
    return {"sessao": inicio.strftime("%Y-%m-%dT%H:%M"), "cinema": cinema[:TEXTO_MAX], "sala": sala,
            "assento": assento}


def _plain_same_length(text: str) -> str:
    import unicodedata

    out = []
    for ch in text:
        base = unicodedata.normalize("NFD", ch)
        out.append("".join(c for c in base if unicodedata.category(c) != "Mn")[:1].lower() or " ")
    return "".join(out)


def _from_original(cine_norm: str, original: str) -> str:
    """Devolve o nome do cinema como o senhor escreveu (com maiúsculas e acentos), quando dá para achar."""
    if not original:
        return ""
    plain = _plain_same_length(original)
    i = plain.find(cine_norm)
    if i < 0:
        return ""
    raw = original[i:i + len(cine_norm)].strip()
    if raw.islower():
        raw = " ".join(w if len(w) <= 2 else w[:1].upper() + w[1:] for w in raw.split())
    return raw
