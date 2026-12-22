"""V9.6.3: Modo Família — isolamento de perfil, item da casa com autor, dúvida de quem fala = visita, surpresa."""
import asyncio
import json
from datetime import date

import pytest
from fastapi.testclient import TestClient

import main
from core import confirm, runtime, session, speech, turns
from core.skills import registry, router
from modules import (access, acoes, anotacoes, atencao, email_triage, familia, hud, memory_index, palavra_jarvis, perfil_vivo,
                     profiles, shopping, tasks)

HOJE = date(2026, 12, 22)  # terça-feira


@pytest.fixture
def casa(real_skills, tmp_path, monkeypatch):
    """Dono (Patrick) e Lara, cada um com a sua pasta; central liberada no perfil do dono."""
    for modulo, attr, _ in profiles.PERSONAL_FILES:
        m = profiles.module_of(modulo)
        if hasattr(m, attr):
            monkeypatch.setattr(m, attr, getattr(m, attr))
    monkeypatch.setattr(main.settings, "DATA_DIR", tmp_path)
    monkeypatch.setattr(main.settings, "USER_NAME", "Patrick")
    monkeypatch.setattr(profiles, "REGISTRY_PATH", tmp_path / "perfis.json")
    monkeypatch.setattr(profiles, "PROFILES_DIR", tmp_path / "perfis")
    monkeypatch.setattr(profiles, "_active", profiles.OWNER_ID)
    monkeypatch.setattr(familia, "_PATH", tmp_path / "familia.json")
    profiles._point_modules_to(profiles.OWNER_ID)
    monkeypatch.setattr(familia, "_foco", {})
    monkeypatch.setattr(familia, "_postos", [])
    monkeypatch.setattr(familia, "_a_guardar", {"id": 0, "ts": 0.0})

    class Hoje(date):
        @classmethod
        def today(cls):
            return HOJE

    monkeypatch.setattr(familia, "date", Hoje)
    profiles.create("Lara")
    falas, telas = [], []

    async def fala(texto, *a, **k):
        falas.append(texto)
        if k.get("release_busy", True):
            session.busy = False
        return True

    async def tela(msg):
        telas.append(msg)

    monkeypatch.setattr(speech, "speak", fala)
    monkeypatch.setattr(runtime.manager, "broadcast", tela)
    monkeypatch.setattr(access, "_has_credentials", lambda: True)
    palavra_jarvis.clear_face_offer()
    yield type("Casa", (), {"dir": tmp_path, "falas": falas, "telas": telas})
    palavra_jarvis.clear_face_offer()
    profiles.activate_owner()
    confirm.cancel((confirm.pending() or {}).get("data"))
    session.history.clear()


def entra(pid):
    profiles.activate(pid)
    access.unlock("face")


def diz(frase):
    return asyncio.run(router.try_fast_path(frase))


def pede(frase):
    """O turno inteiro, como a voz e a tela fazem."""
    async def _t():
        r = await turns.handle_turn(frase, routine=False)
        await asyncio.sleep(0)
        return r

    session.busy = False
    return asyncio.run(_t())


