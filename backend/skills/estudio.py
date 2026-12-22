"""Modo Criador/Estúdio (V9.6.3, item 4 do roadmap de 17/12, pela proposta aceita pelo usuário).

Para o canal do senhor:
- "modo estúdio" / "vou gravar um vídeo": pausa o Spotify, começa o Modo Foco na gravação (os avisos não urgentes
  esperam), abre o OBS se estiver instalado e, depois de falar, liga o modo silencioso para o JARVIS não entrar na
  gravação. "Sai do modo estúdio" / "terminei de gravar" desfaz tudo e lê os avisos guardados.
- Banco de ideias de vídeo com etapas (ideia -> roteiro -> gravado -> editado -> publicado):
  "ideia de vídeo: tier list dos jogos de 2026", "quais são minhas ideias de vídeo?", "gravei o vídeo da tier list",
  "publiquei o vídeo da tier list", "o vídeo da tier list está editado".
- "títulos para o vídeo da tier list": a IA sugere 5 títulos, a descrição e as tags; copia tudo.
- "checklist de publicação": o que conferir antes de publicar.
Dados em data/estudio.json. Nada é publicado pelo JARVIS.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Optional

from config import settings
from core import safe_io
from core.skills import Permission, SkillContext, SkillResult, skill

log = logging.getLogger("jarvis.skills.estudio")
_PATH = settings.DATA_DIR / "estudio.json"
ETAPAS = ["ideia", "roteiro", "gravado", "editado", "publicado"]
MAX_IDEIAS = 60          # em andamento
MAX_PUBLICADOS = 200     # histórico dos publicados (os mais antigos saem)
FOCO_MIN = 90
MAX_MARCAS = 200
SILENCIO_DEPOIS_S = 8
OBS_PATHS = [Path(r"C:\Program Files\obs-studio\bin\64bit\obs64.exe"),
             Path(r"C:\Program Files (x86)\obs-studio\bin\64bit\obs64.exe")]
CHECKLIST = [
    ("Miniatura", "rosto ou objeto grande, até 3 palavras, legível no celular"),
    ("Título", "até 60 caracteres, com a palavra que o público procura"),
    ("Descrição", "2 primeiras linhas contam o vídeo; links depois"),
    ("Capítulos", "00:00 na primeira linha, um por assunto"),
    ("Tags e hashtags", "3 hashtags no máximo"),
    ("Legenda", "confira a automática antes de publicar"),
    ("Tela final e cards", "aponte para o próximo vídeo"),
    ("Comentário fixado", "uma pergunta para puxar conversa"),
]


def _norm(text: str) -> str:
    from modules.quick_replies import _norm as n

    return n(text or "")


# ------------------------------------------------------------------ dados
def _load() -> dict:
    try:
        data = safe_io.read_json(_PATH)
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError):
        log.exception("Estúdio: não consegui ler %s", _PATH.name)
        data = {}
    if not isinstance(data, dict):
        data = {}
    data["ideias"] = [i for i in (data.get("ideias") or []) if isinstance(i, dict) and i.get("titulo")]
    data.setdefault("ativo", False)
    data.setdefault("silencio_antes", False)
    return data


def _save(data: dict) -> None:
    safe_io.write_json(_PATH, data)


_VAZIAS = {"de", "do", "da", "o", "a", "e", "dos", "das", "no", "na", "um", "uma", "com", "pra", "para"}


def candidatos(data: dict, nome: str) -> list[dict]:
    """Ideias que batem com o nome dito. Revisão da Muse (PR #187): antes, uma palavra em comum bastava e o
    "gravei o vídeo do X" podia marcar a ideia errada. Agora: título igual; senão, o nome contido no título; senão,
    a maioria das palavras do nome no título (só as de pontuação mais alta). Mais de um = ambíguo (quem chama pergunta)."""
    want = re.sub(r"^(?:o\s+|a\s+|do\s+|da\s+|de\s+|sobre\s+|video\s+)+", "", _norm(nome)).strip()
    if not want:
        return []
    ideias = data["ideias"]
    iguais = [i for i in ideias if _norm(i["titulo"]) == want]
    if iguais:
        return iguais[:1]
    contidos = [i for i in ideias if re.search(rf"\b{re.escape(want)}\b", _norm(i["titulo"]))]
    if contidos:
        vivos = [i for i in contidos if i.get("etapa") != "publicado"]
        return vivos or contidos
    palavras = set(want.split()) - _VAZIAS
    if not palavras:
        return []
    notas = [(len(palavras & set(_norm(i["titulo"]).split())), i) for i in ideias]
    notas = [(n, i) for n, i in notas if n * 2 > len(palavras)]  # maioria das palavras
    if not notas:
        return []
    topo = max(n for n, _i in notas)
    return [i for n, i in notas if n == topo]


def _find(data: dict, nome: str) -> Optional[dict]:
    achados = candidatos(data, nome)
    return achados[0] if len(achados) == 1 else None


def _com_acento(nome_norm: str, original: str) -> str:
    alvo = nome_norm.split()
    toks = re.findall(r"[\wÀ-ÿ]+", original or "")
    for i in range(len(toks)):
        if alvo and [_norm(t) for t in toks[i:i + len(alvo)]] == alvo:
            return " ".join(toks[i:i + len(alvo)])
    return nome_norm


# ------------------------------------------------------------------ modo estúdio
def _obs_aberto() -> bool:
    try:
        import psutil

        return any((p.info.get("name") or "").lower() == "obs64.exe" for p in psutil.process_iter(["name"]))
    except Exception:  # noqa: BLE001
        log.exception("Estúdio: não consegui ver se o OBS está aberto")
        return False


def abrir_obs() -> str:
    """'aberto' (já estava), 'abrindo', 'sem' (não instalado) ou 'erro'."""
    if os.name != "nt":
        return "sem"
    exe = next((p for p in OBS_PATHS if p.exists()), None)
    if not exe:
        return "sem"
    if _obs_aberto():
        return "aberto"
    try:
        # o OBS precisa abrir na própria pasta (procura os arquivos dele ali)
        subprocess.Popen([str(exe)], cwd=str(exe.parent), creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        return "abrindo"
    except OSError:
        log.exception("Estúdio: o OBS não abriu")
        return "erro"


async def _silenciar_depois() -> None:
    from modules import prefs

    await asyncio.sleep(SILENCIO_DEPOIS_S)
    if (await asyncio.to_thread(_load)).get("ativo"):
        await asyncio.to_thread(prefs.set_silent_mode, True)


_ENTRAR = (r"^(?:jarvis\s+)?(?:(?:liga|ativa|entra\s+no|inicia)\s+(?:o\s+)?modo\s+(?:estudio|criador|gravacao)|"
           r"modo\s+(?:estudio|criador)|vou\s+gravar\s+(?:um\s+)?video(?:\s+agora)?|hora\s+de\s+gravar)$")


@skill(
    name="estudio_entrar",
    title="entrar no modo estúdio",
    description="Prepara o PC para gravar vídeo: pausa a música, segura os avisos, abre o OBS e silencia o JARVIS.",
    permission=Permission.ACTION,
    timeout=12,
    triggers=[_ENTRAR],
    examples=["modo estúdio", "vou gravar um vídeo"],
)
async def estudio_entrar(ctx: SkillContext) -> SkillResult:
    from core import runtime
    from modules import focus, prefs, spotify

    data = await asyncio.to_thread(_load)
    # Revisão da Muse (PR #187): repetir "modo estúdio" zerava o cronômetro, agendava outro silêncio e mexia no foco.
    if data["ativo"]:
        return SkillResult(speech="O modo estúdio já está ligado, senhor. Para sair, diga \"terminei de gravar\".")
    data["silencio_antes"] = bool(prefs.is_silent_mode())
    data["ativo"] = True
    data["desde"] = time.time()
    # V9.6.3: a gravação começa com zero marcadores, mas os dos últimos 30 dias ficam ("quais marcadores de hoje?")
    data.update(gravando_desde=None, fim=None, marcas=_marcas_recentes(data))
    await asyncio.to_thread(_save, data)
    # Revisão da Muse (PR #187): a fala diz só o que aconteceu de verdade (antes, sempre "música pausada").
    musica = "sem"  # Spotify não conectado: não fala de música
    try:
        if spotify.connected():
            await asyncio.to_thread(spotify.pause)
            musica = "pausada"
    except Exception:  # noqa: BLE001
        log.exception("Estúdio: a música não pausou")
        musica = "erro"
    if not focus.holding():
        focus.start_focus(minutes=FOCO_MIN, tarefa="gravação")
    guardando = focus.session.active  # a fase "work" só entra quando a tarefa do foco roda; ativo já basta
    obs = await asyncio.to_thread(abrir_obs)
    runtime.track(_silenciar_depois())
    feito = []
    if musica == "pausada":
        feito.append("música pausada")
    if guardando:
        feito.append("avisos guardados")
    partes = ["Estúdio pronto, senhor." + (f" {' e '.join(feito).capitalize()}." if feito else "")]
    if musica == "erro":
        partes.append("Não consegui pausar a música; pause pelo Spotify.")
    if obs == "abrindo":
        partes.append("Abrindo o OBS.")
    elif obs == "aberto":
        partes.append("O OBS já está aberto.")
    elif obs == "sem":
        partes.append("Não encontrei o OBS instalado; abra o seu programa de gravação.")
    elif obs == "erro":
        partes.append("O OBS não abriu; abra pelo menu Iniciar.")
    partes.append("Confira microfone, luz e a cena. Em alguns segundos eu fico em silêncio; para voltar, diga "
                  "\"terminei de gravar\". Ao apertar gravar, diga \"comecei a gravar\", que eu conto o tempo dos clipes.")
    return SkillResult(speech=" ".join(partes))


# ------------------------------------------------------------------ V9.6.3: marcadores de clipe (HUD do segundo monitor)
def _marcas(data: dict) -> list[dict]:
    return [m for m in (data.get("marcas") or []) if isinstance(m, dict) and "seg" in m]


def _marcas_recentes(data: dict) -> list[dict]:
    corte = time.time() - 30 * 86400
    return [m for m in _marcas(data) if float(m.get("quando") or 0) > corte][-500:]


def em_sessao() -> str:
    """ "estudio" (modo estúdio ligado), "partida" (jogando) ou "": onde o marcador e a ideia do jogo valem."""
    from modules import partida

    if _load()["ativo"]:
        return "estudio"
    if partida.atual() is None:
        partida.olhar()  # o serviço passa a cada 10 s; o senhor pode ter acabado de abrir o jogo
    return "partida" if partida.atual() else ""


def sessao() -> dict:
    """{gravando, segundos, marcas} para o HUD. O tempo conta do "comecei a gravar"; antes dele, do modo estúdio."""
    data = _load()
    inicio = data.get("gravando_desde") or data.get("desde") or time.time()
    return {"gravando": bool(data.get("gravando_desde")), "segundos": max(0, int(time.time() - float(inicio))),
            "marcas": [m for m in _marcas(data) if m.get("onde") != "partida"
                       and float(m.get("quando") or time.time()) >= float(data.get("desde") or 0)]}


def _relogio_da_partida(data: dict) -> tuple[int, bool]:
    """(segundos, contando da gravação?) da partida de agora, sem o modo estúdio."""
    from modules import partida

    p = partida.atual() or {"inicio": time.time()}
    gravou = float(data.get("gravando_partida") or 0)
    contando = gravou >= p["inicio"]
    return max(0, int(time.time() - (gravou if contando else p["inicio"]))), contando


def nota_segura(nota: str) -> str:
    """Senha, documento ou dado de banco falado por engano não entra no marcador (ele aparece no HUD e no resumo)."""
    from modules import anotacoes, desk

    nota = " ".join(str(nota or "").split())[:60]
    return "" if desk.looks_secret(nota) or anotacoes.tem_acesso({"texto": nota}) else nota


def tempo(seg: float) -> str:
    h, m, s = int(seg) // 3600, int(seg) % 3600 // 60, int(seg) % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _cartao_marcas(marcas: list[dict]) -> dict:
    return {"type": "skill", "data": {"tag": "MARCADORES DE CLIPE", "source": f"{len(marcas)} no total", "rows": [
        {"label": tempo(m["seg"]), "value": (m.get("nota") or "clipe") + ("" if m.get("gravando") else " (desde o modo estúdio)")}
        for m in marcas]}}


@skill(
    name="estudio_gravando",
    title="marcar o começo da gravação",
    description="Zera o cronômetro do estúdio quando a gravação começa de verdade, para o tempo dos clipes bater com o vídeo.",
    permission=Permission.ACTION,
    timeout=5,
    llm=False,
    triggers=[r"^(?:jarvis\s+)?(?:comecei\s+a\s+gravar|(?:estou|to)\s+gravando(?:\s+agora)?|a\s+gravacao\s+comecou)$"],
    examples=["comecei a gravar"],
)
def estudio_gravando(ctx: SkillContext) -> SkillResult:
    data = _load()
    if not data["ativo"]:
        if em_sessao() == "partida":  # V9.6.3: gravando pelo próprio jogo, sem o modo estúdio
            data["gravando_partida"] = time.time()
            _save(data)
            return SkillResult(speech="Contando, senhor. Para marcar um trecho, diga: marca isso.")
        return SkillResult(ok=False, speech="O modo estúdio não está ligado, senhor. Diga \"modo estúdio\" primeiro.")
    data["gravando_desde"] = time.time()
    _save(data)
    return SkillResult(speech="Contando, senhor. Para marcar um trecho, diga: marca esse clipe.")


_MARCA = re.compile(r"^(?:jarvis\s+)?(?:marca|marque)\s+(?:(?:esse|este|o|um)\s+)?(?:clipe|clip|momento|trecho)(?!\s+(?:com|para|pra|na|no|as|amanha)\b)(?:\s*[:,-]?\s+(?P<nota>.{2,60}))?$")


# V9.6.3 (companheiro de jogo): "marca isso" e "clipe". Com nota, só jogando ou gravando: fora disso, "marca isso na agenda"
# e "clipe da música tal" são outros pedidos.
_MARCA_ISSO = re.compile(r"^(?:jarvis\s+)?(?:(?:marca|marque)\s+(?:isso|essa|esse|aqui)(?:\s+(?:ai|aqui))?|clip[ae]?(?:\s+isso)?)"
                         r"(?:\s+(?P<nota>.{2,60}))?$")
_NAO_E_NOTA = re.compile(r"^(?:(?:n[ao]\s+(?:minha\s+|meu\s+)?(?:agenda|calendario|lista)|com[oa]?|para|pra|amanha|hoje|de\s+novo)\b|"
                         r"(?:d[aeo]\s+)?(?:musica|banda|cantora?|video)\b)")


def _parse_marca(norm: str, original: str = "") -> Optional[dict]:
    norm = (norm or "").strip(" .!?")
    m = _MARCA.match(norm)
    if not m:
        m = _MARCA_ISSO.match(norm)
        # "marca isso" também é do leitor de PDF: sem jogo nem gravação, segue para ele. "Clipe" sozinho só pode ser daqui
        if not m or (norm.split()[-1] != "clipe" and not em_sessao()) or (m.group("nota") and _NAO_E_NOTA.match(m.group("nota"))):
            return None
    return {"nota": _com_acento(m.group("nota"), original)} if m.group("nota") else {}


@skill(
    name="estudio_marcar_clipe",
    title="marcar um clipe",
    description="Guarda o tempo da gravação para o usuário achar o trecho na edição, com uma nota opcional.",
    permission=Permission.ACTION,
    timeout=5,
    llm=False,
    parse=_parse_marca,
    params={"type": "object", "properties": {"nota": {"type": "string"}}},
    examples=["marca isso", "clipe: susto no corredor", "marca esse clipe"],
)
def estudio_marcar_clipe(ctx: SkillContext, nota: str = "") -> SkillResult:
    from modules import partida

    onde, data = em_sessao(), _load()
    if not onde:
        return SkillResult(ok=False, speech="O modo estúdio não está ligado e não vi nenhum jogo aberto, senhor, então não tenho o "
                                            "tempo para marcar. Se está jogando, diga \"tô jogando\" e o nome do jogo.")
    p = partida.atual() or {}
    if onde == "estudio":
        s = sessao()
        seg, gravando, ja = s["segundos"], s["gravando"], len(s["marcas"])
    else:
        seg, gravando = _relogio_da_partida(data)
        ja = sum(1 for m in _marcas(data) if float(m.get("quando") or 0) >= p["inicio"])
    if ja >= MAX_MARCAS:
        return SkillResult(ok=False, speech=f"Já são {MAX_MARCAS} marcadores nesta sessão, senhor. Não marquei este.")
    limpa = nota_segura(nota)
    data["marcas"] = [*_marcas(data), {"seg": seg, "nota": limpa, "gravando": gravando, "quando": time.time(), "onde": onde,
                                       "jogo": p.get("jogo", "")}]
    _save(data)
    aviso = "" if gravando else (" Contei desde o modo estúdio" if onde == "estudio" else " Contei desde o começo da partida") + \
        ", porque o senhor não disse \"comecei a gravar\"."
    if nota and not limpa:
        aviso += " A nota parecia ter dado de acesso, então não guardei."
    return SkillResult(speech=f"Clipe marcado em {tempo(seg)}, senhor.{aviso}")


@skill(
    name="estudio_ver_clipes",
    title="mostrar os marcadores de clipe",
    description="Mostra os marcadores de clipe da última gravação.",
    permission=Permission.READ,
    timeout=5,
    triggers=[r"^(?:jarvis\s+)?(?:(?:quais\s+(?:sao\s+)?|mostra\s+)(?:os\s+|meus\s+)?)?(?:marcadores\s+de\s+clipes?|clipes\s+(?:que\s+(?:eu\s+)?marquei|marcados))$"],
    examples=["quais são os marcadores de clipe?"],
)
def estudio_ver_clipes(ctx: SkillContext) -> SkillResult:
    marcas = sessao()["marcas"]
    if not marcas:
        return SkillResult(speech="Nenhum clipe marcado na última gravação, senhor.")
    n = len(marcas)
    return SkillResult(speech=f"{'1 clipe marcado' if n == 1 else f'{n} clipes marcados'}, senhor. Estão na tela.",
                       cards=[_cartao_marcas(marcas)])


_SAIR = (r"^(?:jarvis\s+)?(?:(?:sai|sair|saia|desliga|encerra)\s+(?:do\s+)?modo\s+(?:estudio|criador|gravacao)|"
         r"terminei\s+de\s+gravar|acabei\s+de\s+gravar|fim\s+da\s+gravacao)$")


@skill(
    name="estudio_sair",
    title="sair do modo estúdio",
    description="Sai do modo estúdio: tira o silêncio, encerra o foco da gravação e lê os avisos guardados.",
    permission=Permission.ACTION,
    timeout=8,
    triggers=[_SAIR],
    examples=["terminei de gravar", "sai do modo estúdio"],
)
async def estudio_sair(ctx: SkillContext) -> SkillResult:
    from modules import access, atencao, focus, prefs

    data = await asyncio.to_thread(_load)
    if not data["ativo"]:
        return SkillResult(speech="O modo estúdio não está ligado, senhor.")
    data["ativo"] = False
    data["fim"] = time.time()  # V9.6.3: o resumo da sessão sabe até quando foi
    minutos = int((time.time() - float(data.get("desde") or time.time())) // 60)
    await asyncio.to_thread(_save, data)
    await asyncio.to_thread(prefs.set_silent_mode, bool(data.get("silencio_antes")))
    extra = ""
    if focus.session.active and focus.session.tarefa == "gravação":
        focus.stop_focus()  # os avisos saem logo abaixo, no checklist da gravação
    # V9.6.3: o que a gravação segurou entra no checklist do fim. Com a central bloqueada, fica guardado.
    cards = [{"type": "skill", "data": {"tag": "CHECKLIST DE PUBLICAÇÃO", "source": f"{len(CHECKLIST)} itens",
                                        "rows": [{"label": n, "value": v} for n, v in CHECKLIST]}}]
    ctx_agora = await asyncio.to_thread(atencao.contexto)
    if not access.is_restricted() and ctx_agora not in {"foco", "silencio"}:
        itens = await asyncio.to_thread(atencao.pegar_retidos, {"estudio"})
        if itens:
            extra = atencao.frase(itens)
            cards.insert(0, atencao.cartao(itens, "durante a gravação"))
    marcas = sessao()["marcas"]  # ficam guardados até a próxima gravação
    if marcas:
        cards.insert(0, _cartao_marcas(marcas))
        extra = f"{'1 clipe marcado está' if len(marcas) == 1 else f'{len(marcas)} clipes marcados estão'} na tela. {extra}"
    durou = f" Foram {minutos} minutos de estúdio." if minutos >= 1 else ""
    return SkillResult(speech=f"Fim da gravação, senhor.{durou} Quando quiser, diga \"gravei o vídeo de\" e o nome, "
                              f"que eu marco no banco de ideias. {extra}".strip(), cards=cards)


# ------------------------------------------------------------------ ideias de vídeo
_IDEIA = re.compile(r"^(?:jarvis\s+)?(?:(?:anota|anote|salva|guarda|registra)\s+(?:uma\s+|essa\s+)?|nova\s+|tive\s+uma\s+)?"
                    r"ideia\s+(?:de|pra|para)\s+(?:um\s+)?video\s*[:,-]?\s+(?:sobre\s+)?(?P<titulo>.{3,80})$")


# V9.6.3: no meio do jogo ou da gravação, "anota ideia: ..." é ideia de vídeo; fora disso, vai para o 💡 bloco de ideias
_IDEIA_JOGO = re.compile(r"^(?:jarvis\s+)?(?:anota|anote)\s+(?:uma\s+|essa\s+|a\s+)?ideia\s+(?!de\s+projeto\b)(?P<titulo>.{3,80})$")


def ideia_de_jogo(norm: str) -> bool:
    return bool(_IDEIA_JOGO.match((norm or "").strip(" .!?")) and em_sessao())


def _parse_ideia(norm: str, original: str) -> Optional[dict]:
    m = _IDEIA.match(norm) or (_IDEIA_JOGO.match(norm) if ideia_de_jogo(norm) else None)
    if not m:
        return None
    return {"titulo": _com_acento(m.group("titulo").strip(), original)}


@skill(
    name="estudio_ideia",
    title="anotar ideia de vídeo",
    description="Guarda uma ideia de vídeo para o canal no banco de ideias do estúdio.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_ideia,
    params={"type": "object", "properties": {"titulo": {"type": "string", "maxLength": 80}}, "required": ["titulo"]},
    examples=["ideia de vídeo: tier list dos jogos de 2026", "anota ideia: desafio sem escudo (jogando)"],
)
def estudio_ideia(ctx: SkillContext, titulo: str) -> SkillResult:
    data = _load()
    if any(_norm(i["titulo"]) == _norm(titulo) for i in data["ideias"]):
        return SkillResult(speech=f"Essa ideia já está no banco, senhor: {titulo}.")
    # Revisão da Muse (PR #187): o limite conta só as ideias em andamento. Antes, as publicadas também contavam e o
    # "marque alguns vídeos como publicados" não liberava espaço. As publicadas mais antigas saem do arquivo sozinhas.
    if sum(1 for i in data["ideias"] if i["etapa"] != "publicado") >= MAX_IDEIAS:
        return SkillResult(ok=False, speech=f"O banco já tem {MAX_IDEIAS} vídeos em andamento, senhor. Marque alguns "
                                            "como publicados para abrir espaço.")
    publicados = [i for i in data["ideias"] if i["etapa"] == "publicado"]
    if len(publicados) > MAX_PUBLICADOS:
        velhos = {id(i) for i in sorted(publicados, key=lambda i: i.get("publicado") or "")[:len(publicados) - MAX_PUBLICADOS]}
        data["ideias"] = [i for i in data["ideias"] if id(i) not in velhos]
    titulo = titulo[:1].upper() + titulo[1:]
    nova = {"titulo": titulo, "etapa": "ideia", "criado": time.strftime("%Y-%m-%d")}
    if em_sessao():
        from modules import partida

        nova.update(quando=time.time(), jogo=(partida.atual() or {}).get("jogo", ""))  # entra no resumo da sessão
    data["ideias"].append(nova)
    _save(data)
    n = sum(1 for i in data["ideias"] if i["etapa"] != "publicado")
    total = "É a primeira do banco." if n == 1 else f"Agora são {n} no banco."
    return SkillResult(speech=f"Ideia de vídeo anotada, senhor: {titulo}. {total}", cards=[_card(data)])


def _card(data: dict) -> dict:
    vivos = [i for i in data["ideias"] if i["etapa"] != "publicado"]
    vivos.sort(key=lambda i: -ETAPAS.index(i["etapa"]))
    rows = [{"label": i["etapa"].upper(), "value": i["titulo"]} for i in vivos[:12]]
    pub = sum(1 for i in data["ideias"] if i["etapa"] == "publicado")
    return {"type": "skill", "data": {"tag": "ESTÚDIO · IDEIAS DE VÍDEO", "source": f"{len(vivos)} em andamento · {pub} publicados",
                                      "rows": rows or [{"label": "", "value": "Nenhuma ideia em andamento."}]}}


@skill(
    name="estudio_ideias",
    title="ver as ideias de vídeo",
    description="Lista as ideias de vídeo do canal e em que etapa cada uma está.",
    permission=Permission.READ,
    timeout=5,
    triggers=[r"^(?:jarvis\s+)?(?:quais\s+(?:sao\s+)?)?(?:as\s+)?minhas\s+ideias\s+de\s+videos?$",
              r"^(?:jarvis\s+)?(?:meus\s+videos|banco\s+de\s+ideias(?:\s+de\s+videos?)?|ideias\s+de\s+videos?|"
              r"o\s+que\s+(?:eu\s+)?tenho\s+pra\s+gravar|qual\s+(?:o\s+)?proximo\s+video)$"],
    examples=["quais são minhas ideias de vídeo?", "qual o próximo vídeo?"],
)
def estudio_ideias(ctx: SkillContext) -> SkillResult:
    data = _load()
    vivos = [i for i in data["ideias"] if i["etapa"] != "publicado"]
    if not vivos:
        return SkillResult(speech="O banco de ideias de vídeo está vazio, senhor. Diga, por exemplo: "
                                  "\"ideia de vídeo: tier list dos jogos\".", cards=[_card(data)])
    adiantado = max(vivos, key=lambda i: ETAPAS.index(i["etapa"]))
    prox = f" O mais adiantado é {adiantado['titulo']}, {adiantado['etapa']}." if adiantado["etapa"] != "ideia" else ""
    nomes = ", ".join(i["titulo"] for i in vivos[:4])
    return SkillResult(speech=f"São {len(vivos)} vídeos em andamento, senhor: {nomes}{'...' if len(vivos) > 4 else ''}.{prox}",
                       cards=[_card(data)])


_ETAPA_VERBO = {"roteirizei": "roteiro", "escrevi o roteiro": "roteiro", "gravei": "gravado", "editei": "editado",
                "publiquei": "publicado", "postei": "publicado", "subi": "publicado"}


def _parse_etapa(norm: str, original: str) -> Optional[dict]:
    verbos = "|".join(sorted(_ETAPA_VERBO, key=len, reverse=True))
    m = re.match(rf"^(?:jarvis\s+)?(?:ja\s+)?(?P<verbo>{verbos})\s+(?:o\s+)?video\s+(?:d[oae]s?\s+|sobre\s+(?:o\s+|a\s+)?)?(?P<nome>.+)$", norm)
    if m:
        etapa = _ETAPA_VERBO[m.group("verbo")]
    else:
        m = re.match(r"^(?:jarvis\s+)?o\s+video\s+(?:d[oae]s?\s+|sobre\s+(?:o\s+|a\s+)?)?(?P<nome>.+?)\s+(?:esta|ta|foi)\s+"
                     r"(?P<etapa>roteirizado|gravado|editado|publicado|postado)$", norm)
        if not m:
            return None
        etapa = {"roteirizado": "roteiro", "postado": "publicado"}.get(m.group("etapa"), m.group("etapa"))
    if not candidatos(_load(), m.group("nome")):
        return None
    return {"nome": m.group("nome"), "etapa": etapa}


@skill(
    name="estudio_etapa",
    title="avançar a etapa de um vídeo",
    description="Marca em que etapa está um vídeo do banco de ideias: roteiro, gravado, editado ou publicado.",
    permission=Permission.ACTION,
    timeout=5,
    parse=_parse_etapa,
    params={"type": "object", "properties": {"nome": {"type": "string"}, "etapa": {"type": "string", "enum": ETAPAS},
                                             "voltar": {"type": "boolean"}},
            "required": ["nome", "etapa"]},
    examples=["gravei o vídeo da tier list", "o vídeo do setup está editado", "publiquei o vídeo da tier list"],
)
def estudio_etapa(ctx: SkillContext, nome: str, etapa: str, voltar: bool = False) -> SkillResult:
    from core import confirm

    data = _load()
    achados = candidatos(data, nome)
    if not achados:
        return SkillResult(ok=False, speech="Não achei esse vídeo no banco de ideias, senhor.")
    if len(achados) > 1:
        nomes = " ou ".join(i["titulo"] for i in achados[:3])
        return SkillResult(ok=False, speech=f"Qual deles, senhor: {nomes}? Diga o nome mais completo.")
    i = achados[0]
    if i["etapa"] == etapa:
        return SkillResult(speech=f"{i['titulo']} já está {etapa}, senhor.")
    # Revisão da Muse (PR #187): voltar de etapa (ex.: publicado -> gravado) só depois do "sim"
    if ETAPAS.index(etapa) < ETAPAS.index(i["etapa"]) and not (voltar and ctx.confirmed):
        confirm.offer("skill", {"name": "estudio_etapa", "args": {"nome": i["titulo"], "etapa": etapa, "voltar": True}})
        return SkillResult(speech=f"{i['titulo']} está {i['etapa']}, senhor. Volto para {etapa}? Diga sim para confirmar.",
                           pending=True)
    i["etapa"] = etapa
    i[etapa] = time.strftime("%Y-%m-%d")
    _save(data)
    if etapa == "publicado":
        fala = f"Parabéns, senhor: {i['titulo']} publicado."
    else:
        prox = ETAPAS[ETAPAS.index(etapa) + 1]
        fala = f"Anotado, senhor: {i['titulo']} está {etapa}. Próxima etapa: {prox}."
        if etapa == "editado":
            fala += " Antes de publicar, peça o \"checklist de publicação\"."
    return SkillResult(speech=fala, cards=[_card(data)])


@skill(
    name="estudio_checklist",
    title="checklist de publicação",
    description="Mostra o que conferir antes de publicar um vídeo (miniatura, título, descrição, capítulos...).",
    permission=Permission.READ,
    timeout=3,
    triggers=[r"^(?:jarvis\s+)?(?:o\s+)?checklist\s+(?:de|da|pra|para)\s+(?:publicacao|publicar)(?:\s+do\s+video)?$",
              r"^(?:jarvis\s+)?o\s+que\s+(?:eu\s+)?(?:confiro|conferir|checo)\s+antes\s+de\s+publicar(?:\s+o\s+video)?$"],
    examples=["checklist de publicação", "o que eu confiro antes de publicar?"],
)
def estudio_checklist(ctx: SkillContext) -> SkillResult:
    card = {"type": "skill", "data": {"tag": "CHECKLIST DE PUBLICAÇÃO", "source": f"{len(CHECKLIST)} itens",
                                      "rows": [{"label": n, "value": v} for n, v in CHECKLIST]}}
    return SkillResult(speech="Antes de publicar, senhor: miniatura legível no celular, título com a palavra que o "
                              "público procura, descrição e capítulos, legenda conferida, tela final e um comentário "
                              "fixado. Deixei a lista na tela.", cards=[card])


# ------------------------------------------------------------------ títulos e descrição
_TIT = re.compile(r"^(?:jarvis\s+)?(?:me\s+(?:da|de|sugere|sugira)\s+|sugere\s+|sugira\s+|gera\s+|cria\s+)?(?:uns\s+|alguns\s+)?"
                  r"titulos?\s+(?:e\s+descricao\s+)?(?:para|pra|pro|do|de)\s+(?:o\s+|um\s+)?video\s+(?:d[oae]s?\s+|sobre\s+(?:o\s+|a\s+)?)?"
                  r"(?P<tema>.{3,80})$")


def _parse_titulos(norm: str, original: str) -> Optional[dict]:
    m = _TIT.match(norm)
    if not m:
        return None
    tema = m.group("tema").strip()
    i = _find(_load(), tema)
    return {"tema": i["titulo"] if i else _com_acento(tema, original)}


def titulos_prompt(tema: str) -> str:
    return (f"Sou criador de conteúdo no YouTube (canal de games, em português do Brasil). Vídeo sobre: {tema}. "
            "Responda só neste formato, sem markdown:\nTÍTULOS:\n1. ...\n2. ...\n3. ...\n4. ...\n5. ...\n"
            "DESCRIÇÃO: duas frases que contam o vídeo e convidam a assistir.\nTAGS: tag1, tag2, ... (até 10)\n"
            "Títulos com até 60 caracteres, sem caixa alta exagerada e sem prometer o que o vídeo não tem. "
            "Regra do canal: é só entretenimento de games. Nos títulos, na descrição e nas tags, nenhuma referência à "
            "vida profissional do criador, carreira, tecnologia, desenvolvimento, programação ou suporte técnico.")


# O pedido para a IA já diz a regra, mas a IA pode escapar: o que sai também é conferido, e a linha que foge da regra cai
_FORA_DO_CANAL = re.compile(
    r"\b(?:carreiras?|empregos?|curriculos?|profissional|profissionais|profissao|home\s+office|escritorio|"
    r"tecnologias?|tech|programa(?:cao|dor(?:a|es)?)|programar|desenvolved(?:or|ora|ores)|desenvolvimento|devs?|software|"
    r"codigos?\s+fonte|suporte\s+tecnico|tecnico\s+de\s+(?:ti|informatica)|help\s?desk|informatica|inteligencia\s+artificial)\b"
    r"|\bmeu\s+trabalho\b|\btrabalho\s+(?:com|como|de)\b")


def fora_do_canal(texto: str) -> bool:
    return bool(_FORA_DO_CANAL.search(_norm(texto)))


def so_do_canal(titulos: list[str], desc: str, tags: str) -> tuple[list[str], str, str]:
    """Tira o título, a descrição e as tags que falam de trabalho ou tecnologia."""
    boas = [t.strip() for t in tags.split(",") if t.strip() and not fora_do_canal(t)]
    return [t for t in titulos if not fora_do_canal(t)], "" if fora_do_canal(desc) else desc, ", ".join(boas)


def titulos_partes(texto: str) -> tuple[list[str], str, str]:
    titulos, desc, tags, parte = [], "", "", ""
    for linha in (texto or "").replace("*", "").splitlines():
        lin = linha.strip(" -•\t")
        if not lin:
            continue
        low = _norm(lin)
        if low.startswith("titulos"):
            parte = "t"
            continue
        if low.startswith("descricao"):
            desc = lin.split(":", 1)[1].strip() if ":" in lin else ""
            parte = "d"
            continue
        if low.startswith("tags"):
            tags = lin.split(":", 1)[1].strip() if ":" in lin else ""
            parte = ""
            continue
        m = re.match(r"^\d{1,2}[.)-]\s*(.+)$", lin)
        if m and parte == "t":
            titulos.append(m.group(1).strip().strip('"'))
        elif parte == "d":
            desc = f"{desc} {lin}".strip()
    return titulos[:5], desc[:500], tags[:300]


@skill(
    name="estudio_titulos",
    title="sugerir títulos de vídeo",
    description="A IA sugere 5 títulos, a descrição e as tags de um vídeo do canal; copia tudo.",
    permission=Permission.ACTION,  # Revisão da Muse (PR #187): chama a IA e sobrescreve a área de transferência
    timeout=45,
    parse=_parse_titulos,
    params={"type": "object", "properties": {"tema": {"type": "string", "maxLength": 80}}, "required": ["tema"]},
    llm=False,  # a IA leva alguns segundos: só pela frase direta
    examples=["títulos para o vídeo da tier list", "me dá títulos pro vídeo sobre o setup novo"],
)
def estudio_titulos(ctx: SkillContext, tema: str) -> SkillResult:
    return gerar_titulos(tema)


def gerar_titulos(tema: str, contexto: str = "") -> SkillResult:
    """contexto: o que aconteceu no jogo (notas dos marcadores). Nada é publicado: fica na tela e na área de transferência."""
    from services import llm_orchestrator as llm
    from skills.clipboard_ai import write_clipboard

    try:
        texto = llm.ask_text(titulos_prompt(tema) + contexto, max_tokens=500)
    except Exception as exc:  # noqa: BLE001
        log.exception("Estúdio: a IA não sugeriu os títulos")
        return SkillResult(ok=False, speech=llm.friendly_error(exc))
    titulos, desc, tags = titulos_partes(texto)
    if titulos:
        titulos, desc, tags = so_do_canal(titulos, desc, tags)
        if not titulos:
            return SkillResult(ok=False, speech="Os títulos que vieram fugiam da regra do canal, senhor, então descartei. Peça de novo.")
    if not titulos:
        return SkillResult(ok=False, speech="A inteligência artificial não devolveu os títulos desta vez, senhor. "
                                            "Tente de novo.")
    pronto = "\n".join(f"{n}. {t}" for n, t in enumerate(titulos, 1))
    if desc:
        pronto += f"\n\nDescrição: {desc}"
    if tags:
        pronto += f"\n\nTags: {tags}"
    copiado = write_clipboard(pronto)
    rows = [{"label": f"Título {n}", "value": t} for n, t in enumerate(titulos, 1)]
    if desc:
        rows.append({"label": "Descrição", "value": desc})
    if tags:
        rows.append({"label": "Tags", "value": tags})
    fim = " Já está tudo na área de transferência." if copiado else " Ficou na tela para o senhor copiar."
    return SkillResult(speech=f"{len(titulos)} títulos prontos, senhor. O primeiro: {titulos[0]}.{fim}",
                       cards=[{"type": "skill", "data": {"tag": "ESTÚDIO · TÍTULOS", "source": tema, "rows": rows}}])
