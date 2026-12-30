"""V9.6.8: em 30/12 o senhor pediu o briefing ouvindo outra música: ela pausou, a de abertura não entrou e nada foi dito.

O Spotify daqui é de mentira, mas inteiro (aparelhos, faixa, ponto, volume): o caminho é o de verdade, do pedido ao fim."""
import asyncio
import logging
import time

import pytest
import requests

from core import briefing_flow as bf
from core import session
from modules import briefing_music as bm
from modules import entry_greeting, prefs, spotify
from modules import morning_music as mm
from tests.test_briefing_vivo_968 import _comeca, _roda, palco  # noqa: F401

PAUSA, QUER, PULA = bf._pause_music, bf._morning_music_wanted, bf._morning_music_skip  # o palco troca por falsos
ABERTURA, MINHA = "spotify:track:abertura", "spotify:track:minha"
NOMES = {ABERTURA: "Back In Black", MINHA: "Segredo Do Senhor"}


class _Resposta:
    def __init__(self, dado=None, status=200):
        self.dado, self.status_code = dado, status

    def json(self):
        return self.dado


class Spotify:
    def __init__(self):
        self.aberto, self.tocando, self.faixa, self.ponto, self.volume = True, False, "", 0, 70
        self.abriu, self.recusa, self.ignora_play, self.pedidos, self.volumes = 0, 0, 0, [], []

    def abre(self):
        self.abriu += 1
        self.aberto = self.abriu < 99
        return True

    def pede(self, metodo, rota, params=None, json=None, **_k):
        self.pedidos.append((metodo, rota))
        if rota == "/me/player/devices":
            return _Resposta({"devices": [{"id": "pc", "type": "Computer", "name": "PC-DO-SENHOR"}] if self.aberto else []})
        if rota == "/search":
            return _Resposta({"tracks": {"items": [{"uri": ABERTURA, "name": NOMES[ABERTURA], "duration_ms": 255_000}]}})
        if metodo == "GET":
            if not self.faixa:
                return _Resposta(None, 204)
            return _Resposta({"is_playing": self.tocando, "progress_ms": self.ponto, "context": {"uri": "spotify:playlist:x"},
                              "device": {"id": "pc", "volume_percent": self.volume},
                              "item": {"uri": self.faixa, "name": NOMES[self.faixa], "duration_ms": 200_000}})
        if rota.endswith("/pause"):
            self.tocando = False
        elif rota.endswith("/volume"):
            self.volume = params["volume_percent"]
            self.volumes.append(self.volume)
        elif rota.endswith("/play"):
            if self.recusa:
                raise requests.HTTPError(response=_Resposta(status=self.recusa))
            if self.ignora_play:
                self.ignora_play -= 1
                return _Resposta(status=204)
            if json:
                self.faixa = (json.get("uris") or [(json.get("offset") or {}).get("uri")])[0]
                self.ponto = json.get("position_ms", 0)
            self.tocando = True
        return _Resposta(status=204)


@pytest.fixture
def sp(palco, monkeypatch):  # noqa: F811
    s = Spotify()
    monkeypatch.setattr(spotify, "_request", s.pede)
    monkeypatch.setattr(spotify, "_launch_app", s.abre)
    monkeypatch.setattr(spotify, "connected", lambda: True)
    monkeypatch.setattr(bf, "_pause_music", PAUSA)
    monkeypatch.setattr(bf, "_morning_music_wanted", QUER)
    monkeypatch.setattr(bf, "_morning_music_skip", PULA)
    monkeypatch.setattr(mm, "_espera", lambda _s: None)
    monkeypatch.setattr(mm, "LATE_WAIT_S", 1)
    monkeypatch.setattr(entry_greeting, "cabe_saudar", lambda: True)
    prefs.update(silent_mode=False, intro_song_morning=True, briefing_pause_music=True)
    voz, s.durante = bf.speech.speak, []

    async def fala(texto, **k):
        await asyncio.sleep(0.35)  # uma frase leva tempo: a música tem quando entrar
        s.durante.append((s.faixa if s.tocando else "", s.volume))
        return await voz(texto, **k)

    monkeypatch.setattr(bf.speech, "speak", fala)
    return s


def _briefing(palco):  # noqa: F811
    async def cena():
        await _comeca()
        await palco.ate(lambda: "briefing_end" in palco.tipos() and not session.busy, 8)
        await asyncio.wait_for(bf._ultima_musica.fim, 10)
        await asyncio.sleep(0.5)  # o aviso, se houver

    _roda(cena)


