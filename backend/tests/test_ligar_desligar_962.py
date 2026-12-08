"""V9.6.2 (pedido do usuário): ao ligar o PC, o app abre na tela de bloqueio e o JARVIS avisa que o sistema ligou;
ao desligar, ele diz "Sistema desligando, senhor." Nada disso pode disparar numa religada comum.

O Windows entra sempre como falso: nenhum teste cria janela, toca som ou lê o registro de verdade.
"""
import asyncio
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

from modules import access, ligar_desligar, prefs, primeiro_uso

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import guardiao  # noqa: E402
import ligar_jarvis  # noqa: E402


def _marca(chave="1733640000", at=None, via="atalho"):
    ligar_desligar.LOGS.mkdir(parents=True, exist_ok=True)
    (ligar_desligar.LOGS / ligar_desligar.MARCA).write_text(
        json.dumps({"at": at if at is not None else time.time(), "chave": chave, "via": via}), encoding="utf-8")


def _ligar(**kw):
    falas = []

    async def falar(texto):
        falas.append(texto)

    async def pronto():
        return True

    dita = asyncio.run(ligar_desligar.ao_ligar(boot=kw.pop("boot", time.time() - 120), pronto=pronto, falar=falar, **kw))
    return dita, falas


# --------------------------------------------------------------------------- a decisão de falar ao ligar
def test_so_anuncia_uma_vez_por_entrada_no_windows():
    agora = 10_000.0
    marca = {"at": agora - 30, "chave": "A", "via": "atalho"}
    assert ligar_desligar.deve_anunciar(marca, {}, agora, boot=agora - 90) is True
    assert ligar_desligar.deve_anunciar(marca, {"ultima_chave": "A"}, agora) is False  # já anunciada (religada)
    assert ligar_desligar.deve_anunciar(None, {}, agora) is False  # sem marca: Iniciar manual, botão LIGAR...
    assert ligar_desligar.deve_anunciar({"at": agora - 30}, {}, agora) is False  # marca sem chave
    velha = {"at": agora - ligar_desligar.MARCA_VALE_S - 1, "chave": "B"}
    assert ligar_desligar.deve_anunciar(velha, {}, agora) is False  # o guardião religou muito depois
    antes_do_boot = {"at": agora - 300, "chave": "C"}
    assert ligar_desligar.deve_anunciar(antes_do_boot, {}, agora, boot=agora - 100) is False  # de outra ligada
    assert ligar_desligar.deve_anunciar({"at": "x", "chave": "D"}, {}, agora) is False


def test_ao_ligar_bloqueia_a_central_e_fala_uma_vez(monkeypatch):
    from modules import face

    monkeypatch.setattr(face, "has_profile", lambda: True)
    access.unlock("atualizacao")  # como se a atualização tivesse deixado a central liberada
    _marca()
    dita, falas = _ligar()
    assert access.get_state() == access.LOCKED and access.snapshot()["method"] == "ligou_pc"
    assert falas == [dita] and "senhor" in dita.lower()
    assert len(dita.split(".")) <= 4  # curta (1 a 3 frases)
    # a religada do guardião (ou o Iniciar manual) com a mesma marca não fala de novo
    access.unlock("rosto")
    dita2, falas2 = _ligar()
    assert dita2 is None and falas2 == [] and access.get_state() == access.UNLOCKED


def test_frase_varia_e_avisa_quando_a_reserva_ligou(monkeypatch):
    frases = {ligar_desligar.frase_ligar(n) for n in range(len(ligar_desligar.FRASES_LIGAR))}
    assert len(frases) == len(ligar_desligar.FRASES_LIGAR)
    assert all("{" not in f for f in frases)  # a saudação da hora foi preenchida
    assert ligar_desligar.NOTA_RESERVA in ligar_desligar.frase_ligar(0, via="tarefa")
    assert ligar_desligar.NOTA_RESERVA in ligar_desligar.frase_ligar(1, via="run")
    assert ligar_desligar.NOTA_RESERVA not in ligar_desligar.frase_ligar(0, via="atalho")
    _marca(chave="R", via="run")
    dita, _ = _ligar()
    assert dita.endswith(ligar_desligar.NOTA_RESERVA)


