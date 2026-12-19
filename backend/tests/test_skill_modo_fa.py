"""V9.6.2: Modo Fã (skills/modo_fa.py + modules/modo_fa.py): frases, sessão, marcos, checklist e o que o bloqueio vê."""
import asyncio
from datetime import datetime, timedelta

import pytest

import skills.modo_fa as skill_fa
from core import runtime
from core.skills import registry, router
from modules import modo_fa as fa
from modules import prefs

pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402


def run(coro):
    return asyncio.run(coro)


def say(phrase):
    return run(router.try_fast_path(phrase))


@pytest.fixture
def events(monkeypatch):
    got = []

    async def broadcast(event):
        got.append(event)

    monkeypatch.setattr(runtime.manager, "broadcast", broadcast)
    return got


# ------------------------------------------------------------------ frases
@pytest.mark.parametrize("phrase,name", [
    ("liga o modo fa", "modo_fa_ligar"),
    ("jarvis ativa o modo fa", "modo_fa_ligar"),
    ("desliga o modo fa", "modo_fa_ligar"),
    ("quanto falta para a sessao", "modo_fa_status"),
    ("quanto falta pro filme", "modo_fa_status"),
    ("quantos dias faltam para a estreia", "modo_fa_status"),
    ("nivel de ameaca", "modo_fa_status"),
    ("status do modo fa", "modo_fa_status"),
    ("checklist da sessao", "modo_fa_checklist"),
    ("marca o ingresso no checklist", "modo_fa_checklist"),
    ("pipoca ok", "modo_fa_checklist"),
    ("ja assisti o filme", "modo_fa_assisti"),
])
def test_frases(real_skills, phrase, name):
    sk, _ = registry.match(phrase, phrase)
    assert sk.name == name


@pytest.mark.parametrize("phrase", [
    "liga o modo torcedor", "quanto falta para o natal", "contagem regressiva para a viagem",
    "status da missao", "marca dentista quinta as 15h", "liga o modo foco",
])
def test_frases_de_outros_nao_sao_capturadas(real_skills, phrase):
    hit = registry.match(phrase, phrase)
    assert hit is None or not hit[0].name.startswith("modo_fa")


def test_sessao_por_voz_com_hora_cinema_sala_e_assento():
    now = datetime(2026, 12, 17, 12, 0)
    f = "Jarvis, minha sessão do filme é sábado às 10:15 no Cinemark Tietê, sala 7, assento F12"
    got = fa.parse_sessao(fa._plain_same_length(f), f, now=now)
    assert got == {"sessao": "2026-12-19T10:15", "cinema": "Cinemark Tietê", "sala": "7", "assento": "F12"}
    f2 = "minha sessão é 19/12 às 10h15 no cinemark tietê"
    assert fa.parse_sessao("", f2, now=now)["sessao"] == "2026-12-19T10:15"
    assert fa.parse_sessao("", f2, now=now)["cinema"] == "Cinemark Tietê"
    assert fa.parse_sessao("", "minha sessão é amanhã", now=now) is None  # sem hora: segue para a IA


# ------------------------------------------------------------------ execução
def test_registrar_sessao_liga_o_modo_e_avisa_a_central(real_skills, events):
    r = say("minha sessão é sábado às 10:15 no Cinemark Tietê")
    st = fa.get()
    assert st["ativo"] is True and st["cinema"] == "Cinemark Tietê" and st["sessao"].endswith("T10:15")
    assert r.speech.startswith("Missão registrada, senhor:") and "Cinemark Tietê" in r.speech
    assert r.cards[0]["data"]["tag"] == "MODO FÃ · MISSÃO"
    assert any(e.get("type") == "prefs_updated" and e["modo_fa"]["ativo"] for e in events)


def test_ligar_desligar_status_e_checklist(real_skills, events):
    alvo = (datetime.now() + timedelta(days=2, hours=3)).strftime("%Y-%m-%dT%H:%M")
    fa.save({**fa.get(), "sessao": alvo})
    assert "Faltam 2 dias" in say("liga o modo fa").speech
    assert fa.get()["inicio"]
    status = say("quanto falta para a sessao").speech
    assert "faltam 2 dias e" in status and "Nível de ameaça: elevado" in status
    assert say("checklist da sessao").speech.startswith("Falta conferir: ingresso")
    assert say("marca o ingresso no checklist").speech.startswith("Ingresso conferido.")
    assert fa.get()["checklist"]["ingresso"] is True
    assert "Modo Fã desligado" in say("desliga o modo fa").speech
    assert fa.get()["ativo"] is False


def test_ja_assisti_encerra(real_skills, events):
    say("liga o modo fa")
    assert "cumprida" in say("ja assisti o filme").speech
    st = fa.get()
    assert st["assistido"] is True and st["ativo"] is False
    assert fa.due_marcos(st) == []


# ------------------------------------------------------------------ marcos
def _st(sessao: datetime, **extra):
    return fa.normalize({"ativo": True, "sessao": sessao.strftime("%Y-%m-%dT%H:%M"), "cinema": "Cinemark Tietê",
                         "sair_antes_min": 60, **extra})


