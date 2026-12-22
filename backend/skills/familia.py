"""V9.6.3: Modo Família — o que é da casa, o que é de cada um e as surpresas.

  - "modo família" liga: relógio, clima, música, timers e o que é da casa; o pessoal pede o rosto na hora.
    "Sai do modo família" confere o rosto.
  - "adiciona leite na lista da casa" / "compramos o leite" / "troca leite por leite desnatado na lista da casa"
  - "a gente quer ver Duna" / "mostra os filmes que a gente quer ver" / "a gente já viu Duna"
  - "a gente combinou pizza no sábado" / "o que a gente combinou para o fim de semana?"
  - "isso é só meu" / "o vinho é só meu" (tira o item da casa) / "compartilha o leite com a casa" (item a item)
  - "tem item escondido?" / "recupera o vinho escondido" (o que saiu da casa sem ninguém mostrar o rosto)
  - "guarda uma surpresa para a Lara: jantar no sábado" / "o que é só meu?" (precisam do rosto)
  - "limpa a lista da casa" (mostra o que sai e só apaga aquilo depois do "sim"; precisa do rosto)

Frases que NÃO são desta skill: "coloca leite na lista" fora do modo família (é a lista de compras de quem está dentro),
"isso é privado" (memória, skills/memoria_controle.py) e "o que eu guardei" (skills/onde_guardei.py).
"""
from __future__ import annotations

import re
from typing import Any, Optional

from core.skills import Permission, SkillContext, SkillResult, service, skill
from modules import access, acoes, familia, rotina_previa, shopping

_J = r"^(?:jarvis\s+)?"
_POR = r"(?:adiciona|adicione|coloca|coloque|bota|bote|poe|inclui|inclua|acrescenta|anota)"
_CASA = r"(?:da\s+casa|da\s+familia|da\s+gente)"
_LISTA = rf"(?:n?a\s+(?:nossa\s+lista(?:\s+de\s+compras)?|lista\s+(?:de\s+compras\s+)?{_CASA}))"
_FILMES = r"(?:filmes?|series?|filmes\s+e\s+series)"
_LFILMES = rf"(?:n?[ao]s?\s+(?:nossa\s+lista\s+de\s+{_FILMES}|lista\s+de\s+{_FILMES}\s+{_CASA}|{_FILMES}\s+{_CASA}))"
_COMB = r"(?:(?:n|d)?os\s+(?:nossos\s+)?combinados(?:\s+da\s+casa)?)"
_FALADOS = 5
_SO_MEU = "isso é só meu"  # o pedido repetido depois do rosto: o item já não está na lista para ser achado pelo nome


def _na_casa() -> bool:
    return access.familia() == "ligada"


def _original(fragmento: str, original: str) -> str:
    """O trecho como foi dito (com acento e vírgula) a partir do trecho normalizado."""
    from modules.quick_replies import _norm

    alvo = fragmento.split()
    soltas = [(m.group(0), _norm(m.group(0)).split()) for m in re.finditer(r"\S+", original)]
    soltas = [(p, n) for p, n in soltas if n]
    for i in range(len(soltas)):
        juntas: list[str] = []
        for j in range(i, len(soltas)):
            juntas += soltas[j][1]
            if juntas == alvo:
                return " ".join(p for p, _n in soltas[i:j + 1]).strip(" .,;:!?")
            if len(juntas) >= len(alvo):
                break
    return fragmento


def _lista(textos: list[str]) -> str:
    vistos, resto = textos[:_FALADOS], len(textos) - _FALADOS
    if resto > 0:
        return ", ".join(vistos) + f" e mais {resto}"
    return " e ".join([", ".join(vistos[:-1]), vistos[-1]]) if len(vistos) > 1 else vistos[0]


def _dito(i: dict[str, Any]) -> str:
    if i["tipo"] == "compras":
        return shopping._spoken([i])  # noqa: SLF001 - a mesma fala da lista de compras ("2 litros de leite")
    return i["texto"]


def _cartao(tipo: str, itens: list[dict[str, Any]]) -> dict[str, Any]:
    linhas = []
    for i in itens:
        dia = familia._dia(i)  # noqa: SLF001
        texto = f"{i['qtd']} · {i['texto']}" if i.get("qtd") else i["texto"]
        linhas.append({"label": texto, "value": " · ".join(x for x in (dia, familia.nome(i.get("autor") or "")) if x)})
    return {"type": "skill", "data": {"tag": familia.TIPOS[tipo].upper(), "source": "da casa · quem pôs", "rows": linhas}}


