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
    espera_rosto._st["sem_leitura"] = 0.0
    sec.resumo_dito(False)
    access.reset_for_tests(access.LOCKED)
    session.busy = False
    yield c
    sec.resumo_dito(False)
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
    assert all(o[2] for o in sec._guard.olhadas)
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


def ouvir():
    """O resumo como a entrada faz: pega o texto e, com a voz dada, marca como dito."""
    texto = sec.resumo_da_volta()
    sec.resumo_dito(True)
    return texto


def test_resumo_na_volta_sai_uma_vez_e_so_volta_com_novidade(cena):
    access.reset_for_tests(access.UNLOCKED)
    for _ in range(3):
        sec.add_event("tentativa", "x")
    assert "houve 3 tentativas" in ouvir()
    assert ouvir() == ""
    sec.add_event("intruso", "y")  # no mesmo segundo do que já foi contado: antes, sumia
    assert "houve 1 tentativa " in ouvir()


def test_marca_antiga_por_hora_continua_valendo(cena):
    access.reset_for_tests(access.UNLOCKED)
    antes, depois = [(datetime.now() + timedelta(minutes=m)).isoformat(timespec="seconds") for m in (-60, -10)]
    sec._save({"events": [{"id": "a", "kind": "intruso", "text": "x", "at": antes}, {"id": "b", "kind": "intruso", "text": "y", "at": depois}],
               "seen_at": (datetime.now() - timedelta(minutes=30)).isoformat(timespec="seconds")})
    assert [e["id"] for e in sec.unseen()] == ["b"] and "houve 1 tentativa " in ouvir()


def test_relatorio_abre_sozinho_uma_vez_por_novidade(cena):
    access.reset_for_tests(access.UNLOCKED)
    sec.add_event("usb", "Pendrive")
    assert sec.abrir_sozinho(sec._load())
    asyncio.run(rota.security_opened())
    assert not sec.abrir_sozinho(sec._load()) and len(sec.unseen()) == 1  # continua novo para quem perguntar


@pytest.mark.parametrize("ctx", ["gamer", "estudio", "foco", "silencio"])
def test_resumo_espera_o_contexto_passar(cena, monkeypatch, ctx):
    access.reset_for_tests(access.UNLOCKED)
    sec.add_event("intruso", "x")
    monkeypatch.setattr(atencao, "contexto", lambda: ctx)
    assert sec.resumo_da_volta() == "" and not sec.abrir_sozinho(sec._load())
    monkeypatch.setattr(atencao, "contexto", lambda: "livre")
    assert sec.resumo_da_volta()


def test_outra_pessoa_nao_ouve_nem_gasta_o_resumo(cena, monkeypatch):
    access.reset_for_tests(access.UNLOCKED)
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
    g.olhadas.extend([(time.time(), 1.0, True)] * 3)
    assert asyncio.run(autodiagnostico.ver_seguranca(False))["status"] == autodiagnostico.OK
    g.olhadas.extend([(time.time(), 1.0, True)] * 200)
    r = asyncio.run(autodiagnostico.ver_seguranca(False))
    assert r["status"] == autodiagnostico.ATENCAO and "travada e o PC em uso" in r["detalhe"]
    g.olhadas.clear()
    g.olhadas.append((time.time(), 9.0, True))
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


# ------------------------------------------------------------------ revisão do PR 214
def test_limite_por_hora_vale_no_celular_e_no_vigia_do_senhor(cena, monkeypatch):
    access.reset_for_tests(access.UNLOCKED)
    monkeypatch.setattr(runtime, "notify", lambda *a, **k: cena["celular"].append(a))
    assert asyncio.run(avisar("agua", "Beba água.")) == "falar"
    assert asyncio.run(avisar("agua", "Beba mais água.")) == "tela"
    assert len(cena["celular"]) == 1
    # "me avisa quando" não está na lista de categorias: o mesmo aviso com outro número conta; outro vigia, não
    assert asyncio.run(avisar("preco", "O dólar está em 5,10.")) == "falar"
    assert asyncio.run(avisar("preco", "O dólar está em 5,12.")) == "tela"
    assert asyncio.run(avisar("preco", "O download terminou.")) == "falar"
    assert len(cena["celular"]) == 3


