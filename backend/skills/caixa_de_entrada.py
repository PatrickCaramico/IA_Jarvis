"""Guardião da caixa de entrada (V9.6.3): o que importa separado do ruído, limpeza com prévia e regras por remetente.

"Jarvis, como está meu e-mail?" / "o que pede minha atenção no e-mail?"
"Arquiva as promoções" / "apaga as newsletters"  -> prévia com o conjunto exato; só roda depois do "sim"
"Desfaz a última limpeza"
"Esse remetente só no resumo" / "e-mails da Enel sempre me avisa" / "e-mails da loja são ruído"
"Resumo do e-mail às 18 horas" / "desliga o resumo do e-mail"

A leitura, a classificação e a limpeza ficam em modules/caixa_entrada.py. O texto dos e-mails é de terceiros: nenhuma
destas skills é oferecida à IA, e a conversa guardada recebe só a frase neutra (SkillResult.guardar).
"""
from __future__ import annotations

import asyncio
import logging
import re
from collections import Counter
from datetime import datetime
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, service, skill
from modules import acoes, caixa_entrada as caixa, email_triage, rede, rotina_previa

log = logging.getLogger("jarvis.caixa_de_entrada")
_J = r"^(?:jarvis\s+)?"
_MAIL = r"e\s?mails?"
INTERVALO_S = 600
ERROS = caixa.ERROS


def _indisponivel() -> Optional[SkillResult]:
    if not email_triage.do_dono():
        return SkillResult(ok=False, speech="O e-mail conectado é do dono da casa, então não abro neste perfil.")
    if not email_triage.configured():
        return SkillResult(ok=False, speech="O e-mail ainda não está conectado, senhor. O passo a passo está na tela.", cards=[{
            "type": "skill", "data": {"tag": "CONECTAR O E-MAIL", "source": "uma vez só", "rows": [
                {"label": "1", "value": "No provedor, crie uma senha de aplicativo (no Gmail: Conta Google › Segurança › Senhas de app)."},
                {"label": "2", "value": "No arquivo .env do JARVIS: EMAIL_IMAP_HOST (Gmail: imap.gmail.com), EMAIL_IMAP_USER e EMAIL_IMAP_PASSWORD."},
                {"label": "3", "value": "Reinicie o JARVIS e pergunte: como está meu e-mail?"}]}}])
    if rede.sem_internet():
        return SkillResult(ok=False, speech=rede.RECUSA)
    return None


def _falhou(exc: Exception) -> SkillResult:
    log.warning("Caixa de entrada: %s", type(exc).__name__)  # a mensagem do servidor pode trazer dado da conta
    return SkillResult(ok=False, speech="Não consegui acessar a sua caixa de entrada agora, senhor.")


def _lista(itens: list[str]) -> str:
    return itens[0] if len(itens) == 1 else f"{', '.join(itens[:-1])} e {itens[-1]}" if itens else ""


def _n(n: int, um: str = "e-mail", varios: str = "e-mails") -> str:
    return f"{n} {um if n == 1 else varios}"


def _sem_ler(msgs) -> str:
    return f" Li só os {caixa.MAX_LEITURA} mais recentes; {_n(msgs.sobra, 'mais antigo ficou', 'mais antigos ficaram')} sem conferir." if msgs.sobra else ""


def _rotulo(m: dict) -> str:
    return caixa.IMPORTANTES.get(m["grupo"]) or caixa.RUIDO[m["grupo"]]


def _linhas_ruido(msgs: list[dict]) -> list[dict]:
    rows = []
    for g, nome in caixa.RUIDO.items():
        de = Counter(m["de"] for m in msgs if m["grupo"] == g)
        if de:
            rows.append({"label": nome.upper(), "value": f"{sum(de.values())} · " + ", ".join(f"{k} ({v})" for k, v in de.most_common(4))})
    return rows


def _ordem(m: dict) -> int:
    ordem = [*caixa.INTERROMPEM, "entrega", "pessoa"]
    return -1 if m["regra"] == "sempre" else ordem.index(m["grupo"]) if m["grupo"] in ordem else 9


def _falar_importantes(msgs: list[dict]) -> str:
    vistos = list(dict.fromkeys((_rotulo(m), m["de"]) for m in msgs))
    resto = len(vistos) - 3
    return _lista([f"{r} de {d}" for r, d in vistos[:3]] + ([f"mais {resto}"] if resto > 0 else []))


