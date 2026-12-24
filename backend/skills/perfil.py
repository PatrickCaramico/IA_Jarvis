"""V9.6.2: perfil vivo por voz ("O que eu sei de você").

Frases:
- "o que você sabe de mim?" -> um resumo por categoria (e o cartão com tudo);
- "anota que eu gosto de café sem açúcar", "guarda que minha mãe se chama Ana", "lembra que o aniversário da minha
  mãe é 12/03", "anota que eu treino terça e quinta às 19h" -> guarda no perfil, como o senhor disse;
- "esquece que eu gosto de café" -> apaga o que fala disso;
- "não guarda mais isso" (o último fato anotado) / "não guarda mais nada sobre o meu trabalho" -> apaga e impede
  que volte, inclusive pelo aprendizado sozinho da IA.

Antes, "lembre que ..." guardava uma frase solta em memoria.json, sem categoria nem origem, e o aprendizado
sozinho não tinha como ser corrigido. O "lembre que" de anotações gerais ("lembre que o wifi da praia é ...") entra por
modules/memory.py e, desde a V9.6.3, fica guardado neste mesmo perfil (fonte, correção e validade: memoria_controle.py).
Dado pessoal: nenhuma destas skills é pública (com a central bloqueada ou no modo visitante, o executor recusa).
"""
from __future__ import annotations

import logging
import re
from typing import Optional

from core.skills import Permission, SkillContext, SkillResult, skill

log = logging.getLogger("jarvis.skills.perfil")

_SAVE_VERBS = r"(?:anota|anote|guarda|guarde|lembra|lembre|lembrar|aprende|aprenda|grava|grave|registra|registre|saiba)"
# o que é intenção ou recado, não um fato sobre o senhor: fica com a oferta de lembrete, as ideias e as tarefas
_NOT_A_FACT = re.compile(r"^(?:eu\s+)?(?:preciso|tenho que|tenho de|vou|devo|deveria|devia|nao posso esquecer|"
                         r"estou|to|tô|acabei|acho)\b")
_FACT_START = (r"(?:eu\s+\w+|nao gosto|gosto|prefiro|adoro|odeio|detesto|sou|moro|trabalho|treino|torco|"
               r"(?:o\s+|a\s+)?(?:meu|minha|meus|minhas)\s+\w+|o aniversario d[oa]s?\s+(?:meu|minha)\s+\w+)")
_SAVE = re.compile(rf"^(?:jarvis\s+)?{_SAVE_VERBS}(?:\s+ai)?(?:\s+(?:na|em)\s+(?:sua\s+)?memoria)?\s+que\s+(?P<fato>{_FACT_START}.*)$")
_FORGET = re.compile(r"^(?:jarvis\s+)?(?:esquece|esqueca|esquecer|apaga|apague)\s+(?:que\s+|o que eu (?:disse|falei) sobre\s+)"
                     r"(?P<assunto>(?:eu|meu|minha|meus|minhas|o aniversario|nao gosto)\b.*|.+)$")
_BLOCK = re.compile(r"^(?:jarvis\s+)?(?:nao|para de|pare de)\s+(?:guarda|guarde|guardar|anota|anote|anotar|aprende|aprenda|"
                    r"aprender|lembra|lembre|lembrar)\s+(?:mais\s+)?(?:(?P<isso>isso|essa informacao|esse fato)(?:\s+mais)?|"
                    r"(?:mais\s+)?(?:nada\s+)?(?:sobre|de|que)\s+(?P<assunto>.+))$")
_ASK = re.compile(r"^(?:jarvis\s+)?(?:o que|que coisas?|quais coisas)\s+(?:voce|vc)\s+(?:sabe|aprendeu|lembra|conhece)\s+"
                  r"(?:de mim|sobre mim|a meu respeito|do meu perfil)\??$|^(?:jarvis\s+)?(?:mostra|abre)\s+(?:o\s+)?meu perfil$")