# ------------------------------------------------------------------ frases
@pytest.mark.parametrize("frase,nome,args", [
    ("modo família", "familia_ligar", {}),
    ("Jarvis, liga o modo família", "familia_ligar", {}),
    ("sai do modo família", "familia_sair", {}),
    ("adiciona leite na lista da casa", "familia_por", {"tipo": "compras", "texto": "leite"}),
    ("coloca pão, café e maçã na nossa lista", "familia_por", {"tipo": "compras", "texto": "pão, café e maçã"}),
    ("a gente quer ver Duna", "familia_por", {"tipo": "filmes", "texto": "Duna"}),
    ("coloca a série Ruptura na lista de séries da casa", "familia_por", {"tipo": "filmes", "texto": "Ruptura"}),
    ("a gente combinou pizza no sábado", "familia_por", {"tipo": "planos", "texto": "pizza no sábado"}),
    ("o que tem na lista da casa?", "familia_ver", {"tipo": "compras", "dia": ""}),
    ("mostra os filmes que a gente quer ver", "familia_ver", {"tipo": "filmes", "dia": ""}),
    ("o que a gente combinou para o fim de semana?", "familia_ver", {"tipo": "planos", "dia": "para o fim de semana"}),
    ("troca leite por leite desnatado na lista da casa", "familia_mudar",
     {"tipo": "compras", "acao": "corrigir", "item": "leite", "novo": "leite desnatado"}),
    ("tira o pão da lista da casa", "familia_mudar", {"tipo": "compras", "acao": "tirar", "item": "o pão", "novo": ""}),
    ("compramos o leite", "familia_mudar", {"tipo": "compras", "acao": "feito", "item": "o leite", "novo": ""}),
    ("a gente já viu Duna", "familia_mudar", {"tipo": "filmes", "acao": "feito", "item": "Duna", "novo": ""}),
    ("isso é só meu", "familia_so_meu", {}),
    ("guarda uma surpresa para a Lara: jantar no sábado", "familia_surpresa", {"para": "Lara", "texto": "jantar no sábado"}),
    ("tem alguma surpresa para mim?", "familia_tem_surpresa", {}),
    ("o que é só meu?", "familia_meus", {}),
    ("compartilha o leite com a casa", "familia_compartilhar", {"texto": "o leite"}),
    ("limpa a lista da casa", "familia_limpar", {"tipo": "compras"}),
    ("limpa os combinados", "familia_limpar", {"tipo": "planos"}),
])
def test_frases(casa, frase, nome, args):
    sk, achou = registry.match(router._norm(frase), frase)
    assert (sk.name, achou) == (nome, args)


@pytest.mark.parametrize("frase", [
    "coloca leite na lista", "adiciona leite na lista de compras", "comprei o leite", "tira o pão da lista", "o que falta comprar",
    "o que tem na lista de compras", "limpa a lista de compras", "isso é privado", "o que eu já guardei", "modo estudo",
    "troca a música", "quero ver um filme", "guarda uma ideia: jogo novo",
])
def test_frases_de_cada_um_nao_vao_para_a_casa(casa, frase):
    achou = registry.match(router._norm(frase), frase)
    assert achou is None or not achou[0].name.startswith("familia_")


# ------------------------------------------------------------------ item da casa
def test_item_da_casa_mostra_o_autor_e_os_dois_corrigem(casa):
    assert diz("adiciona 2 litros de leite na lista da casa").speech == "2 litros de leite na lista da casa, senhor."
    entra("lara")
    r = diz("o que tem na lista da casa?")
    assert "Patrick" in r.speech and r.cards[0]["data"]["rows"] == [{"label": "2 litros · Leite", "value": "Patrick"}]
    assert "Corrigido" in diz("troca leite por leite desnatado na lista da casa").speech
    access.lock()
    entra(profiles.OWNER_ID)
    item = familia.para_tela()["compras"][0]
    assert (item["texto"], item["autor"], item["mudado"]) == ("Leite desnatado", "Patrick", "Lara")
    assert "saiu" in diz("tira o leite da lista da casa").speech and not familia.itens("compras")


def test_repetido_nao_duplica_nem_troca_o_autor(casa):
    diz("a gente quer ver Duna")
    entra("lara")
    assert "Quem pôs foi Patrick" in diz("a gente quer ver Duna").speech
    assert len(familia.itens("filmes")) == 1


def test_lista_de_cada_um_continua_sendo_de_cada_um(casa):
    shopping.add(["vinho"])
    entra("lara")
    assert shopping.list_items() == [] and diz("o que tem na lista da casa?").speech == "A lista da casa está vazia, senhor."


def test_compartilhar_leva_um_item_so(casa):
    shopping.add(["leite", "vinho"])
    assert diz("compartilha o leite com a casa").speech == "Leite agora é da casa, senhor."
    assert [i["texto"] for i in familia.itens()] == ["Leite"] and [i["texto"] for i in shopping.list_items()] == ["Vinho"]
    assert "Não achei" in diz("compartilha tudo com a casa").speech


def test_senha_nao_entra_no_que_e_da_casa(casa):
    r = diz("a gente combinou senha do banco 48213377")
    assert not r.ok and not familia.itens() and "48213377" not in r.speech + r.guardar


