"""V9.5.7: música em todo briefing que o senhor inicia (bom dia, boa tarde, boa noite), sem o "uma vez por dia", e
quando não dá ele diz por quê. Antes, clicando em "bom dia" de novo no mesmo dia, ele não falava nada do Spotify."""
import asyncio

from core import briefing_flow, session
from modules import morning_music as mm
from modules import prefs, spotify


def _run(monkeypatch, mode="morning", *, trying, skip=None, plan=None, no_fim=False, cancelado=False):
    """O que ele diz da música: (junto do conselho final, depois da última tentativa)."""
    falas = []

    async def fake_start(desistiu, minha=""):
        return plan

    async def no_pause():
        return None

    async def fala(texto, **_k):
        falas.append(texto)

    monkeypatch.setattr(briefing_flow, "_morning_music_start", fake_start)
    monkeypatch.setattr(briefing_flow, "_pause_music", no_pause)
    monkeypatch.setattr(mm, "ultimo", mm.Registro())
    monkeypatch.setattr(briefing_flow, "_morning_music_wanted", lambda: trying)
    monkeypatch.setattr(briefing_flow, "_morning_music_skip", lambda: skip)
    monkeypatch.setattr(mm, "start_late", lambda *a: no_fim)
    monkeypatch.setattr(mm, "finish", lambda *a, **k: None)
    monkeypatch.setattr(briefing_flow.speech, "speak", fala)

    async def go():
        m = briefing_flow.start_music(mode)
        await m.task
        junto = m.por_que_nao()
        await m.finish(cancelado)
        await asyncio.sleep(0)
        return junto

    session.busy = False
    return asyncio.run(go()), falas


def test_spotify_desconectado_avisa_junto_do_fim(monkeypatch):
    assert _run(monkeypatch, trying=False, skip="not_connected")[0] == briefing_flow.NOT_CONNECTED_SPEECH


def test_tentou_ate_o_fim_e_nao_tocou_avisa_uma_vez(monkeypatch):
    assert _run(monkeypatch, trying=True) == ("", [briefing_flow.FAILED_SPEECH])


def test_entrou_no_fim_tocou_no_meio_ou_foi_cancelado_nao_avisa(monkeypatch):
    assert _run(monkeypatch, trying=True, no_fim=True) == ("", [])
    assert _run(monkeypatch, trying=True, plan=mm.Plan("Back in Black", "pc1", "uri", playing=True)) == ("", [])
    assert _run(monkeypatch, trying=True, cancelado=True) == ("", [])


def test_quem_nunca_configurou_ou_desligou_nao_ouve_aviso(monkeypatch):
    for skip in ("not_configured", "off", "silent"):
        assert _run(monkeypatch, trying=False, skip=skip) == ("", [])


def test_boa_tarde_e_boa_noite_tambem_tem_musica(monkeypatch):
    for mode in ("afternoon", "evening"):
        assert _run(monkeypatch, mode, trying=True)[1] == [briefing_flow.FAILED_SPEECH]  # tentou tocar
    assert _run(monkeypatch, "topic", trying=True) == ("", [])  # telas por assunto: sem música


def test_motivo_de_nao_tocar(monkeypatch):
    monkeypatch.setattr(spotify, "connected", lambda: False)
    monkeypatch.setattr(spotify, "configured", lambda: True)
    assert mm.skip_reason() == "not_connected"
    monkeypatch.setattr(spotify, "configured", lambda: False)
    assert mm.skip_reason() == "not_configured"
    monkeypatch.setattr(spotify, "connected", lambda: True)
    assert mm.skip_reason() is None
    prefs.update(intro_song_morning=False)
    assert mm.skip_reason() == "off"


def test_boa_noite_termina_no_volume_do_painel(monkeypatch):
    prefs.update(music_volume=45, briefing_end_volume=80)
    assert mm.evening_volume() == 45
    vols = []
    monkeypatch.setattr(spotify, "set_volume", lambda v, device_id=None: vols.append(v))
    monkeypatch.setattr(spotify, "now_playing", lambda: {"state": "playing", "title": "Back in Black"})
    mm.finish(mm.Plan("x", "pc1", "uri", playing=True, title="Back in Black"), sleep=lambda s: None, target=mm.evening_volume())
    assert vols[-1] == 45 and max(vols) <= 45
