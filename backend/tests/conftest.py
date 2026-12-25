"""Fixtures compartilhadas: isolam os arquivos de data/ em uma pasta temporária."""
import pytest

# V4.4: arquivos que o JARVIS GRAVA em data/. Em todo teste eles apontam para uma pasta temporária,
# para nenhum teste mexer nas configurações e nos registros reais do usuário. (Antes, um teste do
# Modo Torcedor desligava o modo no data/jarvis_settings.json de verdade.)
_WRITABLE = (
    ("access", "_RESUME_PATH", "retomar_apos_atualizar.json"),  # V8.12.2
    ("memory_index", "_DB_PATH", "memoria_busca.db"),  # V9.0
    ("atencao", "_PATH", "atencao.json"),  # V9.6.3
    ("ausencia", "_PATH", "ausencia.json"),  # V9.6.3
    ("festas", "_PATH", "festas.json"),  # V9.6.4
    ("microfone", "_PATH", "microfone.json"),  # V9.6.3
    ("modo_leve", "_PATH", "modo_leve.json"),  # V9.6.3
    ("recuperacao", "_PATH", "recuperacao.json"),  # V9.6.3
    ("consumo", "_PATH", "consumo.json"),  # V9.6.3
    ("anotacoes", "_PATH", "anotacoes.json"),  # V9.6.3
    ("atencao", "_FILA_PATH", "atencao_fila.json"),  # V9.6.3
    ("biblioteca_pdf", "_PATH", "biblioteca_pdf.json"),  # V9.6.2
    ("fundo_bloqueio", "_PATH", "fundo_bloqueio.jpg"),  # V9.6.2
    ("biblioteca_pdf", "_DIR", "biblioteca_pdf"),  # V9.6.2
    ("biblioteca_pdf", "_DB_PATH", "biblioteca_pdf.db"),  # V9.6.2
    ("prefs", "_SETTINGS_PATH", "jarvis_settings.json"),
    ("sports_provider", "CACHE_FILE", "fan_cache.json"),
    ("fan_mode", "NEWS_CACHE_FILE", "fan_news_cache.json"),
    ("lock_log", "LOG_PATH", "lock_log.json"),
    ("lock_pin", "PIN_PATH", "lock_pin.json"),
    # V9.6.1: o rosto cadastrado de verdade também fica fora. Antes, no PC do dono (com rosto), a central ficava
    # travada nos testes de rota (403) e eles só passavam no CI, onde não há rosto.
    ("face", "PHOTO_PATH", "profile.jpg"),
    ("face", "META_PATH", "profile.json"),
    ("lock_log", "INTRUDERS_DIR", "intrusos"),
    ("water", "DATA_FILE", "water_log.json"),
    ("reminders", "_REMINDERS_PATH", "lembretes.json"),
    ("alarms", "_PATH", "alarmes.json"),
    ("tasks", "_TASKS_PATH", "tarefas.json"),
    ("routine", "DATA_PATH", "rotina.json"),
    ("deep_search_quota", "_QUOTA_FILE", "deep_search_usage.json"),
    ("health", "HEALTH_FILE", "health_telemetry.json"),
    ("event_log", "_PATH", "eventos.json"),
    ("memory", "_PATH", "memoria.json"),
    ("whatsapp", "CONTACTS_PATH", "contatos.json"),
    ("finances", "DATA_PATH", "financas.json"),
    ("files", "UNDO_PATH", "organizacao_ultima.json"),
    ("shopping", "_PATH", "compras.json"),  # V6.0
    ("shopping", "HIST_PATH", "compras_historico.json"),  # V9.6.3
    ("ideas", "_PATH", "ideias.json"),  # V9.5.6
    ("device_keys", "_PATH", "chaves_aparelho.json"),  # V6.0
    ("news_alerts", "_PATH", "noticias_avisadas.json"),  # V6.5
    ("phrases", "_PATH", "frases_recentes.json"),  # V6.5.3
    ("celular", "_PATH", "celular_episodios.json"), ("celular", "_REMOVIDOS", "agenda_removidos.json"),  # V9.6.3 (mobile)
    ("phone_feed", "_PATH", "avisos_celular.json"),  # V6.5.4
    ("triggers", "_FIRED_PATH", "gatilhos_avisados.json"),  # V6.5.17
    ("wellbeing", "_PATH", "humor.json"),  # V6.7
    ("tools", "_TIMERS_PATH", "timers.json"),  # V6.7.1
    ("agents", "_PATH", "lugares.json"),  # V6.8
    ("device_access", "_PATH", "aparelhos.json"),  # V7.6
    ("cloud_sync", "_PATH", "nuvem_aplicadas.json"),  # V9.6.3 (mobile)
    ("tls", "_DIR", "tls"),  # V7.7
    ("agent_chat", "_PATH", "agentes_conversas.json"),  # V7.9
    ("fin_control", "_PATH", "financas_controle.json"),  # V7.10
    ("world_data", "_TLE_PATH", "olho_tle.json"),  # V7.11
    ("holo_extra", "_PATH", "holo_salvos.json"),  # V7.14
    ("desk", "_PATH", "desk.json"),  # V8.0
    ("desk", "_CLIP_PATH", "copiados.json"),
    ("desk_missions", "_PATH", "missoes.json"),  # V8.1
    ("world_data", "_PREFS_PATH", "olho_avisos.json"),
    ("lock_key", "_PATH", "tecla_acesso.json"),  # V9.4
    ("holo_avatar", "_PATH", "avatar_holo.png"),  # V9.4
    # V9.6: as contas de verdade ficam fora dos testes. Antes, os testes do briefing achavam o token do Spotify do
    # usuário e PAUSAVAM a música dele a cada rodada da suíte (e falhavam quando havia música tocando).
    ("spotify", "_TOKEN_PATH", "spotify_token.json"),
    ("google_calendar", "_TOKEN_PATH", "google_calendar_token.json"),
    ("primeiro_uso", "_PATH", "primeiro_uso.json"),  # V9.6.2: primeiro uso guiado
    ("saude", "_PATH", "saude.json"),  # V9.6.2: Saúde do JARVIS (resumo diário)
    ("saude", "LOGS", "logs"),  # V9.6.2: os testes nunca leem os registros de verdade (ligar, guardião, jarvis.log)
    ("datas_especiais", "_PATH", "datas_marcadas.json"),  # V9.6.5
    ("perfil_vivo", "_PATH", "perfil_vivo.json"),  # V9.6.2: perfil vivo e memória proativa
    ("ligar_desligar", "_PATH", "ligar_desligar.json"),  # V9.6.2: aviso de sistema ligado / desligando
    ("ligar_desligar", "AUDIO_DIR", "voz_ligar_desligar"),
    ("ligar_desligar", "LOGS", "logs"),  # marca da entrada no Windows e do desligamento
    ("palavra_jarvis", "_DUCK_PATH", "volume_antes_do_jarvis.json"),  # V9.6.2: música baixada no "Jarvis"
)
# V8.11: arquivos das Skills (módulo completo, em backend/skills/)
_WRITABLE_SKILLS = (
    ("skills.workspace", "_PATH", "workspaces.json"),
    ("skills.contas", "_PATH", "contas.json"),  # V9.6.3
    ("skills.aniversarios", "_PATH", "aniversarios_avisos.json"),  # V9.6.3
    ("skills.entregas", "_PATH", "entregas.json"),  # V9.6.3
    ("skills.despensa", "_PATH", "despensa.json"),  # V9.6.3
    ("skills.remedios", "_PATH", "remedios.json"),  # V9.6.3
    ("skills.assinaturas", "_PATH", "assinaturas.json"),  # V9.6.3
    ("skills.sono", "_PATH", "sono.json"),  # V9.6.3
    ("skills.foco", "_PATH", "foco.json"),  # V9.6.3
    ("skills.estudio", "_PATH", "estudio.json"),  # V9.6.3
    ("modules.rotinas_sugeridas", "_PATH", "rotinas_sugeridas.json"),  # V9.6.3
    ("modules.partida", "_PATH", "partida.json"),  # V9.6.3
    ("modules.ingles", "_PATH", "ingles.json"),  # V9.6.3
    ("modules.rota_ia", "_PATH", "gasto_ia.json"),  # V9.6.3
    ("modules.hud", "_PATH", "hud.json"),  # V9.6.3
    ("modules.caixa_entrada", "_PATH", "caixa_regras.json"),  # V9.6.3
    ("modules.caixa_entrada", "_ESTADO", "caixa_avisos.json"),
    ("modules.familia", "_PATH", "familia.json"),  # V9.6.3
    ("modules.familia", "_MEUS", "so_meu.json"),
    ("skills.guardiao_dados", "_PATH", "guardiao_dados.json"),  # V9.6.3
    ("skills.system_guard", "_PATH", "vigia_sistema.json"),
    ("skills.context_autopilot", "_PATH", "piloto_agenda.json"),
    ("skills.deep_brief", "_PATH", "dossies.json"),
    ("skills.deep_brief", "_DIR", "dossies"),
    ("skills.tempo_de_tela", "_PATH", "tempo_de_tela.json"),
    ("skills.navegador", "_PATH", "navegador.json"),  # V9.0
    ("skills.seguranca", "_PATH", "seguranca.json"),  # V9.3
    ("skills.modo_gravar", "_PATH", "gravacoes.json"),  # V9.4
    ("skills.onde_guardei", "_PATH", "objetos.json"),  # V9.6
    ("skills.me_avisa", "_PATH", "vigias.json"),  # V9.6
    ("skills.projeto", "_PATH", "projetos.json"),  # V9.6.1
    ("skills.rotinas", "_PATH", "rotinas_agenda.json"),  # V9.6.2
    ("skills.escalacao", "_PATH", "escalacao.json"),  # V9.6.2
    ("skills.saindo_chegando", "_PATH", "saida.json"),  # V9.6.2: saindo de casa / chegando
    ("core.missions.state", "_PATH", "missoes_jarvis.json"),  # V9.6.2: Missões do JARVIS (motor no core)
    ("skills.panorama_mercado", "_PATH", "mercado.json"),  # V9.6.2
    ("skills.tela_jarvis", "_PATH", "tela_jarvis.json"),  # V9.6.2: tela do JARVIS (monitor, toda pesquisa)
    ("skills.tela_jarvis", "_HIST_PATH", "pesquisas_tela.json"),  # V9.6.2: pesquisas salvas da tela do JARVIS
    ("skills.tela_jarvis.browser", "PROFILE_DIR", "chrome_jarvis_tela"),  # V9.6.2: perfil do navegador dela
)


