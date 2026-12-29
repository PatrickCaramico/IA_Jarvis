"""V9.6.8: o briefing começa na hora, a música nunca o segura, e interrompido ele pausa e continua: nunca some calado.

Em 28/12: 10 s de "Conectando ao Spotify", os cartões sumiram num clique na central e ficou só a música tocando."""
import asyncio
import threading
import time

import pytest

from core import briefing_flow as bf
from core import runtime, session, speech
from modules import access, briefing, microfone, prefs, telao, tts
from modules import morning_music as mm


def _dados(modo="morning"):
    segs = [{"tab": a, "progress": a, "speech": f"fala {a}", "card": {"kind": "metrics", "title": a}} for a in ("clima", "agenda", "noticias")]
    return {"mode": modo, "title": "BRIEFING", "tabs": [{"id": s["tab"], "label": s["tab"]} for s in segs], "greeting": "Bom dia, senhor.",
            "opening": "PANORAMA", "opening_sub": "", "opening_speech": "Três assuntos.", "segments": segs, "insight": None, "readiness": None,
            "closing": "Hoje, foco.", "speech": "tudo"}


class Palco:
    """O que chegou às telas e à voz, na ordem, com a hora."""

    def __init__(self):
        self.passos, self.espera_na, self.montar_s, self.t0 = [], "", 0.0, time.monotonic()
        self.solta = asyncio.Event()

    def tipos(self):
        return [p[0] for p in self.passos]

    def falas(self):
        return [p[1] for p in self.passos if p[0] == "fala"]

    def quando(self, tipo):
        return next(p[2] for p in self.passos if p[0] == tipo) - self.t0

    async def ate(self, cond, s=3.0):
        fim = time.monotonic() + s
        while not cond():
            assert time.monotonic() < fim, self.passos
            await asyncio.sleep(0.01)


@pytest.fixture
def palco(monkeypatch):
    p = Palco()

    async def fala(texto, **_k):
        turno = session.turn_id
        p.passos.append(("fala", texto, time.monotonic()))
        while p.espera_na and p.espera_na in texto and session.turn_id == turno and not (bf._skip and bf._skip.is_set()):
            await asyncio.sleep(0.01)
        return session.turn_id == turno

    async def manda(ev, **_k):
        if ev["type"].startswith("briefing"):
            p.passos.append((ev["type"], ev, time.monotonic()))

    async def sem_pausa():
        return None

    def montar(modo):
        async def _():
            await asyncio.sleep(p.montar_s)
            ola = briefing._ja_dito.get()
            return {**_dados(modo), "greeting": ola or "Bom dia, senhor."}
        return _

    monkeypatch.setattr(speech, "speak", fala)
    monkeypatch.setattr(runtime.manager, "broadcast", manda)
    monkeypatch.setattr(tts, "prefetch", lambda *a, **k: None)
    monkeypatch.setattr(tts, "stop_playback", lambda *a, **k: None)
    monkeypatch.setattr(prefs, "is_silent_mode", lambda: False)
    monkeypatch.setattr(bf, "_pause_music", sem_pausa)
    monkeypatch.setattr(bf, "_morning_music_wanted", lambda: False)
    monkeypatch.setattr(bf, "_morning_music_skip", lambda: "off")
    monkeypatch.setattr(briefing, "build_for", montar)
    monkeypatch.setattr(telao, "impede", lambda *a, **k: "um_monitor")
    monkeypatch.setattr(access, "is_restricted", lambda: False)
    monkeypatch.setattr(access, "familia", lambda: False)
    monkeypatch.setattr(microfone, "situacao", lambda: {"estado": "espera"})
    monkeypatch.setattr(bf, "QUIETO_S", {"pedido": 0.1, "voz": 0.15})
    monkeypatch.setattr(bf, "PASSO_S", 0.02)
    session.busy = session.speaking = False
    bf._pausa = bf._skip = None
    yield p
    bf._pausa = bf._skip = None
    session.busy = session.speaking = False


