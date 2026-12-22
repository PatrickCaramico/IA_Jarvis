"""V9.6.2: Missões do JARVIS (fase 1): planejador, executor, "sim" nos passos críticos, cancelar, limite de passos,
retomada depois de reiniciar, receitas e as frases que acionam (ou NÃO acionam) as skills de missão.

A IA é trocada por uma resposta falsa (llm_orchestrator.ask_text) e as Skills por falsas (registry.register).
"""
import asyncio
import json
import time

import pytest

from core import confirm, session
from core.missions import planner, recipes, runner, state
from core.skills import Permission, SkillResult, base, executor, registry, router
from core.skills.base import SkillContext, build_skill
from modules import access
from services import llm_orchestrator

MISSION_SKILLS = ("iniciar_missao", "status_da_missao", "cancelar_missao", "pausar_missao", "retomar_missao")


@pytest.fixture
def mission(monkeypatch):
    """Catálogo com Skills falsas + as skills de controle reais; fala e tela gravadas em listas."""
    import skills.missoes  # noqa: F401 - garante as skills de controle no histórico do decorador

    registry.reset_for_tests()
    for name in MISSION_SKILLS:
        registry.register(next(s for s in reversed(base._history) if s.name == name))
    access.reset_for_tests(access.UNLOCKED)
    session.pending_action = None
    session.busy = False
    runner.reset_for_tests()
    said, screens = [], []

    async def fake_say(text):
        said.append(text)

    async def fake_broadcast(m):
        screens.append(runner.view(m))

    monkeypatch.setattr(runner, "_say", fake_say)
    monkeypatch.setattr(runner, "_broadcast", fake_broadcast)
    calls: list = []
    yield {"said": said, "screens": screens, "calls": calls}
    runner.reset_for_tests()
    registry.reset_for_tests()
    session.pending_action = None
    access.reset_for_tests(access.LOCKED)


def _add(fn, **options):
    options.setdefault("name", fn.__name__)
    options.setdefault("description", "Skill de teste.")
    registry.register(build_skill(fn, **options))


def _fakes(calls):
    async def consulta(ctx, assunto: str = ""):
        calls.append(("consulta", assunto))
        return SkillResult(speech=f"Resumo de {assunto or 'hoje'}.")

    async def acao(ctx, alvo: str):
        calls.append(("acao", alvo))
        return SkillResult(speech=f"{alvo} feito.")

    async def quebra(ctx):
        calls.append(("quebra",))
        raise RuntimeError("falha de propósito")

    async def critica(ctx, alvo: str):
        calls.append(("critica", alvo))
        return SkillResult(speech=f"{alvo} apagado.")

    async def demorada(ctx):
        calls.append(("demorada",))
        await asyncio.sleep(30)
        return SkillResult(speech="Nunca chega aqui.")

    async def envia(ctx, texto: str = ""):
        calls.append(("envia", texto))
        return SkillResult(speech="Enviado.")

    _add(consulta, permission=Permission.READ, params={"type": "object", "properties": {"assunto": {"type": "string"}}})
    _add(acao, permission=Permission.ACTION, params={"type": "object", "required": ["alvo"], "properties": {
        "alvo": {"type": "string", "enum": ["luz", "janela", "musica"]}}})
    _add(quebra, permission=Permission.ACTION)
    _add(critica, permission=Permission.CRITICAL, params={"type": "object", "required": ["alvo"],
                                                          "properties": {"alvo": {"type": "string"}}})
    _add(demorada, permission=Permission.ACTION, timeout=60)
    _add(envia, permission=Permission.ACTION, params={"type": "object", "properties": {"texto": {"type": "string"}}})


def _ai(monkeypatch, answer):
    seen = []

    def fake_ask(prompt, web=False, max_tokens=None):
        seen.append(prompt)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)

    monkeypatch.setattr(llm_orchestrator, "ask_text", fake_ask)
    return seen


async def _start(goal="faz as coisas"):
    ctx = SkillContext(message=goal, norm=goal, origin="voice")
    res = await executor.execute("iniciar_missao", {"objetivo": goal}, ctx)
    return res


async def _wait_task():
    for _ in range(200):
        task = runner._task
        if task is None or task.done():
            return
        await asyncio.sleep(0.01)