@pytest.fixture(autouse=True)
def _protect_real_data(tmp_path_factory, monkeypatch):
    import importlib

    base = tmp_path_factory.mktemp("data")
    from modules import profiles

    monkeypatch.setattr(profiles, "REGISTRY_PATH", base / "perfis.json")
    monkeypatch.setattr(profiles, "PROFILES_DIR", base / "perfis")
    for module_name, attr, filename in _WRITABLE:
        module = importlib.import_module(f"modules.{module_name}")
        if hasattr(module, attr):
            monkeypatch.setattr(module, attr, base / filename)
    for module_name, attr, filename in _WRITABLE_SKILLS:
        module = importlib.import_module(module_name)
        if hasattr(module, attr):
            monkeypatch.setattr(module, attr, base / filename)
    from core import watchers
    from modules import atencao, autostart, device_access, ingles, partida, rota_ia

    from modules import festas, modo_gamer, phrases, rede

    monkeypatch.setattr(festas, "_montada", "")
    monkeypatch.setattr(festas, "_vista", "")
    monkeypatch.setattr(festas, "manha_de_festa", lambda now: False)  # rodar os testes em 25/12 não muda o briefing deles
    monkeypatch.setattr(phrases, "VARIAR", False)  # V9.6.5: cada teste confere a frase de sempre; a variação tem teste próprio

    monkeypatch.setattr(modo_gamer, "_toast", lambda titulo, corpo: None)  # V9.6.3: nenhum teste notifica o Windows de verdade
    monkeypatch.setattr(rede, "sem_internet", lambda: False)  # V9.6.3: nenhum teste depende da internet deste PC
    rede._cache.update(em=0.0, fora=False)  # noqa: SLF001
    from modules import tools

    tools._timers.clear()  # noqa: SLF001 - V9.6.3: o timer e o contador de um teste passavam para o seguinte
    tools._timer_seq = 0  # noqa: SLF001
    # V9.6.3: os testes não dependem da hora nem do que está em tela cheia neste PC
    monkeypatch.setattr(atencao, "_em_tela_cheia", lambda: False)
    monkeypatch.setattr(atencao, "_presente", lambda: True)
    monkeypatch.setattr(partida, "jogo_da_frente", lambda: "")
    atencao._reservados.clear()  # noqa: SLF001
    partida.esquecer()  # V9.6.3: a partida de um teste não segue no outro
    ingles.fechar()
    rota_ia.esquecer()
    monkeypatch.setattr(atencao, "_agora_sp", lambda: __import__("datetime").datetime(2026, 12, 22, 12, 0))
    watchers._voz.update(ultima=0.0, fila=[], tarefa=None)  # noqa: SLF001
    # V9.6: nenhum teste lê nem grava a inicialização de verdade do Windows (registro StartupApproved)
    monkeypatch.setattr(autostart, "_read_approved", lambda: None)

    def _no_registry_write(value):
        raise AssertionError("teste tentou gravar no registro do Windows")

    monkeypatch.setattr(autostart, "_write_approved", _no_registry_write)
    # V9.6.1: a entrada reserva (HKCU\\...\\Run) fica num registro falso, em memória
    fake_run: dict = {}
    monkeypatch.setattr(autostart, "_read_run", lambda: fake_run.get("cmd"))
    monkeypatch.setattr(autostart, "_write_run",
                        lambda cmd: fake_run.pop("cmd", None) if cmd is None else fake_run.__setitem__("cmd", cmd))
    monkeypatch.setattr(autostart, "_read_run_approved", lambda: None)
    monkeypatch.setattr(autostart, "_write_run_approved", _no_registry_write)
    # V9.6.2: a tarefa agendada também é falsa, e o registro local do ligar_jarvis vai para a pasta temporária
    # (antes, os testes que rodam o ligar_jarvis.main deixavam linhas no %LOCALAPPDATA%\\JARVIS\\ligar.log de verdade)
    fake_task: dict = {}
    monkeypatch.setattr(autostart, "_task_exists", lambda: "args" in fake_task)
    monkeypatch.setattr(autostart, "_register_task", lambda exe, args: fake_task.update(exe=exe, args=args) or True)
    monkeypatch.setattr(autostart, "_unregister_task", lambda: fake_task.clear() or True)
    monkeypatch.setattr(autostart, "shortcut_uses_onedrive_python", lambda: False)
    monkeypatch.setenv("LOCALAPPDATA", str(base / "LocalAppData"))
    from modules import saude

    from modules import ausencia, autodiagnostico, consumo, protocols, rotina_previa

    monkeypatch.setattr(protocols, "_volume", lambda: 50)  # V9.6.3: nenhum teste lê o volume deste PC
    rotina_previa.reset_for_tests()
    ausencia.reset_for_tests()  # V9.6.3: a última batida fica em memória
    from modules import hud
    from skills import hud as hud_skill

    hud.reset_for_tests()
    monkeypatch.setattr(hud_skill, "_desktop", lambda: None)  # nenhum teste abre janela neste PC

    # V9.6.3: nenhum teste testa a internet, a IA ou o microfone de verdade; quem precisa põe as suas verificações
    monkeypatch.setattr(autodiagnostico, "VERIFICACOES", ())
    autodiagnostico.reset_for_tests()
    consumo.reset_for_tests()
    from modules import modo_leve

    from modules import recuperacao

    recuperacao.reset_for_tests()
    monkeypatch.setattr(recuperacao, "_pode_ligar_ouvido", lambda: False)  # nenhum teste abre o ouvido neste PC
    modo_leve.reset_for_tests()  # V9.6.3: a bateria, a fila e o tamanho deste PC não entram nos testes
    monkeypatch.setattr(modo_leve, "_na_bateria", lambda: False)
    monkeypatch.setattr(modo_leve, "_pc_fraco", lambda: False)
    # V9.6.2: nada de ler os eventos do Windows nem o explorer.exe de verdade (Saúde do JARVIS)
    monkeypatch.setattr(saude, "windows_logons", lambda days=14: [])
    monkeypatch.setattr(saude, "current_logon", lambda: None)
    saude.reset_for_tests()
    from modules import palavra_jarvis

    # V9.6.2: nenhum teste baixa (ou devolve) o volume de um programa de verdade (o Spotify do senhor)
    monkeypatch.setattr(palavra_jarvis, "_sessions", lambda: [])
    palavra_jarvis.reset_for_tests()
    from modules import microfone

    microfone.reset_for_tests()  # V9.6.3
    from modules import diario_saude

    diario_saude.fechar()  # V9.6.3 (Baymax): relato de dor aberto por outro teste
    device_access.reset_for_tests()  # V7.6: cache em memória dos aparelhos
    monkeypatch.delenv("JARVIS_NUVEM_CHAVE", raising=False)  # V9.6.3 (mobile): "desconectar todos" nunca chega à nuvem de verdade
    from modules import acoes

    # V9.6.3: histórico de ações e a foto dos dados para o desfazer ficam na pasta temporária
    monkeypatch.setattr(acoes, "_PATH", base / "acoes.json")
    monkeypatch.setattr(acoes, "PASTA", base)
    monkeypatch.setattr(acoes, "SNAP_DIR", base / "acoes_desfazer")
    from modules import lock_key
    from skills import modo_gravar

    lock_key.reset_for_tests()  # V9.4: contagem de teclas erradas em memória
    from modules import auto_update

    auto_update.reset_for_tests()  # V9.4.1: aviso/adiamento da atualização automática
    from modules import news_preview

    # V9.6.2: o briefing não busca a imagem das notícias na internet durante os testes (os testes da prévia ligam)
    monkeypatch.setattr(news_preview, "ENABLED", False)
    news_preview.reset_for_tests()
    from modules import perfil_vivo

    perfil_vivo.reset_for_tests()  # V9.6.2: o "último fato anotado" (para o "não guarda mais isso") fica em memória
    modo_gravar.reset_for_tests()  # V9.4: cópia em memória das rotinas gravadas
    from skills.tela_jarvis import browser as tela_browser

    tela_browser.forget()  # V9.6.2: "volta", "rola"... não podem vazar de um teste da tela do JARVIS para outro
    monkeypatch.setattr(settings_module(), "ACCESS_TOKEN_FILE", base / "access_token.txt")
    # V9.6.2: o cofre de chaves de verdade (data/cofre.json) fica fora; e o que um teste guardar no cofre (que também
    # vai para os.environ) é desfeito no fim, para não vazar uma chave falsa para o próximo teste
    import os

    from config import cofre

    monkeypatch.setattr(cofre, "_PATH", base / "cofre.json")
    # V9.6.2: os testes do ligar_jarvis.main("--logon") nunca abrem o app/a central de verdade (nem esperam por eles)
    import sys

    ligar = sys.modules.get("ligar_jarvis")
    if ligar is not None and hasattr(ligar, "abrir_ao_entrar"):
        monkeypatch.setattr(ligar, "abrir_ao_entrar", lambda *a, **k: "teste")
    if ligar is not None and hasattr(ligar, "ENTRADA_MARCA"):
        # V9.6.2: a marca da entrada no Windows e a do desligamento ficam na pasta temporária
        monkeypatch.setattr(ligar, "ENTRADA_MARCA", base / "logs" / "entrada_windows.json")
        monkeypatch.setattr(ligar, "DESLIGANDO_FLAG", base / "logs" / "desligando.flag")
    from modules import ligar_desligar

    ligar_desligar.reset_for_tests()
    # V9.6.2: testes que sobem o lifespan nunca criam a janela de aviso de desligamento de verdade
    monkeypatch.setattr(ligar_desligar, "_janela_de_aviso", lambda despedida: None)

    async def _sem_servico() -> None:  # nem fala, nem gera a voz da despedida pela internet nos testes do lifespan
        return None

    monkeypatch.setattr(ligar_desligar, "servico", _sem_servico)
    env_antes = {n: os.environ.get(n) for n in cofre.NOMES}
    yield
    for nome, valor in env_antes.items():
        if valor is None:
            os.environ.pop(nome, None)
        else:
            os.environ[nome] = valor
    device_access.reset_for_tests()


