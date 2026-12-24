"""V9.6.3 (Mega Otimização): medir o JARVIS e o PC, e avisar do processador uma vez, com a causa medida."""
import asyncio
import os
import time

import pytest

from core import watchers
from core.skills import registry, router
from modules import atencao, autodiagnostico, consumo, prefs, triggers
from skills import system_guard as sg

T0 = 1_800_000_000.0
CHROME = [{"name": "chrome.exe", "cpu": 36.0}, {"name": "opera.exe", "cpu": 9.0}]


def m(pc, programas=None, **partes):
    partes = partes or {"janelas": 5.0, "telas": 1.0}
    return {"pc": pc, "jarvis": sum(partes.values()), "partes": partes, "programas": CHROME if programas is None else programas}


def rodar(leituras, d=None, ini=T0, ctx="livre", passo=15, minutos=5):
    """leituras: lista de medidas. Devolve (avisos, dados)."""
    d = d or consumo.ler()
    out = [consumo.passo(d, ini + i * passo, x, ctx, 90, minutos) for i, x in enumerate(leituras)]
    return [a for a in out if a], d


# ------------------------------------------------------------------ episódios
def test_pico_curto_nao_avisa_e_fica_no_historico():
    avisos, d = rodar([m(30)] + [m(100)] * 8 + [m(20)] * 6)
    assert not avisos and d["aberto"] is None
    assert len(d["episodios"]) == 1 and d["episodios"][0]["causa"]["nome"] == "chrome.exe" and not d["episodios"][0]["avisado"]
    assert rodar([m(100)] * 2 + [m(20)] * 6)[1]["episodios"] == []  # 30 s nem entra


def test_episodio_longo_avisa_uma_vez_com_a_causa_medida():
    avisos, d = rodar([m(97)] * 240)  # uma hora no limite
    assert len(avisos) == 1
    texto, fechar = consumo.frase(avisos[0], T0 + 300)
    assert "97% há 5 minutos" in texto and "Google Chrome, com 36%" in texto and "Eu estou usando 6%" in texto and fechar == "chrome.exe"


def test_queda_rapida_no_meio_nao_vira_outro_episodio():
    leituras = ([m(98)] * 8 + [m(60)] * 2) * 12
    assert len(rodar(leituras)[0]) == 1


def test_reiniciar_o_jarvis_no_meio_nao_repete_o_aviso():
    avisos, d = rodar([m(97)] * 30)
    assert len(avisos) == 1
    consumo.gravar(d)
    consumo.reset_for_tests()  # o processo novo lê do arquivo
    assert rodar([m(97)] * 60, consumo.ler(), ini=T0 + 30 * 15 + 60)[0] == []


def test_mesmo_culpado_mais_tarde_nao_repete_e_outro_culpado_avisa():
    _, d = rodar([m(97)] * 30 + [m(10)] * 10)
    assert rodar([m(97)] * 40, d, ini=T0 + 3600)[0] == []
    outro = [{"name": "opera.exe", "cpu": 40.0}]
    assert len(rodar([m(10)] * 10 + [m(97, outro)] * 40, d, ini=T0 + 7200)[0]) == 1


def test_picos_repetidos_do_mesmo_culpado_viram_um_aviso_de_padrao():
    d, avisos = consumo.ler(), []
    for i in range(6):
        avisos += rodar([m(100)] * 8 + [m(10)] * 6, d, ini=T0 + i * 1800)[0]
    assert [a["motivo"] for a in avisos] == ["padrao"] and "Google Chrome" in consumo.frase(avisos[0], T0)[0]


def test_pc_suspenso_no_meio_fecha_o_episodio():
    _, d = rodar([m(97)] * 8)
    assert rodar([m(97)] * 8, d, ini=T0 + 7200)[0] == [] and len(d["episodios"]) == 1


# ------------------------------------------------------------------ a causa é a medida, nunca um palpite
def _frase(programas, **partes):
    avisos, _ = rodar([m(95, programas, **partes)] * 25)
    return consumo.frase(avisos[0], T0 + 300)


def test_causa_do_proprio_jarvis_e_assumida():
    texto, fechar = _frase([], janelas=22.0, telas=2.0)
    assert "Desta vez sou eu: ilha e janelas do app, com 22%" in texto and fechar is None


def test_peca_do_windows_e_nomeada_e_nunca_oferecida_para_fechar():
    texto, fechar = _frase([{"name": "MsMpEng.exe", "cpu": 40.0}])
    assert "antivírus do Windows, com 40%" in texto and "não mexo" in texto and fechar is None


def test_sem_culpado_unico_diz_que_esta_espalhado():
    texto, fechar = _frase([{"name": "chrome.exe", "cpu": 12.0}, {"name": "opera.exe", "cpu": 11.0}])
    assert "Não é um programa só: Google Chrome com 12% e Opera com 11%" in texto and fechar is None
    assert "Não achei um programa só" in _frase([], telas=0.2)[0]


# ------------------------------------------------------------------ medição
def test_foto_enxerga_este_processo_e_e_barata():
    f = consumo.foto()
    assert os.getpid() in f and f[os.getpid()]["mem"] > 0 and f[os.getpid()]["nome"]
    if os.name == "nt":
        ini = time.process_time()
        for _ in range(5):
            consumo.foto()
        assert time.process_time() - ini < 2  # o psutil gastava de 1 a 5 s em UMA


def _p(nome, pai, cpu, criado=1):
    return {"nome": nome, "pai": pai, "cpu": cpu, "mem": 0, "criado": criado}