def test_sem_aviso_por_voz_bloqueia_mas_nao_fala():
    prefs.update({"avisar_ligar_desligar": False})
    access.unlock("teste")
    _marca(chave="S")
    dita, falas = _ligar()
    assert dita is None and falas == []
    assert access.get_state() == access.LOCKED


def test_falha_na_voz_nao_derruba_o_servico():
    async def falar(texto):
        raise RuntimeError("sem voz")

    async def pronto():
        return True

    _marca(chave="V")
    assert asyncio.run(ligar_desligar.ao_ligar(boot=time.time() - 60, pronto=pronto, falar=falar)) is None


def test_esperar_pronto_tem_prazo():
    assert asyncio.run(ligar_desligar.esperar_pronto(lambda: True, prazo_s=1)) is True
    assert asyncio.run(ligar_desligar.esperar_pronto(lambda: False, prazo_s=0.05, passo_s=0.01)) is False


# --------------------------------------------------------------------------- a marca do ligar_jarvis.py
def test_marca_da_entrada_so_no_logon(monkeypatch, tmp_path):
    marca = tmp_path / "entrada_windows.json"
    monkeypatch.setattr(ligar_jarvis, "ENTRADA_MARCA", marca)
    monkeypatch.setattr(ligar_jarvis, "start_hidden", lambda **kw: True)
    monkeypatch.setattr(ligar_jarvis, "backend_up", lambda timeout=2.0: False)
    monkeypatch.setattr(ligar_jarvis, "logon_times", lambda: (100.0, 200.0))
    monkeypatch.setattr(ligar_jarvis.time, "sleep", lambda s: None)
    monkeypatch.setattr(ligar_jarvis, "setup_logging", lambda: None)
    monkeypatch.setattr(ligar_jarvis, "abrir_ao_entrar", lambda *a, **k: "teste")
    # religadas comuns: Iniciar/atalho sem --logon, botão LIGAR do site, ATUALIZAR E LIGAR
    for argv in ([], ["--url", "jarvis://ligar"], ["--url", "jarvis://atualizar"]):
        assert ligar_jarvis.main(argv) == 0
        assert not marca.exists(), argv
    assert ligar_jarvis.main(["--logon"]) == 0
    dados = json.loads(marca.read_text(encoding="utf-8"))
    assert dados["chave"] == "200" and dados["via"] == "atalho"


def test_marca_uma_vez_por_entrada_sem_trocar_o_via(tmp_path):
    marca = tmp_path / "m.json"
    assert ligar_jarvis.marcar_entrada("7", "tarefa", path=marca, now=1.0) is True
    assert ligar_jarvis.marcar_entrada("7", "", path=marca, now=2.0) is False  # o atalho chegou depois
    assert json.loads(marca.read_text(encoding="utf-8")) == {"at": 1.0, "chave": "7", "via": "tarefa"}
    assert ligar_jarvis.marcar_entrada("8", "", path=marca, now=3.0) is True  # nova entrada no Windows


def test_reserva_que_liga_marca_com_o_via(monkeypatch, tmp_path):
    marca = tmp_path / "entrada_windows.json"
    monkeypatch.setattr(ligar_jarvis, "ENTRADA_MARCA", marca)
    monkeypatch.setattr(ligar_jarvis, "start_hidden", lambda **kw: True)
    monkeypatch.setattr(ligar_jarvis, "backend_up", lambda timeout=2.0: False)
    monkeypatch.setattr(ligar_jarvis, "starting_now", lambda now=None: False)
    monkeypatch.setattr(ligar_jarvis, "shortcut_disabled", lambda: False)
    monkeypatch.setattr(ligar_jarvis, "logon_times", lambda: (100.0, 300.0))
    monkeypatch.setattr(ligar_jarvis.time, "sleep", lambda s: None)
    monkeypatch.setattr(ligar_jarvis, "setup_logging", lambda: None)
    monkeypatch.setattr(ligar_jarvis, "abrir_ao_entrar", lambda *a, **k: "teste")
    assert ligar_jarvis.main(["--logon", "--via", "tarefa"]) == 0
    assert json.loads(marca.read_text(encoding="utf-8"))["via"] == "tarefa"


