"""V9.6.5: o bom dia de Natal, uma vez e só gasto depois de falado, e a versão da visita sem nada privado."""
import asyncio
from datetime import datetime

import pytest

from core import briefing_flow, runtime, session, speech
from modules import access, briefing, calendar_hub, face, festas, prefs, sentinel, tools


MANHA_DE_FESTA = festas.manha_de_festa  # o conftest a desliga para os outros testes


class Natal(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 25, 8, 30)


TEMPO = {"place": "Campinas", "data": {"current": {"temperature_2m": 24.2, "weather_code": 0},
                                       "daily": {"temperature_2m_min": [18], "temperature_2m_max": [30], "precipitation_probability_max": [10]}}}
ALMOCO = {"title": "Almoço na casa da Rute", "start": "2026-12-25T12:30:00", "location": "Rua das Acácias"}


@pytest.fixture(autouse=True)
def natal(monkeypatch):
    monkeypatch.setattr(festas, "manha_de_festa", MANHA_DE_FESTA)
    monkeypatch.setattr(session, "turn_id", session.turn_id)  # o cancelamento de um teste não passa para os outros
    monkeypatch.setattr(briefing, "datetime", Natal)
    monkeypatch.setattr(festas, "datetime", Natal)
    monkeypatch.setattr(tools, "_fetch_weather", lambda cidade: TEMPO)
    monkeypatch.setattr(calendar_hub, "connected", lambda: True)
    monkeypatch.setattr(calendar_hub, "upcoming_events", lambda days=1, limit=10: [ALMOCO])
    monkeypatch.setattr(face, "get_name", lambda: "Ana")
    monkeypatch.setattr(briefing.email_triage, "triage", lambda: pytest.fail("e-mail no bom dia de festa"))
    enviados = []

    async def broadcast(m, *a, **k):
        enviados.append(m)

    monkeypatch.setattr(runtime.manager, "broadcast", broadcast)
    return enviados


def test_bom_dia_curto_com_clima_agenda_e_toque():
    d = asyncio.run(briefing.build_for("morning")())
    assert d["festivo"] and d["greeting"].startswith("Feliz Natal, Ana. Hoje é sexta-feira, 25 de dezembro.")
    assert [s["tab"] for s in d["segments"]] == ["clima", "agenda"]
    assert "Almoço na casa da Rute" in d["speech"] and len(d["speech"]) < 520


def test_sem_compromisso_a_agenda_nao_entra(monkeypatch):
    monkeypatch.setattr(calendar_hub, "upcoming_events", lambda days=1, limit=10: [])
    d = asyncio.run(briefing.build_for("morning")())
    assert [s["tab"] for s in d["segments"]] == ["clima"]


def test_agenda_que_falha_nao_vira_dia_livre(monkeypatch):
    monkeypatch.setattr(calendar_hub, "upcoming_events", lambda **k: 1 / 0)
    d = asyncio.run(briefing.build_for("morning")())
    assert "Não consegui ler o Google Agenda" in d["speech"] and "livre" not in d["speech"]


def _falar(monkeypatch, texto, tocar):
    monkeypatch.setattr(speech, "generate_and_play_speech", tocar)

    async def cena():
        try:
            await speech.speak(texto, release_busy=False, idle_after=False)
        except asyncio.CancelledError:
            pass
        await asyncio.sleep(0.05)
        await asyncio.gather(*[t for t in asyncio.all_tasks() if t is not asyncio.current_task()], return_exceptions=True)

    asyncio.run(cena())


def test_so_gasta_depois_de_falado(monkeypatch):
    abertura = asyncio.run(briefing.build_for("morning")())["greeting"]

    async def falha(*a, **k):
        raise RuntimeError("voz fora do ar")

    async def cancelada(*a, **k):
        session.turn_id += 1

    async def fala(*a, **k):
        return None

    _falar(monkeypatch, abertura, falha)
    assert festas.saudacao() == "Feliz Natal"
    _falar(monkeypatch, abertura, cancelada)
    assert festas.saudacao() == "Feliz Natal"
    prefs.update(silent_mode=True)
    _falar(monkeypatch, abertura, fala)
    assert festas.saudacao() == "Feliz Natal"  # no silêncio ninguém ouviu
    prefs.update(silent_mode=False)
    _falar(monkeypatch, "Feliz Natal a todos desta casa.", fala)
    assert festas.saudacao() == "Feliz Natal"  # não era a abertura
    _falar(monkeypatch, abertura, fala)
    assert festas.saudacao() == "" and not festas.manha_de_festa(Natal.now())


def test_agenda_desconectada_e_clima_fora_sao_ditos(monkeypatch):
    monkeypatch.setattr(calendar_hub, "connected", lambda: False)
    monkeypatch.setattr(tools, "_fetch_weather", lambda cidade: 1 / 0)
    d = asyncio.run(briefing.build_for("morning")())
    assert [s["tab"] for s in d["segments"]] == ["clima", "agenda"]
    assert "não está conectado" in d["speech"] and "Não consegui ver o clima" in d["speech"] and "livre" not in d["speech"]