# ------------------------------------------------------------------ consultar
@skill(
    name="caixa_resumo",
    title="ver o e-mail",
    description="Resume a caixa de entrada: o que é importante e o ruído agrupado.",
    permission=Permission.READ,
    timeout=40,
    llm=False,
    triggers=[_J + rf"como\s+(?:esta|estao|anda|andam|vai)\s+(?:o\s+|os\s+)?(?:meus?\s+)?(?:{_MAIL}|caixa\s+de\s+entrada)$",
              _J + r"como\s+(?:esta|anda|vai)\s+(?:a\s+)?(?:minha\s+)?caixa\s+de\s+entrada$",
              _J + rf"(?:me\s+da\s+(?:o\s+)?)?resumo\s+(?:do\s+(?:meu\s+)?|dos\s+(?:meus\s+)?|de\s+){_MAIL}$"],
    examples=["como está meu e-mail?"],
)
def caixa_resumo(ctx: SkillContext) -> SkillResult:
    if erro := _indisponivel():
        return erro
    try:
        msgs = caixa.ler(dias=1)
    except ERROS as exc:
        return _falhou(exc)
    if not msgs:
        return SkillResult(speech="Nenhum e-mail desde ontem, senhor.")
    imp = sorted((m for m in msgs if caixa.importante(m)), key=_ordem)
    ruido = [m for m in msgs if not caixa.importante(m)]
    caixa.citar(imp)
    fala = f"{'Chegou' if len(msgs) == 1 else 'Chegaram'} {_n(len(msgs))} desde ontem, senhor. "
    fala += f"{len(imp)} {'importante' if len(imp) == 1 else 'importantes'}: {_falar_importantes(imp)}." if imp else "Nenhum é importante."
    if ruido:
        fala += f" {'Um é' if len(ruido) == 1 else f'{len(ruido)} são'} ruído."
    fala += _sem_ler(msgs)
    rows = [{"label": f"{_rotulo(m).upper()} · {m['de']}", "value": m["assunto"]} for m in imp[:8]] + _linhas_ruido(ruido)
    return SkillResult(speech=fala, guardar=f"Resumo do e-mail: {len(msgs)} desde ontem, {len(imp)} importantes.",
                       cards=[{"type": "skill", "data": {"tag": "E-MAIL", "source": f"{len(msgs)} desde ontem", "rows": rows}}])


@skill(
    name="caixa_atencao",
    title="ver o que pede atenção no e-mail",
    description="Mostra os e-mails não lidos da semana que são conta, prazo, segurança, entrega ou de uma pessoa.",
    permission=Permission.READ,
    timeout=40,
    llm=False,
    triggers=[_J + rf"(?:o\s+que|qual|quais)\s+(?:\w+\s+)?(?:pede|pedem|precisa|precisam|exige)\s+(?:da\s+)?(?:minha\s+)?atencao\s+"
                   rf"(?:no|nos)\s+(?:meus?\s+)?{_MAIL}$",
              _J + rf"(?:tem\s+)?(?:algum\s+)?{_MAIL}\s+importantes?$"],
    examples=["o que pede minha atenção no e-mail?"],
)
def caixa_atencao(ctx: SkillContext) -> SkillResult:
    if erro := _indisponivel():
        return erro
    try:
        lidos = caixa.ler(dias=7, so_nao_lidos=True)
        msgs = sorted((m for m in lidos if caixa.importante(m)), key=_ordem)
    except ERROS as exc:
        return _falhou(exc)
    caixa.citar(msgs)
    if not msgs:
        return SkillResult(speech="Nada pede a sua atenção no e-mail, senhor." + _sem_ler(lidos))
    return SkillResult(
        speech=f"{_n(len(msgs))} sem ler {'pede' if len(msgs) == 1 else 'pedem'} atenção, senhor: {_falar_importantes(msgs)}." + _sem_ler(lidos),
        guardar=f"{_n(len(msgs))} sem ler com algo importante.",
        cards=[{"type": "skill", "data": {"tag": "PEDEM ATENÇÃO", "source": f"{len(msgs)} sem ler", "rows": [
            {"label": f"{_rotulo(m).upper()} · {m['de']}", "value": m["assunto"]} for m in msgs[:12]]}}])


