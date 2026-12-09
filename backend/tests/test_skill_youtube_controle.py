"""V9.6.2: controlar o vídeo do YouTube pela voz — frases, o caminho pelo navegador do JARVIS (CDP), os atalhos na
janela do YouTube (com o foco devolvido) e as teclas de mídia quando não há janela."""
import asyncio
from types import SimpleNamespace

import pytest

from core.skills import registry
from modules.quick_replies import _norm
from skills import youtube_controle as yc


def run(coro):
    return asyncio.run(coro)


def match(phrase):
    hit = registry.match(_norm(phrase), phrase)
    return (hit[0].name, hit[1]) if hit else (None, None)


@pytest.mark.parametrize("phrase,args", [
    ("pausa o vídeo", {"acao": "pausar"}),
    ("Jarvis, continua o vídeo", {"acao": "continuar"}),
    ("pula 30 segundos", {"acao": "avancar", "segundos": 30}),
    ("volta 10 segundos", {"acao": "voltar", "segundos": 10}),
    ("adianta 2 minutos", {"acao": "avancar", "segundos": 120}),
    ("próximo vídeo", {"acao": "proximo"}),
    ("vídeo anterior", {"acao": "anterior"}),
    ("tela cheia", {"acao": "tela_cheia"}),
    ("sai da tela cheia", {"acao": "sair_tela_cheia"}),
    ("velocidade 1.5", {"acao": "velocidade", "velocidade": 1.5}),
    ("velocidade normal", {"acao": "velocidade", "velocidade": 1.0}),
    ("mais rápido o vídeo", {"acao": "mais_rapido"}),
    ("tira o som do vídeo", {"acao": "mudo"}),
    ("liga a legenda", {"acao": "legenda"}),
])
def test_frases(real_skills, phrase, args):
    assert match(phrase) == ("controlar_video", args)


@pytest.mark.parametrize("phrase", ["pausa a música", "pula 10 segundos na música", "próxima música", "para",
                                    "adiciona 5 minutos no timer", "volta pra central", "toca Coldplay Yellow no YouTube",
                                    "pausa o timer", "velocidade 3"])
def test_frases_de_outros(real_skills, phrase):
    assert match(phrase)[0] != "controlar_video"


class FakeDesktop:
    def __init__(self, windows, fg=1, focus_ok=True):
        self._w, self.fg, self.focus_ok = windows, fg, focus_ok
        self.pressed, self.focused = [], []
        self.u = SimpleNamespace(keybd_event=self._key, ShowWindow=lambda h, c: None)

    def _key(self, code, _s, flags, _e):
        if flags == 0:
            self.pressed.append(code)

    def windows(self):
        return self._w

    def foreground(self):
        return self.fg

    def focus_checked(self, hwnd):
        self.focused.append(hwnd)
        if self.focus_ok:
            self.fg = hwnd
        return self.focus_ok

    def focus(self, hwnd):
        self.focused.append(hwnd)
        self.fg = hwnd


YT = SimpleNamespace(hwnd=7, title="Coldplay - Yellow - YouTube - Google Chrome", minimized=False)
CODE = SimpleNamespace(hwnd=1, title="main.py - Visual Studio Code", minimized=False)


@pytest.fixture
def no_cdp(monkeypatch):
    monkeypatch.setattr(yc, "_cdp_tab", lambda: None)


def _use(monkeypatch, desk):
    import skills.workspace as ws

    monkeypatch.setattr(ws, "get_desktop", lambda: desk)
    monkeypatch.setattr(yc.time, "sleep", lambda s: None)


def test_atalhos_e_foco_devolvido(real_skills, monkeypatch, no_cdp):
    desk = FakeDesktop([CODE, YT])
    _use(monkeypatch, desk)
    res = yc.controlar_video(None, "avancar", 30)
    assert res.ok and res.speech == "Adiantei 30 segundos, senhor." and res.data["via"] == "teclas"
    assert desk.pressed == [ord("L")] * 3 and desk.focused == [7, 1]  # foi ao YouTube e voltou para o VS Code
    desk.pressed.clear()
    desk.focused.clear()
    assert yc.controlar_video(None, "tela_cheia").speech == "Tela cheia, senhor."
    assert desk.pressed == [ord("F")] and desk.focused == [7]  # tela cheia fica na frente
    desk.pressed.clear()
    yc.controlar_video(None, "velocidade", velocidade=1.5)
    assert desk.pressed.count(yc.VK_COMMA) == 8 and desk.pressed.count(yc.VK_PERIOD) == 5  # 0,25 -> 1,5


def test_janela_que_nao_vem_para_frente(real_skills, monkeypatch, no_cdp):
    _use(monkeypatch, FakeDesktop([CODE, YT], focus_ok=False))
    res = yc.controlar_video(None, "voltar", 10)
    assert not res.ok and "Clique nele uma vez" in res.speech


def test_sem_janela_usa_tecla_de_midia(real_skills, monkeypatch, no_cdp):
    desk = FakeDesktop([CODE])
    _use(monkeypatch, desk)
    res = yc.controlar_video(None, "pausar")
    assert res.ok and res.data["via"] == "midia" and desk.pressed == [0xB3]
    res = yc.controlar_video(None, "tela_cheia")
    assert not res.ok and res.speech == "Não achei um vídeo do YouTube aberto no PC, senhor."


def test_navegador_do_jarvis_sem_tirar_o_foco(real_skills, monkeypatch):
    from skills.navegador import cdp

    sent = []
    monkeypatch.setattr(yc, "_cdp_tab", lambda: {"url": "https://www.youtube.com/watch?v=x"})
    monkeypatch.setattr(cdp, "evaluate", lambda tab, js, timeout=5: sent.append(js) or "ok")
    desk = FakeDesktop([CODE, YT])
    _use(monkeypatch, desk)
    res = yc.controlar_video(None, "pausar")
    assert res.ok and res.data["via"] == "jarvis" and "v.pause()" in sent[0] and not desk.pressed
    monkeypatch.setattr(cdp, "evaluate", lambda tab, js, timeout=5: "1.25")
    assert yc.controlar_video(None, "mais_rapido").speech == "Velocidade 1,25 vezes, senhor."
    assert yc.controlar_video(None, "velocidade", velocidade=2.0).speech == "Velocidade 2 vezes, senhor."


def test_erro_e_honesto(real_skills, monkeypatch):
    def boom():
        raise OSError("porta fechada")

    monkeypatch.setattr(yc, "_cdp_tab", boom)
    res = yc.controlar_video(None, "pausar")
    assert not res.ok and "Não consegui mexer no vídeo" in res.speech and "porta" not in res.speech


def test_pelo_caminho_rapido(real_skills, monkeypatch, no_cdp):
    from core.skills import router

    desk = FakeDesktop([CODE, YT])
    _use(monkeypatch, desk)
    res = run(router.try_fast_path("pausa o vídeo"))
    assert res.ok and res.speech == "Vídeo pausado, senhor." and desk.pressed == [ord("K")]


def test_comandos_md():
    from pathlib import Path

    doc = (Path(__file__).resolve().parents[2] / "docs" / "COMANDOS.md").read_text(encoding="utf-8")
    assert "pausa o vídeo" in doc.lower() and "pula 30 segundos" in doc.lower()