async def _comeca():
    session.busy = True
    return await bf.start("bom dia", session.turn_id, 10, "morning")


def _roda(cena):
    asyncio.run(asyncio.wait_for(cena(), 15))


# ------------------------------------------------------------------ na hora
def test_a_tela_e_a_voz_comecam_antes_de_o_resto_ficar_pronto(palco):
    palco.montar_s = 0.6

    async def cena():
        await _comeca()
        await palco.ate(lambda: "briefing_end" in palco.tipos() and not session.busy)

    _roda(cena)
    assert palco.quando("briefing_start") < 0.4 and palco.quando("fala") < 0.4  # 0,6 s é a montagem
    primeiro, segundo = [p[1] for p in palco.passos if p[0] == "briefing_start"]
    assert primeiro["preparando"] and primeiro["plan"] == [] and primeiro["text"] == palco.falas()[0]
    assert len(segundo["plan"]) == 3 and not segundo.get("preparando")
    falas = palco.falas()
    assert falas[1:] == ["Três assuntos.", "fala clima", "fala agenda", "fala noticias", "Hoje, foco."]  # o cumprimento, uma vez só


def test_a_musica_lenta_nao_segura_nada_e_entra_depois(palco, monkeypatch):
    monkeypatch.setattr(bf, "_morning_music_wanted", lambda: True)
    fins = []
    monkeypatch.setattr(mm, "finish", lambda plan, canceled=False, **k: fins.append((plan.song, canceled)))

    async def lenta(desistiu):
        await asyncio.sleep(0.5)
        return mm.Plan("x", playing=True)

    monkeypatch.setattr(bf, "_morning_music_start", lenta)

    async def cena():
        await _comeca()
        await palco.ate(lambda: "briefing_end" in palco.tipos())
        await palco.ate(lambda: fins)

    _roda(cena)
    assert palco.quando("fala") < 0.4 and fins == [("x", False)]
    assert not any("Spotify" in f for f in palco.falas())


def test_montagem_que_falha_limpa_a_tela_e_a_musica(palco, monkeypatch):
    def quebra(_modo):
        async def _():
            raise RuntimeError("sem rede")
        return _

    monkeypatch.setattr(briefing, "build_for", quebra)

    async def cena():
        with pytest.raises(RuntimeError):
            await _comeca()
        await palco.ate(lambda: "briefing_fim" in palco.tipos())

    _roda(cena)
    assert not bf.active() and not bf.pausado() and telao._passando is None


def test_com_visita_ou_festa_o_cumprimento_espera_o_briefing(monkeypatch):
    monkeypatch.setattr(briefing, "_com_visita", lambda: True)
    assert briefing.ola_ja("morning") == ""
    monkeypatch.setattr(briefing, "_com_visita", lambda: False)
    monkeypatch.setattr(briefing, "_festiva", lambda now, nome: "Feliz Natal.")
    assert briefing.ola_ja("morning") == ""
    monkeypatch.setattr(briefing, "_festiva", lambda now, nome: "")
    ola = briefing.ola_ja("evening")
    assert ola and briefing._ja_dito.get() == ola
    briefing.esquecer_ola()


# ------------------------------------------------------------------ interrompeu
def test_cancelar_pausa_diz_que_pausou_e_continua_do_mesmo_assunto(palco):
    palco.espera_na = "fala agenda"

    async def cena():
        await _comeca()
        await palco.ate(lambda: "fala agenda" in palco.falas())
        bf.cancelar()
        session.turn_id += 1
        session.busy = False
        await palco.ate(lambda: bf.PAUSED_SPEECH in palco.falas())
        pausa = next(p[1] for p in palco.passos if p[0] == "briefing_pausado")
        assert (pausa["em"], pausa["total"], pausa["sozinho"]) == (2, 3, False)
        await asyncio.sleep(0.4)
        assert bf.pausado() and not bf.active()  # parou porque mandaram: não volta sozinho
        palco.espera_na = ""
        assert bf.continuar()
        await palco.ate(lambda: "briefing_end" in palco.tipos() and not session.busy)

    _roda(cena)
    falas = palco.falas()
    assert falas[falas.index(bf.PAUSED_SPEECH) + 1:] == [f"{bf.VOLTA} fala agenda", "fala noticias", "Hoje, foco."]
    assert not bf.pausado()


