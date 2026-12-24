"""V9.6.3: rotinas sugeridas pelo histórico e a prévia antes de agir, por voz.

"Que rotinas você sugere?", "cria uma rotina com o que eu acabei de fazer", "executa o modo gravação hoje sem o Spotify",
"mostra a prévia antes de executar". Com uma prévia na tela, dá para editar antes do "sim": "tira o Spotify",
"adiciona abre o Discord", "muda o nome para gravar", "quando eu disser bora gravar".

Os padrões saem de modules/rotinas_sugeridas.py; a prévia, de modules/rotina_previa.py; o que é salvo é uma rotina comum
(modules/protocols.py), a mesma de Configurações › Automação.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime
from typing import Any, Optional

from core.skills import Permission, SkillContext, SkillResult, service, skill
from modules import rotina_previa as previa
from modules import rotinas_sugeridas as sugeridas
from skills import rotinas

log = logging.getLogger("jarvis.skills.rotinas_sugeridas")
_J = r"^(?:jarvis[\s,]+)?"
INTERVALO_S = 15 * 60
ULTIMA_VALE_S = 30 * 60


def _oferecer_salvar(achado: dict) -> tuple[str, list[dict]]:
    token = previa.criar("salvar", achado["nome"], achado["passos"], chaves=achado.get("recusa") or [])
    return previa.oferecer(token)


# ------------------------------------------------------------------ sugestões
@skill(
    name="rotinas_que_sugiro",
    title="sugerir rotinas",
    description="Sugere rotinas a partir do que o usuário costuma pedir junto em dias diferentes, com a prévia. Só cria com o sim.",
    permission=Permission.READ,
    timeout=10,
    triggers=[_J + r"(?:que|quais)\s+rotinas?\s+(?:novas?\s+)?(?:(?:voce|vc)\s+)?(?:me\s+)?(?:sugere|recomenda|sugeriria)(?:\s+(?:pra|para)\s+mim)?$",
              _J + r"(?:me\s+)?(?:sugere|sugira)\s+(?:uma\s+|umas\s+)?rotinas?$"],
    examples=["que rotinas você sugere?"],
)
def rotinas_que_sugiro(ctx: SkillContext) -> SkillResult:
    achados = sugeridas.padroes()
    if not achados:
        return SkillResult(speech=f"Ainda não vi um padrão que valha uma rotina, senhor. Só sugiro o que se repete em pelo menos "
                                  f"{sugeridas.MIN_DIAS} dias diferentes.")
    p = achados[0]
    fala, cards = _oferecer_salvar({**p, "recusa": p["chaves"]})
    _ultima.update(chaves=p["chaves"], em=time.time())
    outras = [{"label": x["nome"], "value": sugeridas.evidencia(x)} for x in achados[1:4]]
    if outras:
        cards.append({"type": "skill", "data": {"tag": "OUTRAS SUGESTÕES", "source": f"{len(achados) - 1} no total", "rows": outras}})
    return SkillResult(speech=f"Senhor, {sugeridas.evidencia(p)}. {fala}", cards=cards, pending=True)


@skill(
    name="rotina_do_que_fiz",
    title="criar uma rotina com o que acabou de ser feito",
    description="Monta uma rotina com os últimos pedidos do usuário e mostra a prévia antes de salvar.",
    permission=Permission.READ,
    timeout=10,
    triggers=[_J + r"(?:cria|crie|faz|faca|monta|monte)\s+(?:uma\s+)?rotina\s+(?:com|d)\s*(?:o\s+|isso\s+)?que\s+(?:eu\s+|a\s+gente\s+|nos\s+)?"
              r"acab(?:ei|ou|amos)\s+de\s+fazer$"],
    examples=["cria uma rotina com o que eu acabei de fazer"],
)
def rotina_do_que_fiz(ctx: SkillContext) -> SkillResult:
    a = sugeridas.acabei_de_fazer()
    if not a or len(a["passos"]) < 2:
        return SkillResult(ok=False, speech="Preciso de pelo menos dois pedidos feitos agora há pouco que sirvam para uma rotina, senhor. "
                                            "Consulta, anotação e o que pede o seu sim não entram.")
    fala, cards = _oferecer_salvar(a)
    if a["fora"]:
        cards[0]["data"]["rows"] += [{"label": "NÃO ENTROU", "value": t} for t in a["fora"][:4]]
        fala = f"{fala[:-len(' Salvo assim, senhor?')]} Não entrou: {', '.join(a['fora'][:2])}. Salvo assim, senhor?"
    return SkillResult(speech=fala, cards=cards, pending=True)


def quando_a_ultima() -> float:
    return _ultima["em"] if _ultima["chaves"] else 0.0


def parar_a_ultima() -> str:
    """ "não sugere mais isso", sem a pergunta na tela: a rotina sugerida há pouco ("" = não foi ela). A skill que ouve a
    frase é a parar_sugestoes (memoria_proativa)."""
    if not _ultima["chaves"] or time.time() - _ultima["em"] > ULTIMA_VALE_S:
        return ""
    chaves, _ultima["chaves"] = _ultima["chaves"], []
    return sugeridas.recusar(chaves, sempre=True)


# ------------------------------------------------------------------ executar com prévia
_EXECUTA = re.compile(_J + r"(?:(?P<verbo>executa|execute|executar|roda|rode|rodar|inicia|inicie|ativa|ative|liga|ligue)\s+)?(?:o\s+|a\s+)?"
                      r"(?:modo|rotina|protocolo)\s+(?P<nome>.+?)(?:\s+(?:so\s+)?(?:hoje\s+)?sem\s+(?P<sem>.+?)(?:\s+hoje)?)?$")
_MOSTRA = re.compile(_J + r"(?:mostra|mostre|me\s+mostra|quero\s+ver|ve)\s+(?:a\s+)?previa\s+d[aoe]\s+(?:modo\s+|rotina\s+|protocolo\s+)?(?P<nome>.+)$")


def _achar(nome: str) -> Optional[tuple[str, dict]]:
    from modules import protocols
    from skills import modo_gravar

    if modo_gravar.find(nome):
        return None  # rotina ensinada no modo gravar: quem roda é ele
    return protocols.find(nome, protocols.all_protocols())


def _parse_pedir(norm: str, _original: str = "") -> Optional[dict]:
    text = (norm or "").strip(" .!?")
    m = _MOSTRA.match(text)
    if m:
        return {"nome": m.group("nome"), "previa": True} if _achar(m.group("nome")) else None
    m = _EXECUTA.match(text)
    if m:
        hit = _achar(m.group("nome"))
        if not hit:
            return None
        sem = re.sub(r"^(?:o|a|os|as)\s+", "", m.group("sem") or "")
        # sem verbo e sem mudança, "modo trabalho" continua no caminho de sempre, a não ser que precise de prévia
        if sem or m.group("verbo") in {"executa", "execute", "executar"} or previa.precisa(hit[1]):
            return {"nome": m.group("nome"), **({"sem": sem} if sem else {})}
        return None
    from modules import protocols

    for key, proto in protocols.all_protocols().items():
        if text in {protocols.slug(a) for a in proto.get("aliases", [])} and previa.precisa(proto):
            return {"nome": key}
    return None


@skill(
    name="rotina_pedir",
    title="executar uma rotina",
    description="Executa uma rotina do usuário. Rotina nova, mudada ou 'sem' algum passo mostra a prévia e espera o sim. previa=true só mostra.",
    permission=Permission.ACTION,
    timeout=120,
    llm=False,
    parse=_parse_pedir,
    params={"type": "object", "required": ["nome"],
            "properties": {"nome": {"type": "string"}, "sem": {"type": "string"}, "previa": {"type": "boolean"}}},
    examples=["executa o modo gravação", "executa o modo gravação hoje sem o OBS", "mostra a prévia do modo dormir"],
)
async def rotina_pedir(ctx: SkillContext, nome: str, sem: str = "", previa: bool = False) -> SkillResult:
    from modules import protocols

    hit = _achar(nome)
    if not hit:
        return SkillResult(ok=False, speech=f"Não tenho uma rotina {nome}, senhor.")
    antes = _ativa()
    fala = await protocols.pedir(*hit, sem=sem, previa=previa)
    agora = _ativa()
    if agora and agora != antes:
        return SkillResult(speech=fala, cards=[_previa_cartao(agora)], pending=True)
    return SkillResult(ok=not fala.startswith("Não achei"), speech=fala)


def _ativa() -> Optional[str]:
    a = previa.ativa()
    return a[0] if a else None


def _previa_cartao(token: str) -> dict:
    return previa.cartao(previa.pegar(token) or {})


@skill(
    name="rotina_rodar_previa",
    title="executar a prévia",
    description="Executa exatamente os passos da prévia aprovada.",
    permission=Permission.ACTION,
    timeout=120,
    llm=False,
    params={"type": "object", "required": ["previa"], "properties": {"previa": {"type": "string"}}},
)
async def rotina_rodar_previa(ctx: SkillContext, previa: str) -> SkillResult:
    from modules import protocols

    p = _usar(previa)
    if not p:
        return SkillResult(ok=False, speech="Essa prévia já passou, senhor. Peça a rotina de novo.")
    protos = await asyncio.to_thread(rotinas._protos)  # noqa: SLF001
    atual = protos.get(p["key"])
    if atual and p.get("aprova") and _marca(atual["steps"]) == p["aprova"]:  # viu tudo e disse sim: da próxima vez roda direto
        protos[p["key"]] = _aprovar(atual)
        err = await asyncio.to_thread(rotinas._save_protos, protos)  # noqa: SLF001
        if err:
            log.warning("Rotina %s: não guardei a aprovação (%s)", p["label"], err)
    r = await protocols.executar(p["key"], p["label"], _passos(p), record=bool(p["key"]))
    return SkillResult(ok=r["ok"], speech=r["reply"])


# o parâmetro das skills se chama "previa" (é o que vai no "sim"), então o módulo é usado por estes nomes
_usar, _marca, _aprovar, _passos = previa.usar, previa.marca, previa.aprovar, previa.passos


@skill(
    name="rotina_salvar",
    title="salvar a rotina",
    description="Salva a rotina da prévia aprovada.",
    permission=Permission.ACTION,
    timeout=10,
    llm=False,
    params={"type": "object", "required": ["previa"], "properties": {"previa": {"type": "string"}}},
)
def rotina_salvar(ctx: SkillContext, previa: str) -> SkillResult:
    from modules import protocols

    p = _usar(previa)
    if not p:
        return SkillResult(ok=False, speech="Essa prévia já passou, senhor. Peça a sugestão de novo.")
    protos = rotinas._protos()  # noqa: SLF001
    label, key = p["label"], protocols.slug(p["label"])
    if rotinas._find(label):  # noqa: SLF001
        return SkillResult(ok=False, speech=f"Já existe uma rotina {label}, senhor, e não mexi nela. Peça de novo e escolha outro nome.")
    dona = next((d for d in map(_rotina_da_frase, p["frases"]) if d), "")
    if dona:  # criada entre a prévia e o "sim"
        return SkillResult(ok=False, speech=f"A frase {p['frases'][0]} já chama a rotina {dona}, senhor, então não salvei. Peça de novo.")
    entry: dict[str, Any] = {"label": label, "steps": _passos(p)}
    if p["frases"]:
        entry["aliases"] = p["frases"]
    protos[key] = _aprovar(entry)
    err = rotinas._save_protos(protos)  # noqa: SLF001
    if err:
        return SkillResult(ok=False, speech=f"Não guardei a rotina, senhor: {err}")
    return SkillResult(speech=f"Rotina {label} salva, senhor. Para usar, diga {p['frases'][0] if p['frases'] else 'modo ' + label.lower()}.")


# ------------------------------------------------------------------ editar a prévia que está na tela
_TIRA = re.compile(_J + r"(?:(?:so\s+)?(?:por\s+)?hoje\s+)?(?:sem|tira|tire|remove|remova)\s+(?P<x>.+?)(?:\s+(?:hoje|da\s+rotina))?$")
_POE = re.compile(_J + r"(?:adiciona|adicione|inclui|inclua|acrescenta|acrescente)\s+(?:tambem\s+)?(?:o\s+passo\s+)?(?P<x>.+)$")
_NOME = re.compile(_J + r"(?:(?:muda|mude|troca|troque)\s+o\s+nome\s+(?:dela\s+)?(?:para|pra|por)|(?:chama|chame)(?:\s+ela)?\s+de|"
                   r"(?:renomeia|renomeie)\s+(?:para|pra)|o\s+nome\s+(?:e|vai\s+ser))\s+(?P<x>.+)$")
_FRASE = re.compile(_J + r"(?:o\s+gatilho\s+(?:e|vai\s+ser)|quando\s+eu\s+(?:disser|falar))\s+(?P<x>.+)$")


_E_PASSO = re.compile(rf"(?:{rotinas._VERBS})\b")  # noqa: SLF001 - "adiciona leite" não é um passo


def _parse_editar(norm: str, original: str = "") -> Optional[dict]:
    a = previa.ativa()
    if not a:
        return None
    text = (norm or "").strip(" .!?")
    _token, p = a
    m = _TIRA.match(text)
    if m:
        return {"tirar": m.group("x")} if previa.achar_passo(p["itens"], m.group("x")) is not None else None
    m = _POE.match(text)
    if m and _E_PASSO.match(m.group("x")) and not re.search(r"\b(?:na|a|em|minha)\s+(?:minha\s+)?(?:lista|agenda|nota|biblioteca)\b", text):
        return {"adicionar": m.group("x")}
    if p["tipo"] == "salvar":
        m = _NOME.match(text)
        if m:
            nome = m.group("x")
            bruto = re.search(rf"(\S+(?:\s+\S+){{{len(nome.split()) - 1}}})\W*$", original or "")  # com os acentos
            return {"nome": bruto.group(1).strip(" .!?\"'") if bruto else nome}
        m = _FRASE.match(text)
        if m:
            return {"frase": m.group("x")}
    return None


@skill(
    name="rotina_editar",
    title="ajustar a prévia da rotina",
    description="Tira ou põe um passo, muda o nome ou a frase da rotina que está em prévia.",
    permission=Permission.READ,
    timeout=5,
    llm=False,
    parse=_parse_editar,
    params={"type": "object", "properties": {k: {"type": "string"} for k in ("tirar", "adicionar", "nome", "frase")}},
    examples=["hoje sem o Spotify", "tira o passo 2", "adiciona abre o Discord", "muda o nome para bora gravar"],
)
def rotina_editar(ctx: SkillContext, tirar: str = "", adicionar: str = "", nome: str = "", frase: str = "") -> SkillResult:
    a = previa.ativa()
    if not a:
        return SkillResult(ok=False, speech="Essa prévia já passou, senhor.")
    token, p = a
    if tirar:
        novo = previa.tirar(token, tirar)
    elif adicionar:
        novo = previa.adicionar(token, sugeridas.passo_da_frase(adicionar)[1])
        if novo is None:
            return SkillResult(ok=False, speech="Uma rotina cabe até 10 passos, senhor.")
    else:
        erro = _muda_nome(p, nome) if nome else _muda_frase(p, frase)
        if erro:
            return SkillResult(ok=False, speech=erro)
        novo = token
    if novo is None:
        return SkillResult(ok=False, speech="Não achei esse passo, senhor. A prévia continua como estava.")
    fala, cards = previa.oferecer(novo)
    if not previa.passos(previa.pegar(novo) or {"itens": []}):
        from core import session

        session.pending_action = None  # não sobrou passo: o "sim" anterior não vale mais
    return SkillResult(speech=fala, cards=cards, pending=True)


def _muda_nome(p: dict, nome: str) -> str:
    from modules import protocols

    nome = nome.strip()[:40]
    if not protocols.slug(nome):
        return "Não entendi o nome, senhor."
    if rotinas._find(nome):  # noqa: SLF001
        return f"Já existe uma rotina {nome}, senhor. Escolha outro nome."
    p["label"] = nome[0].upper() + nome[1:]
    return ""


def _muda_frase(p: dict, frase: str) -> str:
    from core import confirm
    from core.skills import registry

    if len(frase) > 60 or len(frase.split()) < 2 or frase in confirm.YES | confirm.NO:
        return "Escolha uma frase de duas palavras ou mais, senhor, para eu não confundir."
    dona = _rotina_da_frase(frase)
    if dona:
        return f"A frase {frase} já chama a rotina {dona}, senhor. Escolha outra."
    if registry.match(frase, frase):
        return f"A frase {frase} já faz outra coisa, senhor. Escolha outra."
    p["frases"] = [frase]
    return ""


def _rotina_da_frase(frase: str) -> str:
    """Nome da rotina que já atende por esta frase ("modo estudo", "vou dormir"), ou "". Revisão do PR #199."""
    from modules import protocols
    from skills import modo_gravar

    protos = rotinas._protos()  # noqa: SLF001
    m = protocols._MODE_RE.match(frase) or protocols._RUN_RE.match(frase)  # noqa: SLF001
    if m:
        hit = protocols.find(m.group(1), protos)
        return hit[1].get("label", hit[0]) if hit else m.group(1) if modo_gravar.find(m.group(1)) else ""
    dita = protocols.slug(frase)
    for key, proto in protos.items():
        if dita in {protocols.slug(x) for x in (key, proto.get("label", key), *proto.get("aliases", []))}:
            return proto.get("label", key)
    return ""


