"""V9.6.3 (mobile, revisão dos PRs 248 a 251): avisos, agenda e sincronização do celular."""
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from core import runtime
from modules import alarms, atencao, celular, cloud_sync, device_access, reminders
from tests.test_mobile_avisos_963 import fila  # noqa: F401 - fixture


# ------------------------------------------------------------------ 6. texto que pode sair do PC
def test_toda_categoria_diz_se_o_texto_pode_sair():
    """Categoria nova: ponha em TEXTO_ABERTO ou TEXTO_FECHADO (sem isso ela já sai genérica)."""
    assert set(atencao.CATEGORIAS) == celular.TEXTO_ABERTO | set(celular.TEXTO_FECHADO)
    assert not celular.TEXTO_ABERTO & set(celular.TEXTO_FECHADO)


@pytest.mark.parametrize("cat", ["remedio", "microfone", "vigia", "familia", "checkin", "categoria_nova"])
def test_aviso_sensivel_sai_sem_o_texto(fila, cat):  # noqa: F811
    n = runtime.notify("trigger", "Losartana", "Hora da losartana 50 mg.", categoria=cat)
    assert "osartana" not in json.dumps(n) and n["body"]
    assert runtime.notify("trigger", "Conta", "A conta de luz vence hoje.", categoria="conta")["body"] == "A conta de luz vence hoje."


# ------------------------------------------------------------------ 7. agenda
def _daqui(**k):
    return (datetime.now() + timedelta(**k)).replace(second=0, microsecond=0)


def test_a_agenda_do_pc_leva_os_alarmes_e_a_regra_de_lembrete_nao_os_cala(isolated_data, monkeypatch):
    reminders.add_reminder("reunião", _daqui(hours=2))
    alarms.add_alarm(_daqui(hours=3), [], "")
    app = celular.para_o_app()
    assert [i["tipo"] for i in app["agenda"]] == ["lembrete", "alarme"] and app["calar"] == []
    monkeypatch.setattr(atencao, "regra_do_dono", lambda cat: "resumo")
    app = celular.para_o_app()
    assert [i["tipo"] for i in app["agenda"]] == ["alarme"] and app["calar"] == ["lembrete"]


def test_apagar_ou_adiar_no_pc_vira_prova_para_o_celular(isolated_data):
    r = reminders.add_reminder("reunião", _daqui(hours=2))
    a = alarms.add_alarm(_daqui(hours=3), [], "")
    assert celular.para_o_app()["removidos"] == []
    antes = [i["ref"] for i in celular.agenda()]
    reminders.postpone_by_id(r["id"], 300)
    alarms.delete_alarm(a["id"])
    app = celular.para_o_app()
    assert set(app["removidos"]) == set(antes) and len(app["agenda"]) == 1


def test_identidade_sem_texto_e_igual_a_da_nuvem():
    casos = json.loads((Path(__file__).parent / "dados" / "refs_agenda.json").read_text(encoding="utf-8"))
    for c in casos:
        assert celular.ref(c["quando"], c["texto"]) == c["ref"]
        assert len(c["ref"]) == 20 and c["ref"].isalnum()


# ------------------------------------------------------------------ 8. um aviso por episódio
def test_o_episodio_vale_depois_de_reiniciar(fila):  # noqa: F811
    assert runtime.notify("system", "PC", "Processador em 95%.", categoria="cpu_high")["id"]
    fila.clear()  # a fila já esqueceu, ou o JARVIS reiniciou
    assert runtime.notify("system", "PC", "Processador em 97%.", categoria="cpu_high")["id"] == 0
    assert not fila


def test_recado_com_categoria_segue_o_episodio(fila):  # noqa: F811
    assert runtime.notify("announce", "Contas", "A luz vence hoje: R$ 80.", categoria="conta")["id"]
    runtime.notify("announce", "Contas", "A luz vence hoje: R$ 80.", categoria="conta")
    runtime.notify("announce", "Contas", "A água vence hoje: R$ 50.", categoria="conta")
    runtime.notify("announce", "Aviso", "O jantar está pronto.")
    runtime.notify("announce", "Aviso", "O jantar está pronto.")
    assert [n["body"] for n in fila] == ["A luz vence hoje: R$ 80.", "A água vence hoje: R$ 50.", "O jantar está pronto."]


def test_foto_de_quem_nao_foi_reconhecido_no_maximo_uma_por_hora(fila):  # noqa: F811
    for i in range(3):
        runtime.notify("security", "🚨 Tentativa de entrar", f"Tentativa {i}.", photo=f"tentativa_20261224_10000{i}.jpg")
    assert len(fila) == 1


def test_o_mesmo_disparo_entra_uma_vez(fila):  # noqa: F811
    marca = runtime.ref_do_aviso.set("abc")
    try:
        for _ in range(2):
            runtime.notify("reminder", "Lembrete do JARVIS", "Atenção, lembrete: consulta.", categoria="lembrete")
    finally:
        runtime.ref_do_aviso.reset(marca)
    assert len(fila) == 1


# ------------------------------------------------------------------ 12. "sair de todos" insiste sem martelar
def test_sair_de_todos_espera_cada_vez_mais(monkeypatch):
    chamadas = []
    monkeypatch.setattr(cloud_sync, "sair_de_todos", lambda: chamadas.append(1) or "pendente")
    monkeypatch.setattr(cloud_sync, "_sair", {"falhas": 0, "depois_de": 0.0})
    agora = 1000.0
    tentou = [t for t in range(0, 7200, 60) if cloud_sync.derrubar_pendente(agora + t)]
    assert tentou[:4] == [0, 60, 180, 420] and len(chamadas) < 10
    monkeypatch.setattr(cloud_sync, "sair_de_todos", lambda: "ok")
    assert cloud_sync.derrubar_pendente(agora + 9000) and cloud_sync._sair == {"falhas": 0, "depois_de": 0.0}  # noqa: SLF001
    assert device_access.nuvem_a_derrubar() is False
