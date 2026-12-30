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

    async def lenta(desistiu, minha=""):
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


# ------------------------------------------------------------------ segunda revisão (itens 32 a 39)
async def _parado_em(palco, texto):
    palco.espera_na = texto
    await _comeca()
    await palco.ate(lambda: texto in palco.falas())


async def _cancela():
    bf.cancelar()
    session.turn_id += 1
    session.busy = False


def _dos_tipos(palco, tipo):
    return [p[1] for p in palco.passos if p[0] == tipo]


def test_todo_evento_diz_de_qual_briefing_e(palco):
    async def cena():
        await _parado_em(palco, "fala clima")
        await _cancela()
        await palco.ate(bf.pausado)
        bf.encerrar()
        palco.espera_na = ""
        await _comeca()
        await palco.ate(lambda: "briefing_end" in palco.tipos() and not session.busy)

    _roda(cena)
    ids = [p[1]["id"] for p in palco.passos if p[0] != "fala"]
    primeiro, segundo = ids[0], ids[-1]
    assert set(ids) == {primeiro, segundo} and primeiro < segundo
    assert _dos_tipos(palco, "briefing_fim")[0]["id"] == primeiro


def test_emergencia_nao_anuncia_a_pausa_e_nao_volta_sozinho(palco):
    async def cena():
        await _parado_em(palco, "fala clima")
        await bf.socorro()
        palco.espera_na = ""
        await palco.ate(bf.pausado)
        await asyncio.sleep(0.9)
        assert bf.pausado() and not bf.active()
        assert _dos_tipos(palco, "briefing_pausado")[-1]["sozinho"] is False
        bf.encerrar()

    _roda(cena)
    assert bf.PAUSED_SPEECH not in palco.falas()


def test_emergencia_com_o_briefing_ja_pausado_por_um_pedido_tambem_segura(palco):
    async def cena():
        await _parado_em(palco, "fala clima")
        await bf.interromper("pedido")
        session.busy = True
        await palco.ate(bf.pausado)
        await bf.socorro()
        palco.espera_na, session.busy = "", False
        await asyncio.sleep(0.5)
        assert bf.pausado() and not bf.active()
        bf.encerrar()

    _roda(cena)


def test_visita_que_chega_no_meio_encerra_antes_do_proximo_assunto(palco, monkeypatch):
    async def cena():
        await _parado_em(palco, "fala clima")
        monkeypatch.setattr(access, "familia", lambda: "ligada")
        palco.espera_na = ""
        await palco.ate(lambda: "briefing_fim" in palco.tipos() and not bf.active())

    _roda(cena)
    assert "fala agenda" not in palco.falas() and not session.busy and not bf.pausado()


def test_pedido_ja_com_gente_por_perto_segue_ate_o_fim(palco, monkeypatch):
    monkeypatch.setattr(access, "familia", lambda: "pausada")

    async def cena():
        await _comeca()
        await palco.ate(lambda: "briefing_end" in palco.tipos())

    _roda(cena)


@pytest.mark.parametrize("o_que", ["visita", "velho", "dados"])
def test_continuar_reconfere_visita_e_idade(palco, monkeypatch, o_que):
    async def cena():
        await _parado_em(palco, "fala clima")
        await _cancela()
        await palco.ate(bf.pausado)
        monkeypatch.setattr(bf, "PASSO_S", 5)  # o vigia da pausa ainda não olhou
        await asyncio.sleep(0.05)
        if o_que == "visita":
            monkeypatch.setattr(access, "familia", lambda: "ligada")
        elif o_que == "velho":
            bf._pausa["desde"] -= bf.PAUSA_VALE_S + 1
            bf._pausa["em"] = time.monotonic()  # "continua" repetido não renova
        else:
            bf._pausa["data"]["lido_em"] -= bf.DADOS_VALEM_S + 1
        assert not bf.continuar() and not bf.continuar_depois() and not bf.pausado()
        await palco.ate(lambda: "briefing_fim" in palco.tipos())

    _roda(cena)


def test_voltando_depois_de_um_tempo_ele_diz_de_que_horas_sao_os_dados(palco):
    async def cena():
        await _parado_em(palco, "fala agenda")
        await _cancela()
        await palco.ate(bf.pausado)
        bf._pausa["data"]["lido_em"] -= bf.DADOS_NOVOS_S + 60
        palco.espera_na = ""
        assert bf.continuar()
        await palco.ate(lambda: "briefing_end" in palco.tipos())

    _roda(cena)
    assert any(f.startswith("Voltando ao briefing, com os dados das ") and f.endswith("fala agenda") for f in palco.falas())


