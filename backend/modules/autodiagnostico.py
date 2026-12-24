"""V9.6.3: o JARVIS se cuidando. Verifica as próprias peças e diz, em português simples, o que está fora e o que fazer.

Junta o que já existia espalhado: a saúde (modules/saude.py: quedas, subida, rapidez), o 🩺 DIAGNÓSTICO da tela
(modules/health_check.py) e o guardião dos dados. O registro de falhas fica no mesmo data/saude.json.

Regras: o que não deu para verificar é "não consegui verificar", nunca "tudo certo"; causa só quando o erro diz qual é;
nenhum texto de erro, chave ou conteúdo do senhor entra no resultado. Nas rodadas automáticas, o microfone não é aberto
(só se lê se ele está no mudo) e a IA não é chamada (vale o último uso de verdade).
"""
from __future__ import annotations

import asyncio
import logging
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from modules import rota_ia, saude, servicos

log = logging.getLogger("jarvis.autodiagnostico")

OK, ATENCAO, FORA, NAO_SEI = "ok", "atencao", "fora", "nao_sei"
PRAZO_S = 10
USO_RECENTE_S = 600       # a IA e a voz usadas há menos que isso não são testadas de novo
FILA_PRESA_S = 20 * 60
LENTO_S = 6.0
BACKUP_VELHO_H = 50
REAVISO_H = 24
MANTER_DIAS = 30
ESSENCIAIS = {"internet", "ia", "voz", "microfone", "saida", "dados", "historico"}
OUTRO_AVISA = {"disco", "backup", "versao", "lentidao", "peso"}  # o guardião dos dados, a atualização e o vigia do sistema já avisam destes
PELA_INTERNET = {"ia", "voz", "nuvem", "agenda", "spotify", "versao"}


def item(ident: str, nome: str, status: str, detalhe: str, acao: str = "", **mais: Any) -> dict[str, Any]:
    return {"id": ident, "nome": nome, "status": status, "detalhe": detalhe, "acao": acao if status != OK else "", **mais}


def sem_uso(ident: str, nome: str, detalhe: str) -> dict[str, Any]:
    """Ninguém usou a peça há pouco e esta rodada não a testou. Não é "ok": antes, isso fechava uma falha aberta como se
    a peça tivesse voltado. Também não é problema, então não entra na fala do "como você está?"."""
    return item(ident, nome, NAO_SEI, detalhe, sem_uso=True)


def _s(v: float) -> str:
    return f"{v:.1f}".replace(".", ",") + " s"


# ------------------------------------------------------------------ as verificações (ativo = o senhor pediu)
async def ver_internet(ativo: bool) -> dict:
    from modules import health_check

    r = await asyncio.to_thread(health_check.check_internet)
    if r["status"] == health_check.FAIL:
        return item("internet", "Internet", FORA, "sem conexão", "Confira o Wi-Fi ou o cabo do PC.")
    if r["status"] == health_check.WARN:
        return item("internet", "Internet", ATENCAO, "está lenta", "Isso atrasa a IA e a voz.")
    return item("internet", "Internet", OK, f"conectada ({r['ms']} ms)")


async def ver_ia(ativo: bool) -> dict:
    from services import llm_orchestrator

    if not any(llm_orchestrator.provider_keys().values()):
        return item("ia", "Inteligência artificial", FORA, "nenhuma IA conectada", "Conecte uma em Configurações, Cérebro.")
    if rota_ia.claude_recusado():  # V9.6.3
        return item("ia", "Inteligência artificial", ATENCAO, "o Claude recusou a chave: o modo caprichado e os pedidos pessoais ficam "
                    "sem ele; os outros pedidos seguem na rota rápida", "Troque a chave do Claude em Configurações, Cérebro.")
    uso = servicos.ultimo("ia", USO_RECENTE_S)
    if ativo and not (uso and uso["funcionou"]):
        try:
            if not await asyncio.wait_for(asyncio.to_thread(llm_orchestrator.ask_text, "Responda só com a palavra OK."), PRAZO_S - 1):
                return item("ia", "Inteligência artificial", ATENCAO, "respondeu vazio", "Tente de novo daqui a pouco.")
            return item("ia", "Inteligência artificial", OK, "respondeu agora")
        except Exception as exc:  # noqa: BLE001 - a resposta é "está fora", com o motivo só se o erro disser
            motivo, acao = servicos.classificar(exc)
            return item("ia", "Inteligência artificial", FORA, motivo or "não respondeu, e não sei o motivo", acao)
    if not uso:
        return sem_uso("ia", "Inteligência artificial", "sem uso recente; não testei agora")
    if uso["funcionou"]:
        return item("ia", "Inteligência artificial", OK, f"respondeu há {max(1, round(uso['ha_s'] / 60))} min")
    return item("ia", "Inteligência artificial", FORA, uso["motivo"] or "falhou no último pedido, e não sei o motivo", uso["acao"])