def test_combinado_tem_autor_dia_e_validade(casa, monkeypatch):
    assert "sábado, 26/12" in diz("a gente combinou pizza no sábado").speech
    diz("a gente combinou visitar a vó amanhã")
    diz("a gente combinou pintar o quarto")
    assert diz("o que a gente combinou para o fim de semana?").speech == "Pizza no sábado. Quem pôs foi Patrick."
    assert [i["ate"] for i in familia.itens("planos")] == ["2026-12-26", "2026-12-23", "2027-01-21"]
    assert diz("muda pizza para domingo nos combinados").ok
    pizza = next(i for i in familia.itens("planos") if "izza" in i["texto"])
    assert pizza["ate"] == "2026-12-27" and pizza["texto"].startswith("Pizza")
    assert [i["texto"] for i in familia.itens("planos", com_vencidos=True) if familia.vencido(i, date(2026, 12, 25))] == ["Visitar a vó amanhã"]


def test_limpar_mostra_e_apaga_so_o_que_mostrou(casa):
    diz("adiciona leite e pão na lista da casa")
    r = diz("limpa a lista da casa")
    assert "2 itens" in r.speech and len(familia.itens()) == 2
    diz("adiciona café na lista da casa")
    assert "2 itens saíram" in asyncio.run(confirm.answer("sim"))
    assert [i["texto"] for i in familia.itens()] == ["Café"]


def test_desfazer_alcanca_o_que_e_da_casa_tambem_para_a_lara(casa):
    entra("lara")
    diz("adiciona leite na lista da casa")
    ult = acoes.lista(dias=1)[0]
    ok, _ = acoes.desfazer(ult["id"])
    assert ok and not familia.itens()


# ------------------------------------------------------------------ isolamento de perfil
def test_o_que_e_de_um_nao_aparece_para_o_outro(casa, monkeypatch):
    perfil_vivo.add("Eu guardo o presente no armário azul")
    anotacoes.adicionar("Reunião secreta na terça")
    tasks.add_task("Comprar anel")
    memory_index.add("conversa", "quero comprar um anel de presente")
    acoes.registrar(titulo="abrir joalheria", nivel="acao", resultado="ok", frase="abre a joalheria")
    monkeypatch.setattr(atencao, "contexto", lambda: "foco")
    atencao.receber("trigger", "Conta do Patrick")
    assert atencao.retidos()
    session.history.append({"role": "user", "content": "comprar anel"})
    entra("lara")
    assert perfil_vivo.facts() == [] and anotacoes.listar() == [] and tasks.get_tasks() == []
    assert memory_index.search("anel") == [] and acoes.lista(dias=1) == [] and atencao.retidos() == []
    assert session.history == []  # a conversa de um não vai para a IA na vez do outro
    assert "anel" not in perfil_vivo.prompt_context("o que você sabe sobre anel?").lower()
    access.lock()
    assert len(perfil_vivo.facts()) == 1 and len(acoes.lista(dias=1)) == 1  # nada se perdeu


def test_todo_arquivo_pessoal_do_dono_continua_no_lugar_de_antes(casa):
    from config import settings

    for modulo, attr, arquivo in profiles.PERSONAL_FILES:
        m = profiles.module_of(modulo)
        if hasattr(m, attr):
            assert getattr(m, attr) == settings.DATA_DIR / arquivo


def test_email_do_dono_nao_abre_em_outro_perfil(casa, monkeypatch):
    for k in ("HOST", "USER", "PASSWORD"):
        monkeypatch.setattr(email_triage.settings, f"EMAIL_IMAP_{k}", "x")
    assert email_triage.configured()
    entra("lara")
    assert not email_triage.configured() and "dono da casa" in diz("como está meu e-mail?").speech


def test_aviso_pessoal_da_lara_nao_vai_para_o_celular_do_dono(casa, monkeypatch):
    from modules import phone_feed

    monkeypatch.setattr(phone_feed, "save", lambda itens: None)
    entra("lara")
    antes = len(runtime.NOTIFY_FEED)
    runtime.notify("reminder", "Lembrete", "Comprar presente do Patrick")
    assert len(runtime.NOTIFY_FEED) == antes


