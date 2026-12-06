"""V9.6.2: cartão "sobre você" quando a câmera vê o DONO (pedido: "quando eu abrir a webcam, quero que ele mostre
informações sobre a minha pessoa").

Câmera, rosto, Spotify, clima e agenda são FALSOS (monkeypatch): nenhum teste abre a webcam nem vai à internet.
O que mais importa aqui é a privacidade: só o rosto do dono, com a central dele liberada, vê o cartão."""
import asyncio
import base64
import time
from datetime import date, datetime

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from modules import access, face, profiles, webcam_pessoal


@pytest.fixture
def dono(monkeypatch, isolated_data):
    access.reset_for_tests(access.UNLOCKED)
    monkeypatch.setattr(profiles, "is_owner_active", lambda: True)
    yield
    access.reset_for_tests(access.UNLOCKED)


def _fake_rows(monkeypatch, rows=None):
    rows = rows or (
        ("agenda", lambda: {"id": "agenda", "label": "PRÓXIMO COMPROMISSO", "value": "Dentista", "sub": "amanhã · 09:00"}),
        ("tarefas", lambda: {"id": "tarefas", "label": "TAREFAS", "value": "2 pendentes", "sub": "Comprar pão"}),
    )
    monkeypatch.setattr(webcam_pessoal, "ROW_ORDER", rows)
    monkeypatch.setattr(face, "get_name", lambda: "Patrick")


# ---------------------------------------------------------------- quem pode ver

def test_so_o_dono_reconhecido_ve_o_cartao(dono, monkeypatch):
    assert webcam_pessoal.may_show(True, None)
    assert webcam_pessoal.may_show(True, profiles.OWNER_ID)
    assert not webcam_pessoal.may_show(False, None)            # rosto não reconhecido
    assert not webcam_pessoal.may_show(True, "maria")          # outra pessoa da casa: nada do dono para ela


def test_central_travada_ou_visitante_nao_ve_nada(dono, monkeypatch):
    monkeypatch.setattr(access, "is_restricted", lambda: True)
    assert not webcam_pessoal.may_show(True, None)
    monkeypatch.undo()
    monkeypatch.setattr(profiles, "is_owner_active", lambda: False)  # outro perfil ativo
    assert not webcam_pessoal.may_show(True, None)


def test_cartao_nao_sai_para_quem_nao_e_o_dono(dono, monkeypatch):
    _fake_rows(monkeypatch)
    assert asyncio.run(webcam_pessoal.card_for(False, None)) is None
    assert asyncio.run(webcam_pessoal.card_for(True, "visita")) is None


# ---------------------------------------------------------------- o cartão

def test_cartao_tem_nome_saudacao_e_as_linhas(dono, monkeypatch):
    _fake_rows(monkeypatch)
    card = asyncio.run(webcam_pessoal.card_for(True, None))
    assert card["name"] == "Patrick"
    assert card["greeting"] in ("Bom dia", "Boa tarde", "Boa noite")
    assert [r["id"] for r in card["rows"]] == ["agenda", "tarefas"]


def test_fonte_lenta_ou_quebrada_so_some_do_cartao(dono, monkeypatch):
    def lenta():
        time.sleep(1.0)
        return {"id": "clima", "value": "19°"}

    def quebrada():
        raise RuntimeError("sem internet")

    _fake_rows(monkeypatch, (("clima", lenta), ("spotify", quebrada), ("agua", lambda: {"id": "agua", "value": "500 / 2000 ml"})))
    monkeypatch.setattr(webcam_pessoal, "SOURCE_TIMEOUT_S", 0.2)
    async def medir():
        started = time.monotonic()
        card = await webcam_pessoal.build_card()
        return card, time.monotonic() - started

    card, took = asyncio.run(medir())  # (o asyncio.run ainda espera a thread lenta terminar; o cartão, não)
    assert [r["id"] for r in card["rows"]] == ["agua"]
    assert took < 0.9  # as fontes correm juntas, cada uma com seu prazo