async def _testar_voz() -> None:
    """Gera um áudio curto sem tocar. Quem gera (tts) anota se deu certo."""
    from modules import tts

    with tempfile.TemporaryDirectory(prefix="jarvis_diag_") as pasta:
        try:
            await asyncio.wait_for(tts._synthesize_remote("Teste da voz.", str(Path(pasta) / "voz.mp3"), "+0%"),  # noqa: SLF001
                                   PRAZO_S - 1)
        except Exception as exc:  # noqa: BLE001 - o motivo já foi anotado; a resposta sai de servicos.ultimo
            log.info("Autodiagnóstico: a voz principal não respondeu (%s)", type(exc).__name__)


async def ver_voz(ativo: bool) -> dict:
    uso = servicos.ultimo("voz", USO_RECENTE_S)
    if ativo and not (uso and uso["funcionou"]):  # falhou há pouco: pode já ter voltado
        await _testar_voz()
        uso = servicos.ultimo("voz", USO_RECENTE_S)
    if not uso:
        return sem_uso("voz", "Voz", "sem uso recente; não testei agora")
    if uso["funcionou"]:
        return item("voz", "Voz", OK, "funcionando")
    return item("voz", "Voz", ATENCAO, "a voz principal falhou" + (f": {uso['motivo']}" if uso["motivo"] else ", e não sei o motivo")
                + "; falo com a voz reserva do Windows", uso["acao"])


async def ver_escuta(ativo: bool) -> dict:
    """V9.6.3: o que o ouvido está fazendo com o microfone e quanto pesa. Só o que ele mediu."""
    from modules import microfone

    s = microfone.situacao()
    if s["estado"] == "erro":
        return item("escuta", "Escuta do JARVIS", FORA, f"com erro: {s['motivo']}", s["acao"])
    texto = {"desligado": "microfone desligado, como o senhor deixou", "espera": "em espera, só pelo nome “Jarvis”",
             "ouvindo": "ouvindo um pedido", "pausado": f"espera pausada {s['motivo']}"}[s["estado"]]
    if s["peso"] is not None and s["estado"] != "desligado":
        texto += f"; usa {s['peso']:.0f}% de um núcleo do processador"
    if s["pesado"]:
        return item("escuta", "Escuta do JARVIS", ATENCAO, texto + ", o que é pesado", "Se incomodar, desligue a espera e use o botão.")
    if not s["ouvido"]:
        return item("escuta", "Escuta do JARVIS", ATENCAO, "microfone desligado, e o ouvido não está rodando: o botão de falar não vai funcionar",
                    microfone.MOTIVOS["parado"][1])
    return item("escuta", "Escuta do JARVIS", OK, texto)


async def ver_tarefas(ativo: bool) -> dict:
    """V9.6.3: as tarefas de fundo, cada uma com o seu supervisor (modules/recuperacao.py)."""
    from modules import recuperacao

    e = recuperacao.estado()
    if e["parada"]:
        return item("tarefas", "Tarefas de fundo", FORA, "travou: " + ", ".join(e["parada"]) + "; o resto funciona", "Diga: reinicia o JARVIS.")
    fora = [f"religando {n}" for n in e["religando"]] + [f"{n} em pausa por peso" for n in e["descansando"]]
    if fora:
        return item("tarefas", "Tarefas de fundo", ATENCAO, "; ".join(fora), "Eu mesmo estou cuidando disso.")
    return item("tarefas", "Tarefas de fundo", OK, f"{len(e['ok'])} funcionando") if e["ok"] else sem_uso("tarefas", "Tarefas de fundo", "ainda não ligaram")


