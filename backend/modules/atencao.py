"""Central de atenção (V9.6.3, camada de confiança, recurso 3): decide se um aviso interrompe agora, aparece sem som,
espera o resumo ou é ignorado.

Antes, 14 avisos passavam por watchers.deliver_alert e outros 9 lugares mostravam e falavam por conta própria: o Modo
Foco segurava uns e não outros. Agora todo aviso automático passa por aqui, e `decidir` é a única regra:
urgência da categoria + contexto (estúdio, silêncio pedido, foco, fora de casa, jogo, noite, livre) + regra do senhor.

Garantias:
- a regra manual vence sempre; a sugestão automática só vira regra depois do "sim";
- só some o que o senhor mandou ignorar (e nunca um aviso crítico); mesmo assim fica no registro;
- o que foi segurado vai para o disco e sai no resumo, inclusive depois de reiniciar; o que venceu sai marcado;
- toda decisão guarda o motivo ("por que você me avisou isso agora?").

Dois arquivos: as regras (atencao.json, que o "desfaz" cobre) e a fila (atencao_fila.json, que muda sozinha).
"""
from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from config import settings
from core import safe_io

log = logging.getLogger("jarvis.atencao")

_PATH = settings.DATA_DIR / "atencao.json"
_FILA_PATH = settings.DATA_DIR / "atencao_fila.json"
_lock = threading.RLock()

REPETIDO_S = 600  # o mesmo aviso nesse prazo é agrupado com o anterior
REPETIDO_CRITICO_S = 60
MAX_REGISTRO, MAX_RETIDOS, MAX_ENTREGUES = 200, 500, 60
HORA_RESUMO = 19  # o que tem regra "só no resumo" sai nesta hora, se ninguém perguntar antes
REACAO_S = 300
FORA_MAX_S = 16 * 3600
IGNORADOS_PARA_SUGERIR, SUGERIR_DE_NOVO_S = 5, 30 * 86400


@dataclass(frozen=True)
class Categoria:
    rotulo: str
    urgencia: str = "normal"  # critica | alta | normal | baixa
    validade_h: float = 24  # depois disso, no resumo, sai como "já passou"
    marcado: bool = False  # foi o senhor quem marcou a hora (timer, hábito) ou ligou o modo: vale à noite
    palavras: str = ""  # como o senhor chama a categoria (regex sobre a frase normalizada)