def test_a_vez_so_e_devolvida_quando_ele_para_de_emitir(palco, monkeypatch):
    solta = asyncio.Event()

    async def teimosa(texto):
        palco.passos.append(("fala", texto, time.monotonic()))
        if "clima" in texto:
            await solta.wait()
        return True

    monkeypatch.setattr(bf, "_say_or_skip", teimosa)

    async def cena():
        await _comeca()
        await palco.ate(lambda: "fala clima" in palco.falas())
        await bf.interromper("pedido")
        assert session.busy and bf.active()  # passaram os 2 s e ele não parou
        solta.set()
        await palco.ate(lambda: not session.busy)
        assert bf.pausado()
        bf.encerrar()

    _roda(cena)


@pytest.mark.parametrize("de", ["outro aparelho", "rotina"])
def test_pedido_de_outro_aparelho_ou_rotina_espera_o_assunto_acabar(palco, monkeypatch, de):
    from core import voice_route

    async def cena():
        await _parado_em(palco, "fala clima")
        ficha = voice_route.set_target("celular123" if de == "outro aparelho" else None)
        await bf.chegou_pedido(de == "rotina")
        voice_route.reset(ficha)
        await asyncio.sleep(0.2)
        assert session.busy and bf.active()  # quem está na sala continua ouvindo
        palco.espera_na = ""
        await palco.ate(lambda: not session.busy)
        session.busy = True  # atendendo o outro
        assert "fala agenda" not in palco.falas()
        await asyncio.sleep(0.2)
        session.busy = False
        await palco.ate(lambda: "briefing_end" in palco.tipos())

    _roda(cena)
    assert f"{bf.VOLTA} fala agenda" in palco.falas()


def test_quem_ouve_o_briefing_e_atendido_na_hora(palco):
    async def cena():
        await _parado_em(palco, "fala clima")
        await bf.chegou_pedido()
        assert not session.busy and not bf.active()
        bf.encerrar()

    _roda(cena)


def test_cancelar_duas_vezes_encerra_mesmo_com_a_frase_de_pausa_saindo(palco, monkeypatch):
    async def cena():
        await _parado_em(palco, "fala clima")
        await _cancela()
        palco.espera_na = bf.PAUSED_SPEECH
        await palco.ate(lambda: bf.PAUSED_SPEECH in palco.falas())
        session.speaking = 1
        bf.cancelar()
        session.speaking = 0
        assert not bf.pausado()
        await palco.ate(lambda: "briefing_fim" in palco.tipos())

    _roda(cena)


def test_cancelar_duas_vezes_antes_de_ele_parar_tambem_encerra(palco):
    async def cena():
        await _parado_em(palco, "fala clima")
        bf.cancelar()
        await _cancela()
        await palco.ate(lambda: "briefing_fim" in palco.tipos())

    _roda(cena)
    assert not bf.pausado()


def test_novo_que_nao_ficou_pronto_devolve_o_pausado(palco, monkeypatch):
    def quebra(_modo):
        async def _():
            raise RuntimeError("sem rede")
        return _

    async def cena():
        await _parado_em(palco, "fala agenda")
        await _cancela()
        await palco.ate(bf.pausado)
        velho = bf._pausa["dono"]["id"]
        palco.passos.clear()
        monkeypatch.setattr(briefing, "build_for", quebra)
        with pytest.raises(RuntimeError):
            await _comeca()
        session.busy = False
        await palco.ate(lambda: "briefing_pausado" in palco.tipos())
        volta = _dos_tipos(palco, "briefing_start")[-1]
        assert volta["id"] == velho and volta["volta"] and len(volta["plan"]) == 3
        palco.espera_na = ""
        assert bf.continuar()
        await palco.ate(lambda: "briefing_end" in palco.tipos())

    _roda(cena)
    assert f"{bf.VOLTA} fala agenda" in palco.falas()