async def ver_som(ativo: bool) -> list[dict]:
    from modules import audio_sonda, prefs

    r = await asyncio.to_thread(audio_sonda.rodar, "estado", prefs.get_all().get("voice_input_device") or "", PRAZO_S - 1)
    if r.get("erro"):
        raise RuntimeError(r["erro"])
    out = []
    for ident, nome, qual in (("microfone", "Microfone", r.get("microfone")), ("saida", "Saída de som", r.get("saida"))):
        if qual is None:
            out.append(item(ident, nome, FORA, "nenhum aparelho encontrado", "Confira se ele está ligado no PC."))
        elif "erro" in qual:
            out.append(item(ident, nome, NAO_SEI, "o Windows não respondeu sobre ele"))
        elif qual["mudo"]:
            out.append(item(ident, nome, ATENCAO, "está no mudo no Windows",
                            "Diga: tira o microfone do mudo." if ident == "microfone" else "Tire do mudo no ícone de som.", mudo=True))
        elif qual["volume"] <= 5:
            out.append(item(ident, nome, ATENCAO, f"está com o volume em {qual['volume']}%", "Aumente o volume no Windows."))
        else:
            out.append(item(ident, nome, OK, f"ligado, volume em {qual['volume']}%"))
    return out


async def ver_nuvem(ativo: bool) -> Optional[dict]:
    from modules import cloud_sync

    if not cloud_sync.enabled():
        return None  # não usa: não é problema
    erro = cloud_sync.STATE.get("last_error")
    if erro:
        motivo, acao = servicos.classificar(erro)
        return item("nuvem", "Modo nuvem", FORA, motivo or "a última sincronização falhou, e não sei o motivo", acao)
    if not cloud_sync.STATE.get("last_ok"):
        return sem_uso("nuvem", "Modo nuvem", "ainda não sincronizou desde que liguei")
    return item("nuvem", "Modo nuvem", OK, f"sincronizado às {str(cloud_sync.STATE['last_ok'])[-5:]}")


async def ver_agenda(ativo: bool) -> Optional[dict]:
    from modules import calendar_hub

    if not calendar_hub.connected():
        return None
    try:
        await asyncio.to_thread(calendar_hub.upcoming_events, 1, 1)
    except Exception as exc:  # noqa: BLE001
        motivo, acao = servicos.classificar(exc)
        return item("agenda", "Agenda", FORA, motivo or "não respondeu, e não sei o motivo", acao)
    return item("agenda", "Agenda", OK, "respondendo")


async def ver_spotify(ativo: bool) -> Optional[dict]:
    from modules import spotify

    if not spotify.configured():
        return None
    if await asyncio.to_thread(spotify.auth_lost):
        return item("spotify", "Spotify", FORA, "a conexão com a conta caiu", "Conecte de novo na janela do Spotify.")
    return item("spotify", "Spotify", OK, "conta conectada") if spotify.connected() else None


async def ver_disco(ativo: bool) -> dict:
    from skills import guardiao_dados as g

    livre, pct = await asyncio.to_thread(g.disco_sistema)
    if pct < g.DISCO_MIN_PCT or livre < g.DISCO_MIN_GB:
        return item("disco", "Espaço em disco", ATENCAO, f"só {livre:.0f} GB livres", "Pergunte: o que está ocupando o disco?")
    return item("disco", "Espaço em disco", OK, f"{livre:.0f} GB livres")


async def ver_backup(ativo: bool) -> dict:
    from skills import guardiao_dados as g

    data = await asyncio.to_thread(g._load)  # noqa: SLF001
    ultimo = data.get("ultimo") or data.get("ultimo_auto")
    if data.get("falhou_em") == datetime.now().date().isoformat():
        return item("backup", "Backup", ATENCAO, "o de hoje falhou", "Diga: faz um backup agora.")
    if not ultimo:
        return item("backup", "Backup", ATENCAO, "nenhum feito ainda", "Diga: faz um backup agora.")
    horas = (datetime.now() - datetime.fromisoformat(ultimo)).total_seconds() / 3600
    if horas > BACKUP_VELHO_H:
        return item("backup", "Backup", ATENCAO, f"o último tem {round(horas / 24)} dias", "Diga: faz um backup agora.")
    return item("backup", "Backup", OK, f"feito há {round(horas)} h")


