"""V9.6.3: treinador de inglês de 2 minutos — desafio, correção única, revisão espaçada, horário e "hoje não"."""
import asyncio
import json
from datetime import date, datetime, timedelta

import pytest

from core import confirm, runtime, session, speech
from core.skills import registry, router
from modules import atencao, ingles, tts, voice_groq
from services import llm_orchestrator as llm
from skills import treinador_ingles as ti

pytestmark = pytest.mark.usefixtures("real_skills")


@pytest.fixture(autouse=True)
def mundo(monkeypatch):
    e = {"tela": [], "voz": [], "ia": [], "resposta": "{}", "hoje": date(2026, 12, 22)}

    async def mostra(ev):
        e["tela"].append(ev)

    async def fala(texto, *a, **k):
        e["voz"].append(texto)
        return True

    def ia(prompt, **k):
        e["ia"].append(prompt)
        if e["resposta"] is None:
            raise RuntimeError("fora do ar")
        return e["resposta"]

    monkeypatch.setattr(runtime.manager, "broadcast", mostra)
    monkeypatch.setattr(speech, "say_quietly", fala)
    monkeypatch.setattr(llm, "ask_text", ia)
    monkeypatch.setattr(ingles, "_hoje", lambda: e["hoje"])
    monkeypatch.setattr(tts, "_frases_ingles", type(tts._frases_ingles)(maxlen=12))  # noqa: SLF001
    session.pending_action = None
    return e


def diz(frase):
    r = asyncio.run(router.try_fast_path(frase))
    assert r is not None, frase
    return r


def skill_de(frase):
    a = registry.match(router._norm(frase), frase)  # noqa: SLF001
    return a[0].name if a else None


def desafia(monkeypatch, k="run_out", n=0):
    monkeypatch.setattr(ingles, "escolher", lambda d: (k, n))
    return diz("desafio de inglês")


# ------------------------------------------------------------------ frases
@pytest.mark.parametrize("frase, nome", [
    ("desafio de inglês", "ingles_desafio"), ("quero treinar meu inglês", "ingles_desafio"),
    ("como falo isso em inglês: estou sem bateria", "ingles_como_falo"), ("como se diz guarda-chuva em inglês?", "ingles_como_falo"),
    ("hoje não quero inglês", "ingles_hoje_nao"), ("desafio de inglês todo dia às 19h", "ingles_horario"),
    ("desafio de inglês às 7 e meia", "ingles_horario"), ("para de oferecer o desafio de inglês", "ingles_horario"),
    ("como está meu inglês?", "ingles_progresso")])
def test_frases(frase, nome):
    assert skill_de(frase) == nome


@pytest.mark.parametrize("frase", ["hoje não", "I ran out of ammo", "traduz o que eu copiei", "como está o tempo", "notícias em inglês", "I goed to the store"])
def test_fora_do_desafio_nada_e_corrigido(frase):
    assert not (skill_de(frase) or "").startswith("ingles_")


# ------------------------------------------------------------------ desafio e correção
def test_acerto_nao_gasta_ia_e_encerra(monkeypatch, mundo):
    assert desafia(monkeypatch).speech == "Como se diz em inglês: Fiquei sem munição."
    assert mundo["tela"][-1]["type"] == "ingles" and mundo["tela"][-1]["aberto"]
    r = diz("i ran out of ammo")
    assert r.speech == "Certo, senhor." and not mundo["ia"]
    assert ingles.aberto() is None and mundo["tela"][-1]["aberto"] is False  # o microfone volta ao português


@pytest.mark.parametrize("dito", ["I’m out of ammo!", "I am out of ammo", "im out of ammo"])
def test_jeitos_de_escrever(monkeypatch, mundo, dito):
    desafia(monkeypatch)
    mundo["resposta"] = '{"certo": true}'
    assert diz(dito).speech == "Certo, senhor."