# 1ª pessoa -> 3ª ("eu gosto" -> "Gosta"); verbo fora da lista: -o vira -a (a maioria dos verbos é -ar)
_VERBS = {"gosto": "gosta", "prefiro": "prefere", "adoro": "adora", "amo": "ama", "odeio": "odeia", "detesto": "detesta",
          "sou": "é", "moro": "mora", "trabalho": "trabalha", "estudo": "estuda", "treino": "treina", "torco": "torce",
          "torço": "torce", "costumo": "costuma", "acordo": "acorda", "durmo": "dorme", "tomo": "toma", "bebo": "bebe",
          "como": "come", "tenho": "tem", "faco": "faz", "faço": "faz", "uso": "usa", "jogo": "joga", "toco": "toca",
          "leio": "lê", "assisto": "assiste", "vou": "vai", "corro": "corre", "escrevo": "escreve", "sigo": "segue",
          "prefiro que": "prefere que", "quero": "quer", "almoco": "almoça", "almoço": "almoça", "janto": "janta",
          "nasci": "nasceu", "pratico": "pratica", "ouço": "ouve", "ouco": "ouve", "vejo": "vê", "sei": "sabe"}
_POSS = {"meu": "o", "minha": "a", "meus": "os", "minhas": "as"}


def third_person(text: str) -> str:
    """'eu gosto de café sem açúcar' -> 'Gosta de café sem açúcar'; 'minha mãe se chama Ana' -> 'A mãe se chama Ana'."""
    t = re.sub(r"\s+", " ", str(text or "")).strip().rstrip(".!")
    t = re.sub(r"^(?:o|a)\s+(?=(?:meu|minha|meus|minhas)\b)", "", t, flags=re.I)
    m = re.match(r"^(?:eu\s+)?(n[aã]o\s+)?(\w+)\b(.*)$", t, re.I)
    if m and (re.match(r"^eu\s", t, re.I) or m.group(2).lower() in _VERBS):
        neg, verb, rest = m.group(1) or "", m.group(2).lower(), m.group(3)
        third = _VERBS.get(verb) or (verb[:-1] + "a" if verb.endswith("o") else verb)
        t = f"{'não ' if neg else ''}{third}{rest}"
    # "da minha mãe" -> "da mãe"; "meu/minha X" no começo ou no meio -> "o/a X" (do senhor)
    t = re.sub(r"\b(d[aeo]s?|n[ao]s?|pel[ao]s?|ao|à)\s+(?:meu|minha|meus|minhas)\b", r"\1", t, flags=re.I)
    t = re.sub(r"\b(meu|minha|meus|minhas)\b", lambda mm: _POSS[mm.group(1).lower()], t, flags=re.I)
    t = re.sub(r"\bmim\b", "ele", t, flags=re.I)
    return t[:1].upper() + t[1:]


def _original_tail(norm: str, original: str, start: int) -> str:
    """O trecho da frase original (com acentos) que corresponde a norm[start:]."""
    from modules.quick_replies import _norm

    skip = len(norm[:start].split())
    words = str(original or "").strip().split()
    # cada palavra original pode virar 0, 1 ou mais palavras normalizadas ("12/03" -> "12 03", "Jarvis," -> "jarvis")
    sizes = [len(_norm(w).split()) for w in words]
    if sum(sizes) != len(norm.split()):
        return norm[start:]
    taken = 0
    for i, size in enumerate(sizes):
        if taken >= skip:
            return " ".join(words[i:]).strip(" .!?")
        taken += size
    return ""


def _parse_save(norm: str, original: str) -> Optional[dict]:
    m = _SAVE.match(norm.strip())
    if not m:
        return None
    fato = m.group("fato")
    if _NOT_A_FACT.match(fato):
        return None
    raw = _original_tail(norm.strip(), original, m.start("fato"))
    return {"fato": raw} if len(raw.split()) >= 2 else None


def _parse_forget(norm: str, original: str) -> Optional[dict]:
    m = _FORGET.match(norm.strip())
    if not m:
        return None
    assunto = m.group("assunto").strip(" ?.!")
    # só "esquece que ..." / "esquece o que eu disse sobre ..." (o "esquece o dentista" antigo fica com a memória)
    return {"assunto": _original_tail(norm.strip(), original, m.start("assunto")) or assunto} if len(assunto) >= 3 else None