def test_abrir_no_bloqueio_e_o_padrao(tmp_path):
    pyw = tmp_path / "pythonw.exe"
    pyw.write_text("", encoding="utf-8")
    assert ligar_jarvis.comando_abrir("bloqueio", app_pyw=pyw)[-1] == "--bloqueio"
    assert "--bloqueio" not in ligar_jarvis.comando_abrir("app", app_pyw=pyw)
    # sem o app instalado, cai na central (que também sobe bloqueada)
    assert ligar_jarvis.comando_abrir("bloqueio", app_pyw=tmp_path / "x.exe", navegador=Path("C:/e.exe"))[1].startswith("--app=")
    assert ligar_jarvis.preferencia_abrir(tmp_path / "nao_existe.json") == "bloqueio"
    arq = tmp_path / "s.json"
    arq.write_text(json.dumps({"abrir_ao_entrar": "app"}), encoding="utf-8")
    assert ligar_jarvis.preferencia_abrir(arq) == "app"


# --------------------------------------------------------------------------- o PC desligando: o guardião não religa
def test_pc_desligando(tmp_path):
    flag = tmp_path / "desligando.flag"
    agora = time.time()
    assert ligar_jarvis.pc_desligando(agora, flag, boot=agora - 3600, sistema=True) is True  # o Windows disse
    assert ligar_jarvis.pc_desligando(agora, flag, boot=agora - 3600, sistema=False) is False  # sem marca
    flag.write_text("1 desligar", encoding="ascii")
    assert ligar_jarvis.pc_desligando(time.time(), flag, boot=agora - 3600, sistema=False) is True
    assert ligar_jarvis.pc_desligando(time.time(), flag, boot=time.time() + 5, sistema=False) is False  # de antes
    os.utime(flag, (agora - 3600, agora - 3600))
    assert ligar_jarvis.pc_desligando(agora, flag, boot=agora - 7200, sistema=False) is False  # velha (cancelado)


def test_guardiao_nao_religa_com_o_pc_desligando(tmp_path):
    g = guardiao.Guardian(started=0.0, history=tmp_path / "religadas.json")
    assert g.should_revive(True, 10.0, None) is False  # estava no ar
    for t in (20.0, 200.0, 2000.0):  # caiu e ficou fora bem mais que 45 s
        assert g.should_revive(False, t, None, shutting_down=True) is False
    assert g.revives == [] and not (tmp_path / "religadas.json").exists()
    # desligamento cancelado: volta a valer, contando a queda a partir daí
    assert g.should_revive(False, 2100.0, None) is False
    assert g.should_revive(False, 2100.0 + guardiao.DOWN_FOR_S, None) is True


def test_ouvido_nao_religa_com_o_pc_desligando(monkeypatch):
    spec = importlib.util.spec_from_file_location("jarvis_ouvido_teste", ROOT / "scripts" / "voice_listener.py")
    ouvido = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ouvido)
    monkeypatch.setattr(ligar_jarvis, "pc_desligando", lambda now=None: True)
    assert ouvido.pc_shutting_down() is True
    monkeypatch.setattr(ligar_jarvis, "pc_desligando", lambda now=None: False)
    assert ouvido.pc_shutting_down() is False


# --------------------------------------------------------------------------- a despedida (Windows falso)
def _despedida(tmp_path, avisar=True):
    chamadas = []
    base = tmp_path / "voz"
    base.mkdir(parents=True)
    d = ligar_desligar.Despedida(
        tocar=lambda caminho, prazo: chamadas.append(("tocar", Path(caminho).name, prazo)) or True,
        bloquear=lambda hwnd, texto: chamadas.append(("bloquear", texto)) or True,
        soltar=lambda hwnd: chamadas.append(("soltar",)),
        avisar_fn=lambda: avisar, base=base, logs=tmp_path / "logs")
    return d, base, chamadas