CATEGORIAS: dict[str, Categoria] = {
    "lembrete": Categoria("timers e lembretes", "critica", 12, True, r"timers?|lembretes?|alarmes?"),
    "timer": Categoria("timers e lembretes", "critica", 12, True),  # V9.6.3: o que o senhor ligou agora toca até na partida
    "remedio": Categoria("remédios", "critica", 6, False, r"remedios?"),
    "vigia": Categoria("segurança", "critica", 48, False, r"seguranca|vigia|camera"),
    "cpu_high": Categoria("PC sobrecarregado", "critica", 1, False, r"processador|pc\s+sobrecarregado|sobrecarga"),
    "foco": Categoria("toques do Modo Foco", "critica", 1, True, r"toques?\s+do\s+foco|modo\s+foco"),
    "compromisso": Categoria("compromissos", "alta", 1, False, r"compromissos?|reunioes|reuniao|agenda"),
    "mundo": Categoria("chuva forte e alertas da região", "alta", 3, False, r"alertas?\s+da\s+regiao|temporal|terremotos?"),
    "conta": Categoria("contas", "alta", 48, False, r"contas?"),
    "financas": Categoria("finanças", "alta", 48, False, r"financas|financeiros?|orcamento"),
    "missao": Categoria("missões", "alta", 48, True, r"missao|missoes"),
    "microfone": Categoria("microfone", "alta", 6, False, r"microfone"),
    "guardiao": Categoria("backup e disco", "alta", 72, False, r"backups?|discos?"),
    "aniversario": Categoria("aniversários", "normal", 24, False, r"aniversarios?"),
    "assinatura": Categoria("assinaturas", "normal", 72, False, r"assinaturas?"),
    "despensa": Categoria("despensa", "normal", 48, False, r"despensa|validades?"),
    "entrega": Categoria("entregas", "normal", 72, False, r"entregas?|encomendas?"),
    "habito": Categoria("hábitos", "normal", 6, True, r"habitos?"),
    "agua": Categoria("água", "normal", 2, False, r"agua|hidratacao"),
    "water_behind": Categoria("água", "normal", 2, False),
    "pausa": Categoria("pausas de tela", "normal", 1, False, r"pausas?"),
    "sono": Categoria("sono", "normal", 3, False, r"sono|dormir"),
    "rain_tomorrow": Categoria("chuva", "normal", 24, False, r"chuva|clima|tempo"),
    "match_soon": Categoria("jogos do time", "normal", 2, False),
    "torcedor": Categoria("jogos do time", "normal", 3, True, r"jogos?|futebol|palmeiras|gols?"),
    "modo_fa": Categoria("Modo Fã", "normal", 24, False, r"modo\s+fa|filmes?"),
    "sugestao": Categoria("sugestões", "normal", 1, False, r"sugestao|sugestoes"),
    "notificacao": Categoria("notificações do Windows", "normal", 12, False, r"notificacao|notificacoes"),
    "retrospectiva": Categoria("retrospectiva da semana", "normal", 48, False, r"retrospectiva"),
    "pc": Categoria("peso do PC", "baixa", 12, False, r"(?:memoria|peso)\s+do\s+pc"),
    "saude": Categoria("saúde do JARVIS", "baixa", 72, False, r"saude\s+do\s+jarvis"),
    "email": Categoria("e-mails importantes", "alta", 24, False, r"e\s?mails?\s+importantes?"),  # V9.6.3
    "email_resumo": Categoria("resumo do e-mail", "normal", 12, False, r"resumo\s+do\s+e\s?mail"),
    "familia": Categoria("itens escondidos da casa", "normal", 72, False, r"itens?\s+escondidos?"),  # V9.6.3
    "ingles": Categoria("desafio de inglês", "normal", 1, False, r"(?:desafio\s+de\s+)?ingles"),  # V9.6.3
    "checkin": Categoria("check-in do dia", "normal", 1, False, r"check\s*ins?"),  # V9.6.3 (Baymax)
    "sessao_jogo": Categoria("resumo da partida", "baixa", 12, False, r"resumo\s+da\s+partida"),  # V9.6.3
    "gasto_ia": Categoria("gasto com IA", "normal", 48, False, r"gastos?\s+(?:com|de|da)\s+ia"),  # V9.6.3
    "falha": Categoria("falhas do JARVIS", "alta", 24, False, r"falhas?\s+do\s+jarvis|falhas?\s+suas?"),
    "pendrive": Categoria("pendrive", "baixa", 12, False, r"pendrives?"),
}
PADRAO = Categoria("avisos que o senhor pediu", "normal", 24, False)  # vigias do "me avisa quando"
CONTEXTOS = {"gamer": "o Modo Gamer está ligado", "estudio": "o senhor está gravando", "silencio": "o senhor pediu silêncio", "foco": "o Modo Foco está ligado",
             "fora": "o senhor está fora de casa", "partida": "o senhor está jogando", "jogo": "tem um programa em tela cheia", "noite": "é horário de silêncio",
             "livre": "o senhor está livre"}
SEM_RESUMO = {"checkin"}  # uma pergunta que perdeu a hora não vira item do resumo: o check-in pergunta de novo sozinho
SEM_REPETIDO = {"lembrete", "timer", "torcedor", "foco", "missao", "habito"}  # dois timers iguais são dois avisos
NO_JOGO_FALA = {"lembrete", "timer", "compromisso"}  # vídeo em tela cheia
HORA_MARCADA = {"lembrete", "compromisso"}  # na partida e na gravação, vão na hora para o celular, sem voz no PC


def info(cat: str) -> Categoria:
    return CATEGORIAS.get(cat, PADRAO)


def categoria_por_nome(norm: str) -> Optional[str]:
    for cat, c in CATEGORIAS.items():
        if c.palavras and re.search(rf"\b(?:{c.palavras})\b", norm):
            return cat
    return None


