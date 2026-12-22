"""V9.6.3: guardião da caixa de entrada (classificação protegida, conjunto exato, visita e desfazer), com um IMAP falso."""
import asyncio
import re
from contextlib import contextmanager
from datetime import datetime

import pytest

from core import confirm, session, speech, turns, watchers
from core.skills import SkillContext, executor, registry, router
from modules import access, acoes, atencao, caixa_entrada as caixa, email_triage, memory, rede
from modules.quick_replies import _norm
from skills import caixa_de_entrada as sk


class Servidor:
    """Um IMAP pequeno: pastas com {uid: mensagem}; UID novo a cada mudança de pasta, como de verdade."""

    def __init__(self):
        self.pastas = {"INBOX": {}, "Arquivo": {}, "Lixeira": {}, "Todos": {}}
        self.lista = [rb'(\HasNoChildren) "/" "INBOX"', rb'(\Archive) "/" "Arquivo"', rb'(\Trash) "/" "Lixeira"']
        self.capabilities, self.validade, self.prox, self.atual = ("IMAP4REV1", "MOVE", "UIDPLUS"), "7", 1, "INBOX"
        self.somente_leitura, self.comandos, self.falha_no_mover = True, [], 0

    def chega(self, de, assunto, lista=False, lido=False, mid=None, pasta="INBOX", extra=""):
        uid, self.prox = self.prox, self.prox + 1
        mid = f"<m{uid}@x>" if mid is None else mid
        h = f"From: {de}\r\nSubject: {assunto}\r\nDate: Tue, 22 Dec 2026 10:00:00 -0300\r\n"
        h += (f"Message-ID: {mid}\r\n" if mid else "") + ("List-Unsubscribe: <x>\r\n" if lista else "") + extra
        self.pastas[pasta][uid] = {"h": h.encode(), "lido": lido}
        return uid

    def select(self, pasta, readonly=False):
        self.atual, self.somente_leitura = pasta.strip('"'), readonly
        return ("OK", [b"1"]) if self.atual in self.pastas else ("NO", [b""])

    def response(self, _):
        return "UIDVALIDITY", [self.validade.encode()]

    def list(self):
        return "OK", self.lista

    def uid(self, cmd, *args):
        args = [a.decode() if isinstance(a, bytes) else a for a in args if a is not None]
        caixa_ = self.pastas[self.atual]
        if cmd == "SEARCH":
            uids = sorted(u for u, m in caixa_.items() if "UNSEEN" not in args or not m["lido"])
            if args[0] == "UID":
                ini = int(args[1].split(":")[0])
                uids = [u for u in uids if u >= ini] or uids[-1:]
            return "OK", [" ".join(map(str, uids)).encode()]
        alvo = [int(u) for u in args[0].split(",") if int(u) in caixa_]
        if cmd == "FETCH":
            out = []
            for u in alvo:
                flags = r"\Seen" if caixa_[u]["lido"] else ""
                out += [(f"1 (UID {u} FLAGS ({flags}) BODY[HEADER.FIELDS (FROM)] {{9}}".encode(), caixa_[u]["h"]), b")"]
            return "OK", out
        assert not self.somente_leitura or cmd == "COPY", "mexeu com a caixa aberta só para leitura"
        self.comandos.append((cmd, args))
        if cmd == "MOVE" and self.falha_no_mover:
            self.falha_no_mover -= 1
            return "NO", [b""]
        if cmd in ("MOVE", "COPY"):
            for u in alvo:
                novo, self.prox = self.prox, self.prox + 1
                self.pastas[args[1].strip('"')][novo] = dict(caixa_[u])
                if cmd == "MOVE":
                    del caixa_[u]
        elif cmd == "EXPUNGE":
            for u in alvo:
                del caixa_[u]
        return "OK", [b""]

    def assuntos(self, pasta="INBOX"):
        return sorted(re.search(r"Subject: (.*)\r", m["h"].decode()).group(1) for m in self.pastas[pasta].values())


@pytest.fixture
def imap(monkeypatch, real_skills, tmp_path):
    s = Servidor()

    @contextmanager
    def conectar():
        yield s

    monkeypatch.setattr(email_triage, "configured", lambda: True)
    monkeypatch.setattr(email_triage, "conectar", conectar)
    monkeypatch.setattr(acoes, "PASTA", tmp_path)
    caixa.reset_for_tests()
    session.pending_action = None
    yield s
    caixa.reset_for_tests()
    session.pending_action = None


