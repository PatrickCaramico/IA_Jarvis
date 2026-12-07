"""V9.6.2: "Leitura JARVIS", o último cartão do bom dia: de uma a três observações.

Antes o "bom dia" terminava no cartão de saúde e no conselho final. Agora, como no vídeo de referência, o JARVIS
fecha com uma leitura própria: o que merece atenção quando se cruzam os dados (lembrete atrasado, pagamento
marcado para hoje e ainda pendente, dois compromissos no mesmo horário, chuva provável com saída marcada, muitos
e-mails pedindo ação).

Nada é inventado: cada observação sai dos dados que o próprio briefing já leu (agenda, lembretes, tarefas, triagem
dos e-mails e clima). Sem observação, não há cartão (o briefing termina como antes).
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime

MAX_NOTES = 3
RAIN_LIMIT = 50  # % de chance de chuva para valer o aviso
EMAILS_LIMIT = 3  # e-mails que pedem ação para virar observação
_PAY = re.compile(r"\b(pagar|pagamento|boleto|fatura|mensalidade|parcela|conta de|vencimento|vence|plano de saude|aluguel|imposto|ipva|iptu)\b")
_ONLINE = re.compile(r"\b(meet|zoom|teams|online|virtual|remoto|remota|skype|discord|whatsapp|videochamada|chamada)\b|https?://")
_NUM = {1: "Uma", 2: "Duas", 3: "Três"}
_ORD = ["Primeira", "Segunda", "Terceira"]


def _norm(text: str) -> str:
    n = unicodedata.normalize("NFD", (text or "").lower())
    return "".join(c for c in n if unicodedata.category(c) != "Mn")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().rstrip(".")


def _when(value: str) -> datetime | None:
    try:
        return datetime.strptime((value or "")[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def _hm(item: dict) -> str:
    t = str(item.get("time") or "")
    return t if re.fullmatch(r"\d{2}:\d{2}", t) else ""


def observations(now: datetime, *, agenda: list[dict] | None = None, reminders: list[dict] | None = None,
                 tasks: list[dict] | None = None, email: dict | None = None, weather: dict | None = None,
                 pessoal: list[dict] | None = None) -> list[dict]:
    """Observações do dia, na ordem de importância: [{icon, title, text}] (no máximo 3).

    - agenda: itens de HOJE do cartão da agenda ({time, title, location}).
    - reminders: lembretes pendentes ({texto, data_hora "AAAA-MM-DD HH:MM"}).
    - tasks: tarefas pendentes ({texto}).
    - email: o cartão de e-mail ({connected, to_act, items: [{sender}]}).
    - weather: o cartão do clima ({rain_probability}).
    - pessoal (V9.6.2): conexões do perfil vivo ({icon, title, text}: aniversário chegando, jogo no horário de um
      compromisso, rotina x agenda), já prontas em modules/perfil_vivo.connections.
    """
    notes: list[dict] = []
    seen: set[str] = set()
    today = now.strftime("%Y-%m-%d")

    def add(key: str, icon: str, title: str, text: str) -> None:
        if key in seen:
            return
        seen.add(key)
        notes.append({"icon": icon, "title": title, "text": text})

    # 1) Pagamento marcado para hoje (lembrete ou tarefa) que ainda não foi feito
    for r in reminders or []:
        texto = _clean(r.get("texto"))
        when = _when(r.get("data_hora", ""))
        if texto and when and when.strftime("%Y-%m-%d") == today and _PAY.search(_norm(texto)):
            add(_norm(texto), "$", "Pagamento pendente",
                f"O lembrete {texto} está marcado para hoje, às {when:%H:%M}, e ainda pendente.")
    for t in tasks or []:
        texto = _clean(t.get("texto"))
        if texto and _PAY.search(_norm(texto)) and _norm(texto) not in seen:
            add(_norm(texto), "$", "Pagamento na lista", f"A tarefa {texto} continua pendente.")

    # 2) Lembretes de hoje cujo horário já passou
    late = [r for r in reminders or [] if (w := _when(r.get("data_hora", ""))) and w < now and _norm(_clean(r.get("texto"))) not in seen]
    if late:
        first = _clean(late[0].get("texto"))
        if len(late) == 1:
            add("atrasado", "⏰", "Lembrete atrasado",
                f"O lembrete {first} era para as {_when(late[0]['data_hora']):%H:%M} e segue pendente.")
        else:
            add("atrasado", "⏰", f"{len(late)} lembretes atrasados", f"{len(late)} lembretes já passaram do horário, a começar por {first}.")

    # 3) Dois compromissos no mesmo horário
    by_time: dict[str, list[str]] = {}
    for it in agenda or []:
        if _hm(it):
            by_time.setdefault(_hm(it), []).append(_clean(it.get("title")) or "sem título")
    for hm, titles in sorted(by_time.items()):
        if len(titles) > 1:
            add(f"conflito-{hm}", "⚠", f"Conflito às {hm}", f"Há dois compromissos às {hm}: {titles[0]} e {titles[1]}.")
            break

    # 3b) V9.6.2: o que o perfil vivo liga ao dia (aniversário de alguém próximo, jogo x compromisso, rotina x agenda)
    for i, note in enumerate(pessoal or []):
        if note.get("text"):
            add(f"pessoal-{i}", note.get("icon") or "✦", note.get("title") or "Lembrete pessoal", note["text"])

    # 4) Chuva provável e um compromisso presencial ainda por vir
    rain = (weather or {}).get("rain_probability")
    if isinstance(rain, (int, float)) and rain >= RAIN_LIMIT:
        for it in agenda or []:
            hm, place = _hm(it), _clean(it.get("location"))
            if not hm or not place or _norm(place) == "lembrete" or _ONLINE.search(_norm(place)):
                continue
            if f"{today} {hm}" < now.strftime("%Y-%m-%d %H:%M"):
                continue
            add("chuva", "☂", "Chuva e saída marcada",
                f"A chance de chuva é de {round(rain)} por cento e há {_clean(it.get('title'))} às {hm}, em {place}.")
            break

    # 5) Muitos e-mails pedindo ação
    to_act = (email or {}).get("to_act") or 0
    if (email or {}).get("connected") and to_act >= EMAILS_LIMIT:
        senders = [s for s in dict.fromkeys(_clean(i.get("sender")) for i in (email or {}).get("items") or []) if s]
        who = f", a começar por {senders[0]}" if senders else ""
        add("emails", "✉", f"{to_act} e-mails para agir", f"{to_act} e-mails pedem uma ação sua{who}.")

    return notes[:MAX_NOTES]


def segment(notes: list[dict]) -> dict | None:
    """O cartão e a fala da Leitura JARVIS (None sem observações)."""
    if not notes:
        return None
    n = len(notes)
    card = {
        "kind": "insight",
        "badge": "✦",
        "label": "LEITURA JARVIS",
        "title": notes[0]["title"] if n == 1 else "Observações do dia",
        "items": notes,
        "chip": "1 observação" if n == 1 else f"{n} observações",
        "footer": "Análise baseada nos dados disponíveis",
    }
    if n == 1:
        speech = f"Uma observação, senhor. {notes[0]['text']}"
    else:
        speech = f"{_NUM.get(n, str(n))} observações, senhor. " + " ".join(
            f"{_ORD[i]}: {note['text']}" for i, note in enumerate(notes))
    return {"tab": "leitura", "progress": "Cruzando os dados do dia...", "speech": speech, "card": card}