def _qual(achados: list[dict[str, Any]], texto: str) -> SkillResult:
    if not achados:
        return SkillResult(ok=False, speech=f"Não achei {texto} no que é da casa, senhor.")
    return SkillResult(ok=False, speech=f"Qual deles, senhor? {_lista([i['texto'] for i in achados])}.")


# ------------------------------------------------------------------ ligar e desligar
_LIGAR = re.compile(_J + r"(?:(?:ativa|ativar|ative|liga|ligar|ligue|entra|entrar|entre)\s+(?:n?o\s+)?)?modo\s+familia$")
_SAIR = re.compile(_J + r"(?:sai|sair|saia|desliga|desligar|desligue|desativa|desativar|encerra|encerrar)\s+(?:d?o\s+)?modo\s+familia$")


@skill(
    name="familia_ligar",
    title="ligar o modo família",
    description="Liga o modo família: só o que é da casa fica disponível e o pessoal pede o rosto.",
    permission=Permission.ACTION,
    timeout=10,
    llm=False,
    triggers=[_LIGAR.pattern],
    examples=["modo família"],
)
async def familia_ligar(ctx: SkillContext) -> SkillResult:
    import asyncio

    from core import speech
    from modules import profiles

    if not access._has_credentials():  # noqa: SLF001 - sem rosto nem PIN não haveria como voltar
        return SkillResult(ok=False, speech="Antes preciso do seu rosto ou de um PIN, senhor: é assim que se sai do modo família.")
    acoes.ja_registrei()  # nada a desfazer: sair pede o rosto
    sozinho = await asyncio.to_thread(profiles.count) == 1
    access.enter_family()
    await speech.broadcast_access()
    return SkillResult(speech="Modo família ligado, senhor. Fica só o que é da casa; para o resto, eu confiro o rosto."
                       + (" Só o seu perfil está cadastrado; a outra pessoa cria o dela na tela de bloqueio." if sozinho else ""))


@skill(
    name="familia_sair",
    title="sair do modo família",
    description="Encerra o modo família quando a central já foi liberada pelo rosto.",
    permission=Permission.ACTION,
    timeout=10,
    llm=False,
    triggers=[_SAIR.pattern],
    examples=["sai do modo família"],
)
async def familia_sair(ctx: SkillContext) -> SkillResult:
    acoes.ja_registrei()  # com ele ligado, quem atende é modules/sentinel.py (o rosto libera a central)
    return SkillResult(ok=False, speech="O modo família já está desligado, senhor.")


# ------------------------------------------------------------------ pôr na casa
_ADD = (
    ("filmes", re.compile(_J + _POR + rf"\s+(?:o\s+filme\s+|a\s+serie\s+)?(?P<t>.+?)\s+{_LFILMES}$")),
    ("filmes", re.compile(_J + _POR + r"\s+(?:o\s+filme\s+|a\s+serie\s+)?(?P<t>.+?)\s+(?:para|pra)\s+(?:a\s+gente\s+ver|(?:ver|assistir)(?:mos)?\s+juntos)$")),
    ("filmes", re.compile(_J + r"a\s+gente\s+(?:quer|vai\s+querer)\s+(?:ver|assistir)\s+(?:o\s+filme\s+|a\s+serie\s+)?(?P<t>.+)$")),
    ("planos", re.compile(_J + rf"{_POR}\s+(?P<t>.+?)\s+{_COMB}$")),
    ("planos", re.compile(_J + r"(?:a\s+gente|nos)\s+(?:combinou|combinamos)\s+(?:de\s+|que\s+)?(?P<t>.+)$")),
    ("compras", re.compile(_J + _POR + rf"\s+(?P<t>.+?)\s+{_LISTA}$")),
)
_ADD_CASA = re.compile(_J + _POR + r"\s+(?P<t>.+?)\s+na\s+lista(?:\s+de\s+compras)?$")


def _parse_por(norm: str, original: str) -> Optional[dict]:
    for tipo, rx in (*_ADD, *((("compras", _ADD_CASA),) if _na_casa() else ())):
        if m := rx.match(norm):
            return {"tipo": tipo, "texto": _original(m.group("t"), original)}
    return None