# ------------------------------------------------------------------ a regra (pura)
def decidir(cat: str, ctx: str, regra: str = "", noite: bool = False, emergencia: bool = False,
            windows: tuple[str, ...] | list[str] = ()) -> tuple[str, str]:
    """(falar | tela | windows | resumo | descartar, motivo). windows: o que avisa pelo Windows no Modo Gamer. Sem ler nada de fora: tudo chega por parâmetro."""
    c = info(cat)
    critica, sempre = c.urgencia == "critica", regra == "sempre"
    porque = f"a sua regra manda sempre interromper com {c.rotulo}" if sempre else f"{c.rotulo} é aviso crítico"
    onde = CONTEXTOS[ctx]
    if regra == "descartar" and not critica:
        return "descartar", f"o senhor mandou ignorar {c.rotulo}"
    if regra == "resumo" and not critica:
        return "resumo", f"a sua regra deixa {c.rotulo} só para o resumo"
    if ctx == "gamer":  # V9.6.3: nunca voz nem tela do JARVIS por cima do jogo
        if sempre or cat in windows:
            return "windows", f"{onde}, então avisei só pela notificação do Windows, sem o texto"
        return "resumo", onde
    if ctx == "estudio":
        if sempre:
            acao, motivo = "falar", f"{onde}, mas {porque}"
        elif critica:
            acao, motivo = "tela", f"{onde}, então mostrei sem voz; {porque}"
        else:
            return "resumo", f"{onde}"
    elif ctx in {"foco", "silencio"}:
        if not (critica or sempre):
            return "resumo", onde
        acao, motivo = "falar", f"{onde}, mas {porque}"
    elif ctx == "fora":
        if not (critica or sempre):
            return "resumo", onde
        acao, motivo = "tela", f"{onde}: mandei para o celular, porque {porque}"
    elif ctx == "partida":
        # V9.6.3 (pedido do senhor): na partida só a emergência fala. O lembrete vai para o celular; o timer é dele e toca
        if not (sempre or cat == "timer" or (critica and cat not in HORA_MARCADA)):
            return "resumo", f"{onde}" + (", então mandei para o celular" if cat in HORA_MARCADA else "")
        acao, motivo = "falar", f"{onde}, mas {porque}"
    elif ctx == "jogo":
        if sempre or cat in NO_JOGO_FALA:
            acao, motivo = "falar", f"{onde}, mas {porque if sempre or critica else c.rotulo + ' tem hora marcada'}"
        else:
            acao, motivo = "tela", f"{onde}, então mostrei sem voz"
    elif c.urgencia == "baixa" and not sempre:
        acao, motivo = "tela", f"{c.rotulo} é aviso de baixa urgência, então mostrei sem voz"
    else:
        acao, motivo = "falar", porque if critica or sempre else f"{onde} e o aviso é de {c.rotulo}"
    if acao == "falar" and (noite or ctx == "noite") and not c.marcado and not (emergencia and (critica or sempre)):
        return "tela", "é horário de silêncio, então mostrei sem voz"
    return acao, motivo


# ------------------------------------------------------------------ dados
def _ler(path) -> dict[str, Any]:
    try:
        data = safe_io.read_json(path)
    except FileNotFoundError:
        return {}
    except ValueError:
        log.exception("Central de atenção: arquivo ilegível (%s); a cópia ficou guardada", path.name)
        return {}
    return data if isinstance(data, dict) else {}


def _regras() -> dict[str, Any]:
    data = _ler(_PATH)
    if not isinstance(data.get("regras"), dict):
        data["regras"] = {}
    return data


def _fila() -> dict[str, Any]:
    data = _ler(_FILA_PATH)
    for k in ("registro", "retidos", "entregues"):
        data[k] = list(data[k]) if isinstance(data.get(k), list) else []
    for r in data["retidos"]:
        r.setdefault("id", f"{r['cat']}:{r['ts']}")  # guardado por uma versão anterior
    return data


def _save_fila(data: dict[str, Any]) -> None:
    data["registro"] = data["registro"][-MAX_REGISTRO:]
    data["entregues"] = data["entregues"][-MAX_ENTREGUES:]
    if len(data["retidos"]) > MAX_RETIDOS:
        # sai primeiro o que já venceu, depois o mais antigo, e o resumo diz quantos foram (antes, só o log sabia)
        n = len(data["retidos"]) - MAX_RETIDOS
        fora = {r["id"] for r in sorted(data["retidos"], key=lambda r: (not venceu(r), r["ts"]))[:n]}
        data["retidos"] = [r for r in data["retidos"] if r["id"] not in fora]
        data["cortados"] = int(data.get("cortados") or 0) + n
        log.warning("Central de atenção: fila cheia, %d avisos antigos saíram", n)
    safe_io.write_json(_FILA_PATH, data)


def regra_de(cat: str) -> str:
    regras = _regras()["regras"]
    if cat == "timer":  # regra salva quando timer e lembrete eram uma categoria só
        return regras.get("timer") or regras.get("lembrete", "")
    return regras.get(cat, "")