def _processos(monkeypatch, linhas, pasta):
    def cwd(self):
        if pasta is None:
            raise PermissionError
        return str(pasta)

    monkeypatch.setattr("psutil.Process", lambda pid: type("P", (), {"cmdline": lambda self: linhas.get(pid, []), "cwd": cwd})())


def test_separa_o_jarvis_do_resto_do_pc(monkeypatch):
    eu = os.getpid()
    linhas = {50: ["pythonw", str(consumo.RAIZ / "desktop" / "jarvis_desktop.py")], 60: ["pythonw", "scripts/voice_listener.py", "--x"],
              70: ["python", "-m", "pytest", "tests/test_voice_listener.py", "voice_listener.py"]}  # testes do projeto não são o JARVIS
    _processos(monkeypatch, linhas, consumo.RAIZ)
    f = {eu: _p("python.exe", 1, 0), 50: _p("pythonw.exe", 1, 0), 51: _p("msedgewebview2.exe", 50, 0, 2), 52: _p("msedgewebview2.exe", 51, 0, 3),
         60: _p("pythonw.exe", 1, 0), 70: _p("python.exe", 1, 0), 80: _p("msedgewebview2.exe", 9, 0),
         90: _p("jogo.exe", 50, 0, 0)}  # mais velho que o "pai": o número foi reaproveitado
    donos = consumo.do_jarvis(f)
    assert donos == {eu: "telas", 50: "janelas", 51: "janelas", 52: "janelas", 60: "voz"}


def test_medidor_faz_a_conta_em_porcentagem_do_pc(monkeypatch):
    eu, nucleos = os.getpid(), os.cpu_count() or 1
    relogio = {"t": 100.0}
    fotos = [{eu: _p("python.exe", 1, 0.0), 90: _p("jogo.exe", 1, 5.0)},
             {eu: _p("python.exe", 1, 1.0 * nucleos), 90: _p("jogo.exe", 1, 5.0 + 4.0 * nucleos), 91: _p("velho.exe", 1, 9e6)}]
    monkeypatch.setattr(consumo, "foto", lambda caro: fotos.pop(0))
    monkeypatch.setattr(consumo.time, "monotonic", lambda: relogio["t"])
    med = consumo.Medidor()
    ociosos = [(100.0, 50.0), (110.0, 55.0)]
    monkeypatch.setattr(med, "_pc", lambda: ociosos.pop(0))
    assert med.medir() is None
    relogio["t"] += 10
    consumo.creditar("camera", 0.4 * nucleos)
    r = med.medir()
    assert r["pc"] == 50.0 and r["jarvis"] == pytest.approx(10, abs=0.1)
    assert r["partes"]["camera"] == pytest.approx(4, abs=0.1) and r["partes"]["telas"] == pytest.approx(6, abs=0.1)
    assert [p["name"] for p in r["programas"]] == ["jogo.exe"] and r["programas"][0]["cpu"] == pytest.approx(40, abs=0.1)


def _gastar(s=0.12):
    fim = time.thread_time() + s
    while time.thread_time() < fim:
        pass


def test_trabalho_em_thread_conta_para_a_parte_de_quem_pediu():
    from core import runtime

    async def sync_loop():
        await asyncio.to_thread(_gastar)

    async def pedido():
        consumo.marcar("ia")
        await asyncio.to_thread(_gastar)

    async def cena():
        consumo.instalar(asyncio.get_running_loop())
        await asyncio.gather(runtime.track_service(sync_loop()), asyncio.create_task(pedido()),
                             asyncio.to_thread(consumo.conta("camera")(_gastar)))

    asyncio.run(cena())
    assert all(consumo._segundos.get(k, 0) >= 0.08 for k in ("sync", "ia", "camera"))  # noqa: SLF001
    assert consumo._segundos.get("telas", 0) < 0.08  # noqa: SLF001 - a câmera não conta duas vezes


def test_executor_devolve_resultado_e_erro_como_antes():
    async def cena():
        consumo.instalar(asyncio.get_running_loop())
        assert await asyncio.to_thread(lambda a, b=1: a + b, 2, b=3) == 5
        with pytest.raises(ValueError):
            await asyncio.to_thread(int, "x")

    asyncio.run(cena())


# ------------------------------------------------------------------ entrega
@pytest.fixture
def entregas(monkeypatch):
    out = []

    async def aviso(kind, text, **k):
        out.append((kind, text))
        return "falar"

    monkeypatch.setattr(watchers, "deliver_alert", aviso)
    return out


@pytest.mark.parametrize("ctx", ["gamer", "partida", "estudio", "jogo"])
def test_no_jogo_e_na_gravacao_fica_para_o_resumo(entregas, ctx):
    avisos, _ = rodar([m(97)] * 25, ctx=ctx)
    asyncio.run(sg._alert_cpu(avisos[0], ctx, T0 + 300))  # noqa: SLF001
    asyncio.run(sg._alert_ram("ram_suave", 88, ctx))  # noqa: SLF001
    assert entregas == []
    guardados = [r for r in atencao.retidos() if r["cat"] == "pc"]
    assert guardados and all(r["ctx"] == ctx for r in guardados)


def test_memoria_suave_no_jogo_guarda_uma_frase_calma(entregas):
    asyncio.run(sg._alert_ram("ram_suave", 88, "gamer"))  # noqa: SLF001
    texto = atencao.retidos()[-1]["texto"]
    assert "88% enquanto o senhor jogava" in texto and "Nada urgente" in texto and "quase cheia" not in texto


