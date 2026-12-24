"""V9.6.3: segurança sem repetir: quem só passa não gera nada, tentativas agrupadas, espera crescente e resumo único."""
import asyncio
from datetime import datetime, timedelta

import pytest

from core import runtime, session, speech, watchers
from modules import access, atencao, autodiagnostico, espera_rosto, face, lock_log, prefs, profiles, tts
from routes import access as rota
from skills import seguranca as sec

STRANGER = {"faces": 1, "known": 0, "unknown": 1, "jpeg": b"\xff\xd8foto"}


@pytest.fixture
def cena(isolated_data, monkeypatch):
    c = {"telas": [], "celular": [], "voz": []}

    async def tela(ev):
        c["telas"].append(ev)

    async def voz(text, *a, **k):
        c["voz"].append(text)
        session.busy = False
        return True

    monkeypatch.setattr(runtime.manager, "broadcast", tela)
    monkeypatch.setattr(runtime.manager, "send_local", tela)
    monkeypatch.setattr(runtime, "notify", lambda tipo, titulo, corpo, photo=None, **k: c["celular"].append((titulo, corpo, photo)))
    monkeypatch.setattr(speech, "say_quietly", voz)
    monkeypatch.setattr(speech, "speak", voz)
    monkeypatch.setattr(tts, "stop_playback", lambda: None)
    monkeypatch.setattr(face, "has_profile", lambda: True)
    monkeypatch.setattr(espera_rosto, "alguem_mexendo", lambda: True)
    monkeypatch.setattr(atencao, "contexto", lambda: "livre")
    watchers._voz.update(ultima=0.0, fila=[], tarefa=None)
    watchers.take_held()
    espera_rosto.reset()
    access.reset_for_tests(access.LOCKED)
    session.busy = False
    yield c
    espera_rosto.reset()
    session.busy = False


# ------------------------------------------------------------------ quem só passa
def rodar_vigia(monkeypatch, estado, mexendo, voltas=4):
    olhou, dormiu = [], []

    async def dormir(s):
        dormiu.append(s)
        if len(dormiu) > voltas:
            raise asyncio.CancelledError

    def olhar(refs):
        olhou.append(1)
        return STRANGER
    access.reset_for_tests(estado)
    monkeypatch.setattr(sec, "_guard", sec.CameraGuard())
    monkeypatch.setattr(espera_rosto, "alguem_mexendo", lambda: mexendo)
    monkeypatch.setattr(face, "look_once", olhar)
    monkeypatch.setattr(sec.asyncio, "sleep", dormir)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(sec.camera_loop())
    return len(olhou), dormiu


def test_passar_na_frente_nao_liga_a_camera(cena, monkeypatch):
    olhou, _ = rodar_vigia(monkeypatch, access.LOCKED, mexendo=False)
    assert olhou == 0 and not sec._load()["events"] and not cena["celular"] and not cena["voz"] and not cena["telas"]


def test_com_visita_o_vigia_descansa(cena, monkeypatch):
    assert rodar_vigia(monkeypatch, access.GUEST, mexendo=True)[0] == 0


def test_mexeu_no_pc_travado_registra_uma_vez_e_olha_menos(cena, monkeypatch):
    olhou, dormiu = rodar_vigia(monkeypatch, access.LOCKED, mexendo=True)
    assert olhou == 4 and dormiu == [20, 20, 40, 40, 40]
    assert [e["kind"] for e in sec._load()["events"]] == ["intruso"]
    assert len(cena["celular"]) == 1 and cena["celular"][0][2] and not cena["voz"] and not cena["telas"]


def test_ritmo_tem_teto_e_volta_ao_normal():
    g = sec.CameraGuard()
    g.seguidas = 30
    assert g.ritmo(True, True) == sec.LOCKED_MAX_S
    g.parou()
    assert g.ritmo(True, True) == sec.LOCKED_EVERY_S
    assert g.ritmo(False, True) == 60 and g.ritmo(False, False) < sec.PRESENCE_GAP_S


# ------------------------------------------------------------------ agrupar e limite
def test_celular_uma_vez_por_hora_e_o_resto_no_resumo(cena):
    assert sec.avisar_celular("a", "1", agora=10_000) and not sec.avisar_celular("a", "2", agora=13_500)
    assert sec.avisar_celular("a", "3", agora=13_601)
    prefs.update({"aviso_falado_minutos": 30})
    assert sec.avisar_celular("a", "4", agora=15_402)