def _parse_block(norm: str, original: str) -> Optional[dict]:
    m = _BLOCK.match(norm.strip())
    if not m:
        return None
    if m.group("isso"):
        return {"assunto": ""}
    assunto = (m.group("assunto") or "").strip(" ?.!")
    if re.fullmatch(r"(?:mim|eu|minhas coisas|nada)", assunto):
        return None  # "pare de aprender sobre mim" = desliga o aprendizado todo (modules/memory_learn.py)
    return {"assunto": _original_tail(norm.strip(), original, m.start("assunto"))} if len(assunto) >= 3 else None


def _lower_first(text: str) -> str:
    return text[:1].lower() + text[1:] if text else text


def _card(groups: list[dict], source: str) -> dict:
    from modules import perfil_vivo

    rows = []
    for g in groups:
        for f in g["fatos"][:4]:
            venceu = " (venceu: ainda vale?)" if perfil_vivo.vencida(f) else ""
            rows.append({"label": f"{g['icone']} {g['rotulo']}", "value": "🔒 memória privada" if f.get("privada") else
                         f["texto"] + venceu})
    return {"type": "skill", "data": {"tag": "O QUE EU SEI DE VOCÊ", "source": source, "rows": rows[:14]}}


@skill(
    name="o_que_sabe_de_mim",
    title="dizer o que sei do senhor",
    description=("Resume o que o JARVIS sabe sobre o usuário (perfil vivo: gostos, rotina, pessoas, lugares, trabalho, "
                 "preferências do JARVIS). Use quando ele perguntar o que você sabe dele."),
    permission=Permission.READ,
    timeout=5,
    parse=lambda norm, _o: {} if _ASK.match(norm.strip()) else None,
    params={"type": "object", "properties": {}},
    examples=["o que você sabe de mim?"],
)
def o_que_sabe_de_mim(ctx: SkillContext) -> SkillResult:
    from modules import perfil_vivo

    groups = perfil_vivo.grouped()
    total = sum(len(g["fatos"]) for g in groups)
    if not total:
        return SkillResult(speech=("Ainda não sei nada do senhor. Diga, por exemplo: anota que eu gosto de café sem "
                                   "açúcar. Tudo fica só neste computador."), data={"fatos": []})
    # V9.6.3: o que venceu não é afirmado, e o que é privado só é dito quando perguntam dele
    falaveis = [[f for f in g["fatos"] if not perfil_vivo.vencida(f) and not f.get("privada")] for g in groups]
    highlights = [fs[0]["texto"] for fs in falaveis if fs][:3]
    cats = ", ".join(g["rotulo"].lower() for g in groups[:4])
    speech = (f"Sei {total} {'coisa' if total == 1 else 'coisas'} do senhor, sobre {cats}."
              f"{' Por exemplo: ' + '; '.join(_lower_first(h) for h in highlights) + '.' if highlights else ''} A lista completa está nas Configurações, em O que eu "
              f"sei de você, onde dá para corrigir ou apagar.")
    data = {"fatos": [{"texto": f["texto"], "categoria": g["rotulo"]} for g, fs in zip(groups, falaveis) for f in fs][:40]}
    return SkillResult(speech=speech, cards=[_card(groups, f"{total} fatos · só neste PC")], data=data)


