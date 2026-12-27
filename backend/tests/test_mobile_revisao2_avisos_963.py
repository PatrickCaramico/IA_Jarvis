"""V9.6.3 (mobile, revisão dos PRs 252 a 254): avisos, agenda e foto de segurança."""
import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core import runtime
from modules import access, alarms, celular, cloud_sync, lock_log, phone_feed, profiles, reminders
from skills import seguranca
from tests.test_mobile_avisos_963 import fila  # noqa: F401 - fixture

APP = Path(__file__).resolve().parents[2] / "mobile" / "android" / "src" / "com" / "patrick" / "jarvis"


def _daqui(**k):
    return (datetime.now() + timedelta(**k)).replace(second=0, microsecond=0)


# ------------------------------------------------------------------ 8. texto que sai do PC
def test_texto_sensivel_os_mesmos_casos_da_nuvem():
    for c in json.loads((Path(__file__).parent / "dados" / "lembretes_sensiveis.json").read_text(encoding="utf-8")):
        assert celular.texto_sensivel(c["texto"]) is c["sensivel"], c["texto"]


@pytest.mark.parametrize("texto", ["Tomar o remédio da pressão", "Consulta com a Dra. Marina"])
def test_lembrete_de_saude_nao_leva_o_texto_nem_na_fila_nem_na_agenda(fila, isolated_data, texto):  # noqa: F811
    n = runtime.notify("reminder", "Lembrete do JARVIS", f"Atenção, lembrete: {texto}.", categoria="lembrete")
    reminders.add_reminder(texto, _daqui(hours=2))
    alarms.add_alarm(_daqui(hours=3), [], texto)
    fora = json.dumps([n, celular.para_o_app()], ensure_ascii=False)
    assert "pressão" not in fora and "Marina" not in fora and "lembrete pessoal" in fora and "Está na hora" in fora


def test_lembrete_comum_vai_por_extenso(fila, isolated_data):  # noqa: F811
    assert "o pão" in runtime.notify("reminder", "Lembrete", "Comprar o pão", categoria="lembrete")["body"]
    reminders.add_reminder("comprar o pão", _daqui(hours=2))
    assert celular.agenda()[0]["corpo"] == "comprar o pão"


def test_saude_e_sem_categoria_saem_genericos(fila):  # noqa: F811
    assert "memória" not in runtime.notify("system", "Saúde", "A memória do JARVIS encheu.", categoria="saude")["body"]
    assert "Losartana" not in json.dumps(runtime.notify("reminder", "Losartana", "Hora da Losartana"))
    assert "reunião" not in runtime.notify("tipo_novo", "x", "reunião às 10")["body"]
    assert runtime.notify("handoff", "Do PC", "https://exemplo.com")["body"] == "https://exemplo.com"


# ------------------------------------------------------------------ 10. foto de segurança
def test_foto_fechada_com_visita_e_aberta_com_a_central_travada(isolated_data, monkeypatch):
    import main

    lock_log.INTRUDERS_DIR.mkdir(parents=True, exist_ok=True)
    (lock_log.INTRUDERS_DIR / "tentativa_20261224_100000.jpg").write_bytes(b"foto")

    def pede():
        return TestClient(main.app).get("/api/mobile/intruder-photo?name=tentativa_20261224_100000.jpg", headers={"X-Jarvis-Token": runtime.ACCESS_TOKEN}).status_code

    monkeypatch.setattr(access, "familia", lambda: "")
    for estado, familia, dono, espera in [(access.UNLOCKED, "", True, 200), (access.UNLOCKED, "ligada", True, 403), (access.UNLOCKED, "", False, 403),
                                          (access.GUEST, "", True, 403), (access.LOCKED, "", False, 200)]:
        monkeypatch.setattr(access, "effective_state", lambda e=estado: e)
        monkeypatch.setattr(access, "familia", lambda f=familia: f)
        monkeypatch.setattr(profiles, "is_owner_active", lambda d=dono: d)
        assert pede() == espera, (estado, familia, dono)