def so_no_celular(cat: str, d: dict[str, Any]) -> bool:
    """O aviso ficou para o resumo, mas o celular recebe na hora: fora de casa, ou com hora marcada na partida e na gravação."""
    return d["acao"] == "resumo" and d["regra"] != "resumo" and (
        d["ctx"] == "fora" or (d["ctx"] in {"partida", "estudio"} and cat in HORA_MARCADA))


def regra_do_dono(cat: str) -> str:
    """V9.6.3: a regra do dono do PC, mesmo com o perfil de outra pessoa ativo (o e-mail e o celular pareado são dele)."""
    from modules import profiles

    if profiles.is_owner_active():
        return regra_de(cat)
    r = _ler(settings.DATA_DIR / "atencao.json").get("regras")
    return str(r.get(cat, "")) if isinstance(r, dict) else ""


def fura_sussurro(cat: str) -> bool:
    """V9.6.3: crítico, com hora marcada ou "sempre me interrompe": sai no volume normal mesmo com ele falando baixo."""
    c = info(cat)
    return c.urgencia == "critica" or c.marcado or regra_de(cat) == "sempre"


def regras() -> dict[str, str]:
    return dict(_regras()["regras"])


def definir_regra(cat: str, regra: str) -> None:
    """regra: sempre | resumo | descartar | "" (volta ao normal). ValueError quando não pode."""
    c = info(cat)
    if regra not in {"", "sempre", "resumo", "descartar"}:
        raise ValueError("Regra desconhecida.")
    if regra == "descartar" and c.urgencia == "critica":
        raise ValueError(f"Avisos de {c.rotulo} são críticos, senhor: esses eu não ignoro.")
    if regra == "resumo" and cat in {"lembrete", "foco"}:
        raise ValueError(f"{c.rotulo[:1].upper()}{c.rotulo[1:]} têm hora certa, senhor: no resumo chegariam atrasados.")
    if regra == "resumo" and c.urgencia == "critica":
        raise ValueError(f"Avisos de {c.rotulo} são críticos, senhor: esses não esperam o resumo.")
    iguais = [k for k, x in CATEGORIAS.items() if x.rotulo == c.rotulo] or [cat]  # água e jogos têm duas origens
    with _lock:
        data = _regras()
        for k in iguais:
            data["regras"].pop(k, None)
            if regra:
                data["regras"][k] = regra
        safe_io.write_json(_PATH, data)


def sem_voz_mesmo_com_sempre(cat: str) -> list[str]:
    """Onde a regra "sempre me interrompe" mostra em vez de falar (a confirmação tem que dizer)."""
    noite = decidir(cat, "noite", "sempre", True, bool(_regras().get("emergencia_noite")))[0] != "falar"
    return (["à noite"] if noite else []) + ["no modo silencioso", "fora de casa"]


def rotulos_sempre() -> list[str]:
    return list(dict.fromkeys(info(c).rotulo for c, r in regras().items() if r == "sempre"))


def _ajuste(chave: str, valor: Any) -> None:
    with _lock:
        data = _regras()
        data[chave] = valor
        safe_io.write_json(_PATH, data)


def silenciar(segundos: float) -> None:
    _ajuste("silencio_ate", time.time() + segundos if segundos > 0 else 0)


def silencio_restante() -> float:
    return max(0.0, float(_regras().get("silencio_ate") or 0) - time.time())


def marcar_fora(fora: bool) -> None:
    if fora or _regras().get("fora"):
        _ajuste("fora", time.time() if fora else 0)


def permitir_emergencia_noite(ligar: bool) -> None:
    _ajuste("emergencia_noite", bool(ligar))


# ------------------------------------------------------------------ contexto
def _gravando() -> bool:
    try:
        from skills import estudio

        return bool(estudio._load().get("ativo"))  # noqa: SLF001
    except Exception:  # noqa: BLE001
        log.exception("Central de atenção: não consegui ler o modo estúdio")
        return False


def _em_tela_cheia() -> bool:
    """Jogo ou vídeo em tela cheia (a própria central em tela cheia não conta)."""
    try:
        from modules import auto_update
        from skills import foco

        if not auto_update.fullscreen_app():
            return False
        exe, titulo = foco.janela_frente()
        return "jarvis" not in f"{exe} {titulo}".lower()
    except Exception:  # noqa: BLE001
        log.exception("Central de atenção: não consegui ver a janela da frente")
        return False


