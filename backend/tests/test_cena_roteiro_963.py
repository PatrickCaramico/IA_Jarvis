"""V9.6.3: pós-sessão do Modo Fã — cena favorita e roteiro sem spoiler para o canal."""
import asyncio
from datetime import datetime, timedelta

import pytest

from core import runtime
from core.skills import router
from modules import memory_index
from modules import modo_fa as fa
from modules import prefs


def say(phrase):
    return asyncio.run(router.try_fast_path(phrase))


@pytest.fixture
def quiet(monkeypatch):
    async def broadcast(event):
        return None

    got = []
    monkeypatch.setattr(runtime.manager, "broadcast", broadcast)
    monkeypatch.setattr(memory_index, "add", lambda kind, body, title="", at=None: got.append((kind, body, title)))
    return got


def _assistido(**extra):
    prefs.update(modo_fa={"ativo": False, "assistido": True, "titulo": "Vingadores: Doomsday",
                          "assistido_em": datetime.now().strftime("%Y-%m-%dT%H:%M"), **extra})


def test_cena_favorita_guardada_e_na_memoria(real_skills, quiet):
    _assistido()
    r = say("Minha cena favorita foi quando o vilão aparece no trono")
    assert r.speech.startswith("Cena favorita guardada, senhor.")
    assert fa.get()["cena"] == "quando o vilão aparece no trono"
    assert "Cena favorita: quando o vilão aparece no trono" in quiet[-1][1]
    assert any(row["label"] == "Cena favorita" for row in r.cards[0]["data"]["rows"])


def test_cena_so_depois_de_assistir(real_skills, quiet):
    prefs.update(modo_fa={"ativo": True, "titulo": "Vingadores: Doomsday"})
    r = say("minha cena favorita foi o final")
    assert r is None or r.skill != "modo_fa_cena"
    assert fa.get()["cena"] == ""


def test_prompt_do_roteiro_nao_leva_a_cena_e_pede_sem_spoiler():
    st = fa.normalize({"assistido": True, "titulo": "Vingadores: Doomsday", "nota": 9,
                       "impressao": "achei incrível", "cena": "SEGREDO DA CENA"})
    p = fa.roteiro_prompt(st)
    assert "SEGREDO DA CENA" not in p
    assert "NENHUM spoiler" in p and "9 de 10" in p and "achei incrível" in p and "gameplays" in p
    assert "expectativa" in fa.roteiro_prompt(fa.normalize({"ativo": True}))


def test_partes_do_roteiro():
    texto = "**TÍTULO:** Saí do cinema tremendo\nGANCHO: Eu não estava pronto.\nMEIO: Foi muito.\nFECHAMENTO: Comenta aí."
    assert fa.roteiro_partes(texto) == [("TÍTULO", "Saí do cinema tremendo"), ("GANCHO", "Eu não estava pronto."),
                                        ("MEIO", "Foi muito."), ("FECHAMENTO", "Comenta aí.")]
    assert fa.roteiro_partes("um texto solto") == [("ROTEIRO", "um texto solto")]
    assert fa.roteiro_partes("") == []


@pytest.mark.parametrize("frase", ["gera o roteiro do filme pro canal", "roteiro sem spoiler para o canal",
                                   "faz um roteiro sobre o filme para o meu canal"])
def test_roteiro_pela_voz(real_skills, quiet, monkeypatch, frase):
    from services import llm_orchestrator
    from skills import clipboard_ai

    _assistido(nota=9, cena="SEGREDO")
    pedidos, copiado = [], []
    monkeypatch.setattr(llm_orchestrator, "ask_text", lambda prompt, **kw: pedidos.append(prompt) or
                        "TÍTULO: Sobrevivi\nGANCHO: Eu vi.\nMEIO: Sem spoiler.\nFECHAMENTO: Comenta.")
    monkeypatch.setattr(clipboard_ai, "write_clipboard", lambda t: copiado.append(t) or True)
    r = say(frase)
    assert r.speech == "Roteiro pronto, senhor, sem spoilers. Já está na área de transferência."
    assert "SEGREDO" not in pedidos[0]
    assert copiado[0].startswith("TÍTULO: Sobrevivi")
    assert [row["label"] for row in r.cards[0]["data"]["rows"]] == ["TÍTULO", "GANCHO", "MEIO", "FECHAMENTO"]
    assert quiet[-1][0] == "roteiro"


def test_roteiro_com_a_ia_fora(real_skills, quiet, monkeypatch):
    from services import llm_orchestrator

    _assistido()

    def boom(prompt, **kw):
        raise RuntimeError("sem chave")

    monkeypatch.setattr(llm_orchestrator, "ask_text", boom)
    r = say("gera o roteiro do filme pro canal")
    assert r.ok is False and r.speech


def test_cena_vencida_nao_vale():
    st = fa.normalize({"assistido": True, "assistido_em": (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M")})
    assert fa.parse_cena("minha cena favorita foi o final", "minha cena favorita foi o final", st) is None