def test_proximo_compromisso():
    now = datetime(2026, 12, 6, 20, 0)
    events = [{"title": "Já passou", "start": "2026-12-06T08:00:00"},
              {"title": "Dentista", "start": "2026-12-07T09:30:00"}]
    reminders = [{"texto": "Ligar para a mãe", "data_hora": "2026-12-06 21:15"}]
    assert webcam_pessoal._first_upcoming(now, events, reminders) == {"title": "Ligar para a mãe", "when": "hoje · 21:15"}
    assert webcam_pessoal._first_upcoming(now, events, []) == {"title": "Dentista", "when": "amanhã · 09:30"}
    assert webcam_pessoal._first_upcoming(now, [], []) is None


def test_xp_de_hoje_so_conta_o_registro_do_dia():
    xp = {"total": 177, "hoje": {"_dia": "2026-12-06", "conversa": 10, "habito": 15}}
    assert webcam_pessoal.xp_today(xp, date(2026, 12, 6)) == 25
    assert webcam_pessoal.xp_today(xp, date(2026, 12, 7)) == 0


def test_proximo_jogo_em_uma_linha():
    now = datetime(2026, 12, 6, 14, 41)
    nxt = webcam_pessoal.match_text({"opponent": "Toluca", "date": "2026-12-09T14:00:00-03:00", "status": "scheduled",
                                     "competition": "Amistoso", "time_known": True}, now)
    assert nxt == {"value": "x Toluca", "sub": "qua 09/12 14:00 · Amistoso"}
    hoje = webcam_pessoal.match_text({"opponent": "Grêmio", "date": "2026-12-06T16:00:00", "status": "scheduled",
                                      "competition": "Copa do Brasil"}, now)
    assert hoje["sub"].startswith("hoje 16:00")
    vivo = webcam_pessoal.match_text({"opponent": "Grêmio", "status": "live", "score": {"home": 1, "away": 0}, "minute": "33'"}, now)
    assert vivo["value"].startswith("AO VIVO") and "1 x 0" in vivo["sub"]
    assert webcam_pessoal.match_text({"status": "unknown"}, now) is None


def test_linhas_reais_com_fontes_falsas(dono, monkeypatch):
    from modules import spotify, tasks, water

    monkeypatch.setattr(tasks, "get_tasks", lambda include_completed=False: [{"texto": "Pagar o boleto"}, {"texto": "x"}])
    monkeypatch.setattr(water, "get_status", lambda: {"total_ml": 500, "goal_ml": 2000, "percentage": 25, "goal_reached": False})
    monkeypatch.setattr(spotify, "configured", lambda: True)
    monkeypatch.setattr(spotify, "connected", lambda: True)
    monkeypatch.setattr(spotify, "now_playing", lambda: {"state": "playing", "title": "Lush Life", "artist": "Zara Larsson", "image": None})
    assert webcam_pessoal._tasks_row()["value"] == "2 pendentes"
    assert webcam_pessoal._tasks_row()["sub"] == "Pagar o boleto"
    agua = webcam_pessoal._water_row()
    assert agua["value"] == "500 / 2000 ml" and agua["pct"] == 25
    musica = webcam_pessoal._spotify_row()
    assert musica["value"] == "Lush Life" and musica["label"] == "TOCANDO AGORA"
    monkeypatch.setattr(spotify, "now_playing", lambda: {"state": "idle"})
    assert webcam_pessoal._spotify_row() is None
    missoes = webcam_pessoal._missions_row()
    assert missoes["value"].endswith("hoje") and missoes["sub"].startswith("Nível")


# ---------------------------------------------------------------- o rosto é do dono? (1:1)

class FakeRecognizer:
    def __init__(self, score):
        self.score = score

    def alignCrop(self, img, f):  # noqa: N802 - nome da API do OpenCV
        return img

    def feature(self, img):
        return np.ones((1, 128), np.float32)

    def match(self, a, b, kind):
        return self.score


def _jpeg():
    ok, buf = cv2.imencode(".jpg", np.zeros((120, 160, 3), np.uint8))
    return buf.tobytes()