# ------------------------------------------------------------------ planejador
def test_plano_valido_vem_da_ia_com_o_catalogo(mission, monkeypatch):
    _fakes(mission["calls"])
    seen = _ai(monkeypatch, "```json\n" + json.dumps({"titulo": "Arrumar", "passos": [
        {"skill": "consulta", "args": {"assunto": "agenda"}, "porque": "Saber o dia."},
        {"skill": "acao", "args": {"alvo": "luz"}, "porque": "Acender.",
         "alternativa": {"skill": "acao", "args": {"alvo": "janela"}}, "opcional": True}]}) + "\n```")
    plan = asyncio.run(planner.make_plan("arruma tudo"))
    assert plan.ok and plan.titulo == "Arrumar" and plan.origem == "ia"
    assert [s["skill"] for s in plan.passos] == ["consulta", "acao"]
    assert plan.passos[1]["alternativa"] == {"skill": "acao", "args": {"alvo": "janela"}}
    assert plan.passos[1]["opcional"] is True and plan.passos[0]["porque"] == "Saber o dia."
    # a IA recebeu o catálogo (com o schema) e não recebeu as skills de controle da missão
    assert '"nome":"acao"' in seen[0] and '"enum":["luz","janela","musica"]' in seen[0]
    assert "iniciar_missao" not in seen[0] and "arruma tudo" in seen[0]


def test_plano_invalido_descarta_passos_e_nunca_roda_comando_solto(mission, monkeypatch):
    _fakes(mission["calls"])
    raw = {"passos": [
        {"skill": "formatar_disco", "args": {}},  # não existe
        {"skill": "acao", "args": {"alvo": "porta"}},  # fora do enum
        {"skill": "acao", "args": {"alvo": "luz", "comando": "del C:\\"}},  # parâmetro que a skill não tem
        {"skill": "acao", "args": {}},  # faltou o obrigatório
        "powershell Remove-Item",  # nem é um passo
        {"skill": "iniciar_missao", "args": {"objetivo": "outra"}},  # missão dentro de missão
        {"skill": "consulta", "args": {"assunto": "clima", "uma_vez": True}},  # o único válido (sem o uma_vez)
    ]}
    plan = planner.validate(raw)
    assert [s["skill"] for s in plan.passos] == ["consulta"]
    assert plan.passos[0]["args"] == {"assunto": "clima"}
    assert len(plan.descartados) == 6
    # resposta sem JSON (ou só passos inválidos): sem plano, nada roda e a voz diz isso
    _ai(monkeypatch, "Claro! Vou formatar o disco agora.")
    res = asyncio.run(_start("formata o disco"))
    assert not res.ok and "Nada foi feito" in res.speech
    assert mission["calls"] == [] and runner.active() is None


def test_limite_de_doze_passos(mission, monkeypatch):
    _fakes(mission["calls"])
    _ai(monkeypatch, {"titulo": "Longa", "passos": [{"skill": "consulta", "args": {"assunto": str(i)}}
                                                    for i in range(15)]})
    plan = asyncio.run(planner.make_plan("faz quinze coisas"))
    assert len(plan.passos) == planner.MAX_STEPS == 12 and plan.cortados == 3

    async def scenario():
        res = await _start("faz quinze coisas")
        await _wait_task()
        return res

    res = asyncio.run(scenario())
    assert "fiquei com os 12 primeiros" in res.speech
    assert len([c for c in mission["calls"] if c[0] == "consulta"]) == 12


# ------------------------------------------------------------------ execução
def test_execucao_feliz_com_progresso_e_relatorio(mission, monkeypatch):
    _fakes(mission["calls"])
    _ai(monkeypatch, {"titulo": "Manhã", "passos": [
        {"skill": "consulta", "args": {"assunto": "e-mails"}, "porque": "Ver a caixa."},
        {"skill": "acao", "args": {"alvo": "musica"}, "porque": "Tocar música."},
        {"skill": "envia", "args": {"texto": recipes.PREVIOUS}, "porque": "Mandar pro celular."}]})

    async def scenario():
        res = await _start("prepara minha manhã")
        await _wait_task()
        return res

    res = asyncio.run(scenario())
    assert res.ok and res.speech == "Missão Manhã: 3 passos. Começando, senhor."
    assert mission["calls"] == [("consulta", "e-mails"), ("acao", "musica"), ("envia", "musica feito.")]
    last = state.last_finished()
    assert last["status"] == state.DONE and all(s["status"] == state.S_OK for s in last["passos"])
    assert mission["said"] == ["Resumo de e-mails.", "Missão Manhã concluída, senhor: os 3 passos deram certo."]
    # a tela viu o progresso ao vivo: passo rodando antes de ficar ok, com o selo de cada um
    seen = [(v["passos"][0]["status"], v["status"]) for v in mission["screens"]]
    assert (state.S_RUNNING, state.RUNNING) in seen and mission["screens"][-1]["feitos"] == 3
    assert [p["permissao"] for p in mission["screens"][-1]["passos"]] == ["read", "action", "action"]
    assert state.current() is None and runner.active() is None