# ------------------------------------------------------------------ 11. agenda
def test_o_corte_de_30_itens_diz_ate_onde_a_lista_vale(isolated_data):
    for i in range(34):
        reminders.add_reminder(f"item {i}", _daqui(hours=1, minutes=i))
    app = celular.para_o_app()
    assert len(app["agenda"]) == 30 and app["ate"] == app["agenda"][-1]["quando"] - 1


def test_apagar_no_minuto_do_disparo_e_prova_e_tocar_nao_e(isolated_data, monkeypatch):
    agora = _daqui()
    r = reminders.add_reminder("apagado", agora)
    reminders.delete_reminder(r["id"])
    assert set(celular.para_o_app()["removidos"]) == {reminders.ref(r)}
    reminders.add_reminder("tocou", agora)
    monkeypatch.setattr(reminders, "_announcer", None)
    monkeypatch.setattr(reminders, "_due_hook", None)
    asyncio.run(reminders.check_pending_reminders())
    assert set(celular.para_o_app()["removidos"]) == {reminders.ref(r)}


def test_apagar_e_criar_enquanto_o_lembrete_fala_nao_se_perde(isolated_data, monkeypatch):
    agora = _daqui()
    fala, outro = reminders.add_reminder("falando", agora), reminders.add_reminder("outro", _daqui(hours=2))

    async def anuncia(msg):
        reminders.delete_reminder(outro["id"])
        reminders.add_reminder("novo", _daqui(hours=5))

    monkeypatch.setattr(reminders, "_announcer", anuncia)
    monkeypatch.setattr(reminders, "_due_hook", None)
    asyncio.run(reminders.check_pending_reminders())
    assert {r["texto"]: r["disparado"] for r in reminders.get_reminders(only_pending=False)} == {"falando": True, "novo": False}
    assert reminders.ref(outro) in celular.para_o_app()["removidos"] and reminders.ref(fala) not in celular.para_o_app()["removidos"]


def test_nao_salvou_nao_ha_prova_de_remocao(isolated_data, monkeypatch):
    a = alarms.add_alarm(_daqui(hours=3), [], "")

    def quebra(*a, **k):
        raise OSError("disco cheio")

    with monkeypatch.context() as m:
        m.setattr(Path, "write_text", quebra)
        with pytest.raises(OSError):
            alarms.delete_alarm(a["id"])
    assert celular.para_o_app()["removidos"] == []


def test_alarme_e_lembrete_estragados_nao_derrubam_a_agenda(isolated_data):
    alarms.add_alarm(_daqui(hours=3), [], "")
    alarms._PATH.write_text(json.dumps(json.loads(alarms._PATH.read_text(encoding="utf-8")) + [{"id": 9, "hora": "7h"}, "lixo"]), encoding="utf-8")  # noqa: SLF001
    reminders.add_reminder("bom", _daqui(hours=2))
    reminders._REMINDERS_PATH.write_text(json.dumps(reminders._load_reminders() + [None, {"texto": "sem data"}]), encoding="utf-8")  # noqa: SLF001
    assert [i["tipo"] for i in celular.para_o_app()["agenda"]] == ["lembrete", "alarme"]
    asyncio.run(alarms.check_due())
    reminders.add_reminder("mais um", _daqui(hours=4))
    assert len(celular.agenda()) == 3


# ------------------------------------------------------------------ 13. o resumo entrega tudo antes de andar
def test_a_central_recebe_a_fila_inteira(fila, monkeypatch):  # noqa: F811
    import main

    monkeypatch.setattr(access, "familia", lambda: "")
    monkeypatch.setattr(access, "effective_state", lambda *a, **k: access.UNLOCKED)
    for i in range(45):
        runtime.notify("news", "Manchete", f"número {'x' * i}")
    r = TestClient(main.app).get("/api/celular/avisos?desde=0", headers={"X-Jarvis-Token": runtime.ACCESS_TOKEN}).json()
    assert len(r["itens"]) == 45 and r["ultimo"] == r["itens"][-1]["id"]