def test_resumo_na_volta_sai_uma_vez_e_so_volta_com_novidade(cena):
    for _ in range(3):
        sec.add_event("tentativa", "x")
    assert "houve 3 tentativas" in sec.resumo_da_volta()
    assert sec.resumo_da_volta() == ""
    data = sec._load()
    data["events"].append({"id": "a" * 12, "kind": "intruso", "text": "y",
                           "at": (datetime.now() + timedelta(minutes=5)).isoformat(timespec="seconds")})
    sec._save(data)
    assert "houve 1 tentativa " in sec.resumo_da_volta()


def test_relatorio_abre_sozinho_uma_vez_por_novidade(cena):
    sec.add_event("usb", "Pendrive")
    assert sec.abrir_sozinho(sec._load())
    asyncio.run(rota.security_opened())
    assert not sec.abrir_sozinho(sec._load()) and len(sec.unseen()) == 1  # continua novo para quem perguntar


@pytest.mark.parametrize("ctx", ["gamer", "estudio", "foco", "silencio"])
def test_resumo_espera_o_contexto_passar(cena, monkeypatch, ctx):
    sec.add_event("intruso", "x")
    monkeypatch.setattr(atencao, "contexto", lambda: ctx)
    assert sec.resumo_da_volta() == "" and not sec.abrir_sozinho(sec._load())
    monkeypatch.setattr(atencao, "contexto", lambda: "livre")
    assert sec.resumo_da_volta()


def test_outra_pessoa_nao_ouve_nem_gasta_o_resumo(cena, monkeypatch):
    sec.add_event("intruso", "x")
    monkeypatch.setattr(profiles, "is_owner_active", lambda: False)
    assert sec.resumo_da_volta() == ""
    monkeypatch.setattr(profiles, "is_owner_active", lambda: True)
    assert sec.resumo_da_volta()


# ------------------------------------------------------------------ reconhecimento
def verificar(monkeypatch, ok, score, trigger="button", saw=True):
    chamadas = []

    def camera(*a, **k):
        chamadas.append(1)
        a[1]({"saw_face": saw, "jpeg": b"\xff\xd8x", "phase": "failed"})
        return {"verified": ok, "score": score, "saw_face": saw}
    monkeypatch.setattr(face, "verify_against_profile", camera)
    monkeypatch.setattr(rota, "_thumbnail", lambda j, width=200: j)

    async def main():
        r = await rota.auth_verify(rota.VerifyRequest(trigger=trigger))
        await asyncio.sleep(0.05)
        return r
    return asyncio.run(main()), len(chamadas)


def test_pagina_aberta_sem_ninguem_nao_liga_a_camera(cena, monkeypatch):
    monkeypatch.setattr(espera_rosto, "alguem_mexendo", lambda: False)
    r, camera = verificar(monkeypatch, True, 0.9, "auto")
    assert r["skipped"] and not r["verified"] and camera == 0 and access.get_state() == access.LOCKED
    assert not cena["voz"] and not lock_log._load()


def test_falha_automatica_nao_fala_e_a_proxima_espera(cena, monkeypatch):
    r, camera = verificar(monkeypatch, False, 0.05, "auto")
    assert not r["verified"] and camera == 1 and not cena["voz"] and not session.busy
    for t in ("auto", "wake", "clap"):
        r, camera = verificar(monkeypatch, False, 0.05, t)
        assert r["skipped"] and camera == 0 and "PIN" in r["message"]
    assert verificar(monkeypatch, False, 0.05, "button")[1] == 1  # o clique é um pedido claro


def test_espera_cresce_tem_teto_e_o_acerto_zera(cena, monkeypatch):
    assert [espera_rosto.falhou(0) for _ in range(4)] == [20, 40, 80, 160]
    for _ in range(20):
        ultimo = espera_rosto.falhou(0)
    assert ultimo == espera_rosto.MAXIMA_S
    r, _ = verificar(monkeypatch, True, 0.9)
    assert r["verified"] and access.get_state() == access.UNLOCKED and espera_rosto.restante() == 0


def test_rosto_em_duvida_nao_conta_como_outra_pessoa(cena, monkeypatch):
    verificar(monkeypatch, False, face.DOUBT_MIN + 0.01)
    assert [e["kind"] for e in sec._load()["events"]] == ["duvida"]
    assert not sec.unseen() and not cena["celular"] and sec.resumo_da_volta() == ""


