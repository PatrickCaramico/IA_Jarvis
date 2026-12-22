"""Companheiro de jogo e canal (V9.6.3): a sessão de jogo do começo ao resumo, sem sair do jogo.

- O serviço de fundo vê sozinho quando há um jogo na frente (modules/partida.py). "Tô jogando Elden Ring" serve para o
  videogame; "parei de jogar" encerra.
- "Marca isso" / "clipe: ..." e "anota ideia: ..." são do estúdio (skills/estudio.py): uma lista só, com desfazer.
- "Como foi a sessão?": tempo jogado, marcadores, ideias e o que pode virar corte vertical. "Quais marcadores de hoje?".
- "Sugere título para a sessão": só com o que aconteceu no jogo. O JARVIS não publica, não envia e não agenda nada.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import datetime
from typing import Any, Optional

from core.skills import Permission, SkillContext, SkillResult, service, skill
from modules import partida
from skills import estudio

log = logging.getLogger("jarvis.skills.companheiro")
OLHA_S = 10
CORTE_ANTES_S, CORTE_DEPOIS_S = 25, 5  # o senhor marca logo depois do lance
MAX_CORTES = 5
RESUMO_VALE_S = 36 * 3600


# ------------------------------------------------------------------ a sessão
def _n(n: int, um: str, varios: str) -> str:
    return f"1 {um}" if n == 1 else f"{n} {varios}"


def _tempo_falado(seg: float) -> str:
    from skills.tempo_de_tela import fmt

    return fmt(max(60, seg))


def montar(inicio: float, fim: float, jogo: str = "", segundos: float = 0) -> dict[str, Any]:
    """{jogo, inicio, fim, segundos, marcas, ideias} do que o senhor marcou e anotou nesse intervalo."""
    data = estudio._load()  # noqa: SLF001
    ate = fim + partida.VOLTA_S

    def dentro(x: dict) -> bool:
        return inicio <= float(x.get("quando") or 0) <= ate

    marcas = [m for m in estudio._marcas(data) if dentro(m)]  # noqa: SLF001
    return {"jogo": jogo or next((m["jogo"] for m in marcas if m.get("jogo")), ""), "inicio": inicio, "fim": fim,
            "segundos": segundos or fim - inicio, "marcas": marcas, "ideias": [i for i in data["ideias"] if dentro(i)]}


def ultima_sessao() -> Optional[dict[str, Any]]:
    """A partida de agora, a última que terminou ou a última gravação, a mais recente. Com o estúdio e o jogo juntos, é uma só."""
    agora, data = time.time(), estudio._load()  # noqa: SLF001
    p, fechadas = partida.atual(), partida.sessoes()
    jogo = None
    if p:
        jogo = {"jogo": p["jogo"], "inicio": p["inicio"], "fim": agora, "segundos": agora - p["inicio"] if p.get("manual") else p["segundos"]}
    elif fechadas:
        jogo = fechadas[-1]
    desde = float(data.get("desde") or 0)
    fim = agora if data["ativo"] else float(data.get("fim") or 0)
    if desde and fim > desde and (not jogo or fim > jogo["inicio"]):  # houve gravação depois (ou durante) a partida
        juntas = jogo and jogo["fim"] > desde
        jogo = {"jogo": jogo["jogo"] if juntas else "", "inicio": min(desde, jogo["inicio"]) if juntas else desde,
                "fim": max(fim, jogo["fim"]) if juntas else fim, "segundos": jogo["segundos"] if juntas else fim - desde}
    if not jogo or agora - jogo["fim"] > RESUMO_VALE_S:
        return None
    return montar(jogo["inicio"], jogo["fim"], jogo["jogo"], jogo["segundos"])


def cortes(marcas: list[dict]) -> list[dict[str, str]]:
    """Trechos que podem virar corte vertical: os com nota primeiro. Só com a gravação contada dá para dizer de onde a onde."""
    boas = sorted((m for m in marcas if m.get("gravando")), key=lambda m: (not m.get("nota"), m["seg"]))[:MAX_CORTES]
    return [{"de": estudio.tempo(max(0, m["seg"] - CORTE_ANTES_S)), "ate": estudio.tempo(m["seg"] + CORTE_DEPOIS_S),
             "nota": m.get("nota") or "trecho marcado"} for m in boas]


def _hora(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%H:%M")


def _linha(m: dict) -> dict[str, str]:
    base = "" if m.get("gravando") else " (não é o tempo do vídeo)"
    return {"label": estudio.tempo(m["seg"]), "value": f"{m.get('nota') or 'clipe'} · {_hora(m['quando'])}{base}"}


def cartao(s: dict[str, Any]) -> dict:
    rows = [{"label": "TEMPO", "value": _tempo_falado(s["segundos"])}]
    rows += [_linha(m) for m in s["marcas"][-12:]]
    rows += [{"label": "IDEIA", "value": i["titulo"]} for i in s["ideias"][-6:]]
    rows += [{"label": "PODE VIRAR CORTE", "value": f"{c['de']} a {c['ate']} · {c['nota']}"} for c in cortes(s["marcas"])]
    return {"type": "skill", "data": {"tag": "SESSÃO DE JOGO", "source": s["jogo"] or f"das {_hora(s['inicio'])} às {_hora(s['fim'])}", "rows": rows}}


def fala(s: dict[str, Any]) -> str:
    de = f" de {s['jogo']}" if s["jogo"] else " de sessão"
    m, i, c = len(s["marcas"]), len(s["ideias"]), len(cortes(s["marcas"]))
    partes = [f"Foram {_tempo_falado(s['segundos'])}{de}, senhor, com {_n(m, 'marcador', 'marcadores')} e {_n(i, 'ideia', 'ideias')}."
              if m or i else f"Foram {_tempo_falado(s['segundos'])}{de}, senhor, sem marcadores nem ideias."]
    if c:
        partes.append(f"{_n(c, 'trecho pode', 'trechos podem')} virar corte vertical; estão na tela, e a edição é com o senhor.")
    elif m:
        partes.append("Sem o \"comecei a gravar\", não sei em que ponto do vídeo estão, então deixei a hora de cada um na tela.")
    return " ".join(partes)


# ------------------------------------------------------------------ skills
_JOGANDO = re.compile(r"^(?:jarvis\s+)?(?:(?:eu\s+)?(?:estou|to)\s+jogando|comecei\s+a\s+jogar)(?:\s+(?:o\s+|a\s+)?(?P<jogo>.{2,50}))?$")
_NAO_E_JOGO = re.compile(r"\b(?:bola|futebol|volei|basquete|tenis|baralho|fora|lixo|conversa|dinheiro|xadrez\s+com|com\s+(?:a|o|meu|minha))\b")


def _parse_jogando(norm: str, original: str) -> Optional[dict]:
    m = _JOGANDO.match(norm)
    if not m or (m.group("jogo") and _NAO_E_JOGO.search(m.group("jogo"))):
        return None
    return {"jogo": estudio._com_acento(m.group("jogo"), original)} if m.group("jogo") else {}  # noqa: SLF001


@skill(
    name="companheiro_jogando",
    title="começar a sessão de jogo",
    description="Começa a contar uma sessão de jogo quando o PC não vê o jogo sozinho (videogame, por exemplo).",
    permission=Permission.ACTION,
    timeout=5,
    llm=False,
    parse=_parse_jogando,
    params={"type": "object", "properties": {"jogo": {"type": "string", "maxLength": 50}}},
    examples=["tô jogando Elden Ring"],
)
def companheiro_jogando(ctx: SkillContext, jogo: str = "") -> SkillResult:
    jogo = jogo[:1].upper() + jogo[1:]
    if not jogo and not partida.atual() and not partida.jogo_da_frente():
        return SkillResult(ok=False, speech="Qual jogo, senhor? Diga, por exemplo: tô jogando Elden Ring.")
    partida.comecar(jogo or (partida.atual() or {}).get("jogo") or partida.jogo_da_frente())
    nome = (partida.atual() or {}).get("jogo", "")
    return SkillResult(speech=f"Boa partida de {nome}, senhor. Seguro os avisos até o senhor dizer \"parei de jogar\"; só emergência fala.")


@skill(
    name="companheiro_parei",
    title="encerrar a sessão de jogo",
    description="Encerra a sessão de jogo e mostra o resumo.",
    permission=Permission.ACTION,
    timeout=6,
    llm=False,
    triggers=[r"^(?:jarvis\s+)?(?:parei\s+de\s+jogar|terminei\s+de\s+jogar|acabei\s+de\s+jogar|(?:encerra|encerre|fecha|termina)\s+a\s+(?:sessao|partida)(?:\s+de\s+jogo)?)$"],
    examples=["parei de jogar", "encerra a sessão"],
)
def companheiro_parei(ctx: SkillContext) -> SkillResult:
    fim = partida.encerrar()
    if not fim:
        return SkillResult(speech="Não há partida aberta, senhor. Para o resumo da última, pergunte: como foi a sessão?")
    s = montar(fim["inicio"], fim["fim"], fim["jogo"], fim["segundos"])
    return SkillResult(speech=fala(s), cards=[cartao(s)])


@skill(
    name="companheiro_resumo",
    title="resumir a sessão de jogo",
    description="Resumo da última sessão de jogo ou gravação: tempo jogado, marcadores, ideias e trechos que podem virar corte vertical.",
    permission=Permission.READ,
    timeout=6,
    triggers=[r"^(?:jarvis\s+)?(?:como\s+(?:foi|esta|ta)\s+a\s+(?:minha\s+)?(?:sessao|gameplay|jogatina)(?:\s+(?:de\s+jogo|de\s+hoje))?|"
              r"(?:me\s+da\s+(?:o\s+)?|faz\s+(?:o\s+|um\s+)?)?resumo\s+da\s+(?:sessao|partida|gameplay|jogatina))$"],
    examples=["como foi a sessão?", "resumo da sessão"],
)
def companheiro_resumo(ctx: SkillContext) -> SkillResult:
    s = ultima_sessao()
    if not s:
        return SkillResult(speech="Não tenho sessão recente, senhor. Eu conto sozinho quando há um jogo na tela; no videogame, diga "
                                  "\"tô jogando\" e o nome.")
    return SkillResult(speech=fala(s), cards=[cartao(s)])


@skill(
    name="companheiro_marcadores",
    title="mostrar os marcadores de hoje",
    description="Mostra todos os marcadores de clipe feitos hoje, em qualquer partida ou gravação.",
    permission=Permission.READ,
    timeout=5,
    triggers=[r"^(?:jarvis\s+)?(?:(?:quais\s+(?:sao\s+)?|mostra\s+|me\s+mostra\s+)(?:os\s+|meus\s+)?)?(?:marcadores|clipes|marcacoes)\s+(?:de|que\s+(?:eu\s+)?marquei)\s+hoje$"],
    examples=["quais marcadores de hoje?"],
)
def companheiro_marcadores(ctx: SkillContext) -> SkillResult:
    hoje = datetime.now().date()
    marcas = [m for m in estudio._marcas(estudio._load())  # noqa: SLF001
              if m.get("quando") and datetime.fromtimestamp(m["quando"]).date() == hoje]
    if not marcas:
        return SkillResult(speech="Nenhum marcador hoje, senhor.")
    jogos = {m.get("jogo") for m in marcas if m.get("jogo")}
    rows = [{**_linha(m), "value": _linha(m)["value"] + (f" · {m['jogo']}" if len(jogos) > 1 and m.get("jogo") else "")} for m in marcas[-30:]]
    com = [m["nota"] for m in marcas if m.get("nota")]
    extra = f" O último com nota: {com[-1]}." if com else ""
    return SkillResult(speech=f"{_n(len(marcas), 'marcador', 'marcadores')} hoje, senhor.{extra} Estão na tela.",
                       cards=[{"type": "skill", "data": {"tag": "MARCADORES DE HOJE", "source": f"{len(marcas)} no total", "rows": rows}}])


def contexto_titulos(s: dict[str, Any]) -> str:
    """O que a IA recebe: o jogo e as notas dos marcadores. O que foge do canal ou parece pessoal não sai do PC."""
    from modules import perfil_vivo

    notas = [m["nota"] for m in s["marcas"] if m.get("nota")]
    notas = [n for n in notas if not estudio.fora_do_canal(n) and not perfil_vivo.is_sensitive(n) and estudio.nota_segura(n)][:10]
    return (f"\nMomentos marcados pelo criador durante o jogo: {'; '.join(notas)}." if notas else "") + \
        "\nUse só o jogo e estes momentos; não invente acontecimentos."


@skill(
    name="companheiro_titulos",
    title="sugerir título para a sessão",
    description="Sugere títulos, descrição e tags para o vídeo da última sessão de jogo. Não publica nada.",
    permission=Permission.ACTION,  # chama a IA e troca a área de transferência, como os títulos do estúdio
    timeout=45,
    llm=False,
    triggers=[r"^(?:jarvis\s+)?(?:me\s+(?:da|de|sugere|sugira)\s+|sugere\s+|sugira\s+|gera\s+|cria\s+)?(?:um\s+|uns\s+|o\s+)?"
              r"(?:titulos?(?:\s+e\s+(?:a\s+)?descricao)?|descricao)\s+(?:para|pra|da|de)\s+(?:a\s+|essa\s+|esta\s+)?(?:sessao|gameplay|partida|jogatina)$"],
    examples=["sugere título e descrição para a sessão"],
)
def companheiro_titulos(ctx: SkillContext) -> SkillResult:
    s = ultima_sessao()
    if not s or not (s["jogo"] or s["marcas"]):
        return SkillResult(ok=False, speech="Não sei qual jogo foi, senhor. Diga: títulos para o vídeo de, e o nome do jogo.")
    return estudio.gerar_titulos(f"gameplay de {s['jogo']}" if s["jogo"] else "gameplay", contexto_titulos(s))


@skill(
    name="companheiro_publicar",
    title="publicar no canal",
    description="Explica que o JARVIS não publica nem agenda vídeos: quem publica é o usuário.",
    permission=Permission.READ,
    timeout=3,
    llm=False,
    triggers=[r"^(?:jarvis\s+)?(?:publica|publique|posta|poste|sobe|suba|agenda|agende)\s+(?:(?:o|os|esse|este|meu|a|as|essa|um)\s+)?"
              r"(?:videos?|clipes?|cortes?|shorts?|gameplay)(?:\s+(?:no|na|para|pra|do|da|de|em|hoje|amanha|as)\b.*)?$",
              r"^(?:jarvis\s+)?agenda(?:r)?\s+a\s+publicacao\b"],
    examples=["publica o vídeo no canal"],
)
def companheiro_publicar(ctx: SkillContext) -> SkillResult:
    return SkillResult(speech="Eu não publico nem agendo nada no canal, senhor: isso fica com o senhor. Posso deixar título, descrição e o "
                              "checklist prontos.", cards=[])


# ------------------------------------------------------------------ fundo
async def rodada() -> None:
    from core import watchers

    fim = await asyncio.to_thread(partida.olhar)
    if not fim or fim["segundos"] < partida.MIN_SESSAO_S:
        return
    s = await asyncio.to_thread(montar, fim["inicio"], fim["fim"], fim["jogo"], fim["segundos"])
    if s["marcas"] or s["ideias"]:  # sem nada anotado, não aparece: "como foi a sessão?" continua valendo
        await watchers.deliver_alert("sessao_jogo", fala(s) + " Para rever, pergunte: como foi a sessão?", celular=None)


@service("companheiro_de_jogo")
async def companheiro_loop() -> None:
    await asyncio.to_thread(partida.retomar)
    while True:
        await asyncio.sleep(OLHA_S)
        try:
            await rodada()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Companheiro de jogo: a rodada falhou")