def diz(frase):
    return asyncio.run(router.try_fast_path(frase))


def responde(norm):
    return asyncio.run(confirm.answer(norm))


def cheia(s):
    s.chega("Loja <news@loja.com>", "Oferta: 50% de desconto", lista=True)
    s.chega("Loja <news@loja.com>", "Cupom para voce", lista=True)
    s.chega("Enel <fatura@enel.com>", "Sua fatura chegou", lista=True)
    s.chega("Google <no-reply@google.com>", "Alerta de seguranca: novo login")
    s.chega("Correios <noreply@correios.com>", "Sua encomenda saiu para entrega")
    s.chega("Ana <ana@gmail.com>", "Fotos do fim de semana")
    s.chega("Boletim <oi@boletim.com>", "As ideias da semana", lista=True)


# ------------------------------------------------------------------ classificação
@pytest.mark.parametrize("de,assunto,lista,grupo,protegido", [
    ("fatura@enel.com", "Sua fatura vence amanhã", True, "conta", True),
    ("no-reply@google.com", "Novo login na sua conta", False, "seguranca", True),
    ("noreply@correios.com", "Seu pedido foi enviado", True, "entrega", True),
    ("noreply@clinica.com", "Confirme sua consulta até amanhã", False, "prazo", True),
    ("ana@gmail.com", "Fotos do fim de semana", False, "pessoa", True),
    ("ana@gmail.com", "vaga na garagem com desconto", False, "pessoa", True),  # palavra de ruído não derruba uma pessoa
    ("news@loja.com", "Oferta: 50% de desconto", True, "promocoes", False),
    ("news@banco.com", "Desconto na sua fatura", True, "promocoes", True),  # é promoção, mas fala de conta: fora do lote
    ("alertas@gupy.io", "Novas vagas para você", True, "vagas", False),
    ("oi@boletim.com", "As ideias da semana", True, "newsletters", False),
    ("notification@facebookmail.com", "Fulano curtiu sua foto", True, "notificacoes", False),
])
def test_classificacao(de, assunto, lista, grupo, protegido):
    assert caixa.classificar({"addr": de, "de": "X", "assunto": assunto, "lista": lista}) == {"grupo": grupo, "protegido": protegido}


def test_regra_ruido_nao_libera_o_que_e_protegido():
    for assunto, addr in (("Sua fatura chegou", "a@b.com"), ("Novo login", "a@b.com"), ("Oi, tudo bem?", "ana@gmail.com")):
        assert caixa.classificar({"addr": addr, "de": "X", "assunto": assunto}, "ruido")["protegido"]


# ------------------------------------------------------------------ frases
@pytest.mark.parametrize("frase,nome,args", [
    ("Jarvis, como está meu e-mail?", "caixa_resumo", {}),
    ("o que pede minha atenção no e-mail?", "caixa_atencao", {}),
    ("arquiva as promoções", "caixa_limpar", {"acao": "arquivar", "grupo": "promocoes"}),
    ("apaga as newsletters do e-mail", "caixa_limpar", {"acao": "apagar", "grupo": "newsletters"}),
    ("arquiva os e-mails de promoções", "caixa_limpar", {"acao": "arquivar", "grupo": "promocoes"}),
    ("desfaz a última limpeza", "caixa_desfazer", {}),
    ("esse remetente só no resumo", "caixa_regra", {"regra": "resumo", "nome": ""}),
    ("e-mails da Enel sempre me avisa", "caixa_regra", {"regra": "sempre", "nome": "enel"}),
    ("resumo do e-mail às 18h30", "caixa_horario", {"hora": "18:30"}),
    ("desliga o resumo do e-mail", "caixa_horario", {"hora": ""}),
])
def test_frases(real_skills, frase, nome, args):
    hit = registry.match(_norm(frase), frase)
    assert hit and (hit[0].name, hit[1]) == (nome, args)


@pytest.mark.parametrize("frase", ["meus e-mails", "apaga a luz", "limpa a mesa", "desfaz a última coisa", "arquiva o projeto",
                                   "cola o e-mail que eu copiei", "avisos de contas só no resumo", "apaga as notificações"])
def test_frases_que_nao_sao_daqui(real_skills, frase):
    hit = registry.match(_norm(frase), frase)
    assert hit is None or not hit[0].name.startswith("caixa_")


