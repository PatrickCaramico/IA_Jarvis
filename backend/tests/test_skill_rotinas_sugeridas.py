"""V9.6.3: rotinas sugeridas (padrão em dias diferentes, recusa lembrada) e prévia antes de agir (conjunto exato, histórico)."""
import asyncio
from datetime import datetime, timedelta

import pytest

from core import confirm, runtime, session, speech
from core.skills import registry, router
from modules import acoes, atencao, focus, prefs, protocols, rotina_previa, routine, system_control, tools
from modules import rotinas_sugeridas as sug
from skills import rotinas
from skills import rotinas_sugeridas as sk

AGORA = datetime.now().replace(microsecond=0)


@pytest.fixture(autouse=True)
def pc(real_skills, monkeypatch):
    out = {"feito": [], "tela": [], "voz": [], "volume": 50}

    async def fake_tools(frase, *_a):
        out["feito"].append(frase)
        return "Não consegui abrir." if "quebrado" in frase else "Abrindo, senhor."

    async def bc(msg):
        out["tela"].append(msg)
        return 1

    async def say(text, forcar=False):
        out["voz"].append(text)
        return True

    async def nenhum(_m):
        return None

    from modules import agents

    monkeypatch.setattr(tools, "run", fake_tools)
    monkeypatch.setattr(agents, "handle", nenhum)
    monkeypatch.setattr(runtime.manager, "broadcast", bc)
    monkeypatch.setattr(speech, "say_quietly", say)
    monkeypatch.setattr(system_control, "_set_volume", lambda v: out.update(volume=v))
    monkeypatch.setattr(protocols, "_volume", lambda: out["volume"])
    monkeypatch.setattr(session, "busy", False)
    monkeypatch.setattr(session, "pending_action", None)
    sk._ultima["chaves"] = []  # noqa: SLF001
    return out


def pedir(frase):
    return asyncio.run(router.try_fast_path(frase))


def sim(frase="sim"):
    return asyncio.run(confirm.answer(frase))


def entrada(frase, quando, **mais):
    return {"id": frase + str(quando), "em": quando.isoformat(), "titulo": frase, "nivel": "acao", "resultado": "sucesso",
            "porque": "pedido seu", "frase": frase, "skill": "", "arquivos": [], **mais}


def historico(dias, frases=("abre o OBS", "abre o Bloco", "volume em 30"), **mais):
    """Os mesmos pedidos, juntos, em cada um destes dias atrás."""
    lista = [entrada(f, AGORA.replace(hour=0, minute=10) - timedelta(days=d) + timedelta(minutes=i), **mais)
             for d in dias for i, f in enumerate(frases)]
    acoes._save(sorted([*acoes._load(), *lista], key=lambda e: e["em"]))  # noqa: SLF001
    return lista


def salva(nome="estudo", steps=None, **mais):
    protos = rotinas._protos()  # noqa: SLF001
    protos[nome] = {"label": nome.capitalize(), "steps": steps or [{"action": "open", "value": "bloco"}, {"action": "volume", "value": 20}], **mais}
    assert rotinas._save_protos(protos) is None  # noqa: SLF001


# ------------------------------------------------------------------ detecção
def test_padrao_de_um_dia_so_nao_vira_sugestao():
    historico([1, 1, 1, 1])
    assert sug.padroes() == [] and "Ainda não vi um padrão" in pedir("que rotinas você sugere?").speech
    historico([2])
    assert sug.padroes() == []
    historico([3])
    p = sug.padroes()
    assert len(p) == 1 and p[0]["dias"] == 3 and [s["value"] for s in p[0]["passos"]] == ["abre o OBS", "abre o Bloco", 30]


