"""V9.6.2: WhatsApp que envia depois do "sim" (skills/mensagem_whatsapp.py). O Windows é trocado por falsos."""
import asyncio
from types import SimpleNamespace

import pytest

import skills.mensagem_whatsapp as wa
from core import confirm, session
from core.skills import SkillContext, executor, registry, router
from modules import whatsapp as contatos


def ask(phrase):
    return asyncio.run(router.try_fast_path(phrase))


@pytest.fixture
def ana(real_skills):
    contatos.save_contact("Ana", "11 99999-8888")
    contatos.save_contact("Mãe", "11 98888-7777")
    return real_skills


# ------------------------------------------------------------------ frases
@pytest.mark.parametrize("phrase,args", [
    ("manda mensagem pra Ana dizendo que eu chego às 8", {"para": "Ana", "texto": "eu chego às 8"}),
    ("Jarvis, manda uma mensagem no WhatsApp para a Ana dizendo que eu chego às 8.", {"para": "Ana", "texto": "eu chego às 8"}),
    ("manda um zap pro ana: Bom dia!", {"para": "Ana", "texto": "Bom dia"}),
    ("whatsapp para a Ana: já estou saindo", {"para": "Ana", "texto": "já estou saindo"}),
    ("fala pra Ana no whatsapp que o jogo começou", {"para": "Ana", "texto": "o jogo começou"}),
    ("envia mensagem pra minha mãe falando que já jantei", {"para": "Mãe", "texto": "já jantei"}),
    ("manda msg pra Ana que eu já chego", {"para": "Ana", "texto": "eu já chego"}),
])
def test_frases_de_envio(ana, phrase, args):
    sk, got = registry.match(phrase.lower(), phrase)
    assert sk.name == "enviar_whatsapp" and got == args


def test_sem_contato_explica_como_salvar(real_skills):
    sk, got = registry.match("manda mensagem pra joao dizendo oi", "manda mensagem pra João dizendo oi")
    assert sk.name == "whatsapp_sem_contato" and got == {"para": "João"}
    assert "salva o contato João" in ask("manda mensagem pra João dizendo oi").speech


@pytest.mark.parametrize("phrase", [
    "manda isso pro meu celular", "manda pro celular", "avisa todo mundo que o almoço está pronto",
    "manda uma mensagem", "abre o whatsapp", "marca dentista quinta às 15h", "manda mensagem pro celular dizendo oi",
])
def test_frases_de_outros_nao_sao_capturadas(ana, phrase):
    hit = registry.match(phrase.lower(), phrase)
    assert hit is None or hit[0].name not in {"enviar_whatsapp", "whatsapp_sem_contato"}


@pytest.mark.parametrize("phrase,args", [
    ("salva o contato Ana 11 99999-8888", {"nome": "Ana", "numero": "11999998888"}),
    ("Jarvis, salva o número da Mãe: (11) 98888-7777", {"nome": "Mãe", "numero": "11988887777"}),
    ("o número do João é 11 97777 6666", {"nome": "João", "numero": "11977776666"}),
])
def test_salvar_contato(real_skills, phrase, args):
    sk, got = registry.match(phrase.lower(), phrase)
    assert sk.name == "salvar_contato_whatsapp" and got == args
    r = ask(phrase)
    assert "salvo, senhor" in r.speech
    assert contatos.find_contact(args["nome"])[1] == "55" + args["numero"]


def test_listar_contatos(ana):
    r = ask("quais contatos você tem?")
    assert r.speech.startswith("Tenho 2 contatos, senhor:") and "Ana" in r.speech
    assert "9999" not in r.speech  # o número não é falado


# ------------------------------------------------------------------ o "sim"
def test_so_envia_depois_do_sim(ana, monkeypatch):
    sent = []
    monkeypatch.setattr(wa, "send_now", lambda phone, text: sent.append((phone, text)) or "enviado")
    r = ask("manda mensagem pra Ana dizendo que eu chego às 8")
    assert r.pending and r.speech == 'Mando para Ana: "eu chego às 8"? Diga sim para enviar.'
    assert sent == []  # nada sai antes do sim
    out = asyncio.run(confirm.answer("sim"))
    assert out == "Mensagem enviada para Ana, senhor."
    assert sent == [("5511999998888", "eu chego às 8")]


def test_nao_cancela(ana, monkeypatch):
    sent = []
    monkeypatch.setattr(wa, "send_now", lambda phone, text: sent.append(1) or "enviado")
    ask("manda mensagem pra Ana dizendo oi")
    asyncio.run(confirm.answer("nao"))
    assert sent == [] and session.pending_action is None