def test_falha_tenta_a_alternativa_uma_vez(mission, monkeypatch):
    _fakes(mission["calls"])
    _ai(monkeypatch, {"titulo": "Teimosa", "passos": [
        {"skill": "quebra", "args": {}, "alternativa": {"skill": "acao", "args": {"alvo": "luz"}}},
        {"skill": "consulta", "args": {}}]})

    async def scenario():
        await _start()
        await _wait_task()

    asyncio.run(scenario())
    assert mission["calls"] == [("quebra",), ("acao", "luz"), ("consulta", "")]
    last = state.last_finished()
    assert last["status"] == state.DONE and last["passos"][0]["via_alternativa"] is True


def test_falha_sem_saida_para_e_diz_o_que_fez_e_o_que_faltou(mission, monkeypatch):
    _fakes(mission["calls"])
    _ai(monkeypatch, {"titulo": "Quebrada", "passos": [
        {"skill": "consulta", "args": {}},
        {"skill": "quebra", "args": {}, "alternativa": {"skill": "quebra", "args": {}}},
        {"skill": "acao", "args": {"alvo": "luz"}},
        {"skill": "acao", "args": {"alvo": "janela"}}]})

    async def scenario():
        await _start()
        await _wait_task()

    asyncio.run(scenario())
    assert mission["calls"] == [("consulta", ""), ("quebra",), ("quebra",)]  # a alternativa só uma vez
    last = state.last_finished()
    assert last["status"] == state.FAILED
    report = mission["said"][-1]
    assert report.startswith("Missão Quebrada interrompida, senhor: 1 de 4 passos deram certo. O passo 2")
    assert "nem pelo caminho alternativo" in report and "2 passos ficaram sem fazer" in report
    # um passo opcional que falha não para a missão
    mission["calls"].clear()
    _ai(monkeypatch, {"titulo": "Opcional", "passos": [
        {"skill": "quebra", "args": {}, "opcional": True}, {"skill": "acao", "args": {"alvo": "luz"}}]})
    asyncio.run(scenario())
    assert state.last_finished()["status"] == state.DONE
    assert "1 de 2 passos deram certo" in mission["said"][-1]


def test_passo_critico_espera_o_sim(mission, monkeypatch):
    _fakes(mission["calls"])
    _ai(monkeypatch, {"titulo": "Limpeza", "passos": [
        {"skill": "consulta", "args": {}}, {"skill": "critica", "args": {"alvo": "temporarios"}},
        {"skill": "acao", "args": {"alvo": "luz"}}]})

    async def scenario():
        await _start()
        await _wait_task()
        waiting = runner.active()
        assert waiting["status"] == state.WAITING and waiting["passos"][1]["status"] == state.S_WAITING
        assert ("critica", "temporarios") not in mission["calls"]  # nada crítico rodou sem o "sim"
        assert confirm.pending()["kind"] == "mission"
        assert state.current()["status"] == state.WAITING  # gravado: sobrevive a um reinício
        reply = await confirm.answer("sim")
        await _wait_task()
        return reply

    reply = asyncio.run(scenario())
    assert reply.startswith("Certo, senhor. Seguindo com a missão")
    assert mission["calls"] == [("consulta", ""), ("critica", "temporarios"), ("acao", "luz")]
    assert state.last_finished()["status"] == state.DONE
    assert any(t.startswith("Passo 2 da missão: Confirma") for t in mission["said"])


