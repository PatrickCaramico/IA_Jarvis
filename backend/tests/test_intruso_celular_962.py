"""V9.6.2: quando o JARVIS vê alguém que não é o dono, o aviso do celular leva a foto e o app a abre ao tocar."""
import asyncio

from fastapi.testclient import TestClient

import main
from core import runtime, speech
from modules import access, face, lock_log, prefs
from routes import access as access_routes
from skills import seguranca as sec

STRANGER = {"faces": 1, "known": 0, "unknown": 1, "jpeg": b"\xff\xd8estranho"}


def _client():
    return TestClient(main.app, client=("testclient", 50000))


def _last_feed():
    return runtime.notifications_since(0)["items"][-1]


def test_notify_guarda_a_foto_no_aviso(isolated_data):
    item = runtime.notify("security", "🚨 Pessoa não reconhecida", "texto", photo="tentativa_20261217_223015.jpg")
    assert item["photo"] == "tentativa_20261217_223015.jpg"
    assert "photo" not in runtime.notify("reminder", "Lembrete", "beber água")  # os outros avisos não mudam


def test_vigia_manda_a_foto_do_intruso_para_o_celular(isolated_data, monkeypatch):
    async def quiet(*_a, **_k):
        return None

    monkeypatch.setattr(runtime.manager, "broadcast", quiet)
    monkeypatch.setattr(speech, "say_quietly", quiet)
    asyncio.run(sec._on_action("intruso", STRANGER))  # noqa: SLF001
    ev = sec._load()["events"][-1]  # noqa: SLF001
    n = _last_feed()
    assert n["kind"] == "security" and n["photo"] == ev["photo"] and "Toque para ver a foto" in n["body"]


def test_pin_errado_com_estranho_manda_a_foto(isolated_data, monkeypatch):
    monkeypatch.setattr(face, "has_profile", lambda: True)
    monkeypatch.setattr(face, "look_once", lambda refs=None: STRANGER)
    monkeypatch.setattr(access_routes, "_last_snap", float("-inf"))
    asyncio.run(access_routes.snap_attempt("PIN errado digitado no PC às 10:00."))
    n = _last_feed()
    assert n["title"] == "🚨 Tentativa de entrar" and n["photo"].startswith("tentativa_")
    assert prefs.get_all()["lock_save_failed_photo"] is True


def test_rota_da_foto_exige_a_chave_e_valida_o_nome(isolated_data):
    access.reset_for_tests(access.LOCKED)  # vale com a central bloqueada (o celular abre de longe)
    lock_log.INTRUDERS_DIR.mkdir(parents=True, exist_ok=True)
    (lock_log.INTRUDERS_DIR / "tentativa_20261217_223015.jpg").write_bytes(b"\xff\xd8foto")
    url = "/api/mobile/intruder-photo?name=tentativa_20261217_223015.jpg"
    assert _client().get(url).status_code == 401
    assert _client().get(url + "&token=errado").status_code == 401
    ok = _client().get(url + "&token=" + runtime.ACCESS_TOKEN)
    assert ok.status_code == 200 and ok.content == b"\xff\xd8foto" and ok.headers["content-type"] == "image/jpeg"
    for bad in ("../config.json", "tentativa_x.jpg", "..%5Cprefs.json", "foto.png"):
        r = _client().get(f"/api/mobile/intruder-photo?name={bad}&token={runtime.ACCESS_TOKEN}")
        assert r.status_code == 400, bad
    gone = _client().get("/api/mobile/intruder-photo?name=tentativa_20250101_000000.jpg&token=" + runtime.ACCESS_TOKEN)
    assert gone.status_code == 404


def test_app_abre_a_foto_ao_tocar_no_aviso():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "mobile" / "android" / "src" / "com" / "patrick" / "jarvis"
    svc = (root / "NotifyService.java").read_text(encoding="utf-8")
    act = (root / "MainActivity.java").read_text(encoding="utf-8")
    assert '.put("foto", intruder ? photo : "")' in svc and 'n.optString("photo", "")' in svc
    assert "?foto=" not in svc  # V9.6.3 (mobile): no endereço vai só o número do aviso
    assert 'showIntruder(foto)' in act and "/api/mobile/intruder-photo?name=" in act
