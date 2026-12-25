"""V9.6.5: que data especial é este dia? Festas do calendário, aniversários da memória e as que o senhor marcou.

Uma fonte só para a pergunta da manhã, o resumo da semana e o calendário. As marcadas ficam em data/datas_marcadas.json e voltam
todo ano. Nome de pessoa só aparece em `nomes(..., com_pessoas=True)`: a voz e a visita recebem "aniversário".
"""
from __future__ import annotations

import logging
import uuid
from datetime import date, timedelta
from typing import Any

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.datas_especiais")
_PATH = settings.DATA_DIR / "datas_marcadas.json"
MAXIMO, NOME_MAX = 60, 60
_FIXAS = {(1, 1): "Ano Novo", (4, 21): "Tiradentes", (5, 1): "Dia do Trabalho", (6, 12): "Dia dos Namorados", (9, 7): "Independência",
          (10, 12): "Dia das Crianças", (11, 2): "Finados", (11, 15): "Proclamação da República", (11, 20): "Consciência Negra",
          (12, 24): "véspera de Natal", (12, 25): "Natal", (12, 31): "véspera de Ano Novo"}


def _domingo(ano: int, mes: int, qual: int) -> date:
    primeiro = date(ano, mes, 1)
    return primeiro + timedelta(days=(6 - primeiro.weekday()) % 7 + 7 * (qual - 1))


def festas_do_ano(ano: int) -> dict[date, str]:
    from skills.datas import easter

    p = easter(ano)
    return {**{date(ano, m, d): n for (m, d), n in _FIXAS.items()}, p: "Páscoa", p - timedelta(days=47): "Carnaval",
            p - timedelta(days=2): "Sexta-feira Santa", p + timedelta(days=60): "Corpus Christi",
            _domingo(ano, 5, 2): "Dia das Mães", _domingo(ano, 8, 2): "Dia dos Pais"}


# ------------------------------------------------------------------ as que o senhor marcou
def marcadas() -> list[dict[str, Any]]:
    try:
        lido = safe_io.read_json(_PATH)
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        log.exception("Não consegui ler as datas marcadas")
        return []
    return [x for x in lido if isinstance(x, dict) and x.get("id") and len(str(x.get("md") or "")) == 5] if isinstance(lido, list) else []


def marcar(dia: date, nome: str) -> dict[str, Any]:
    """Marca (ou renomeia) a data. O arquivo ilegível não é trocado por um novo: a exceção sobe."""
    try:
        safe_io.read_json(_PATH)
    except FileNotFoundError:
        pass
    nome = " ".join(nome.split())[:NOME_MAX] or "data especial"
    item = {"id": uuid.uuid4().hex[:8], "md": dia.strftime("%m-%d"), "nome": nome}
    lista = [x for x in marcadas() if (x["md"], x["nome"].lower()) != (item["md"], nome.lower())]
    if len(lista) >= MAXIMO:
        raise ValueError("Já há muitas datas marcadas.")
    safe_io.write_json(_PATH, [*lista, item])
    return item


def desmarcar(ident: str) -> bool:
    lista = marcadas()
    fica = [x for x in lista if x["id"] != ident]
    if len(fica) == len(lista):
        return False
    safe_io.write_json(_PATH, fica)
    return True


# ------------------------------------------------------------------ consulta
def no_periodo(inicio: date, fim: date) -> dict[date, list[dict[str, str]]]:
    """{dia: [{tipo: "festa"|"aniversario"|"marcada", nome, geral}]}. `geral` é o que a voz e a visita podem ouvir."""
    out: dict[date, list[dict[str, str]]] = {}

    def poe(d: date, tipo: str, nome: str, geral: str) -> None:
        if inicio <= d <= fim:
            out.setdefault(d, []).append({"tipo": tipo, "nome": nome, "geral": geral})

    for ano in range(inicio.year, fim.year + 1):
        for d, nome in festas_do_ano(ano).items():
            poe(d, "festa", nome, nome)
        for x in marcadas():
            mes, dia = (int(p) for p in x["md"].split("-"))
            poe(_no_ano(ano, mes, dia), "marcada", str(x["nome"]), "data especial")
    try:
        from modules import perfil_vivo

        for f in perfil_vivo.validos():
            if f.get("aniversario"):
                mes, dia = (int(p) for p in f["aniversario"].split("-"))
                for ano in range(inicio.year, fim.year + 1):
                    poe(_no_ano(ano, mes, dia), "aniversario", f"Aniversário {perfil_vivo._who(f['texto'])}".strip(), "aniversário")  # noqa: SLF001
    except Exception:  # noqa: BLE001 - sem a memória, as outras datas continuam
        log.exception("Não li os aniversários da memória")
    return out


def _no_ano(ano: int, mes: int, dia: int) -> date:
    try:
        return date(ano, mes, dia)
    except ValueError:  # 29/02 fora de ano bissexto
        return date(ano, mes, 28)


def nome(dia: date, com_pessoas: bool = False) -> str:
    """"Natal", "aniversário" ou "": a data em poucas palavras."""
    achadas = no_periodo(dia, dia).get(dia) or []
    return " e ".join(dict.fromkeys(x["nome" if com_pessoas else "geral"] for x in achadas))
