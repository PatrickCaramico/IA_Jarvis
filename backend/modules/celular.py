"""O que vira notificação no celular (V9.6.3, mobile).

Antes o app mostrava como notificação tudo que caía na fila: água, gol, manchete e atualização tocavam igual a um alerta de
segurança. Agora cada aviso sai daqui com um nível: "importante" notifica; "resumo" espera o app abrir. Quem decide se o aviso
existe continua sendo a central de atenção (modules/atencao.py); aqui só se decide se ele merece interromper o celular.

Um aviso por episódio: o mesmo assunto, com outro número ("processador em 95%", depois "97%"), não notifica de novo em
EPISODIO_S. O que já avisou fica em data/celular_episodios.json, então vale também depois de reiniciar.

O texto só sai inteiro nas categorias de TEXTO_ABERTO. As outras (remédio, saúde, microfone, segurança, família, check-in e qualquer
uma nova que ninguém classificou, ou aviso sem categoria fora de TIPO_ABERTO) chegam com uma frase genérica: a notificação aparece em
relógio, carro e histórico do Android. Lembrete e recado comuns vão por extenso, a não ser que falem de saúde, senha ou documento
(texto_sensivel): a mesma regra vale para a agenda que toca no próprio celular e para a nuvem (textoDaAgenda, core.mjs).
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
import time
from datetime import datetime, timedelta
from typing import Any, Iterable, Optional

from config import settings
from core import safe_io
from modules import atencao

log = logging.getLogger("jarvis.celular")

EPISODIO_S = 6 * 3600
AGENDA_DIAS, AGENDA_MAX = 7, 30
# o celular que estava desligado ainda toca um lembrete até 12 h depois (Regras.ATRASADO_MS): a prova de que ele foi apagado vale isso
TOCA_ATRASADO_H = 12

# sem categoria (quem avisa o celular por conta própria), vale o tipo
TIPO_IMPORTANTE = {"security", "reminder", "announce", "handoff", "trigger"}
# urgência alta na central, mas não a ponto de tocar no bolso: missão e toque do foco são da tela do PC
SO_RESUMO = {"missao", "foco"}
# urgência normal ou baixa no PC, mas quem está fora precisa saber. "saude" só chega ao celular quando é grave
TAMBEM_IMPORTANTE = {"entrega", "saude"}
# o que se mede e volta com outro número: aqui os números não fazem um aviso novo. Nas demais, o número é o assunto (a conta de
# R$ 50 e a de R$ 80, a encomenda 1 e a 2): antes a segunda era engolida
MEDIDAS = {"cpu_high", "pc", "guardiao", "saude", "falha", "gasto_ia", "agua", "water_behind"}
# recado e gol se repetem de propósito, mas não no mesmo minuto (o mesmo pedido chegando duas vezes)
RECADO_S = {"announce": 120, "handoff": 60, "fan": 600}

TEXTO_ABERTO = {
    "lembrete", "timer", "cpu_high", "foco", "compromisso", "mundo", "conta", "financas", "missao", "guardiao", "aniversario", "assinatura",
    "despensa", "entrega", "habito", "agua", "water_behind", "pausa", "rain_tomorrow", "match_soon", "torcedor", "modo_fa", "sugestao",
    "retrospectiva", "pc", "email_resumo", "email", "ingles", "sessao_jogo", "gasto_ia", "falha", "pendrive",
}
# aviso sem categoria: só estes tipos vão por extenso (o que o dono mandou para o celular, jogo, manchete, atualização e segurança)
TIPO_ABERTO = {"handoff", "announce", "fan", "news", "system", "security"}
# destes, os que não passam pela busca de saúde, senha e documento, de propósito: o senhor mandou aquele texto para o próprio
# celular, ou é notícia pública ("vacina" na manchete não é dado seu). Antes "system" e "security" também escapavam
TIPO_SEM_FILTRO = {"handoff", "fan", "news"}
TEXTO_FECHADO = {
    "saude": "O JARVIS precisa de atenção. Os detalhes estão no PC.",
    "remedio": "Um lembrete pessoal chegou. Os detalhes estão no PC.",
    "checkin": "Um lembrete pessoal chegou. Os detalhes estão no PC.",
    "sono": "Um lembrete pessoal chegou. Os detalhes estão no PC.",
    "microfone": "Um aviso sobre o PC chegou. Os detalhes estão no PC.",
    "vigia": "Alerta de segurança no PC. Os detalhes estão no relatório de segurança.",
    "familia": "Um aviso da casa chegou. Os detalhes estão no PC.",
    "notificacao": "Chegou uma notificação no PC.",
}
_FECHADO_PADRAO = "Um aviso chegou. Os detalhes estão no PC."

# a mesma lista da nuvem (SENSIVEL, core.mjs), sobre o texto sem acento; casos em tests/dados/lembretes_sensiveis.json
_SENSIVEL = re.compile(
    r"\b(?:remedi\w*|medicament\w*|comprimid\w*|capsulas?|gotas|insulina|injec\w+|vacina\w*|pomada|antibiotic\w*|pressao|glicose|consultas?"
    r"|exames?|medic[oa]s?|doutora?|dra?|dentista|psicolog\w*|psiquiatr\w*|terapia|terapeuta|fisioterapia|ginecolog\w*|urolog\w*|cardiolog\w*"
    r"|dermatolog\w*|oftalmolog\w*|nutricionista|hospital|clinica|laboratorio|cirurgia|tratamento|quimio\w*|receita medica|senhas?|cpf|rg)\b"
    r"|\b\d+\s*(?:mg|mcg|ui)\b"
    # o nome sozinho ("Losartana às 8h"): os mais comuns e as terminações que só remédio tem. Marca ou nome fora daqui ainda sai por
    # extenso; o jeito de garantir é dizer "remédio" ou "tomar" no lembrete (está em docs/COMANDOS.md)
    r"|\b(?:dipirona|paracetamol|ibuprofeno|aspirina|novalgina|dorflex|tylenol|neosaldina|buscopan|torsilax|nimesulida"
    r"|diclofenaco|cetoprofeno|toragesic|rivotril|ritalina|venvanse|bupropiona|quetiapina|risperidona|zolpidem|melatonina"
    r"|lexapro|citalopram|escitalopram|sertralina|venlafaxina|lamotrigina|carbamazepina|topiramato|pregabalina|gabapentina"
    r"|puran|levotiroxina|glifage|metformina|ozempic|wegovy|mounjaro|semaglutida|prednisona|prednisolona|dexametasona"
    r"|loratadina|desloratadina|azitromicina|hidroclorotiazida|espironolactona|furosemida|xarelto|varfarina|clopidogrel"
    r"|tadalafila|sildenafila|viagra|anticoncepcional|pilulas?|finasterida|minoxidil|roacutan|isotretinoina)\b"
    r"|\b\w{2,}(?:sartana|statina|prazol|cilina|zepam|zolam|oxetina|dipino|olol|floxacino|gliptina|gliflozina)\b"
    r"|\btomar\s+(?!(?:um |uma |o |a )?(?:cafe|agua|banho|sol|cha|suco|cerveja|vinho|sorvete|conta|cuidado)\b)")  # "tomar losartana": o nome do remédio não dá outra pista
_LEMBRETE_PESSOAL = "Hora de um lembrete pessoal, senhor. O texto está na sua lista de lembretes."

_PATH = settings.DATA_DIR / "celular_episodios.json"
_REMOVIDOS = settings.DATA_DIR / "agenda_removidos.json"
TRAVA = threading.RLock()

# o que o botão do aviso pede ao abrir (frases que as habilidades já reconhecem)
PEDIR = {
    "entrega": ("Ver encomendas", "minhas encomendas"),
    "conta": ("Ver contas", "quais contas vencem essa semana?"),
    "financas": ("Ver contas", "quais contas vencem essa semana?"),
    "vigia": ("Ver segurança", "relatório de segurança"),
    "cpu_high": ("O que está pesando", "o que está pesando no PC?"),
    "pc": ("O que está pesando", "o que está pesando no PC?"),
    "saude": ("Como o JARVIS está", "Jarvis, como você está?"),
    "falha": ("Como o JARVIS está", "Jarvis, como você está?"),
    "lembrete": ("Ver lembretes", "quais são meus lembretes?"),
}
_PEDIR_TIPO = {"security": "vigia", "reminder": "lembrete"}


def nivel(tipo: str, categoria: str = "") -> str:
    """"importante" (notifica) ou "resumo" (espera o app abrir)."""
    if categoria in atencao.CATEGORIAS:
        if categoria in SO_RESUMO:
            return "resumo"
        alta = atencao.info(categoria).urgencia in {"critica", "alta"}
        return "importante" if alta or categoria in TAMBEM_IMPORTANTE else "resumo"
    return "importante" if tipo in TIPO_IMPORTANTE else "resumo"


def texto_para_fora(tipo: str, categoria: str, titulo: str, corpo: str) -> tuple[str, str]:
    """(título, corpo) como podem aparecer numa notificação."""
    if categoria in TEXTO_ABERTO or (not categoria and tipo in TIPO_ABERTO):
        if (categoria or tipo not in TIPO_SEM_FILTRO) and texto_sensivel(f"{titulo} {corpo}"):
            if not categoria and tipo == "security":
                return "JARVIS", TEXTO_FECHADO["vigia"]
            return ("Lembrete do JARVIS", _LEMBRETE_PESSOAL) if categoria == "lembrete" else ("JARVIS", _FECHADO_PADRAO)
        return titulo, corpo
    if categoria == "vigia" and tipo != "security":  # "me avisa quando o download terminar"
        return "JARVIS", "O que o senhor me pediu para vigiar tem novidade. Os detalhes estão no PC."
    return "JARVIS", TEXTO_FECHADO.get(categoria, _FECHADO_PADRAO)


def texto_sensivel(texto: str) -> bool:
    from modules.reminders import when_norm

    return bool(_SENSIVEL.search(when_norm(texto)))


def texto_da_agenda(tipo: str, texto: str) -> str:
    """O que o celular mostra na hora marcada. Decisão: por extenso (é para isso que o lembrete serve), menos o que é sensível."""
    if texto_sensivel(texto):
        return "Está na hora, senhor." if tipo == "alarme" else _LEMBRETE_PESSOAL
    return texto or "Hora de levantar, senhor."


def _resumo(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:20]


def ref(quando: str, texto: str) -> str:
    """Identidade de um disparo ("2026-12-24 10:00" + texto ou "alarme 07:00"), igual no PC, na nuvem (refDe, core.mjs) e no
    celular. É um resumo: vai em etiqueta e endereço do Android, onde o texto do lembrete não pode aparecer."""
    from modules.reminders import when_norm

    return _resumo(f"{quando}|{re.sub(r'[^a-z0-9]+', ' ', when_norm(texto)).strip()}")


def episodio(tipo: str, categoria: str, titulo: str, corpo: str, assunto: str = "") -> str:
    """A identidade do assunto do aviso (um resumo: vira etiqueta de notificação). `assunto`: quem avisa já diz qual é, e o texto não
    conta (antes a foto usava o título, e "Rosto não reconhecido" e "Tentativa de entrar" eram dois avisos na mesma hora)."""
    from modules.quick_replies import _norm

    if assunto:
        return _resumo(f"assunto|{assunto}")
    texto = _norm(f"{titulo} {corpo}")
    if tipo == "security" or categoria in MEDIDAS:
        texto = re.sub(r"\d+(?:[.,]\d+)?", "#", texto)
    return _resumo(f"{categoria or tipo}|{texto}")


def _prazo(tipo: str, categoria: str) -> float:
    if tipo == "security" or categoria == "vigia":
        # decisão do dono: com ele ausente, 1 por hora (o "de quanto em quanto tempo" das Configurações). A folga é o tempo de gravar
        return max(0.0, atencao.limite_falado_s() - 5)
    if categoria in atencao.SEM_REPETIDO or (tipo == "reminder" and not categoria):
        return 0  # dois lembretes iguais são dois avisos; o mesmo disparo é barrado pela identidade (ref)
    if not categoria and tipo in RECADO_S:  # com categoria ("announce" + "conta"), vale o episódio: antes o tipo liberava tudo
        return RECADO_S[tipo]
    return EPISODIO_S


def repetido(tipo: str, categoria: str, chave: str, ident: str = "", agora: Optional[float] = None, anotar: bool = False) -> bool:
    """Este episódio (ou este mesmo disparo, por `ident`) já avisou? Quem avisa anota (`anotar`) só depois de o aviso entrar na
    fila: antes a marca vinha primeiro, e um aviso que falhava no meio calava os próximos."""
    agora = time.time() if agora is None else agora
    prazo = _prazo(tipo, categoria)
    if ident:
        chave, prazo = f"ref:{ident}", 7 * 86400
    if not prazo:
        return False
    with TRAVA:
        try:
            vistos = safe_io.read_json(_PATH) if _PATH.exists() else {}
        except (OSError, ValueError):
            vistos = {}
        vistos = {k: v for k, v in vistos.items() if isinstance(v, (int, float)) and 0 <= agora - v < 7 * 86400} if isinstance(vistos, dict) else {}
        if 0 <= agora - vistos.get(chave, 0) < prazo:
            return True
        if not anotar:
            return False
        vistos[chave] = agora
        try:
            safe_io.write_json(_PATH, dict(sorted(vistos.items(), key=lambda i: i[1])[-400:]))
        except OSError:
            log.exception("Não consegui anotar o aviso do celular")
    return False


def pedir(tipo: str, categoria: str) -> Optional[dict]:
    p = PEDIR.get(categoria) or PEDIR.get(_PEDIR_TIPO.get(tipo, ""))
    return {"rotulo": p[0], "frase": p[1]} if p else None


def agenda(agora: Optional[datetime] = None) -> Optional[list[dict[str, Any]]]:
    """Lembretes e alarmes com hora marcada, para o próprio celular agendar: tocam na hora mesmo sem internet e sem consulta em
    fundo. None = não mexa no que já está agendado (outra pessoa está com o perfil dela ativo: os lembretes de agora não são do dono)."""
    completa = _agenda(agora or datetime.now())
    return completa and completa[0]


def _agenda(agora: datetime) -> Optional[tuple[list[dict[str, Any]], int]]:
    """(itens, até que hora a lista está completa). Com o corte de 30 itens, faltar na lista depois disso não prova que foi apagado."""
    from modules import alarms, profiles, reminders

    if not profiles.is_owner_active():
        return None
    itens = []
    for a in alarms.list_alarms():  # antes só ia lembrete, e a lista do PC apagava do celular os alarmes que vieram da nuvem
        quando = datetime.strptime(a["proximo"], "%Y-%m-%d %H:%M")
        if agora < quando <= agora + timedelta(days=AGENDA_DIAS):
            itens.append({"ref": ref(a["proximo"], f"alarme {a['hora']}"), "tipo": "alarme", "titulo": f"Alarme · {a['hora']}",
                          "corpo": texto_da_agenda("alarme", a.get("rotulo") or ""), "quando": int(quando.timestamp() * 1000)})
    for r in [] if calados() else reminders.get_reminders():
        try:
            quando = datetime.strptime(r["data_hora"], "%Y-%m-%d %H:%M")
        except (KeyError, TypeError, ValueError):
            continue
        if agora < quando <= agora + timedelta(days=AGENDA_DIAS):
            itens.append({"ref": reminders.ref(r), "tipo": "lembrete", "titulo": "Lembrete do JARVIS", "corpo": texto_da_agenda("lembrete", str(r.get("texto") or "Lembrete")), "quando": int(quando.timestamp() * 1000)})
    itens.sort(key=lambda i: i["quando"])
    ate = itens[AGENDA_MAX - 1]["quando"] - 1 if len(itens) > AGENDA_MAX else int((agora + timedelta(days=AGENDA_DIAS)).timestamp() * 1000)
    return itens[:AGENDA_MAX], ate


def calados() -> list[str]:
    """Tipos que o senhor mandou não tocar. A regra é de lembrete: alarme continua tocando."""
    return ["lembrete"] if atencao.regra_do_dono("lembrete") in {"resumo", "descartar"} else []


def para_o_app(agora: Optional[datetime] = None) -> dict[str, Any]:
    """O que o app usa para juntar esta agenda com a da nuvem: `removidos` é a prova de que um item foi apagado ou mudou de hora.
    Sem prova, o celular não cancela o que veio da outra fonte."""
    completa = _agenda(agora or datetime.now())
    if completa is None:
        return {}
    itens, ate = completa
    aqui = {i["ref"] for i in itens}
    return {"agenda": itens, "ate": ate, "tipos": ["lembrete", "alarme"], "calar": calados(), "removidos": [r for r in removidos() if r not in aqui]}


def _corte() -> str:
    return (datetime.now() - timedelta(hours=TOCA_ATRASADO_H)).strftime("%Y-%m-%d %H:%M")


def removidos() -> dict[str, str]:
    """{ref: "AAAA-MM-DD HH:MM"} do que saiu da agenda e o celular ainda poderia tocar."""
    try:
        d = safe_io.read_json(_REMOVIDOS) if _REMOVIDOS.exists() else {}
    except (OSError, ValueError):
        return {}
    corte = _corte()
    return {k: str(q) for k, q in d.items() if str(q) >= corte} if isinstance(d, dict) else {}


def anotar_removidos(antes: dict[str, str], depois: dict[str, str], tocou: Iterable[str] = ()) -> None:
    """antes/depois: {ref: "AAAA-MM-DD HH:MM"}. Chame depois de salvar a lista. `tocou`: saiu porque disparou, não porque foi apagado
    (sem essa diferença, só valia o que ainda ia tocar, e o que se apagava no minuto do disparo tocava mesmo assim)."""
    corte = _corte()
    sairam = {k: q for k, q in antes.items() if k not in depois and k not in tocou and str(q) >= corte}
    if not sairam:
        return
    with TRAVA:
        try:
            safe_io.write_json(_REMOVIDOS, dict(list({**removidos(), **sairam}.items())[-300:]))
        except (OSError, ValueError):
            log.exception("Não consegui anotar o que saiu da agenda do celular")
