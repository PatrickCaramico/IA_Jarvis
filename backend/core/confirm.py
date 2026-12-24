"""Ações que esperam um "sim" do usuário (4.2): sugestão da rotina e organização de pasta.

`offer()` guarda a ação pendente (vale 3 minutos); o motor de conversa (core/turns.py) chama
`answer()` antes de qualquer outra coisa quando há algo pendente.
"""
from __future__ import annotations

import re
import time
from typing import Optional

from core import session

TTL_S = 180
YES = {"sim", "pode", "pode sim", "claro", "com certeza", "confirmo", "positivo", "manda", "faz", "pode fazer",
       "ativa", "abre", "pode abrir", "pode ativar", "pode mover", "move", "organiza", "isso", "ok", "beleza",
       "executa", "pode executar", "roda", "pode rodar", "salva", "pode salvar",  # V9.6.3: a prévia da rotina
       "pode mandar", "pode criar", "cria", "manda ver", "sim pode", "sim por favor", "pode apagar", "confirma"}
NO = {"nao", "agora nao", "hoje nao", "nao obrigado", "cancela", "cancelar", "deixa", "deixa pra la", "negativo"}
NEVER_RE = re.compile(r"\b(?:nunca|nao (?:me )?(?:sugira|sugere|pergunte|pergunta) (?:mais|(?:isso|isto) (?:de novo|nunca mais|outra vez))|pare de sugerir|para de sugerir)\b")


def offer(kind: str, data: dict) -> None:
    session.pending_action = {"kind": kind, "data": data, "expires": time.time() + TTL_S}


def pending() -> Optional[dict]:
    action = session.pending_action
    if action and time.time() > action["expires"]:
        session.pending_action = None
        return None
    return action


# V9.6.3 (modo família): a pergunta de um pedido liberado pelo rosto. O pedido acaba e a casa volta a ser visita, então o
# "sim" fica guardado aqui: só vale depois de conferir de novo o rosto de quem ouviu a pergunta.
_guardada: dict = {}


def guardar(pid: str) -> None:
    action = pending()
    _guardada.clear()
    if action:
        _guardada.update(acao=action, pid=pid)
        session.pending_action = None


def guardada() -> Optional[dict]:
    if _guardada and time.time() > _guardada["acao"]["expires"]:
        _guardada.clear()
    return dict(_guardada) or None


def esquecer_guardada() -> None:
    _guardada.clear()


def retomar(g: dict) -> None:
    session.pending_action = g["acao"]


def _da_fala() -> Optional[dict]:
    """A pergunta que a voz está fazendo agora (a do modo família já foi guardada quando a fala começa)."""
    return pending() or (guardada() or {}).get("acao")


def cancel(data: dict) -> None:
    """V9.6.3: a pergunta não chegou a ser falada, então o "sim" não pode ficar valendo (só mexe nesta oferta)."""
    if session.pending_action and session.pending_action["data"] is data:
        session.pending_action = None


def registrar(texto: str, antes: Optional[dict] = None) -> None:
    """V9.6.3: quem fez a oferta diz qual é a pergunta dela. `antes` é a pendência que já existia: só registra se a de
    agora nasceu depois. Antes valia a primeira fala com "?", que podia ser a de um aviso no meio do caminho."""
    action = session.pending_action
    if action and action is not antes and "?" in (texto or ""):
        if action.get("pergunta") != texto:
            for marca in ("dita", "vista", "outra", "cortada"):
                action.pop(marca, None)
        action["pergunta"] = texto


def falando(texto: str) -> None:
    """V9.6.3: uma fala começou. É a pergunta da oferta, ou OUTRA pergunta (e aí o "sim" pode ser para a outra)?"""
    action = _da_fala()
    if not action or "?" not in texto:
        return
    if action.get("pergunta") and action["pergunta"] in texto:
        action["dita"] = True
        action.pop("outra", None)
        action.pop("cortada", None)
    else:
        action["outra"] = True


def marcar_vista(texto: str) -> None:
    """V9.6.3 (Modo Gamer): a pergunta saiu sem voz, mas a central estava na frente: o senhor pôde ler."""
    action = _da_fala()
    if action and action.get("pergunta") and action["pergunta"] in texto:
        action["vista"] = True


def nao_saiu(texto: str) -> None:
    """V9.6.3: a voz falhou no meio da pergunta: ela não conta como dita."""
    action = _da_fala()
    if action and action.get("pergunta") and action["pergunta"] in texto:
        action.pop("dita", None)


def marcar_cortada(texto: str) -> None:
    """V9.6.3: a pergunta foi cortada no meio ("Jarvis"): o senhor pode não ter ouvido o que vai confirmar."""
    action = _da_fala()
    if action and action.get("pergunta") and action["pergunta"] in texto:
        action["cortada"] = True


CONF_SIM = 0.7
NAO_OUVI = "Não ouvi bem, então não confirmei nada, senhor. Chame meu nome e diga sim na mesma frase."
NAO_OUVI_BOTAO = "Não ouvi bem, então não confirmei nada, senhor. Fale de novo ou toque na resposta."
SEM_PERGUNTA = "Não sei a qual pergunta esse sim responde, então não confirmei nada, senhor. Faça o pedido de novo, por favor."