def test_corrige_um_ponto_so(monkeypatch, mundo):
    desafia(monkeypatch)
    mundo["resposta"] = json.dumps({"certo": False, "exemplo": "I ran out of ammo",
                                    "ponto": "1. O passado de run é ran; falta o artigo. Além disso, a pronúncia.\n2. Outro erro"})
    r = diz("I runned out of the ammo")
    assert r.speech == "Quase, senhor. O passado de run é ran. Fica assim: I ran out of ammo."
    assert "artigo" not in str(r.cards) and "Outro erro" not in str(r.cards)


def test_ia_fora_do_ar_mostra_o_jeito_e_nao_conta_como_erro(monkeypatch, mundo):
    desafia(monkeypatch)
    mundo["resposta"] = None
    r = diz("I have no more ammo")
    assert "Não consegui conferir" in r.speech and "I ran out of ammo." in r.speech
    assert ingles.ler()["itens"]["run_out"]["acertos"] == 0


def test_pedido_normal_no_meio_do_desafio(monkeypatch):
    desafia(monkeypatch)
    for frase in ("que horas são", "abre o bloco de notas", "coloca um timer de 5 minutos", "toca uma música"):
        assert skill_de(frase) != "ingles_a_resposta", frase
    assert ingles.aberto()


def test_desafio_expira_sem_cobranca(monkeypatch):
    desafia(monkeypatch)
    ingles._aberto["ate"] = 0  # noqa: SLF001
    assert skill_de("I ran out of ammo") is None and not ingles.ler()["itens"]


# ------------------------------------------------------------------ revisão espaçada
def test_errou_volta_disfarcada_e_acertos_aposentam(mundo):
    ingles.registrar("run_out", 0, False)
    assert ingles.escolher(ingles.ler())[0] != "run_out"  # não volta no mesmo dia
    mundo["hoje"] += timedelta(days=2)
    k, n = ingles.escolher(ingles.ler())
    assert k == "run_out" and ingles.FRASES[k][1][n][0] == "Fiquei sem poções."
    for espera in (5, 14):
        i = ingles.registrar(k, n, True)
        assert i["volta"] == (mundo["hoje"] + timedelta(days=espera)).isoformat()
        mundo["hoje"] += timedelta(days=espera)
        k, n = ingles.escolher(ingles.ler())
        assert k == "run_out"
    assert ingles.registrar(k, n, True)["aposentada"]
    for _ in range(60):  # dois meses: a aposentada não volta enquanto há outras
        mundo["hoje"] += timedelta(days=1)
        assert ingles.escolher(ingles.ler())[0] != "run_out"


def test_terceiro_acerto_avisa_que_aposentou(monkeypatch):
    ingles.registrar("run_out", 0, True)
    ingles.registrar("run_out", 1, True)
    desafia(monkeypatch)
    assert "dominada" in diz("I ran out of ammo").speech
    assert diz("como está meu inglês?").speech == "1 frase praticada, senhor; 1 já está dominada."


def test_banco_tem_sempre_duas_frases_e_todas_certas():
    for k, (_, frases) in ingles.FRASES.items():
        assert len(frases) >= 2 and len({p for p, _ in frases}) == len(frases), k
        for _, aceitas in frases:
            assert all(ingles.certa(a.lower() + "!", aceitas) for a in aceitas)


# ------------------------------------------------------------------ como falo isso
def test_como_falo_guarda_a_frase(mundo):
    mundo["resposta"] = '{"en": "My battery died", "outra_pt": "Meu celular morreu.", "outra_en": "My phone died"}'
    r = diz("como falo isso em inglês: fiquei sem bateria")
    assert r.speech == "My battery died." and "fiquei sem bateria" in mundo["ia"][0]
    k, n = ingles.escolher(ingles.ler())
    assert k == "minha_my_battery_died" and n == 0  # as que o senhor perguntou vêm primeiro
    diz("como falo isso em inglês: fiquei sem bateria")
    assert len(ingles.ler()["minhas"]) == 1


def test_frase_pessoal_nao_e_guardada_nem_senha_enviada(mundo, monkeypatch):
    from modules import perfil_vivo

    mundo["resposta"] = '{"en": "I have diabetes"}'
    monkeypatch.setattr(perfil_vivo, "is_sensitive", lambda t: "diabetes" in t)
    assert diz("como falo em inglês: tenho diabetes").ok and not ingles.ler()["minhas"]
    antes = len(mundo["ia"])
    assert not diz("como falo em inglês: minha senha é 4821").ok and len(mundo["ia"]) == antes