def test_despedida_fala_segura_no_maximo_4s_e_sempre_deixa_desligar(tmp_path):
    d, base, chamadas = _despedida(tmp_path)
    (base / "desligar.mp3").write_bytes(b"ID3")
    assert d.perguntou(1, 0, agora=100.0) is True
    assert chamadas == [("bloquear", "O JARVIS está se despedindo"), ("tocar", "desligar.mp3", 4.0), ("soltar",)]
    assert (tmp_path / "logs" / "desligando.flag").exists()  # o guardião não religa
    assert d.perguntou(1, 0, agora=110.0) is True and len(chamadas) == 3  # o Windows perguntou de novo: não repete


def test_despedida_ao_sair_da_conta_e_sem_audio(tmp_path):
    d, base, chamadas = _despedida(tmp_path)
    assert d.perguntou(1, 0, agora=1.0) is True and chamadas == []  # áudio não ficou pronto: desliga calado
    (base / "sair.mp3").write_bytes(b"ID3")
    assert d.perguntou(1, ligar_desligar.ENDSESSION_LOGOFF, agora=500.0) is True
    assert ("tocar", "sair.mp3", 4.0) in chamadas
    assert ligar_desligar.tipo_desligamento(0) == "desligar"  # desligar e reiniciar chegam iguais


def test_despedida_desligada_e_falha_no_som(tmp_path):
    d, base, chamadas = _despedida(tmp_path, avisar=False)
    (base / "desligar.mp3").write_bytes(b"ID3")
    assert d.perguntou(1, 0, agora=1.0) is True and chamadas == []

    def quebra(caminho, prazo):
        raise OSError("sem caixa de som")

    d2, base2, chamadas2 = _despedida(tmp_path / "b")
    (base2 / "desligar.mp3").write_bytes(b"ID3")
    d2.tocar = quebra
    assert d2.perguntou(1, 0, agora=1.0) is True
    assert chamadas2 == [("bloquear", "O JARVIS está se despedindo"), ("soltar",)]  # soltou mesmo com o erro


def test_desligamento_cancelado_libera_o_guardiao(tmp_path):
    d, base, _ = _despedida(tmp_path)
    d.perguntou(1, 0, agora=1.0)
    flag = tmp_path / "logs" / "desligando.flag"
    assert flag.exists()
    d.encerrou(False)
    assert not flag.exists() and d.ultima is None
    d.encerrou(True)  # vai encerrar: só registra


def test_audio_da_despedida_preparado_com_antecedencia(tmp_path, monkeypatch):
    gerados = []

    async def render(texto, caminho):
        gerados.append(texto)
        Path(caminho).write_bytes(b"ID3audio")
        return "voz"

    base = tmp_path / "voz"
    r = asyncio.run(ligar_desligar.preparar_despedida(render=render, base=base))
    assert r == {"desligar": "gerado", "sair": "gerado"}
    assert set(gerados) == set(ligar_desligar.FRASES_DESLIGAR.values())
    assert "Sistema desligando, senhor." in gerados
    assert (base / "desligar.mp3").read_bytes() == b"ID3audio" and not list(base.glob("*.tmp"))
    gerados.clear()
    assert asyncio.run(ligar_desligar.preparar_despedida(render=render, base=base)) == {"desligar": "pronto",
                                                                                     "sair": "pronto"}
    assert gerados == []  # já pronto: nada de rede
    monkeypatch.setattr(ligar_desligar, "assinatura_voz", lambda: "outra voz")
    asyncio.run(ligar_desligar.preparar_despedida(render=render, base=base))
    assert len(gerados) == 2  # trocou a voz: gera de novo
    prefs.update({"avisar_ligar_desligar": False})
    assert asyncio.run(ligar_desligar.preparar_despedida(render=render, base=base))["desligar"] == "apagado"
    assert not (base / "desligar.mp3").exists()


def test_audio_que_falha_nao_deixa_arquivo_pela_metade(tmp_path):
    async def render(texto, caminho):
        Path(caminho).write_bytes(b"meio")
        raise RuntimeError("sem rede")

    base = tmp_path / "voz"
    r = asyncio.run(ligar_desligar.preparar_despedida(render=render, base=base))
    assert r == {"desligar": "falhou", "sair": "falhou"} and list(base.iterdir()) == []