@skill(
    name="familia_por",
    title="pôr no que é da casa",
    description="Põe um item na lista da casa, nos filmes para ver juntos ou nos combinados da família.",
    permission=Permission.ACTION,
    timeout=10,
    llm=False,
    casa=True,
    parse=_parse_por,
    params={"type": "object", "required": ["tipo", "texto"], "properties": {
        "tipo": {"type": "string", "enum": list(familia.TIPOS)}, "texto": {"type": "string"}}},
    examples=["adiciona leite na lista da casa", "a gente quer ver Duna", "a gente combinou pizza no sábado"],
)
async def familia_por(ctx: SkillContext, tipo: str, texto: str) -> SkillResult:
    import asyncio

    textos = (shopping._split(texto) or [texto]) if tipo == "compras" else [texto]  # noqa: SLF001
    try:
        novos, ja = await asyncio.to_thread(familia.adicionar, tipo, textos)
    except familia.Recusado as exc:
        return SkillResult(ok=False, speech=str(exc), guardar="Item recusado no que é da casa.")
    await familia.avisar_telas()
    if not novos:
        return SkillResult(speech=f"{ja[0]['texto']} já está lá, senhor. Quem pôs foi {familia.nome(ja[0].get('autor') or '')}.")
    onde = {"compras": "na lista da casa", "filmes": "nos filmes da casa"}.get(tipo)
    if onde:
        fala = f"{_lista([_dito(i) for i in novos])} {onde}, senhor."
    else:
        dia = familia._dia(novos[0])  # noqa: SLF001
        fala = (f"Combinado anotado para {dia}, senhor." if dia else
                f"Combinado anotado, senhor. Sem data, ele vale {familia.VALE_DIAS} dias.")
    return SkillResult(speech=fala[:1].upper() + fala[1:], cards=[_cartao(tipo, novos)])


# ------------------------------------------------------------------ ver
_VER = (
    ("filmes", re.compile(_J + rf"(?:(?:mostra|mostre|quais\s+(?:sao\s+)?|le|lista)\s+(?:os\s+|as\s+)?{_FILMES}\s+(?:{_CASA}|que\s+a\s+gente\s+quer\s+(?:ver|assistir))"
                              rf"|(?:o\s+que|que\s+{_FILMES}|quais\s+{_FILMES})\s+a\s+gente\s+quer\s+(?:ver|assistir)|(?:mostra|mostre)\s+a\s+nossa\s+lista\s+de\s+{_FILMES})$")),
    ("planos", re.compile(_J + r"(?:o\s+que|que)\s+(?:e\s+que\s+)?(?:a\s+gente|nos)\s+(?:combinou|combinamos|tem\s+combinado)(?P<dia>\s+.+)?$")),
    ("planos", re.compile(_J + r"(?:mostra|mostre|quais\s+(?:sao\s+)?)\s*os\s+(?:nossos\s+)?combinados(?:\s+da\s+casa)?(?P<dia>\s+.+)?$")),
    ("compras", re.compile(_J + rf"(?:(?:o\s+que|que)\s+(?:tem|falta|esta|ta)\s+{_LISTA}|(?:mostra|mostre|le|ler|ver)\s+{_LISTA}|o\s+que\s+falta\s+comprar\s+(?:para|pra)\s+(?:a\s+)?casa)$")),
)
_VER_CASA = re.compile(_J + r"(?:(?:o\s+que|que)\s+(?:tem|falta|esta|ta)\s+na\s+lista(?:\s+de\s+compras)?|(?:mostra|mostre|le)\s+a\s+lista(?:\s+de\s+compras)?|o\s+que\s+falta\s+comprar)$")


def _parse_ver(norm: str, original: str) -> Optional[dict]:
    for tipo, rx in (*_VER, *((("compras", _VER_CASA),) if _na_casa() else ())):
        if m := rx.match(norm):
            return {"tipo": tipo, "dia": (m.groupdict().get("dia") or "").strip()}
    return None