def test_nao_no_passo_critico_para_a_missao(mission, monkeypatch):
    _fakes(mission["calls"])
    _ai(monkeypatch, {"titulo": "Limpeza", "passos": [
        {"skill": "critica", "args": {"alvo": "fotos"}}, {"skill": "acao", "args": {"alvo": "luz"}}]})

    async def scenario():
        await _start()
        await _wait_task()
        return await confirm.answer("nao")

    reply = asyncio.run(scenario())
    assert "Parei a missão Limpeza" in reply and "Fiz 0 de 2 passos" in reply
    assert mission["calls"] == [] and state.last_finished()["status"] == state.CANCELED


def test_cancelar_a_missao_para_na_hora(mission, monkeypatch):
    _fakes(mission["calls"])
    _ai(monkeypatch, {"titulo": "Lenta", "passos": [
        {"skill": "consulta", "args": {}}, {"skill": "demorada", "args": {}}, {"skill": "acao", "args": {"alvo": "luz"}}]})

    async def scenario():
        await _start()
        for _ in range(100):
            if ("demorada",) in mission["calls"]:
                break
            await asyncio.sleep(0.01)
        task = runner._task
        started = time.monotonic()
        res = await router.try_fast_path("Jarvis, cancela a missão")
        await asyncio.sleep(0)
        return res, task, time.monotonic() - started

    res, task, took = asyncio.run(scenario())
    assert took < 2 and task.done()
    assert res.speech == "Missão Lenta cancelada, senhor. Fiz 1 de 3 passos; os outros ficaram de fora."
    last = state.last_finished()
    assert last["status"] == state.CANCELED and last["passos"][1]["status"] == state.S_INTERRUPTED
    assert ("acao", "luz") not in mission["calls"]
    assert asyncio.run(runner.cancel()) == "Não há nenhuma missão em andamento, senhor."


def test_pausar_e_continuar(mission, monkeypatch):
    _fakes(mission["calls"])
    gate = {}

    async def segura(ctx):  # V9.6.2: o passo 1 só termina quando o teste soltar (sem corrida com a pausa)
        mission["calls"].append(("segura",))
        await gate["ev"].wait()
        return SkillResult(speech="Segurei.")

    _add(segura, permission=Permission.ACTION, timeout=30)
    _ai(monkeypatch, {"titulo": "Pausável", "passos": [
        {"skill": "segura", "args": {}}, {"skill": "acao", "args": {"alvo": "luz"}}]})

    async def scenario():
        gate["ev"] = asyncio.Event()
        await _start()
        for _ in range(200):  # espera o passo 1 começar
            if ("segura",) in mission["calls"]:
                break
            await asyncio.sleep(0.01)
        paused = await runner.pause()  # pausa no meio do passo 1
        gate["ev"].set()
        await _wait_task()
        mid = (runner.active()["status"], list(mission["calls"]))
        resumed = await runner.resume()
        await _wait_task()
        return paused, mid, resumed

    paused, mid, resumed = asyncio.run(scenario())
    assert paused.startswith("Missão pausada")
    assert mid == (state.PAUSED, [("segura",)])  # o passo atual terminou e o seguinte esperou
    assert resumed == "Continuando a missão Pausável do passo 2, acao, senhor."
    assert mission["calls"] == [("segura",), ("acao", "luz")]
    assert state.last_finished()["status"] == state.DONE


def test_uma_missao_por_vez(mission, monkeypatch):
    _fakes(mission["calls"])
    _ai(monkeypatch, {"titulo": "Lenta", "passos": [{"skill": "demorada", "args": {}}]})

    async def scenario():
        await _start()
        second = await _start("outra coisa")
        await runner.cancel()
        return second

    second = asyncio.run(scenario())
    assert not second.ok and "Já há uma missão em andamento, Lenta" in second.speech


# ------------------------------------------------------------------ reinício
def _saved_mission(steps, status=state.RUNNING, age_s=60):
    return {"id": "abc123", "titulo": "Retomada", "objetivo": "teste", "receita": "", "status": status,
            "inicio": "2026-12-02T10:00:00", "inicio_ts": time.time() - age_s, "fim": "", "usuario": "",
            "aparelho": None, "remoto": False, "ultima_fala": "", "relatorio": "",
            "passos": [{"skill": s, "args": a, "titulo": s, "permissao": p, "status": st, "nota": ""}
                       for s, a, p, st in steps]}