@pytest.fixture
def camera_falsa(monkeypatch, dono):
    photo = webcam_pessoal._owner_photo()
    photo.parent.mkdir(parents=True, exist_ok=True)
    photo.write_bytes(_jpeg())
    monkeypatch.setattr(face, "_reference_embeddings", lambda refs=None: [(profiles.OWNER_ID, np.ones((1, 128), np.float32))])
    # dois rostos: o maior (do dono, se o score deixar) e um menor, que nunca é comparado com nada
    monkeypatch.setattr(face, "_detect", lambda img: [np.array([40, 20, 60, 60] + [0] * 11, np.float32),
                                                      np.array([0, 0, 10, 10] + [0] * 11, np.float32)])

    def set_score(score):
        monkeypatch.setattr(face, "_recognizer", FakeRecognizer(score), raising=False)
    return set_score


def test_rosto_do_dono_traz_a_caixa(camera_falsa):
    camera_falsa(0.9)
    out = webcam_pessoal.match_owner(_jpeg())
    assert out["owner"] is True and out["box"] == [0.25, 0.1667, 0.375, 0.5]


def test_outro_rosto_nao_e_identificado(camera_falsa):
    camera_falsa(0.05)
    out = webcam_pessoal.match_owner(_jpeg())
    assert out == {"face": True, "owner": False, "box": None}  # nem a posição do rosto de quem não é o dono


def test_sem_foto_do_dono_nao_compara(dono):
    out = webcam_pessoal.match_owner(_jpeg())
    assert out["owner"] is False and out["reason"] == "no_profile"


def test_imagem_invalida(camera_falsa):
    with pytest.raises(ValueError):
        webcam_pessoal.match_owner(b"nao e jpeg")


# ---------------------------------------------------------------- rotas

def _client():
    import main
    from routes import access as access_routes

    access_routes._ME_CARD.update(at=0.0, card=None)
    return TestClient(main.app)


def _body():
    return {"image": "data:image/jpeg;base64," + base64.b64encode(_jpeg()).decode()}


def test_rota_da_camera_da_central(camera_falsa, monkeypatch):
    _fake_rows(monkeypatch)
    camera_falsa(0.9)
    r = _client().post("/api/webcam/me", json=_body()).json()
    assert r["owner"] is True and r["card"]["name"] == "Patrick" and r["box"]
    camera_falsa(0.05)
    r = _client().post("/api/webcam/me", json=_body()).json()
    assert r == {"owner": False, "face": True, "card": None}


def test_rota_nao_responde_nada_pessoal_fora_da_sessao_do_dono(camera_falsa, monkeypatch):
    _fake_rows(monkeypatch)
    camera_falsa(0.9)
    monkeypatch.setattr(profiles, "is_owner_active", lambda: False)
    r = _client().post("/api/webcam/me", json=_body()).json()
    assert r["owner"] is False and r["card"] is None


def test_rota_bloqueada_com_a_central_travada(camera_falsa, monkeypatch):
    camera_falsa(0.9)
    c = _client()
    access.reset_for_tests(access.LOCKED)
    monkeypatch.setattr(access, "enforcement_active", lambda: True)
    r = c.post("/api/webcam/me", json=_body())
    assert r.status_code in (401, 403, 423) or r.json().get("card") is None


def test_rota_recusa_imagem_quebrada(dono):
    r = _client().post("/api/webcam/me", json={"image": "%%%"})
    assert r.status_code == 400


def test_verificacao_facial_manda_o_cartao_so_para_o_dono(dono, monkeypatch):
    from core import runtime
    from routes import access as access_routes

    _fake_rows(monkeypatch)
    sent = []

    async def send_local(msg):
        sent.append(msg)
    monkeypatch.setattr(runtime.manager, "send_local", send_local)
    asyncio.run(access_routes._send_face_card("recheck", None))
    assert sent and sent[0]["type"] == "face_card" and sent[0]["card"]["name"] == "Patrick"
    sent.clear()
    asyncio.run(access_routes._send_face_card("login", "maria"))
    monkeypatch.setattr(access, "is_restricted", lambda: True)
    asyncio.run(access_routes._send_face_card("login", None))
    assert sent == []