def test_acha_o_que_ha_em_comum_e_ignora_o_jeito_de_falar():
    historico([1], ("Jarvis, abre o OBS", "abra o Bloco por favor", "abre o Discord"))
    historico([2], ("abrir OBS", "volume em 30", "abre o Bloco"))
    historico([3], ("abre o Bloco", "abre OBS"))
    p = sug.padroes()
    assert len(p) == 1 and p[0]["dias"] == 3 and {c.split(":")[1] for c in p[0]["chaves"]} == {"abrir obs", "abrir bloco"}


def test_longe_um_do_outro_nao_e_junto():
    for d in (1, 2, 3):
        base = AGORA.replace(hour=1, minute=0) - timedelta(days=d)
        acoes._save([*acoes._load(), entrada("abre o OBS", base), entrada("abre o Bloco", base + timedelta(hours=2))])  # noqa: SLF001
    assert sug.padroes() == []


@pytest.mark.parametrize("mais", [{"porque": "rotina Estudo"}, {"porque": "regra: me avisa quando"}, {"resultado": "falha"},
                                  {"nivel": "leitura"}, {"nivel": "externa"}, {"desfeito": True}, {"arquivos": ["listas.json"]},
                                  {"skill": "apagar_rotina"}])
def test_so_entram_pedidos_do_senhor_que_deram_certo(mais):
    historico([1, 2, 3], **mais)
    assert sug.padroes() == []


def test_o_que_ja_e_rotina_nao_e_sugerido():
    historico([1, 2, 3])
    salva("gravar", [{"action": "open", "value": "OBS"}, {"action": "command", "value": "abre o bloco"}, {"action": "volume", "value": 30}])
    assert sug.padroes() == []


# ------------------------------------------------------------------ recusa
def test_recusar_e_lembrado_e_a_segunda_vez_e_para_sempre():
    historico([1, 2, 3])
    r = pedir("que rotinas você sugere?")
    assert "3 dias" in r.speech and r.pending and "Salvo assim" in r.speech
    assert "por 30 dias" in sim("não".replace("ã", "a"))
    assert sug.padroes() == [] and prefs.get_all().get("protocols") in (None, {})
    depois = AGORA + timedelta(days=31)
    assert sug.padroes(acoes._load(), depois) != []  # noqa: SLF001
    assert "Não sugiro mais" in sug.recusar(sug.padroes(acoes._load(), depois)[0]["chaves"], agora=depois)  # noqa: SLF001
    assert sug.padroes(acoes._load(), depois + timedelta(days=400)) == []  # noqa: SLF001


def test_recusa_vale_para_o_parecido_e_nao_guarda_a_frase():
    sug.recusar(["command:abrir obs", "command:abrir bloco", "volume:30"], sempre=True)
    historico([1, 2, 3], ("abre o OBS", "abre o Bloco"))
    assert sug.padroes() == [] and "obs" not in sug._PATH.read_text(encoding="utf-8")  # noqa: SLF001


@pytest.mark.parametrize("pendente", [True, False])
def test_nao_sugere_mais_isso(pendente):
    historico([1, 2, 3])
    pedir("que rotinas você sugere?")
    if pendente:
        assert "Não sugiro mais" in sim("nao sugere mais isso")
    else:
        session.pending_action = None
        assert "Não sugiro mais" in pedir("não sugere mais isso").speech
    assert sug._load()["recusas"][0]["sempre"]  # noqa: SLF001


def test_a_sugestao_por_horario_tem_a_mesma_memoria():
    t = datetime(2026, 12, 1, 9, 0, tzinfo=routine.SP_TZ)
    for d in (1, 2, 3):
        routine.record("open:obs", "OBS", "open", "obs", now=t - timedelta(days=d))
    assert routine.due_suggestion(t)
    routine.dismiss("open:obs", now=t)
    assert routine.due_suggestion(t + timedelta(days=1)) is None
    routine.dismiss("open:obs", now=t)
    assert "open:obs" in routine.summary(t)["muted"]