@skill(
    name="familia_ver",
    title="ver o que é da casa",
    description="Mostra a lista da casa, os filmes para ver juntos ou os combinados da família, com quem pôs cada item.",
    permission=Permission.READ,
    timeout=10,
    llm=False,
    casa=True,
    parse=_parse_ver,
    params={"type": "object", "required": ["tipo"], "properties": {
        "tipo": {"type": "string", "enum": list(familia.TIPOS)}, "dia": {"type": "string"}}},
    examples=["o que tem na lista da casa?", "mostra os filmes que a gente quer ver", "o que a gente combinou para o fim de semana?"],
)
def familia_ver(ctx: SkillContext, tipo: str, dia: str = "") -> SkillResult:
    itens = familia.itens(tipo)
    quando = familia.dias_de(dia) if dia else None
    if quando:
        itens = [i for i in itens if i.get("de") and i["de"] <= quando[1].isoformat() and i["ate"] >= quando[0].isoformat()]
    if tipo == "planos":
        itens.sort(key=lambda i: i.get("de") or "9999")
    if not itens:
        vazio = {"compras": "A lista da casa está vazia, senhor.", "filmes": "Ainda não há filme nem série para ver juntos, senhor.",
                 "planos": "Não há nada combinado para esse dia, senhor." if quando else "Não há nada combinado, senhor."}
        return SkillResult(speech=vazio[tipo])
    ditos = [_dito(i) + (f", {familia._dia(i)}" if tipo == "planos" and i.get("de") and not quando else "") for i in itens]  # noqa: SLF001
    if len(itens) == 1:
        familia.focar(itens[0]["id"])
        fala = f"{ditos[0]}. Quem pôs foi {familia.nome(itens[0].get('autor') or '')}."
    else:
        fala = _lista(ditos) + "."
    return SkillResult(speech=fala[:1].upper() + fala[1:], cards=[_cartao(tipo, itens)])


# ------------------------------------------------------------------ corrigir, tirar, feito
_ONDE = (("filmes", rf"{_LFILMES}"), ("planos", _COMB), ("compras", _LISTA))
_TROCA = r"(?:troca|troque|muda|mude|corrige|corrija)\s+(?P<a>.+?)\s+(?:por|para|pra)\s+(?P<b>.+?)"
_TIRA = r"(?:tira|tire|remove|remova|apaga|apague)\s+(?P<a>.+?)"


def _de(rx: str) -> str:
    """"na lista da casa" também aceita "da lista da casa"."""
    return rx.replace("n?a\\s+", "[nd]?a\\s+", 1).replace("n?[ao]s?\\s+", "[nd]?[ao]s?\\s+", 1)


_MUDAR = [(t, "corrigir", re.compile(_J + _TROCA + r"\s+" + _de(rx) + "$")) for t, rx in _ONDE]
_MUDAR += [(t, "tirar", re.compile(_J + _TIRA + r"\s+" + _de(rx) + "$")) for t, rx in _ONDE]
_MUDAR += [
    ("compras", "feito", re.compile(_J + r"(?:a\s+gente\s+(?:ja\s+)?comprou|(?:ja\s+)?compramos)\s+(?P<a>.+)$")),
    ("compras", "feito", re.compile(_J + rf"(?:ja\s+)?comprei\s+(?P<a>.+?)\s+(?:d[ao]\s+lista\s+)?{_CASA}$")),
    ("filmes", "feito", re.compile(_J + r"(?:a\s+gente\s+ja\s+(?:viu|assistiu)|ja\s+(?:vimos|assistimos))\s+(?P<a>.+)$")),
]
_MUDAR_CASA = [
    ("compras", "feito", re.compile(_J + r"(?:ja\s+)?comprei\s+(?P<a>.+)$")),
    ("compras", "tirar", re.compile(_J + _TIRA + r"\s+da\s+lista(?:\s+de\s+compras)?$")),
    ("", "corrigir", re.compile(_J + _TROCA + "$")),
]


def _parse_mudar(norm: str, original: str) -> Optional[dict]:
    for tipo, acao, rx in (*_MUDAR, *(_MUDAR_CASA if _na_casa() else ())):
        if m := rx.match(norm):
            args = {"acao": acao, "item": _original(m.group("a"), original), "novo": _original(m.groupdict().get("b") or "", original)}
            if tipo:
                args["tipo"] = tipo
            elif not familia.achar(args["item"]):
                return None  # "troca a música para..." não é da casa
            return args
    return None