@pytest.mark.parametrize("motivo", ["pedido", "voz"])
def test_pedido_ou_jarvis_no_meio_volta_sozinho_depois_da_resposta(palco, motivo):
    palco.espera_na = "fala clima"

    async def cena():
        await _comeca()
        await palco.ate(lambda: "fala clima" in palco.falas())
        if motivo == "pedido":
            await bf.interromper("pedido")
        else:
            bf.marcar_interrupcao("voz")
            session.turn_id += 1
        palco.espera_na = ""
        session.busy = True  # respondendo
        await palco.ate(bf.pausado)
        await asyncio.sleep(0.4)
        assert bf.pausado()  # não fala por cima da resposta
        session.busy = False
        await palco.ate(lambda: "briefing_end" in palco.tipos())

    _roda(cena)
    assert f"{bf.VOLTA} fala clima" in palco.falas() and bf.PAUSED_SPEECH not in palco.falas()


def test_ouvindo_o_senhor_ele_nao_volta_a_falar(palco, monkeypatch):
    palco.espera_na = "fala clima"
    monkeypatch.setattr(microfone, "situacao", lambda: {"estado": "ouvindo"})

    async def cena():
        await _comeca()
        await palco.ate(lambda: "fala clima" in palco.falas())
        bf.marcar_interrupcao("voz")
        session.turn_id += 1
        session.busy = False
        await palco.ate(bf.pausado)
        await asyncio.sleep(0.5)
        assert bf.pausado()
        bf.encerrar()

    _roda(cena)


def test_cancelar_de_novo_encerra_e_tira_da_tela(palco):
    palco.espera_na = "fala clima"

    async def cena():
        await _comeca()
        await palco.ate(lambda: "fala clima" in palco.falas())
        bf.cancelar()
        session.turn_id += 1
        session.busy = False
        await palco.ate(bf.pausado)
        bf.cancelar()
        await palco.ate(lambda: "briefing_fim" in palco.tipos())

    _roda(cena)
    assert not bf.pausado() and not bf.continuar()


@pytest.mark.parametrize("o_que", ["bloqueou", "visita", "velho"])
def test_pausa_que_perdeu_o_sentido_acaba_calada(palco, monkeypatch, o_que):
    palco.espera_na = "fala clima"

    async def cena():
        await _comeca()
        await palco.ate(lambda: "fala clima" in palco.falas())
        if o_que == "bloqueou":
            monkeypatch.setattr(access, "is_restricted", lambda: True)
        elif o_que == "visita":
            monkeypatch.setattr(access, "familia", lambda: True)
        else:
            monkeypatch.setattr(bf, "PAUSA_VALE_S", 0)
        bf.cancelar()
        session.turn_id += 1
        session.busy = False
        await palco.ate(lambda: "briefing_fim" in palco.tipos())

    _roda(cena)
    assert not bf.pausado() and bf.PAUSED_SPEECH not in palco.falas()


def test_interromper_no_conselho_final_nao_pausa(palco):
    palco.espera_na = "Hoje, foco."

    async def cena():
        await _comeca()
        await palco.ate(lambda: "Hoje, foco." in palco.falas())
        bf.cancelar()
        session.turn_id += 1
        session.busy = False
        await palco.ate(lambda: not bf.active())

    _roda(cena)
    assert not bf.pausado()  # já tinha dito tudo


def test_briefing_novo_toma_o_lugar_do_pausado(palco):
    palco.espera_na = "fala clima"

    async def cena():
        await _comeca()
        await palco.ate(lambda: "fala clima" in palco.falas())
        bf.cancelar()
        session.turn_id += 1
        session.busy = False
        await palco.ate(bf.pausado)
        palco.espera_na = ""
        palco.passos.clear()
        await _comeca()
        assert not bf.pausado()
        await palco.ate(lambda: "briefing_end" in palco.tipos())

    _roda(cena)
    assert "fala clima" in palco.falas()