@pytest.mark.parametrize("tipo", ["reminder", "trigger", "water", "fan", "news", "handoff"])
def test_celular_do_dono_decide_pela_origem_do_aviso(casa, monkeypatch, tipo):
    from modules import phone_feed

    monkeypatch.setattr(phone_feed, "save", lambda itens: None)
    entra("lara")
    assert runtime.notify(tipo, "t", "x")["id"] == 0
    assert runtime.notify(tipo, "t", "x", perfil=profiles.OWNER_ID)["id"]  # era do dono, disparou com a Lara na central
    assert runtime.notify("security", "t", "x")["id"]
    access.lock()
    assert runtime.notify(tipo, "t", "x", perfil="lara")["id"] == 0


def test_timer_da_lara_que_acaba_com_o_dono_na_central(casa, monkeypatch):
    from modules import phone_feed, tools

    monkeypatch.setattr(phone_feed, "save", lambda itens: None)
    monkeypatch.setattr(tools, "_TIMERS_PATH", casa.dir / "timers.json")
    monkeypatch.setattr(atencao, "contexto", lambda: "livre")
    antes = [n["id"] for n in runtime.NOTIFY_FEED]

    async def cena():
        entra("lara")
        tools._start_timer(0.05, "presente do Patrick")
        assert json.loads((casa.dir / "timers.json").read_text(encoding="utf-8"))[0]["perfil"] == "lara"
        entra(profiles.OWNER_ID)
        await asyncio.sleep(0.6)

    asyncio.run(cena())
    assert any("presente" in str(t.get("text")) for t in casa.telas), casa.telas
    assert [n["id"] for n in runtime.NOTIFY_FEED] == antes


# ------------------------------------------------------------------ na dúvida, visita
def test_modo_familia_e_visita_com_o_que_e_da_casa(casa):
    assert "Modo família ligado" in diz("modo família").speech
    assert access.familia() == "ligada" and access.is_restricted() and familia.quem_fala() == ""
    r = pede("adiciona leite na lista")  # sem dizer "da casa": aqui só existe a da casa
    assert r["public"] and "Leite" in r["response"]
    assert familia.para_tela()["compras"][0]["autor"] == familia.ANONIMO
    assert "leite" in pede("o que falta comprar?")["response"].lower()
    r = pede("lê minha agenda de amanhã")
    assert r["response"] == palavra_jarvis.FAMILY_PERSONAL_REPLY and not r["public"]


def test_visitante_comum_e_bloqueio_nao_veem_a_casa(casa):
    diz("adiciona leite na lista da casa")
    for entrar in (access.enter_guest, access.lock):
        entrar()
        assert "leite" not in pede("o que tem na lista da casa?")["response"].lower()
        assert not access.is_allowed("GET", "/api/familia")
    access.enter_family()
    assert access.is_allowed("GET", "/api/familia") and not access.is_allowed("GET", "/api/tasks")
    cli = TestClient(main.app, client=("127.0.0.1", 50000))
    r = cli.get("/api/familia")
    assert r.status_code in (200, 401)  # 401: sem o token deste PC de teste
    if r.status_code == 200:
        assert r.json()["compras"][0]["texto"] == "Leite"


def _rosto(monkeypatch, pid):
    async def verifica():
        if not pid:
            return {"verified": False}
        profiles.activate(pid)
        access.unlock("wake")
        return {"verified": True}

    monkeypatch.setattr(palavra_jarvis, "_verify", verifica)


async def _ate(cond):
    for _ in range(300):
        if cond():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("não chegou lá")


async def _fim_das_tarefas():
    for _ in range(300):
        if not runtime.background_tasks:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("tarefas não terminaram")


def familia_e_sim(monkeypatch, pedido, pid, depois=()):
    """Pede algo pessoal no modo família, diz "sim" ao rosto e, depois, cada frase de `depois`."""
    _rosto(monkeypatch, pid)

    async def cena():
        r = await turns.handle_restricted_turn(pedido)
        await _fim_das_tarefas()
        assert r["action"] == "face_offer", r
        for frase in ("sim", *depois):
            session.busy = False
            r = await turns.handle_turn(frase, routine=False)
            await _fim_das_tarefas()
        return r

    return asyncio.run(cena())