# ------------------------------------------------------------------ resumo
def test_resumo_separa_o_importante_do_ruido(imap):
    cheia(imap)
    r = diz("como está meu e-mail?")
    assert "7 e-mails" in r.speech and "4 importantes: segurança de Google, conta de Enel" in r.speech and "3 são ruído" in r.speech
    rotulos = [x["label"] for x in r.cards[0]["data"]["rows"]]
    assert rotulos[0] == "SEGURANÇA · Google" and "PROMOÇÕES" in rotulos and "NEWSLETTERS" in rotulos
    assert not imap.comandos  # só leitura


def test_nao_configurado_e_sem_internet(real_skills, monkeypatch):
    monkeypatch.setattr(email_triage, "configured", lambda: False)
    r = diz("como está meu e-mail?")
    assert not r.ok and "não está conectado" in r.speech and r.cards
    monkeypatch.setattr(email_triage, "configured", lambda: True)
    monkeypatch.setattr(rede, "sem_internet", lambda: True)
    assert diz("como está meu e-mail?").speech == rede.RECUSA


def test_texto_de_terceiros_nao_vira_memoria_nem_historico(imap, monkeypatch):
    imap.chega("Ana <ana@gmail.com>", "segredo da familia")
    guardado, falado = [], []

    async def fala(texto, *a, **k):
        falado.append(texto)

    monkeypatch.setattr(memory, "add_conversation", lambda u, a: guardado.append(a))
    monkeypatch.setattr(speech, "speak", fala)
    session.history.clear()

    async def cena():
        r = await turns.handle_turn("como está meu e-mail?", routine=False)
        await asyncio.sleep(0.05)
        return r

    r = asyncio.run(cena())
    assert "Ana" in r["response"] and guardado == ["Resumo do e-mail: 1 desde ontem, 1 importantes."]
    juntos = str(session.history) + str(acoes.lista(dias=1))
    assert "Ana" not in juntos and "segredo" not in juntos
    assert not [s.name for s in registry.llm_skills() if s.name.startswith("caixa_")]  # a IA não recebe os e-mails
    session.history.clear()


def test_visita_nao_ouve_nem_ve_o_email(imap, monkeypatch):
    cheia(imap)
    monkeypatch.setattr(access, "is_restricted", lambda: True)
    monkeypatch.setattr(executor, "_restricted", lambda: True)
    r = asyncio.run(executor.execute("caixa_resumo", {}, SkillContext()))
    assert not r.ok and not r.cards and "Enel" not in r.speech
    ditos = []

    async def entrega(kind, text, **k):
        ditos.append(kind)
        return "tela"

    monkeypatch.setattr(watchers, "deliver_alert", entrega)
    asyncio.run(sk.rodada(datetime(2026, 12, 22, 19, 0)))
    assert "email_resumo" not in ditos


# ------------------------------------------------------------------ limpeza
def test_previa_nao_mexe_e_o_sim_move_so_o_que_foi_mostrado(imap):
    cheia(imap)
    r = diz("arquiva as promoções")
    assert r.pending and "2 e-mails de promoções" in r.speech and "Loja" in r.speech and "desfazer" in r.speech
    assert not imap.comandos
    imap.chega("Loja <news@loja.com>", "Oferta relampago", lista=True)  # chegou entre a prévia e o "sim"
    assert "2 e-mails foram para o arquivo" in responde("sim")
    assert imap.assuntos("Arquivo") == ["Cupom para voce", "Oferta: 50% de desconto"]
    assert "Oferta relampago" in imap.assuntos() and len(imap.assuntos()) == 6


def test_o_nao_deixa_tudo_como_esta(imap):
    cheia(imap)
    diz("apaga as promoções")
    assert "Não mexi" in responde("nao") and not imap.comandos


def test_protegidos_nunca_entram_nem_na_limpeza_de_todo_o_ruido(imap):
    cheia(imap)
    imap.chega("Banco <news@banco.com>", "Desconto na sua fatura", lista=True)
    r = diz("arquiva o ruído")
    assert "Fica de fora 1 (parece conta, segurança ou entrega)" in r.speech
    responde("sim")
    assert imap.assuntos() == ["Alerta de seguranca: novo login", "Desconto na sua fatura", "Fotos do fim de semana",
                               "Sua encomenda saiu para entrega", "Sua fatura chegou"]


def test_sem_message_id_fica_de_fora(imap):
    imap.chega("Loja <news@loja.com>", "Oferta", lista=True, mid="")
    r = diz("arquiva as promoções")
    assert "não daria para desfazer" in r.speech and not confirm.pending()