# ------------------------------------------------------------------ 14. segurança: uma por hora, de verdade
def test_foto_uma_por_hora_com_qualquer_titulo(fila, monkeypatch):  # noqa: F811
    relogio = [1_800_000_000.0]
    monkeypatch.setattr(celular.time, "time", lambda: relogio[0])
    assert seguranca.avisar_celular("🚨 Rosto não reconhecido", "a", "tentativa_20261224_100000.jpg", agora=relogio[0])
    for minuto, titulo in [(30, "🚨 Tentativa de entrar"), (58, "Rosto não reconhecido")]:
        relogio[0] = 1_800_000_000.0 + minuto * 60
        assert runtime.notify("security", titulo, "b", photo="x.jpg", assunto="seguranca")["repetido"]
        assert not seguranca.avisar_celular(titulo, "b", "x.jpg", agora=relogio[0])
    relogio[0] = 1_800_000_000.0 + 3601
    assert seguranca.avisar_celular("🚨 Tentativa de entrar", "c", "x.jpg", agora=relogio[0]) and len(fila) == 2


def test_aviso_que_nao_entrou_na_fila_nao_gasta_o_episodio(fila, monkeypatch):  # noqa: F811
    with monkeypatch.context() as m:
        m.setattr(celular, "pedir", lambda *a: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            runtime.notify("system", "PC", "Processador em 95%.", categoria="cpu_high")
    assert not fila and runtime.notify("system", "PC", "Processador em 95%.", categoria="cpu_high")["id"]


# ------------------------------------------------------------------ nuvem
def test_foto_para_a_nuvem_leva_a_prova_e_o_modo_familia(isolated_data, monkeypatch):
    r = reminders.add_reminder("x", _daqui(hours=2))
    reminders.delete_reminder(r["id"])
    monkeypatch.setattr(access, "familia", lambda: "ligada")
    foto = cloud_sync.snapshot()
    assert set(foto["removidos"]) == {reminders.ref(r)} and foto["familia"] is True


# ------------------------------------------------------------------ 9, 12 e 15. a parte do Android que as Regras não cobrem
def _metodo(arquivo: str, comeco: str) -> str:
    fonte = (APP / arquivo).read_text(encoding="utf-8").replace("\r\n", "\n")
    i = fonte.index(comeco)
    return fonte[i:fonte.index("\n    }\n", i)]


def test_app_desconectar_nao_limpa_a_barra_inteira():
    fonte = (APP / "NotifyService.java").read_text(encoding="utf-8")
    assert "cancelAll()" not in fonte and "Regras.sai(" in _metodo("NotifyService.java", "static void esquecer(")
    conecta = _metodo("MainActivity.java", "private void connect(")
    assert conecta.index("KEY_URL") < conecta.index("esquecer(") < conecta.index("refeito(")


def test_app_guarda_antes_de_agendar_e_solta_o_que_nao_mostrou():
    gravar = _metodo("Lembretes.java", "private static void gravar(")
    assert gravar.index("putString(KEY_AGENDA") < gravar.index("am == null")
    assert "soltar(prefs, ref)" in _metodo("Lembretes.java", "public void onReceive(")
    um = _metodo("NotifyService.java", "private static boolean receberUm(")
    assert um.index("importante") < um.index("reivindicar") and "soltar" in um


def test_app_sem_fonte_nao_conta_falha_e_item_ruim_nao_para_o_cursor():
    conferir = _metodo("NotifyService.java", "private static void conferir(")
    assert conferir.index("não é falha") < conferir.index("podeAoAbrir") < conferir.index("consultarPc")
    receber = _metodo("NotifyService.java", "private static boolean receber(")
    assert receber.index("catch") < receber.index("putLong(cursor") < receber.index("Lembretes.receber")


def test_a_fila_do_celular_continua_do_mesmo_tamanho():
    assert phone_feed.KEEP == runtime.NOTIFY_FEED.maxlen == 50
