"""V9.6.3: camada de confiança, recurso 1 — histórico de ações e desfazer de verdade."""
import asyncio
from datetime import datetime, timedelta

import pytest

from core import confirm, safe_io, session
from core.skills import Permission, SkillContext, SkillResult, executor, registry, router
from core.skills.base import SkillDefinitionError, build_skill
from modules import acoes


def run(coro):
    return asyncio.run(coro)


def say(frase):
    return run(router.try_fast_path(frase))


def _add(fn, **options):
    options.setdefault("name", fn.__name__)
    options.setdefault("description", "Skill de teste.")
    sk = build_skill(fn, **options)
    registry.register(sk)
    return sk


@pytest.fixture
def skills(real_skills):
    lista = acoes.PASTA / "lista.json"

    def anota(ctx, item: str):
        itens = safe_io.read_json(lista) if lista.exists() else []
        safe_io.write_json(lista, itens + [item])
        return SkillResult(speech="Anotado.")

    def recusa(ctx):
        return SkillResult(ok=False, speech="Não consegui.")

    def quebra(ctx):
        raise RuntimeError("falhou")

    def clima(ctx):
        return SkillResult(speech="Sol.")

    enviados = []

    def envia(ctx, texto: str):
        enviados.append(texto)
        return SkillResult(speech="Enviado.")

    _add(anota, permission=Permission.ACTION, title="anotar na lista",
         params={"type": "object", "properties": {"item": {"type": "string"}}, "required": ["item"]})
    _add(recusa, permission=Permission.ACTION, title="recusar")
    _add(quebra, permission=Permission.ACTION, title="quebrar")
    _add(clima, permission=Permission.READ, title="ver o clima")
    _add(envia, permission=Permission.CRITICAL, nivel="externa", title="enviar a mensagem",
         params={"type": "object", "properties": {"texto": {"type": "string"}}, "required": ["texto"]},
         confirm_text=lambda a: f"Envio \"{a['texto']}\", senhor? Diga sim para confirmar.")
    return {"lista": lista, "enviados": enviados}


def ex(nome, **args):
    return run(executor.execute(nome, args, SkillContext(message=f"teste {nome}")))


def test_acao_registrada_e_desfeita_de_verdade(skills):
    ex("anota", item="leite")
    ex("anota", item="pão")
    assert safe_io.read_json(skills["lista"]) == ["leite", "pão"]
    ultima = acoes.lista()[0]
    assert ultima["titulo"] == "anotar na lista" and ultima["resultado"] == "sucesso"
    assert ultima["reversivel"] and ultima["porque"] == "pedido seu" and ultima["arquivos"] == ["lista.json"]
    ok, fala = acoes.desfazer()
    assert ok and fala == "Desfeito, senhor: anotar na lista."
    assert safe_io.read_json(skills["lista"]) == ["leite"]
    ok, _ = acoes.desfazer()
    assert ok and not skills["lista"].exists()  # o arquivo não existia antes da primeira ação
    assert acoes.desfazer() == (False, "Não há nada que eu possa desfazer agora, senhor.")


def test_desfazer_recusa_se_os_dados_mudaram_depois(skills):
    ex("anota", item="leite")
    safe_io.write_json(skills["lista"], ["leite", "mudado à mão"])
    ok, fala = acoes.desfazer()
    assert not ok and "mudaram de novo" in fala
    assert safe_io.read_json(skills["lista"]) == ["leite", "mudado à mão"]


def test_falha_nunca_aparece_como_sucesso(skills):
    ex("recusa")
    ex("quebra")
    falhas = acoes.lista(so_erros=True)
    assert [e["titulo"] for e in falhas] == ["quebrar", "recusar"]
    assert all(e["resultado"] == "falha" and not e["reversivel"] for e in falhas)
    assert falhas[0]["detalhe"] == "RuntimeError"


def test_leitura_fica_fora_do_resumo(skills):
    ex("clima")
    assert acoes.lista(com_leitura=True)[0]["nivel"] == "leitura"
    assert acoes.hoje() == []
    assert say("o que você fez por mim hoje?").speech == "Hoje ainda não fiz nenhuma ação pelo senhor, só consultas."


def test_externa_sem_sim_nao_executa(skills):
    r = run(executor.execute("envia", {"texto": "oi"}, SkillContext(message="manda oi")))
    assert r.pending and skills["enviados"] == [] and acoes.lista(com_leitura=True) == []
    assert r.speech == "Envio \"oi\", senhor? Diga sim para confirmar."
    run(confirm.answer("sim"))
    assert skills["enviados"] == ["oi"]
    e = acoes.lista()[0]
    assert e["nivel"] == "externa" and e["porque"] == "confirmado por você com \"sim\"" and not e["reversivel"]
    session.pending_action = None