# ------------------------------------------------------------------ limpar
_GRUPOS = {"promocoes": r"promoc\w+|ofertas|propagandas?", "vagas": r"vagas(?:\s+de\s+emprego)?", "newsletters": r"news\s?letters?|boletins",
           "notificacoes": rf"notificacoes\s+(?:de\s+aplicativos?|de\s+apps?|dos\s+apps?|do\s+{_MAIL})",
           "ruido": rf"ruidos?|lixo\s+do\s+{_MAIL}|{_MAIL}\s+(?:de\s+)?ruido"}
_LIMPA = re.compile(_J + rf"(?P<a>arquiva|arquive|arquivar|limpa|limpe|limpar|apaga|apague|apagar|exclui|excluir)\s+(?:todos\s+|todas\s+)?"
                         rf"(?:os\s+|as\s+|o\s+)?(?:{_MAIL}\s+de\s+)?(?P<g>.+?)(?:\s+do\s+(?:meu\s+)?{_MAIL})?$")


def _nao_li(sobra: int) -> str:
    return f" Li os {caixa.MAX_LEITURA} mais recentes; {_n(sobra, 'mais antigo fica', 'mais antigos ficam')} para outra limpeza." if sobra else ""


def _parse_limpar(norm: str, original: str) -> Optional[dict]:
    m = _LIMPA.match(norm)
    g = m and next((g for g, rx in _GRUPOS.items() if re.fullmatch(rx, m.group("g"))
                    or re.fullmatch(rx, norm[m.start("g"):])), None)
    if not g:
        return None
    return {"acao": "apagar" if m.group("a").startswith(("apag", "exclu")) else "arquivar", "grupo": g}


@skill(
    name="caixa_limpar",
    title="preparar a limpeza do e-mail",
    description="Mostra a prévia da limpeza de um grupo de ruído do e-mail. Não mexe em nada antes do sim.",
    permission=Permission.READ,
    timeout=60,
    llm=False,
    parse=_parse_limpar,
    params={"type": "object", "required": ["acao", "grupo"], "properties": {
        "acao": {"type": "string", "enum": ["arquivar", "apagar"]},
        "grupo": {"type": "string", "enum": [*caixa.RUIDO, "ruido"]}}},
    examples=["arquiva as promoções", "apaga as newsletters"],
)
def caixa_limpar(ctx: SkillContext, acao: str, grupo: str) -> SkillResult:
    from core import confirm

    if erro := _indisponivel():
        return erro
    try:
        plano = caixa.montar_limpeza(grupo)
    except ERROS as exc:
        return _falhou(exc)
    itens, nome = plano["itens"], caixa.RUIDO.get(grupo, "ruído")
    fora = _lista([f"{n} ({motivo})" for motivo, n in plano["fora"].items()])
    if not itens:
        return SkillResult(speech=f"Nada para limpar em {nome}, senhor." + (f" Deixei de fora {fora}." if fora else "")
                           + _nao_li(plano["sobra"]))
    de = Counter(m["de"] for m in itens)
    onde = "vão para a lixeira do e-mail" if acao == "apagar" else "saem da caixa e ficam no arquivo"
    fala = (f"Prévia: {_n(len(itens))} de {nome}, dos últimos {caixa.DIAS_LIMPEZA} dias, como {_lista([k for k, _ in de.most_common(3)])}. "
            f"{'Ficam' if sum(plano['fora'].values()) > 1 else 'Fica'} de fora {fora}. " if fora else
            f"Prévia: {_n(len(itens))} de {nome}, dos últimos {caixa.DIAS_LIMPEZA} dias, como {_lista([k for k, _ in de.most_common(3)])}. ")
    fala += _nao_li(plano["sobra"]).lstrip() + (" " if plano["sobra"] else "")
    fala += f"Eles {onde}, e dá para desfazer. Posso {acao}, senhor?"
    token = rotina_previa.congelar("email", acao=acao, plano=plano)
    confirm.offer("skill", {"name": "caixa_executar", "args": {"previa": token}, "message": ctx.message, "remote": ctx.remote})
    rows = [{"label": "SAEM DA CAIXA", "value": f"{k} · {n}"} for k, n in de.most_common(10)]
    if len(de) > 10:
        rows.append({"label": "SAEM DA CAIXA", "value": f"mais {len(de) - 10} remetentes · {sum(n for _, n in de.most_common()[10:])}"})
    rows += [{"label": "EXEMPLO", "value": f"{m['de']}: {m['assunto']}"} for m in itens[:4]]
    rows += [{"label": "FICA DE FORA", "value": f"{n} · {motivo}"} for motivo, n in plano["fora"].items()]
    if plano["sobra"]:
        rows.append({"label": "FICA DE FORA", "value": f"{_n(plano['sobra'])} mais antigos do período, que não cheguei a ler"})
    rows += [{"label": "FICA DE FORA", "value": "o que chegar depois desta prévia"},
             {"label": "VOLTA?", "value": "Sim: \"desfaz a última limpeza\"" + (" (até o provedor esvaziar a lixeira)" if acao == "apagar" else "")}]
    return SkillResult(speech=fala, pending=True, guardar=f"Prévia da limpeza do e-mail: {_n(len(itens))} de {nome}.",
                       cards=[{"type": "skill", "data": {"tag": "PRÉVIA", "source": f"{acao} · {_n(len(itens))}", "rows": rows}}])