def test_retomada_depois_de_reiniciar(mission, monkeypatch):
    _fakes(mission["calls"])
    # caiu no meio de uma CONSULTA: refazer não tem efeito colateral, então retoma sozinho
    state.save(_saved_mission([("acao", {"alvo": "luz"}, "action", state.S_OK),
                               ("consulta", {"assunto": "x"}, "read", state.S_RUNNING),
                               ("acao", {"alvo": "janela"}, "action", state.S_PENDING)]))
    runner.reset_for_tests()

    async def scenario():
        text = await runner.recover()
        await _wait_task()
        return text

    text = asyncio.run(scenario())
    assert text == "Senhor, reiniciei no meio da missão Retomada e já retomei do passo 2."
    assert mission["calls"] == [("consulta", "x"), ("acao", "janela")]  # o passo 1 (já feito) não repetiu
    assert state.last_finished()["status"] == state.DONE


def test_reinicio_no_meio_de_uma_acao_avisa_e_nao_repete(mission, monkeypatch):
    _fakes(mission["calls"])
    state.save(_saved_mission([("acao", {"alvo": "luz"}, "action", state.S_RUNNING),
                               ("acao", {"alvo": "janela"}, "action", state.S_PENDING)]))
    runner.reset_for_tests()
    text = asyncio.run(runner.recover())
    assert "reiniciei no meio da missão Retomada, no passo 1" in text and "Não repeti" in text
    assert mission["calls"] == [] and state.current()["status"] == state.STOPPED

    async def go_on():
        reply = await runner.resume()  # o usuário manda continuar: aí sim refaz o passo interrompido
        await _wait_task()
        return reply

    assert asyncio.run(go_on()).startswith("Continuando a missão Retomada do passo 1")
    assert mission["calls"] == [("acao", "luz"), ("acao", "janela")]


def test_reinicio_depois_de_duas_horas_avisa_que_parou(mission):
    _fakes(mission["calls"])
    state.save(_saved_mission([("consulta", {}, "read", state.S_PENDING)], age_s=runner.MAX_DURATION_S + 5))
    runner.reset_for_tests()
    text = asyncio.run(runner.recover())
    assert "passou do limite de duas horas" in text
    assert mission["calls"] == [] and state.last_finished()["status"] == state.FAILED
    assert asyncio.run(runner.recover()) is None  # nada mais para retomar


def test_estado_nao_usa_o_arquivo_das_missoes_do_desk():
    from modules import desk_missions

    assert state._PATH.name == "missoes_jarvis.json" != desk_missions._PATH.name


# ------------------------------------------------------------------ receitas e frases (skills reais)
def test_receitas_usam_skills_e_parametros_que_existem(real_skills):
    assert {"ligar_modo_torcedor", "lembrete_do_jogo", "tocar_playlist", "resumo_dos_emails"} <= set(real_skills)
    for name in recipes.RECIPES:
        built = recipes.build(name, {"tema": "carros elétricos"})
        plan = planner.validate({k: v for k, v in built.items() if k != "receita"})
        assert plan.descartados == [], (name, plan.descartados)
        assert len(plan.passos) == len(recipes.RECIPES[name]["passos"])
    assert recipes.build("pesquisa_no_celular", {}) is None  # sem o tema não monta
    # as skills de controle e os passos próprios nunca ficam fora do catálogo das missões… nem dentro dele
    names = {s.name for s in planner.plannable()}
    assert "tocar_playlist" in names and "deep_brief" in names and not (names & set(MISSION_SKILLS))


def test_sem_ia_a_receita_ainda_vale(real_skills, monkeypatch):
    _ai(monkeypatch, RuntimeError("IA fora do ar"))
    plan = asyncio.run(planner.make_plan("me deixa pronto para trabalhar", "me deixa pronto para trabalhar"))
    assert plan.origem == "receita" and plan.receita == "pronto_para_trabalhar"
    assert [s["skill"] for s in plan.passos] == ["abrir_workspace", "organizar_janelas", "tocar_playlist",
                                                 "resumo_dos_emails"]
    # a IA também pode responder só com o nome da receita
    _ai(monkeypatch, {"receita": "pesquisa_no_celular", "params": {"tema": "energia solar"}})
    plan = asyncio.run(planner.make_plan("pesquisa energia solar e manda pro celular"))
    assert [s["skill"] for s in plan.passos] == ["deep_brief", "manda_pro_celular"]
    assert plan.passos[0]["args"] == {"tema": "energia solar"}
    assert plan.passos[1]["args"]["texto"] == recipes.PREVIOUS