def _duvida(action: dict) -> Optional[str]:
    """O "sim" dito pela voz vale? Só ouvido por inteiro e para uma pergunta que foi falada inteira. Pelo teclado e pelos
    botões (o senhor leu a pergunta) não muda nada."""
    from modules import modo_gamer, palavra_jarvis, prefs

    voz = palavra_jarvis.VOZ.get() or {}
    if not palavra_jarvis.from_voice():
        # V9.6.3: falou pelo 🎙 ou pela tecla: a pergunta está na tela, mas um "sim" mal ouvido também não vale
        if voz and float(voz.get("conf") or 0.0) < CONF_SIM:
            action["expires"] = time.time() + TTL_S
            return f"{NAO_OUVI_BOTAO} {action.get('pergunta') or ''}".strip()
        return None
    # V9.6.3: no Modo Gamer o jogo cobre a tela: a pergunta só conta se foi falada, ou se a central estava na frente
    # (antes, um "sim" no meio da partida confirmava algo que o senhor não tinha ouvido nem lido)
    gamer = modo_gamer.ligado()
    calado = prefs.is_silent_mode() and not gamer
    if not action.get("pergunta"):
        return SEM_PERGUNTA
    cortada, outra = action.get("cortada", False), action.get("outra", False)
    nao_dita = not action.get("dita") and not (gamer and action.get("vista")) and not calado  # no silencioso, a pergunta foi lida na tela
    if cortada or outra or nao_dita:
        action["expires"] = time.time() + TTL_S
        if calado:  # a pergunta repetida não será falada: a tela já vale
            action.pop("cortada", None)
            action.pop("outra", None)
        inicio = "O senhor me interrompeu antes do fim, então não confirmei nada." if cortada else "Só para ter certeza, senhor."
        return f"{inicio} {action['pergunta']}"
    # sem a confiança (ou zero) ninguém sabe se foi "sim": antes a falta dela valia como certeza
    if float(voz.get("conf") or 0.0) < CONF_SIM or (voz.get("som") and not voz.get("nome")):
        action["expires"] = time.time() + TTL_S
        return f"{NAO_OUVI} {action['pergunta']}"  # palavra mal ouvida, ou um "sim" solto com som saindo da caixa (pode ser o vídeo)
    return None


async def answer(norm: str) -> Optional[str]:
    """`norm` normalizado (sem acentos). Devolve a resposta se a frase respondeu à pendência."""
    action = pending()
    if not action:
        return None
    kind, data = action["kind"], action["data"]
    if NEVER_RE.search(norm) and kind == "routine":
        from modules import routine

        session.pending_action = None
        routine.dismiss(data["key"], forever=True)
        return "Entendido, senhor. Não vou mais sugerir isso. Dá para reativar em Configurações, na aba Automação."
    if NEVER_RE.search(norm) and kind == "skill" and data.get("proativo"):
        # V9.6.2: "para de sugerir isso" numa sugestão da memória proativa vale para sempre (aquele tipo de sugestão)
        from modules import perfil_vivo

        session.pending_action = None
        perfil_vivo.never(data["proativo"])
        return ("Entendido, senhor. Não sugiro mais isso. Para voltar, diga pode voltar a sugerir, "
                "ou use Configurações, O que eu sei de você.")
    if data.get("rotina_sugerida") and (norm in NO or NEVER_RE.search(norm)):  # V9.6.3: a recusa é lembrada
        from modules import rotinas_sugeridas

        session.pending_action = None
        return rotinas_sugeridas.recusar(data["rotina_sugerida"], sempre=bool(NEVER_RE.search(norm)))
    if NEVER_RE.search(norm) and data.get("origin") == "atencao":  # V9.6.3: rebaixar uma categoria de aviso
        from modules import atencao

        session.pending_action = None
        return atencao.nunca_sugerir(str((data.get("args") or {}).get("categoria") or ""))
    if data.get("ingles") and norm in NO:  # V9.6.3: "hoje não" ao desafio de inglês: não pergunta de novo no dia
        from modules import ingles

        session.pending_action = None
        return ingles.adiar()
    if data.get("saude") and norm in NO:  # V9.6.3: "não" às perguntas do diário de saúde
        from skills import diario_saude

        session.pending_action = None
        return await diario_saude.recusar(data["saude"], norm)
    if norm in NO:
        session.pending_action = None
        if kind == "mission":  # V9.6.2: "não" a um passo da Missão (pula o opcional ou para a missão)
            from core.missions import runner

            return await runner.on_no(data)
        if kind == "routine":
            from modules import routine

            routine.dismiss(data["key"])
            return "Tudo bem, senhor. Não pergunto isso de novo por um bom tempo."
        return "Certo, senhor. Não mexi em nada."
    if norm in YES:
        duvida = _duvida(action)
        if duvida:
            return duvida
        session.pending_action = None
        if kind == "routine":
            from modules import routine

            return await routine.execute(data)
        if kind == "organize":
            import asyncio

            from modules import files

            return await asyncio.to_thread(files.apply_plan, data)
        # V4.5: arquivos (lixeira, mover, criar pasta) e WhatsApp, sempre depois do "sim"
        if kind in {"file_trash", "file_move", "file_mkdir"}:
            import asyncio

            from modules import files

            if kind == "file_trash":
                return await asyncio.to_thread(files.send_to_trash, data["path"])
            if kind == "file_move":
                return await asyncio.to_thread(files.move_to, data["path"], data["folder"])
            return await asyncio.to_thread(files.make_folder, data["path"])
        if kind == "skill":  # V8.11: ação crítica de uma Skill (o executor roda já com o "sim")
            from core.skills import executor

            return await executor.run_confirmed(data)
        if kind == "mission":  # V9.6.2: "sim" a um passo da Missão: roda já confirmado e a missão segue
            from core.missions import runner

            return await runner.on_yes(data)
        if kind == "whatsapp":
            from modules import whatsapp

            return whatsapp.open_chat(data)
    return None
