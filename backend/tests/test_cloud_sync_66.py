"""V6.6: sincronização do PC com o modo nuvem (Netlify)."""
from modules import alarms, cloud_sync, reminders, shopping, tasks, water


class FakeResp:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


def test_apply_ops_from_phone():
    shopping.add(["leite"])
    tasks.add_task("pagar a luz")
    ops = [
        {"op": "shopping_add", "itens": ["pão", "café"]},
        {"op": "shopping_set", "texto": "leite", "comprado": True},
        {"op": "shopping_remove", "texto": "café"},
        {"op": "task_add", "texto": "levar o carro"},
        {"op": "task_done", "texto": "pagar a luz"},
        {"op": "reminder_add", "texto": "Remédio", "data_hora": "2099-01-01 20:00"},
        {"op": "alarm_add", "hora": "06:30", "dias": [0, 1, 2, 3, 4], "rotulo": "academia"},
        {"op": "water_add", "ml": 300},
        {"op": "water_goal", "goal_ml": 2500},
    ]
    assert all(cloud_sync.apply_op(op) for op in ops)
    assert [(i["texto"], i["comprado"]) for i in shopping.list_items()] == [("Pão", False), ("Leite", True)]
    assert [t["texto"] for t in tasks.get_tasks()] == ["levar o carro"]
    assert reminders.get_reminders()[0]["data_hora"] == "2099-01-01 20:00"
    assert alarms.list_alarms()[0]["hora"] == "06:30" and alarms.list_alarms()[0]["dias"] == [0, 1, 2, 3, 4]
    st = water.get_status()
    assert st["total_ml"] == 300 and st["goal_ml"] == 2500
    # o que não cabe mais é ignorado, sem erro
    assert cloud_sync.apply_op({"op": "shopping_remove", "texto": "nada disso"}) is False
    assert cloud_sync.apply_op({"op": "water_add", "ml": 200, "date": "2000-01-01"}) is False
    assert cloud_sync.apply_op({"op": "desconhecida"}) is False


def test_sync_once_pulls_and_pushes(monkeypatch):
    monkeypatch.setenv("JARVIS_NUVEM_CHAVE", "chave")
    sent = {}

    class FakeSession:
        def request(self, method, url, headers, timeout, json=None):
            assert url.endswith("/api/cloud/sync") and headers["X-Jarvis-Nuvem"] == "chave"
            if method == "GET":
                return FakeResp({"ops": [{"id": 4, "op": "shopping_add", "itens": ["ovos"]}], "last_id": 4})
            sent.update(json)
            return FakeResp({"pending": 0})

    monkeypatch.setattr(cloud_sync, "_http", lambda: FakeSession())
    assert cloud_sync.sync_once() == {"applied": 1, "ops": 1}
    assert sent["ack"] == 4
    assert [i["texto"] for i in sent["snapshot"]["compras"]] == ["Ovos"]
    assert "agua" in sent["snapshot"] and "perfil" in sent["snapshot"]


def test_disabled_without_key(monkeypatch):
    monkeypatch.delenv("JARVIS_NUVEM_CHAVE", raising=False)
    assert cloud_sync.enabled() is False


def test_snapshot_shares_only_safe_prefs():
    from modules import prefs

    prefs.update(background_style="space", personality_mode="alexa", camera_index=3)
    shared = cloud_sync.snapshot()["perfil"]["prefs"]
    assert shared["background_style"] == "space" and shared["personality_mode"] == "alexa"
    assert "camera_index" not in shared and "custom_shortcuts" not in shared
    assert shared["briefing_news_themes"] and {"title", "q"} <= set(shared["briefing_news_themes"][0])


def test_snapshot_sends_pc_voice():
    from modules import prefs, tts

    prefs.update(voice_style="grave")
    voice = cloud_sync.snapshot()["perfil"]["prefs"]["voice"]
    assert (voice["name"], voice["rate"], voice["pitch"]) == tts.voice_params()


def test_snapshot_sends_agenda_without_google_keys(monkeypatch):
    from modules import calendar_hub

    calls = []
    monkeypatch.setattr(cloud_sync, "_agenda_cache", {"at": 0.0, "items": []})
    monkeypatch.setattr(calendar_hub, "connected", lambda: True)

    def events(days=14, limit=10):
        calls.append(days)
        return [{"id": "x", "title": "Dentista", "start": "2099-01-02T15:00:00", "location": "Centro", "link": "https://secret"}]

    monkeypatch.setattr(calendar_hub, "upcoming_events", events)
    agenda = cloud_sync.snapshot()["perfil"]["agenda"]
    assert agenda == [{"titulo": "Dentista", "inicio": "2099-01-02T15:00:00", "local": "Centro"}]
    cloud_sync.snapshot()
    assert calls == [7]  # guarda por 10 min (não consulta a agenda a cada minuto)


def test_snapshot_diz_ate_quando_leu_a_agenda(monkeypatch):
    from datetime import date, timedelta

    from modules import calendar_hub

    def le(eventos, ligada=True):
        monkeypatch.setattr(cloud_sync, "_agenda_cache", {"at": 0.0, "items": []})
        monkeypatch.setattr(calendar_hub, "connected", lambda: ligada)
        monkeypatch.setattr(calendar_hub, "upcoming_events", lambda days, limit: eventos)
        return cloud_sync.snapshot()["perfil"]["agenda_cobre"]

    hoje = date.today()
    assert le([])["ate"] == (hoje + timedelta(days=6)).isoformat()
    cheia = [{"title": "x", "start": f"{(hoje + timedelta(days=i // 9)).isoformat()}T10:00:00"} for i in range(25)]
    assert le(cheia)["ate"] == (hoje + timedelta(days=1)).isoformat()  # veio cortada: o último dia pode estar pela metade
    assert le([], ligada=False) is None


def test_v832_retries_when_ssl_is_cut(monkeypatch):
    """V8.3.2: "SSL EOF" no meio da conexão: tenta de novo (com conexão nova) antes de desistir."""
    import requests

    monkeypatch.setenv("JARVIS_NUVEM_CHAVE", "chave")
    calls, waits = [], []

    class Flaky:
        def request(self, method, url, **kw):
            calls.append(method)
            if len(calls) < 3:
                raise requests.exceptions.SSLError("EOF occurred in violation of protocol")
            return FakeResp({"ok": True})

    monkeypatch.setattr(cloud_sync, "_http", lambda: Flaky())
    assert cloud_sync._request("GET", sleep=waits.append, headers={}).json() == {"ok": True}
    assert calls == ["GET"] * 3 and waits == list(cloud_sync.RETRY_DELAYS_S)

    class Dead:
        def request(self, method, url, **kw):
            raise requests.exceptions.ConnectionError("sem internet")

    monkeypatch.setattr(cloud_sync, "_http", lambda: Dead())
    try:
        cloud_sync._request("GET", sleep=lambda s: None, headers={})
        raise AssertionError("devia desistir")
    except requests.exceptions.ConnectionError:
        pass