def test_o_rosto_libera_so_o_pedido_que_pediu(casa, monkeypatch):
    _rosto(monkeypatch, "lara")
    vistos, de_fora = [], []
    access.enter_family()
    diz_casa = "adiciona leite na lista"

    async def turno(msg, routine=False):
        vistos.append((msg, profiles.active_id(), access.familia(), access.is_restricted()))
        await asyncio.to_thread(lambda: vistos.append(access.effective_state()))  # as skills rodam em outra thread
        await meio.wait()

    async def cena():
        await turns.handle_restricted_turn("lê minha agenda de amanhã")
        monkeypatch.setattr(turns, "handle_turn", turno)
        session.busy = False
        await turns.handle_restricted_turn("sim")
        await _ate(lambda: len(vistos) == 2)
        # outra voz e outra tela, com o pedido da Lara ainda rodando
        session.busy = False
        de_fora.append((access.effective_state(), access.get_state(), access.familia(), access.snapshot()["effective"],
                        access.is_allowed("GET", "/api/tasks"), familia.quem_fala()))
        r = await turns.handle_restricted_turn(diz_casa)
        assert r["status"] == "busy"
        meio.set()
        await _fim_das_tarefas()

    meio = asyncio.Event()
    asyncio.run(cena())
    assert vistos == [("lê minha agenda de amanhã", "lara", "pausada", False), access.UNLOCKED]
    assert de_fora == [(access.GUEST, access.GUEST, "ligada", access.GUEST, False, "")]
    assert access.familia() == "ligada" and profiles.active_id() == profiles.OWNER_ID  # acabou o pedido, acabou a liberação
    assert not any(t.get("type") == "access_state" and t["effective"] == access.UNLOCKED for t in casa.telas)
    session.busy = False
    r = asyncio.run(turns.handle_restricted_turn("lê minha agenda de amanhã"))  # o próximo pede o rosto de novo
    assert r["action"] == "face_offer" and access.is_restricted()


def test_sair_pelo_rosto_libera_a_central_de_verdade(casa, monkeypatch):
    _rosto(monkeypatch, profiles.OWNER_ID)
    access.enter_family()
    assert asyncio.run(palavra_jarvis.check_face_and_resume(None))
    assert access.familia() == "" and not access.is_restricted()


@pytest.mark.parametrize("frase", ["guarda uma surpresa para a Lara: anel", "guarda uma surpresa para minha esposa: anel",
                                   "me lembra de comprar o anel da Lara amanhã às 10"])
def test_quem_vai_receber_mostra_o_rosto_e_nada_e_guardado(casa, monkeypatch, frase):
    from modules import memory, reminders

    access.enter_family()
    familia_e_sim(monkeypatch, frase, "lara")
    assert casa.falas[-1] == palavra_jarvis.NAO_E_DE_QUEM_PEDIU
    assert "anel" not in json.dumps([casa.falas, casa.telas], ensure_ascii=False).lower()
    for pid in ("lara", profiles.OWNER_ID):
        entra(pid)
        assert familia.meus() == [] and reminders.get_reminders() == [] and "anel" not in json.dumps(memory.last_exchange() or {})
        access.lock()


def test_quem_pediu_mostra_o_rosto_e_a_surpresa_diz_em_que_perfil_ficou(casa, monkeypatch):
    access.enter_family()
    familia_e_sim(monkeypatch, "guarda uma surpresa para a Lara: anel", profiles.OWNER_ID)
    assert "perfil de Patrick" in casa.falas[-1] and access.familia() == "ligada"
    entra(profiles.OWNER_ID)
    assert [i["texto"] for i in familia.meus()] == ["Anel"]


def test_rosto_nao_reconhecido_continua_visita(casa, monkeypatch):
    _rosto(monkeypatch, None)
    access.enter_family()
    assert asyncio.run(palavra_jarvis.check_face_and_resume("lê minha agenda de amanhã")) is False
    assert access.familia() == "ligada"


def test_o_sim_da_limpeza_so_vale_para_quem_ouviu_a_pergunta(casa, monkeypatch):
    diz("adiciona leite na lista da casa")
    access.enter_family()
    familia_e_sim(monkeypatch, "limpa a lista da casa", profiles.OWNER_ID)
    assert "Posso apagar?" in casa.falas[-1] and confirm.pending() is None and confirm.guardada()["pid"] == profiles.OWNER_ID

    async def sim():
        session.busy = False
        await turns.handle_turn("sim", routine=False)
        await _fim_das_tarefas()

    _rosto(monkeypatch, "lara")
    asyncio.run(sim())
    assert casa.falas[-1] == palavra_jarvis.NAO_E_DE_QUEM_PEDIU and familia.itens()
    familia_e_sim(monkeypatch, "limpa a lista da casa", profiles.OWNER_ID, depois=["sim"])
    assert "1 item saiu" in casa.falas[-1] and not familia.itens()