def test_memoria_a_ponto_de_travar_avisa_ate_no_jogo(entregas, monkeypatch):
    monkeypatch.setattr(sg, "processes", lambda: [])
    asyncio.run(sg._alert_ram("ram", 93, "gamer"))  # noqa: SLF001
    assert entregas == []
    asyncio.run(sg._alert_ram("ram", 97, "gamer"))  # noqa: SLF001
    assert [k for k, _ in entregas] == ["cpu_high"]


def test_so_um_vigia_mede_o_processador(monkeypatch):
    assert not hasattr(triggers, "rule_cpu_high")  # antes eram dois avisando do mesmo pico
    r = sg._Rodada()  # noqa: SLF001
    monkeypatch.setattr(r.medidor, "medir", lambda: m(97))
    monkeypatch.setattr(consumo, "contexto", lambda: "livre")
    relogio = {"t": T0}
    monkeypatch.setattr(sg.time, "time", lambda: relogio["t"])

    def girar(vigiar, **regra):
        out = []
        for _ in range(30):
            relogio["t"] += 15
            out.append(r.ler(vigiar, {"enabled": True, "threshold": 90, "minutes": 5, **regra})["cpu"])
        return [x for x in out if x]

    assert len(girar(True)) == 1
    assert consumo.ler()["medias"]  # a média do dia vai junto


@pytest.mark.parametrize("vigia,regra", [(False, True), (True, False)])
def test_religar_com_o_processador_ainda_alto_avisa_uma_vez(monkeypatch, vigia, regra):
    r = sg._Rodada()  # noqa: SLF001
    monkeypatch.setattr(r.medidor, "medir", lambda: m(97))
    monkeypatch.setattr(consumo, "contexto", lambda: "livre")
    relogio = {"t": T0}
    monkeypatch.setattr(sg.time, "time", lambda: relogio["t"])

    def girar(vigiar, ligada):
        out = []
        for _ in range(30):
            relogio["t"] += 15
            out.append(r.ler(vigiar, {"enabled": ligada, "threshold": 90, "minutes": 5})["cpu"])
        return [x for x in out if x]

    assert girar(vigia, regra) == []
    assert not consumo.ler()["aberto"]["avisado"] and consumo.ler()["avisos"] == {}
    assert len(girar(True, True)) == 1


def test_vigia_desligado_continua_medindo_sem_avisar(monkeypatch):
    r = sg._Rodada()  # noqa: SLF001
    monkeypatch.setattr(r.medidor, "medir", lambda: m(97))
    monkeypatch.setattr(consumo, "contexto", lambda: "livre")
    relogio = {"t": T0}
    monkeypatch.setattr(sg.time, "time", lambda: relogio["t"])
    for _ in range(30):
        relogio["t"] += 15
        assert r.ler(False, {"enabled": True, "threshold": 90, "minutes": 5})["cpu"] is None
    assert consumo.ler()["aberto"]["n"] == 30


def test_a_regra_salva_em_configuracoes_continua_valendo():
    prefs.update(triggers={"cpu_high": {"enabled": True, "threshold": 80, "minutes": 2}})
    assert triggers.merged_config(prefs.get_all()["triggers"])["cpu_high"] == {"enabled": True, "threshold": 80, "minutes": 2}


# ------------------------------------------------------------------ perguntas e autodiagnóstico
@pytest.mark.parametrize("frase,nome", [
    ("quanto você está pesando?", "peso_do_jarvis"), ("o que está pesando no Jarvis?", "peso_do_jarvis"), ("você está pesado?", "peso_do_jarvis"),
    ("quais foram os picos do processador?", "picos_do_processador"), ("por que o processador subiu?", "picos_do_processador"),
    ("o que está pesando no PC?", "programas_pesados"), ("jarvis, o que está pesando no pc?", "programas_pesados"),
    ("como está o uso do processador?", "recursos_do_pc")])
def test_frases(real_skills, frase, nome):
    norm = router.normalize(frase) if hasattr(router, "normalize") else sg._norm(frase)  # noqa: SLF001
    achou = registry.match(norm, frase)
    assert achou and achou[0].name == nome


def test_respostas_dizem_so_o_que_foi_medido(real_skills, monkeypatch):
    monkeypatch.setattr(consumo, "agora_mesmo", lambda espera_s=2.0: m(40))
    r = asyncio.run(router.try_fast_path("quanto você está pesando?"))
    assert "Estou usando 6,0% do processador" in r.speech and "Google Chrome, com 36%" in r.speech
    assert "nenhum pico" in asyncio.run(router.try_fast_path("quais foram os picos do processador?")).speech
    _, d = rodar([m(100)] * 8 + [m(10)] * 6, ini=time.time() - 3600, ctx="partida")
    consumo.gravar(d)
    r = asyncio.run(router.try_fast_path("quais foram os picos do processador?"))
    assert "Google Chrome" in r.speech and "jogando" in r.cards[0]["data"]["rows"][0]["value"]


def test_autodiagnostico_separa_o_jarvis_do_pc():
    assert asyncio.run(autodiagnostico.ver_peso(False))[0]["status"] == autodiagnostico.NAO_SEI  # não medi: não digo "ok"
    consumo.ULTIMA.update(em=time.time(), m=m(70))
    d = consumo.ler()
    for _ in range(30):
        consumo.somar_media(d, time.time(), "jogando", m(70))
    consumo.gravar(d)
    itens = {x["id"]: x for x in asyncio.run(autodiagnostico.ver_peso(False))}
    assert "ilha e janelas do app 5,0%" in itens["peso"]["detalhe"] and itens["peso"]["status"] == "ok"
    assert "fora do JARVIS, quem mais usa é Google Chrome, com 36%" in itens["peso_pc"]["detalhe"]
    assert itens["peso_medio"]["detalhe"] == "jogando 6,0%"
    consumo.ULTIMA["m"] = m(70, janelas=20.0)
    assert asyncio.run(autodiagnostico.ver_peso(False))[0]["status"] == autodiagnostico.ATENCAO


