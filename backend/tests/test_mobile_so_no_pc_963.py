"""V9.6.3 (mobile): saúde, memória, fontes, câmera e microfone da casa não abrem fora deste PC."""
import asyncio
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from core import confirm, runtime, session, turns, voice_route
from core.skills import registry
from modules import access, cloud_sync, device_access, diario_saude, hoje, memory, perfil_vivo, prefs, so_no_pc

from tests.test_access_routes import _all_routes  # noqa: E402

CELULAR = "192.168.0.77"


@pytest.fixture
def celular(monkeypatch):
    monkeypatch.setattr(main.settings, "NETWORK_MODE", True)
    access.reset_for_tests(access.UNLOCKED)
    device_access._load()  # noqa: SLF001
    c = TestClient(main.app, client=(CELULAR, 50000))
    c.headers["X-Jarvis-Token"] = runtime.ACCESS_TOKEN
    token = c.post("/api/security/claim", json={"name": "Galaxy", "kind": "celular"}).json()["token"]
    c.headers["X-Jarvis-Token"] = token
    return c


@pytest.fixture
def de_fora():
    ctx = voice_route.set_remote(True)
    yield
    voice_route.reset_remote(ctx)


# rota com cara de assunto privado que o celular PODE usar, e por quê
LIBERADAS = {
    "/api/voice/mic": "GET: só diz como está o microfone do PC",
    "/api/voice/interrupt": "cala a voz", "/api/trigger-jarvis": "a rotina; a câmera segue a regra do aparelho",
    "/api/camera/ask": "foto tirada pelo próprio celular; não abre a câmera da casa",
    "/api/mobile/intruder-photo": "alerta de segurança já decidido pelo dono",
    "/api/profile": "nome e foto", "/api/profile/photo": "nome e foto", "/api/profiles": "", "/api/profiles/lock-info": "",
    "/api/profiles/{profile_id}": "",
    "/api/health": "o app confere se o PC está no ar", "/api/health/autodiagnostico": "saúde do JARVIS, não da pessoa",
    "/api/acoes": "sem as linhas privadas (so_no_pc.acao)", "/api/acoes/config": "só quantos dias guardar",
    "/api/acoes/{ident}/desfazer": "recusa as privadas", "/api/audio": "só a caixa de som; o microfone é recusado",
    "/api/audio/test": "fala uma frase fixa", "/api/desk/island": "sem resposta privada e sem microfone",
    "/api/desk/lockface": "aparência", "/api/diagnostics": "estado do JARVIS", "/api/presence": "quantas telas estão abertas",
    "/api/skills": "nomes", "/api/skills/{name}/run": "recusa outro aparelho", "/api/skills/{name}/toggle": "recusa as privadas",
    "/api/setup/proteger-chaves": "recusa outro aparelho", "/api/mobile/notifications": "a fila do celular pareado",
    **{f"/api/biblioteca/{r}": "a biblioteca de PDFs" for r in ("criacoes", "criacoes/{cid}", "criacoes/{cid}/mudar", "criacoes/{cid}/versao",
                                                               "marcacoes", "marcacoes/{mark_id}")},
    "/api/prefs": "sem as sensíveis (so_no_pc.prefs_para_fora)", "/api/countdowns": "sem as de assunto pessoal",
    "/api/countdowns/{countdown_id}": "apaga pelo número", "/api/protocols": "só o nome e quantos passos",
    "/api/protocols/run": "cada passo segue a regra do aparelho que pediu", "/api/shortcuts": "GET: só os nomes; gravar é recusado",
    "/api/lock/avatar": "desenho do dono, que ele escolheu mostrar no bloqueio", "/api/lock/public-info": "o que o bloqueio mostra a qualquer um",
    "/api/lock/status": "sem nomes", "/api/lock/summary-data": "jogo e água", "/api/lock/intro-music": "música de entrada",
    "/api/access/lock": "travar é sempre permitido", "/api/access/retomar": "só o jeito e a hora da entrada", "/api/auth/device/unlock": "a entrada deste aparelho",
    **{f"/api/security/{r}": "aparelhos e entradas: o dono cuida deles também do celular" for r in (
        "claim", "devices", "devices/{dev_id}", "disconnect-all", "end-migration", "events/{event_id}/era-eu", "https", "opened", "pending",
        "pending/{req_id}", "report", "seen")},
    "/api/health/report": "saúde do JARVIS, não da pessoa", "/api/system/health-check": "saúde do PC",
}
_PRIVADO = re.compile(r"saude|health|memor|perfil|about|notas|clips|mic\b|wake|camera|webcam|face|verify|datasources|brain|/logs|voice|profile"
                      r"|notifications|island|acoes|audio|skills|presence|ics|cofre|chaves|key|lock|trigger|protocol|shortcut|routine|countdown|prefs|intruder"
                      r"|security")