def _sequencia(monkeypatch, tocar, silencio=False):
    """O bom dia de verdade, da montagem à voz: devolve os textos que chegaram à voz."""
    ditos = []

    async def voz(texto, *a, **k):
        ditos.append(texto)
        return await tocar()

    class Musica:
        async def _nada(self, *a, **k):
            return None

        wait_pause = _nada

        def por_que_nao(self):
            return ""

        def encerrar(self, canceled): ...

    monkeypatch.setattr(speech, "generate_and_play_speech", voz)
    monkeypatch.setattr(briefing_flow, "VOICE_RETRY_S", 0)
    monkeypatch.setattr(briefing_flow, "MAX_READ_S", 0)
    monkeypatch.setattr(briefing_flow, "SILENT_STEP_SECONDS", 0)
    monkeypatch.setattr(briefing_flow.tts_module, "prefetch", lambda *a, **k: None)
    monkeypatch.setattr(briefing_flow.memory, "add_conversation", lambda *a: None)
    prefs.update(silent_mode=silencio)

    async def cena():
        dados = await briefing.build_for("morning")()
        await briefing_flow.run_sequence("bom dia", session.turn_id, dados, 10, Musica())
        return dados

    dados = asyncio.run(cena())
    prefs.update(silent_mode=False)
    return dados, ditos


async def _ok():
    return None


async def _sem_voz():
    raise RuntimeError("voz fora do ar")


def test_o_texto_que_o_fluxo_fala_gasta_a_saudacao_e_a_versao(monkeypatch):
    dados, ditos = _sequencia(monkeypatch, _ok)
    assert ditos[0].startswith("Feliz Natal, Ana. Hoje é") and ditos[0].endswith(dados["opening_speech"])
    assert ditos[1:-1] == [s["speech"] for s in dados["segments"]] and ditos[-1] == dados["closing"]
    assert festas.saudacao() == "" and not festas.manha_de_festa(Natal.now())


def test_sem_voz_em_nenhuma_parte_nada_se_gasta(monkeypatch):
    _sequencia(monkeypatch, _sem_voz)
    assert festas.saudacao() == "Feliz Natal" and festas.manha_de_festa(Natal.now())


def test_voz_que_so_falha_na_abertura_gasta_a_versao_mas_nao_a_saudacao(monkeypatch):
    n = []

    async def falha_no_comeco():
        n.append(1)
        if len(n) <= 2:  # a abertura e a segunda tentativa dela
            raise RuntimeError("voz fora do ar")

    _sequencia(monkeypatch, falha_no_comeco)
    assert not festas.manha_de_festa(Natal.now()) and festas.saudacao() == "Feliz Natal"


def test_no_silencioso_leu_na_tela_e_reiniciar_nao_repete(monkeypatch):
    _, ditos = _sequencia(monkeypatch, _ok, silencio=True)
    assert ditos == [] and festas.saudacao() == "Feliz Natal"
    import json

    assert json.loads(festas._PATH.read_text(encoding="utf-8")) == {"visto": "natal-2026"}  # noqa: SLF001 - em arquivo, não na memória
    assert not festas.manha_de_festa(Natal.now())


def test_outra_montagem_no_meio_nao_atrapalha(monkeypatch):
    primeira = asyncio.run(briefing.build_for("morning")())["greeting"]
    monkeypatch.setattr(face, "get_name", lambda: "")
    asyncio.run(briefing.build_for("morning")())
    festas.marcar_saudacao(primeira)
    assert festas.saudacao() == ""
    assert not festas.e_a_abertura("Feliz Natal a todos. Hoje é sexta-feira, 25 de dezembro.")


def test_boa_noite_da_visita_se_despede(monkeypatch):
    monkeypatch.setattr(access, "_state", access.GUEST)
    monkeypatch.setattr(access, "_method", "guest")
    TEMPO2 = {**TEMPO, "data": {**TEMPO["data"], "daily": {"temperature_2m_min": [18, 17], "temperature_2m_max": [30, 28]}}}
    monkeypatch.setattr(tools, "_fetch_weather", lambda cidade: TEMPO2)
    r = asyncio.run(sentinel.classify_and_answer("boa noite", "guest"))["reply"]
    assert r == "Boa noite, e feliz Natal a todos. Bom descanso. Amanhã, mínima de 17 e máxima de 28 graus."


def test_mostrado_em_silencio_o_proximo_volta_ao_resumo_de_sempre():
    festas.marcar_vista()
    assert not festas.manha_de_festa(Natal.now()) and festas.saudacao() == "Feliz Natal"


@pytest.mark.parametrize("quem", ["visita", "familia"])
def test_visita_recebe_a_versao_generica(monkeypatch, quem):
    monkeypatch.setattr(access, "_state", access.GUEST)
    monkeypatch.setattr(access, "_method", "familia" if quem == "familia" else "guest")
    r = asyncio.run(sentinel.classify_and_answer("bom dia", "guest"))
    assert r["public"] and not r["requires_unlock"]
    assert r["reply"] == "Feliz Natal a todos. Hoje é sexta-feira, 25 de dezembro. Agora faz 24 graus, céu limpo, com máxima de 30."
    assert festas.saudacao() == "Feliz Natal"  # a do dono continua esperando


def test_com_o_rosto_no_modo_familia_o_briefing_continua_generico(monkeypatch):
    monkeypatch.setattr(access, "familia", lambda: "pausada")
    d = asyncio.run(briefing.build_for("morning")())
    texto = asyncio.run(briefing.text_for("morning")())
    for privado in ("Ana", "Rute", "Campinas", "Acácias"):
        assert privado not in str(d) and privado not in texto


def test_o_fluxo_nao_marca_ao_comecar(monkeypatch):
    monkeypatch.setattr(briefing_flow, "start_music", lambda mode: None)

    async def nada(*a, **k):
        return None

    monkeypatch.setattr(briefing_flow, "run_sequence", nada)
    asyncio.run(briefing_flow.start("bom dia", session.turn_id, 10))
    assert festas.saudacao() == "Feliz Natal"
