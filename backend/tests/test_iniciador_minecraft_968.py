# V9.6.8: o iniciador do Minecraft contava como jogo e segurava os cartões do briefing na segunda tela.
import pytest

from modules import partida
from skills import foco

OLHAR_DE_VERDADE = partida.jogo_da_frente  # o conftest troca por um falso em cada teste
LOJA = r"C:\Program Files\WindowsApps\Microsoft.4297127D64EC6_2.6.2.0_x64__8wekyb3d8bbwe\Minecraft.exe"
INICIADORES = [("Minecraft.exe", LOJA), ("MinecraftLauncher.exe", r"C:\Program Files (x86)\Minecraft Launcher\MinecraftLauncher.exe"),
               ("Minecraft.exe", r"C:\XboxGames\Minecraft Launcher\Content\Minecraft.exe")]
RODANDO = [
    ("javaw.exe", r"C:\Users\x\AppData\Local\Packages\Microsoft.4297127D64EC6_8wekyb3d8bbwe\LocalCache\Local\runtime\java-runtime-delta\windows-x64\java-runtime-delta\bin\javaw.exe"),
    ("javaw.exe", r"C:\Users\x\AppData\Roaming\.minecraft\runtime\java-runtime-gamma\bin\javaw.exe"),
    ("javaw.exe", r"C:\Users\x\curseforge\minecraft\Install\runtime\java-runtime-gamma\bin\javaw.exe"),
    ("Minecraft.Windows.exe", r"C:\Program Files\WindowsApps\Microsoft.MinecraftUWP_1.21_x64__8wekyb3d8bbwe\Minecraft.Windows.exe"),
]


@pytest.mark.parametrize("exe,caminho", INICIADORES)
def test_iniciador_nao_e_jogo(exe, caminho, monkeypatch):
    assert not partida.e_jogo(exe, caminho)
    monkeypatch.setattr(foco, "janela_frente", lambda: (exe.lower(), "Minecraft Launcher"))
    monkeypatch.setattr(partida, "_caminho_frente", lambda: caminho)
    assert OLHAR_DE_VERDADE() == ""  # nem começa uma partida


@pytest.mark.parametrize("exe,caminho", RODANDO)
def test_o_jogo_de_verdade_continua_contando_ate_em_janela(exe, caminho, monkeypatch):
    assert partida.e_jogo(exe, caminho)
    monkeypatch.setattr(foco, "janela_frente", lambda: (exe.lower(), "Minecraft 1.21"))
    monkeypatch.setattr(partida, "_caminho_frente", lambda: caminho)
    assert OLHAR_DE_VERDADE() == "Minecraft 1.21"


def test_outro_programa_em_java_nao_vira_jogo():
    assert not partida.e_jogo("javaw.exe", r"C:\Program Files\Java\jre-21\bin\javaw.exe")
    assert not partida.e_jogo("javaw.exe", "")


def test_no_foco_o_iniciador_continua_sendo_distracao():
    assert "minecraft.exe" in foco.JOGOS_EXE