# ------------------------------------------------------------------ preferência
@skill(
    name="rotina_previa_sempre",
    title="escolher se vejo a prévia sempre",
    description="Liga ou desliga a prévia antes de toda rotina pedida.",
    permission=Permission.ACTION,
    timeout=5,
    llm=False,
    parse=lambda norm, _o="": {"ligar": True} if re.match(_J + r"(?:sempre\s+)?(?:mostra|mostre)\s+(?:sempre\s+)?(?:a\s+)?previa\s+antes(?:\s+de\s+(?:executar|rodar)(?:\s+(?:as\s+)?rotinas?)?)?$", norm)
    else {"ligar": False} if re.match(_J + r"(?:pode\s+)?(?:executa|executar|roda|rodar)\s+(?:as\s+rotinas\s+)?(?:direto|sem\s+previa)$", norm) else None,
    params={"type": "object", "required": ["ligar"], "properties": {"ligar": {"type": "boolean"}}},
    examples=["mostra a prévia antes de executar", "pode executar direto"],
)
def rotina_previa_sempre(ctx: SkillContext, ligar: bool) -> SkillResult:
    sugeridas.sempre_previa(ligar)
    return SkillResult(speech="Combinado, senhor. Mostro a prévia de toda rotina antes de executar. Para voltar, diga: pode executar direto."
                       if ligar else "Certo, senhor. As rotinas já aprovadas rodam direto; nova ou mudada ainda mostra a prévia.")