def test_media_por_situacao():
    d = consumo.ler()
    for v in (2.0, 4.0):
        consumo.somar_media(d, T0, "espera", m(10, [], janelas=v))
    assert consumo.media(d, "espera")["jarvis"] == pytest.approx(3.0) and consumo.media(d, "jogando") is None


# ------------------------------------------------------------------ revisão dos PRs 231 e 233
def test_peso_espalhado_no_jarvis_diz_o_total_e_a_maior_parte():
    avisos, d = rodar([m(95, [], janelas=8.0, voz=7.0, sync=6.0)] * 25)
    texto, _ = consumo.frase(avisos[0], T0 + 300)
    assert "sou eu, com 21% somando tudo; a maior parte é ilha e janelas do app, com 8%" in texto and "Recolha a ilha" not in texto
    assert list(d["avisos"]) == ["jarvis:conjunto"]
    # a ilha sozinha, no mesmo dia, ainda avisa: a chave dela não foi gasta
    assert len(rodar([m(10)] * 10 + [m(95, [], janelas=25.0)] * 30, d, ini=T0 + 3600)[0]) == 1
    assert consumo.nome_da_causa(avisos[0]["causa"]) == "o próprio JARVIS (várias partes)"


@pytest.mark.parametrize("ctx", ["livre", "gamer"])
def test_programa_que_da_para_fechar_leva_a_acao_no_texto(monkeypatch, ctx):
    entregue = {}

    async def aviso(kind, text, **k):
        entregue.update(texto=text, fala=k["fala"])

    monkeypatch.setattr(watchers, "deliver_alert", aviso)
    avisos, _ = rodar([m(97)] * 25, ctx=ctx)
    asyncio.run(sg._alert_cpu(avisos[0], ctx, T0 + 300))  # noqa: SLF001
    if ctx == "gamer":
        entregue["texto"] = atencao.retidos()[-1]["texto"]
    else:
        assert "Quer que eu feche?" in entregue["fala"] and sg.ACAO_FECHAR not in entregue["fala"]
    assert sg.ACAO_FECHAR in entregue["texto"] and "Quer que eu feche" not in entregue["texto"]


def test_camera_e_sincronizacao_ao_mesmo_tempo_nao_contam_duas_vezes():
    async def cena():
        consumo.instalar(asyncio.get_running_loop())

        async def sync():
            consumo.marcar("sync")
            await asyncio.to_thread(_gastar, 0.4)

        await asyncio.gather(asyncio.create_task(sync()), asyncio.to_thread(consumo.conta("camera")(_gastar), 0.4))

    ini = time.process_time()
    asyncio.run(cena())
    total, s = time.process_time() - ini, consumo._segundos  # noqa: SLF001
    assert s["camera"] == pytest.approx(0.4, abs=0.12) and s["sync"] == pytest.approx(0.4, abs=0.12)  # antes, a câmera levava ~0,8
    assert s["camera"] + s["sync"] <= total + 0.1


def test_threads_do_opencv_contam_para_a_camera_uma_vez_so():
    antes, depois = ({1: 5.0, 2: 1.0, 9: 7.0}, set()), ({1: 6.0, 2: 1.5, 3: 0.5}, set())  # a 9 morreu no meio: fica em "telas"
    assert consumo._fora_do_python(antes, depois) == pytest.approx(2.0)  # noqa: SLF001


@pytest.mark.parametrize("total,gastos", [(10, {"camera": 4, "sync": 3}), (10, {"camera": 12, "sync": 8}), (0, {"camera": 2}), (5, {}), (0, {})])
def test_rateio_do_backend_fecha_com_o_total(total, gastos):
    r = consumo.ratear(total, gastos)
    assert sum(r.values()) == pytest.approx(total) and all(v >= 0 for v in r.values())
    if total == 10 and gastos["camera"] == 12:
        assert r["camera"] == pytest.approx(6) and r["sync"] == pytest.approx(4)  # nenhum engole o outro


@pytest.mark.skipif(os.name != "nt", reason="a leitura direta é do Windows")
def test_leitura_que_nao_volta_avisa_uma_vez_e_nao_usa_o_psutil(monkeypatch, caplog):
    chamadas = []
    monkeypatch.setattr(consumo.ctypes, "WinDLL", lambda nome: chamadas.append(nome) or (_ for _ in ()).throw(OSError("negado")))
    monkeypatch.setattr("psutil.process_iter", lambda *a: pytest.fail("caro demais para cada 15 s"))
    relogio = {"t": 1000.0}
    monkeypatch.setattr(consumo.time, "monotonic", lambda: relogio["t"])
    med = consumo.Medidor()
    lidas = []
    for _ in range(240):  # uma hora
        lidas.append(med.medir())
        relogio["t"] += 15
    assert len(chamadas) <= 7 and sum("leitura direta" in r.message for r in caplog.records) == 1
    assert lidas[0] is None and all(x["degradado"] and x["partes"] == {} for x in lidas[1:])
    consumo.ULTIMA.update(em=time.time(), m=lidas[-1])
    itens = {x["id"]: x for x in asyncio.run(autodiagnostico.ver_peso(False))}
    assert itens["peso"]["status"] == autodiagnostico.NAO_SEI and "medição parcial" in itens["medidor"]["detalhe"]
    monkeypatch.undo()
    consumo.FALHA["proxima"] = 0.0
    assert consumo.foto(False) and not consumo.degradada()  # voltou sozinho