def test_nao_cancela_sem_rosto_e_outro_pedido_derruba_a_pergunta(casa, monkeypatch):
    diz("adiciona leite na lista da casa")
    access.enter_family()
    r = familia_e_sim(monkeypatch, "limpa a lista da casa", profiles.OWNER_ID, depois=["não"])
    assert "Não mexi" in r["response"] and confirm.guardada() is None and familia.itens()
    familia_e_sim(monkeypatch, "limpa a lista da casa", profiles.OWNER_ID)
    pede("lê minha agenda de amanhã")
    assert confirm.guardada() is None


def test_previa_de_um_perfil_nao_serve_para_outro(casa):
    diz("adiciona leite na lista da casa")
    diz("limpa a lista da casa")
    acao = confirm.pending()
    entra("lara")
    session.pending_action = acao
    assert "não foi para você" in asyncio.run(confirm.answer("sim")) and familia.itens()


def test_o_que_mudou_ou_foi_feito_depois_da_previa_nao_e_apagado(casa):
    diz("adiciona leite, pão e café na lista da casa")
    diz("limpa a lista da casa")
    acao = confirm.pending()
    diz("troca leite por leite desnatado na lista da casa")
    diz("compramos o pão")
    session.pending_action = acao
    assert asyncio.run(confirm.answer("sim")) == "1 item saiu, senhor. 2 mudaram depois da pergunta e ficaram."
    assert [i["texto"] for i in familia.itens()] == ["Leite desnatado"] and len(familia.itens(com_feitos=True)) == 2


def test_pela_voz_o_sim_vale_so_para_os_itens_falados(casa, monkeypatch):
    diz("adiciona a1, b2, c3, d4, e5, f6 e g7 na lista da casa".replace("a1", "arroz").replace("b2", "feijão").replace("c3", "café")
        .replace("d4", "sal").replace("e5", "açúcar").replace("f6", "queijo").replace("g7", "uva"))
    assert "7 itens" in diz("limpa a lista da casa").speech  # escrito: a lista inteira está no cartão
    tok = palavra_jarvis.ORIGIN.set("ouvido")
    try:
        r = diz("limpa a lista da casa")
        assert "5 itens" in r.speech and "Os outros 2 eu pergunto depois" in r.speech and "Queijo" not in r.speech
        acao = confirm.pending()
    finally:
        palavra_jarvis.ORIGIN.reset(tok)
    session.pending_action = acao
    fala = asyncio.run(confirm.answer("sim"))
    assert "5 itens saíram" in fala and "Queijo e Uva. Posso apagar?" in fala and len(familia.itens()) == 2
    assert "2 itens saíram" in asyncio.run(confirm.answer("sim")) and not familia.itens()


def test_sair_do_modo_familia_pede_o_rosto(casa):
    access.enter_family()
    from modules import sentinel

    r = asyncio.run(sentinel.classify_and_answer("sai do modo família", access.effective_state()))
    assert r["requires_unlock"] and palavra_jarvis.adapt_locked_result("sai do modo família", r)["action"] == "face_now"


# ------------------------------------------------------------------ só meu
def test_so_meu_sai_da_casa_na_hora_e_fica_com_o_autor(casa):
    entra("lara")
    diz("adiciona vinho na lista da casa")
    assert "só no perfil" in diz("isso é só meu").speech
    assert not familia.itens() and [i["texto"] for i in familia.meus()] == ["Vinho"]
    assert not any(e.get("skill") == "familia_so_meu" for e in acoes.lista(dias=1))
    access.lock()
    entra(profiles.OWNER_ID)
    assert familia.meus() == [] and "Vinho" not in json.dumps(familia.para_tela())


def test_so_quem_pos_pode_guardar_para_si(casa):
    diz("adiciona vinho na lista da casa")
    entra("lara")
    diz("o que tem na lista da casa?")
    assert "Patrick" in diz("isso é só meu").speech and len(familia.itens()) == 1


