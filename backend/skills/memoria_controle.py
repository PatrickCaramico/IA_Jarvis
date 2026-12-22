"""Memória com fonte e controle, por voz (V9.6.3, camada de confiança, recurso 2).

"De onde você tirou isso?", "isso mudou: agora é ...", "esquece esse assunto", "o que você lembra sobre a Ana?",
"isso vale só até sexta", "isso ainda vale" e "isso é particular". Tudo sobre o perfil vivo (modules/perfil_vivo.py), a
única memória. "Isso" = a memória que acabou de ser dita ou usada; se não der para saber qual, o JARVIS diz que não
sabe, sem inventar a fonte. Nenhuma destas skills é pública: com a central bloqueada ou no modo visitante (que também
serve de modo família), o executor recusa, então memória nenhuma é falada nem mostrada.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Optional

from core.skills import Permission, SkillContext, SkillResult, skill
from modules import perfil_vivo
from skills import datas
from skills.perfil import _lower_first, _original_tail, third_person

_J = r"^(?:jarvis\s+)?"
_FONTE = re.compile(_J + r"(?:(?:por\s*que|como|de\s+onde)\s+(?:e\s+que\s+)?(?:voce|vc)\s+(?:sabe|soube|tirou|descobriu|aprendeu)"
                    r"\s+(?:disso|isso|dessa\s+informacao)|quem\s+te\s+(?:disse|contou)\s+isso)$")
_FONTE_DE = re.compile(_J + r"(?:por\s*que|como|de\s+onde)\s+(?:voce|vc)\s+(?:sabe|soube|tirou|descobriu)\s+(?:disso\s+)?que\s+"
                       r"(?P<assunto>.+)$")
_MUDOU = re.compile(_J + r"(?:isso|essa\s+informacao)\s+(?:mudou|nao\s+e\s+mais\s+assim|esta\s+errado)\s+(?:agora\s+)?(?P<novo>.+)$")
_SOBRE = re.compile(_J + r"o\s+que\s+(?:e\s+que\s+)?(?:voce|vc)\s+(?P<v>lembra|sabe)\s+(?:sobre|d[aeo]s?|a\s+respeito\s+d[aeo]s?)\s+"
                    r"(?P<assunto>.+)$")
_ATE = re.compile(_J + r"(?:isso|essa\s+informacao)\s+(?:so\s+)?vale\s+(?:so\s+|somente\s+|apenas\s+)?ate\s+(?:o\s+|a\s+)?(?P<quando>.+)$")
_CADA = re.compile(_J + r"(?:reconfirma|reconfirme|confirma|confirme|pergunta|pergunte)\s+isso\s+(?:de\s+novo\s+)?"
                   r"(?:a\s+cada|daqui\s+a|em)\s+(?P<n>\d{1,3}|um|uma|dois|duas|tres|seis)\s+(?P<u>dia|semana|mes|ano)(?:e?s)?$")
_DIAS = {"dia": 1, "semana": 7, "mes": 30, "ano": 365}
_HORA = re.compile(r"\b(?:[àa]s\s+)?\d{1,2}(?:h(?:\d{2})?|:\d{2})\b", re.I)
_LIGA = re.compile(r"\s(?:é|são|se\s+chama|:)\s|:\s", re.I)
_SEM_FOCO = ("Não sei a qual memória o senhor se refere. Diga o assunto, por exemplo: o que você lembra sobre o meu treino?")


def _dia(iso: str) -> str:
    try:
        d = datetime.fromisoformat(str(iso)).date()
    except ValueError:
        return ""
    hoje = date.today()
    if d == hoje:
        return "hoje"
    if d == hoje - timedelta(days=1):
        return "ontem"
    return f"em {d.day}/{d.month:02d}" + (f"/{d.year}" if d.year != hoje.year else "")


def fonte_falada(f: dict[str, Any]) -> tuple[str, bool]:
    """(de onde veio, se a fonte é conhecida): só o que está no registro."""
    o = f.get("origem") or {}
    dia = _dia(o.get("data") or "")
    quando = f" {dia}" if dia else ""
    frase = str(o.get("frase") or "").strip()
    cita = f": \"{frase[:120]}\"" if frase else ""
    como = o.get("como")
    if como == "dito":
        return f"O senhor me contou{quando}{cita}.", True
    if como == "tela":
        return f"O senhor escreveu na tela de memórias{quando}.", True
    if como == "missao":
        return f"O senhor respondeu numa missão do Modo Desk{quando}.", True
    if como == "conversa":
        certeza = "" if f.get("confirmado_em") else " O senhor ainda não confirmou."
        return f"Deduzi de uma conversa{quando}{cita}.{certeza}", True
    if como == "memoria":
        return f"Aprendi sozinho numa conversa{quando}, mas não guardei a frase.", True
    if como == "antiga":
        return f"Está na minha memória antiga desde {dia.removeprefix('em ')}, mas não guardei como aprendi." if dia else \
            "Está na minha memória antiga, mas não guardei como aprendi.", False
    return "Não sei de onde isso veio.", False


def _afirmar(f: dict[str, Any]) -> str:
    return f"estava anotado \"{f['texto']}\", mas esse registro venceu" if perfil_vivo.vencida(f) else _lower_first(f["texto"])


def _linha(f: dict[str, Any]) -> dict[str, str]:
    marcas = [perfil_vivo.TIPOS.get(f.get("tipo"), "Fato")]
    if perfil_vivo.vencida(f):
        marcas.append("venceu")
    if f.get("privada"):
        marcas.append("privada")
    return {"label": " · ".join(marcas), "value": f["texto"]}


def _prazo(f: dict[str, Any]) -> str:
    """O que aconteceu com a validade depois de corrigir ou confirmar (nunca muda calado)."""
    if f.get("prazo_saiu"):
        return " O prazo antigo já tinha passado, então ela ficou sem prazo."
    v = f.get("validade") or {}
    if v.get("tipo") == "ate":
        d = date.fromisoformat(v["data"])
        return f" Continua valendo só até {d.day}/{d.month:02d}."
    return f" Continuo reconfirmando a cada {v['dias']} dias." if v.get("tipo") == "reconfirmar" else ""


def _achar(assunto: str) -> list[dict[str, Any]]:
    return perfil_vivo.achar(third_person(assunto)) or perfil_vivo.achar(assunto)


# ------------------------------------------------------------------ fonte
def _parse_fonte(norm: str, original: str) -> Optional[dict]:
    if _FONTE.match(norm.strip()):
        return {}
    m = _FONTE_DE.match(norm.strip())
    if not m:
        return None
    assunto = _original_tail(norm.strip(), original, m.start("assunto")) or m.group("assunto")
    return {"assunto": assunto} if _achar(assunto) else None  # não é uma memória: a pergunta segue para a IA


@skill(
    name="memoria_fonte",
    title="dizer de onde sei disso",
    description="Diz de onde veio uma memória sobre o usuário (quando e como ele contou). Nunca inventa a fonte.",
    permission=Permission.READ,
    timeout=6,
    parse=_parse_fonte,
    params={"type": "object", "properties": {"assunto": {"type": "string"}}},
    examples=["por que você sabe disso?", "de onde você tirou isso?"],
)
def memoria_fonte(ctx: SkillContext, assunto: str = "") -> SkillResult:
    achados = _achar(assunto) if assunto else []
    f = achados[0] if achados else (None if assunto else perfil_vivo.em_foco())
    if not f:
        return SkillResult(speech="Não sei dizer de onde tirei isso, senhor: não bate com nenhuma memória que guardei. "
                                  "Trate como não confirmado.")
    perfil_vivo.focar(f["id"])
    fonte, conhecida = fonte_falada(f)
    fala = f"{fonte} A memória é: {_afirmar(f)}."
    if not conhecida or perfil_vivo.vencida(f):
        fala += " Diga \"isso ainda vale\" para eu confirmar, ou \"esquece isso\" para eu apagar."
    return SkillResult(speech=fala, cards=[{"type": "skill", "data": {
        "tag": "DE ONDE EU SEI", "source": fonte, "rows": [_linha(f)]}}])


# ------------------------------------------------------------------ correção
def texto_corrigido(antigo: str, novo: str) -> Optional[str]:
    """O texto novo do fato. "é o Santos" troca só o valor ("Meu time é o Palmeiras"); uma frase inteira troca tudo."""
    novo = re.sub(r"^\W*(?:agora\s+)?", "", novo.strip(), flags=re.I).strip(" .!")
    valor = re.sub(r"^(?:é|e|são|sao)\s+", "", novo, flags=re.I)
    if _HORA.fullmatch(valor):
        return _HORA.sub(valor if re.match(r"[àa]s\s", valor, re.I) else f"às {valor}", antigo, count=1) \
            if _HORA.search(antigo) else None
    if valor != novo:
        m = _LIGA.search(antigo)
        return antigo[:m.end()] + valor if m else None
    return third_person(novo) if len(novo.split()) >= 2 else None


def _parse_mudou(norm: str, original: str) -> Optional[dict]:
    m = _MUDOU.match(norm.strip())
    if not m:
        return None
    return {"novo": _original_tail(norm.strip(), original, m.start("novo")) or m.group("novo")}


@skill(
    name="memoria_corrigir",
    title="corrigir uma memória",
    description="Corrige a memória de que se está falando: a versão nova substitui a antiga.",
    permission=Permission.ACTION,
    timeout=6,
    parse=_parse_mudou,
    llm=False,
    params={"type": "object", "properties": {"novo": {"type": "string"}}, "required": ["novo"]},
    examples=["isso mudou: agora é às 19h", "isso mudou: agora eu treino de manhã"],
)
def memoria_corrigir(ctx: SkillContext, novo: str) -> SkillResult:
    f = perfil_vivo.em_foco()
    if not f:
        achados = _achar(novo)
        f = achados[0] if len(achados) == 1 else None
    if not f:
        return SkillResult(ok=False, speech=_SEM_FOCO)
    texto = texto_corrigido(f["texto"], novo)
    if not texto:
        return SkillResult(ok=False, speech=f"Não entendi como fica. Hoje está: {_lower_first(f['texto'])}. Diga a frase "
                                            "inteira, por exemplo: isso mudou, agora eu treino às 19h.")
    try:
        feito = perfil_vivo.corrigir(f["id"], texto, ctx.message)
    except ValueError as exc:
        return SkillResult(ok=False, speech=str(exc))
    if not feito:
        return SkillResult(ok=False, speech=_SEM_FOCO)
    return SkillResult(speech=f"Corrigido, senhor. Agora está: {_lower_first(feito[0]['texto'])}. A versão antiga saiu."
                              f"{_prazo(feito[0])}")


# ------------------------------------------------------------------ esquecer
@skill(
    name="memoria_esquecer_isso",
    title="esquecer essa memória",
    description="Apaga a memória de que se está falando ('esquece isso').",
    permission=Permission.ACTION,
    timeout=8,
    llm=False,
    triggers=[_J + r"(?:esquece|esqueca|apaga|apague)\s+(?:isso|esse\s+assunto|essa\s+memoria|essa\s+informacao)"
              r"(?:\s+da\s+(?:sua\s+)?memoria)?$"],
    examples=["esquece esse assunto", "esquece isso"],
)
def memoria_esquecer_isso(ctx: SkillContext) -> SkillResult:
    f = perfil_vivo.em_foco()
    if not f:
        return SkillResult(ok=False, speech=_SEM_FOCO + " Nada foi apagado.")
    perfil_vivo.delete(f["id"])
    return SkillResult(speech=f"Pronto, senhor. Esqueci: {_lower_first(f['texto'])}.")


@skill(
    name="memoria_apagar_assunto",
    title="apagar as memórias sobre um assunto",
    description="Apaga em lote as memórias sobre um assunto, depois do sim.",
    permission=Permission.CRITICAL,
    timeout=15,
    llm=False,
    confirm_text=lambda a: perfil_vivo.pergunta_lote(a.get("ids") or []),
    params={"type": "object", "properties": {"assunto": {"type": "string"},
                                             "ids": {"type": "array", "items": {"type": "string"}}}, "required": ["ids"]},
)
def memoria_apagar_assunto(ctx: SkillContext, ids: list, assunto: str = "") -> SkillResult:
    gone = perfil_vivo.apagar_ids(ids)  # só o que estava na pergunta: o que foi anotado depois dela fica
    return SkillResult(speech=f"Pronto, senhor. Apaguei {len(gone)} {'memória' if len(gone) == 1 else 'memórias'} sobre isso." if gone
                       else "Não achei mais nada sobre isso, senhor.")


@skill(
    name="memoria_apagar_tudo",
    title="apagar todas as memórias",
    description="Apaga tudo o que o JARVIS sabe sobre o usuário. Não tem volta.",
    permission=Permission.CRITICAL,
    nivel="irreversivel",
    timeout=60,
    llm=False,
    triggers=[_J + r"(?:apaga|apague|esquece|esqueca)\s+(?:todas\s+as\s+(?:suas\s+|minhas\s+)?memorias|"
              r"tudo\s+(?:o\s+)?que\s+(?:voce|vc)\s+sabe\s+(?:de|sobre)\s+mim)$"],
    confirm_text=lambda _a: (f"Apago as {len(perfil_vivo.facts())} memórias que tenho do senhor? Se quiser guardar uma cópia "
                             "antes, exporte nas Configurações. Diga sim para confirmar."),
    examples=["apaga todas as minhas memórias"],
)
def memoria_apagar_tudo(ctx: SkillContext) -> SkillResult:
    n = perfil_vivo.apagar_tudo()
    return SkillResult(speech=f"Apaguei {n} {'memória' if n == 1 else 'memórias'}, senhor. Os backups dos últimos dias ainda "
                              "têm uma cópia, até serem trocados pelos novos.")


# ------------------------------------------------------------------ consulta
def _parse_sobre(norm: str, original: str) -> Optional[dict]:
    m = _SOBRE.match(norm.strip())
    if not m or re.fullmatch(r"(?:mim|eu|voce)", m.group("assunto")):
        return None
    assunto = _original_tail(norm.strip(), original, m.start("assunto")) or m.group("assunto")
    if m.group("v") == "sabe" and not _achar(assunto):
        return None  # "o que você sabe sobre buracos negros" é conhecimento geral: vai para a IA
    return {"assunto": assunto}


@skill(
    name="memoria_sobre",
    title="lembrar de um assunto",
    description="Diz o que o JARVIS lembra sobre uma pessoa ou tema da vida do usuário.",
    permission=Permission.READ,
    timeout=6,
    parse=_parse_sobre,
    params={"type": "object", "properties": {"assunto": {"type": "string"}}, "required": ["assunto"]},
    examples=["o que você lembra sobre a Ana?"],
)
def memoria_sobre(ctx: SkillContext, assunto: str) -> SkillResult:
    achados = _achar(assunto)
    if not achados:
        return SkillResult(speech=f"Não tenho nenhuma memória sobre {assunto}, senhor.")
    valem = [f for f in achados if not perfil_vivo.vencida(f)]
    duvida = [f for f in achados if perfil_vivo.vencida(f)]
    fala = f"Lembro que: {'; '.join(_lower_first(f['texto']) for f in valem[:3])}." if valem else ""
    if len(valem) > 3:
        fala += f" E mais {len(valem) - 3} na tela."
    if duvida:
        fala += f" Tenho uma anotação vencida: \"{duvida[0]['texto']}\". Isso ainda vale, senhor?"
    alvo = duvida[0] if duvida else (valem[0] if len(valem) == 1 else None)
    if alvo:  # com várias, "isso" seria ambíguo
        perfil_vivo.focar(alvo["id"])
    else:
        perfil_vivo.focar("")
    return SkillResult(speech=fala.strip(), cards=[{"type": "skill", "data": {
        "tag": "O QUE EU LEMBRO", "source": assunto, "rows": [_linha(f) for f in achados[:10]]}}])


# ------------------------------------------------------------------ validade, confirmação e privacidade
def _data_limite(texto: str) -> Optional[date]:
    hoje = date.today()
    m = re.fullmatch(r"(?:proxim[oa]\s+)?(segunda|terca|quarta|quinta|sexta|sabado|domingo)(?:\s+feira)?", texto)
    if m:
        alvo = perfil_vivo._WEEKDAYS[m.group(1)]  # noqa: SLF001
        return hoje + timedelta(days=(alvo - hoje.weekday()) % 7 or 7)
    if re.fullmatch(r"(?:o\s+)?(?:fim|final)\s+do\s+mes", texto):
        return (hoje.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    if re.fullmatch(r"(?:o\s+)?(?:fim|final)\s+do\s+ano", texto):
        return date(hoje.year, 12, 31)
    m = re.fullmatch(r"dia\s+(\d{1,2})", texto)
    if m:
        for i in range(0, 62):
            d = hoje + timedelta(days=i)
            if d.day == int(m.group(1)):
                return d
        return None
    # "30/12" chega normalizado como "30 12"
    achou = datas.parse_date(re.sub(r"\b(\d{1,2}) (\d{1,2})(?: (\d{4}))?$",
                                    lambda x: "/".join(g for g in x.groups() if g), texto), hoje, "future")
    return achou[0] if achou else None


def _parse_validade(norm: str, original: str) -> Optional[dict]:
    n = norm.strip()
    m = _ATE.match(n)
    if m:
        d = _data_limite(m.group("quando"))
        return {"ate": d.isoformat() if d else "?"}
    m = _CADA.match(n)
    if m:
        qtd = int(m.group("n")) if m.group("n").isdigit() else datas._NUMWORDS.get(m.group("n"), 1)  # noqa: SLF001
        return {"dias": qtd * _DIAS[m.group("u")]}
    if re.match(_J + r"isso\s+vale\s+(?:para|pra)\s+sempre$", n):
        return {"sempre": True}
    return None


@skill(
    name="memoria_validade",
    title="mudar a validade de uma memória",
    description="Define até quando a memória de que se está falando vale, ou de quanto em quanto tempo reconfirmar.",
    permission=Permission.ACTION,
    timeout=6,
    parse=_parse_validade,
    llm=False,
    params={"type": "object", "properties": {"ate": {"type": "string"}, "dias": {"type": "integer"},
                                             "sempre": {"type": "boolean"}}},
    examples=["isso vale só até sexta", "reconfirma isso a cada 30 dias", "isso vale para sempre"],
)
def memoria_validade(ctx: SkillContext, ate: str = "", dias: int = 0, sempre: bool = False) -> SkillResult:
    f = perfil_vivo.em_foco()
    if not f:
        return SkillResult(ok=False, speech=_SEM_FOCO)
    v = {"tipo": "ate", "data": ate} if ate else {"tipo": "reconfirmar", "dias": dias} if dias else {"tipo": "permanente"}
    try:
        if ate and ate != "?" and date.fromisoformat(ate) < date.today():
            raise ValueError("data passada")
        perfil_vivo.ajustar(f["id"], validade=v)
    except ValueError:
        return SkillResult(ok=False, speech="Não entendi até quando, senhor. Diga, por exemplo: isso vale só até 30 de janeiro.")
    perfil_vivo.focar(f["id"])
    if ate:
        d = date.fromisoformat(ate)
        return SkillResult(speech=f"Certo, senhor. Considero isso só até {d.day}/{d.month:02d}. Depois, pergunto antes de usar.")
    if dias:
        return SkillResult(speech=f"Certo, senhor. Depois de {dias} dias, pergunto se ainda vale antes de usar.")
    return SkillResult(speech="Certo, senhor. Essa memória não tem prazo.")


@skill(
    name="memoria_confirmar",
    title="confirmar uma memória",
    description="Confirma que a memória de que se está falando continua valendo.",
    permission=Permission.ACTION,
    timeout=6,
    llm=False,
    triggers=[_J + r"(?:sim\s+)?isso\s+(?:ainda|continua)\s+(?:vale|valendo|certo|verdade)$"],
    examples=["isso ainda vale"],
)
def memoria_confirmar(ctx: SkillContext) -> SkillResult:
    f = perfil_vivo.em_foco()
    f = perfil_vivo.confirm_fact(f["id"]) if f else None
    if not f:
        return SkillResult(ok=False, speech=_SEM_FOCO)
    perfil_vivo.focar(f["id"])
    return SkillResult(speech=f"Confirmado, senhor: {_lower_first(f['texto'])}.{_prazo(f)}")


@skill(
    name="memoria_privada",
    title="mudar a privacidade de uma memória",
    description="Marca ou desmarca como privada a memória de que se está falando.",
    permission=Permission.ACTION,
    timeout=6,
    llm=False,
    triggers=[_J + r"isso\s+(?P<nega>nao\s+)?e\s+(?:mais\s+)?(?:privado|particular|segredo|confidencial)$"],
    params={"type": "object", "properties": {"nega": {"type": "string"}}},
    examples=["isso é particular"],
)
def memoria_privada(ctx: SkillContext, nega: str = "") -> SkillResult:
    f = perfil_vivo.em_foco()
    if not f:
        return SkillResult(ok=False, speech=_SEM_FOCO)
    perfil_vivo.ajustar(f["id"], privada=not nega)
    perfil_vivo.focar(f["id"])
    return SkillResult(speech="Certo, senhor. Essa memória não é mais privada." if nega else
                       "Certo, senhor. Essa memória é privada: só uso quando o senhor perguntar dela, e não vai para a nuvem.")
