"""V6.5.3: frases variadas para a entrada (desbloqueio, briefing, "em que posso ajudar?").

Toda sessão começava com as mesmas palavras ("Olá, boa tarde, Patrick. Tudo bem?", "Revisei o que já
está consolidado..."). Agora cada momento tem várias versões no tom do JARVIS (educado, curto, com
"senhor") e o sorteio evita repetir as últimas usadas — inclusive depois de reiniciar o PC.

V9.6.5: o mesmo banco vale para as conversas (confirmação, espera, erro, despedida, oferta). `variar` troca só o começo
fixo de uma resposta pronta ("Feito, senhor."), no ponto por onde ela sai: a voz e o texto são sempre a mesma frase.
Humor é raro (HUMOR_S) e some com visita, jogo, foco, silêncio e de madrugada.

Uso: phrases.pick("unlock_hello", tg="boa tarde", TG="Boa tarde", who=", Patrick")
"""
from __future__ import annotations

import json
import logging
import random
import re
import time
from datetime import datetime

from config import settings

log = logging.getLogger("jarvis.phrases")

_PATH = settings.DATA_DIR / "frases_recentes.json"
AVOID_LAST = 2  # não repete nenhuma das 2 últimas de cada momento

# {tg} "boa tarde" · {TG} "Boa tarde" · {who} ", Patrick" (ou "") · {day} "quinta-feira, 12 de novembro"
# {period} "manhã" | "tarde" | "noite"
POOLS: dict[str, list[str]] = {
    # desbloqueio sem briefing pendente (rosto, digital)
    "unlock_hello": [
        "Olá, {tg}{who}. Tudo bem?",
        "{TG}{who}. Bom ter o senhor de volta.",
        "{TG}{who}. A central é toda sua.",
        "Olá{who}. {TG}! Tudo pronto por aqui.",
        "{TG}{who}. Sistemas no ar, aguardando suas ordens.",
        "{TG}{who}. Senti sua falta. Bom, na medida em que um programa sente.",
        "Bem-vindo{who}. {TG}, e tudo em ordem.",
        "{TG}{who}. O que vamos resolver agora?",
    ],
    # desbloqueio com o briefing logo em seguida (só confirma; quem cumprimenta é o briefing)
    "unlock_confirm": [
        "Identidade confirmada{who}.",
        "Reconhecido{who}.",
        "É o senhor mesmo{who}. Pode entrar.",
        "Acesso liberado{who}.",
        "Confirmado{who}. Preparando o seu resumo.",
    ],
    # entrada sem briefing e sem saudação extra (botão ENTRAR, /api/enter)
    "ready": [
        "Em que posso ajudar?",
        "Pronto, senhor. O que vai ser?",
        "Às ordens, senhor.",
        "Estou ouvindo, senhor.",
        "Tudo pronto. Por onde começamos?",
    ],
    # o briefing de hoje já foi: repetir ou pular?
    "ask_repeat": [
        "Quer que eu repita o briefing de hoje ou prefere pular?",
        "O resumo de hoje já foi. Repito ou seguimos?",
        "Já passamos o briefing de hoje. Quer ouvir de novo ou pular?",
        "Posso repetir o resumo do dia, se quiser. Repito ou pulo?",
    ],
    # abertura do briefing
    "briefing_morning": [
        "Bom dia{who}. Hoje é {day}.",
        "Bom dia{who}! {Day}, e aqui está o seu dia.",
        "Bom dia{who}. Vamos ao dia de hoje, {day}.",
        "Bom dia{who}. Café na mão? Hoje é {day}.",
        "Bom dia{who}. Já organizei o seu {day}.",
    ],
    "briefing_afternoon": [
        "Boa tarde{who}. Aqui está o resumo da tarde de {day}.",
        "Boa tarde{who}. Vamos ver como está a sua tarde.",
        "Boa tarde{who}. Metade do dia já foi; veja o que falta.",
        "Boa tarde{who}. Um panorama rápido da sua tarde.",
    ],
    "briefing_evening": [
        "Boa noite{who}. Aqui está o fechamento de {day}.",
        "Boa noite{who}. Vamos fechar o dia.",
        "Boa noite{who}. Hora do balanço de {day}.",
        "Boa noite{who}. Um resumo rápido antes de encerrar o dia.",
    ],
    # nada de anormal antes do briefing da manhã
    "no_deviations": [
        "Revisei o que já está consolidado e nada exige interromper a sua {period}.",
        "Nada fora do comum por enquanto.",
        "Tudo dentro do esperado até agora.",
        "Nenhum alerta pendente. Vamos ao resumo.",
        "Céu limpo nos sistemas. Vamos lá.",
    ],
    # ---- V9.6.5: a pergunta da manhã (modules/diario_saude.py). Convite, nunca cobrança
    "manha_sono": ["Como foi a noite de sono, senhor?", "Dormiu bem, senhor?", "E a noite, senhor, deu para descansar?", "Como o senhor dormiu?",
                   "Descansou bem esta noite, senhor?"],
    "manha_ontem": ["E ontem, como foi?", "E o dia de ontem, como foi?", "E como foi ontem? Uma frase basta.", "E ontem, foi um bom dia?"],
    "manha_ontem_data": ["E ontem, {data}, como foi?", "Ontem foi dia de {data}. Como foi?"],
    # ---- V9.6.5: o bom dia de festa
    "toque_natal": ["Que o dia seja leve e a mesa, farta.", "Hoje a casa trabalha em ritmo de rabanada.",
                    "Dia de gente querida por perto.", "O único compromisso obrigatório de hoje é repetir a sobremesa."],
    "toque_ano_novo": ["Ano novo, café novo.", "Trezentos e tantos dias em branco, à sua disposição.", "Comecemos com calma: o ano é longo."],
    "fecho_festa": ["O resto pode esperar. Se quiser o resumo de sempre, diga bom dia outra vez.",
                    "Por hoje é só isso. O resumo completo vem se o senhor disser bom dia de novo."],
    # ---- V9.6.5: conversas. A primeira de cada lista é a frase de antes. "~" na frente = humor (raro)
    "feito": ["Feito, senhor.", "Pronto, senhor.", "Está feito.", "Prontinho.", "Resolvido.", "Tudo certo, senhor.", "~Feito. Nem suei."],
    "anotado": ["Anotado, senhor.", "Está anotado.", "Guardei aqui.", "Registrado, senhor.", "Anotei.",
                "~Anotado. Minha memória é melhor que a de um elefante, e ocupa menos espaço."],
    "certo": ["Certo, senhor.", "Entendido.", "Combinado, senhor.", "Perfeitamente.", "Tudo bem, senhor."],
    "espera": ["Um momento, senhor.", "Só um instante.", "Já estou vendo isso.", "Deixe comigo, um instante."],
    "erro": ["Não consegui concluir {title} agora, senhor. Tente de novo daqui a pouco.",
             # o título pode ser ação ("abrir o mapa") ou coisa ("retrospectiva do ano"): depois dos dois-pontos, os dois cabem
             "Não deu certo desta vez, senhor: {title}. Vale tentar de novo.",
             "Algo falhou por aqui, senhor: {title}. Pode pedir de novo."],
    "demorou": ["{Title} demorou demais e eu interrompi, senhor.", "Interrompi, senhor: {title}. Estava demorando demais.",
                "{Title} não respondeu a tempo, senhor. Parei por aqui."],
    "resto_tela": ["O resto está na tela, senhor.", "O restante ficou na tela.", "Deixei o resto por escrito, senhor."],
    "obrigado": ["Disponha{who}.", "Sempre às ordens{who}.", "Por nada, senhor.", "Foi um prazer.", "Às ordens.",
                 "~Disponha. Eu não tinha outros planos."],
    "despedida": ["Até logo{who}. Estarei por aqui quando precisar.", "Até mais{who}.", "Até breve, senhor.", "Até logo. É só chamar.",
                  "~Até logo, senhor. Prometo não mexer em nada."],
    "despedida_noite": ["Boa noite{who}. Até amanhã.", "Bom descanso{who}.", "Até amanhã, senhor."],
    "tudo_bem": ["Tudo em ordem por aqui, obrigado por perguntar.", "Tudo bem por aqui, obrigado.", "Tudo tranquilo, senhor.",
                 "~Tudo bem. Nenhum circuito reclamou hoje."],
    "oferta": ["Em que posso ajudar?", "O que vai ser?", "Como posso ajudar?", "O que o senhor precisa?", "Por onde começamos?"],
}