# ------------------------------------------------------------------ serviço
_ultima: dict[str, Any] = {"chaves": [], "em": 0.0}  # a última sugestão falada ("não sugere mais isso")


async def rodada(agora: Optional[datetime] = None) -> str:
    """Sugere no máximo uma rotina por dia, só com o senhor livre. Devolve a ação da central de atenção ("" = nada)."""
    from core import confirm, session, watchers
    from core.skills import registry
    from modules import access, atencao, perfil_vivo, prefs

    if (not registry.is_enabled("rotinas_que_sugiro") or not prefs.get_all().get("routine_suggestions_enabled", True)
            or not perfil_vivo.proactive_enabled()  # "para de me sugerir coisas"
            or access.is_restricted() or session.busy or confirm.pending()):
        return ""
    no_resumo = atencao.regra_de("sugestao") == "resumo"
    if not no_resumo and not await asyncio.to_thread(atencao.pode_oferecer, "sugestao"):
        return ""  # no foco, gravando, jogando ou à noite: fica para depois
    p = await asyncio.to_thread(sugeridas.para_sugerir, agora)
    if not p:
        return ""
    # sem a pergunta: é o que fica na tela ou no resumo quando não dá para falar agora
    texto = f"Senhor, {sugeridas.evidencia(p)}. Para virar rotina, diga: que rotinas você sugere?"

    def sugerida() -> None:
        _ultima.update(chaves=p["chaves"], em=time.time())
        sugeridas.marcar_sugerida(p, agora)

    if no_resumo:  # regra do senhor: a pergunta seria ouvida horas depois, então só conta
        acao = await watchers.deliver_alert("sugestao", texto, celular=None)
        if acao == "resumo":
            await asyncio.to_thread(sugerida)
        return acao
    token = previa.criar("salvar", p["nome"], p["passos"], chaves=p["chaves"])
    aberta = previa.pegar(token) or {}
    # Revisão do PR #199: só conta como sugerida depois de a pergunta ser dita. Antes, se o contexto mudasse no meio do
    # caminho, a sugestão se perdia por 7 dias sem o senhor ter ouvido.
    acao = await watchers.deliver_alert(
        "sugestao", texto, fala=f"Senhor, {sugeridas.evidencia(p)}. {previa.fala(aberta)}", evento=False, celular=None,
        extra={"cards": [previa.cartao(aberta)]}, ao_perguntar=sugerida,
        pergunta=("skill", {"name": "rotina_salvar", "args": {"previa": token}, "message": "", "rotina_sugerida": p["chaves"]}))
    return acao


@service("rotinas_sugeridas")
async def rotinas_sugeridas_loop() -> None:
    from modules import modo_leve

    while True:
        await asyncio.sleep(modo_leve.ritmo(INTERVALO_S))
        try:
            await rodada()
        except Exception:  # noqa: BLE001 - tenta de novo na próxima
            log.exception("Rotinas sugeridas: a rodada falhou")