def _em_partida() -> bool:
    try:
        from modules import partida

        return partida.jogando()
    except Exception:  # noqa: BLE001
        log.exception("Central de atenção: não consegui ver se há partida")
        return False


def _agora_sp() -> datetime:
    from modules import triggers

    return datetime.now(triggers.SP_TZ)


def _noite() -> bool:
    from modules import triggers

    return triggers.is_quiet(_agora_sp())


def contexto() -> str:
    from modules import focus, modo_gamer

    if modo_gamer.ligado():  # V9.6.3: o mais calado de todos vem primeiro
        return "gamer"
    if _gravando():
        return "estudio"
    if silencio_restante():
        return "silencio"
    if focus.holding():
        return "foco"
    if time.time() - float(_regras().get("fora") or 0) < FORA_MAX_S:  # esqueceu de dizer "cheguei": passa sozinho
        return "fora"
    if _em_partida():
        return "partida"
    if _em_tela_cheia():
        return "jogo"
    return "noite" if _noite() else "livre"


def _decidir_agora(cat: str) -> tuple[str, str, str, bool]:
    """(ação, motivo, contexto, falar mesmo com o silêncio do estúdio)."""
    from modules import modo_gamer, prefs

    ctx, regra = contexto(), regra_de(cat)
    acao, motivo = decidir(cat, ctx, regra, _noite(), bool(_regras().get("emergencia_noite")),
                           modo_gamer.estado()["avisar"] if ctx == "gamer" else ())
    forcar = False
    if acao == "falar" and prefs.is_silent_mode():
        from skills import estudio

        # no estúdio, o modo silencioso é do próprio estúdio: só a regra "sempre me interrompe" fala por cima dele
        forcar = ctx == "estudio" and regra == "sempre" and not estudio._load().get("silencio_antes")  # noqa: SLF001
        if not forcar:
            acao, motivo = "tela", "o modo silencioso está ligado, então mostrei sem voz"
    return acao, motivo, ctx, forcar


def rever(cat: str) -> tuple[str, str, str]:
    """(ação, motivo, contexto) de um aviso que esperou a vez de ser falado: o contexto pode ter mudado."""
    return _decidir_agora(cat)[:3]


def pode_oferecer(cat: str) -> bool:
    """Hora de fazer uma pergunta que espera "sim"? Só se ela for falada agora: segurada ou muda, o "sim" ficaria
    valendo para uma pergunta que o senhor não ouviu."""
    acao, _motivo, ctx, _forcar = _decidir_agora(cat)
    if acao != "falar" or ctx != "livre":
        return False
    # V9.6.3: acabei de falar desse tipo: a pergunta sairia muda e voltaria a aparecer na tela a cada rodada. Espera.
    return not _ja_falei(cat, regras().get(cat, ""), _fila()["registro"], time.time())


def limite_falado_s() -> float:
    """V9.6.3: de quanto em quanto tempo o mesmo tipo de aviso pode ser falado (Configurações; 0 = sem limite)."""
    from modules import prefs

    return float(prefs.get_all().get("aviso_falado_minutos", 60) or 0) * 60


def _sem_numero(texto: str) -> str:
    return re.sub(r"\d+(?:[.,:]\d+)*", "#", _chave(texto))


def _ja_falei(cat: str, regra: str, registro: list[dict], agora: float, texto: str = "") -> bool:
    """O mesmo tipo já foi falado há pouco? Crítico, com hora marcada, pedido pelo senhor ou com "sempre" não entram."""
    c = info(cat)
    if c.urgencia == "critica" or c.marcado or regra == "sempre" or cat in SEM_REPETIDO | HORA_MARCADA:
        return False
    limite = limite_falado_s()
    if cat not in CATEGORIAS:  # vigia do "me avisa quando": o mesmo aviso, ainda que com outro número; outro vigia fala
        return any(r["acao"] == "falar" and r["cat"] == cat and _sem_numero(r["texto"]) == _sem_numero(texto)
                   and agora - r["ts"] < limite for r in registro)
    return any(r["acao"] == "falar" and info(r["cat"]).rotulo == c.rotulo and agora - r["ts"] < limite for r in registro)