def test_aviso_grave_nao_e_calado_pela_tentativa_comum(cena):
    assert sec.avisar_celular("PIN", "x", agora=10_000)
    assert sec.avisar_celular("Central bloqueada", "y", agora=10_060, grave=True)
    assert not sec.avisar_celular("Central bloqueada", "y", agora=10_120, grave=True)
    assert not sec.avisar_celular("PIN", "x", agora=13_620)  # o grave conta para a comum


def test_celular_que_falhou_nao_gasta_a_hora(cena, monkeypatch):
    certo = runtime.notify

    def quebra(*a, **k):
        raise OSError("disco")
    monkeypatch.setattr(runtime, "notify", quebra)
    with pytest.raises(OSError):
        sec.avisar_celular("a", "1", agora=10_000)
    monkeypatch.setattr(runtime, "notify", certo)
    assert sec.avisar_celular("a", "1", agora=10_001)


def test_visto_so_marca_o_que_a_tela_mostrou(cena):
    access.reset_for_tests(access.UNLOCKED)
    sec.add_event("usb", "Pendrive")
    r = asyncio.run(rota.security_report())
    sec.add_event("intruso", "chegou entre a busca e o visto")
    asyncio.run(rota.security_opened(rota.SecurityIds(ids=r["new_ids"])))
    asyncio.run(rota.security_seen(rota.SecurityIds(ids=r["new_ids"])))
    assert [e["kind"] for e in sec.unseen()] == ["intruso"] and sec.abrir_sozinho(sec._load())


@pytest.mark.parametrize("familia", [True, False])
def test_resumo_nao_sai_na_frente_da_visita(cena, monkeypatch, familia):
    sec.add_event("intruso", "x")
    access.reset_for_tests(access.UNLOCKED if familia else access.GUEST)
    monkeypatch.setattr(access, "familia", lambda: "ligada" if familia else "")
    assert sec.resumo_da_volta() == "" and not sec.abrir_sozinho(sec._load())


def test_voz_que_falhou_na_entrada_nao_gasta_o_resumo(cena, monkeypatch):
    sec.add_event("intruso", "x")
    boa = speech.speak

    async def muda(text, *a, **k):
        session.busy = False
        return False
    monkeypatch.setattr(speech, "speak", muda)
    assert verificar(monkeypatch, True, 0.9)[0]["failures_since_last"]
    access.lock("manual")
    monkeypatch.setattr(speech, "speak", boa)
    assert verificar(monkeypatch, True, 0.9)[0]["failures_since_last"]
    assert ouvir() == ""


def adiado():
    async def main():
        r = await sec.contar_adiado()
        await asyncio.sleep(0.05)
        return r
    return asyncio.run(main())


def test_resumo_adiado_sai_quando_o_jogo_acaba(cena, monkeypatch):
    access.reset_for_tests(access.UNLOCKED)
    sec.add_event("intruso", "x")
    ctx = {"v": "gamer"}
    monkeypatch.setattr(atencao, "contexto", lambda: ctx["v"])
    assert not adiado() and not cena["voz"]
    ctx["v"] = "livre"
    assert adiado() and "houve 1 tentativa" in cena["voz"][0] and not cena["celular"]
    assert not adiado() and len(cena["voz"]) == 1


def test_resumo_adiado_espera_a_noite_e_a_voz(cena, monkeypatch):
    access.reset_for_tests(access.UNLOCKED)
    sec.add_event("intruso", "x")
    monkeypatch.setattr(atencao, "rever", lambda cat: ("tela", "é horário de silêncio", "noite"))
    assert not adiado()
    monkeypatch.setattr(atencao, "rever", lambda cat: ("falar", "", "livre"))
    boa = speech.dizer_aviso

    async def falha(*a, **k):
        return False
    monkeypatch.setattr(speech, "dizer_aviso", falha)
    adiado()
    monkeypatch.setattr(speech, "dizer_aviso", boa)
    assert "houve 1 tentativa" in ouvir()


