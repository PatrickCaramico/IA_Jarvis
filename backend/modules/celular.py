"""O que vira notificação no celular (V9.6.3, mobile).

Antes o app mostrava como notificação tudo que caía na fila: água, gol, manchete e atualização tocavam igual a um alerta de
segurança. Agora cada aviso sai daqui com um nível: "importante" notifica; "resumo" espera o app abrir. Quem decide se o aviso
existe continua sendo a central de atenção (modules/atencao.py); aqui só se decide se ele merece interromper o celular.

Um aviso por episódio: o mesmo assunto, com outro número ("processador em 95%", depois "97%"), não notifica de novo em
EPISODIO_S. O que já avisou fica em data/celular_episodios.json, então vale também depois de reiniciar.

O texto só sai inteiro nas categorias de TEXTO_ABERTO. As outras (remédio, microfone, segurança, família, check-in e qualquer uma
nova que ninguém classificou) chegam com uma frase genérica: a notificação aparece em relógio, carro e histórico do Android.
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
import time
from datetime import datetime, timedelta
from typing import Any, Optional

from config import settings
from core import safe_io
from modules import atencao

log = logging.getLogger("jarvis.celular")

EPISODIO_S = 6 * 3600
EPISODIO_SEGURANCA_S = 55 * 60  # decisão do dono: com ele ausente, segurança avisa no máximo 1x por hora
AGENDA_DIAS, AGENDA_MAX = 7, 30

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
    "retrospectiva", "pc", "saude", "email_resumo", "email", "ingles", "sessao_jogo", "gasto_ia", "falha", "pendrive",
}
TEXTO_FECHADO = {
    "remedio": "Um lembrete pessoal chegou. Os detalhes estão no PC.",
    "checkin": "Um lembrete pessoal chegou. Os detalhes estão no PC.",
    "sono": "Um lembrete pessoal chegou. Os detalhes estão no PC.",
    "microfone": "Um aviso sobre o PC chegou. Os detalhes estão no PC.",
    "vigia": "Alerta de segurança no PC. Os detalhes estão no relatório de segurança.",
    "familia": "Um aviso da casa chegou. Os detalhes estão no PC.",
    "notificacao": "Chegou uma notificação no PC.",
}
_FECHADO_PADRAO = "Um aviso chegou. Os detalhes estão no PC."

_PATH = settings.DATA_DIR / "celular_episodios.json"
_REMOVIDOS = settings.DATA_DIR / "agenda_removidos.json"
_trava = threading.RLock()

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
    """(título, corpo) como podem aparecer numa notificação. Sem categoria, quem avisou escreveu o texto já para o celular."""
    if not categoria or categoria in TEXTO_ABERTO:
        return titulo, corpo
    if categoria == "vigia" and tipo != "security":  # "me avisa quando o download terminar"
        return "JARVIS", "O que o senhor me pediu para vigiar tem novidade. Os detalhes estão no PC."
    return "JARVIS", TEXTO_FECHADO.get(categoria, _FECHADO_PADRAO)


def _resumo(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:20]


def ref(quando: str, texto: str) -> str:
    """Identidade de um disparo ("2026-12-24 10:00" + texto ou "alarme 07:00"), igual no PC, na nuvem (refDe, core.mjs) e no
    celular. É um resumo: vai em etiqueta e endereço do Android, onde o texto do lembrete não pode aparecer."""
    from modules.reminders import when_norm

    return _resumo(f"{quando}|{re.sub(r'[^a-z0-9]+', ' ', when_norm(texto)).strip()}")


def episodio(tipo: str, categoria: str, titulo: str, corpo: str, foto: bool = False) -> str:
    """A identidade do assunto do aviso (um resumo: vira etiqueta de notificação)."""
    from modules.quick_replies import _norm

    if foto:
        return _resumo(f"foto|{re.sub(r'[^a-z]+', ' ', _norm(titulo)).strip()}")
    texto = _norm(f"{titulo} {corpo}")
    if tipo == "security" or categoria in MEDIDAS:
        texto = re.sub(r"\d+(?:[.,]\d+)?", "#", texto)
    return _resumo(f"{categoria or tipo}|{texto}")


def _prazo(tipo: str, categoria: str) -> float:
    if tipo == "security" or categoria == "vigia":
        return EPISODIO_SEGURANCA_S
    if categoria in atencao.SEM_REPETIDO or (tipo == "reminder" and not categoria):
        return 0  # dois lembretes iguais são dois avisos; o mesmo disparo é barrado pela identidade (ref)
    if not categoria and tipo in RECADO_S:  # com categoria ("announce" + "conta"), vale o episódio: antes o tipo liberava tudo
        return RECADO_S[tipo]
    return EPISODIO_S


def repetido(tipo: str, categoria: str, chave: str, ident: str = "", agora: Optional[float] = None) -> bool:
    """Este episódio (ou este mesmo disparo, por `ident`) já avisou? Se não, fica anotado que avisou."""
    agora = time.time() if agora is None else agora
    prazo = _prazo(tipo, categoria)
    if ident:
        chave, prazo = f"ref:{ident}", 7 * 86400
    if not prazo:
        return False
    with _trava:
        try:
            vistos = safe_io.read_json(_PATH) if _PATH.exists() else {}
        except (OSError, ValueError):
            vistos = {}
        vistos = {k: v for k, v in vistos.items() if isinstance(v, (int, float)) and 0 <= agora - v < 7 * 86400} if isinstance(vistos, dict) else {}
        if 0 <= agora - vistos.get(chave, 0) < prazo:
            return True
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
    from modules import alarms, profiles, reminders

    if not profiles.is_owner_active():
        return None
    agora = agora or datetime.now()
    itens = []
    for a in alarms.list_alarms():  # antes só ia lembrete, e a lista do PC apagava do celular os alarmes que vieram da nuvem
        quando = datetime.strptime(a["proximo"], "%Y-%m-%d %H:%M")
        if agora < quando <= agora + timedelta(days=AGENDA_DIAS):
            itens.append({"ref": ref(a["proximo"], f"alarme {a['hora']}"), "tipo": "alarme", "titulo": f"Alarme · {a['hora']}",
                          "corpo": a.get("rotulo") or "Hora de levantar, senhor.", "quando": int(quando.timestamp() * 1000)})
    for r in [] if calados() else reminders.get_reminders():
        try:
            quando = datetime.strptime(r["data_hora"], "%Y-%m-%d %H:%M")
        except (KeyError, TypeError, ValueError):
            continue
        if agora < quando <= agora + timedelta(days=AGENDA_DIAS):
            itens.append({"ref": reminders.ref(r), "tipo": "lembrete", "titulo": "Lembrete do JARVIS", "corpo": r["texto"], "quando": int(quando.timestamp() * 1000)})
    return sorted(itens, key=lambda i: i["quando"])[:AGENDA_MAX]


def calados() -> list[str]:
    """Tipos que o senhor mandou não tocar. A regra é de lembrete: alarme continua tocando."""
    return ["lembrete"] if atencao.regra_do_dono("lembrete") in {"resumo", "descartar"} else []


def para_o_app(agora: Optional[datetime] = None) -> dict[str, Any]:
    """O que o app usa para juntar esta agenda com a da nuvem: `removidos` é a prova de que um item foi apagado ou mudou de hora.
    Sem prova, o celular não cancela o que veio da outra fonte."""
    itens = agenda(agora)
    if itens is None:
        return {}
    aqui = {i["ref"] for i in itens}
    return {"agenda": itens, "tipos": ["lembrete", "alarme"], "calar": calados(), "removidos": [r for r in _removidos() if r not in aqui]}


def _removidos() -> list[str]:
    try:
        d = safe_io.read_json(_REMOVIDOS) if _REMOVIDOS.exists() else {}
    except (OSError, ValueError):
        return []
    agora = datetime.now().strftime("%Y-%m-%d %H:%M")
    return [k for k, quando in d.items() if str(quando) > agora] if isinstance(d, dict) else []


def anotar_removidos(antes: dict[str, str], depois: dict[str, str]) -> None:
    """antes/depois: {ref: "AAAA-MM-DD HH:MM"}. O que ainda ia tocar e saiu da lista fica anotado até a hora dele passar."""
    agora = datetime.now().strftime("%Y-%m-%d %H:%M")
    sairam = {k: q for k, q in antes.items() if k not in depois and q > agora}
    if not sairam:
        return
    with _trava:
        try:
            d = safe_io.read_json(_REMOVIDOS) if _REMOVIDOS.exists() else {}
            d = {k: q for k, q in d.items() if str(q) > agora} if isinstance(d, dict) else {}
            safe_io.write_json(_REMOVIDOS, dict(list({**d, **sairam}.items())[-100:]))
        except (OSError, ValueError):
            log.exception("Não consegui anotar o que saiu da agenda do celular")