async def ver_dados(ativo: bool) -> dict:
    from modules import health_check

    r = await asyncio.to_thread(health_check.check_data)
    if r["status"] == health_check.FAIL:
        nomes = r["arquivos"]
        mais = f" e mais {len(nomes) - 2}" if len(nomes) > 2 else ""
        lista = (", " if mais else " e ").join(nomes[:2]) + mais
        return item("dados", "Arquivos de dados", FORA, f"{'danificado' if len(nomes) == 1 else 'danificados'}: {lista}", "Os backups têm uma cópia boa.")
    return item("dados", "Arquivos de dados", OK, "íntegros")


async def ver_historico(ativo: bool) -> dict:
    uso = servicos.ultimo("historico", 7 * 86400)
    if uso and not uso["funcionou"]:
        return item("historico", "Histórico de ações", FORA,
                    "a última ação não foi gravada" + (f": {uso['motivo']}" if uso["motivo"] else ", e não sei o motivo"), uso["acao"])
    if not uso:
        return sem_uso("historico", "Histórico de ações", "sem ação nova desde que liguei")
    return item("historico", "Histórico de ações", OK, "gravando")


_fila = {"desde": 0.0}


async def ver_avisos(ativo: bool) -> dict:
    """Presa = há aviso pronto para entregar, com o senhor livre, e ele não sai."""
    from modules import access, atencao

    prontos = await asyncio.to_thread(atencao.prontos)
    if not prontos or access.is_restricted():
        _fila["desde"] = 0.0
    elif not _fila["desde"]:
        _fila["desde"] = time.time()
    if _fila["desde"] and time.time() - _fila["desde"] > FILA_PRESA_S:
        return item("avisos", "Fila de avisos", ATENCAO, f"{len(prontos)} avisos prontos que não saíram",
                    "Pergunte: o que você segurou para mim?")
    return item("avisos", "Fila de avisos", OK, "andando")


CAMERA_PESADA_S = 180  # 3 min de câmera numa hora
CAMERA_LENTA_S = 4.0


async def ver_seguranca(ativo: bool) -> Optional[dict]:
    """V9.6.3: quanto o vigia da câmera trabalhou na última hora, e por quê."""
    from modules import espera_rosto, prefs
    from skills import seguranca

    if not (await asyncio.to_thread(prefs.get_all)).get("camera_guard_enabled"):
        return None
    olhadas = [o for o in list(seguranca._guard.olhadas) if time.time() - o[0] < 3600]  # noqa: SLF001
    falhas = [em for em in list(seguranca._guard.falhas) if time.time() - em < 3600]  # noqa: SLF001
    tempos = [o[1] for o in olhadas]
    if falhas and (not olhadas or falhas[-1] > olhadas[-1][0]):
        return item("seguranca", "Vigia da câmera", ATENCAO,
                    f"a câmera não respondeu na última olhada, às {time.strftime('%H:%M', time.localtime(falhas[-1]))}",
                    "Veja se ela está ligada e se outro programa não a está usando.")
    if espera_rosto.sem_leitura():
        return item("seguranca", "Vigia da câmera", ATENCAO,
                    "não consigo ver se há alguém mexendo no PC, então olho pela câmera mais do que precisava",
                    "Reinicie o JARVIS; se continuar, me conte.")
    if not tempos:
        return item("seguranca", "Vigia da câmera", OK, "não precisou olhar na última hora")
    total, media = sum(tempos), sum(tempos) / len(tempos)
    vezes = f"olhou {len(tempos)} {'vez' if len(tempos) == 1 else 'vezes'} na última hora"
    if media >= CAMERA_LENTA_S:
        return item("seguranca", "Vigia da câmera", ATENCAO, f"{vezes}, e a câmera está demorando {_s(media)} para responder",
                    "Não sei o motivo. Vale ver se outro programa está usando a câmera.")
    if total >= CAMERA_PESADA_S:
        travada = sum(1 for o in olhadas if o[2]) * 2 > len(olhadas)
        return item("seguranca", "Vigia da câmera", ATENCAO,
                    f"{vezes}, quase sempre com a central {'travada e o PC em uso' if travada else 'aberta'}",
                    "Se pesar, desligue o vigia em Configurações, Bloqueio.")
    return item("seguranca", "Vigia da câmera", OK, f"{vezes}, {_s(media)} cada")


async def ver_lentidao(ativo: bool) -> Optional[dict]:
    from core import turn_timing

    t = turn_timing.ultimo()
    if not t:
        return None
    total = saude.turn_total(t)
    if total >= LENTO_S:
        return item("lentidao", "Última resposta", ATENCAO, f"levou {_s(total)}", "Pergunte: por que você demorou para responder?")
    return item("lentidao", "Última resposta", OK, f"levou {_s(total)}")


