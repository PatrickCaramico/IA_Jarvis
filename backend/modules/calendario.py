"""V9.6.5: o calendário na tela: mês, semana e dia com o que está no Google Agenda, mais as datas especiais.

Só lê. Criar abre a página do Google com o evento pronto (decisão do senhor: ele toca em Salvar). Com visita ou no Modo Família saem
só as festas do calendário: nem quantos compromissos há. Em outro aparelho, aniversário sai sem o nome.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from modules import calendar_hub, datas_especiais

MAX_DIAS = 62
RESERVADO = "Com visita, os compromissos ficam guardados."


def reservado() -> bool:
    from modules import access

    return bool(access.familia()) or access.is_restricted()


def montar(de: date, ate: date, forcar: bool = False, remoto: bool = False) -> dict[str, Any]:
    if ate < de or (ate - de).days >= MAX_DIAS:
        raise ValueError("Peça até dois meses por vez.")
    escondido = reservado()
    datas = []
    for dia, achadas in sorted(datas_especiais.no_periodo(de, ate).items()):
        for x in achadas:
            if escondido and x["tipo"] != "festa":
                continue
            datas.append({"dia": dia.isoformat(), "tipo": x["tipo"], "nome": x["geral"] if remoto and x["tipo"] == "aniversario" else x["nome"]})
    base = {"de": de.isoformat(), "ate": ate.isoformat(), "hoje": date.today().isoformat(), "datas": datas, "eventos": [], "em": "", "erro": "", "aviso": ""}
    if escondido:
        return {**base, "conectado": False, "fonte": "", "reservado": True, "aviso": RESERVADO}
    if not calendar_hub.connected():
        return {**base, "conectado": False, "fonte": "", "reservado": False, "aviso": "O Google Agenda não está conectado. Conecte em Fontes de dados."}
    r = calendar_hub.periodo(de, ate, forcar)
    return {**base, "conectado": True, "fonte": calendar_hub.source_name(), "reservado": False, "eventos": r["eventos"], "erro": r["erro"],
            "em": datetime.fromtimestamp(r["em"]).isoformat(timespec="minutes") if r["em"] else ""}


def preparar(titulo: str, dia: date, hora: str = "", minutos: int = 60, local: str = "") -> dict[str, Any]:
    """A prévia do evento e o endereço da página do Google já preenchida. Não grava nada em lugar nenhum."""
    from skills import agenda_escreve

    titulo, local = " ".join(titulo.split())[:120], " ".join(local.split())[:200]
    if not titulo:
        raise ValueError("Diga o nome do compromisso.")
    inicio = datetime.strptime(f"{dia.isoformat()} {hora or '00:00'}", "%Y-%m-%d %H:%M")
    dia_todo = not hora
    fim = inicio + (timedelta(days=1) if dia_todo else timedelta(minutes=minutos))
    quando = agenda_escreve.describe({"inicio": inicio.strftime("%Y-%m-%dT%H:%M"), "minutos": minutos, "dia_todo": dia_todo})
    choque = []
    if not dia_todo and calendar_hub.connected():
        for e in calendar_hub.periodo(dia, dia)["eventos"]:
            if e["dia_todo"] or not e["inicio"]:
                continue
            comeca = datetime.fromisoformat(f"{e['de']}T{e['inicio']}")
            acaba = datetime.fromisoformat(f"{e['ate']}T{e['fim']}") if e["fim"] else comeca + timedelta(hours=1)
            if comeca < fim and inicio < max(acaba, comeca + timedelta(minutes=1)):
                choque.append(f"{e['titulo']} às {e['inicio']}")
    return {"titulo": titulo, "quando": quando, "local": local, "choque": choque[:3], "url": agenda_escreve.template_url(titulo, inicio, fim, dia_todo, local)}
