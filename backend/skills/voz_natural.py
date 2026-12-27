"""Voz mais natural (V9.6.3): responder curto ou completo, falar baixo, repetir a última fala, corrigir o pedido anterior
("não, o outro") e a música do PC sem depender da internet.

"Jarvis, responde curto" / "respostas completas"   -> o padrão das respostas longas
"Jarvis, fala baixo" / "volta ao normal"           -> sussurro (de noite ele já liga sozinho)
"Jarvis, repete a última coisa"
"Jarvis... não, o bloco de notas"                  -> refaz o pedido anterior com o alvo certo, e desfaz o que der
"Jarvis, pausa a música" / "próxima música"

O corte da fala ("Jarvis" no meio) fica em core/speech.cortar_por_voz e no ouvido (scripts/voice_listener.py).
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Any, Optional

from core.skills import Permission, SkillContext, SkillResult, executor, skill
from modules import acoes, prefs

log = logging.getLogger("jarvis.voz_natural")
_J = r"^(?:jarvis\s+)?"


# ------------------------------------------------------------------ respostas curtas ou completas
_CURTA = re.compile(_J + r"(?:responde|responda|resposta|fala|seja)\s+(?:mais\s+)?(?:curto|curta|breve|resumido|resumida)$|"
                    + _J + r"(?:(?:quero|usa|com)\s+)?respostas\s+(?:mais\s+)?curtas$")
_COMPLETA = re.compile(_J + r"(?:(?:quero|usa|com)\s+)?respostas\s+(?:mais\s+)?(?:completas|longas|inteiras)$|"
                       + _J + r"(?:responde|responda)\s+(?:completo|tudo|inteiro)$")


def _parse_resposta(norm: str, original: str) -> Optional[dict]:
    if _CURTA.match(norm):
        return {"modo": "curta"}
    return {"modo": "completa"} if _COMPLETA.match(norm) else None


@skill(
    name="voz_resposta",
    title="ajustar o tamanho das respostas",
    description="Define se o JARVIS fala só o começo das respostas longas (o resto fica na tela) ou a resposta inteira.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_resposta,
    params={"type": "object", "properties": {"modo": {"type": "string", "enum": ["curta", "completa"]}}, "required": ["modo"]},
    examples=["responde curto", "respostas completas"],
)
def voz_resposta(ctx: SkillContext, modo: str) -> SkillResult:
    prefs.update({"resposta_curta": modo == "curta"})
    return SkillResult(speech="Certo, senhor. Falo o principal e deixo o resto na tela." if modo == "curta" else
                       "Certo, senhor. Passo a falar a resposta inteira.")


# ------------------------------------------------------------------ sussurro
_BAIXO = re.compile(_J + r"(?:(?:fala|fale|falar|responde|responda)\s+(?:mais\s+)?(?:baixo|baixinho)|sussurra|sussurre|"
                         r"(?:liga\s+(?:o\s+)?)?modo\s+sussurro)$")
_NORMAL = re.compile(_J + r"(?:volta\s+ao\s+normal|(?:pode\s+)?(?:fala|fale|falar)\s+(?:normal|normalmente|alto|mais\s+alto)|"
                          r"voz\s+normal|(?:para|pare)\s+de\s+sussurrar|desliga\s+(?:o\s+)?modo\s+sussurro)$")


def _parse_baixo(norm: str, original: str) -> Optional[dict]:
    if _BAIXO.match(norm):
        return {"ligar": True}
    if not _NORMAL.match(norm):
        return None
    if norm.endswith("volta ao normal"):
        from core import speech
        from modules import system_control

        if system_control._previous_state["active"] and not speech.sussurro_ativo():  # noqa: SLF001
            return None  # modo cinema ligado: "volta ao normal" é sobre o volume e o brilho
    return {"ligar": False}


@skill(
    name="voz_baixa",
    title="falar baixo",
    description="Faz o JARVIS falar baixo (sussurro) ou voltar à voz normal. Aviso crítico e alarme continuam no volume normal.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_baixo,
    params={"type": "object", "properties": {"ligar": {"type": "boolean"}}, "required": ["ligar"]},
    examples=["fala baixo", "volta ao normal"],
)
def voz_baixa(ctx: SkillContext, ligar: bool) -> SkillResult:
    from core import speech
    from modules import atencao

    p = prefs.get_all()
    if ligar:
        antes = p.get("voz_baixa") or "auto"
        prefs.update({"voz_baixa": "sempre", "voz_normal_ate": "",  # a escolha das Configurações volta depois
                      "voz_baixa_antes": p.get("voz_baixa_antes") or "" if antes == "sempre" else antes})
        return SkillResult(speech="Falo baixo, senhor. Aviso crítico e alarme continuam no volume normal.")
    # V9.6.3: "fala baixo" trocava o "nunca" das Configurações por "sempre", e a volta o esquecia (virava automático)
    era_nunca = "nunca" in (p.get("voz_baixa"), p.get("voz_baixa_antes") if p.get("voz_baixa") == "sempre" else "")
    noite = atencao._noite()  # noqa: SLF001
    prefs.update({"voz_baixa": "nunca" if era_nunca else "auto", "voz_baixa_antes": "",
                  "voz_normal_ate": speech.fim_da_noite() if noite and not era_nunca else ""})
    return SkillResult(speech="Voz normal até de manhã, senhor." if noite and not era_nunca else "Voz normal, senhor.")


# ------------------------------------------------------------------ repetir
@skill(
    name="voz_repetir",
    title="repetir a última fala",
    description="Repete a última coisa que o JARVIS falou (resposta ou aviso).",
    permission=Permission.READ,
    timeout=5,
    llm=False,
    triggers=[_J + r"(?:pode\s+)?(?:repete|repita|repetir)(?:\s+(?:por\s+favor|isso|a\s+ultima\s+(?:coisa|resposta|fala|frase)"
                   r"|a\s+resposta|o\s+que\s+(?:voce\s+)?(?:disse|falou)))?$",
              _J + r"o\s+que\s+(?:e\s+que\s+)?(?:voce|vc)\s+(?:disse|falou)$"],
    examples=["repete a última coisa"],
)
def voz_repetir(ctx: SkillContext) -> SkillResult:
    from core import runtime, session, speech

    marca = speech.ultima_marca()
    if speech.ultima_proibida() and ctx.remote:  # V9.6.3 (mobile): antes caía na resposta anterior da conversa, como se fosse a última
        return SkillResult(speech="A última coisa que eu disse fica só no seu PC, senhor.")
    if speech.ultima_proibida():  # V9.6.3: dado de saúde: está na tela, a voz não diz de novo
        return SkillResult(speech="Isso eu não repito em voz alta, senhor. Está no seu diário, na tela.")
    if marca == "pc" and not ctx.remote:
        runtime.marcar_so_neste_pc()  # V9.6.3 (mobile): repetida no PC, continua só no PC
    texto = speech.ultima_fala() or next((h["content"] for h in reversed(session.conversa()) if h.get("role") == "assistant"), "")
    texto = re.sub(r"^(?:Eu disse:\s*)+", "", texto)
    return SkillResult(speech=f"Eu disse: {texto}" if texto else "Ainda não disse nada para repetir, senhor.")


# ------------------------------------------------------------------ "não, o outro"
VALE_S = 120
_ultimo: dict[str, Any] = {}
_ARTIGO = r"(?:o|a|os|as|no|na|nos|nas|um|uma)"
_NUM = re.compile(r"\d+(?:[.,:]\d+)?")
_COM_PALAVRA = re.compile(_J + r"nao\s+(?:e|era|foi|quis\s+dizer|quero\s+dizer|eu\s+disse|eu\s+quis\s+dizer)\s+(?P<x>.+)$|"
                          + _J + r"(?:na\s+verdade|quer\s+dizer|quis\s+dizer)\s+(?P<y>.+)$")
_DIRETO = re.compile(_J + rf"nao\s+(?P<x>(?:{_ARTIGO}\s+.+|(?:em\s+|para\s+|por\s+)?\d.*))$")
_SO_ALVO = re.compile(_J + rf"(?P<x>(?:e\s+)?(?:{_ARTIGO}\s+.+|\d.*))$")
_OUTRO = re.compile(r"^(?:o|a)\s+outr[oa]$")


@executor.observe
def _lembrar(ev: dict) -> None:
    if ev.get("name") in ("corrigir_pedido", "voz_repetir"):
        return
    novo = {"kind": ev.get("kind"), "name": ev.get("name", ""), "args": dict(ev.get("args") or {}),
            "message": str(ev.get("message") or ""), "em": time.monotonic(),
            "acao": ev.get("acao"), "timers": list(ev.get("timers") or [])}  # exatamente o que ESTE pedido fez
    _ultimo.clear()
    _ultimo.update(novo)


def _vale() -> bool:
    return bool(_ultimo.get("message")) and time.monotonic() - _ultimo["em"] < VALE_S


def _parse_correcao(norm: str, original: str) -> Optional[dict]:
    if not _vale() or len(norm.split()) > 12:
        return None
    m = _COM_PALAVRA.match(norm) or _DIRETO.match(norm)
    if not m and time.monotonic() < _ultimo.get("espera", 0):  # resposta ao "Qual, senhor?"
        m = _SO_ALVO.match(norm)
    if not m:
        return None
    alvo = (m.groupdict().get("x") or m.groupdict().get("y") or "").strip()
    ditas = re.sub(r"[.!?]+$", "", original.strip()).split()
    n = len(alvo.split())
    return {"alvo": " ".join(ditas[-n:]) if n <= len(ditas) else alvo}  # com os acentos do senhor


def nova_frase(antiga: str, alvo: str, args: Optional[dict] = None) -> str:
    """O pedido anterior com o alvo trocado: "timer de 10 minutos" + "15" -> "timer de 15 minutos"."""
    from modules.quick_replies import _norm

    antiga = re.sub(r"^\s*jarvis[\s,]+", "", antiga.strip(), flags=re.I).rstrip(" .!?")
    num = _NUM.search(alvo)
    if num and len(_NUM.findall(antiga)) == 1:
        velho = _NUM.search(antiga)
        resto_velho, resto_novo = antiga[velho.end():], alvo[num.end():].strip()
        unidade = re.match(r"\s*(?:segundos?|minutos?|horas?|min|h|s|%|por\s*cento)\b", resto_velho, re.I)
        if resto_novo and unidade:
            resto_velho = f" {resto_novo}{resto_velho[unidade.end():]}"
        return f"{antiga[:velho.start()]}{num.group(0)}{resto_velho}"
    palavras = antiga.split()
    norms = [_norm(p) for p in palavras]
    for v in sorted((_norm(str(v)) for v in (args or {}).values() if isinstance(v, str) and v), key=len, reverse=True):
        alvo_v = v.split()
        for i in range(1, len(norms) - len(alvo_v) + 1):
            if norms[i:i + len(alvo_v)] == alvo_v:
                ini = i - 1 if i > 1 and re.fullmatch(_ARTIGO, norms[i - 1]) and re.match(rf"{_ARTIGO}\s", _norm(alvo)) else i
                return " ".join([*palavras[:ini], alvo, *palavras[i + len(alvo_v):]])
    return f"{palavras[0]} {alvo}" if palavras else alvo


def _outro_valor(nome: str, args: dict) -> Optional[dict]:
    """"o outro" só tem resposta certa quando a habilidade tem duas opções."""
    from core.skills import registry

    sk = registry.get(nome)
    for k, spec in ((sk.params.get("properties") or {}) if sk else {}).items():
        opcoes = spec.get("enum") or []
        if len(opcoes) == 2 and args.get(k) in opcoes:
            return {**args, k: next(o for o in opcoes if o != args[k])}
    return None


class _Anterior:
    """O que o pedido errado fez. Só fica desfeito se o pedido corrigido der certo (antes desfazia primeiro, e uma
    correção que falhava deixava o senhor sem nenhum dos dois).

    Lista e lembrete moram no mesmo arquivo do pedido novo, então saem ANTES dele, com uma cópia que volta se ele falhar.
    Timer e o que tem volta própria (volume, foco) saem depois."""

    def __init__(self, ult: dict) -> None:
        self.timers = ult.get("timers") or []
        self.frase = acoes.frase_segura(ult["message"])
        self.ident = ult.get("acao")
        self.copia: Optional[dict] = None
        self.feita: Optional[dict] = None
        self.falhou = False

    def _desfazivel(self) -> bool:
        return bool(self.feita and self.feita.get("reversivel") and not self.feita.get("desfeito"))

    async def preparar(self) -> None:
        self.feita = await asyncio.to_thread(acoes.por_id, self.ident)
        if self.timers or not self._desfazivel() or self.feita.get("volta"):
            return
        self.copia = await asyncio.to_thread(acoes.copia_para_refazer, self.ident)
        ok = bool(self.copia) and (await asyncio.to_thread(acoes.desfazer, self.ident, False))[0]
        if not ok:
            self.copia, self.falhou = None, True

    async def manter(self) -> None:
        """O pedido corrigido não deu certo (ou ainda espera o "sim"): o anterior volta a valer."""
        if self.copia and not await asyncio.to_thread(acoes.refazer, self.copia):
            log.error("Correção: o pedido novo falhou e não consegui devolver o anterior (%s)", self.ident)
            raise RuntimeError("não devolvi o pedido anterior")

    async def concluir(self) -> str:
        """Deu certo: termina de desfazer o anterior. Devolve o que não voltou, para dizer ao senhor."""
        from modules import tools

        if self.timers:
            for t in self.timers:
                tools._cancel_timer(t)  # noqa: SLF001
            return ""
        feita = self.feita
        if self.copia:
            await asyncio.to_thread(acoes.anotar_desfeito, feita["titulo"])
            return ""
        if self.falhou:
            return " O anterior eu não consegui desfazer."
        if not feita or feita.get("nivel") == "leitura" or feita.get("resultado") == "falha" or feita.get("desfeito"):
            return ""
        if self._desfazivel():
            ok, _fala = await asyncio.to_thread(acoes.desfazer, self.ident)
            return "" if ok else " O anterior eu não consegui desfazer."
        if feita.get("nivel") in ("externa", "irreversivel"):
            return " O que já foi feito antes não tem volta."
        return " O anterior continua aberto." if re.match(r"(?:abr|inici|acess)", self.frase.lower()) else ""


@skill(
    name="corrigir_pedido",
    title="corrigir o pedido anterior",
    description="Refaz o último pedido com o alvo certo quando o usuário corrige: \"não, o outro\", \"não, 15 minutos\".",
    permission=Permission.ACTION,
    timeout=60,
    llm=False,
    parse=_parse_correcao,
    params={"type": "object", "properties": {"alvo": {"type": "string"}}, "required": ["alvo"]},
    examples=["não, o bloco de notas", "não, 15 minutos", "não, o outro"],
)
async def corrigir_pedido(ctx: SkillContext, alvo: str) -> SkillResult:
    from core.skills import registry
    from modules.quick_replies import _norm

    ult = dict(_ultimo)
    acoes.ja_registrei()  # quem entra no histórico é o pedido refeito, com o motivo
    args = None
    if _OUTRO.match(_norm(alvo)):
        args = _outro_valor(ult["name"], ult["args"])
        if args is None:
            _ultimo["espera"] = time.monotonic() + 30
            return SkillResult(ok=False, speech="Qual, senhor?")
        nome, frase = ult["name"], ult["message"]
    else:
        frase = nova_frase(ult["message"], alvo, ult["args"])
        hit = registry.match(_norm(frase), frase)
        nome = hit[0].name if hit else ""
        args = hit[1] if hit else None
        if ult["name"] and nome != ult["name"]:
            _ultimo["espera"] = time.monotonic() + 30
            return SkillResult(ok=False, speech="Não entendi a correção, senhor. Qual é o certo?")
    log.info("Correção do pedido anterior: %s", nome or "função local")
    anterior = _Anterior(ult)
    await anterior.preparar()
    certo = False
    try:
        r, certo = await _refazer_pedido(ctx, nome, args, frase)
    finally:
        if not certo:
            try:
                await anterior.manter()
            except RuntimeError:
                r = SkillResult(ok=False, speech="A correção não deu certo e o pedido anterior se perdeu, senhor. "
                                                 "Peça de novo, por favor.")
    if certo:
        r.speech = f"{r.speech or 'Pronto, senhor.'}{await anterior.concluir()}"
    return r


async def _refazer_pedido(ctx: SkillContext, nome: str, args: Optional[dict], frase: str) -> tuple[SkillResult, bool]:
    """Faz o pedido com o alvo certo. (resposta, deu certo)."""
    from modules import tools
    from modules.quick_replies import _norm

    with acoes.motivo("correção do seu pedido anterior"):
        if nome:
            r = await executor.execute(nome, args, SkillContext(message=frase, norm=_norm(frase), origin=ctx.origin,
                                                                user_name=ctx.user_name, device=ctx.device, remote=ctx.remote))
            return r, bool(r.ok and not r.pending)
        antes = await asyncio.to_thread(acoes.foto)
        marca, timers = acoes.vigiar_registro(), set(tools._timers)  # noqa: SLF001
        fala = await tools.run(frase, ctx.user_name)
        if not fala:
            return SkillResult(ok=False, speech="Não entendi a correção, senhor. Diga o pedido inteiro, por favor."), False
        from core.turns import _registrar_legado

        await _registrar_legado(frase, fala, antes)
        certo = acoes.resultado_da_fala(fala) != "falha"
        if certo:
            executor.notify({"kind": "phrase", "message": frase, "acao": marca.get("id"),
                             "timers": sorted(set(tools._timers) - timers)})  # noqa: SLF001
    return SkillResult(ok=certo, speech=fala), certo


# ------------------------------------------------------------------ música do PC (também sem internet)
_MUSICA = (
    ("pausar", re.compile(_J + r"(?:pausa|pause|para|pare)\s+(?:a\s+)?musica$")),
    ("continuar", re.compile(_J + r"(?:continua|continue|retoma|retome|volta|despausa|toca|tocar)\s+(?:a\s+)?musica$")),
    ("proxima", re.compile(_J + r"(?:(?:proxima|pula|passa|avanca|troca)\s+(?:(?:a|essa|de|para\s+a\s+proxima)\s+)?(?:musica|faixa)|"
                                r"(?:toca|coloca|poe)\s+a\s+proxima(?:\s+musica)?)$")),
    ("anterior", re.compile(_J + r"(?:(?:toca\s+|volta\s+(?:para\s+)?)?(?:a\s+)?(?:musica|faixa)\s+anterior)$")),
)
_FALA_MUSICA = {"pausar": "Música pausada, senhor.", "continuar": "Tocando, senhor.", "proxima": "Próxima, senhor.",
                "anterior": "Voltei uma, senhor."}
_TECLA = {"pausar": "pausar", "continuar": "continuar", "proxima": "proximo", "anterior": "anterior"}


def _parse_musica(norm: str, original: str) -> Optional[dict]:
    return next(({"acao": a} for a, rx in _MUSICA if rx.match(norm)), None)


def _saindo_som() -> Optional[bool]:
    """Tem som saindo do PC (caixa ou fone)? None = não deu para medir."""
    from modules import palavra_jarvis

    if not palavra_jarvis._WINDOWS:  # noqa: SLF001
        return None
    try:
        return palavra_jarvis._meter_thread().submit(palavra_jarvis._peak).result(timeout=2) > 0.003  # noqa: SLF001
    except Exception:  # noqa: BLE001
        log.debug("Medidor de som indisponível", exc_info=True)
        return None


@skill(
    name="musica_do_pc",
    title="controlar a música",
    description="Pausa, continua, avança ou volta a música que está tocando (Spotify; sem internet, a tecla de mídia do PC).",
    permission=Permission.ACTION,
    timeout=12,
    parse=_parse_musica,
    params={"type": "object", "properties": {"acao": {"type": "string", "enum": ["pausar", "continuar", "proxima", "anterior"]}},
            "required": ["acao"]},
    examples=["pausa a música", "próxima música"],
)
def musica_do_pc(ctx: SkillContext, acao: str) -> SkillResult:
    from modules import rede, spotify
    from skills.youtube_controle import via_media_key

    if spotify.connected() and not rede.sem_internet():
        try:
            {"pausar": spotify.pause, "continuar": spotify.play, "proxima": spotify.next_track,
             "anterior": spotify.previous_track}[acao]()
            return SkillResult(speech=_FALA_MUSICA[acao], data={"via": "spotify"})
        except Exception:  # noqa: BLE001 - Spotify sem aparelho ou fora: tenta a tecla de mídia
            log.info("Música: o Spotify não atendeu; uso a tecla de mídia.", exc_info=True)
    tocando = _saindo_som()
    # a tecla é a mesma para tocar e pausar: apertar com a música já parada a ligaria
    if acao == "pausar" and tocando is False:
        return SkillResult(speech="Não ouço nada tocando no PC, senhor.")
    if acao == "continuar" and tocando:
        return SkillResult(speech="Já está tocando, senhor.")
    if via_media_key(_TECLA[acao]):
        return SkillResult(speech=_FALA_MUSICA[acao], data={"via": "tecla"})
    return SkillResult(ok=False, speech="Não consegui mexer na música agora, senhor.")