def test_toda_rota_com_assunto_privado_foi_decidida():
    """Rota nova de saúde, memória, câmera ou microfone precisa entrar na lista do que fica no PC (ou aqui, com o motivo)."""
    # as rotas ficam aninhadas nos roteadores: olhar só main.app.routes via 4 delas, e este teste passava vazio
    rotas = {(m, r.path) for r in _all_routes(main.app.routes) for m in getattr(r, "methods", None) or () if m not in {"HEAD", "OPTIONS"}}
    assert len(rotas) > 200
    # cada método por si: uma rota que só recusa o POST deixava a leitura aberta, e a varredura não via
    faltam = sorted(f"{m} {p}" for m, p in rotas if _PRIVADO.search(p) and p not in LIBERADAS and not so_no_pc.recusa_rota(m, p))
    assert faltam == []


@pytest.mark.parametrize("metodo,rota", [
    ("GET", "/api/diario-saude"), ("POST", "/api/diario-saude/dor"), ("GET", "/api/perfil"), ("GET", "/api/perfil/exportar"),
    ("GET", "/api/%70erfil"), ("GET", "/api/memory"), ("GET", "/api/notas"), ("GET", "/api/datasources"), ("GET", "/api/cameras"),
    ("POST", "/api/voice/mic/espera"), ("POST", "/api/voice/wake"), ("GET", "/api/desk/clips"), ("GET", "/api/health/biometrics"),
    ("GET", "/api/search/local?q=dor"), ("GET", "/api/logs/file"),
])
def test_celular_recebe_recusa_do_servidor(celular, metodo, rota):
    r = celular.request(metodo, rota)
    assert r.status_code == 403 and r.json()["code"] == "so_no_pc"
    assert "próprio PC" in r.json()["detail"]


def test_o_pc_continua_abrindo_e_o_celular_usa_o_resto(celular):
    pc = TestClient(main.app)
    assert pc.get("/api/perfil").status_code == 200
    assert pc.get("/api/memory").status_code == 200
    assert celular.get("/api/tasks").status_code == 200
    assert celular.get("/api/hoje").status_code == 200
    assert celular.get("/api/voice/mic").status_code == 200


def test_celular_nao_liga_camera_nem_microfone_pelas_preferencias(celular):
    antes = prefs.get_all()["mic_mode"]
    for corpo in ({"mic_mode": "palavra"}, {"camera_guard_enabled": False}, {"checkin_saude": False}):
        assert celular.patch("/api/prefs", json=corpo).status_code == 403
    assert prefs.get_all()["mic_mode"] == antes
    assert celular.patch("/api/prefs", json={"color_theme": "blue"}).status_code == 200


def _habilidade(frase):
    from modules.quick_replies import _norm

    achada = registry.match(_norm(frase), frase)
    return achada and achada[0]


def test_habilidades_privadas_recusam_o_celular(real_skills):
    for nome in ("saude_registros", "memoria_sobre", "memoria_apagar_tudo", "buscar_memoria", "o_que_sabe_de_mim", "cerebro_listar",
                 "copiados", "modo_microfone", "vigia_da_camera"):
        assert so_no_pc.habilidade(registry.get(nome)), nome
    for nome in ("parar_de_ouvir", "estado_microfone", "anotar_sobre_mim"):
        assert not so_no_pc.habilidade(registry.get(nome)), nome
    for sk in (registry.get(i["name"]) for i in registry.catalog()):
        if sk.sensivel:
            assert so_no_pc.habilidade(sk), sk.name


@pytest.fixture
def conversa(monkeypatch, real_skills):
    ditas, enviadas = [], []

    async def fala(texto, *a, **k):
        ditas.append(texto)

    async def envia(evento):
        enviadas.append(evento)
        return 1

    async def ia(*a, **k):
        raise AssertionError("dado de saúde chegou à IA")

    monkeypatch.setattr(turns.speech, "speak", fala)
    monkeypatch.setattr(turns.speech, "falar_socorro", fala)
    monkeypatch.setattr(runtime.manager, "broadcast", envia)
    monkeypatch.setattr(turns, "generate_jarvis_response", ia)
    access.reset_for_tests(access.UNLOCKED)
    session.history.clear()
    yield ditas, enviadas
    session.pending_action = None