def _presente() -> bool:
    """O senhor está no PC agora? (mexeu nele nos últimos 5 minutos, com a central liberada)"""
    try:
        from modules import access
        from skills.tempo_de_tela import idle_seconds

        return not access.is_restricted() and idle_seconds() < REACAO_S
    except Exception:  # noqa: BLE001
        log.exception("Central de atenção: não consegui ver se o senhor está no PC")
        return False


# ------------------------------------------------------------------ entrada de um aviso
def _chave(text: str) -> str:
    return " ".join(text.lower().split())


def _reter(data: dict, cat: str, text: str, ctx: str, agora: float, rid: str = "") -> None:
    if cat in SEM_RESUMO:
        return
    for r in data["retidos"]:
        if r["cat"] == cat and _chave(r["texto"]) == _chave(text) and cat not in SEM_REPETIDO:
            # repetiu agora: é atual de novo (antes, continuava com a hora e o vencimento da primeira vez)
            r.update(vezes=r.get("vezes", 1) + 1, desde=r.get("desde", r["ts"]), ts=agora, ctx=ctx,
                     vence=agora + info(cat).validade_h * 3600)
            return
    data["retidos"].append({"id": rid or uuid.uuid4().hex[:12], "cat": cat, "texto": text, "ts": agora, "ctx": ctx, "vezes": 1,
                            "vence": agora + info(cat).validade_h * 3600})


def receber(cat: str, text: str, agrupar: bool = True) -> dict[str, Any]:
    """Decide, registra o motivo e, se for o caso, guarda para o resumo. Devolve {id, acao, motivo, ctx, forcar, regra}.

    agrupar=False: o texto é genérico (notificações do Windows), então igual ao anterior não quer dizer repetido."""
    acao, motivo, ctx, forcar = _decidir_agora(cat)
    regra, rid = regra_de(cat), uuid.uuid4().hex[:12]
    presente = _presente() if acao == "falar" else None
    agora = time.time()
    prazo = REPETIDO_CRITICO_S if info(cat).urgencia == "critica" else REPETIDO_S
    with _lock:
        data = _fila()
        if agrupar and cat not in SEM_REPETIDO and acao != "resumo":
            for r in reversed(data["registro"]):
                if agora - r["ts"] > prazo:
                    break
                if r["cat"] == cat and r["acao"] in {"falar", "tela", "windows"} and _chave(r["texto"]) == _chave(text):
                    r["vezes"] = r.get("vezes", 1) + 1
                    _save_fila(data)
                    return {"acao": "repetido", "motivo": "o mesmo aviso acabou de sair", "ctx": ctx, "forcar": False,
                            "id": r.get("id", ""), "regra": regra}
        limitado = acao == "falar" and _ja_falei(cat, regra, data["registro"], agora, text)
        if limitado:
            acao, motivo, forcar = "tela", f"já falei de {info(cat).rotulo} há pouco, então só mostrei", False
        data["registro"].append({"id": rid, "cat": cat, "texto": text, "ts": agora, "acao": acao, "motivo": motivo, "ctx": ctx,
                                 "presente": presente})
        if acao in {"resumo", "windows"}:  # o do Windows também espera: a notificação não diz o que é
            _reter(data, cat, text, "regra" if regra == "resumo" else ctx, agora, rid)
        _save_fila(data)
    if acao == "windows":
        _pelo_windows(rid, cat)
    log.info("Central de atenção: %s -> %s (%s)", cat, acao, ctx)  # sem o texto: pode ser pessoal
    return {"id": rid, "acao": acao, "motivo": motivo, "ctx": ctx, "forcar": forcar, "regra": regra, "limitado": limitado}


def _pelo_windows(rid: str, cat: str) -> None:
    """V9.6.3: a notificação leva só a categoria. Se o senhor deve ter visto, o resumo mostra o aviso sem repetir em voz."""
    from modules import modo_gamer

    if not modo_gamer.notificar(info(cat).rotulo):
        return
    with _lock:
        data = _fila()
        for r in data["retidos"]:
            if r["id"] == rid:
                r["avisado"] = True
        _save_fila(data)


def corrigir_registro(rid: str, acao: str, motivo: str) -> None:
    """O aviso ia ser falado e não foi (perdeu a vez, a voz falhou): o registro diz o que aconteceu de verdade."""
    with _lock:
        data = _fila()
        for r in reversed(data["registro"]):
            if rid and r.get("id") == rid:
                r.update(acao=acao, motivo=motivo)
                _save_fila(data)
                return


