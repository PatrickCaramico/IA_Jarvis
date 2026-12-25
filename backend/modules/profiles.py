"""V4.5: perfis locais por pessoa (rosto + PIN), guardados só neste PC.

- O perfil principal ("dono") é o de sempre: usa os arquivos da raiz de data/ (nada é migrado).
- Cada pessoa nova ganha data/perfis/<id>/ com os PRÓPRIOS arquivos pessoais: preferências,
  rosto, PIN, memória, tarefas, lembretes, rotina, notas, atalhos, "sobre mim", tokens do Google e
  do Spotify, eventos, água e saúde. Uma pessoa não vê os dados da outra.
- Continuam do PC (comuns): registro de bloqueio, token de acesso, cache do futebol e as chaves de IA.
- Quem entra (rosto ou PIN) vira o perfil ativo; ao bloquear, o PC volta para o perfil principal.
- Criar perfil novo pede o PIN do dono (se o dono tiver PIN) ou a central do dono liberada.

Troca de perfil = apontar os caminhos dos módulos para a pasta da pessoa (os módulos leem os
caminhos a cada chamada). É um PC de uso pessoal: um perfil ativo por vez.
"""
from __future__ import annotations

import contextvars
import importlib
import json
import logging
import re
import threading
import time
import unicodedata
from pathlib import Path
from typing import Any, Optional

from config import settings
from core.safe_io import replace_file

log = logging.getLogger("jarvis.profiles")

OWNER_ID = "dono"
REGISTRY_PATH: Path = settings.DATA_DIR / "perfis.json"
PROFILES_DIR: Path = settings.DATA_DIR / "perfis"
MAX_PROFILES = 8

# (módulo, atributo, arquivo): tudo o que é pessoal e muda de pessoa para pessoa
PERSONAL_FILES: tuple[tuple[str, str, str], ...] = (
    ("prefs", "_SETTINGS_PATH", "jarvis_settings.json"),
    ("face", "PHOTO_PATH", "profile.jpg"),
    ("face", "META_PATH", "profile.json"),
    ("lock_pin", "PIN_PATH", "lock_pin.json"),
    ("memory", "_PATH", "memoria.json"),
    ("tasks", "_TASKS_PATH", "tarefas.json"),
    ("reminders", "_REMINDERS_PATH", "lembretes.json"),
    ("alarms", "_PATH", "alarmes.json"),
    ("routine", "DATA_PATH", "rotina.json"),
    ("anotacoes", "_PATH", "anotacoes.json"),        # V9.6.3: saiu de tools
    ("tools", "_SHORTCUTS_PATH", "atalhos.json"),
    ("about", "PATH", "sobre_mim.txt"),
    ("google_calendar", "_TOKEN_PATH", "google_calendar_token.json"),
    ("spotify", "_TOKEN_PATH", "spotify_token.json"),
    ("event_log", "_PATH", "eventos.json"),
    ("water", "DATA_FILE", "water_log.json"),
    ("health", "HEALTH_FILE", "health_telemetry.json"),
    ("files", "UNDO_PATH", "organizacao_ultima.json"),
    ("quick_replies", "CUSTOM_PATH", "respostas.json"),
    ("whatsapp", "CONTACTS_PATH", "contatos.json"),  # V4.5
    ("finances", "DATA_PATH", "financas.json"),       # V4.5
    ("shopping", "_PATH", "compras.json"),            # V6.0: lista de compras
    ("wellbeing", "_PATH", "humor.json"),             # V6.7: registro de humor
    ("agents", "_PATH", "lugares.json"),              # V6.8: lugares do agente de rotas
    ("skills.onde_guardei", "_PATH", "objetos.json"),  # V9.6: onde cada pessoa guardou as coisas
    ("perfil_vivo", "_PATH", "perfil_vivo.json"),     # V9.6.2: o que o JARVIS sabe de cada pessoa
    # V9.6.3 (Modo Família): estes eram um só para todos os perfis; quem entrasse via o que era do outro
    ("familia", "_MEUS", "so_meu.json"),
    ("acoes", "_PATH", "acoes.json"),
    ("acoes", "PASTA", ""),                           # o "desfaz" só mexe nos arquivos da própria pessoa
    ("acoes", "SNAP_DIR", "acoes_desfazer"),
    ("memory_index", "_DB_PATH", "memoria_busca.db"),
    ("atencao", "_PATH", "atencao.json"),
    ("atencao", "_FILA_PATH", "atencao_fila.json"),
    ("shopping", "HIST_PATH", "compras_historico.json"),
    ("ideas", "_PATH", "ideias.json"),
    ("agent_chat", "_PATH", "agentes_conversas.json"),
    ("fin_control", "_PATH", "financas_controle.json"),
    ("desk", "_PATH", "desk.json"),
    ("desk", "_CLIP_PATH", "copiados.json"),
    ("desk_missions", "_PATH", "missoes.json"),
    ("holo_extra", "_PATH", "holo_salvos.json"),
    ("rotinas_sugeridas", "_PATH", "rotinas_sugeridas.json"),
    ("biblioteca_pdf", "_PATH", "biblioteca_pdf.json"),
    ("biblioteca_pdf", "_DIR", "biblioteca_pdf"),
    ("biblioteca_pdf", "_DB_PATH", "biblioteca_pdf.db"),
    ("skills.contas", "_PATH", "contas.json"),
    ("skills.assinaturas", "_PATH", "assinaturas.json"),
    ("skills.aniversarios", "_PATH", "aniversarios_avisos.json"),
    ("skills.entregas", "_PATH", "entregas.json"),
    ("skills.despensa", "_PATH", "despensa.json"),
    ("skills.remedios", "_PATH", "remedios.json"),
    ("skills.sono", "_PATH", "sono.json"),
    ("skills.estudio", "_PATH", "estudio.json"),
    ("datas_especiais", "_PATH", "datas_marcadas.json"),
    ("partida", "_PATH", "partida.json"),
    ("ingles", "_PATH", "ingles.json"),
    ("skills.foco", "_PATH", "foco.json"),
    ("skills.modo_gravar", "_PATH", "gravacoes.json"),
    ("skills.context_autopilot", "_PATH", "piloto_agenda.json"),
    ("skills.deep_brief", "_PATH", "dossies.json"),
    ("skills.deep_brief", "_DIR", "dossies"),
    ("skills.rotinas", "_PATH", "rotinas_agenda.json"),
    ("skills.tela_jarvis", "_HIST_PATH", "pesquisas_tela.json"),
    ("skills.tempo_de_tela", "_PATH", "tempo_de_tela.json"),
    ("skills.me_avisa", "_PATH", "vigias.json"),
    ("skills.projeto", "_PATH", "projetos.json"),
    ("core.missions.state", "_PATH", "missoes_jarvis.json"),
)