def settings_module():
    from config import settings

    return settings


@pytest.fixture
def isolated_data(tmp_path, monkeypatch):
    """Redireciona os arquivos persistentes usados pelas funções de bloqueio para tmp_path."""
    from modules import access, face, lock_log, lock_pin, prefs, water

    monkeypatch.setattr(lock_pin, "PIN_PATH", tmp_path / "lock_pin.json")
    monkeypatch.setattr(lock_log, "LOG_PATH", tmp_path / "lock_log.json")
    monkeypatch.setattr(lock_log, "INTRUDERS_DIR", tmp_path / "intruders")
    monkeypatch.setattr(prefs, "_SETTINGS_PATH", tmp_path / "jarvis_settings.json")
    monkeypatch.setattr(face, "PHOTO_PATH", tmp_path / "profile.jpg")
    monkeypatch.setattr(face, "META_PATH", tmp_path / "profile.json")
    monkeypatch.setattr(water, "DATA_FILE", tmp_path / "water_log.json")
    access.reset_for_tests(access.LOCKED)
    yield tmp_path
    access.reset_for_tests(access.LOCKED)


@pytest.fixture
def credentials(monkeypatch):
    """V6.7.1: finge um perfil cadastrado (rosto/PIN), para o bloqueio valer de verdade nos testes.

    Sem isso, os testes de "bloqueado" dependiam de existir uma foto real em data/ (passavam no PC do
    dono e falhavam no CI).
    """
    from modules import access

    monkeypatch.setattr(access, "_has_credentials", lambda: True)