def test_medicao_parcial_nao_inventa_causa_nem_entra_na_media():
    parcial = {"pc": 97.0, "jarvis": 0.0, "partes": {}, "programas": [], "degradado": True}
    avisos, d = rodar([parcial] * 25)
    assert "não me deixou ver qual programa" in consumo.frase(avisos[0], T0 + 300)[0]
    consumo.somar_media(d, T0, "espera", parcial)
    assert d["medias"] == {}
    misto, _ = rodar([m(97)] * 10 + [parcial] * 15)
    assert misto[0]["causa"]["pct"] == 36  # a média é só de quando mediu


def test_episodio_fechado_por_buraco_tambem_ve_o_padrao():
    d, avisos = consumo.ler(), []
    for i in range(4):  # quatro picos, e o PC suspende logo depois de cada um
        avisos += rodar([m(100)] * 8, d, ini=T0 + i * 1800)[0]
    assert [a["motivo"] for a in avisos] == ["padrao"] and avisos[0]["vezes"] == 3


def test_historico_guarda_o_contexto_de_quase_todo_o_pico():
    d = consumo.ler()
    for i in range(12):
        consumo.passo(d, T0 + i * 15, m(100), "livre" if i < 2 else "partida" if i < 10 else "estudio", 90, 5)
    for i in range(12, 18):
        consumo.passo(d, T0 + i * 15, m(10), "estudio", 90, 5)
    e = d["episodios"][0]
    assert (e["ctx"], e["ctx_ini"], e["ctx_fim"]) == ("partida", "livre", "estudio")
    assert consumo.contexto_do_pico(e) == "jogando; começou em uso normal e terminou gravando"
    assert consumo.contexto_do_pico({"ctx": "partida"}) == "jogando"  # os gravados antes desta versão


@pytest.mark.parametrize("partes,acao", [({"janelas": 20.0}, "Recolha a ilha"), ({"camera": 20.0, "janelas": 3.0}, "Desligue o vigia da câmera"),
                                        ({"sync": 20.0}, "Reinicie o JARVIS"), ({"janelas": 7.0, "voz": 7.0, "sync": 6.0}, "Reinicie o JARVIS")])
def test_autodiagnostico_sugere_a_acao_da_parte_que_pesa(partes, acao):
    consumo.ULTIMA.update(em=time.time(), m=m(70, **partes))
    peso = asyncio.run(autodiagnostico.ver_peso(False))[0]
    assert acao in str(peso) and ("Recolha a ilha" in str(peso)) == (acao == "Recolha a ilha")


@pytest.mark.parametrize("args,script", [
    ("-u voice_listener.py", "voice_listener.py"), ("voice_listener.py -m x -c y", "voice_listener.py"), ("-um pytest voice_listener.py", ""),
    ("-m voice_listener.py", ""), ("-c voice_listener.py", ""), ("-Ic voice_listener.py", ""), ("-X utf8 voice_listener.py", "voice_listener.py"),
    ("-Xutf8 -W ignore voice_listener.py", "voice_listener.py"), ("-uX utf8 voice_listener.py", "voice_listener.py"),
    ("--check-hash-based-pycs always voice_listener.py", "voice_listener.py"), ("outro.py voice_listener.py", "outro.py"), ("- voice_listener.py", ""), ("", "")])
def test_acha_o_script_como_o_python_acha(args, script):
    assert consumo._script(["python", *args.split()]) == script  # noqa: SLF001


@pytest.mark.parametrize("linha,pasta,parte", [
    (["voice_listener.py"], consumo.RAIZ / "scripts", "voz"),
    (["-u", "voice_listener.py", "-m", "x"], consumo.RAIZ / "scripts", "voz"),
    (["voice_listener.py"], consumo.RAIZ.parent, ""),
    ([str(consumo.RAIZ / "desktop" / "jarvis_desktop.py"), "--bloqueio"], consumo.RAIZ.parent, "janelas"),
    ([str(consumo.RAIZ.parent / "outro" / "scripts" / "guardiao.py")], consumo.RAIZ, ""),
    (["voice_listener.py"], None, "voz")])  # sem permissão para ver a pasta: fica valendo o nome
def test_so_conta_o_arquivo_desta_instalacao(monkeypatch, linha, pasta, parte):
    _processos(monkeypatch, {7: ["pythonw", *linha]}, pasta)
    assert consumo._parte_do_processo(7) == parte  # noqa: SLF001


def test_os_scripts_do_jarvis_existem_onde_o_medidor_procura():
    assert all((consumo.RAIZ / rel).is_file() for rel in consumo.SCRIPTS)


# ------------------------------------------------------------------ revisão dos PRs 234 e 235
def test_thread_curta_que_morre_no_meio_nao_cai_na_camera():
    import threading

    def camera():
        t = threading.Thread(target=_gastar, args=(0.4,))  # nasce e acaba enquanto a câmera trabalha
        t.start()
        t.join()
        _gastar(0.1)

    consumo.conta("camera")(camera)()
    assert consumo._segundos["camera"] < 0.25  # noqa: SLF001 - antes, levava os 0,5


@pytest.mark.skipif(os.name != "nt", reason="lista de threads do Windows")
def test_a_lista_de_threads_ve_as_do_python_e_as_de_fora():
    import threading

    pronto, fim = threading.Event(), threading.Event()
    t = threading.Thread(target=lambda: (_gastar(0.2), pronto.set(), fim.wait(5)))
    t.start()
    pronto.wait(5)
    todas, (fora, do_python) = consumo._threads(), consumo._marco()  # noqa: SLF001
    fim.set()
    t.join()
    assert todas[t.native_id] >= 0.15 and threading.get_native_id() in todas and t.native_id not in fora and t.native_id in do_python