@pytest.mark.parametrize("verbo,pasta", [("arquiva", "Arquivo"), ("apaga", "Lixeira")])
def test_desfazer_traz_de_volta(imap, verbo, pasta):
    cheia(imap)
    antes = imap.assuntos()
    diz(f"{verbo} as promoções")
    responde("sim")
    feito = next(e for e in acoes.lista(dias=1) if e["skill"] == "caixa_executar")
    assert feito["nivel"] == "externa" and feito["reversivel"] and len(imap.assuntos(pasta)) == 2
    assert "Loja" not in str(feito) and "Cupom" not in str(feito)
    assert diz("desfaz a última limpeza").speech.startswith("Desfeito")
    assert imap.assuntos() == antes and imap.assuntos(pasta) == []
    assert "Não há limpeza" in diz("desfaz a última limpeza").speech


def test_gmail_arquiva_em_todos_e_volta_sem_tirar_de_la(imap):
    imap.lista = [rb'(\All \HasNoChildren) "/" "Todos"', rb'(\Trash) "/" "Lixeira"']
    cheia(imap)
    antes = imap.assuntos()
    diz("arquiva as promoções")
    responde("sim")
    diz("desfaz a última limpeza")
    assert imap.assuntos() == antes and len(imap.assuntos("Todos")) == 2


def test_sem_pasta_ou_sem_jeito_seguro_nao_mexe(imap):
    cheia(imap)
    imap.capabilities = ("IMAP4REV1",)
    diz("arquiva as promoções")
    assert "Não mexi em nada" in responde("sim") and not imap.comandos
    imap.capabilities, imap.lista = ("MOVE",), [rb'(\HasNoChildren) "/" "INBOX"']
    diz("arquiva as promoções")
    assert "Não mexi em nada" in responde("sim") and not imap.comandos


def test_uidplus_so_expurga_o_conjunto(imap):
    imap.capabilities = ("UIDPLUS",)
    cheia(imap)
    diz("arquiva as promoções")
    responde("sim")
    assert [c for c, _ in imap.comandos] == ["COPY", "STORE", "EXPUNGE"] and imap.comandos[-1][1] == ["1,2"]
    assert len(imap.assuntos()) == 5


def test_falha_do_servidor_e_falha_no_historico(imap):
    cheia(imap)
    imap.falha_no_mover = 1
    diz("arquiva as promoções")
    assert "Não consegui limpar" in responde("sim") and len(imap.assuntos()) == 7
    assert next(e for e in acoes.lista(dias=1) if e["skill"] == "caixa_executar")["resultado"] == "falha"


def test_o_que_ja_saiu_conta_como_parcial(imap):
    cheia(imap)
    diz("arquiva as promoções")
    del imap.pastas["INBOX"][1]
    assert "1 e-mail foi para o arquivo. 1 ficaram" in responde("sim")
    assert next(e for e in acoes.lista(dias=1) if e["skill"] == "caixa_executar")["resultado"] == "parcial"


def test_caixa_refeita_pelo_servidor_nao_move_o_numero_errado(imap):
    cheia(imap)
    diz("arquiva as promoções")
    imap.validade = "8"
    assert "Não consegui" in responde("sim") and not imap.comandos


# ------------------------------------------------------------------ regras
def test_regra_so_vale_com_o_sim(imap):
    imap.chega("Enel <fatura@enel.com>", "Sua fatura chegou", lista=True)
    diz("o que pede minha atenção no e-mail?")
    assert diz("esse remetente só no resumo").speech == "Deixo Enel só no resumo, senhor?"
    assert not caixa.regras()
    responde("nao")
    assert not caixa.regras()
    diz("esse remetente só no resumo")
    responde("sim")
    assert caixa.regras()["fatura@enel.com"]["regra"] == "resumo"
    assert not caixa.interrompe(caixa.ler()[0]) and caixa.importante(caixa.ler()[0])


def test_tirar_a_regra_tambem_pede_o_sim(imap):
    imap.chega("Enel <fatura@enel.com>", "Sua fatura chegou", lista=True)
    diz("o que pede minha atenção no e-mail?")
    caixa.salvar_regra("fatura@enel.com", "Enel", "resumo")
    assert diz("tira a regra dos e-mails da Enel").speech == "Tiro a regra de Enel, senhor?"
    assert caixa.regras()
    responde("sim")
    assert not caixa.regras()


def test_esse_remetente_com_varios_pergunta_qual(imap):
    cheia(imap)
    diz("como está meu e-mail?")
    r = diz("esse remetente só no resumo")
    assert r.speech.startswith("Qual remetente") and not confirm.pending()
    assert "Ana" in diz("e-mails da Ana sempre me avisa").speech