# --------------------------------------------------------------------------- preferências
def test_preferencias_e_migracao_do_padrao():
    st = primeiro_uso.abrir_ao_entrar()
    assert st["valor"] == "bloqueio" and "bloqueio" in st["opcoes"] and st["avisar"] is True
    prefs.update({"abrir_ao_entrar": "app"})  # o antigo padrão gravado
    assert ligar_desligar.migrar_abrir() is True
    assert prefs.get_all()["abrir_ao_entrar"] == "bloqueio"
    prefs.update({"abrir_ao_entrar": "app"})  # depois, a escolha do usuário vale
    assert ligar_desligar.migrar_abrir() is False and prefs.get_all()["abrir_ao_entrar"] == "app"
    assert primeiro_uso.salvar_abrir_ao_entrar("bloqueio")["valor"] == "bloqueio"
    assert prefs.validate_patch({"avisar_ligar_desligar": "sim"})
    assert prefs.validate_patch({"avisar_ligar_desligar": False}) is None
    prefs.update({"avisar_ligar_desligar": False})
    assert primeiro_uso.abrir_ao_entrar()["avisar"] is False and ligar_desligar.avisar() is False


def test_migracao_respeita_quem_escolheu_nada_ou_central():
    prefs.update({"abrir_ao_entrar": "central"})
    assert ligar_desligar.migrar_abrir() is False
    assert prefs.get_all()["abrir_ao_entrar"] == "central"


def test_escuta_do_desligamento_so_uma_vez_e_so_no_windows(monkeypatch):
    abertas = []
    monkeypatch.setattr(ligar_desligar.threading, "Thread",
                        lambda **kw: type("T", (), {"start": lambda self: abertas.append(kw["name"])})())
    monkeypatch.setattr(ligar_desligar.sys, "platform", "win32")
    assert ligar_desligar.escutar_desligamento() is True
    assert ligar_desligar.escutar_desligamento() is False and len(abertas) == 1
    ligar_desligar.reset_for_tests()
    monkeypatch.setattr(ligar_desligar.sys, "platform", "linux")
    assert ligar_desligar.escutar_desligamento() is False


# --------------------------------------------------------------------------- o app Windows
def _desktop():
    spec = importlib.util.spec_from_file_location("jarvis_desktop_ligar", ROOT / "desktop" / "jarvis_desktop.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_app_abre_no_bloqueio_e_nao_segura_o_desligamento(monkeypatch):
    app = _desktop()
    assert app.abrir_no_bloqueio(["--bloqueio"]) is True and app.abrir_no_bloqueio([]) is False
    bridge = app.Bridge()
    bridge._island = object()
    monkeypatch.setattr(app, "windows_desligando", lambda: False)
    monkeypatch.setattr(app.threading, "Thread", lambda **kw: type("T", (), {"start": lambda self: None})())
    assert bridge.on_main_closing() is False  # X da janela: só esconde (a ilha continua)
    monkeypatch.setattr(app, "windows_desligando", lambda: True)
    assert bridge.on_main_closing() is True and bridge._quitting is True  # PC desligando: fecha de verdade

def test_marca_com_data_um_pouco_a_frente_do_relogio_vale(tmp_path):
    """V9.6.2: no Windows a data do arquivo recém-gravado pode sair à frente do time.time() (o CI falhou assim)."""
    flag = tmp_path / "desligando.flag"
    flag.write_text("1 desligar", encoding="ascii")
    agora = time.time()
    os.utime(flag, (agora + 0.5, agora + 0.5))  # 0,5 s "no futuro"
    assert ligar_jarvis.pc_desligando(agora, flag, boot=agora - 3600, sistema=False) is True
    os.utime(flag, (agora + 30, agora + 30))  # muito à frente: não é desta hora
    assert ligar_jarvis.pc_desligando(agora, flag, boot=agora - 3600, sistema=False) is False