# começo fixo de uma resposta pronta -> a intenção dela
_FIXAS = {"Feito, senhor.": "feito", "Feito.": "feito", "Pronto, senhor.": "feito", "Pronto.": "feito", "Anotado, senhor.": "anotado",
          "Anotado.": "anotado", "Certo, senhor.": "certo", "Certo.": "certo", "Combinado, senhor.": "certo"}
_COMECO = re.compile("^(" + "|".join(re.escape(f) for f in sorted(_FIXAS, key=len, reverse=True)) + r")(?=\s|$)")
VARIAR = True  # os testes de outros assuntos conferem a frase de sempre: tests/conftest.py desliga
HUMOR_S = 45 * 60
_humor_em = 0.0
_ultima = ""  # a mesma frase também não sai seguida quando está em duas listas

_recent: dict[str, list[int]] | None = None


def _load() -> dict[str, list[int]]:
    global _recent
    if _recent is None:
        try:
            data = json.loads(_PATH.read_text(encoding="utf-8"))
            _recent = {k: [int(i) for i in v][-AVOID_LAST:] for k, v in data.items() if isinstance(v, list)}
        except (OSError, ValueError, TypeError):
            _recent = {}
    return _recent


def _save() -> None:
    try:
        _PATH.parent.mkdir(parents=True, exist_ok=True)
        _PATH.write_text(json.dumps(_recent or {}), encoding="utf-8")
    except OSError as exc:
        log.debug("Não consegui guardar as frases recentes: %s", exc)