PESO_ALTO = 15.0


async def ver_peso(ativo: bool) -> list[dict]:
    """V9.6.3: o que pesa no JARVIS, separado do resto do PC, e a comparação com os dias anteriores. Só o que foi medido."""
    from modules import consumo

    m = consumo.ULTIMA["m"] if time.time() - consumo.ULTIMA["em"] < 60 else None
    if ativo and (m is None or m.get("degradado")):
        m = await asyncio.to_thread(consumo.agora_mesmo)
    aviso = []
    if consumo.degradada():
        desde = datetime.fromtimestamp(consumo.FALHA["desde"]).strftime("%d/%m às %H:%M")
        causa, resolver = consumo.por_que_parcial()
        # a medida pedida agora vem por outro caminho, completa: dizer "só o total" ao lado dela era falso
        resto = "o vigia só vê o total; a medida desta conferência é completa" if m and not m.get("degradado") and ativo else "só o total"
        aviso = [item("medidor", "Medidor de peso", ATENCAO, f"medição parcial desde {desde}: {causa}, {resto}", resolver)]
    if m is None:
        return [sem_uso("peso", "Peso do JARVIS", "ainda não medi"), *aviso]
    if m.get("degradado"):
        total = item("peso_pc", "Processador do PC", NAO_SEI, "não consegui medir agora") if m["pc"] is None else \
            item("peso_pc", "Processador do PC", OK, f"processador em {m['pc']:.0f}%")
        return [item("peso", "Peso do JARVIS", NAO_SEI, "não consegui medir agora"), total, *aviso]
    partes = sorted(m["partes"].items(), key=lambda x: -x[1])[:3]
    texto = f"{consumo.pct(m['jarvis'])} do processador"
    if partes:
        texto += " (" + ", ".join(f"{consumo.PARTES[k]} {consumo.pct(v)}" for k, v in partes if v >= 0.1) + ")" if partes[0][1] >= 0.1 else ""
    alto = m["jarvis"] >= PESO_ALTO
    out = [item("peso", "Peso do JARVIS", ATENCAO if alto else OK, texto, f"{consumo.acao_para(consumo.parte_principal(m['partes']))}, se incomodar."), *aviso]
    prog = m["programas"][0] if m["programas"] else None
    resto = f"processador em {m['pc']:.0f}%"
    if prog and prog["cpu"] >= 5:
        resto += f"; fora do JARVIS, quem mais usa é {consumo.rotulo(prog['name'])}, com {consumo.pct(prog['cpu'])}"
    d = await asyncio.to_thread(consumo.ler)
    picos = len(consumo.resumo_dos_picos(d, dias=1))
    if picos:
        resto += f"; {picos} pico{'s' if picos > 1 else ''} nas últimas 24 horas"
    out.append(item("peso_pc", "Processador do PC", OK, resto))
    medias = [(consumo.SITUACOES[s], consumo.media(d, s)) for s in consumo.SITUACOES]
    texto = "; ".join(f"{nome.lower()} {consumo.pct(x['jarvis'])}" for nome, x in medias if x and x["n"] >= 20)
    if texto:
        out.append(item("peso_medio", "Peso médio do JARVIS", OK, texto))
    return out


async def ver_versao(ativo: bool) -> dict:
    from modules import self_update

    r = await asyncio.to_thread(self_update.check)
    if r.get("available"):
        return item("versao", "Versão", ATENCAO, "há uma atualização disponível", "Use o botão ATUALIZAR da central.")
    if r.get("message"):  # sem internet ou sem Git: não sei se há versão nova
        return item("versao", "Versão", NAO_SEI, f"{r['current']}; não consegui conferir se há outra")
    return item("versao", "Versão", OK, f"{r['current']}, a mais nova")