def reter(cat: str, text: str, ctx: str) -> None:
    """Guarda direto para o resumo (a fala agrupada que perdeu a vez, o Modo Foco)."""
    with _lock:
        data = _fila()
        _reter(data, cat, text, ctx, time.time())
        _save_fila(data)


def ultimo(prazo_s: float = 1800) -> Optional[dict[str, Any]]:
    """O último aviso que chegou ao senhor ("isso", "esse tipo de aviso")."""
    for r in reversed(_fila()["registro"]):
        if time.time() - r["ts"] > prazo_s:
            return None
        if r["acao"] in {"falar", "tela", "windows"}:
            return r
    return None


# ------------------------------------------------------------------ resumo
def retidos() -> list[dict[str, Any]]:
    return _fila()["retidos"]


_reservados: dict[str, float] = {}
RESERVA_S = 120  # tempo para uma entrega terminar; depois disso, outra tentativa pode pegar o aviso


def reservar(ctxs: Optional[set[str]] = None, itens: Optional[list[dict[str, Any]]] = None) -> list[dict[str, Any]]:
    """Separa avisos para entregar, sem tirar da fila (quem entrega chama concluir). ctxs: só os segurados por aquele
    contexto; os da regra "só no resumo" têm o contexto "regra" e esperam as 19h ou a pergunta do senhor."""
    with _lock:
        agora = time.time()
        out = [r for r in (retidos() if itens is None else itens)
               if (ctxs is None or r["ctx"] in ctxs) and agora - _reservados.get(r["id"], 0) > RESERVA_S]
        _reservados.update({r["id"]: agora for r in out})
        return out


def concluir(itens: list[dict[str, Any]], entregue: bool = True) -> None:
    """A entrega terminou: deu certo, sai da fila (fica em "entregues"); não deu, volta a esperar a próxima vez."""
    with _lock:
        ids = {r["id"]: r.get("vezes", 1) for r in itens}
        for i in ids:
            _reservados.pop(i, None)
        if not entregue or not ids:
            return
        data, agora = _fila(), time.time()
        data["entregues"] += [{**r, "entregue": agora} for r in itens]
        # se o mesmo aviso chegou de novo durante a entrega, ele continua na fila
        data["retidos"] = [r for r in data["retidos"] if ids.get(r["id"]) != r.get("vezes", 1)]
        data["cortados"] = 0
        _save_fila(data)


def pegar_retidos(ctxs: Optional[set[str]] = None) -> list[dict[str, Any]]:
    """Para quem devolve os avisos na própria resposta ao senhor: separa e já dá por entregues."""
    itens = reservar(ctxs)
    concluir(itens)
    return itens


def entregues_recentes(prazo_s: float = 12 * 3600) -> list[dict[str, Any]]:
    """O último resumo entregue."""
    itens = _fila()["entregues"]
    if not itens or time.time() - itens[-1]["entregue"] > prazo_s:
        return []
    return [r for r in itens if r["entregue"] == itens[-1]["entregue"]]


def venceu(r: dict[str, Any]) -> bool:
    return time.time() > float(r.get("vence") or 0)


def frase(itens: list[dict[str, Any]], cabeca: str = "Enquanto isso, guardei") -> str:
    """Resumo falado: até 3 avisos; o que já passou não é dito como se valesse, mas está no cartão."""
    if not itens:
        return ""
    vistos = [r for r in itens if r.get("avisado")]  # V9.6.3: já saiu pelo Windows na hora certa
    itens = [r for r in itens if not r.get("avisado")]
    if not itens:
        return "O que chegou eu avisei pelo Windows, e está na tela."
    n = len(itens)
    ordem = {"critica": 0, "alta": 1, "normal": 2, "baixa": 3}
    valem = sorted((r for r in itens if not venceu(r)), key=lambda r: ordem[info(r["cat"]).urgencia])
    passou = n - len(valem)
    partes = [f"{cabeca} 1 aviso:" if n == 1 and valem else f"{cabeca} {n} {'aviso' if n == 1 else 'avisos'}."]
    partes += [r["texto"] for r in valem[:3]]
    if len(valem) > 3:
        partes.append(f"E mais {len(valem) - 3} na tela.")
    cortados = int(_fila().get("cortados") or 0)
    if cortados:
        partes.append(f"A fila encheu, e {cortados} {'aviso mais antigo saiu' if cortados == 1 else 'avisos mais antigos saíram'} dela.")
    if passou:
        partes.append("1 já passou da hora e está na tela." if passou == 1 else f"{passou} já passaram da hora e estão na tela.")
    if vistos:
        partes.append("O que avisei pelo Windows também está na tela.")
    return " ".join(partes)