def _humor_pode(agora: datetime | None = None) -> bool:
    if _humor_em and time.monotonic() - _humor_em < HUMOR_S or 0 <= (agora or datetime.now()).hour < 6:
        return False
    try:
        from modules import atencao, diario_saude

        return not diario_saude.com_visita() and atencao.contexto() == "livre"
    except Exception:  # noqa: BLE001 - na dúvida, sem graça
        log.exception("Não consegui ver o contexto para o humor")
        return False


def choose_index(n: int, recent: list[int], rng: random.Random | None = None) -> int:
    """Sorteia um índice de 0 a n-1 fora dos recentes (se sobrar algum)."""
    rng = rng or random
    options = [i for i in range(n) if i not in recent[-AVOID_LAST:]] or list(range(n))
    return rng.choice(options)


class _Safe(dict):
    def __missing__(self, key):  # campo que não veio vira vazio (nunca quebra a fala)
        return ""


def pick(key: str, **fields) -> str:
    global _humor_em, _ultima
    pool = POOLS[key]
    recent = _load().setdefault(key, [])
    fora = {i for i, f in enumerate(pool) if f == _ultima}
    if any(f.startswith("~") for f in pool) and not _humor_pode():
        fora |= {i for i, f in enumerate(pool) if f.startswith("~")}
    livres = [i for i in range(len(pool)) if i not in fora] or list(range(len(pool)))
    i = livres[choose_index(len(livres), [livres.index(r) for r in recent if r in livres])]
    if pool[i].startswith("~"):
        _humor_em = time.monotonic()
    _ultima = pool[i]
    recent.append(i)
    del recent[:-AVOID_LAST]
    _save()
    day = fields.get("day", "")
    fields.setdefault("Day", day[:1].upper() + day[1:] if day else "")
    return _preencher(pool[i], fields)


def _preencher(frase: str, fields: dict) -> str:
    title = str(fields.get("title") or "")
    fields.setdefault("Title", title[:1].upper() + title[1:])
    return " ".join(frase.removeprefix("~").format_map(_Safe(fields)).split())


def frase(key: str, **fields) -> str:
    """Uma variação da conversa (a frase de sempre quando a variação está desligada)."""
    return pick(key, **fields) if VARIAR else _preencher(POOLS[key][0], fields)


def variar(texto: str) -> str:
    """Troca o começo fixo por outro da mesma intenção. Pergunta não muda: o "sim" depende do texto exato dela."""
    m = _COMECO.match(texto or "") if VARIAR else None
    if not m or "?" in texto:
        return texto
    resto = texto[m.end():]
    nova = pick(_FIXAS[m.group(1)])
    return nova + resto