# ------------------------------------------------------------------ aviso
def rodada(agora=None):
    async def go():
        r = await sk.rodada(agora)
        # espera a pergunta terminar (voz + registro em thread); um tempo fixo falhava com o CI carregado
        while outras := asyncio.all_tasks() - {asyncio.current_task()}:
            await asyncio.wait_for(asyncio.gather(*outras), 10)
        return r
    return asyncio.run(go())


def test_sugere_com_o_senhor_livre_uma_vez(pc):
    prefs.update(aviso_falado_minutos=0)  # o relógio do teste anda 8 dias, o de verdade não
    historico([1, 2, 3])
    assert rodada() == "falar" and "3 dias" in pc["voz"][0] and "abre o OBS" in pc["voz"][0]
    session.pending_action = None
    assert rodada() == "" and rodada(AGORA + timedelta(days=2)) == "" and len(pc["voz"]) == 1
    assert rodada(AGORA + timedelta(days=8)) != ""


@pytest.mark.parametrize("ctx", ["foco", "estudio", "jogo", "noite", "silencio", "fora"])
def test_nunca_no_meio_do_foco_ou_da_gravacao(monkeypatch, pc, ctx):
    historico([1, 2, 3])
    monkeypatch.setattr(atencao, "contexto", lambda: ctx)
    assert rodada() == "" and pc["voz"] == [] and confirm.pending() is None and sug._load()["sugeridas"] == []  # noqa: SLF001


@pytest.mark.parametrize("ctx", ["foco", "silencio", "noite", "jogo"])
def test_contexto_que_muda_antes_da_entrega_nao_gasta_a_sugestao(monkeypatch, pc, ctx):
    historico([1, 2, 3])
    monkeypatch.setattr(atencao, "pode_oferecer", lambda _k: True)  # livre na checagem...
    monkeypatch.setattr(atencao, "contexto", lambda: ctx)  # ...e já não na entrega
    assert rodada() not in ("", "falar") and pc["voz"] == [] and confirm.pending() is None
    assert sug._load()["sugeridas"] == [] and sk._ultima["chaves"] == []  # noqa: SLF001
    assert "Salvo assim" not in str(pc["tela"]) + str(atencao.retidos())
    assert sug.para_sugerir(None)


def test_voz_que_falha_nao_gasta_a_sugestao(monkeypatch, pc):
    async def muda(*_a, **_k):
        return False

    historico([1, 2, 3])
    monkeypatch.setattr(speech, "say_quietly", muda)
    rodada()
    assert sug._load()["sugeridas"] == [] and confirm.pending() is None  # noqa: SLF001


@pytest.mark.parametrize("frase, dona", [("modo estudo", "Estudo"), ("vou dormir", "Dormir"), ("estou saindo", "Saindo"),
                                         ("protocolo dormir", "Dormir"), ("bora ler", "Estudo")])
def test_frase_que_ja_chama_outra_rotina_e_recusada(frase, dona):
    salva("estudo", aliases=["bora ler"])
    prefs.update({"protocols": {**{k: dict(v) for k, v in protocols.DEFAULT_PROTOCOLS.items()}, **prefs.get_all()["protocols"]}})
    historico([1, 2, 3])
    pedir("que rotinas você sugere?")
    r = pedir(f"quando eu disser {frase}")
    assert not r.ok and f"já chama a rotina {dona}" in r.speech and rotina_previa.ativa()[1]["frases"] == []
    assert "salva" in sim()  # a prévia continuou valendo


def test_frase_tomada_entre_a_previa_e_o_sim_nao_salva():
    historico([1, 2, 3])
    pedir("que rotinas você sugere?")
    pedir("quando eu disser bora gravar agora")
    salva("estudo", aliases=["bora gravar agora"])
    assert "já chama a rotina Estudo" in sim() and "preparar gravacao" not in prefs.get_all()["protocols"]


def test_para_de_sugerir_coisas_vale_para_as_rotinas(pc):
    historico([1, 2, 3])
    pedir("para de me sugerir coisas")
    assert rodada() == "" and pc["voz"] == []