@skill(
    name="familia_mudar",
    title="corrigir o que é da casa",
    description="Corrige, tira ou marca como feito um item da casa (qualquer pessoa da casa pode).",
    permission=Permission.ACTION,
    timeout=10,
    llm=False,
    casa=True,
    parse=_parse_mudar,
    params={"type": "object", "required": ["acao", "item"], "properties": {
        "acao": {"type": "string", "enum": ["corrigir", "tirar", "feito"]}, "item": {"type": "string"}, "novo": {"type": "string"},
        "tipo": {"type": "string", "enum": list(familia.TIPOS)}}},
    examples=["troca leite por leite desnatado na lista da casa", "tira o pão da lista da casa", "compramos o leite", "a gente já viu Duna"],
)
async def familia_mudar(ctx: SkillContext, acao: str, item: str, novo: str = "", tipo: str = "") -> SkillResult:
    achados = familia.achar(item, tipo)
    if len(achados) != 1:
        return _qual(achados, item)
    alvo = achados[0]
    try:
        if acao == "corrigir":
            feito = familia.corrigir(alvo["id"], novo)
        elif acao == "tirar":
            feito = (familia.apagar({alvo["id"]}) or [None])[0]
        else:
            feito = familia.marcar_feito(alvo["id"])
    except familia.Recusado as exc:
        return SkillResult(ok=False, speech=str(exc), guardar="Item recusado no que é da casa.")
    if not feito:
        return SkillResult(ok=False, speech="Esse item já saiu, senhor.")
    await familia.avisar_telas()
    if acao == "corrigir":
        dia = familia._dia(feito)  # noqa: SLF001
        return SkillResult(speech=f"Corrigido, senhor: {_dito(feito)}{', ' + dia if dia else ''}.", cards=[_cartao(feito["tipo"], [feito])])
    return SkillResult(speech=f"{feito['texto']} saiu, senhor." if acao == "tirar" else
                       f"{feito['texto']} marcado como {'comprado' if feito['tipo'] == 'compras' else 'visto'}, senhor.")


# ------------------------------------------------------------------ privacidade
@skill(
    name="familia_so_meu",
    title="marcar como só meu",
    description="Tira da casa o último item e guarda só no perfil de quem pôs.",
    permission=Permission.ACTION,
    timeout=10,
    llm=False,
    casa=True,
    parse=lambda norm, original: _parse_so_meu(norm, original),
    params={"type": "object", "properties": {"item": {"type": "string"}}},
    examples=["isso é só meu", "o vinho é só meu"],
)
async def familia_so_meu(ctx: SkillContext, item: str = "") -> SkillResult:
    from modules import palavra_jarvis

    acoes.ja_registrei()  # fora do histórico: o "desfaz" de outra pessoa não pode trazer o item de volta para a casa
    situacao, alvo = familia.tornar_meu(item)
    if situacao == "nada":
        return SkillResult(ok=False, speech="Não sei de qual item o senhor fala. Diga o nome dele: o vinho é só meu.")
    if situacao == "qual":
        return SkillResult(ok=False, speech="Há mais de um item, senhor. Diga o nome: o vinho é só meu.")
    if situacao == "de_outro":
        return SkillResult(ok=False, speech=f"Esse quem pôs foi {familia.nome(alvo['autor'])}, senhor. Só quem pôs pode guardar para si.")
    if situacao == "rosto":
        palavra_jarvis.offer_face(_SO_MEU)
        return SkillResult(speech=f"Esse quem pôs foi {familia.nome(alvo['autor'])}. Quer que eu confira o rosto?")
    await familia.avisar_telas()
    if situacao == "escondido":
        palavra_jarvis.offer_face(_SO_MEU)
        return SkillResult(speech="Já saiu da casa. Para guardar no seu perfil, quer que eu confira seu rosto?")
    if situacao == "copia":
        return SkillResult(speech="Guardei só no seu perfil. Não sei quem pôs esse item; se foi outra pessoa, ela ainda pode "
                                  "recuperar dizendo o nome dele.", guardar="Item guardado só no perfil.")
    return SkillResult(speech="Certo, senhor. Saiu da casa e ficou só no perfil de quem pôs.", guardar="Item guardado só no perfil.")


# ------------------------------------------------------------------ escondidos sem dono
_RECUPERA = re.compile(_J + r"(?:recupera|recupere|recuperar)\s+(?:(?:o\s+)?item\s+escondido\s+(?P<a>.+)|(?P<b>.+?)\s+escondid[oa])$")


def _parse_recuperar(norm: str, original: str) -> Optional[dict]:
    m = _RECUPERA.match(norm)
    return {"texto": _original(m.group("a") or m.group("b"), original)} if m else None