def test_so_meu_sem_saber_quem_fala_esconde_e_pede_o_rosto(casa):
    access.enter_family()
    pede("adiciona vinho na lista")
    assert "saiu da casa" in pede("isso é só meu")["response"]
    assert not familia.itens() and familia.meus() == [] and "inho" not in json.dumps(familia.para_tela())
    assert palavra_jarvis.face_pending() == "isso é só meu"
    entra("lara")  # o rosto era o dela: o pedido é repetido no perfil dela
    assert "recuperar dizendo o nome" in diz("isso é só meu").speech
    assert [i["texto"] for i in familia.meus()] == ["Vinho"]
    # sem prova de quem pôs, o original continua recuperável: se era do Patrick, ele não o perdeu
    access.lock()
    entra(profiles.OWNER_ID)
    assert "Recuperado" in diz("recupera o vinho escondido").speech
    assert [i["texto"] for i in familia.meus()] == ["Vinho"]


def test_item_com_autor_so_sai_com_o_rosto_dele(casa, monkeypatch):
    diz("adiciona vinho na lista da casa")
    access.enter_family()
    assert "Patrick" in pede("o vinho é só meu")["response"]
    assert familia.itens() and palavra_jarvis.face_pending() == "isso é só meu"
    entra("lara")
    assert "Só quem pôs" in diz("isso é só meu").speech and familia.itens() and familia.meus() == []


def test_dois_itens_de_quem_nao_se_sabe_pergunta_qual(casa):
    access.enter_family()
    pede("adiciona vinho na lista")
    pede("adiciona sabão na lista")  # pode ter sido outra pessoa
    assert "Diga o nome" in pede("isso é só meu")["response"] and len(familia.itens()) == 2
    assert "saiu da casa" in pede("o vinho é só meu")["response"]
    assert [i["texto"] for i in familia.itens()] == ["Sabão"]


def test_o_foco_de_um_nao_e_trocado_pelo_do_outro(casa):
    diz("adiciona vinho na lista da casa")
    entra("lara")
    diz("adiciona sabão na lista da casa")
    entra(profiles.OWNER_ID)
    assert "só no perfil" in diz("isso é só meu").speech and [i["texto"] for i in familia.meus()] == ["Vinho"]


def test_escondido_sem_dono_so_some_depois_do_aviso(casa, monkeypatch):
    from core import watchers
    from skills import familia as sk

    avisos = []

    async def entrega(kind, texto, **k):
        avisos.append((kind, texto))
        return "tela"

    monkeypatch.setattr(watchers, "deliver_alert", entrega)
    access.enter_family()
    pede("adiciona vinho na lista")
    pede("isso é só meu")
    assert not asyncio.run(sk.avisar_uma_vez())  # ainda falta quase uma semana
    r = pede("tem item escondido?")["response"]
    assert "1 item" in r and "inho" not in r
    d = familia._load()
    d["sem_dono"][0]["escondido_em"] -= 8 * 86400
    familia._save(d)
    assert familia.escondidos()  # passou da semana (PC desligado), mas ninguém foi avisado
    assert asyncio.run(sk.avisar_uma_vez()) and not asyncio.run(sk.avisar_uma_vez())
    assert len(avisos) == 1 and avisos[0][0] == "familia" and "inho" not in avisos[0][1]
    d = familia._load()
    d["sem_dono"][0]["avisado_em"] -= 86401
    familia._save(d)
    assert familia.escondidos() == []


def test_a_copia_do_desfazer_nao_leva_o_que_foi_escondido(casa):
    access.enter_family()
    pede("adiciona vinho na lista")
    pede("isso é só meu")
    entra("lara")
    diz("adiciona leite na lista da casa")
    diz("compramos o leite")
    pasta = casa.dir / "perfis" / "lara"
    tudo = "".join(p.read_text(encoding="utf-8") for p in [pasta / "acoes.json", *(pasta / "acoes_desfazer").glob("*.json")])
    assert "eite" in tudo and "inho" not in tudo
    assert acoes.desfazer()[0] and [i["texto"] for i in familia.itens()] == ["Leite"]  # o feito voltou, uma vez só
    assert len(familia.itens(com_feitos=True)) == 1 and len(familia._load()["sem_dono"]) == 1