@pytest.mark.parametrize("ha, familia, cabe, diz", [(1, "", True, True), (30, "", True, False), (1, "ligada", True, False), (1, "", False, False)])
def test_falha_do_spotify_so_e_dita_na_hora_e_com_o_dono(palco, monkeypatch, ha, familia, cabe, diz):
    from modules import entry_greeting

    monkeypatch.setattr(access, "familia", lambda: familia)
    monkeypatch.setattr(entry_greeting, "cabe_saudar", lambda: cabe)

    async def cena():
        await bf._dizer_falha(ha)
        await asyncio.sleep(0.05)

    _roda(cena)
    assert (bf.FAILED_SPEECH in palco.falas()) is diz


# ------------------------------------------------------------------ a música, sem corrida
@pytest.fixture
def spot(monkeypatch):
    feito, agora = [], {"state": "paused", "title": "Back in Black", "progress_ms": 60000, "duration_ms": 255000}
    monkeypatch.setattr(mm.spotify, "now_playing", lambda: dict(agora))
    monkeypatch.setattr(mm.spotify, "pause", lambda: feito.append("pause"))
    monkeypatch.setattr(mm.spotify, "play", lambda: feito.append("play"))
    monkeypatch.setattr(mm.spotify, "set_volume", lambda v, d=None: feito.append(v))
    monkeypatch.setattr(mm.spotify, "find_track", lambda q: {"uri": "u", "name": "Back in Black", "duration_ms": 255000})
    monkeypatch.setattr(mm.spotify, "ensure_device", lambda **k: "pc1")
    monkeypatch.setattr(mm.spotify, "_play", lambda *a, **k: feito.append("play"))
    monkeypatch.setattr(mm, "wanted", lambda today=None: "Back in Black")
    return feito, agora


def _plano(titulo="Back in Black"):
    return mm.Plan("x", "pc1", "u", playing=True, title=titulo)


def test_voltar_so_mexe_na_musica_dele(spot):
    feito, agora = spot
    assert mm.voltar(_plano()) and feito == [mm.BACKGROUND_VOLUME, "play"]
    feito.clear()
    agora["state"] = "playing"
    assert mm.voltar(_plano()) and "play" not in feito  # já tocando
    feito.clear()
    for estado in ("playing", "paused"):
        agora.update(state=estado, title="Outra")
        assert mm.voltar(_plano()) is None
    assert feito == []


@pytest.mark.parametrize("qual", ["start", "voltar", "start_late"])
def test_cancelar_com_o_play_a_caminho_nao_deixa_a_musica_sozinha(spot, monkeypatch, qual):
    feito, agora = spot
    if qual != "voltar":
        agora["state"] = "idle"

    def toca(*a, **k):
        feito.append("play")
        agora["state"] = "playing"

    monkeypatch.setattr(mm.spotify, "play", toca)
    monkeypatch.setattr(mm.spotify, "_play", toca)
    desistiu = lambda: "play" in feito  # noqa: E731 - cancelou logo depois de o play sair
    r = {"start": lambda: mm.start(desistiu=desistiu), "voltar": lambda: mm.voltar(_plano(), desistiu),
         "start_late": lambda: mm.start_late(desistiu=desistiu)}[qual]()
    assert not r and feito[-1] == "pause"


def test_calar_sem_nome_nao_pausa_nada_e_a_emendada_para(spot):
    feito, agora = spot
    agora.update(state="playing", title="Qualquer")
    assert not mm.calar(_plano("")) and feito == []
    plano = _plano()
    plano.fim = time.monotonic() - 40  # a dele acabou há 40 s, e esta começou logo em seguida
    agora["progress_ms"] = 39000
    assert mm.calar(plano) and feito == ["pause"]
    feito.clear()
    agora["progress_ms"] = 5000  # começou bem depois: foi o senhor que escolheu
    assert not mm.calar(plano) and feito == []


def test_no_fim_o_volume_so_sobe_se_a_musica_for_a_dele(spot):
    feito, agora = spot
    for estado, titulo in (("paused", "Back in Black"), ("playing", "Outra")):
        agora.update(state=estado, title=titulo)
        mm.finish(_plano(), sleep=lambda s: None)
    assert feito == []


def test_prazo_vencido_a_thread_atrasada_nao_liga_a_musica(monkeypatch):
    async def cena():
        m = bf.Music("morning")
        assert not m._desistiu()
        m.ready.set()
        assert m._desistiu()

    _roda(cena)
