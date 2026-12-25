"""V9.6.4: Modo Festas — tema temporário de Natal e de Ano Novo.

Entra e sai sozinho pelas datas da preferência "festas". Quem pinta é a tela (frontend/src/utils/festas.js), com esta mesma
regra; os casos de tests/dados/festas_datas.json conferem as duas: mudou uma, mude a outra.

"Desligar o tema" vale só para a festa de agora ("natal-2026"): a próxima volta sozinha. "ativo": False desliga todas.
Nada daqui é pessoal: datas e ligado/desligado. Por isso o tema também vale no bloqueio e com visita.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any, Optional

NOMES = {"natal": "Natal", "ano_novo": "Ano Novo"}
PADRAO: dict[str, Any] = {"ativo": True, "natal": ["12-24", "12-26"], "ano_novo": ["12-31", "01-01"], "desligado": ""}
MAX_DIAS = 45  # é um tema temporário: um período de meses seria outra coisa


def _md(texto: Any) -> Optional[tuple[int, int]]:
    m = re.fullmatch(r"(\d{2})-(\d{2})", str(texto))
    if not m:
        return None
    try:
        d = date(2024, int(m.group(1)), int(m.group(2)))  # 2024 é bissexto: 29/02 existe
    except ValueError:
        return None
    return d.month, d.day


def _dias(de: tuple[int, int], ate: tuple[int, int]) -> int:
    fim = date(2024 if ate >= de else 2025, *ate) if ate != (2, 29) or ate >= de else date(2025, 3, 1)
    return (fim - date(2024, *de)).days + 1


def _periodo(valor: Any) -> bool:
    if not isinstance(valor, (list, tuple)) or len(valor) != 2:
        return False
    de, ate = _md(valor[0]), _md(valor[1])
    return bool(de and ate and _dias(de, ate) <= MAX_DIAS)


def normalize(valor: Any) -> dict[str, Any]:
    v = valor if isinstance(valor, dict) else {}
    out = {"ativo": v.get("ativo") is not False}
    for festa in NOMES:
        out[festa] = list(v[festa]) if _periodo(v.get(festa)) else list(PADRAO[festa])
    d = v.get("desligado")
    out["desligado"] = d if isinstance(d, str) and re.fullmatch(r"(?:natal|ano_novo)-\d{4}", d) else ""
    return out


def validate(valor: Any) -> tuple[Optional[str], dict[str, Any]]:
    if not isinstance(valor, dict):
        return "festas deve ser um objeto.", {}
    for festa, nome in NOMES.items():
        if festa in valor and not _periodo(valor[festa]):
            return f"As datas de {nome} não valem. Escolha início e fim, com no máximo {MAX_DIAS} dias.", {}
    return None, normalize(valor)


def _chave(festa: str, periodo: list[str], hoje: date) -> str:
    """"natal-2026" se hoje está no período; "" se não. O ano é o do começo: 31/12 e 1/1 são a mesma festa."""
    de, ate = _md(periodo[0]), _md(periodo[1])
    md = (hoje.month, hoje.day)
    if de <= ate:
        return f"{festa}-{hoje.year}" if de <= md <= ate else ""
    if md >= de:
        return f"{festa}-{hoje.year}"
    return f"{festa}-{hoje.year - 1}" if md <= ate else ""


def tema(hoje: Optional[date] = None, st: Any = None) -> dict[str, str]:
    """{"festa": "natal"|"ano_novo"|"", "chave": "natal-2026"|"", "desligado": ""|"sim"}. Nos dias em comum, vale o Ano Novo."""
    if st is None:
        from modules import prefs

        st = prefs.get_all().get("festas")
    cfg, hoje = normalize(st), hoje or date.today()
    for festa in ("ano_novo", "natal"):
        chave = _chave(festa, cfg[festa], hoje)
        if chave:
            fora = not cfg["ativo"] or cfg["desligado"] == chave
            return {"festa": "" if fora else festa, "chave": chave, "desligado": "sim" if fora else ""}
    return {"festa": "", "chave": "", "desligado": ""}


def ligar(ativo: bool, hoje: Optional[date] = None) -> dict[str, Any]:
    """Liga ou desliga. Desligar durante a festa vale só para ela; fora de época, vale para todas."""
    from modules import prefs

    cfg = normalize(prefs.get_all().get("festas"))
    if ativo:
        cfg.update(ativo=True, desligado="")
    else:
        chave = tema(hoje, cfg)["chave"]
        cfg.update({"desligado": chave} if chave else {"ativo": False})
    prefs.update(festas=cfg)
    return cfg