def test_so_no_resumo_conta_sem_deixar_sim_pendente(monkeypatch, pc):
    historico([1, 2, 3])
    monkeypatch.setattr(atencao, "regra_de", lambda cat: "resumo")
    assert rodada() == "resumo" and confirm.pending() is None and "que rotinas você sugere" in atencao.retidos()[0]["texto"]


def test_o_sim_da_sugestao_salva_e_nada_antes(pc):
    historico([1, 2, 3])
    rodada()
    assert not prefs.get_all().get("protocols")
    assert "Preparar gravação salva" in sim()
    p = prefs.get_all()["protocols"]["preparar gravacao"]
    assert len(p["steps"]) == 3 and protocols.validate(prefs.get_all()["protocols"]) is None and pc["feito"] == []


# ------------------------------------------------------------------ com o que acabei de fazer + editor
def test_cria_com_o_que_acabei_de_fazer_e_edita_antes():
    for i, f in enumerate(("abre o OBS", "abre o Spotify", "volume em 30")):
        acoes._save([*acoes._load(), entrada(f, AGORA - timedelta(minutes=5 - i))])  # noqa: SLF001
    acoes._save([*acoes._load(), entrada("anota comprar pão", AGORA - timedelta(minutes=1), arquivos=["notas.json"])])  # noqa: SLF001
    r = pedir("cria uma rotina com o que eu acabei de fazer")
    assert "abre o OBS, abre o Spotify e volume em 30" in r.speech and "Não entrou: anota comprar pão" in r.speech
    assert "Spotify" not in pedir("tira o Spotify").speech
    assert "abre o discord" in pedir("adiciona abre o Discord").speech
    assert "Bora gravar" in pedir("muda o nome para bora gravar").speech
    assert "bora gravar agora" in str(pedir("quando eu disser bora gravar agora").cards)
    assert "Rotina Bora gravar salva" in sim("salva")
    p = prefs.get_all()["protocols"]["bora gravar"]
    assert [s["value"] for s in p["steps"]] == ["abre o OBS", 30, "abre o discord"] and p["aliases"] == ["bora gravar agora"]


def test_nome_que_ja_existe_nao_sobrescreve():
    salva("estudo")
    historico([1, 2, 3])
    pedir("que rotinas você sugere?")
    assert "Já existe" in pedir("muda o nome para estudo").speech
    p = rotina_previa.ativa()[1]
    p["label"] = "Estudo"  # criada entre a prévia e o sim
    assert "não mexi nela" in sim() and prefs.get_all()["protocols"]["estudo"]["steps"][0]["value"] == "bloco"


def test_sem_previa_na_tela_os_ajustes_nao_capturam_nada():
    for f in ("tira o Spotify", "adiciona abre o Discord", "muda o nome para casa", "sem o spotify"):
        achou = registry.match(router._norm(f), f)  # noqa: SLF001
        assert not achou or achou[0].name != "rotina_editar"


# ------------------------------------------------------------------ prévia = execução
def test_rotina_nova_mostra_a_previa_e_depois_roda_direto(pc):
    pedir("cria uma rotina estudo: abre o bloco, volume em 20")
    r = pedir("modo estudo")
    assert r.pending and "Prévia da rotina Estudo: abre o bloco e volume em 20" in r.speech and pc["feito"] == []
    assert "executado" in sim() and pc["feito"] == ["abre o bloco"] and pc["volume"] == 20
    pc["feito"].clear()
    asyncio.run(protocols.handle_natural("modo estudo"))
    assert pc["feito"] == ["abre o bloco"]  # aprovada: sem perguntar de novo


def test_o_que_entra_entre_a_previa_e_o_sim_fica_de_fora(pc):
    salva("estudo", previa=True)
    assert pedir("executa o modo estudo").pending
    salva("estudo", [{"action": "open", "value": "bloco"}, {"action": "volume", "value": 20}, {"action": "open", "value": "intruso"}], previa=True)
    sim()
    assert pc["feito"] == ["abrir bloco"] and prefs.get_all()["protocols"]["estudo"]["previa"]  # a versão nova ainda pede prévia
    assert pedir("executa o modo estudo").pending