@pytest.mark.parametrize("phrase, name", [
    ("noite de jogo", "iniciar_missao"),
    ("Jarvis, me deixa pronto para trabalhar", "iniciar_missao"),
    ("prepara o pc para trabalhar", "iniciar_missao"),
    ("pesquisa sobre carros elétricos e manda o resumo pro celular", "iniciar_missao"),
    ("inicia a missão de organizar meu dia", "iniciar_missao"),
    ("missão: preparar a noite de jogo", "iniciar_missao"),
    ("como está a missão?", "status_da_missao"),
    ("status da missão", "status_da_missao"),
    ("Jarvis, cancela a missão", "cancelar_missao"),
    ("pausa a missão", "pausar_missao"),
    ("continua a missão", "retomar_missao"),
])
def test_frases_acionam_as_skills_de_missao(real_skills, phrase, name):
    norm = router._norm(phrase)
    hit = registry.match(norm, phrase)
    assert hit is not None and hit[0].name == name


def test_objetivo_vai_com_as_palavras_do_usuario(real_skills):
    phrase = "Inicia a missão de organizar a reunião de amanhã"
    sk, args = registry.match(router._norm(phrase), phrase)
    assert sk.name == "iniciar_missao" and args == {"objetivo": "organizar a reunião de amanhã"}


@pytest.mark.parametrize("phrase", ["modo torcedor", "modo trabalho", "quais são minhas missões",
                                    "manda isso pro celular", "faz um dossiê sobre carros elétricos",
                                    "toca a playlist de foco", "quero trabalhar menos"])
def test_frases_que_nao_sao_missao(real_skills, phrase):
    hit = registry.match(router._norm(phrase), phrase)
    assert hit is None or hit[0].name not in MISSION_SKILLS


def test_passos_proprios_nao_entram_na_conversa_comum(real_skills):
    for name in ("ligar_modo_torcedor", "lembrete_do_jogo", "tocar_playlist", "resumo_dos_emails"):
        sk = registry.get(name)
        assert sk.llm is False and not sk.triggers and sk.parse is None
    assert registry.get("resumo_dos_emails").permission is Permission.READ


def test_manda_pro_celular_aceita_o_texto_da_missao(real_skills, monkeypatch):
    from core import runtime
    from skills import manda_celular

    sent = []
    monkeypatch.setattr(manda_celular, "_has_phone", lambda: True)
    monkeypatch.setattr(runtime, "notify", lambda kind, title, body, **k: sent.append((kind, title, body)) or {})
    res = asyncio.run(executor.execute("manda_pro_celular", {"texto": "**Resumo** do dossiê.", "titulo": "Dossiê: sol"},
                                       SkillContext(origin="mission", depth=1)))
    assert res.ok and res.speech == "Enviado para o seu celular, senhor."
    assert sent == [("handoff", "Dossiê: sol", "Resumo do dossiê.")]


def test_resumo_dos_emails_sem_conexao_e_honesto(real_skills, monkeypatch):
    from modules import email_triage

    monkeypatch.setattr(email_triage, "triage", lambda: {"connected": False})
    res = asyncio.run(executor.execute("resumo_dos_emails", {}, SkillContext(origin="mission", depth=1)))
    assert not res.ok and res.speech == "O e-mail ainda não está conectado, senhor."
    monkeypatch.setattr(email_triage, "triage", lambda: {"connected": True, "received": 4, "to_act": 1,
                                                          "items": [{"sender": "Banco", "summary": "Fatura"}]})
    res = asyncio.run(executor.execute("resumo_dos_emails", {}, SkillContext(origin="mission", depth=1)))
    assert res.ok and "Chegaram 4 e-mails" in res.speech and res.cards[0]["data"]["rows"][0]["label"] == "Banco"


def test_tocar_playlist_nao_diz_que_tocou_sem_achar(real_skills, monkeypatch):
    from modules import spotify

    monkeypatch.setattr(spotify, "search_and_play", lambda q, playlist=False: f"Não encontrei playlist com o nome '{q}'.")
    res = asyncio.run(executor.execute("tocar_playlist", {"busca": "foco"}, SkillContext(origin="mission", depth=1)))
    assert not res.ok and "Não encontrei" in res.speech
