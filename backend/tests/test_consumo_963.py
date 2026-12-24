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


def test_separa_o_jarvis_do_resto_do_pc(monkeypatch):
    eu = os.getpid()
    linhas = {50: ["pythonw", "C:\\JARVIS\\desktop\\jarvis_desktop.py"], 60: ["pythonw", "scripts/voice_listener.py", "--x"],
              70: ["python", "-m", "pytest", "tests/test_voice_listener.py", "voice_listener.py"]}  # testes do projeto não são o JARVIS
    monkeypatch.setattr("psutil.Process", lambda pid: type("P", (), {"cmdline": lambda self: linhas.get(pid, [])})())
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
    monkeypatch.setattr(consumo, "foto", lambda: fotos.pop(0))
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
