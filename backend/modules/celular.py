"""O que vira notificação no celular (V9.6.3, mobile).

Antes o app mostrava como notificação tudo que caía na fila: água, gol, manchete e atualização tocavam igual a um alerta de
segurança. Agora cada aviso sai daqui com um nível: "importante" notifica; "resumo" espera o app abrir. Quem decide se o aviso
existe continua sendo a central de atenção (modules/atencao.py); aqui só se decide se ele merece interromper o celular.

Um aviso por episódio: o mesmo assunto, com outro número ("processador em 95%", depois "97%"), não notifica de novo em
EPISODIO_S. Timer, lembrete e recado são cada um o seu próprio episódio.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta
from typing import Any, Iterable, Optional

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
CADA_UM_E_UM = {"announce", "handoff", "fan"}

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


def episodio(tipo: str, categoria: str, titulo: str, corpo: str) -> str:
    """O assunto do aviso, sem os números que mudam a cada medida."""
    from modules.quick_replies import _norm

    return f"{categoria or tipo}|" + re.sub(r"\d+(?:[.,]\d+)?", "#", _norm(f"{titulo} {corpo}"))[:160]


def repetido(fila: Iterable[dict], tipo: str, categoria: str, chave: str, agora: Optional[float] = None) -> Optional[dict]:
    """O aviso deste episódio que já está na fila, se houver."""
    if tipo in CADA_UM_E_UM or categoria in atencao.SEM_REPETIDO or (tipo == "reminder" and not categoria):
        return None
    agora = time.time() if agora is None else agora
    prazo = EPISODIO_SEGURANCA_S if tipo == "security" else EPISODIO_S
    return next((n for n in fila if n.get("chave") == chave and agora - float(n.get("ts") or 0) < prazo), None)


def pedir(tipo: str, categoria: str) -> Optional[dict]:
    p = PEDIR.get(categoria) or PEDIR.get(_PEDIR_TIPO.get(tipo, ""))
    return {"rotulo": p[0], "frase": p[1]} if p else None


def agenda(agora: Optional[datetime] = None) -> Optional[list[dict[str, Any]]]:
    """Lembretes com hora marcada, para o próprio celular agendar: tocam na hora mesmo sem internet e sem consulta em fundo.
    None = não mexa no que já está agendado (outra pessoa está com o perfil dela ativo: os lembretes de agora não são do dono)."""
    from modules import profiles, reminders

    if not profiles.is_owner_active():
        return None
    if atencao.regra_do_dono("lembrete") in {"resumo", "descartar"}:
        return []
    agora = agora or datetime.now()
    itens = []
    for r in reminders.get_reminders():
        try:
            quando = datetime.strptime(r["data_hora"], "%Y-%m-%d %H:%M")
        except (KeyError, TypeError, ValueError):
            continue
        if agora < quando <= agora + timedelta(days=AGENDA_DIAS):
            itens.append({"ref": reminders.ref(r), "titulo": "Lembrete do JARVIS", "corpo": r["texto"], "quando": int(quando.timestamp() * 1000)})
    return sorted(itens, key=lambda i: i["quando"])[:AGENDA_MAX]