def test_marcos_um_por_vez_e_so_dentro_da_janela():
    s = datetime(2026, 12, 19, 10, 15)
    assert fa.due_marcos(_st(s), now=s - timedelta(hours=23, minutes=30)) == ["24h"]
    assert fa.due_marcos(_st(s, marcos=["24h"]), now=s - timedelta(hours=23)) == []
    assert fa.due_marcos(_st(s), now=s - timedelta(hours=20)) == []  # 24h já passou há muito: não fala atrasado
    # V9.6.3: sair 60 min antes = o mesmo minuto do aviso de 1 hora: vira um aviso só (o de sair)
    assert fa.due_marcos(_st(s), now=s - timedelta(minutes=58)) == ["sair"]
    assert fa.due_marcos(_st(s, sair_antes_min=90), now=s - timedelta(minutes=58)) == ["1h"]
    assert fa.due_marcos(_st(s, sair_antes_min=90), now=s - timedelta(minutes=88)) == ["sair"]
    assert fa.due_marcos(_st(s), now=s + timedelta(minutes=1)) == ["agora"]
    assert fa.due_marcos(_st(s, ativo=False), now=s - timedelta(minutes=58)) == []
    assert "hora de sair" in fa.marco_texto("sair", _st(s)) and "Cinemark Tietê" in fa.marco_texto("sair", _st(s))


def test_servico_fala_um_marco_e_guarda(real_skills, events, monkeypatch):
    s = datetime.now() + timedelta(minutes=59)
    fa.save(_st(s))
    falas = []

    async def deliver(kind, text):
        falas.append((kind, text))

    from core import watchers

    monkeypatch.setattr(watchers, "deliver_alert", deliver)

    async def once():
        task = asyncio.create_task(skill_fa.modo_fa_marcos())
        await asyncio.sleep(0.2)
        task.cancel()

    run(once())
    assert len(falas) == 1 and falas[0][0] == "modo_fa"
    assert "hora de sair" in falas[0][1] and "Leve o ingresso" in falas[0][1]  # V9.6.3: não se perde mais
    assert "ameaça: crítico" in falas[0][1]
    assert set(fa.get()["marcos"]) == {"sair"}


def test_textos():
    assert fa.falta_texto(timedelta(days=2, hours=1)) == "2 dias e 1 hora"
    assert fa.falta_texto(timedelta(hours=1, minutes=5)) == "1 hora e 5 minutos"
    assert fa.falta_texto(timedelta(seconds=20)) == "1 minuto"
    assert fa.nivel_ameaca(timedelta(days=40)) == (1, "baixo")
    assert fa.nivel_ameaca(timedelta(minutes=30)) == (5, "máximo")
    st = fa.normalize({"ativo": True})
    assert "estreia de Vingadores: Doomsday" in fa.status_texto(st, now=datetime(2026, 12, 10))


# ------------------------------------------------------------------ preferências e bloqueio
def test_bloqueio_ve_so_o_resumo():
    fa.save(_st(datetime(2026, 12, 19, 10, 15), sala="7", assento="F12"))
    pub = prefs.public_view(prefs.get_all())["modo_fa"]
    assert pub == {"ativo": True, "titulo": "Vingadores: Doomsday", "alvo": "2026-12-19T10:15", "dia_todo": False,
                   "assistido": False}


def test_rota_salva_valida_e_guarda_os_marcos(isolated_data):
    client = TestClient(main.app)
    base = {"ativo": True, "titulo": "Vingadores: Doomsday", "sessao": "2026-12-19T10:15", "cinema": "Cinemark Tietê"}
    r = client.patch("/api/prefs", json={"modo_fa": base})
    assert r.status_code == 200 and r.json()["modo_fa"]["cinema"] == "Cinemark Tietê"
    st = fa.get()
    st["marcos"] = ["24h"]
    fa.save(st)
    client.patch("/api/prefs", json={"modo_fa": {**base, "checklist": {"pipoca": True}}})
    assert fa.get()["marcos"] == ["24h"] and fa.get()["checklist"]["pipoca"] is True  # a tela não apaga os marcos
    client.patch("/api/prefs", json={"modo_fa": {**base, "sessao": "2026-12-20T18:00"}})
    assert fa.get()["marcos"] == []  # sessão nova: os marcos valem de novo
    assert client.patch("/api/prefs", json={"modo_fa": {**base, "sessao": "amanhã"}}).status_code == 400
    assert client.patch("/api/prefs", json={"modo_fa": {**base, "sair_antes_min": 7}}).status_code == 400


# ------------------------------------------------------------------ V9.6.2: tom sombrio do tema Doomsday
def test_falas_sombrias_curtas_e_com_senhor(real_skills, events):
    alvo = (datetime.now() + timedelta(days=1, hours=2)).strftime("%Y-%m-%dT%H:%M")
    fa.save({**fa.get(), "sessao": alvo})
    status = say("quanto falta para a sessao").speech
    assert status.startswith("Senhor, faltam") and any(f in status for f in fa.SOMBRIAS)
    ligar = say("liga o modo fa").speech
    assert any(f in ligar for f in fa.SOMBRIAS), ligar
    assert say("desliga o modo fa").speech == "Modo Fã desligado, senhor. O ferro recua. Por enquanto."
    st = _st(datetime(2026, 12, 19, 10, 15))
    assert fa.marco_texto("agora", st) == "Chegou a hora, senhor. Ajoelhem-se todos. Que comece o juízo final. Bom filme."
    assert "Durma enquanto ainda pode" in fa.marco_texto("24h", st)
    for frase in fa.SOMBRIAS:  # curtas, sem markdown nem emoji
        assert len(frase) <= 60 and frase.endswith(".") and not any(c in frase for c in "*#_")


@pytest.mark.parametrize("frase", fa.SOMBRIAS)
def test_cada_frase_sombria_chega_inteira_na_fala(real_skills, events, monkeypatch, frase):
    alvo = (datetime.now() + timedelta(days=1, hours=2)).strftime("%Y-%m-%dT%H:%M")
    fa.save({**fa.get(), "sessao": alvo})
    monkeypatch.setattr(fa, "sombria", lambda rng=None: frase)
    status = say("quanto falta para a sessao").speech
    assert frase in status, status
    ligar = say("liga o modo fa").speech
    assert frase in ligar, ligar