@pytest.fixture
def real_skills():
    """V8.11: catálogo só com as Skills reais de backend/skills/, central liberada e sem pergunta pendente."""
    from core import session
    from core.skills import registry
    from modules import access

    registry.reset_for_tests()
    names = registry.use_package_skills()
    from skills import voz_natural

    voz_natural._ultimo.clear()  # noqa: SLF001 - V9.6.3: o pedido de outro teste não é "o anterior"
    access.reset_for_tests(access.UNLOCKED)
    session.pending_action = None
    session.busy = False
    yield names
    registry.reset_for_tests()
    session.pending_action = None
    access.reset_for_tests(access.LOCKED)


class FakeWindowsOs:
    """V9.6.3: um "os" que diz ser Windows só para o módulo testado. Trocar o os.name do Python inteiro (como alguns
    testes faziam) quebrava o Linux do CI: o pathlib passava a criar WindowsPath e o pytest caía (INTERNALERROR)."""

    name = "nt"

    def __getattr__(self, attr):
        import os

        return getattr(os, attr)


@pytest.fixture
def pretend_windows(monkeypatch):
    """pretend_windows(modulo1, modulo2...): cada módulo passa a ver os.name == "nt". Devolve o os falso."""

    def apply(*modules):
        fake = FakeWindowsOs()
        for mod in modules:
            monkeypatch.setattr(mod, "os", fake)
        return fake

    return apply