@skill(
    name="familia_recuperar",
    title="recuperar um item escondido",
    description="Traz para o perfil de quem mostrou o rosto um item que saiu da casa sem dono, pelo nome dele.",
    permission=Permission.ACTION,
    timeout=10,
    llm=False,
    parse=_parse_recuperar,
    params={"type": "object", "required": ["texto"], "properties": {"texto": {"type": "string"}}},
    examples=["recupera o vinho escondido"],
)
def familia_recuperar(ctx: SkillContext, texto: str) -> SkillResult:
    acoes.ja_registrei()  # o texto é privado: fora do histórico
    if not familia.recuperar(texto):
        return SkillResult(ok=False, speech="Não achei item escondido com esse nome, senhor. Preciso do nome inteiro, como foi dito.",
                           guardar="Item escondido não encontrado.")
    return SkillResult(speech="Recuperado, senhor. Está só no seu perfil.", guardar="Item guardado só no perfil.")


@skill(
    name="familia_escondidos",
    title="ver se há item escondido",
    description="Diz quantos itens saíram da casa sem dono e quando somem, sem dizer quais.",
    permission=Permission.READ,
    timeout=10,
    llm=False,
    casa=True,
    triggers=[_J + r"(?:tem|ha|quais\s+sao\s+os)\s+(?:algum\s+)?(?:item|itens)\s+escondidos?$", _J + r"o\s+que\s+(?:ficou|esta)\s+escondido$"],
    examples=["tem item escondido?"],
)
def familia_escondidos(ctx: SkillContext) -> SkillResult:
    from datetime import datetime

    itens = familia.escondidos()
    if not itens:
        return SkillResult(speech="Não há item escondido, senhor.")
    n = len(itens)
    return SkillResult(speech=f"{'Há 1 item escondido' if n == 1 else f'Há {n} itens escondidos'}, sem dono. O primeiro some depois de "
                              f"{datetime.fromtimestamp(min(i['some'] for i in itens)):%d/%m}. Quem pôs diz: recupera, o nome dele, escondido.")


@service("familia_escondidos")
async def avisar_escondidos() -> None:
    """Antes, o item escondido sem dono sumia em 7 dias sem ninguém saber. Agora ele só some depois do aviso (sem o texto)."""
    import asyncio

    await asyncio.sleep(90)
    await asyncio.to_thread(acoes.esquecer_da_casa)  # cópias do "desfaz" feitas antes desta correção
    while True:
        await avisar_uma_vez()
        await asyncio.sleep(3600)


async def avisar_uma_vez() -> bool:
    import asyncio
    import time

    from core import watchers

    vao = [i for i in await asyncio.to_thread(familia.escondidos) if not i["avisado"] and i["some"] - time.time() <= 86400]
    if not vao:
        return False
    n = len(vao)
    texto = (f"{'Um item que saiu' if n == 1 else f'{n} itens que saíram'} da casa sem dono {'some' if n == 1 else 'somem'} amanhã. "
             "Quem pôs mostra o rosto e diz: recupera, o nome dele, escondido.")
    if await watchers.deliver_alert("familia", texto, publico=True, celular=None) in {"descartar", "repetido"}:
        return False
    await asyncio.to_thread(familia.marcar_avisados, {i["id"] for i in vao})
    return True


def _parse_so_meu(norm: str, original: str) -> Optional[dict]:
    if re.match(_J + r"(?:(?:isso|esse|essa|esse\s+item)\s+(?:e|eh)\s+so\s+meu|deixa\s+isso\s+so\s+(?:para|pra)\s+mim)$", norm):
        return {}
    m = re.match(_J + r"(?:o|a|os|as)\s+(?P<t>.+?)\s+(?:e|eh|sao)\s+so\s+me(?:u|us)$", norm)
    return {"item": _original(m.group("t"), original)} if m and familia.achar(m.group("t")) else None


_SURPRESA = re.compile(_J + r"(?:(?:guarda|guarde|anota|anote|registra)\s+(?:uma\s+|a\s+)?)?surpresa\s+(?:para|pra|pro)\s+(?:a\s+|o\s+)?(?!mim\b)(?P<para>\w+)\s+(?P<t>.+)$")


def _parse_surpresa(norm: str, original: str) -> Optional[dict]:
    m = _SURPRESA.match(norm)
    return {"para": _original(m.group("para"), original), "texto": _original(m.group("t"), original)} if m else None