@skill(
    name="caixa_executar",
    title="limpar o e-mail",
    description="Move exatamente os e-mails da prévia aprovada.",
    permission=Permission.CRITICAL,
    nivel="externa",
    timeout=110,
    llm=False,
    params={"type": "object", "required": ["previa"], "properties": {"previa": {"type": "string"}}},
    confirm_text=lambda a: "Posso limpar os e-mails da prévia, senhor?",
)
def caixa_executar(ctx: SkillContext, previa: str) -> SkillResult:
    p = rotina_previa.usar(previa)
    if not p or p["tipo"] != "email":
        return SkillResult(ok=False, speech="Essa prévia já passou, senhor. Peça a limpeza de novo.")
    acao, total = p["acao"], len(p["plano"]["itens"])
    try:
        r = caixa.limpar(p["plano"], acao)
    except caixa.SemComoMover:
        return SkillResult(ok=False, speech=f"O seu e-mail não oferece um jeito seguro de {acao}, senhor. Não mexi em nada.")
    except ERROS as exc:
        log.warning("Limpeza do e-mail: %s", type(exc).__name__)
        return SkillResult(ok=False, speech="Não consegui limpar o e-mail, senhor. Confira a caixa antes de tentar de novo.")
    n, duvida = r["feitos"], r["duvida"]
    if not n and not duvida:
        return SkillResult(ok=False, speech="Esses e-mails já não estavam na caixa, senhor. Não mexi em nada.")
    feito = "para a lixeira" if acao == "apagar" else "para o arquivo"
    acoes.registrar(titulo=f"limpeza do e-mail: {_n(n)} {feito}", nivel="externa", resultado="sucesso" if n == total else "parcial",
                    origem=ctx.origin, frase=ctx.message, skill="caixa_executar", volta=[r["volta"]],
                    detalhe="" if n == total else f"{total - n} já não estavam na caixa ou não foram movidos"
                    + (f"; {duvida} sem conferir, a conexão caiu" if duvida else ""))
    acoes.ja_registrei()
    try:
        caixa.anotar_limpeza(r["movidos"])  # só o que saiu mesmo: a prévia não é uma escolha do senhor
    except (OSError, ValueError):
        log.exception("Limpeza do e-mail: não anotei os remetentes")
    if duvida:
        return SkillResult(speech=f"A conexão caiu no meio, senhor. {_n(n)} {'foi' if n == 1 else 'foram'} {feito}, e {duvida} eu não consegui "
                                  "conferir. Dá para desfazer, e confiro antes de limpar de novo.")
    fala = f"Pronto, senhor: {_n(n)} {'foi' if n == 1 else 'foram'} {feito}."
    return SkillResult(speech=fala + (f" {total - n} ficaram como estavam." if n < total else ""))


