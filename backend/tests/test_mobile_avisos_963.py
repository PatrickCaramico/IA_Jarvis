"""V9.6.3 (mobile): o celular só toca pelo importante, uma vez por episódio, e o lembrete com hora marcada vai agendado para ele."""
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import runtime, safe_io
from modules import atencao, celular, phone_feed, reminders

ANDROID = Path(__file__).resolve().parents[2] / "mobile" / "android"
JAVA = ANDROID / "src" / "com" / "patrick" / "jarvis"


@pytest.fixture
def fila(isolated_data, monkeypatch):
    runtime.NOTIFY_FEED.clear()
    monkeypatch.setattr(runtime, "_feed_loaded", True)
    yield runtime.NOTIFY_FEED
    runtime.NOTIFY_FEED.clear()


def _envelhecer(segundos):
    safe_io.write_json(celular._PATH, {k: v - segundos for k, v in safe_io.read_json(celular._PATH).items()})  # noqa: SLF001


@pytest.mark.parametrize("tipo,categoria", [
    ("security", ""), ("security", "vigia"), ("announce", "entrega"), ("announce", "conta"), ("system", "cpu_high"), ("reminder", "lembrete"),
    ("reminder", ""), ("handoff", "")])
def test_o_que_importa_vira_notificacao(tipo, categoria):
    assert celular.nivel(tipo, categoria) == "importante"


@pytest.mark.parametrize("tipo,categoria", [("water", "agua"), ("news", ""), ("fan", ""), ("system", ""), ("announce", "foco"), ("announce", "missao")])
def test_o_resto_espera_o_app_abrir(tipo, categoria):
    assert celular.nivel(tipo, categoria) == "resumo"


def test_todo_item_da_fila_diz_o_nivel_e_o_que_abrir(fila):
    n = runtime.notify("announce", "Aviso", "Sua encomenda chegou.", categoria="entrega")
    assert n["nivel"] == "importante" and n["pedir"] == {"rotulo": "Ver encomendas", "frase": "minhas encomendas"}
    assert runtime.notify("water", "💧", "Hora da água.", categoria="agua")["nivel"] == "resumo"


def test_um_aviso_por_episodio(fila):
    a = runtime.notify("system", "PC", "Processador em 95%.", categoria="cpu_high")
    assert runtime.notify("system", "PC", "Processador em 97%.", categoria="cpu_high")["id"] == a["id"]
    assert len(fila) == 1
    assert runtime.notify("system", "PC", "Pouco espaço no disco.", categoria="pc")["id"] != a["id"]
    _envelhecer(celular.EPISODIO_S + 1)
    assert runtime.notify("system", "PC", "Processador em 96%.", categoria="cpu_high")["id"] != a["id"]


def test_lembretes_iguais_sao_dois_avisos(fila):
    assert runtime.notify("reminder", "Lembrete", "Tomar remédio")["id"] != runtime.notify("reminder", "Lembrete", "Tomar remédio")["id"]


def test_seguranca_avisa_de_novo_depois_de_uma_hora(fila):
    a = runtime.notify("security", "Alerta", "Alguém tentou entrar.")
    assert runtime.notify("security", "Alerta", "Alguém tentou entrar.")["id"] == a["id"]
    _envelhecer(3600)
    assert runtime.notify("security", "Alerta", "Alguém tentou entrar.")["id"] != a["id"]


def test_agenda_do_celular_so_com_o_que_vem_pela_frente(isolated_data):
    agora = datetime.now().replace(second=0, microsecond=0)
    perto = agora + timedelta(hours=2)
    reminders.add_reminder("ligar para a oficina", perto)
    reminders.add_reminder("daqui a um mês", agora + timedelta(days=30))
    itens = celular.agenda(agora)
    assert [i["corpo"] for i in itens] == ["ligar para a oficina"]
    assert itens[0]["ref"] == celular.ref(f"{perto:%Y-%m-%d %H:%M}", "ligar para a oficina") and itens[0]["quando"] == int(perto.timestamp() * 1000)


def test_agenda_de_outro_perfil_nao_apaga_a_do_dono(isolated_data, monkeypatch):
    from modules import profiles

    monkeypatch.setattr(profiles, "is_owner_active", lambda: False)
    assert celular.agenda() is None


def test_lembrete_mandado_para_o_resumo_nao_toca_no_celular(isolated_data, monkeypatch):
    reminders.add_reminder("x", datetime.now() + timedelta(hours=1))
    monkeypatch.setattr(atencao, "regra_do_dono", lambda cat: "resumo")
    assert celular.agenda() == []