def cartao(itens: list[dict[str, Any]], origem: str = "") -> dict[str, Any]:
    rows = []
    for r in itens:
        vezes = f" ({r['vezes']} vezes)" if r.get("vezes", 1) > 1 else ""
        rows.append({"label": f"{datetime.fromtimestamp(r['ts']):%H:%M} · {info(r['cat']).rotulo}",
                     "value": f"{r['texto']}{vezes}{' (avisei pelo Windows)' if r.get('avisado') else ' (já passou)' if venceu(r) else ''}"})
    cortados = int(_fila().get("cortados") or 0)
    if cortados:
        rows.append({"label": "fila cheia", "value": f"{cortados} mais antigos saíram"})
    return {"type": "skill", "data": {"tag": "AVISOS QUE EU SEGUREI", "source": origem or f"{len(itens)} no total", "rows": rows}}


def prontos(agora: Optional[datetime] = None) -> list[dict[str, Any]]:
    """O que o serviço pode entregar sozinho agora. Só com o senhor livre: o que esperava um contexto sai quando ele
    acaba; o que tem regra "só no resumo" sai às 19h (ou no dia seguinte, se o PC estava desligado)."""
    itens = retidos()
    if not itens or contexto() != "livre":
        return []
    agora = agora or datetime.now()
    return [r for r in itens if r["ctx"] != "regra" or agora.hour >= HORA_RESUMO
            or agora.timestamp() - r.get("desde", r["ts"]) > 86400]


def hora_do_resumo(agora: Optional[datetime] = None) -> bool:
    return bool(prontos(agora))


# ------------------------------------------------------------------ sugestão de rebaixar (nunca muda nada sozinha)
def observar_reacoes(ultima_conversa_ts: float) -> None:
    """Aviso falado com o senhor no PC e sem nenhuma conversa nos 5 minutos seguintes = não teve reação. A presença é a
    da hora do aviso: antes valia a de agora, e um aviso dado com ele fora contava como ignorado quando voltava."""
    agora = time.time()
    with _lock:
        data = _fila()
        mudou = False
        for r in data["registro"]:
            if r["acao"] != "falar" or "reagiu" in r:
                continue
            if r["ts"] <= ultima_conversa_ts <= r["ts"] + REACAO_S:
                r["reagiu"], mudou = True, True
            elif agora - r["ts"] > REACAO_S:
                r["reagiu"], mudou = (False if r.get("presente") else None), True  # None: não estava, não conta
        if mudou:
            _save_fila(data)


NUNCA = 9e12  # "não sugere isso de novo": uma data que nunca chega


def sugestao_rebaixar() -> Optional[str]:
    """Categoria em que os últimos 5 avisos falados não tiveram reação, sem regra sua e não sugerida há 30 dias."""
    data, regras_ = _fila(), regras()
    feitas = data.get("sugeridas") or {}
    vistos: dict[str, list[bool]] = {}
    for r in reversed(data["registro"]):
        if r.get("reagiu") is not None:
            vistos.setdefault(r["cat"], []).append(r["reagiu"])
    for cat, reacoes in vistos.items():
        if (cat in CATEGORIAS and info(cat).urgencia in {"normal", "baixa"} and cat not in regras_ and cat != "sugestao"
                and len(reacoes) >= IGNORADOS_PARA_SUGERIR and not any(reacoes[:IGNORADOS_PARA_SUGERIR])
                and time.time() - float(feitas.get(cat) or 0) > SUGERIR_DE_NOVO_S):
            return cat
    return None


def nunca_sugerir(cat: str) -> str:
    """ "Não sugere isso de novo", sobre levar uma categoria para o resumo: a pergunta não volta."""
    with _lock:
        data = _fila()
        data["sugeridas"] = {**(data.get("sugeridas") or {}), cat: NUNCA}
        _save_fila(data)
    return f"Entendido, senhor. Não sugiro mais isso para os avisos de {info(cat).rotulo}."


def marcar_sugerida(cat: str) -> None:
    with _lock:
        data = _fila()
        data["sugeridas"] = {**(data.get("sugeridas") or {}), cat: time.time()}
        _save_fila(data)