@skill(
    name="familia_surpresa",
    title="guardar uma surpresa",
    description="Guarda uma surpresa só no perfil de quem pediu.",
    permission=Permission.ACTION,
    timeout=10,
    llm=False,
    parse=_parse_surpresa,
    params={"type": "object", "required": ["para", "texto"], "properties": {"para": {"type": "string"}, "texto": {"type": "string"}}},
    examples=["guarda uma surpresa para a Lara: jantar no sábado"],
)
def familia_surpresa(ctx: SkillContext, para: str, texto: str) -> SkillResult:
    try:
        familia.surpresa(para, texto)
    except familia.Recusado as exc:
        return SkillResult(ok=False, speech=str(exc), guardar="Surpresa recusada.")
    return SkillResult(speech=f"Guardado só no perfil de {familia.nome(familia.quem_fala())}, e fica entre nós.", guardar="Item guardado só no perfil.")


@skill(
    name="familia_tem_surpresa",
    title="perguntar por surpresa",
    description="Responde sempre a mesma coisa quando alguém pergunta se há surpresa para si.",
    permission=Permission.READ,
    timeout=5,
    llm=False,
    casa=True,
    triggers=[_J + r"(?:.+\s+)?surpresas?\b.*\s(?:para|pra)\s+(?:mim|mi|mi\s+hoje)$", _J + r"(?:tem|existe|ha)\s+(?:alguma\s+)?surpresa$"],
    examples=["tem surpresa para mim?"],
)
def familia_tem_surpresa(ctx: SkillContext) -> SkillResult:
    # A mesma frase com ou sem surpresa guardada: "não tem" dito só quando não há entregaria o "tem"
    return SkillResult(speech="Sobre surpresa eu nunca digo nem que sim nem que não, senhor.")


@skill(
    name="familia_meus",
    title="ver o que é só meu",
    description="Mostra na tela o que a pessoa guardou só para si, inclusive as surpresas.",
    permission=Permission.READ,
    timeout=10,
    llm=False,
    triggers=[_J + r"(?:o\s+que\s+(?:e|esta|ficou)\s+so\s+meu|(?:mostra|mostre|quais\s+sao)\s+(?:as\s+)?minhas\s+surpresas|o\s+que\s+eu\s+guardei\s+so\s+(?:para|pra)\s+mim)$"],
    examples=["o que é só meu?", "mostra as minhas surpresas"],
)
def familia_meus(ctx: SkillContext) -> SkillResult:
    itens = familia.meus()
    if not itens:
        return SkillResult(speech="Não há nada guardado só para o senhor.")
    linhas = [{"label": f"Surpresa para {i['para']}" if i["tipo"] == "surpresa" else familia.TIPOS[i["tipo"]].capitalize(),
               "value": i["texto"]} for i in itens]
    return SkillResult(speech=f"{'Está' if len(itens) == 1 else 'Estão'} na tela, senhor. Não leio em voz alta.",
                       guardar="Lista do que é só do perfil.",
                       cards=[{"type": "skill", "data": {"tag": "SÓ MEU", "source": "só neste perfil", "rows": linhas}}])


_COMPARTILHA = re.compile(_J + r"(?:compartilha|compartilhe|divide|divida)\s+(?P<t>.+?)\s+com\s+(?:a\s+(?:casa|familia)|todos\s+da\s+casa)$")


@skill(
    name="familia_compartilhar",
    title="compartilhar com a casa",
    description="Leva um único item do perfil para o que é da casa.",
    permission=Permission.ACTION,
    timeout=10,
    llm=False,
    parse=lambda norm, original: {"texto": _original(m.group("t"), original)} if (m := _COMPARTILHA.match(norm)) else None,
    params={"type": "object", "required": ["texto"], "properties": {"texto": {"type": "string"}}},
    examples=["compartilha o leite com a casa"],
)
async def familia_compartilhar(ctx: SkillContext, texto: str) -> SkillResult:
    achados = familia.compartilhar(texto)
    if not achados:  # a lista de compras de quem está dentro também pode ceder um item
        i = shopping._find([x for x in shopping.list_items() if not x.get("comprado")], re.sub(r"^(?:o|a|os|as)\s+", "", texto, flags=re.I))  # noqa: SLF001
        if not i:
            return SkillResult(ok=False, speech=f"Não achei {texto} no que é só seu, senhor. Compartilho um item por vez, pelo nome.")
        familia.adicionar("compras", [f"{i['qtd']} de {i['texto']}" if i.get("qtd") and not str(i["qtd"]).isdigit() else i["texto"]])
        shopping.remove(i["id"])
        await shopping.announce()
        achados = [{**i, "tipo": "compras"}]
    if len(achados) > 1:
        return _qual(achados, texto)
    await familia.avisar_telas()
    return SkillResult(speech=f"{achados[0]['texto']} agora é da casa, senhor.")