def test_hoje_sem_um_passo_so_vale_hoje(pc):
    salva("estudo", [{"action": "open", "value": "bloco"}, {"action": "open", "value": "spotify"}])
    r = pedir("executa o modo estudo hoje sem o Spotify")
    assert r.pending and "Fica de fora: abrir spotify (só hoje)" in r.speech
    sim()
    assert pc["feito"] == ["abrir bloco"] and len(prefs.get_all()["protocols"]["estudo"]["steps"]) == 2
    pedir("mostra a prévia do modo estudo")
    velha = rotina_previa.ativa()[0]
    assert "Fica de fora: abrir spotify" in pedir("hoje sem o Spotify").speech and rotina_previa.pegar(velha) is None
    pc["feito"].clear()
    sim()
    assert pc["feito"] == ["abrir bloco"]


def test_passo_que_pede_sim_fica_de_fora_e_e_dito(pc):
    salva("estudo", [{"action": "open", "value": "bloco"}, {"action": "command", "value": "apaga a rotina trabalho"},
                     {"action": "command", "value": "modo dormir"}])
    r = pedir("executa a rotina estudo")
    assert r.pending and "apaga a rotina trabalho (pede o seu sim" in r.speech and "não chama outra" in r.speech
    sim()
    assert pc["feito"] == ["abrir bloco"] and "trabalho" in prefs.get_all()["protocols"]


def test_previa_vale_uma_vez_e_o_nao_nao_executa(pc):
    salva("estudo", previa=True)
    pedir("executa o modo estudo")
    token = rotina_previa.ativa()[0]
    assert "Não mexi em nada" in sim("nao") and pc["feito"] == []
    pedir("executa o modo estudo")
    outro = rotina_previa.ativa()[0]
    sim()
    r = asyncio.run(sk.rotina_rodar_previa(None, outro))
    assert token != outro and "já passou" in r.speech and pc["feito"] == ["abrir bloco"]


def test_previa_sempre_e_direto(pc):
    salva("estudo")
    assert not (pedir("executa o modo estudo")).pending and pc["feito"] == ["abrir bloco"]
    pedir("mostra a prévia antes de executar")
    assert pedir("modo estudo").pending
    session.pending_action = None
    pedir("pode executar direto")
    assert pedir("modo estudo") is None or not pedir("modo estudo").pending


def test_mudou_depois_do_sim_pede_previa_de_novo_e_nao_roda_sozinha(pc):
    salva("estudo", aprovada="outra")
    assert pedir("executa o modo estudo").pending
    session.pending_action = None
    asyncio.run(rotinas._run_and_tell("estudo", "Estudo", "no horário"))  # noqa: SLF001
    assert pc["feito"] == []
    r = pedir("roda o modo estudo todo dia às 9h")
    assert r.pending and "abrir bloco e volume em 20" in r.speech and "todo dia às 9h, senhor?" in r.speech
    assert "schedule" not in prefs.get_all()["protocols"]["estudo"]  # nada gravado antes do sim
    assert "vai rodar sozinha" in sim()
    p = prefs.get_all()["protocols"]["estudo"]
    assert p["schedule"]["time"] == "09:00" and not rotina_previa.sem_ok(p)
    asyncio.run(rotinas._run_and_tell("estudo", "Estudo", "no horário"))  # noqa: SLF001
    assert pc["feito"] == ["abrir bloco"]


# ------------------------------------------------------------------ revisão do PR #199: rodar sozinha só com o sim
EXTERNO = [{"action": "command", "value": "manda o aviso"}, {"action": "volume", "value": 20}]