def test_sem_a_lista_de_threads_a_camera_conta_so_a_dela(monkeypatch):
    monkeypatch.setattr(consumo, "_threads", lambda: (_ for _ in ()).throw(OSError("negado")))
    assert consumo.conta("camera")(lambda: 7)() == 7


@pytest.mark.parametrize("exe,parte", [(consumo.RAIZ / "data" / "desktop" / "JARVIS.exe", "janelas"), (consumo.RAIZ.parent / "Jogos" / "jarvis.exe", ""),
                                       (consumo.RAIZ.parent / (consumo.RAIZ.name + "2") / "jarvis.exe", ""), (None, "")])
def test_jarvis_exe_de_outra_pasta_nao_e_o_jarvis(monkeypatch, exe, parte):
    def caminho(self):
        if exe is None:
            raise PermissionError
        return str(exe)

    monkeypatch.setattr("psutil.Process", lambda pid: type("P", (), {"exe": caminho})())
    donos = consumo.do_jarvis({50: _p("JARVIS.exe", 1, 0), 51: _p("msedgewebview2.exe", 50, 0, 2)})
    assert donos == ({50: parte, 51: parte} if parte else {})


@pytest.mark.parametrize("ctx,trecho", [("gamer", "enquanto o senhor jogava"), ("partida", "enquanto o senhor jogava"), ("estudio", "durante a gravação"),
                                        ("jogo", "com um programa em tela cheia")])
def test_frase_da_memoria_suave_em_cada_contexto_calado(entregas, ctx, trecho):
    asyncio.run(sg._alert_ram("ram_suave", 88, ctx))  # noqa: SLF001
    assert f"a memória ficou em 88% {trecho}. Nada urgente" in atencao.retidos()[-1]["texto"]
    assert set(sg.DURANTE) == consumo.CALADO


def test_leitura_velha_com_o_medidor_parcial_ainda_diz_que_e_parcial():
    consumo.ULTIMA.update(em=time.time() - 600, m=m(70))
    consumo.FALHA.update(desde=time.time() - 900)
    itens = {x["id"]: x for x in asyncio.run(autodiagnostico.ver_peso(False))}
    assert itens["peso"]["status"] == autodiagnostico.NAO_SEI and "medição parcial" in itens["medidor"]["detalhe"]


@pytest.mark.parametrize("partes", [{"janelas": 4.0}, {"janelas": 0.0}])
def test_peso_baixo_ou_zero_nao_sugere_acao(partes):
    consumo.ULTIMA.update(em=time.time(), m=m(70, **partes))
    peso = asyncio.run(autodiagnostico.ver_peso(False))[0]
    assert peso["status"] == autodiagnostico.OK and peso["acao"] == ""


def test_picos_com_o_vigia_desligado_contam_para_o_padrao_depois_de_religar():
    d, avisos = consumo.ler(), []

    def pico(i, avisar):
        for j, x in enumerate([m(100)] * 8 + [m(10)] * 6):
            a = consumo.passo(d, T0 + i * 1800 + j * 15, x, "livre", 90, 5, avisar=avisar)
            if a:
                avisos.append(a)

    for i in range(4):
        pico(i, False)
    assert avisos == [] and d["avisos"] == {}
    pico(4, True)  # religou: só um pico novo faz falar, e uma vez
    pico(5, True)
    assert [(a["motivo"], a["vezes"]) for a in avisos] == [("padrao", 5)]


# ------------------------------------------------------------------ revisão do #236
@pytest.fixture
def nativas(monkeypatch):
    """Threads nativas de mentira: cada leitura da lista consome a próxima da fila (uma exceção = o Windows não deixou)."""
    fila = []

    def le():
        x = fila.pop(0)
        if isinstance(x, Exception):
            raise x
        return x

    monkeypatch.setattr(consumo, "_threads", le)
    monkeypatch.setattr(consumo, "MARCO_VEZES", 1)  # aqui uma falha é a leitura que falhou de vez
    return fila


@pytest.mark.parametrize("leituras,vale", [
    ([OSError("negado"), {901: 5000.0}], 0.0),  # falhou só no começo: antes, a câmera levava as 5000 s de vida da thread
    ([{901: 5000.0}, OSError("negado")], 0.0),
    ([{}, {901: 0.5}], 0.5),  # não havia nenhuma, e nasceu uma: é da câmera
    ([{901: 5000.0}, {901: 5000.7}], 0.7),
    ([{901: 5000.0, 902: 3.0}, {901: 5000.2}], 0.2),  # a 902 saiu
])
def test_falha_num_marco_e_diferente_de_nenhuma_thread(nativas, leituras, vale):
    nativas.extend(leituras)
    antes = consumo._segundos.get("camera", 0.0)  # noqa: SLF001
    consumo.conta("camera")(lambda: None)()
    assert consumo._segundos.get("camera", 0.0) - antes == pytest.approx(vale, abs=0.05)  # noqa: SLF001