# ------------------------------------------------------------------ sugestão, contexto e "hoje não"
AS_19 = datetime(2026, 12, 22, 19, 5)


def rodada(quando=AS_19):
    async def roda():
        await ti.rodada(quando)
        for _ in range(5):
            await asyncio.sleep(0)

    asyncio.run(roda())


def test_sem_horario_nao_oferece(mundo):
    rodada()
    assert not mundo["voz"]


@pytest.mark.parametrize("ctx", ["foco", "estudio", "partida", "jogo", "silencio", "fora", "noite"])
def test_nao_oferece_ocupado(monkeypatch, mundo, ctx):
    ingles.definir_horario("19:00")
    monkeypatch.setattr(atencao, "contexto", lambda: ctx)
    rodada()
    assert not mundo["voz"] and not mundo["tela"] and not confirm.pending()
    monkeypatch.setattr(atencao, "contexto", lambda: "livre")
    rodada(AS_19 + timedelta(hours=1))
    assert len(mundo["voz"]) == 1  # ficou livre dentro do horário


def test_hoje_nao_vale_o_dia_todo(monkeypatch, mundo):
    monkeypatch.setattr(atencao, "contexto", lambda: "livre")
    diz("desafio de inglês todo dia às 19h")
    rodada(AS_19 - timedelta(minutes=10))
    assert not mundo["voz"]
    rodada()
    assert "hoje não" in mundo["voz"][0] and confirm.pending()
    assert "não toco mais no assunto" in asyncio.run(confirm.answer("hoje nao"))
    for minutos in range(0, 240, 20):
        rodada(AS_19 + timedelta(minutes=minutos))
    assert len(mundo["voz"]) == 1
    mundo["hoje"] += timedelta(days=1)
    monkeypatch.setattr(atencao, "REPETIDO_S", 0)  # o relógio de verdade não andou um dia
    monkeypatch.setattr(atencao, "limite_falado_s", lambda: 0)
    rodada(AS_19 + timedelta(days=1))
    assert len(mundo["voz"]) == 2


def test_quem_ja_fez_nao_e_chamado(monkeypatch, mundo):
    ingles.definir_horario("19:00")
    monkeypatch.setattr(atencao, "contexto", lambda: "livre")
    desafia(monkeypatch)
    rodada()
    assert not mundo["voz"]


def test_hoje_nao_no_meio_do_desafio(monkeypatch):
    desafia(monkeypatch)
    assert "Sem problema" in diz("hoje não").speech and ingles.aberto() is None


def test_desligar():
    diz("desafio de inglês às 7 e meia")
    assert ingles.ler()["horario"] == "07:30"
    diz("desliga o desafio de inglês")
    assert ingles.ler()["horario"] == ""


# ------------------------------------------------------------------ voz e microfone
def test_so_a_frase_em_ingles_muda_de_voz():
    f = ti._ingles_na_voz("I ran out of ammo")  # noqa: SLF001
    partes = tts._split_chunks(tts._clean_for_speech(f"Quase, senhor. Fica assim: {f}"))  # noqa: SLF001
    assert partes == ["Quase, senhor. Fica assim:", "I ran out of ammo."]
    assert tts.voz_do_texto(partes[1])[0] == tts.VOZ_INGLES and tts.voz_do_texto(partes[0]) == tts.voice_params()


def test_transcricao_em_ingles_so_na_resposta(monkeypatch):
    pedidos = []

    class Falso:
        def __init__(self):
            self.audio = self.transcriptions = self

        def create(self, **k):
            pedidos.append(k["language"])
            return type("R", (), {"text": "ok"})()

    monkeypatch.setattr(voice_groq, "available", lambda: True)
    for idioma in ("en", "pt"):
        voice_groq.transcribe(b"x" * 2000, client_factory=Falso, idioma=idioma)
    assert pedidos == ["en", "pt"]