@pytest.fixture
def sai_do_pc(monkeypatch):
    original = rotina_previa.analisar
    monkeypatch.setattr(rotina_previa, "analisar", lambda s: {**original(s), **({"grupo": "enviar"} if s.get("value") == "manda o aviso" else {})})


@pytest.mark.parametrize("frase", ["roda o modo estudo todo dia às 9h", "roda o modo estudo quando eu conectar o fone"])
def test_passo_externo_so_roda_sozinho_depois_do_sim(pc, sai_do_pc, frase):
    salva("estudo", EXTERNO)  # antiga, sem marca: também precisa
    r = pedir(frase)
    assert r.pending and "manda o aviso sai do PC sem perguntar de novo" in r.speech
    p = prefs.get_all()["protocols"]["estudo"]
    assert "schedule" not in p and "when" not in p
    hora = datetime(2026, 12, 21, 9, 0)
    assert asyncio.run(rotinas.check_once(hora)) == [] and pc["feito"] == [] and pc["volume"] == 50
    session.pending_action = None
    pedir(frase)
    sim()
    asyncio.run(rotinas._run_and_tell("estudo", "Estudo", "no horário"))  # noqa: SLF001
    assert pc["volume"] == 20


def test_agendada_antes_da_correcao_nao_roda_ate_autorizar(pc, sai_do_pc):
    salva("estudo", EXTERNO, aprovada=rotina_previa.marca(EXTERNO), schedule={"days": list(range(7)), "time": "09:00"})
    asyncio.run(rotinas.check_once(datetime(2026, 12, 21, 9, 0)))
    assert pc["volume"] == 50 and "autoriza a rotina estudo" in str(pc["tela"])
    assert pedir("autoriza a rotina estudo").pending
    assert "Autorizada" in sim()
    asyncio.run(rotinas._run_and_tell("estudo", "Estudo", "no horário"))  # noqa: SLF001
    assert pc["volume"] == 20 and "já está autorizada" in pedir("autoriza a rotina estudo").speech


def test_rotina_que_mudou_entre_a_previa_e_o_sim_nao_e_agendada(pc):
    salva("estudo", previa=True)
    pedir("roda o modo estudo todo dia às 9h")
    salva("estudo", [{"action": "open", "value": "intruso"}], previa=True)
    assert "mudou depois da prévia" in sim() and "schedule" not in prefs.get_all()["protocols"]["estudo"]


def test_foco_novo_nao_para_no_desfazer(pc, monkeypatch):
    async def nada():
        await asyncio.sleep(0)

    monkeypatch.setattr(focus, "_run_session", nada)
    monkeypatch.setattr(focus, "_play_ambient_sound", lambda *_a: None)
    monkeypatch.setattr(focus.session, "active", False)
    salva("estudo", [{"action": "focus", "value": 25}])

    async def go(novo):
        await router.try_fast_path("executa a rotina estudo")
        if novo:
            focus.stop_focus()
            focus.start_focus(50, tarefa="outra coisa")
        ok, _ = acoes.desfazer()
        ativo = focus.session.active
        focus.stop_focus()
        return ok, ativo

    assert asyncio.run(go(True)) == (True, True)
    assert asyncio.run(go(False)) == (True, False)  # a sessão da própria rotina para


def test_silencio_e_preferencia_mudados_depois_ficam(pc):
    prefs.set_silent_mode(True)
    salva("estudo", [{"action": "silent", "value": False}, {"action": "volume", "value": 20}])
    pedir("executa a rotina estudo")
    prefs.set_silent_mode(True)
    prefs.set_silent_mode(False)  # mesmo valor da rotina, mas foi o senhor
    prefs.update({"routine_suggestions_enabled": False})
    assert "Desfeito" in pedir("desfaz a última coisa").speech
    assert prefs.is_silent_mode() is False and prefs.get_all()["routine_suggestions_enabled"] is False and pc["volume"] == 50


