"""V8.8.0: o rosto do Modo Desk só leva aparência e CONTAGENS. V9.6.3: com a tela única de bloqueio, nem isso sai bloqueado."""
from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from modules import access, reminders, tasks


def test_lockface_has_no_personal_text_and_is_closed_when_locked():
    import main

    access.reset_for_tests(access.UNLOCKED)
    c = TestClient(main.app)
    tasks.add_task("Ligar para o médico sobre o exame")
    reminders.add_reminder("Consulta secreta", datetime.now() + timedelta(minutes=30))
    r = c.get("/api/desk/lockface")
    assert r.status_code == 200
    d = r.json()
    assert {"avatar", "cor", "nome", "hora", "tarefas", "lembretes_hoje", "proximo_lembrete", "ofensiva"} <= set(d)
    assert d["tarefas"] >= 1 and isinstance(d["tarefas"], int)
    body = r.text.lower()
    assert "médico" not in body and "medico" not in body and "secreta" not in body  # só contagens
    for path in ("/api/desk/lockface", "/api/tasks", "/api/reminders", "/api/desk/island", "/api/desk", "/api/memory"):
        assert not access.is_allowed("GET", path, access.LOCKED), path
    access.reset_for_tests(access.UNLOCKED)
