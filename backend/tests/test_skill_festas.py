"""V9.6.4: "desliga o tema de Natal"."""
import asyncio
from datetime import date

import pytest

from core.skills import executor, registry
from modules import festas
from skills import festas as skill_festas


@pytest.mark.parametrize("frase,ligar", [
    ("desliga o tema de natal", False), ("tira a neve", False), ("jarvis desativa o modo festas", False), ("tira a decoracao de natal", False),
    ("liga o tema de festas", True), ("ativa o tema de ano novo", True), ("volta com a neve", True)])
def test_frases(real_skills, frase, ligar):
    assert skill_festas._parse(frase) == {"ligar": ligar}  # noqa: SLF001
    assert registry.match(frase, frase)[0].name == "tema_de_festas"


@pytest.mark.parametrize("frase", ["que dia cai o natal", "quanto falta para o natal", "liga a luz da sala", "toca musica de natal", "desliga o modo fa",
                                   "vai ter neve amanha", "conta quanto falta para o ano novo", "desliga o tema"])
def test_nao_captura(frase):
    assert skill_festas._parse(frase) is None  # noqa: SLF001


@pytest.mark.parametrize("dia,ligar,trecho", [
    (date(2026, 12, 25), False, "Tirei o tema de Natal"), (date(2026, 7, 1), False, "não aparece mais"),
    (date(2026, 12, 25), True, "sai sozinho no fim do dia 26/12"), (date(2026, 7, 1), True, "dia 24/12")])
def test_fala(real_skills, monkeypatch, dia, ligar, trecho):
    class Hoje(date):
        @classmethod
        def today(cls):
            return dia

    monkeypatch.setattr(festas, "date", Hoje)
    r = asyncio.run(executor.execute("tema_de_festas", {"ligar": ligar}))
    assert trecho in r.speech
