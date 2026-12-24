"""V9.6.3: a página Fontes de dados. De onde o JARVIS tira o que sabe, se cada fonte responde, quando foi a última conferência
e o que o senhor perde quando ela cai.

Antes a tela era um catálogo fixo: clima, notícias e cotações apareciam sempre como "conectado", mesmo fora do ar, e havia
itens que nem existiam (impressora 3D, ponte do WhatsApp). O estado vem do autodiagnóstico e do último uso de verdade
(modules/servicos.py): nada é declarado "conectado" sem ter respondido. O texto do erro nunca sai daqui.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any, Awaitable, Callable, Optional

from modules import autodiagnostico as ad
from modules import servicos

DESLIGADA = "desligada"
USO_VALE_S = 24 * 3600

# id: (nome, grupo, o que eu uso, sem isso)
INFO: dict[str, tuple[str, str, str, str]] = {
    "internet": ("Internet", "Base", "A ligação do PC com todas as fontes de fora.",
                 "Sem ela só funciona o que é daqui: lembretes, timers, arquivos e o controle do PC."),
    "ia": ("Inteligência artificial", "Base", "O texto do seu pedido, para montar a resposta. Pedido pessoal só vai para o Claude.",
           "Sem ela eu só atendo os comandos prontos: não converso nem pesquiso."),
    "voz": ("Voz", "Base", "O texto da minha resposta, para virar fala.", "Sem ela eu uso a voz reserva do Windows, mais robótica."),
    "agenda": ("Google Agenda", "Seus dados", "Título, dia e hora dos seus compromissos.",
               "Sem ela eu não aviso de compromissos, e o bom dia fica sem agenda."),
    "email": ("E-mail", "Seus dados", "Remetente e assunto dos e-mails novos, para separar o que pede ação.",
              "Sem ele eu não aviso de e-mail importante, e o bom dia fica sem e-mails."),
    "spotify": ("Spotify", "Seus dados", "O que está tocando e as suas playlists.", "Sem ele eu não toco nem controlo a música."),
    "nuvem": ("Modo nuvem", "Seus dados", "Uma cópia do que o celular mostra com o PC desligado. Memória privada não vai.",
              "Sem ela o celular mostra dados antigos quando o PC está desligado."),
    "backup": ("Backup", "Seus dados", "Uma cópia dos meus dados neste PC. Senhas e fotos de rosto ficam de fora.",
               "Sem ele, um defeito no disco pode levar listas e memórias."),
    "clima": ("Clima", "Mundo", "Só o nome da sua cidade, para buscar a previsão.", "Sem ele não há previsão nem aviso de chuva."),
    "noticias": ("Notícias", "Mundo", "Os temas que o senhor escolheu, para buscar manchetes.", "Sem elas o bom dia fica sem notícias."),
    "cotacoes": ("Cotações", "Mundo", "Nada seu: só busco dólar, euro e bitcoin.", "Sem elas a tela Financeiro mostra valores de referência."),
}
DO_DONO = {"email", "nuvem", "backup"}  # são do dono do PC: em outro perfil não aparecem
CONECTAR = {"agenda": "agenda", "spotify": "spotify", "email": "manual", "ia": "cerebro"}


async def _pelo_uso(ident: str, testar: Callable[[], Any], ativo: bool, ligada: bool = True) -> Optional[dict]:
    """Uma fonte sem peça própria no autodiagnóstico: vale o último uso; a pedido, testa agora."""
    nome = INFO[ident][0]
    if not ligada:
        return None
    if ativo:
        try:
            await asyncio.to_thread(testar)
            servicos.anotar(ident)
        except Exception as exc:  # noqa: BLE001 - quem anota classifica; o texto do erro não vai para a tela
            servicos.anotar(ident, exc)
    uso = servicos.ultimo(ident, USO_VALE_S)
    if not uso:
        return ad.sem_uso(ident, nome, "ainda não usei desde que liguei")
    quando = datetime.now() - timedelta(seconds=uso["ha_s"])
    if uso["funcionou"]:
        return ad.item(ident, nome, ad.OK, "respondendo", quando=quando)
    return ad.item(ident, nome, ad.FORA, uso["motivo"] or "falhou no último pedido, e não sei o motivo", uso["acao"], quando=quando)


def _entrar_no_email() -> None:
    from modules import email_triage

    with email_triage.conectar():
        pass


def _clima() -> None:
    from config import settings
    from modules import tools

    if not tools._fetch_weather(settings.WEATHER_CITY):  # noqa: SLF001
        raise ValueError("cidade não encontrada")


def _noticias() -> None:
    from modules import news_radar

    if not news_radar.fetch_news_by_category("brasil", 1):
        raise ValueError("sem manchetes")


def _cotacoes() -> None:
    from services import quotes

    quotes.fetch_rates()




def _verificacoes() -> dict[str, Callable[[bool], Awaitable[Any]]]:
    from modules import email_triage

    return {
        "internet": ad.ver_internet, "ia": ad.ver_ia, "voz": ad.ver_voz, "agenda": ad.ver_agenda,
        "email": lambda a: _pelo_uso("email", _entrar_no_email, a, email_triage.configured()),
        "spotify": ad.ver_spotify, "nuvem": ad.ver_nuvem, "backup": ad.ver_backup,
        "clima": lambda a: _pelo_uso("clima", _clima, a),
        "noticias": lambda a: _pelo_uso("noticias", _noticias, a),
        "cotacoes": lambda a: _pelo_uso("cotacoes", _cotacoes, a),
    }


async def listar(ativo: bool = False) -> list[dict[str, Any]]:
    """Todas as fontes do perfil que está na central. ativo = o senhor pediu para conferir agora."""
    from modules import profiles

    dono = profiles.is_owner_active()
    vers = {i: f for i, f in _verificacoes().items() if dono or i not in DO_DONO}
    achados = await asyncio.gather(*(ad._uma(i, INFO[i][0], f, ativo) for i, f in vers.items()))  # noqa: SLF001
    por = {i: (lista[0] if lista else None) for i, lista in zip(vers, achados)}
    sem_net = bool(por["internet"] and por["internet"]["status"] == ad.FORA)
    out = []
    for i in vers:
        nome, grupo, uso, impacto = INFO[i]
        x = por[i]
        estado = x["status"] if x else DESLIGADA
        detalhe = x["detalhe"] if x else "não conectada"
        acao = x["acao"] if x else ""
        if sem_net and i not in {"internet", "backup"} and estado in (ad.FORA, ad.NAO_SEI):
            detalhe, acao = "o PC está sem internet", "Volta sozinha quando a internet voltar."
        testado = x and x["status"] != ad.NAO_SEI
        quando = (x or {}).get("quando") or (datetime.now() if testado else None)
        out.append({"id": i, "nome": nome, "grupo": grupo, "estado": estado, "detalhe": detalhe, "acao": acao, "uso": uso,
                    "impacto": impacto, "conferido": quando.isoformat(timespec="seconds") if quando else "",
                    "conectar": CONECTAR.get(i, "") if estado == DESLIGADA or (estado == ad.FORA and i in {"agenda", "spotify"}) else ""})
    ordem = {ad.FORA: 0, ad.ATENCAO: 1}
    return sorted(out, key=lambda s: ordem.get(s["estado"], 2))


def resumo(fontes: list[dict[str, Any]]) -> str:
    ruins = [f["nome"] for f in fontes if f["estado"] in (ad.FORA, ad.ATENCAO)]
    if ruins:
        return f"{len(ruins)} {'fonte precisa' if len(ruins) == 1 else 'fontes precisam'} de atenção: {', '.join(ruins)}."
    ok = sum(f["estado"] == ad.OK for f in fontes)
    return f"{ok} {'fonte respondendo' if ok == 1 else 'fontes respondendo'}. Nada fora do ar que eu saiba."
