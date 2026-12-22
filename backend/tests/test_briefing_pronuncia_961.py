"""V9.6.1: a voz soletra as siglas ("IA" -> "I.A"), sem estragar palavras normais e sem mudar a tela."""

import pytest

from modules import pronuncia, tts


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Novos modelos de IA chegam hoje.", "Novos modelos de I.A chegam hoje."),
        ("IA: o que muda", "I.A: o que muda"),
        ("Empresas de IA, como a Anthropic.", "Empresas de I.A, como a Anthropic."),
        ("As IAs aprendem rápido", "As I.As aprendem rápido"),
        ("O PC está com a CPU a 90%", "O P.C está com a C.P.U a 90%"),
        ("Pendrive USB conectado", "Pendrive U.S.B conectado"),
        ("A API respondeu", "A A.P.I respondeu"),
        ("(IA)", "(I.A)"),
        ("IA MUDA O MERCADO", "I.A MUDA O MERCADO"),
    ],
)
def test_siglas_viram_fala(texto, esperado):
    assert pronuncia.para_fala(texto) == esperado


@pytest.mark.parametrize(
    "texto",
    [
        "Ele ia ao mercado todo dia.",
        "Ia chover, mas abriu o sol.",
        "Vamos pela via expressa.",
        "A Ásia e a Itália",
        "O OpenAI lançou um modelo",
        "Média do dia: IAB2 e PCR",  # sigla colada a outra palavra/dígito não muda
        "Ele estava lá, ia e voltava.",
        "Já está escrito I.A aqui",
    ],
)
def test_palavras_normais_ficam_iguais(texto):
    assert pronuncia.para_fala(texto) == texto


def test_texto_vazio():
    assert pronuncia.para_fala("") == ""


def test_tabela_facil_de_ampliar(monkeypatch):
    tabela = dict(pronuncia.SIGLAS, XYZ="X.Y.Z")
    monkeypatch.setattr(pronuncia, "SIGLAS", tabela)
    monkeypatch.setattr(pronuncia, "_PADRAO", pronuncia._compilar(tabela))
    assert pronuncia.para_fala("o XYZ e a IA") == "o X.Y.Z e a I.A"


def test_limpeza_da_voz_aplica_a_pronuncia():
    # tudo que vira voz (PC, briefing pré-gerado, celular) passa por _clean_for_speech
    assert tts._clean_for_speech("**Novos modelos de IA**... hoje") == "Novos modelos de I.A, hoje"


def test_briefing_mostra_ia_e_fala_i_a(monkeypatch):
    """O texto do passo do briefing vai para a tela intacto; só a voz recebe 'I.A'."""
    import asyncio

    from core import briefing_flow, runtime, session, speech

    monkeypatch.setattr(session, "turn_id", 0)  # V9.6.3: outro teste pode ter interrompido uma fala antes
    enviados: list[dict] = []
    falados: list[str] = []

    async def fake_broadcast(msg):
        enviados.append(msg)

    async def fake_speak(text, **_kw):
        falados.append(tts._clean_for_speech(text))
        return True

    monkeypatch.setattr(runtime.manager, "broadcast", fake_broadcast)
    monkeypatch.setattr(speech, "speak", fake_speak)
    monkeypatch.setattr(briefing_flow.prefs, "is_silent_mode", lambda: False)
    monkeypatch.setattr(briefing_flow.tts_module, "prefetch", lambda *a, **k: 0)

    class _Musica:
        async def wait_pause(self):
            return None

        async def wait_ready(self, say=None):
            return None

        async def finish(self, canceled):
            return None

    data = {
        "mode": "news",
        "title": "Notícias",
        "tabs": [],
        "greeting": "",
        "opening_speech": "",
        "opening": "Notícias",
        "opening_sub": "",
        "segments": [{"tab": "news", "progress": 1, "card": {"type": "news"},
                      "speech": "Novos modelos de IA chegam ao mercado."}],
        "readiness": None,
        "closing": "",
        "speech": "Novos modelos de IA chegam ao mercado.",
    }
    asyncio.run(briefing_flow.run_sequence("notícias", 0, data, 10, music=_Musica()))
    passo = next(m for m in enviados if m.get("type") == "briefing_step")
    assert passo["text"] == "Novos modelos de IA chegam ao mercado."
    assert falados == ["Novos modelos de I.A chegam ao mercado."]