@pytest.mark.parametrize("frase", ["estou com dor de cabeça", "estou com enjoo"])
def test_sintoma_pelo_celular_nao_anota_nem_vai_para_a_ia(conversa, de_fora, frase):
    r = asyncio.run(turns.handle_turn(frase, routine=False))
    assert r["response"] == so_no_pc.SAUDE_FORA
    assert diario_saude.registros() == [] and session.history == []
    assert frase not in json.dumps(memory.get_memory(), ensure_ascii=False)


def test_o_sim_do_celular_nao_responde_a_pergunta_do_diario(conversa, de_fora):
    confirm.offer("skill", {"name": "saude_salvar_dor", "args": {}, "saude": "dor"})
    r = asyncio.run(turns.handle_turn("sim", routine=False))
    assert r["response"] == so_no_pc.SAUDE_FORA
    assert confirm.pending() and diario_saude.registros() == []


def test_o_sim_do_celular_nao_apaga_a_memoria_que_o_pc_perguntou(conversa, de_fora):
    perfil_vivo.add("Gosto de café sem açúcar")
    confirm.offer("skill", {"name": "memoria_apagar_tudo", "args": {}, "remote": False})
    r = asyncio.run(turns.handle_turn("sim", routine=False))
    assert so_no_pc.FALA in r["response"]
    assert perfil_vivo.facts()


def test_emergencia_pelo_celular_continua_com_o_192(conversa, de_fora):
    r = asyncio.run(turns.handle_turn("estou com dor no peito e falta de ar", routine=False))
    assert "192" in r["response"] and r["source"] == "emergencia"
    assert session.history == []


def test_resposta_privada_do_pc_nao_aparece_no_celular():
    class Tela:
        def __init__(self, host):
            self.client, self.headers, self.recebeu = type("C", (), {"host": host})(), {}, []

        async def send_json(self, evento):
            self.recebeu.append(evento)

    pc, fone = Tela("127.0.0.1"), Tela(CELULAR)
    m = runtime.ConnectionManager()
    m.connections = {pc, fone}

    async def tudo():
        await m.broadcast({"type": "response", "text": "Anotei a dor.", "so_pc": True})
        await m.broadcast({"type": "diario_saude", "aba": "dor", "client_id": None})
        await m.broadcast({"type": "alert", "trigger": "checkin", "text": "Como você está?"})
        await m.broadcast({"type": "briefing_end", "readiness": {"recovery": 70}, "closing": "ok"})
        await m.broadcast({"type": "state", "state": "idle"})

    asyncio.run(tudo())
    assert [e["type"] for e in pc.recebeu] == ["response", "diario_saude", "alert", "briefing_end", "state"]
    assert pc.recebeu[3]["readiness"]
    assert fone.recebeu == [{"type": "briefing_end", "readiness": None, "closing": "ok"}, {"type": "state", "state": "idle"}]


def test_memoria_privada_nao_vai_para_a_ia_num_pedido_do_celular(de_fora):
    perfil_vivo.add("Meu cofre de fotos fica no armário azul")
    perfil_vivo.ajustar(perfil_vivo.facts()[-1]["id"], privada=True)
    pergunta = "onde fica meu cofre de fotos?"
    assert "armário azul" not in perfil_vivo.prompt_context(pergunta)
    ctx = voice_route.set_remote(False)
    assert "armário azul" in perfil_vivo.prompt_context(pergunta)  # no PC, a pergunta sobre ela continua respondida
    voice_route.reset_remote(ctx)


def test_hoje_no_celular_nao_diz_que_ha_registro_de_saude(de_fora):
    prefs.update(checkin_saude=True, saude_cartao_hoje=True)
    assert hoje._saude() is None  # noqa: SLF001


def test_sobre_mim_vai_para_a_nuvem_sem_as_frases_sensiveis(monkeypatch):
    monkeypatch.setattr(cloud_sync.about, "get_about", lambda: "Gosto de filmes. Tomo remédio para pressão. Torço pelo Palmeiras.")
    texto = cloud_sync._sobre()  # noqa: SLF001
    assert "filmes" in texto and "Palmeiras" in texto and "remédio" not in texto


def test_o_texto_da_recusa_e_o_mesmo_da_nuvem():
    nuvem = (Path(main.__file__).resolve().parents[1] / "netlify" / "nuvem" / "core.mjs").read_text(encoding="utf-8")
    assert so_no_pc.SAUDE_FORA in nuvem