@skill(
    name="caixa_desfazer",
    title="desfazer a limpeza do e-mail",
    description="Traz de volta para a caixa de entrada os e-mails da última limpeza.",
    permission=Permission.ACTION,
    timeout=110,
    llm=False,
    triggers=[_J + rf"(?:desfaz|desfaca|desfazer)\s+(?:a\s+)?(?:ultima\s+)?limpeza(?:\s+(?:do|dos|de)\s+(?:meus?\s+)?{_MAIL})?$"],
    examples=["desfaz a última limpeza"],
)
def caixa_desfazer(ctx: SkillContext) -> SkillResult:
    ult = next((e for e in acoes.lista(com_leitura=False) if e.get("skill") == "caixa_executar" and e.get("resultado") != "falha"
                and not e.get("desfeito")), None)
    acoes.ja_registrei()  # quem registra é o próprio desfazer
    if not ult:
        return SkillResult(ok=False, speech="Não há limpeza do e-mail para desfazer, senhor.")
    ok, fala = acoes.desfazer(ult["id"])
    return SkillResult(ok=ok, speech=fala)


# ------------------------------------------------------------------ regras por remetente
_QUEM = rf"(?:(?P<esse>esse\s+remetente|esse\s+{_MAIL}|desse\s+remetente)|(?:os\s+)?{_MAIL}\s+(?:de|da|do|das|dos)\s+(?P<nome>.+?))"
_REGRA = (
    ("resumo", re.compile(_J + _QUEM + r"\s+(?:so|somente|apenas)\s+no\s+resumo$")),
    ("ruido", re.compile(_J + _QUEM + r"\s+(?:e|sao|eh|vira|viram|como)\s+ruido$")),
    ("sempre", re.compile(_J + _QUEM + r"\s+sempre\s+me\s+(?:avisa|avise|interrompe)$")),
    ("sempre", re.compile(_J + r"sempre\s+me\s+(?:avisa|avise)\s+(?:de|dos|sobre)\s+" + _QUEM + "$")),
    ("", re.compile(_J + r"(?:tira|tire|esquece|remove)\s+a\s+regra\s+(?:de|dos)\s+" + _QUEM + "$")),
)


def _parse_regra(norm: str, original: str) -> Optional[dict]:
    for regra, rx in _REGRA:
        if m := rx.match(norm):
            return {"regra": regra or "nenhuma", "nome": m.group("nome") or ""}
    return None


def _oferta_regra(addr: str, nome: str, regra: str) -> dict:
    return {"name": "caixa_regra_salvar", "message": "", "args": {
        "previa": rotina_previa.congelar("email_regra", addr=addr, nome=nome, regra=regra)}}


@skill(
    name="caixa_regra",
    title="ajustar um remetente do e-mail",
    description="Propõe uma regra para um remetente do e-mail (sempre avisar, só no resumo ou ruído). Só vale com o sim.",
    permission=Permission.READ,
    timeout=40,
    llm=False,
    parse=_parse_regra,
    params={"type": "object", "required": ["regra"], "properties": {
        "regra": {"type": "string", "enum": ["sempre", "resumo", "ruido", "nenhuma"]}, "nome": {"type": "string"}}},
    examples=["esse remetente só no resumo", "e-mails da Enel sempre me avisa"],
)
def caixa_regra(ctx: SkillContext, regra: str, nome: str = "") -> SkillResult:
    from core import confirm

    regra = "" if regra == "nenhuma" else regra  # um enum com "" faz o Gemini recusar a lista de ferramentas
    achados = caixa.achar_remetente(nome)
    if nome and not achados:
        if erro := _indisponivel():
            return erro
        try:
            caixa.ler(dias=7)
        except ERROS as exc:
            return _falhou(exc)
        achados = caixa.achar_remetente(nome)
    if len(achados) != 1:
        if not achados:
            return SkillResult(ok=False, speech="Não achei esse remetente, senhor. Diga o nome, por exemplo: e-mails da loja só no resumo.")
        return SkillResult(ok=False, speech=f"Qual remetente, senhor? {_lista(list(dict.fromkeys(n for _, n in achados))[:4])}.",
                           guardar="Qual remetente, senhor?")
    addr, quem = achados[0]
    if not regra and addr not in caixa.regras():
        return SkillResult(ok=False, speech="Esse remetente não tem regra, senhor.")
    pergunta = {"sempre": f"Aviso sempre que chegar e-mail de {quem}, senhor?", "resumo": f"Deixo {quem} só no resumo, senhor?",
                "ruido": f"Trato {quem} como ruído, senhor?", "": f"Tiro a regra de {quem}, senhor?"}[regra]
    confirm.offer("skill", _oferta_regra(addr, quem, regra))
    return SkillResult(speech=pergunta, pending=True, guardar="Pergunta sobre a regra de um remetente do e-mail.", cards=[{
        "type": "skill", "data": {"tag": "REGRA DO E-MAIL", "source": caixa.REGRAS.get(regra, "sem regra"),
                                  "rows": [{"label": quem, "value": addr}]}}])