def test_pedido_de_outro_aparelho_e_recusado(ana, monkeypatch):
    sent = []
    monkeypatch.setattr(wa, "send_now", lambda phone, text: sent.append(1) or "enviado")
    res = asyncio.run(executor.execute("enviar_whatsapp", {"para": "Ana", "texto": "oi"},
                                       SkillContext(origin="voice", remote=True)))
    assert not res.ok and sent == []


@pytest.mark.parametrize("result,fala", [
    ("web", "WhatsApp Web com a mensagem pronta"),
    ("aberto", "não consegui enviar sozinho"),
])
def test_quando_nao_envia_sozinho_diz_a_verdade(ana, monkeypatch, result, fala):
    monkeypatch.setattr(wa, "send_now", lambda phone, text: result)
    ask("manda mensagem pra Ana dizendo oi")
    out = asyncio.run(confirm.answer("sim"))
    assert fala in out and "enviada" not in out


def test_erro_ao_abrir(ana, monkeypatch):
    def boom(phone, text):
        raise OSError("sem WhatsApp")

    monkeypatch.setattr(wa, "send_now", boom)
    ask("manda mensagem pra Ana dizendo oi")
    assert "Não consegui abrir o WhatsApp" in asyncio.run(confirm.answer("sim"))


# ------------------------------------------------------------------ envio no Windows (falso)
class FakeDesktop:
    def __init__(self, windows, fg=None, focus_ok=True, switch_after_focus=None):
        self._windows, self.fg, self.focus_ok, self.keys = windows, fg, focus_ok, []
        self.switch = switch_after_focus
        self.u = SimpleNamespace(keybd_event=lambda code, scan, flags, extra: self.keys.append((code, flags)),
                                 ShowWindow=lambda hwnd, cmd: None)

    def windows(self):
        return self._windows

    def foreground(self):
        return self.fg

    def focus_checked(self, hwnd):
        if self.focus_ok:
            self.fg = self.switch if self.switch is not None else hwnd
        return self.focus_ok


def _win(hwnd, title, process):
    return SimpleNamespace(hwnd=hwnd, title=title, process=process, minimized=False)


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr(wa, "SETTLE_S", 0)
    monkeypatch.setattr(wa, "WAIT_WINDOW_S", 0.5)
    monkeypatch.setattr(wa.time, "sleep", lambda s: None)
    monkeypatch.setattr(wa, "_open", lambda phone, text: "app")


def _use(monkeypatch, desk):
    import skills.workspace as ws

    monkeypatch.setattr(ws, "get_desktop", lambda: desk)


def test_envio_aperta_enter_na_janela_do_whatsapp(fast, monkeypatch):
    desk = FakeDesktop([_win(1, "Chrome", "chrome.exe"), _win(7, "WhatsApp", "WhatsApp.Root.exe")], fg=1)
    _use(monkeypatch, desk)
    assert wa.send_now("5511999998888", "oi") == "enviado"
    assert desk.keys == [(wa.VK_RETURN, 0), (wa.VK_RETURN, 2)]


def test_sem_janela_nao_aperta_nada(fast, monkeypatch):
    desk = FakeDesktop([_win(1, "Chrome", "chrome.exe")], fg=1)
    _use(monkeypatch, desk)
    assert wa.send_now("5511999998888", "oi") == "aberto" and desk.keys == []


def test_outra_janela_na_frente_na_hora_nao_aperta(fast, monkeypatch):
    desk = FakeDesktop([_win(7, "WhatsApp", "WhatsApp.exe")], fg=1)
    _use(monkeypatch, desk)
    real_fg = desk.foreground
    calls = {"n": 0}

    def fg():
        calls["n"] += 1
        return real_fg() if calls["n"] == 1 else 99  # o senhor clicou em outra janela

    desk.foreground = fg
    assert wa.send_now("5511999998888", "oi") == "aberto" and desk.keys == []


def test_sem_aplicativo_abre_o_web_e_nao_aperta(monkeypatch):
    monkeypatch.setattr(wa, "_open", lambda phone, text: "web")
    assert wa.send_now("5511999998888", "oi") == "web"


def test_link_leva_o_texto_codificado(monkeypatch):
    opened = []
    monkeypatch.setattr(wa.os, "startfile", lambda url: opened.append(url), raising=False)
    assert wa._open("5511999998888", "oi & tchau?") == "app"
    assert opened == ["whatsapp://send?phone=5511999998888&text=oi%20%26%20tchau%3F"]