VERIFICACOES: tuple[tuple[str, str, Callable[[bool], Awaitable[Any]]], ...] = (
    ("internet", "Internet", ver_internet), ("ia", "Inteligência artificial", ver_ia), ("voz", "Voz", ver_voz),
    ("escuta", "Escuta do JARVIS", ver_escuta), ("som", "Microfone e saída de som", ver_som), ("lentidao", "Última resposta", ver_lentidao), ("peso", "Peso do JARVIS", ver_peso), ("tarefas", "Tarefas de fundo", ver_tarefas),
    ("agenda", "Agenda", ver_agenda), ("spotify", "Spotify", ver_spotify), ("nuvem", "Modo nuvem", ver_nuvem),
    ("avisos", "Fila de avisos", ver_avisos), ("seguranca", "Vigia da câmera", ver_seguranca), ("historico", "Histórico de ações", ver_historico),
    ("dados", "Arquivos de dados", ver_dados), ("backup", "Backup", ver_backup), ("disco", "Espaço em disco", ver_disco),
    ("versao", "Versão", ver_versao),
)
ULTIMA: dict[str, Any] = {"em": "", "itens": []}


async def _uma(ident: str, nome: str, fn: Callable, ativo: bool) -> list[dict]:
    try:
        r = await asyncio.wait_for(fn(ativo), PRAZO_S)
    except Exception:  # noqa: BLE001 - uma peça que não responde não esconde as outras, e não passa por "ok"
        log.warning("Autodiagnóstico: não consegui verificar %s", ident, exc_info=True)
        return [item(ident, nome, NAO_SEI, "não consegui verificar")]
    return r if isinstance(r, list) else [r] if r else []


async def verificar(ativo: bool = False) -> list[dict]:
    listas = await asyncio.gather(*(_uma(i, n, f, ativo) for i, n, f in VERIFICACOES))
    itens = [x for lista in listas for x in lista]
    if any(x["id"] == "internet" and x["status"] == FORA for x in itens):
        for x in itens:  # um problema só: o resto é consequência
            if x["id"] in PELA_INTERNET and x["status"] in (FORA, ATENCAO, NAO_SEI):
                x["por_causa"] = "internet"
    ULTIMA.update(em=datetime.now().isoformat(timespec="seconds"), itens=itens)
    return itens


def problemas(itens: list[dict]) -> list[dict]:
    """Primeiro o que é essencial e está fora. Sem as consequências de outro problema."""
    p = [x for x in itens if x["status"] in (FORA, ATENCAO) and not x.get("por_causa")]
    return sorted(p, key=lambda x: (x["status"] != FORA, x["id"] not in ESSENCIAIS))


# ------------------------------------------------------------------ registro de falhas (data/saude.json)
def registrar(itens: list[dict], agora: Optional[datetime] = None) -> list[dict]:
    """Abre, continua ou fecha as falhas. Devolve as que merecem aviso: vistas em duas rodadas (uma piscada da internet não
    conta) e sem aviso da mesma peça nas últimas 24 h; se continua quebrada depois disso, avisa de novo. Quem entrega o
    aviso chama marcar_avisado(): antes, a falha já saía daqui como avisada, mesmo que ninguém tivesse sido avisado."""
    agora = agora or datetime.now()
    iso = agora.isoformat(timespec="seconds")
    data = saude._load()  # noqa: SLF001
    data.setdefault("falhas_desde", iso)
    falhas = [f for f in data.get("falhas") or [] if f.get("ultimo", "") >= (agora - timedelta(days=MANTER_DIAS)).isoformat()]
    abertas = {f["id"]: f for f in falhas if not f.get("fim")}
    ruins = {x["id"]: x for x in problemas(itens)}
    novas = []
    for ident, x in ruins.items():
        f = abertas.get(ident)
        if not f:
            f = {"id": ident, "nome": x["nome"], "inicio": iso, "vezes": 0, "avisado": ""}
            falhas.append(f)
        f.update(ultimo=iso, vezes=f["vezes"] + 1, status=x["status"], detalhe=x["detalhe"], acao=x["acao"])
        if f["vezes"] < 2 or ident in OUTRO_AVISA:
            continue
        ultimo_aviso = max(o.get("avisado", "") for o in falhas if o["id"] == ident)
        if ultimo_aviso <= (agora - timedelta(hours=REAVISO_H)).isoformat(timespec="seconds"):
            novas.append(f)
    # só fecha o que foi visto funcionando: "não consegui verificar" não é conserto
    for x in itens:
        if x["status"] == OK and x["id"] in abertas:
            abertas[x["id"]]["fim"] = iso
    data["falhas"] = falhas[-300:]
    saude._save(data)  # noqa: SLF001
    return [dict(f) for f in novas]