def test_dois_trabalhos_ao_mesmo_tempo_nao_contam_o_mesmo_trecho_e_a_falha_no_meio_nao_perde(nativas):
    import threading

    def cena(leituras):
        nativas.extend(leituras)
        antes = consumo._segundos.get("camera", 0.0)  # noqa: SLF001
        dentro, sai = threading.Event(), threading.Event()
        t = threading.Thread(target=consumo.conta("camera")(lambda: (dentro.set(), sai.wait(5))))
        t.start()
        dentro.wait(5)
        consumo.conta("camera")(lambda: None)()  # entra e sai enquanto o outro trabalha
        sai.set()
        t.join()
        assert not nativas and consumo._nativo["ativos"] == 0  # noqa: SLF001
        return consumo._segundos.get("camera", 0.0) - antes  # noqa: SLF001

    assert cena([{901: 10.0}, {901: 11.0}, {901: 13.0}]) == pytest.approx(3.0, abs=0.05)
    assert cena([{901: 10.0}, OSError("negado"), {901: 13.0}]) == pytest.approx(3.0, abs=0.05)


def test_thread_do_python_que_termina_na_hora_da_leitura_nao_vira_camera():
    assert consumo._fora_do_python(({}, {77}), ({77: 40.0}, set())) == 0  # noqa: SLF001


def test_credito_grande_de_uma_vez_e_pago_nas_leituras_seguintes():
    med = consumo.Medidor()
    soma = {}
    for i, novos in enumerate([{"sync": 10.0}, {}, {}, {}]):  # um trabalho de 10 s creditado no fim; o backend gasta 4 s por leitura
        for k, v in med._dividir(4.0, novos, 1000.0 + 15 * i).items():  # noqa: SLF001
            soma[k] = soma.get(k, 0.0) + v
    assert soma["sync"] == pytest.approx(10.0) and sum(soma.values()) == pytest.approx(16.0)
    med._dividir(1.0, {"sync": 50.0}, 2000.0)  # noqa: SLF001
    assert med._dividir(4.0, {}, 2000.0 + consumo.DEVE_S)["telas"] == 4.0  # noqa: SLF001 - velho demais


def test_medida_cara_e_uma_so_para_quem_pergunta_junto(monkeypatch):
    fotos, relogio = [], {"t": 5000.0}
    monkeypatch.setattr(consumo, "foto", lambda caro=True: fotos.append(caro) or {})
    monkeypatch.setattr(consumo.time, "monotonic", lambda: relogio["t"])
    monkeypatch.setattr(consumo.time, "sleep", lambda s: relogio.update(t=relogio["t"] + s))
    monkeypatch.setitem(consumo._caro, "m", None)  # noqa: SLF001
    monkeypatch.setitem(consumo.FALHA, "desde", time.time())
    consumo.agora_mesmo()
    consumo.agora_mesmo()
    assert len(fotos) == 2
    relogio["t"] += consumo.CARO_VALE_S
    consumo.agora_mesmo()
    assert len(fotos) == 4
    monkeypatch.setitem(consumo.FALHA, "desde", 0.0)  # a leitura barata voltou: mede de novo sempre
    consumo.agora_mesmo()
    assert len(fotos) == 6


def test_medida_completa_nao_diz_que_so_ve_o_total(monkeypatch):
    monkeypatch.setitem(consumo.FALHA, "desde", time.time() - 900)
    monkeypatch.setitem(consumo.ULTIMA, "em", 0.0)
    monkeypatch.setattr(consumo, "agora_mesmo", lambda: m(70))
    itens = {x["id"]: x for x in asyncio.run(autodiagnostico.ver_peso(True))}
    assert itens["peso"]["status"] == autodiagnostico.OK and "é completa" in itens["medidor"]["detalhe"]


@pytest.mark.skipif(os.name != "nt", reason="só no Windows")
def test_python_de_32_bits_diz_a_causa_e_o_caminho(monkeypatch):
    calc = consumo.struct.calcsize
    monkeypatch.setattr(consumo.struct, "calcsize", lambda f: 4 if f == "P" else calc(f))
    monkeypatch.setattr(consumo, "FALHA", {"desde": 0.0, "proxima": 0.0, "espera": 0.0})
    assert consumo.foto(False) is None and consumo.degradada()
    monkeypatch.setenv("PROCESSOR_ARCHITEW6432", "AMD64")
    causa, resolver = consumo.por_que_parcial()
    assert "32 bits" in causa and "64 bits" in resolver and resolver.index("Parar-JARVIS") < resolver.index("venv")
    aviso = {"motivo": "longo", "ep": {"pc": 970, "n": 10, "ini": T0}, "causa": {"tipo": "sem_medida", "eu": 0}}
    assert "32 bits" in consumo.frase(aviso, T0 + 300)[0]
    monkeypatch.delenv("PROCESSOR_ARCHITEW6432")  # o Windows também é de 32: trocar o Python não resolveria
    causa, resolver = consumo.por_que_parcial()
    assert "este Windows é de 32" in causa and "64 bits" not in resolver and "venv" not in resolver
    assert "32 bits" not in consumo.frase(aviso, T0 + 300)[0]


def test_nao_sei_quem_e_nao_cala_o_culpado_que_aparece_depois():
    parcial = {"pc": 97.0, "jarvis": 0.0, "partes": {}, "programas": [], "degradado": True}
    avisos, d = rodar([parcial] * 25 + [m(97)] * 30)
    assert [a["causa"]["tipo"] for a in avisos] == ["sem_medida", "programa"]
    # outro pico sem medida, duas horas depois, também avisa; na mesma hora, não
    assert not rodar([parcial] * 25, d, ini=T0 + 1800)[0]
    assert len(rodar([parcial] * 25, d, ini=T0 + 2 * 3600)[0]) == 1