@skill(
    name="caixa_regra_salvar",
    title="salvar a regra do remetente",
    description="Salva a regra de remetente que o usuário aprovou.",
    permission=Permission.ACTION,
    timeout=10,
    llm=False,
    params={"type": "object", "required": ["previa"], "properties": {"previa": {"type": "string"}}},
)
def caixa_regra_salvar(ctx: SkillContext, previa: str) -> SkillResult:
    p = rotina_previa.usar(previa)
    if not p or p["tipo"] != "email_regra":
        return SkillResult(ok=False, speech="Essa pergunta já passou, senhor. Peça a regra de novo.")
    caixa.salvar_regra(p["addr"], p["nome"], p["regra"])
    return SkillResult(speech={"sempre": "Certo, senhor. Aviso sempre.", "resumo": "Certo, senhor. Só no resumo.", "": "Regra tirada, senhor.",
                               "ruido": "Certo, senhor. Fica como ruído; conta, segurança e entrega continuam protegidas."}[p["regra"]])


# ------------------------------------------------------------------ horário do resumo
_HORA = re.compile(_J + rf"(?:quero\s+(?:o\s+)?|me\s+da\s+(?:o\s+)?|muda\s+o\s+|coloca\s+o\s+)?resumo\s+(?:do|dos)\s+(?:meus?\s+)?{_MAIL}\s+"
                        r"(?:todo\s+dia\s+)?(?:para\s+)?(?:as?\s+)?(?P<h>\d{1,2})(?:\s*(?:h|horas?|:)\s*(?P<m>\d{2})?)?(?:\s+todo\s+dia)?$")
_SEM_HORA = re.compile(_J + rf"(?:desliga|desativa|para|nao\s+quero(?:\s+mais)?)\s+(?:com\s+)?(?:o\s+)?resumo\s+(?:do|dos)\s+(?:meus?\s+)?{_MAIL}$")


def _parse_hora(norm: str, original: str) -> Optional[dict]:
    if _SEM_HORA.match(norm):
        return {"hora": ""}
    m = _HORA.match(norm)
    if not m or int(m.group("h")) > 23 or int(m.group("m") or 0) > 59:
        return None
    return {"hora": f"{int(m.group('h')):02d}:{int(m.group('m') or 0):02d}"}


@skill(
    name="caixa_horario",
    title="marcar o resumo do e-mail",
    description="Define a hora do resumo diário do e-mail, ou desliga.",
    permission=Permission.ACTION,
    timeout=5,
    llm=False,
    parse=_parse_hora,
    params={"type": "object", "required": ["hora"], "properties": {"hora": {"type": "string"}}},
    examples=["resumo do e-mail às 18 horas", "desliga o resumo do e-mail"],
)
def caixa_horario(ctx: SkillContext, hora: str) -> SkillResult:
    caixa.definir_hora(hora)
    return SkillResult(speech=f"Resumo do e-mail todo dia às {hora}, senhor." if hora else "Resumo do e-mail desligado, senhor.")


# ------------------------------------------------------------------ serviço
def texto_aviso(msgs: list[dict]) -> str:
    """Sem remetente nem assunto: este texto fica no registro de avisos e pode ir para o celular."""
    grupos = Counter(caixa.IMPORTANTES[m["grupo"]] if m["grupo"] in caixa.INTERROMPEM else "um remetente que o senhor acompanha" for m in msgs)
    return f"Senhor, {'chegou' if len(msgs) == 1 else 'chegaram'} {_n(len(msgs))} de {_lista(list(grupos))}. Pergunte o que pede sua atenção no e-mail."