@pytest.mark.parametrize("trigger", ["clap", "wake"])
def test_palma_sem_ninguem_na_camera_nao_fala_nem_aumenta_a_espera(cena, monkeypatch, trigger):
    for _ in range(4):
        r, _n = verificar(monkeypatch, False, 0.0, trigger, saw=False)
        assert not cena["voz"] and 0 < r["retry_in"] <= espera_rosto.SEM_ROSTO_S and not session.busy
        espera_rosto._st["ate"] = 0.0
    assert espera_rosto._st["falhas"] == 0 and not sec._load()["events"]


def test_clique_sem_rosto_responde_e_rosto_estranho_continua_falando(cena, monkeypatch):
    verificar(monkeypatch, False, 0.0, "button", saw=False)
    espera_rosto.reset()
    verificar(monkeypatch, False, 0.05, "clap")
    assert len(cena["voz"]) == 2 and espera_rosto._st["falhas"] == 1


@pytest.mark.parametrize("olhada,seq", [
    ({"faces": 1, "known": 1, "unknown": 0}, [20, 20, 40, 80, 160, 300, 300]),
    ({"faces": 0, "known": 0, "unknown": 0}, [20, 20, 40, 80, 160, 300, 300])])
def test_travada_com_o_dono_ou_vazia_olha_cada_vez_menos(olhada, seq):
    g, visto = sec.CameraGuard(), []
    for i in range(7):
        g.step(1000.0 + i, True, olhada)
        visto.append(g.ritmo(True, True))
    assert visto == seq
    g.step(2000.0, True, STRANGER)  # apareceu alguém: volta a olhar de perto
    assert g.ritmo(True, True) == sec.LOCKED_EVERY_S


def test_aberta_so_espaca_com_o_dono_a_vista():
    g = sec.CameraGuard()
    for i in range(3):
        g.step(1000.0 + i, False, {"known": 1})
    assert g.ritmo(False, True) == sec.UNLOCKED_LEVE_S < sec.PRESENCE_GAP_S
    g.step(1100.0, False, {"known": 0, "unknown": 0})  # cadeira vazia: é por aqui que ele bloqueia sozinho
    assert g.ritmo(False, True) == sec.UNLOCKED_EVERY_S


def test_autodiagnostico_conta_a_falha_da_camera_e_da_leitura(cena, monkeypatch):
    import time

    prefs.update({"camera_guard_enabled": True})
    g = sec.CameraGuard()
    monkeypatch.setattr(sec, "_guard", g)
    g.falhas.append(time.time())
    r = asyncio.run(autodiagnostico.ver_seguranca(False))
    assert r["status"] == autodiagnostico.ATENCAO and "não respondeu" in r["detalhe"]
    g.olhadas.append((time.time() + 1, 1.0, False))  # voltou a funcionar
    assert asyncio.run(autodiagnostico.ver_seguranca(False))["status"] == autodiagnostico.OK
    g.olhadas.extend([(time.time() + 1, 1.0, False)] * 200)
    assert "travada" not in asyncio.run(autodiagnostico.ver_seguranca(False))["detalhe"]  # não inventa o motivo
    g.olhadas.clear()
    g.falhas.clear()

    monkeypatch.undo()
    monkeypatch.setattr("skills.tempo_de_tela.idle_seconds", lambda: 1 / 0)
    assert espera_rosto.alguem_mexendo()
    assert "mexendo no PC" in asyncio.run(autodiagnostico.ver_seguranca(False))["detalhe"]


def test_pin_errado_sem_rosto_nao_vira_tentativa(cena, monkeypatch):
    monkeypatch.setattr(face, "look_once", lambda refs=None: {"faces": 0, "known": 0, "unknown": 0, "doubtful": 0, "jpeg": None})
    monkeypatch.setattr(rota, "_last_snap", float("-inf"))
    asyncio.run(rota.snap_attempt("PIN errado digitado no PC às 10:00."))
    assert [e["kind"] for e in sec._load()["events"]] == ["semrosto"]
    assert not cena["celular"] and not sec.unseen()