# ------------------------------------------------------------------ limpar em lote (prévia + "sim")
_LIMPA = re.compile(_J + rf"(?:limpa|limpe|esvazia|esvazie|apaga|apague)\s+(?:tod[ao]s?\s+)?(?:(?P<compras>(?:a\s+)?(?:nossa\s+lista|lista\s+(?:de\s+compras\s+)?{_CASA}))"
                         rf"|(?P<filmes>(?:os\s+|as\s+|a\s+)?(?:{_FILMES}\s+{_CASA}|(?:nossa\s+)?lista\s+de\s+{_FILMES}(?:\s+{_CASA})?))|(?P<planos>(?:os\s+)?(?:nossos\s+)?combinados(?:\s+da\s+casa)?))$")


@skill(
    name="familia_limpar",
    title="limpar o que é da casa",
    description="Mostra o que sairia da lista da casa, dos filmes ou dos combinados e pede o sim.",
    permission=Permission.READ,
    timeout=10,
    llm=False,
    parse=lambda norm, original: {"tipo": next(t for t in familia.TIPOS if m.group(t))} if (m := _LIMPA.match(norm)) else None,
    params={"type": "object", "required": ["tipo"], "properties": {"tipo": {"type": "string", "enum": list(familia.TIPOS)}}},
    examples=["limpa a lista da casa"],
)
def familia_limpar(ctx: SkillContext, tipo: str) -> SkillResult:
    itens = familia.itens(tipo, com_vencidos=True)
    if not itens:
        return SkillResult(speech="Já está vazio, senhor.")
    return _previa_limpar(tipo, itens)


def _previa_limpar(tipo: str, itens: list[dict[str, Any]], antes: str = "") -> SkillResult:
    """O "sim" vale para o que foi mostrado, e só para quem ouviu. Pela voz, só para o que foi falado: o resto vira outra
    pergunta. Escrevendo, a lista inteira está no cartão."""
    from core import confirm
    from modules import palavra_jarvis

    ditos = itens[:_FALADOS] if palavra_jarvis.from_voice() else itens
    resto = [i["id"] for i in itens[len(ditos):]]
    previa = rotina_previa.congelar("familia_apagar", quem=familia.quem_fala(), lista=tipo, itens=ditos, resto=resto)
    confirm.offer("skill", {"name": "familia_apagar", "message": "", "args": {"previa": previa}})
    n = len(ditos)
    fala = f"{antes}Vou tirar {'1 item' if n == 1 else f'{n} itens'} de {familia.TIPOS[tipo]}: {_lista([i['texto'] for i in ditos])}. "
    if resto:
        fala += f"{'O outro' if len(resto) == 1 else f'Os outros {len(resto)}'} eu pergunto depois. "
    return SkillResult(speech=fala + "Posso apagar?", pending=True, cards=[_cartao(tipo, ditos)])


@skill(
    name="familia_apagar",
    title="apagar itens da casa",
    description="Apaga da casa exatamente os itens mostrados na prévia.",
    permission=Permission.ACTION,
    timeout=10,
    llm=False,
    params={"type": "object", "required": ["previa"], "properties": {"previa": {"type": "string"}}},
)
async def familia_apagar(ctx: SkillContext, previa: str) -> SkillResult:
    p = rotina_previa.usar(previa)
    if not p or p["tipo"] != "familia_apagar":
        return SkillResult(ok=False, speech="Essa pergunta já passou, senhor. Peça de novo.")
    if p["quem"] != familia.quem_fala():
        return SkillResult(ok=False, speech="Essa pergunta não foi para você, então não apaguei nada.")
    fora, ficaram = familia.apagar_mostrados(p["itens"])
    await familia.avisar_telas()
    fala = f"{'1 item saiu' if fora == 1 else f'{fora} itens saíram'}, senhor."
    if ficaram:
        fala += f" {'Um mudou' if ficaram == 1 else f'{ficaram} mudaram'} depois da pergunta e {'ficou' if ficaram == 1 else 'ficaram'}."
    resto = [i for i in familia.itens(p["lista"], com_vencidos=True) if i["id"] in set(p["resto"])]
    return _previa_limpar(p["lista"], resto, fala + " ") if resto else SkillResult(speech=fala)