def test_silencio_da_rotina_volta_e_o_que_ainda_ia_ligar_nao_liga(pc, monkeypatch):
    prefs.set_silent_mode(True)
    salva("estudo", [{"action": "silent", "value": False}])
    pedir("executa a rotina estudo")
    pedir("desfaz a última coisa")
    assert prefs.is_silent_mode() is True
    prefs.set_silent_mode(False)
    salva("estudo", [{"action": "silent", "value": True}])
    dormir = asyncio.sleep
    monkeypatch.setattr(protocols.asyncio, "sleep", lambda s: dormir(0.05 if s > 1 else s))

    async def go(desfaz):
        await router.try_fast_path("executa a rotina estudo")
        if desfaz:
            assert acoes.desfazer()[0]
        await dormir(0.3)
        return prefs.is_silent_mode()

    assert asyncio.run(go(True)) is False
    assert asyncio.run(go(False)) is True and acoes.desfazer()[0] and prefs.is_silent_mode() is False


# ------------------------------------------------------------------ histórico e desfazer
def test_rotina_entra_no_historico_e_desfaz_o_reversivel(pc, monkeypatch):
    salva("estudo", [{"action": "open", "value": "bloco"}, {"action": "volume", "value": 20}, {"action": "focus", "value": 25}])
    monkeypatch.setattr(focus, "start_focus", lambda m: (setattr(focus.session, "active", True), setattr(focus.session, "sid", "s1")))
    monkeypatch.setattr(focus, "stop_focus", lambda: setattr(focus.session, "active", False))
    monkeypatch.setattr(focus.session, "active", False)
    pedir("executa a rotina estudo")
    h = acoes.lista()
    assert [e["titulo"] for e in h].count("rotina Estudo") == 1 and len(h) == 4  # 3 passos + a rotina, sem repetir
    assert h[0]["titulo"] == "rotina Estudo" and h[0]["reversivel"] and pc["volume"] == 20
    assert {e["porque"] for e in h[1:]} == {"rotina Estudo"} and not any(e["reversivel"] for e in h[1:])
    assert "abriu ou fechou ficou como está" in pedir("desfaz a última coisa").speech
    assert pc["volume"] == 50 and focus.session.active is False


def test_desfazer_respeita_o_que_o_senhor_mudou_depois(pc):
    salva("estudo", [{"action": "volume", "value": 20}])
    pedir("executa a rotina estudo")
    pc["volume"] = 70
    pedir("desfaz a última coisa")
    assert pc["volume"] == 70


def test_passo_que_falhou_nao_aparece_como_sucesso(pc):
    salva("estudo", [{"action": "open", "value": "quebrado"}, {"action": "open", "value": "bloco"}])
    r = pedir("executa a rotina estudo")
    h = {e["titulo"]: e["resultado"] for e in acoes.lista()}
    assert not r.ok or "Atenção" in r.speech
    assert h == {"rotina Estudo": "parcial", "abrir quebrado": "falha", "abrir bloco": "sucesso"}


def test_passo_que_so_perguntou_nao_conta_como_feito(monkeypatch):
    async def pergunta(_f, *_a):
        confirm.offer("skill", {"name": "x", "args": {}})
        return "Quer que eu abra?"

    monkeypatch.setattr(tools, "run", pergunta)
    assert "esperando o seu sim" in asyncio.run(protocols._run_command("abre o misterioso"))  # noqa: SLF001


def test_abrir_programa_nao_parece_desfazivel():
    antes = acoes.foto()
    routine.record("open:obs", "OBS", "open", "obs")
    assert acoes.mudancas(antes) == {}


def test_rotinas_que_ja_existiam_rodam_como_antes(pc):
    assert not rotina_previa.precisa(protocols.DEFAULT_PROTOCOLS["trabalho"])
    for f in ("modo trabalho", "vou dormir", "estou saindo"):
        achou = registry.match(router._norm(f), f)  # noqa: SLF001
        assert not achou or achou[0].name != "rotina_pedir"