@skill(
    name="anotar_sobre_mim",
    title="anotar no seu perfil",
    description=("Guarda no perfil do usuário um fato que ele disse sobre si mesmo (gosto, rotina, pessoa, lugar, "
                 "trabalho, preferência do JARVIS). Só use quando ele pedir para anotar algo SOBRE ELE."),
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_save,
    params={"type": "object", "required": ["fato"], "properties": {
        "fato": {"type": "string", "description": "O fato como o usuário disse (ex.: 'eu gosto de café sem açúcar')."},
        "categoria": {"type": "string", "enum": ["gostos", "rotina", "pessoas", "lugares", "trabalho", "jarvis", "outros"]}}},
    examples=["anota que eu gosto de café sem açúcar", "guarda que minha mãe se chama Ana"],
)
def anotar_sobre_mim(ctx: SkillContext, fato: str, categoria: str = "") -> SkillResult:
    from modules import perfil_vivo

    text = third_person(fato)
    saved, status = perfil_vivo.add(text, category=categoria or None, phrase=ctx.message or fato, how="dito")
    if status == "credencial":
        return SkillResult(ok=False, speech=("Senha, documento ou dado de banco eu não guardo na memória, senhor. "
                                             "Para chaves, use o cofre nas Configurações."))
    if status == "bloqueado":
        return SkillResult(ok=False, speech=("O senhor pediu para eu não guardar esse assunto, então não anotei. "
                                             "Dá para liberar nas Configurações, em O que eu sei de você."))
    if not saved:
        return SkillResult(ok=False, speech="Não entendi o que anotar, senhor. Pode repetir?")
    if ctx.remote:  # V9.6.3 (mobile): só confirma, sem dizer o que já sabia
        return SkillResult(speech="Anotado, senhor.")
    label = perfil_vivo.CATEGORIES.get(saved["categoria"], ("Outros",))[0].lower()
    if status == "confirmado":
        return SkillResult(speech=f"Eu já sabia, senhor, e agora está confirmado: {_lower_first(saved['texto'])}."
                                  + (" O prazo antigo já tinha passado, então ela ficou sem prazo." if saved.get("prazo_saiu") else ""))
    extra = ""
    if saved.get("aniversario"):
        extra = " Aviso uns dias antes do aniversário."
    return SkillResult(speech=f"Anotado em {label}, senhor: {_lower_first(saved['texto'])}.{extra}",
                       data={"fato": saved})


@skill(
    name="esquecer_sobre_mim",
    title="esquecer algo do seu perfil",
    description="Apaga do perfil do usuário o que ele pedir para esquecer (ex.: 'esquece que eu gosto de café').",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_forget,
    params={"type": "object", "required": ["assunto"], "properties": {
        "assunto": {"type": "string", "description": "O que esquecer, em poucas palavras."}}},
    examples=["esquece que eu gosto de café"],
)
def esquecer_sobre_mim(ctx: SkillContext, assunto: str) -> SkillResult:
    from modules import perfil_vivo

    alvo = third_person(assunto)
    achados = perfil_vivo.achar(alvo)
    if not achados:
        alvo, achados = assunto, perfil_vivo.achar(assunto)
    if len(achados) > perfil_vivo.LOTE:  # V9.6.3: apagar em lote mostra antes e espera o "sim"
        return SkillResult(speech=perfil_vivo.perguntar_lote(alvo, achados), pending=True)
    gone = perfil_vivo.forget(alvo)
    if not gone:
        return SkillResult(speech="Não achei isso no que sei do senhor. Nada foi apagado.")
    if len(gone) == 1:
        return SkillResult(speech=f"Pronto, senhor. Esqueci: {_lower_first(gone[0]['texto'])}.")
    return SkillResult(speech=f"Pronto, senhor. Apaguei {len(gone)} itens sobre isso.")


@skill(
    name="nao_guardar_mais",
    title="não guardar mais um assunto",
    description=("Apaga e impede que o JARVIS volte a guardar um assunto sobre o usuário ('não guarda mais isso', "
                 "'não guarda mais nada sobre o meu trabalho')."),
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_block,
    params={"type": "object", "properties": {
        "assunto": {"type": "string", "description": "O assunto; vazio = o último fato anotado."}}},
    examples=["não guarda mais isso", "não guarda mais nada sobre o meu trabalho"],
)
def nao_guardar_mais(ctx: SkillContext, assunto: str = "") -> SkillResult:
    from modules import perfil_vivo

    if not assunto.strip():
        last = perfil_vivo.last_added()
        if not last:
            return SkillResult(ok=False, speech="Não sei a que o senhor se refere. Diga, por exemplo: não guarda mais nada sobre o meu trabalho.")
        perfil_vivo.block_fact(last["id"])
        return SkillResult(speech=f"Certo, senhor. Apaguei e não guardo mais: {_lower_first(last['texto'])}.")
    try:
        res = perfil_vivo.block(assunto)
    except ValueError as exc:
        return SkillResult(ok=False, speech=str(exc))
    extra = f" Apaguei {res['apagados']} que eu já sabia." if res["apagados"] else ""
    return SkillResult(speech=f"Certo, senhor. Não guardo mais nada sobre {assunto}.{extra}")