def test_o_disparo_leva_a_mesma_identidade_que_o_celular_agendou(fila, monkeypatch):
    import asyncio

    alvo = datetime.now().replace(second=0, microsecond=0) - timedelta(minutes=1)
    r = reminders.add_reminder("beber água", alvo)

    async def fala(msg):
        runtime.notify("reminder", "Lembrete do JARVIS", msg, categoria="lembrete")

    monkeypatch.setattr(reminders, "_announcer", fala)
    monkeypatch.setattr(reminders, "_due_hook", None)
    asyncio.run(reminders.check_pending_reminders())
    assert fila[-1]["ref"] == reminders.ref({"data_hora": f"{alvo:%Y-%m-%d %H:%M}", "texto": r["texto"]})
    assert runtime.ref_do_aviso.get() == ""


def test_rota_do_app_manda_a_agenda_e_a_da_central_respeita_visita(fila, monkeypatch):
    import main
    from modules import access

    c = TestClient(main.app)
    chave = {"X-Jarvis-Token": runtime.ACCESS_TOKEN}
    runtime.notify("news", "📰", "Manchete")
    r = c.get("/api/mobile/notifications?since=-1", headers=chave).json()
    assert r["items"] == [] and r["agenda"] == []
    monkeypatch.setattr(access, "familia", lambda: "")
    monkeypatch.setattr(access, "effective_state", lambda *a, **k: access.UNLOCKED)
    assert c.get("/api/celular/avisos?desde=0", headers=chave).json()["itens"][-1]["body"] == "Manchete"
    monkeypatch.setattr(access, "familia", lambda: "ligada")
    assert c.get("/api/celular/avisos?desde=0", headers=chave).json()["itens"] == []


def test_fila_gravada_com_seguranca():
    fonte = Path(phone_feed.__file__).read_text(encoding="utf-8")
    assert "safe_io.write_json" in fonte and "write_text" not in fonte


def _java(nome):
    return (JAVA / nome).read_text(encoding="utf-8")


def test_app_sem_servico_sempre_ligado():
    ns = "{http://schemas.android.com/apk/res/android}"
    raiz = ET.parse(ANDROID / "AndroidManifest.xml").getroot()
    perms = {p.get(ns + "name") for p in raiz.iter("uses-permission")}
    assert not any("FOREGROUND_SERVICE" in p for p in perms)
    servico = next(s for s in raiz.iter("service") if s.get(ns + "name") == ".NotifyService")
    assert servico.get(ns + "permission") == "android.permission.BIND_JOB_SERVICE"
    fonte = _java("NotifyService.java")
    assert "startForeground" not in fonte and "setPeriodic(Economia.NORMAL_MS)" in fonte
    assert "NORMAL_MS = 15 * 60_000L" in _java("Economia.java") and "POUPANDO_MS = 60 * 60_000L" in _java("Economia.java")


def test_nenhuma_notificacao_fixa_nem_de_nuvem():
    """V9.6.4: fora de casa, o estado da nuvem é da tela. Na barra só o que é importante, e o aviso fixo antigo some ao atualizar."""
    todas = "".join(p.read_text(encoding="utf-8") for p in JAVA.glob("*.java"))
    assert "setOngoing(true)" not in todas and 'deleteNotificationChannel("jarvis_conexao")' in todas
    for frase in ("avisos pela nuvem", "Você está fora", "usando a nuvem", "Conectado ao PC"):
        assert frase not in todas
    # sessão vencida avisa uma vez por queda
    assert 'if (prefs.getBoolean("sessao_" + qual, false)) return;' in _java("NotifyService.java")


def test_app_em_dia_sem_versao_no_github_nao_vira_erro():
    fonte = _java("MainActivity.java")
    assert "nadaLa && pcRespondeu" in fonte and "checkGitHubRelease(manual, true)" in fonte
    assert fonte.count("checkGitHubRelease(manual, false)") == 3


def test_tocar_no_aviso_abre_o_aviso_e_nao_confia_no_endereco():
    assert "jarvis://aviso?id=" in _java("NotifyService.java")
    main_java = _java("MainActivity.java")
    trecho = main_java[main_java.index('"aviso".equals(uri.getHost())'):][:900]
    assert "NotifyService.guardado(this, id)" in trecho and not re.search(r'getQueryParameter\("(?:titulo|corpo|frase)', trecho)


def test_tela_bloqueada_do_celular_nao_mostra_o_conteudo():
    fonte = _java("NotifyService.java")
    assert "VISIBILITY_PRIVATE" in fonte and "Você tem um aviso." in fonte


def test_bateria_fraca_e_a_mesma_no_app_e_na_tela():
    js = (ANDROID.parents[1] / "frontend" / "src" / "utils" / "economia.js").read_text(encoding="utf-8")
    assert re.search(r"BATERIA_FRACA = (\d+)", js)[1] == re.search(r"BATERIA_FRACA = (\d+)", _java("Economia.java"))[1]