_lock = threading.RLock()
_active = OWNER_ID


def _base(profile_id: str) -> Path:
    return settings.DATA_DIR if profile_id == OWNER_ID else PROFILES_DIR / profile_id


def _load() -> dict[str, Any]:
    try:
        data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("profiles"), dict):
            data["profiles"].setdefault(OWNER_ID, {"name": "", "created": ""})
            return data
    except (OSError, ValueError):
        pass
    return {"profiles": {OWNER_ID: {"name": "", "created": ""}}}


def _save(data: dict[str, Any]) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = REGISTRY_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    replace_file(tmp, REGISTRY_PATH)  # V8.3.2: resiste ao OneDrive


def module_of(module_name: str):
    """V9.6: "prefs" = modules.prefs; com ponto ("skills.onde_guardei"), o caminho completo (arquivos das Skills)."""
    return importlib.import_module(module_name if "." in module_name else f"modules.{module_name}")


def _point_modules_to(profile_id: str) -> None:
    base = _base(profile_id)
    for module_name, attr, filename in PERSONAL_FILES:
        try:
            module = module_of(module_name)
        except Exception:  # noqa: BLE001 - módulo opcional (ex.: sem dependência instalada)
            continue
        if hasattr(module, attr):
            setattr(module, attr, base / filename)


def _esquecer_o_anterior() -> None:
    """V9.6.3: o que ficou na memória do programa também é da pessoa que saiu: a conversa (iria para a IA), o "sim"
    pendente, o último pedido, a agenda e a música já lidas."""
    from core import session

    session.history.clear()
    session.pending_action = None
    session.pending_deep_search_query = None
    session.last_search_query = ""

    def zera_foco(m) -> None:
        m._foco.update(id=type(m._foco["id"])(), ts=0.0)  # noqa: SLF001

    limpezas = {
        "hud": lambda m: m._cache.clear(),  # noqa: SLF001
        "anotacoes": zera_foco, "perfil_vivo": lambda m: (
            zera_foco(m), m._usados.update(ids=[], ts=0.0), m._last_added.update(id="", texto="")),  # noqa: SLF001
        "atencao": lambda m: m._reservados.clear(),  # noqa: SLF001
        "partida": lambda m: m.esquecer(),
        "ingles": lambda m: m.fechar(),
        "diario_saude": lambda m: m.fechar(),
        "rota_ia": lambda m: m.esquecer(),
        "caixa_entrada": lambda m: (m._nomes.clear(), m._citados.clear()),  # noqa: SLF001
        "skills.voz_natural": lambda m: m._ultimo.clear(),  # noqa: SLF001
        "skills.context_autopilot": lambda m: m._events_cache.update(at=0.0, items=[]),  # noqa: SLF001
        "skills.modo_gravar": lambda m: setattr(m, "_state", None),
        "skills.tempo_de_tela": lambda m: m._pending.clear(),  # noqa: SLF001
    }
    for nome, limpa in limpezas.items():
        try:
            limpa(module_of(nome))
        except Exception:  # noqa: BLE001 - um módulo com problema não impede a troca, mas o motivo fica no log
            log.exception("Troca de perfil: não consegui limpar a memória de %s", nome)


def active_id() -> str:
    return _active