# ------------------------------------------------------------------ a música não fica sozinha
def test_cancelado_com_o_spotify_abrindo_a_musica_nao_comeca(palco, monkeypatch):
    """O caso de 28/12: cancelou enquanto o Spotify abria, e 20 s depois a música entrou sem briefing nenhum."""
    monkeypatch.setattr(bf, "_morning_music_wanted", lambda: True)
    solta, tocou = threading.Event(), []

    def abrindo(today=None, desistiu=lambda: False):
        solta.wait(5)
        if desistiu():
            return None
        tocou.append(1)
        return mm.Plan("x", playing=True)

    monkeypatch.setattr(mm, "start", abrindo)
    palco.espera_na = "fala clima"

    async def cena():
        await _comeca()
        await palco.ate(lambda: "fala clima" in palco.falas())
        bf.cancelar()
        session.turn_id += 1
        session.busy = False
        for t in list(runtime.background_tasks):  # é o que o /api/cancel faz
            t.cancel()
        await palco.ate(bf.pausado)
        solta.set()
        await asyncio.sleep(0.3)
        bf.encerrar()

    _roda(cena)
    assert tocou == []


def test_a_musica_dele_para_junto_e_a_escolhida_pelo_senhor_nao(monkeypatch):
    feito = []
    tocando = {"state": "playing", "title": "Back in Black"}
    monkeypatch.setattr(mm.spotify, "now_playing", lambda: tocando)
    monkeypatch.setattr(mm.spotify, "pause", lambda: feito.append("pause"))
    monkeypatch.setattr(mm.spotify, "set_volume", lambda v, d=None: feito.append(v))
    plano = mm.Plan("x", "pc1", playing=True, title="Back in Black")
    mm.finish(plano, canceled=True, sleep=lambda s: None)
    assert feito == ["pause"]  # antes o volume SUBIA
    tocando["title"] = "Outra"
    feito.clear()
    mm.finish(plano, canceled=True, sleep=lambda s: None)
    assert feito == []


# ------------------------------------------------------------------ rotas e a medida
def test_rotas_de_continuar_e_encerrar(palco):
    from routes import productivity as r

    async def cena():
        assert await r.continuar_briefing() == {"ok": False} and await r.encerrar_briefing() == {"ok": False}
        palco.espera_na = "fala clima"
        await _comeca()
        await palco.ate(lambda: "fala clima" in palco.falas())
        bf.cancelar()
        session.turn_id += 1
        session.busy = False
        await palco.ate(bf.pausado)
        palco.espera_na = ""
        assert await r.continuar_briefing() == {"ok": True}
        await palco.ate(lambda: "briefing_end" in palco.tipos())

    _roda(cena)


def test_o_tempo_fica_no_registro_sem_conteudo(palco, caplog):
    caplog.set_level("INFO")

    async def cena():
        await _comeca()
        await palco.ate(lambda: "briefing_end" in palco.tipos() and not bf.active())

    _roda(cena)
    linha = next(r.getMessage() for r in caplog.records if r.getMessage().startswith("Tempo do briefing"))
    assert "central 0." in linha and "segunda tela não entrou" in linha
    assert not any("fala clima" in r.getMessage() for r in caplog.records)


# ------------------------------------------------------------------ a janela dos cartões
def test_a_ilha_sabe_do_pedido_na_hora(monkeypatch):
    async def cena():
        espera = asyncio.create_task(telao.esperar_mudar(0))
        await asyncio.sleep(0.1)
        assert not espera.done()
        monkeypatch.setattr(telao, "_s", {"id": 7, "monitor": "m", "tipo": "briefing", "forma": "cheia"})
        t = time.monotonic()
        assert (await espera)["id"] == 7 and time.monotonic() - t < 0.3
        assert await telao.esperar_mudar(7, limite=0.1)  # nada mudou: volta no prazo com o mesmo

    _roda(cena)