def test_nivel_externo_exige_confirmacao():
    def f(ctx):
        return "ok"

    with pytest.raises(SkillDefinitionError):
        build_skill(f, name="manda_algo", description="x", permission=Permission.ACTION, nivel="externa")
    with pytest.raises(SkillDefinitionError):
        build_skill(f, name="manda_algo", description="x", permission=Permission.CRITICAL, nivel="outro")


def test_irreversivel_avisa_antes():
    def f(ctx):
        return "ok"

    sk = build_skill(f, name="fecha_algo", description="x", permission=Permission.CRITICAL, nivel="irreversivel",
                     confirm_text=lambda a: "Fecho o Word, senhor? Diga sim para confirmar.")
    assert sk.ask_confirmation_full({}) == "Fecho o Word, senhor? Isso não tem volta. Diga sim para confirmar."


def test_sem_segredo_no_historico():
    acoes.registrar(titulo="salvar", nivel="acao", resultado="sucesso", frase="meu token é 123456789",
                    args={"senha": "abc", "pin": "1234", "nome": "Ana"})
    e = acoes.lista()[0]
    assert e["args"] == {"nome": "Ana"} and e["frase"] == "(frase com dado sensível omitida)"
    assert "123456789" not in acoes._PATH.read_text(encoding="utf-8")


def test_motivo_de_rotina_e_regra():
    with acoes.motivo("rotina aprovada: Dormir"):
        acoes.registrar(titulo="apagar as luzes", nivel="acao", resultado="sucesso")
    assert acoes.lista()[0]["porque"] == "rotina aprovada: Dormir"


def test_voz_hoje_porque_erros_e_desfazer(skills):
    ex("anota", item="leite")
    ex("recusa")
    acoes.registrar(titulo="abrir programa", nivel="acao", resultado="sucesso", skill="abrir_programa",
                    frase="abre o discord", args={"programa": "discord"})
    fala = say("o que você fez por mim hoje?").speech
    assert fala.startswith("Hoje fiz 2 ações, senhor: anotar na lista e abrir programa. 1 falhou: a primeira foi "
                           "recusar.")
    assert fala.endswith("diga \"desfaz a última coisa\".")
    porque = say("por que você abriu o discord?").speech
    assert porque.startswith("Às ") and "eu fiz abrir programa porque foi pedido seu." in porque
    assert "\"abre o discord\"" in porque and porque.endswith("E deu certo.")
    assert say("mostra só o que deu erro essa semana").speech == ("1 ação falhou nesta semana, senhor: recusar. A "
                                                                  "lista está na tela.")
    assert say("desfaz a última coisa").speech == "Desfeito, senhor: anotar na lista."
    assert not skills["lista"].exists()
    assert say("por que você fechou o word?").speech.startswith("Não encontrei essa ação")


def test_retencao(monkeypatch):
    from modules import prefs

    acoes.registrar(titulo="nova", nivel="acao", resultado="sucesso")
    entradas = safe_io.read_json(acoes._PATH)
    entradas.insert(0, {"id": "x1", "em": (datetime.now() - timedelta(days=40)).isoformat(timespec="seconds"),
                        "titulo": "velha", "nivel": "acao", "resultado": "sucesso"})
    safe_io.write_json(acoes._PATH, entradas)
    prefs.update(acoes_retencao_dias=30)
    assert acoes.podar() == 1 and [e["titulo"] for e in acoes.lista()] == ["nova"]


def test_rotas(skills):
    from routes import acoes as rotas

    ex("anota", item="leite")
    ex("recusa")
    assert [e["titulo"] for e in run(rotas.listar(erros=True))["acoes"]] == ["recusar"]
    assert [e["titulo"] for e in run(rotas.listar(q="lista"))["acoes"]] == ["anotar na lista"]
    ident = run(rotas.listar(q="lista"))["acoes"][0]["id"]
    assert run(rotas.desfazer(ident)) == {"ok": True, "mensagem": "Desfeito, senhor: anotar na lista."}
    assert run(rotas.mudar_config(rotas.ConfigRequest(retencao_dias=7)))["retencao_dias"] == 7


def test_funcoes_antigas_entram_no_historico():
    from core import turns

    antes = acoes.foto()
    safe_io.write_json(acoes.PASTA / "lembretes.json", [{"texto": "ligar pro banco"}])
    run(turns._registrar_legado("jarvis me lembra de ligar pro banco", "Lembrete criado, senhor.", antes))
    e = acoes.lista()[0]
    assert e["titulo"] == "me lembra de ligar pro banco" and e["reversivel"] and e["resultado"] == "sucesso"
    run(turns._registrar_legado("abre o bloco de notas", "Não consegui abrir, senhor.", acoes.foto()))
    assert acoes.lista()[0]["resultado"] == "falha"