def marcar_avisado(ids: set[str], agora: Optional[datetime] = None) -> None:
    """Depois que o aviso saiu (falado, na tela ou guardado para o resumo)."""
    data = saude._load()  # noqa: SLF001
    for f in data.get("falhas") or []:
        if f["id"] in ids and not f.get("fim"):
            f["avisado"] = (agora or datetime.now()).isoformat(timespec="seconds")
    saude._save(data)  # noqa: SLF001


def falhas(dias: int = 7, agora: Optional[datetime] = None) -> tuple[list[dict], str]:
    """(falhas da janela, da mais nova para a mais antiga; desde quando existe o registro)."""
    data = saude._load()  # noqa: SLF001
    corte = ((agora or datetime.now()) - timedelta(days=dias)).isoformat()
    return ([f for f in reversed(data.get("falhas") or []) if f.get("ultimo", "") >= corte or not f.get("fim")],
            data.get("falhas_desde", ""))


def aviso(novas: list[dict]) -> str:
    if len(novas) == 1:
        f = novas[0]
        return f"Senhor, {f['nome'].lower()}: {f['detalhe']}. {f['acao']}".strip()
    nomes = [f["nome"].lower() for f in novas]
    return f"Senhor, {len(novas)} coisas pedem atenção: {', '.join(nomes[:-1])} e {nomes[-1]}. Pergunte como eu estou para os detalhes."


# ------------------------------------------------------------------ falas
def fala_offline(itens: list[dict]) -> str:
    """Com algo essencial fora: o que continua e o que não."""
    fora = {x["id"] for x in itens if x["status"] == FORA}
    if "internet" in fora:
        return (" Sem internet, continuam timer, volume, música do PC (tocar, pausar, trocar), HUD, foco, lembretes e notas, "
                "com a voz do Windows. Ficam fora a IA, as pesquisas, o clima e o catálogo do Spotify.")
    if "ia" in fora:
        return " Sem a IA, continuam os comandos prontos, timers, lembretes, notas e agenda. Ficam fora conversa, resumos e pesquisas."
    return ""


def fala_geral(itens: list[dict], historico: str, nivel: str) -> str:
    """historico = a frase da saúde da semana (ligou sozinho, quedas, rapidez), que já existia."""
    p = problemas(itens)
    cegos = [x["nome"].lower() for x in itens if x["status"] == NAO_SEI and not x.get("por_causa") and not x.get("sem_uso")]
    nao_vi = f" Não consegui verificar: {', '.join(cegos)}." if cegos else ""
    if not p:
        return historico + nao_vi
    lead = "Há um problema, senhor." if p[0]["status"] == FORA or nivel == "problema" else "Quase tudo em ordem, senhor."
    lista = "; ".join(f"{x['nome']}: {x['detalhe']}" for x in p[:3])
    mais = f" E mais {len(p) - 3} na tela." if len(p) > 3 else ""
    return f"{lead} {lista}. {p[0]['acao']}".strip() + mais + fala_offline(itens) + nao_vi


def fala_ultima_resposta(t: Optional[dict]) -> str:
    """Por que a última resposta demorou, pelas etapas medidas. Sem uma etapa que explique, diz que não sabe."""
    if not t:
        return ""
    total = saude.turn_total(t)
    if total < LENTO_S / 2:
        return f"A última resposta levou {_s(total)}, senhor, dentro do normal."
    if t.get("avisou"):
        return fala_ultima_resposta({k: v for k, v in t.items() if k != "avisou"}) + " Passou do prazo, e eu pedi um momento."
    etapas = saude.turn_stages(t)
    pior = max(etapas, key=etapas.get)
    if etapas[pior] >= total / 2:
        return f"A última resposta levou {_s(total)}, senhor: {_s(etapas[pior])} foram para {saude.STAGE_NAMES[pior].replace('a IA', 'a IA responder')}."
    partes = ", ".join(f"{saude.STAGE_NAMES[k]} {_s(v)}" for k, v in etapas.items())
    return f"A última resposta levou {_s(total)}, senhor, e não sei apontar um culpado. O que medi: {partes}."


def _dia(iso: str, agora: datetime) -> str:
    t = datetime.fromisoformat(iso)
    dias = (agora.date() - t.date()).days
    return f"{'hoje' if dias == 0 else 'ontem' if dias == 1 else f'há {dias} dias'} às {t:%H:%M}"


