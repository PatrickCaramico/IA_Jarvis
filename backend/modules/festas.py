"""V9.6.4: Modo Festas — tema temporário de Natal e de Ano Novo.

Entra e sai sozinho pelas datas da preferência "festas". Quem pinta é a tela (frontend/src/utils/festas.js), com esta mesma
regra; os casos de tests/dados/festas_datas.json conferem as duas: mudou uma, mude a outra.

"Desligar o tema" vale só para a festa de agora ("natal-2026"): a próxima volta sozinha. "ativo": False desliga todas.
Nada daqui é pessoal: datas e ligado/desligado. Por isso o tema também vale no bloqueio e com visita.
"""
from __future__ import annotations

import re
import threading
from datetime import date, datetime
from typing import Any, Optional

from config import settings

NOMES = {"natal": "Natal", "ano_novo": "Ano Novo"}
PADRAO: dict[str, Any] = {"ativo": True, "natal": ["12-24", "12-26"], "ano_novo": ["12-31", "01-01"], "desligado": ""}
_PATH = settings.DATA_DIR / "festas.json"  # a última saudação dita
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


# ------------------------------------------------------------------ bom dia de Natal e de Ano Novo
SAUDACAO = {"natal": "Feliz Natal", "ano_novo": "Feliz Ano Novo"}
_ABERTURA = re.compile(r"^(?:" + "|".join(SAUDACAO.values()) + r")(?:, [^.!?]+)?\. Hoje é ")  # a da visita ("Feliz Natal a todos.") não casa
_trava = threading.Lock()
_DIA = {(12, 25): "natal", (1, 1): "ano_novo"}


def _marcas() -> dict[str, Any]:
    """{saudado, visto}: a festa cuja saudação foi ouvida e a que já passou inteira. Fica em arquivo: reiniciar não repete."""
    from core import safe_io

    return (safe_io.read_json(_PATH) or {}) if _PATH.exists() else {}


def _marcar(campo: str, chave: str) -> None:
    from core import safe_io

    with _trava:
        safe_io.write_json(_PATH, {**_marcas(), campo: chave})


def _do_dia(now: datetime) -> str:
    """"natal-2026" se hoje é o dia e o tema não foi desligado."""
    festa = _DIA.get((now.month, now.day), "")
    return f"{festa}-{now.year}" if festa and tema(now.date())["festa"] == festa else ""


def saudacao(now: Optional[datetime] = None) -> str:
    """"Feliz Natal" para abrir o briefing do dia, ou "" (outro dia, tema desligado ou já dito)."""
    chave = _do_dia(now or datetime.now())
    if not chave or _marcas().get("saudado") == chave:
        return ""
    return SAUDACAO[chave.rsplit("-", 1)[0]]


def do_dia(now: Optional[datetime] = None) -> str:
    """"Feliz Natal" no dia, já dito ou não: a versão da visita não gasta nem depende da saudação do dono."""
    chave = _do_dia(now or datetime.now())
    return SAUDACAO[chave.rsplit("-", 1)[0]] if chave else ""


def abertura(oi: str, nome_str: str, dia: str) -> str:
    return f"{oi}{nome_str}. Hoje é {dia}."


def e_a_abertura(texto: str) -> bool:
    """Reconhece pelo próprio texto falado: antes dependia da última abertura montada, e outra montagem no meio a trocava."""
    return bool(_ABERTURA.match(texto or ""))


def marcar_saudacao(texto: str, now: Optional[datetime] = None) -> None:
    """V9.6.5: só core/speech.py chama, depois que a voz terminou. Antes o briefing marcava ao começar: cancelado ou com a voz
    fora do ar, o "Feliz Natal" estava gasto sem ninguém ter ouvido."""
    chave = _do_dia(now or datetime.now())
    if chave and e_a_abertura(texto):
        _marcar("saudado", chave)


def marcar_vista(now: Optional[datetime] = None) -> None:
    """A versão de festa passou inteira (ouvida, pulada de propósito ou lida no silêncio)."""
    chave = _do_dia(now or datetime.now())
    if chave:
        _marcar("visto", chave)


def manha_de_festa(now: datetime) -> bool:
    """O bom dia caprichado, uma vez: ainda não dito nem mostrado inteiro."""
    return bool(saudacao(now)) and _marcas().get("visto") != _do_dia(now)


# ------------------------------------------------------------------ retrospectiva do ano
def ano_da_retrospectiva(hoje: Optional[date] = None) -> int:
    hoje = hoje or date.today()
    return hoje.year - 1 if hoje.month == 1 else hoje.year


def retrospectiva(ano: int) -> dict[str, Any]:
    """Só o que o senhor autorizou em 24/12/2026: tarefas e missões, quantas ideias, filme e jogos do Palmeiras, tempo de tela.
    Saúde, água, gastos, agenda e conversa ficam de fora de propósito: não acrescente sem ele pedir."""
    from modules import desk, desk_missions, ideas, modo_fa, prefs, sports_provider, tasks
    from skills import tempo_de_tela as tela

    def feita_no_ano(t: dict) -> bool:
        return re.match(rf"\d\d/\d\d/{ano}", str(t.get("concluida_em") or "")) is not None

    cfg = prefs.get_all()
    fa = modo_fa.normalize(cfg.get("modo_fa"))
    viu = bool(fa.get("assistido")) and str(fa.get("assistido_em") or "").startswith(str(ano))
    dias = sorted(d for d in tela._load()["dias"] if d.startswith(str(ano)))  # noqa: SLF001
    apps = tela.range_apps(dias)
    jogos = sports_provider.load_fan_cache().get("score_seen") or {}
    return {
        "ano": ano,
        "tarefas": sum(1 for t in tasks.get_tasks(True) if feita_no_ano(t)),
        "ofensiva": desk_missions.streak_record(),
        "xp": int((desk._load().get("xp") or {}).get("total") or 0),  # noqa: SLF001
        "ideias": sum(1 for i in ideas.list_ideas() if datetime.fromtimestamp(float(i.get("criado") or 0)).year == ano),
        "filme": {"titulo": fa["titulo"], "nota": fa.get("nota")} if viu else None,
        "jogos": len(jogos) if cfg.get("fan_team") == "palmeiras" else 0,
        "tela": sum(apps.values()),
        "apps": tela.top(apps, 3),
        "tela_desde": f"{dias[0][8:]}/{dias[0][5:7]}" if dias else "",
    }