def test_varias_falhas_um_aviso_so_no_celular(cena, monkeypatch):
    for _ in range(3):
        verificar(monkeypatch, False, 0.05)
    assert len(cena["celular"]) == 1 and len(sec.unseen()) == 3
    r, _ = verificar(monkeypatch, True, 0.9)
    assert r["failures_since_last"]
    access.lock("manual")
    r, _ = verificar(monkeypatch, True, 0.9)
    assert not r["failures_since_last"]


# ------------------------------------------------------------------ voz para a sala vazia e repetição
async def avisar(kind, text, **k):
    r = await watchers.deliver_alert(kind, text, **k)
    await asyncio.sleep(0.05)
    return r


@pytest.mark.parametrize("estado", [access.LOCKED, access.GUEST])
def test_central_travada_nao_fala_aviso_comum(cena, estado):
    access.reset_for_tests(estado)
    asyncio.run(avisar("conta", "A conta de luz vence hoje."))
    assert not cena["voz"] and "luz" not in str(cena["telas"])
    assert [h["text"] for h in watchers.take_held()] == ["A conta de luz vence hoje."]


def test_nenhuma_frase_pede_para_liberar_a_central():
    from core.missions import runner

    for frase in (watchers.TRIGGER_LOCKED_TEXT, speech.LOCKED_ALERT, runner.LOCKED_TEXT):
        assert "libere" not in frase.lower() and "desbloque" not in frase.lower()


def test_mesmo_tipo_fala_uma_vez_por_hora(cena):
    access.reset_for_tests(access.UNLOCKED)
    assert asyncio.run(avisar("agua", "Beba água.")) == "falar"
    assert asyncio.run(avisar("water_behind", "Está atrasado na água.")) == "tela"
    assert cena["voz"] == ["Beba água."] and "há pouco" in atencao.ultimo()["motivo"]
    prefs.update({"aviso_falado_minutos": 0})
    assert asyncio.run(avisar("agua", "Mais um copo.")) == "falar"


def test_critico_e_regra_sempre_nao_tem_limite(cena):
    access.reset_for_tests(access.UNLOCKED)
    atencao.definir_regra("email", "sempre")
    for cat in ("remedio", "email"):
        assert [asyncio.run(avisar(cat, f"{cat} {i}")) for i in range(2)] == ["falar", "falar"]


# ------------------------------------------------------------------ autodiagnóstico
def test_autodiagnostico_diz_se_a_camera_pesa(cena, monkeypatch):
    import time

    prefs.update({"camera_guard_enabled": True})
    g = sec.CameraGuard()
    monkeypatch.setattr(sec, "_guard", g)
    assert "não precisou" in asyncio.run(autodiagnostico.ver_seguranca(False))["detalhe"]
    g.olhadas.extend([(time.time(), 1.0)] * 3)
    assert asyncio.run(autodiagnostico.ver_seguranca(False))["status"] == autodiagnostico.OK
    g.olhadas.extend([(time.time(), 1.0)] * 200)
    r = asyncio.run(autodiagnostico.ver_seguranca(False))
    assert r["status"] == autodiagnostico.ATENCAO and "alguém ficou mexendo" in r["detalhe"]
    g.olhadas.clear()
    g.olhadas.append((time.time(), 9.0))
    assert "demorando" in asyncio.run(autodiagnostico.ver_seguranca(False))["detalhe"]


def test_escolha_do_limite():
    assert prefs.validate_patch({"aviso_falado_minutos": 7})
    assert not prefs.validate_patch({"aviso_falado_minutos": 120})


def test_pergunta_do_mesmo_tipo_espera_em_vez_de_sair_muda(monkeypatch):
    """No limite, a pergunta aparecia sem voz e voltava à tela a cada rodada; agora ela espera a vez."""
    monkeypatch.setattr(atencao, "_decidir_agora", lambda cat: ("falar", "", "livre", False))
    assert atencao.pode_oferecer("sugestao")
    atencao.receber("sugestao", "Quer que eu crie um lembrete?")
    assert not atencao.pode_oferecer("sugestao")
    prefs.update(aviso_falado_minutos=0)
    assert atencao.pode_oferecer("sugestao")