# V9.6.3: de quem é o aviso que está saindo. O timer da Lara pode acabar com o perfil do dono já de volta: quem decide se
# ele vai para o celular é quem o criou, não quem está na central na hora.
ORIGEM: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("origem_do_aviso", default=None)


def origem() -> str:
    return ORIGEM.get() or _active


def is_owner_active() -> bool:
    return _active == OWNER_ID


def activate(profile_id: str) -> str:
    """Torna `profile_id` o perfil ativo (desconhecido -> dono). Devolve o id ativo."""
    global _active
    with _lock:
        if profile_id not in _load()["profiles"]:
            profile_id = OWNER_ID
        if profile_id != _active:
            _point_modules_to(profile_id)
            _active = profile_id
            _esquecer_o_anterior()
            log.info("Perfil ativo: %s", profile_id)
        return _active


def activate_owner() -> None:
    activate(OWNER_ID)


def _has(profile_id: str, filename: str) -> bool:
    p = _base(profile_id) / filename
    return p.exists() and p.stat().st_size > 0


def _name(profile_id: str, meta: dict[str, Any]) -> str:
    try:
        n = json.loads((_base(profile_id) / "profile.json").read_text(encoding="utf-8")).get("name", "")
    except (OSError, ValueError):
        n = ""
    return (n or meta.get("name") or ("Principal" if profile_id == OWNER_ID else "Pessoa")).strip()


def list_profiles() -> list[dict[str, Any]]:
    """Todos os perfis (uso interno e da central liberada; não vai para a tela de bloqueio)."""
    out = []
    for pid, meta in _load()["profiles"].items():
        out.append({
            "id": pid,
            "name": _name(pid, meta),
            "is_owner": pid == OWNER_ID,
            "has_photo": _has(pid, "profile.jpg"),
            "has_pin": _has(pid, "lock_pin.json"),
            "created": meta.get("created", ""),
            "active": pid == _active,
        })
    out.sort(key=lambda p: (not p["is_owner"], p["created"]))
    return out


def count() -> int:
    return len(_load()["profiles"])


def face_refs() -> list[tuple[str, Path]]:
    """Fotos de referência de todos os perfis que têm rosto cadastrado."""
    return [(p["id"], _base(p["id"]) / "profile.jpg") for p in list_profiles() if p["has_photo"]]


def pin_paths() -> list[tuple[str, Path]]:
    return [(p["id"], _base(p["id"]) / "lock_pin.json") for p in list_profiles() if p["has_pin"]]


def _slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:24] or "pessoa"
    return s


def create(name: str) -> str:
    """Cria a pasta e o registro de um perfil novo. Devolve o id (ainda sem foto nem PIN)."""
    name = (name or "").strip()
    if not name:
        raise ValueError("Diga o nome da pessoa.")
    with _lock:
        data = _load()
        if len(data["profiles"]) >= MAX_PROFILES:
            raise ValueError(f"Limite de {MAX_PROFILES} perfis neste PC.")
        base_id = _slug(name)
        pid, n = base_id, 2
        while pid in data["profiles"] or pid == OWNER_ID:
            pid, n = f"{base_id}-{n}", n + 1
        (PROFILES_DIR / pid).mkdir(parents=True, exist_ok=True)
        data["profiles"][pid] = {"name": name, "created": time.strftime("%Y-%m-%dT%H:%M:%S")}
        _save(data)
        return pid


def delete(profile_id: str) -> None:
    """Remove um perfil (nunca o principal). Apaga a pasta dele."""
    import shutil

    if profile_id == OWNER_ID:
        raise ValueError("O perfil principal não pode ser removido.")
    with _lock:
        data = _load()
        if profile_id not in data["profiles"]:
            raise ValueError("Perfil não encontrado.")
        if _active == profile_id:
            activate_owner()
        data["profiles"].pop(profile_id)
        _save(data)
        folder = PROFILES_DIR / profile_id
        if folder.exists() and folder.resolve().parent == PROFILES_DIR.resolve():
            shutil.rmtree(folder, ignore_errors=True)


def owner_pin_ok(pin: Optional[str]) -> bool:
    """Confere o PIN do dono sem mudar o perfil ativo nem as tentativas de quem estiver ativo."""
    from modules import lock_pin

    owner_pin_path = _base(OWNER_ID) / "lock_pin.json"
    if not owner_pin_path.exists():
        return True  # dono sem PIN: não há o que conferir
    if not pin:
        return False
    with _lock:
        previous = lock_pin.PIN_PATH
        try:
            lock_pin.PIN_PATH = owner_pin_path
            return bool(lock_pin.verify(pin).get("verified"))
        finally:
            lock_pin.PIN_PATH = previous


def match_pin(pin: str) -> Optional[str]:
    """Descobre de quem é o PIN, sem gastar tentativas de ninguém (só leitura)."""
    from modules import lock_pin

    for pid, path in pin_paths():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if float(data.get("locked_until") or 0) > time.time():
            continue
        try:
            if lock_pin._check(data, pin):  # noqa: SLF001 - comparação constante, sem efeito colateral
                return pid
        except Exception:  # noqa: BLE001
            continue
    return None