def duracao(f: dict) -> str:
    if not f.get("fim"):
        return "ainda não voltou"
    m = round((datetime.fromisoformat(f["fim"]) - datetime.fromisoformat(f["inicio"])).total_seconds() / 60)
    return f"voltou em {m} min" if m < 120 else f"voltou em {round(m / 60)} h"


def fala_semana(lista: list[dict], desde: str, quedas: int, agora: Optional[datetime] = None) -> str:
    agora = agora or datetime.now()
    novo = ""
    if desde and agora - datetime.fromisoformat(desde) < timedelta(days=6):
        d = datetime.fromisoformat(desde)
        novo = f" Só guardo esse registro desde {d.day}/{d.month:02d}."
    caiu = f"Caí {'uma vez' if quedas == 1 else f'{quedas} vezes'}. " if quedas else ""
    if not lista:
        return (f"{caiu}Fora isso, não registrei nada quebrado nos últimos 7 dias, senhor." if quedas else
                "Não registrei nada quebrado nos últimos 7 dias, senhor.") + novo
    conta: dict[str, int] = {}
    for f in lista:
        conta[f["nome"]] = conta.get(f["nome"], 0) + 1
    partes = [f"{n} ({q} {'vez' if q == 1 else 'vezes'})" for n, q in sorted(conta.items(), key=lambda x: -x[1])[:3]]
    u = lista[0]
    return (f"Nos últimos 7 dias, senhor: {', '.join(partes)}. {caiu}A mais recente, {_dia(u['inicio'], agora)}: {u['nome'].lower()}, "
            f"{u['detalhe']}; {duracao(u)}.{novo}")


def fala_ultimo_erro(erro: Optional[dict], itens: list[dict], agora: Optional[datetime] = None) -> str:
    """erro = o último do registro de eventos. O título e o detalhe só servem para achar o motivo e nunca são falados:
    podem ter caminho, nome de arquivo ou pedaço de conversa."""
    if not erro:
        return "Não tenho nenhum erro registrado, senhor."
    quando = _dia(erro["at"], agora or datetime.now()) if erro.get("at") else "sem hora registrada"
    motivo, acao = servicos.classificar(f"{erro.get('message', '')} {erro.get('detail', '')}")
    inicio = f"O último erro foi {quando}, senhor."
    if motivo:
        return f"{inicio} O motivo: {motivo}. {acao}"
    p = [x["nome"].lower() for x in problemas(itens)]
    vi = f"mostram problema em {', '.join(p[:3])}" if p else "estão em ordem"
    if len(itens) == 1 and not p:
        return f"{inicio} Não sei a causa. A única peça que verifiquei agora está em ordem; o detalhe ficou no registro."
    return f"{inicio} Não sei a causa. As {len(itens)} peças que verifiquei agora {vi}; o detalhe ficou no registro." if itens else \
        f"{inicio} Não sei a causa; o detalhe ficou no registro."


SILENCIO, BAIXO = 0.002, 0.04


def fala_microfone(estado: Optional[dict], som: Optional[dict]) -> tuple[bool, str]:
    """(funciona, fala). estado = item do microfone; som = {pico, medio} da gravação de 3 s."""
    if estado and estado["status"] == FORA:
        return False, "Não achei nenhum microfone ligado no PC, senhor. Confira o cabo ou o Bluetooth."
    if estado and estado.get("mudo"):
        return False, "O microfone está no mudo no Windows, senhor. Por isso não ouço nada. Quer que eu tire do mudo? Diga sim ou toque em SIM."
    if not som or "erro" in som:
        return False, ("Não consegui abrir o microfone, senhor, e não sei o motivo. "
                       + ("O Windows diz que ele está ligado e fora do mudo; " if estado and estado["status"] == OK else "")
                       + "outro programa pode estar com ele.")
    if som["pico"] < SILENCIO:
        return False, ("O microfone está ligado, senhor, mas só chega silêncio. Ele não está no mudo do Windows; veja o botão de mudo no próprio "
                       "aparelho e a permissão de microfone do Windows.")
    if som["pico"] < BAIXO:
        return False, "O microfone funciona, senhor, mas quase não ouvi voz. Se o senhor falou, chegue mais perto ou aumente o volume dele no Windows."
    return True, "Ouvi o senhor bem. O microfone está funcionando."


def reset_for_tests() -> None:
    _fila["desde"] = 0.0
    ULTIMA.update(em="", itens=[])
    servicos.ESTADO.clear()
