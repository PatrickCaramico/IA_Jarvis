# V9.6.8: o iniciador do Minecraft contava como jogo e segurava os cartões do briefing na segunda tela.
import asyncio

import psutil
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
    ("java.exe", r"C:\Program Files (x86)\Minecraft Launcher\runtime\jre-legacy\windows-x64\jre-legacy\bin\java.exe"),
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


@pytest.mark.parametrize("exe,caminho", [
    ("javaw.exe", r"C:\Users\x\projetos-minecraft\editor\bin\javaw.exe"),
    ("javaw.exe", r"C:\Users\x\minecraft\ferramentas\jre\bin\javaw.exe"),
    ("javaw.exe", r"C:\Users\x\AppData\Roaming\.minecraft\mods\javaw.exe"),
    ("outro.exe", r"C:\Users\x\AppData\Roaming\.minecraft\runtime\java-runtime-gamma\bin\outro.exe"),
    ("notjavaw.exe", r"C:\Users\x\AppData\Roaming\.minecraft\runtime\java-runtime-gamma\bin\notjavaw.exe"),
])
def test_minecraft_no_nome_de_uma_pasta_qualquer_nao_basta(exe, caminho):
    assert not partida.e_jogo(exe, caminho, "Editor de mapas")


@pytest.mark.parametrize("titulo", ["Minecraft 1.21.4", "Minecraft* 1.20.1 - Multijogador (servidor)", "Minecraft 24w14a", "Minecraft 26.1"])
@pytest.mark.parametrize("caminho", [r"C:\Program Files\Java\jdk-21\bin\javaw.exe", r"C:\Users\x\AppData\Roaming\PrismLauncher\java\bin\javaw.exe", ""])
def test_iniciador_de_terceiros_java_proprio_ou_caminho_escondido_vale_o_titulo(titulo, caminho):
    assert partida.e_jogo("javaw.exe", caminho, titulo)


@pytest.mark.parametrize("exe,titulo", [("firefox.exe", "Minecraft 1.21 - Wiki"), ("javaw.exe", "Minecraft Launcher"), ("java.exe", "Minecraft server"),
                                        ("javaw.exe", "PrismLauncher"), ("javaw.exe", "")])
def test_titulo_so_vale_num_java_e_com_a_versao(exe, titulo):
    assert not partida.e_jogo(exe, r"C:\Programas\x\bin" + "\\" + exe, titulo)


@pytest.mark.parametrize("exe,titulo,distrai", [
    ("minecraft.exe", "Minecraft Launcher", True), ("minecraftlauncher.exe", "Minecraft Launcher", True), ("minecraft.windows.exe", "Minecraft", True),
    ("javaw.exe", "Minecraft 1.21.4", True), ("javaw.exe", "Editor de mapas", False), ("firefox.exe", "Minecraft 1.21 - Wiki", False)])
def test_no_foco_o_minecraft_e_o_iniciador_distraem(exe, titulo, distrai):
    assert (foco.distracao(exe, titulo, "relatório", []) == "jogos") is distrai
    assert foco.distracao(exe, titulo, "relatório", ["jogos"]) is None


def test_iniciador_na_frente_nao_encerra_a_partida(monkeypatch):
    """Voltou ao iniciador no meio do jogo: a sessão é a mesma, e o tempo nele não soma."""
    agora, frente = [1_800_000_000.0], [RODANDO[1] + ("Minecraft 1.21",)]
    monkeypatch.setattr(partida, "jogo_da_frente", OLHAR_DE_VERDADE)
    monkeypatch.setattr(partida.time, "time", lambda: agora[0])
    monkeypatch.setattr(foco, "janela_frente", lambda: (frente[0][0].lower(), frente[0][2]))
    monkeypatch.setattr(partida, "_caminho_frente", lambda: frente[0][1])

    def passa(segundos):
        for _ in range(0, segundos, 10):
            agora[0] += 10
            assert partida.olhar() is None

    partida.esquecer()
    passa(610)
    jogado = partida.atual()["segundos"]
    frente[0] = INICIADORES[0] + ("Minecraft Launcher",)
    passa(120)
    assert partida.atual()["jogo"] == "Minecraft 1.21" and partida.atual()["segundos"] == jogado
    frente[0] = RODANDO[1] + ("Minecraft 1.21",)
    passa(60)
    assert partida.atual()["inicio"] == 1_800_000_010.0 and partida.sessoes() == []
    partida.esquecer()


class _Processo:
    def __init__(self, linha, nome="javaw.exe"):
        self.linha, self.nome = linha, nome

    def name(self):
        return self.nome

    def cmdline(self):
        if self.linha is None:
            raise psutil.AccessDenied(1)
        return self.linha


JOGO = ["javaw.exe", "-Xmx2G", "net.minecraft.client.main.Main", "--gameDir", r"C:\x\.minecraft", "--accessToken", "segredo-da-conta"]
SERVIDOR = ["java.exe", "-Xmx2G", "-jar", "server.jar", "nogui"]


@pytest.mark.parametrize("linha,titulo,jogo", [
    (JOGO, "All the Mods 9", True), (JOGO, "", True),
    (SERVIDOR, "C:\\servidor", False), (["javaw.exe", "-jar", "editor.jar"], "Editor de mapas", False),
    (None, "All the Mods 9", True),  # o Windows não deixou ver: vale a pasta
    (None, "Minecraft server", False), (SERVIDOR, "Minecraft 1.21.4", True)])
def test_java_do_minecraft_rodando_outra_coisa_nao_e_jogo(linha, titulo, jogo, monkeypatch, caplog):
    monkeypatch.setattr(psutil, "Process", lambda _pid: _Processo(linha))
    exe, caminho = RODANDO[1]
    assert partida.e_jogo(exe, caminho, titulo, 77) is jogo
    assert "segredo-da-conta" not in caplog.text


def test_numero_que_ja_e_de_outro_programa_nao_decide(monkeypatch):
    monkeypatch.setattr(psutil, "Process", lambda _pid: _Processo(["chrome.exe"], "chrome.exe"))
    assert partida.e_jogo(*RODANDO[1], "Pacote de mods", 77)


def test_no_foco_o_java_e_reconhecido_pela_pasta(monkeypatch):
    monkeypatch.setattr(psutil, "Process", lambda _pid: _Processo(JOGO))
    monkeypatch.setattr(partida, "_caminho_frente", lambda: RODANDO[0][1])
    monkeypatch.setattr(partida, "_pid_frente", lambda: 77)
    assert foco.distracao("javaw.exe", "All the Mods 9", "relatório", []) is None  # só o título não bastava
    assert foco.distracao("javaw.exe", "All the Mods 9", "relatório", [], **partida.java_da_frente("javaw.exe")) == "jogos"
    assert partida.java_da_frente("chrome.exe") == {}


def test_o_guardiao_do_foco_passa_a_pasta(monkeypatch):
    from modules import focus

    vistos = []
    monkeypatch.setattr(focus, "holding", lambda: True)
    monkeypatch.setattr(foco, "janela_frente", lambda: ("javaw.exe", "All the Mods 9"))
    monkeypatch.setattr(partida, "java_da_frente", lambda exe: {"caminho": RODANDO[0][1], "pid": 77})
    monkeypatch.setattr(partida, "_abriu_o_jogo", lambda pid: pid == 77)
    monkeypatch.setattr(foco._guarda, "passo", lambda _agora, nome: vistos.append(nome))

    async def sleep(_s):
        raise asyncio.CancelledError

    monkeypatch.setattr(foco.asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(foco.guardiao_foco())
    assert vistos == ["jogos"]