@pytest.mark.parametrize("caso", ["fechado", "pausado", "tocando outra"])
def test_briefing_na_hora_e_a_abertura_toca_baixinho(sp, palco, caso, caplog):  # noqa: F811
    caplog.set_level(logging.INFO)
    if caso == "fechado":
        sp.aberto = False
    else:
        sp.faixa, sp.ponto, sp.tocando = MINHA, 61_000, caso == "tocando outra"
    _briefing(palco)
    assert palco.quando("briefing_start") < 0.4 and palco.quando("fala") < 1.2  # nenhum dos três segura a leitura
    assert (ABERTURA, mm.BACKGROUND_VOLUME) in sp.durante and sp.abriu == (caso == "fechado")
    assert not any(t and v > mm.BACKGROUND_VOLUME for t, v in sp.durante), sp.durante  # nada alto por cima da voz
    assert sp.tocando
    if caso == "tocando outra":  # a dele volta do mesmo ponto e no mesmo volume
        assert (sp.faixa, sp.ponto, sp.volume) == (MINHA, 61_000, 70)
    else:
        assert sp.faixa == ABERTURA and sp.volume == mm.target_volume()
    assert bf.FAILED_SPEECH not in palco.falas()
    assert "Música do briefing: tocou em" in caplog.text and "tocando" in caplog.text
    assert not any(n in caplog.text for n in (*NOMES.values(), "PC-DO-SENHOR"))


@pytest.mark.parametrize("com_minha", [False, True])
def test_recusou_avisa_uma_vez_e_o_log_diz_onde_parou(sp, palco, com_minha, caplog):  # noqa: F811
    caplog.set_level(logging.INFO)
    sp.recusa = 403
    if com_minha:
        sp.faixa, sp.tocando = MINHA, True
    _briefing(palco)
    assert sum(f.count(bf.FAILED_SPEECH) for f in palco.falas()) == 1
    assert "erro premium" in caplog.text and "aparelho" in caplog.text
    assert "fala noticias" in palco.falas()


def test_aceitou_e_ficou_parado_tenta_so_mais_uma_vez(sp):
    sp.ignora_play = 1
    assert mm.start() is not None and [p for _m, p in sp.pedidos].count("/me/player/play") == 2
    sp.tocando, sp.faixa, sp.ignora_play, sp.pedidos = False, "", 9, []
    assert mm.start() is None and [p for _m, p in sp.pedidos].count("/me/player/play") == 2
    assert "parada" in mm.ultimo.motivo


def test_escolheu_outra_no_meio_fica_a_dele_e_nao_ha_aviso(sp):
    sp.faixa, sp.tocando = MINHA, True
    antes = bm.pause_if_playing()
    plano = mm.start(None, lambda: False, antes["title"])
    assert plano and sp.faixa == ABERTURA
    sp.faixa, sp.ponto = MINHA, 5
    sp.pedidos = []
    assert not bm.devolver(antes, plano) and all(m == "GET" for m, _p in sp.pedidos)
    sp.faixa, sp.tocando = ABERTURA, False  # pausou a de abertura: quer silêncio
    assert not bm.devolver(antes, plano) and not sp.tocando
    plano.fim = time.monotonic() - 1  # ela acabou sozinha: aí a dele volta
    assert bm.devolver(antes, plano) and sp.faixa == MINHA and sp.tocando


def test_com_a_pausa_desligada_a_dele_segue_e_nao_e_falha(sp, palco):  # noqa: F811
    prefs.update(briefing_pause_music=False)
    sp.faixa, sp.tocando = MINHA, True
    _briefing(palco)
    assert sp.faixa == MINHA and sp.tocando and not any(bf.FAILED_SPEECH in f for f in palco.falas())


def test_cancelar_tira_a_abertura_e_devolve_a_dele(sp, palco):  # noqa: F811
    sp.faixa, sp.tocando, sp.ponto = MINHA, True, 9_000
    palco.espera_na = "fala agenda"

    async def cena():
        await _comeca()
        await palco.ate(lambda: "fala agenda" in palco.falas() and sp.faixa == ABERTURA, 8)
        bf.cancelar()
        await palco.ate(lambda: sp.faixa == MINHA and sp.tocando, 8)

    _roda(cena)
    assert sp.ponto == 9_000 and sp.volume == 70