def test_sem_conseguir_medir_nao_diz_zero(real_skills, monkeypatch):
    from core.skills import SkillContext, registry

    monkeypatch.setattr(consumo, "agora_mesmo", lambda: {"pc": 0.0, "jarvis": 0.0, "partes": {}, "programas": [], "degradado": True})
    assert "Não consegui medir" in registry.get("peso_do_jarvis").handler(SkillContext(message="", norm="")).speech


# ------------------------------------------------------------------ revisão do #242
def test_credito_novo_de_outra_parte_nao_renova_a_divida_velha():
    med, pago, fim = consumo.Medidor(), {}, int(consumo.DEVE_S // 15)
    for i in range(fim * 3):  # uma varredura de 500 s creditada no começo, e um pouco de "sync" a cada leitura
        out = med._dividir(1.0, {"varredura": 500.0} if i == 0 else {"sync": 0.1}, 1000.0 + 15 * i)  # noqa: SLF001
        pago[i] = out.get("varredura", 0.0)
    assert pago[fim - 1] > 0 and all(pago[i] == 0 for i in range(fim, fim * 3))
    assert med._dividir(1.0, {}, 1000.0 + 15 * fim * 3).get("telas", 0) > 0.5  # noqa: SLF001


def test_divida_paga_o_credito_mais_antigo_primeiro():
    med = consumo.Medidor()
    med._dividir(0.0, {"sync": 4.0}, 0.0)  # noqa: SLF001
    med._dividir(3.0, {"sync": 4.0}, 100.0)  # noqa: SLF001
    assert med.deve["sync"] == [(consumo.DEVE_S, pytest.approx(1.0)), (100.0 + consumo.DEVE_S, pytest.approx(4.0))]


def test_falha_total_nao_fica_guardada_nem_vira_zero(monkeypatch):
    monkeypatch.setattr(consumo.time, "sleep", lambda s: None)
    monkeypatch.setitem(consumo.FALHA, "desde", time.time())
    monkeypatch.setattr(consumo.Medidor, "medir", lambda self: 1 / 0)
    assert consumo.agora_mesmo()["pc"] is None and consumo._caro["m"] is None  # noqa: SLF001
    itens = {x["id"]: x for x in asyncio.run(autodiagnostico.ver_peso(True))}
    assert itens["peso_pc"]["status"] == autodiagnostico.NAO_SEI and "0%" not in itens["peso_pc"]["detalhe"]
    monkeypatch.setattr(consumo.Medidor, "medir", lambda self: m(70))
    assert consumo.agora_mesmo()["pc"] == 70  # logo depois, sem esperar os 30 s


def test_so_o_total_continua_dizendo_o_total(monkeypatch):
    monkeypatch.setattr(consumo, "agora_mesmo", lambda: {"pc": 42.0, "jarvis": 0.0, "partes": {}, "programas": [], "degradado": True})
    itens = {x["id"]: x for x in asyncio.run(autodiagnostico.ver_peso(True))}
    assert itens["peso_pc"]["detalhe"] == "processador em 42%"


def test_marco_que_falha_uma_vez_tenta_de_novo(nativas, monkeypatch):
    monkeypatch.setattr(consumo, "MARCO_VEZES", 3)
    nativas.extend([OSError("x"), {901: 5000.0}, OSError("x"), OSError("x"), {901: 5000.7}])
    consumo.conta("camera")(lambda: None)()
    assert not nativas and consumo._segundos["camera"] == pytest.approx(0.7, abs=0.05)  # noqa: SLF001


def test_quem_comeca_depois_de_um_marco_perdido_marca_o_comeco(nativas):
    nativas.extend([OSError("x"), {901: 5000.0}, {901: 5000.4}, {901: 5000.9}])
    consumo.conta("camera")(consumo.conta("camera")(lambda: None))()
    assert consumo._segundos["camera"] == pytest.approx(0.9, abs=0.05)  # noqa: SLF001


def test_muitos_ao_mesmo_tempo_contam_as_nativas_uma_vez_so(monkeypatch):
    """A thread nativa gasta 1 s a cada leitura: o total creditado é o que ela andou, com 8 trabalhos simultâneos."""
    import threading

    lido, largada = [], threading.Barrier(8)

    def le():
        lido.append({901: 5000.0 + len(lido)})
        return lido[-1]

    monkeypatch.setattr(consumo, "_threads", le)

    @consumo.conta("camera")
    def trabalho():
        largada.wait(5)

    ts = [threading.Thread(target=trabalho) for _ in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(10)
    assert consumo._nativo["ativos"] == 0 and len(lido) == 9  # noqa: SLF001
    assert consumo._segundos["camera"] == pytest.approx(8.0, abs=0.2)  # noqa: SLF001


def test_perguntas_simultaneas_dividem_a_mesma_medida(monkeypatch):
    import threading

    fotos = []
    monkeypatch.setitem(consumo.FALHA, "desde", time.time())
    monkeypatch.setattr(consumo.Medidor, "medir", lambda self: fotos.append(1) or m(50))
    respostas = []
    ts = [threading.Thread(target=lambda: respostas.append(consumo.agora_mesmo(0.05))) for _ in range(5)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(10)
    assert len(fotos) == 2 and len(respostas) == 5
    respostas[0]["partes"].clear()
    assert respostas[1]["partes"]  # cada um com a sua cópia


def test_o_reset_limpa_a_medida_guardada_e_o_marco():
    consumo._caro.update(em=time.monotonic(), m=m(1))  # noqa: SLF001
    consumo._nativo.update(ativos=2, marco=({}, set()))  # noqa: SLF001
    consumo.reset_for_tests()
    assert consumo._caro["m"] is None and consumo._nativo == {"ativos": 0, "marco": None}  # noqa: SLF001