def test_o_que_vira_so_meu_sai_do_historico_e_das_copias_dos_outros(casa):
    diz("adiciona vinho na lista da casa")
    entra("lara")
    diz("adiciona leite na lista da casa")  # a cópia da Lara leva o vinho, que era da casa
    entra(profiles.OWNER_ID)
    diz("isso é só meu")
    for f in casa.dir.rglob("*.json"):
        if f.name == "acoes.json" or f.parent.name == "acoes_desfazer":
            assert "inho" not in f.read_text(encoding="utf-8"), f


# ------------------------------------------------------------------ surpresa
def test_surpresa_nao_vaza_para_quem_vai_receber(casa):
    r = pede("guarda uma surpresa para a Lara: anel no jantar de sábado")
    assert "anel" not in r["response"].lower()
    assert "anel" not in json.dumps(session.history[-1:]).lower()
    diz("adiciona leite na lista da casa")

    def espia():
        ditos = [diz(f) for f in ("tem alguma surpresa para mim?", "o que é só meu?", "o que a gente combinou?", "o que tem na lista da casa?")]
        tudo = json.dumps([[d.speech, d.cards] for d in ditos] + [familia.para_tela(), hud.montar(), hud.em_palavras(hud.montar()),
                          [str(x) for x in memory_index.search("anel")], [str(x) for x in atencao.retidos()], session.history], ensure_ascii=False)
        assert "anel" not in tudo.lower() and "jantar" not in tudo.lower()
        return ditos[0].speech

    access.lock()
    entra("lara")
    dela = espia()
    access.lock()
    access.enter_family()
    for frase in ("tem alguma surpresa para mim?", "o que é só meu?", "mostra as minhas surpresas"):
        assert "anel" not in pede(frase)["response"].lower()
    assert familia.meus() == [] and "anel" not in json.dumps(hud.montar()).lower()
    entra(profiles.OWNER_ID)
    assert diz("tem alguma surpresa para mim?").speech == dela  # a resposta não muda: nem o "tem" escapa
    meu = diz("o que é só meu?")
    assert "anel" not in meu.speech.lower() and "Anel" in json.dumps(meu.cards)


def test_surpresa_dita_no_modo_familia_nao_e_repetida_na_tela(casa):
    access.enter_family()
    r = pede("guarda uma surpresa para o Patrick: relógio")
    assert r["response"] == palavra_jarvis.FAMILY_PERSONAL_REPLY
    assert "relógio" not in json.dumps(casa.telas, ensure_ascii=False)
    assert not (casa.dir / "so_meu.json").exists()


def test_o_ouvido_nao_escreve_o_pedido_no_registro():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    import voice_listener

    assert voice_listener._para_o_log("a gente combinou senha do banco 48213377") == "(7 palavras)"
    assert voice_listener._para_o_log("guarda") == "(1 palavra)"
    fonte = Path(voice_listener.__file__).read_text(encoding="utf-8")
    for linha in fonte.splitlines():  # nenhum registro novo pode levar o texto
        if "log." in linha and any(v in linha for v in ("command)", "text)", 'res.get("text"')):
            assert "_para_o_log(" in linha, linha


# ------------------------------------------------------------------ HUD
def test_hud_da_familia_so_tem_o_que_e_da_casa(casa, monkeypatch):
    monkeypatch.setattr(hud, "contexto", lambda: ("livre", False))
    monkeypatch.setattr(hud, "_dado", lambda n: {"compromisso": {"titulo": "Médico", "em": 9e9}, "clima": {"temp": 25, "texto": "sol"},
                                                 "musica": {"titulo": "X", "artista": "Y"}}.get(n))
    monkeypatch.setattr(atencao, "retidos", lambda: [{"id": "1", "cat": "conta", "ts": 9e9, "vence": 9e9}])
    diz("adiciona leite na lista da casa")
    diz("a gente combinou pizza no sábado")
    access.enter_family()
    d = hud.montar()
    assert [b["tipo"] for b in d["blocos"]] == ["clima", "casa"]
    assert "Médico" not in json.dumps(d, ensure_ascii=False) and "Compromisso" not in json.dumps(d)
    assert hud.em_palavras(d)[1:] == ["1 na lista da casa", "Pizza no sábado, sábado, 26/12"]