async def _so_no_celular(msgs: list[dict]) -> None:
    from core import runtime
    from modules import atencao, profiles

    if msgs and atencao.regra_do_dono("email") not in ("resumo", "descartar"):
        runtime.notify("trigger", "Aviso do JARVIS", texto_aviso(msgs), perfil=profiles.OWNER_ID)  # a caixa é dele, não de quem está na central
        await asyncio.to_thread(caixa.anotar_estado, celular=max(m["uid"] for m in msgs))


async def rodada(agora: Optional[datetime] = None) -> None:
    from core import confirm, watchers
    from core.skills import registry
    from modules import access, atencao

    if not email_triage.conectado() or not registry.is_enabled("caixa_resumo") or await asyncio.to_thread(rede.sem_internet):
        return
    msgs = await asyncio.to_thread(caixa.novos)
    avisar = [m for m in msgs if caixa.interrompe(m)]
    await asyncio.to_thread(caixa.anotar_importantes, avisar)
    no_celular = int(caixa.estado().get("celular") or 0)
    if access.is_restricted() or not email_triage.do_dono():
        # em visita, bloqueada ou com o perfil de outra pessoa: nada de voz nem de tela, e o marcador fica onde está, para o aviso sair quando liberar.
        # Só o celular do dono recebe já, uma vez por e-mail (antes a caixa de som dizia que havia um aviso)
        await _so_no_celular([m for m in avisar if m["uid"] > no_celular])
        return
    if avisar:
        caixa.citar(avisar)
        ja_foi = all(m["uid"] <= no_celular for m in avisar)
        acao = await watchers.deliver_alert("email", texto_aviso(avisar), so_celular_travado=True,
                                            **({"celular": None} if ja_foi else {}))
        if acao == "celular":  # travou entre a conferência e a entrega
            await asyncio.to_thread(caixa.anotar_estado, celular=max(m["uid"] for m in avisar))
            return
    await asyncio.to_thread(caixa.vistos, msgs)
    agora = agora or datetime.now()
    hora, hoje, est = caixa.hora_do_resumo(), agora.strftime("%Y-%m-%d"), caixa.estado()
    if hora and agora.strftime("%H:%M") >= hora and est.get("resumo_em") != hoje:
        dia = await asyncio.to_thread(caixa.ler, 1)
        if not email_triage.do_dono():
            return  # o perfil trocou durante a leitura: o resumo espera o dono
        imp = [m for m in dia if caixa.importante(m)]
        if dia:
            por = Counter(_rotulo(m) for m in sorted(imp, key=_ordem))
            await watchers.deliver_alert("email_resumo", f"Resumo do e-mail, senhor: {_n(len(dia))} desde ontem, " + (
                f"{len(imp)} importantes ({_lista([f'{n} de {g}' for g, n in por.items()])})" if imp else "nenhum importante")
                + f" e {len(dia) - len(imp)} de ruído.", celular=None)
        await asyncio.to_thread(caixa.anotar_estado, resumo_em=hoje)
        return
    if confirm.pending():
        return
    alvo = await asyncio.to_thread(caixa.anotar_limpeza, [])
    if alvo and await asyncio.to_thread(atencao.pode_oferecer, "sugestao"):
        addr, nome = alvo
        await watchers.deliver_alert(
            "sugestao", "Senhor, um remetente do e-mail sempre entra nas suas limpezas. Quer que eu o trate como ruído?",
            fala=f"Senhor, {nome} sempre entra nas suas limpezas do e-mail. Trato como ruído?", celular=None,
            pergunta=("skill", _oferta_regra(addr, nome, "ruido")), ao_perguntar=lambda: caixa.marcar_sugerido(addr))


@service("caixa_de_entrada")
async def caixa_de_entrada_loop() -> None:
    from modules import modo_leve

    while True:
        await asyncio.sleep(INTERVALO_S)
        try:
            async with modo_leve.trabalho("email", urgente=True):  # V9.6.3: não junto com outra conferência pesada, mas sem esperar muito
                await rodada()
        except asyncio.CancelledError:
            raise
        except ERROS as exc:
            log.warning("Caixa de entrada: a conferência falhou (%s)", type(exc).__name__)
        except Exception:  # noqa: BLE001
            log.exception("Caixa de entrada: a rodada falhou")