def test_tres_limpezas_sugerem_ruido_uma_vez(imap, monkeypatch):
    ditos = []

    async def entrega(kind, text, fala=None, pergunta=None, ao_perguntar=None, **k):
        ditos.append((kind, text, fala))
        if pergunta:
            confirm.offer(*pergunta)
            ao_perguntar()
        return "falar"

    monkeypatch.setattr(watchers, "deliver_alert", entrega)
    caixa.anotar_estado(validade="7", ultimo=999, resumo_em="2026-12-22")
    m = {"addr": "news@loja.com"}
    agora = datetime(2026, 12, 22, 12, 0)
    for _ in range(2):
        caixa.anotar_limpeza([m, m])
    asyncio.run(sk.rodada(agora))
    assert not ditos
    caixa.anotar_limpeza([m])
    asyncio.run(sk.rodada(agora))
    assert len(ditos) == 1 and "news@loja.com" not in ditos[0][1] and "news@loja.com" in ditos[0][2]
    assert not caixa.regras()
    responde("nao")
    asyncio.run(sk.rodada(agora))
    assert len(ditos) == 1 and not caixa.regras()


# ------------------------------------------------------------------ avisos
@pytest.fixture
def avisos(monkeypatch):
    ditos = []

    async def entrega(kind, text, **k):
        ditos.append((kind, text))
        return "falar"

    monkeypatch.setattr(watchers, "deliver_alert", entrega)
    return ditos


CEDO = datetime(2026, 12, 22, 12, 0)


def test_so_conta_prazo_e_seguranca_interrompem(imap, avisos):
    cheia(imap)
    asyncio.run(sk.rodada(CEDO))
    assert not avisos  # a primeira vez só marca de onde começar
    imap.chega("Ana <ana@gmail.com>", "Oi")
    imap.chega("Loja <news@loja.com>", "Oferta", lista=True)
    imap.chega("Correios <noreply@correios.com>", "Sua encomenda saiu para entrega")
    asyncio.run(sk.rodada(CEDO))
    assert not avisos
    imap.chega("Enel <fatura@enel.com>", "Sua fatura chegou")
    asyncio.run(sk.rodada(CEDO))
    asyncio.run(sk.rodada(CEDO))
    assert len(avisos) == 1 and avisos[0][0] == "email" and "de conta" in avisos[0][1] and "Enel" not in avisos[0][1]


def test_aviso_que_falhou_tenta_de_novo(imap, monkeypatch):
    asyncio.run(sk.rodada(CEDO))
    imap.chega("Enel <fatura@enel.com>", "Sua fatura chegou")
    ditos = []

    async def quebra(*a, **k):
        ditos.append(a)
        if len(ditos) == 1:
            raise RuntimeError("tela caiu")
        return "falar"

    monkeypatch.setattr(watchers, "deliver_alert", quebra)
    with pytest.raises(RuntimeError):
        asyncio.run(sk.rodada(CEDO))
    asyncio.run(sk.rodada(CEDO))
    assert len(ditos) == 2


def test_resumo_no_horario_uma_vez_e_so_com_numeros(imap, avisos):
    cheia(imap)
    asyncio.run(sk.rodada(datetime(2026, 12, 22, 17, 59)))
    assert not avisos
    asyncio.run(sk.rodada(datetime(2026, 12, 22, 18, 1)))
    asyncio.run(sk.rodada(datetime(2026, 12, 22, 18, 11)))
    assert len(avisos) == 1 and avisos[0][0] == "email_resumo" and "7 e-mails" in avisos[0][1] and "Ana" not in avisos[0][1]
    diz("desliga o resumo do e-mail")
    asyncio.run(sk.rodada(datetime(2026, 12, 23, 18, 1)))
    assert len(avisos) == 1


def test_categorias_na_central_de_atencao():
    assert atencao.decidir("email", "livre")[0] == "falar" and atencao.decidir("email", "foco")[0] == "resumo"


def test_briefing_usa_a_mesma_classificacao(imap):
    cheia(imap)
    tri = email_triage.triage()
    assert tri["received"] == 7 and {i["sender"] for i in tri["items"]} == {"Enel", "Google"}


def test_nada_e_apagado_de_vez():
    import inspect

    fonte = inspect.getsource(caixa)
    assert ".expunge(" not in fonte and 'uid("EXPUNGE", alvo)' in fonte
