"""V9.6.2: instalador de um clique — cofre de chaves, primeiro uso guiado, atualização por pacote e migração."""
from __future__ import annotations

import importlib.util
import json
import os
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from config import cofre, settings
from modules import access, face, pacote_update, prefs, primeiro_uso, self_update

ROOT = Path(__file__).resolve().parents[2]
INSTALADOR = ROOT / "scripts" / "instalador"
GROQ = "gsk_" + "a" * 40
GEMINI = "AIza" + "b" * 35


def _script(nome: str):
    spec = importlib.util.spec_from_file_location(f"jarvis_inst_{nome}", INSTALADOR / f"{nome}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def sem_chaves(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text("LLM_PROVIDER=gemini\n", encoding="utf-8")
    monkeypatch.setattr(settings, "ENV_FILE", env)
    for attr in ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setattr(settings, attr, "")
    return env


# --------------------------------------------------------------------------- cofre
def test_cofre_cifra_e_nunca_grava_texto_puro(tmp_path):
    cofre.guardar("GROQ_API_KEY", GROQ)
    bruto = cofre._PATH.read_text(encoding="utf-8")
    assert GROQ not in bruto and "GROQ_API_KEY" in bruto
    assert cofre.ler("GROQ_API_KEY") == GROQ and os.environ["GROQ_API_KEY"] == GROQ
    assert cofre.guardadas() == ["GROQ_API_KEY"]
    cofre.apagar("GROQ_API_KEY")
    assert cofre.ler("GROQ_API_KEY") == "" and "GROQ_API_KEY" not in os.environ


def test_cofre_so_aceita_nomes_conhecidos_e_valores_limpos():
    with pytest.raises(KeyError):
        cofre.guardar("PATH", "C:\\malicioso")
    with pytest.raises(ValueError):
        cofre.guardar("GROQ_API_KEY", "gsk_abc\nLLM_PROVIDER=x")


def test_cofre_carregar_pula_chave_ilegivel(monkeypatch):
    cofre.guardar("GEMINI_API_KEY", GEMINI, aplicar=False)
    data = json.loads(cofre._PATH.read_text(encoding="utf-8"))
    data["itens"]["GROQ_API_KEY"] = "bGl4bw=="  # "lixo": não decifra
    cofre._PATH.write_text(json.dumps(data), encoding="utf-8")
    from core import safe_io

    safe_io.forget_json_cache()
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert cofre.carregar() == ["GEMINI_API_KEY"]
    assert os.environ["GEMINI_API_KEY"] == GEMINI


def test_cofre_migrar_env_tira_os_segredos_e_mantem_o_resto(tmp_path):
    env = tmp_path / ".env"
    env.write_text(f"LLM_PROVIDER=auto\nGROQ_API_KEY={GROQ}\nSPOTIFY_CLIENT_SECRET=\"segredo123\"\n"
                   "OPENAI_API_KEY=\nWEATHER_CITY=Campinas\n", encoding="utf-8")
    assert cofre.migrar_env(env) == ["GROQ_API_KEY", "SPOTIFY_CLIENT_SECRET"]
    texto = env.read_text(encoding="utf-8")
    assert GROQ not in texto and "segredo123" not in texto
    assert "WEATHER_CITY=Campinas" in texto and "LLM_PROVIDER=auto" in texto
    assert cofre.ler("SPOTIFY_CLIENT_SECRET") == "segredo123"
    from dotenv import dotenv_values

    assert dotenv_values(env)["GROQ_API_KEY"] == ""  # a linha vazia não sobrescreve a do cofre
    assert cofre.migrar_env(env) == []  # rodar de novo não guarda o comentário como se fosse chave
    assert cofre.ler("GROQ_API_KEY") == GROQ
    assert cofre.valor_env('"a b" # c') == "a b" and cofre.valor_env("x # c") == "x" and cofre.valor_env("# c") == ""


# --------------------------------------------------------------------------- primeiro uso
def test_instalacao_nova_mostra_a_tela_e_quem_ja_usa_nao(sem_chaves, monkeypatch):
    st = primeiro_uso.status()
    assert st["mostrar"] is True and [p["id"] for p in st["passos"]] == ["nome", "rosto", "ia", "ligar", "celular"]
    assert all(p["estado"] == "pendente" for p in st["passos"])
    monkeypatch.setattr(face, "has_profile", lambda: True)
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ)
    assert primeiro_uso.status()["mostrar"] is False  # rosto + IA = já configurado


def test_passos_pulados_concluir_e_refazer(sem_chaves):
    primeiro_uso.marcar("nome", "feito")
    primeiro_uso.marcar("rosto", "pulado")
    st = primeiro_uso.concluir()
    estados = {p["id"]: p["estado"] for p in st["passos"]}
    assert st["concluido"] and not st["mostrar"]
    assert estados == {"nome": "feito", "rosto": "pulado", "ia": "pulado", "ligar": "pulado", "celular": "pulado"}
    st = primeiro_uso.refazer("rosto")
    assert {p["id"]: p["estado"] for p in st["passos"]}["rosto"] == "pendente" and st["mostrar"]
    with pytest.raises(ValueError):
        primeiro_uso.marcar("nada", "feito")


def test_nome_vai_para_o_perfil(sem_chaves):
    assert primeiro_uso.salvar_nome("  Tony   Stark ") == "Tony Stark"
    assert face.get_name() == "Tony Stark"
    with pytest.raises(ValueError):
        primeiro_uso.salvar_nome("   ")


class _Resp:
    def __init__(self, code):
        self.status_code = code


def test_teste_da_chave_na_hora_sem_por_a_chave_no_endereco():
    chamadas = []

    def get(url, headers, timeout):
        chamadas.append((url, headers))
        return _Resp(200)

    assert primeiro_uso.testar_chave("gemini", GEMINI, get=get)["ok"] is True
    url, headers = chamadas[0]
    assert GEMINI not in url and headers == {"x-goog-api-key": GEMINI}
    assert primeiro_uso.testar_chave("groq", GROQ, get=lambda *a, **k: _Resp(401)) == {
        "ok": False, "testada": True, "motivo": "A Groq recusou essa chave. Confira se copiou a chave inteira."}
    assert primeiro_uso.testar_chave("groq", GROQ, get=lambda *a, **k: _Resp(429))["ok"] is True

    def sem_rede(*a, **k):
        import requests

        raise requests.ConnectionError("sem internet")

    r = primeiro_uso.testar_chave("groq", GROQ, get=sem_rede)
    assert r["ok"] is False and r["testada"] is False


def test_salvar_ia_recusada_nao_guarda_e_aceita_vai_para_o_cofre(sem_chaves, monkeypatch):
    atualizados = []
    monkeypatch.setattr(prefs, "update", lambda patch=None, **kw: atualizados.append(patch))
    with pytest.raises(ValueError, match="recusou"):
        primeiro_uso.salvar_ia("groq", GROQ, get=lambda *a, **k: _Resp(401))
    assert cofre.ler("GROQ_API_KEY") == ""
    with pytest.raises(ValueError, match="gsk_"):
        primeiro_uso.salvar_ia("groq", "123", get=lambda *a, **k: _Resp(200))
    out = primeiro_uso.salvar_ia("groq", GROQ, get=lambda *a, **k: _Resp(200))
    assert out["teste"]["ok"] and cofre.ler("GROQ_API_KEY") == GROQ and settings.GROQ_API_KEY == GROQ
    assert atualizados[-1] == {"llm_provider": "auto"}
    assert GROQ not in sem_chaves.read_text(encoding="utf-8")
    chave = "sk-ant-" + "x" * 30
    primeiro_uso.salvar_ia("anthropic", chave, get=lambda *a, **k: _Resp(200))
    assert atualizados[-1] == {"llm_provider": "anthropic"} and settings.ANTHROPIC_API_KEY == chave


def test_app_oauth_proprio_vai_para_o_cofre(sem_chaves, monkeypatch):
    monkeypatch.setattr(settings, "SPOTIFY_CLIENT_ID", "")
    monkeypatch.setattr(settings, "SPOTIFY_CLIENT_SECRET", "")
    with pytest.raises(ValueError):
        primeiro_uso.salvar_app_oauth("spotify", "abc", "")
    out = primeiro_uso.salvar_app_oauth("spotify", "a1b2c3d4e5f6", "s1e2g3r4e5d6o7")
    assert out["spotify"]["configurado"] is True
    assert cofre.ler("SPOTIFY_CLIENT_SECRET") == "s1e2g3r4e5d6o7"


def test_segredos_no_env_e_proteger(sem_chaves):
    sem_chaves.write_text(f"GROQ_API_KEY={GROQ}\nGEMINI_API_KEY=  # vazio\n", encoding="utf-8")
    assert primeiro_uso.segredos_no_env() == ["GROQ_API_KEY"]
    assert primeiro_uso.proteger_env() == ["GROQ_API_KEY"]
    assert primeiro_uso.segredos_no_env() == []


def test_rotas_do_primeiro_uso(sem_chaves, monkeypatch):
    import main

    access.reset_for_tests(access.UNLOCKED)
    monkeypatch.setattr(prefs, "update", lambda patch=None, **kw: None)
    monkeypatch.setattr(primeiro_uso.requests, "get", lambda *a, **k: _Resp(200))
    c = TestClient(main.app)
    st = c.get("/api/setup/status").json()
    assert st["mostrar"] is True and "ia" in st and "cofre" in st
    assert c.post("/api/setup/nome", json={"nome": "Pepper"}).json() == {"nome": "Pepper"}
    assert c.post("/api/setup/passo", json={"passo": "rosto", "estado": "pulado"}).status_code == 200
    assert c.post("/api/setup/passo", json={"passo": "x", "estado": "feito"}).status_code == 400
    assert c.post("/api/setup/ia", json={"provedor": "groq", "chave": "x"}).status_code == 400
    assert c.post("/api/setup/ia", json={"provedor": "zzz", "chave": GROQ}).status_code == 404
    r = c.post("/api/setup/ia", json={"provedor": "groq", "chave": GROQ})
    assert r.status_code == 200 and GROQ not in r.text and r.json()["ia"]["alguma"] is True
    st = c.post("/api/setup/concluir").json()
    assert st["concluido"] and GROQ not in json.dumps(st)
    assert c.post("/api/setup/refazer", json={}).json()["concluido"] is False
    access.reset_for_tests(access.LOCKED)


def test_chave_so_no_proprio_pc(sem_chaves, monkeypatch):
    import main
    from core import runtime

    access.reset_for_tests(access.UNLOCKED)
    monkeypatch.setattr(runtime, "is_local_conn", lambda conn: False)
    c = TestClient(main.app)
    assert c.post("/api/setup/ia", json={"provedor": "groq", "chave": GROQ}).status_code == 403
    assert c.post("/api/setup/proteger-chaves").status_code == 403
    access.reset_for_tests(access.LOCKED)


# --------------------------------------------------------------------------- atualização por pacote
REGRAS = {"repo": "dono/repo", "canal": "main", "preservar": ["data/", ".env", "backend/venv/", ".atualizacao/",
                                                           "instalacao.json"],
          "excluir": ["mobile/", "*.pdf", "backend/tests/"]}


def test_regras_do_pacote():
    assert pacote_update.casa("data/perfis/x.json", ["data/"]) and not pacote_update.casa("database.py", ["data/"])
    assert pacote_update.casa("docs/a.pdf", ["*.pdf"]) and pacote_update.casa(".env", [".env"])
    assert pacote_update.entra("backend/main.py", REGRAS) and not pacote_update.entra("mobile/app.js", REGRAS)
    assert not pacote_update.entra("backend/venv/x.py", REGRAS)
    assert pacote_update.mais_nova("9.10.0", "9.6.1") and not pacote_update.mais_nova("9.6.1", "9.6.1")
    real = pacote_update.regras(INSTALADOR / "pacote.json")
    assert "data/" in real["preservar"] and ".env" in real["preservar"] and "backend/venv/" in real["preservar"]


def test_caminho_seguro_bloqueia_fuga():
    assert pacote_update.caminho_seguro("IA_Jarvis-main/backend/main.py") == "backend/main.py"
    assert pacote_update.caminho_seguro("IA_Jarvis-main/../../Windows/x.dll") is None
    assert pacote_update.caminho_seguro("/abs/x.py") is None
    assert pacote_update.caminho_seguro("C:/x/y.py") is None
    assert pacote_update.caminho_seguro("IA_Jarvis-main/pasta/") is None


def _zip(path: Path, arquivos: dict[str, str]) -> bytes:
    with zipfile.ZipFile(path, "w") as z:
        for rel, texto in arquivos.items():
            z.writestr(f"IA_Jarvis-main/{rel}", texto)
    return path.read_bytes()


@pytest.fixture
def instalacao(tmp_path, monkeypatch):
    root = tmp_path / "app"
    (root / "backend" / "skills").mkdir(parents=True)
    (root / "data").mkdir()
    (root / "backend" / "main.py").write_text("antigo", encoding="utf-8")
    (root / "backend" / "version.py").write_text('VERSION = "9.6.1"\n', encoding="utf-8")
    (root / "backend" / "skills" / "velha.py").write_text("skill removida", encoding="utf-8")
    (root / "data" / "prefs.json").write_text("{}", encoding="utf-8")
    (root / ".env").write_text("X=1", encoding="utf-8")
    (root / "instalacao.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(pacote_update, "ROOT", root)
    monkeypatch.setattr(pacote_update, "MARKER", root / "instalacao.json")
    monkeypatch.setattr(pacote_update, "STATE_DIR", root / ".atualizacao")
    monkeypatch.setattr(pacote_update, "regras", lambda path=None: dict(REGRAS))
    (root / ".atualizacao").mkdir()
    (root / ".atualizacao" / "manifesto.json").write_text(
        json.dumps(pacote_update.manifesto(root, REGRAS)), encoding="utf-8")
    return root


def test_pull_por_pacote_troca_codigo_e_preserva_dados(instalacao, tmp_path):
    novo = {"backend/main.py": "novo", "backend/version.py": 'VERSION = "9.7.0"\n', "backend/nova.py": "x",
            "data/prefs.json": '{"invasor": true}', ".env": "X=hack", "mobile/a.js": "m", "doc.pdf": "p"}
    dados = _zip(tmp_path / "p.zip", novo)
    res = pacote_update.pull(baixar=lambda url, limite=0: dados)
    assert res["ok"] and res["changed"] and res["before"] == "9.6.1" and res["after"] == "9.7.0"
    assert (instalacao / "backend" / "main.py").read_text() == "novo"
    assert (instalacao / "backend" / "nova.py").is_file()
    assert not (instalacao / "backend" / "skills" / "velha.py").exists()  # saiu da versão nova
    assert (instalacao / ".atualizacao" / "anterior" / "backend" / "skills" / "velha.py").is_file()
    assert (instalacao / "data" / "prefs.json").read_text() == "{}" and (instalacao / ".env").read_text() == "X=1"
    assert not (instalacao / "mobile").exists() and not (instalacao / "doc.pdf").exists()
    assert json.loads((instalacao / "instalacao.json").read_text())["versao"] == "9.7.0"


def test_pull_recusa_pacote_estranho_ou_mais_antigo(instalacao, tmp_path):
    estranho = _zip(tmp_path / "a.zip", {"leia.txt": "oi"})
    assert pacote_update.pull(baixar=lambda url, limite=0: estranho)["ok"] is False
    antigo = _zip(tmp_path / "b.zip", {"backend/main.py": "x", "backend/version.py": 'VERSION = "9.0.0"\n'})
    res = pacote_update.pull(baixar=lambda url, limite=0: antigo)
    assert res["ok"] is False and "mais antigo" in res["message"]
    assert (instalacao / "backend" / "main.py").read_text() == "antigo"


def test_aplicar_desfaz_tudo_se_falhar(instalacao, tmp_path, monkeypatch):
    novo = tmp_path / "novo"
    (novo / "backend").mkdir(parents=True)
    (novo / "backend" / "main.py").write_text("novo", encoding="utf-8")
    (novo / "backend" / "extra.py").write_text("x", encoding="utf-8")
    import shutil

    real_copy = shutil.copyfile

    def falha_no_segundo(src, dst, *a, **k):
        if str(dst).endswith("extra.py"):
            raise OSError("disco cheio")
        return real_copy(src, dst, *a, **k)

    monkeypatch.setattr(pacote_update.shutil, "copyfile", falha_no_segundo)
    with pytest.raises(OSError):
        pacote_update.aplicar(novo, instalacao, ["backend/main.py", "backend/extra.py"], [], tmp_path / "bk")
    assert (instalacao / "backend" / "main.py").read_text() == "antigo"


def test_check_por_pacote(instalacao):
    res = pacote_update.check(baixar=lambda url, limite=0: b'VERSION = "9.7.0"\n')
    assert res["available"] and res["latest"] == "9.7.0" and res["current"] == "9.6.1"
    assert not pacote_update.check(baixar=lambda url, limite=0: b'VERSION = "9.6.1"\n')["available"]


def test_self_update_usa_o_pacote_na_instalacao_sem_git(monkeypatch, tmp_path):
    (tmp_path / "instalacao.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(self_update, "ROOT", tmp_path)
    monkeypatch.setattr(pacote_update, "pull", lambda: {"ok": True, "changed": True, "via": "pacote"})
    monkeypatch.setattr(pacote_update, "check", lambda: {"available": True, "via": "pacote"})
    assert self_update.pull()["via"] == "pacote"
    assert self_update.check(force=True)["via"] == "pacote"
    (tmp_path / "instalacao.json").unlink()
    assert "Sem Git" in self_update.pull()["message"]  # pasta solta, sem instalação: como antes


# --------------------------------------------------------------------------- migração
def _jarvis_antigo(base: Path) -> Path:
    antigo = base / "OneDrive" / "Área de Trabalho" / "JARVIS_v4.1"
    (antigo / "backend").mkdir(parents=True)
    (antigo / "backend" / "main.py").write_text("x", encoding="utf-8")
    (antigo / "data" / "perfis" / "dono").mkdir(parents=True)
    (antigo / "data" / "profile.jpg").write_bytes(b"\xff\xd8rosto")
    (antigo / "data" / "perfis" / "dono" / "lock_pin.json").write_text('{"h": 1}', encoding="utf-8")
    (antigo / "data" / "jarvis_settings.json").write_text('{"fan_team": "palmeiras"}', encoding="utf-8")
    (antigo / "data" / "lixo.tmp").write_text("x", encoding="utf-8")
    (antigo / ".env").write_text(f"GROQ_API_KEY={GROQ}\nWEATHER_CITY=Campinas\n", encoding="utf-8")
    return antigo


def test_migrar_detecta_pela_linha_do_atalho(tmp_path):
    migrar = _script("migrar")
    antigo = _jarvis_antigo(tmp_path)
    cmd = f'"{antigo}\\backend\\venv\\Scripts\\pythonw.exe" "{antigo}\\scripts\\ligar_jarvis.py" --url "%1"'
    assert migrar.pasta_do_comando(cmd) == Path(str(antigo))
    assert migrar.pasta_do_comando('"C:\\Python\\pythonw.exe" "C:\\outro\\app.py"') is None
    novo = tmp_path / "LocalAppData" / "JARVIS" / "app"
    novo.mkdir(parents=True)
    assert migrar.detectar(novo, comandos=[cmd, cmd]) == [antigo.resolve()]
    assert migrar.detectar(antigo, comandos=[cmd]) == []  # a própria instalação não conta


def test_migrar_copia_sem_apagar_e_sem_sobrescrever_as_cegas(tmp_path):
    migrar = _script("migrar")
    antigo = _jarvis_antigo(tmp_path)
    novo = tmp_path / "novo"
    (novo / "data").mkdir(parents=True)
    (novo / "data" / "jarvis_settings.json").write_text('{"fan_team": ""}', encoding="utf-8")
    rel = migrar.migrar(antigo, novo, cofre=False, desligar=False)
    assert rel["erros"] == [] and rel["copiados"] == 4  # rosto, PIN, preferências e .env (o .tmp fica)
    assert rel["guardados"] == ["data/jarvis_settings.json"]
    assert (novo / "data" / "jarvis_settings.json.instalacao-nova").read_text() == '{"fan_team": ""}'
    assert (novo / "data" / "profile.jpg").read_bytes() == b"\xff\xd8rosto"
    assert (novo / "data" / "perfis" / "dono" / "lock_pin.json").is_file()
    assert not (novo / "data" / "lixo.tmp").exists()
    assert (antigo / "data" / "profile.jpg").is_file() and (antigo / ".env").is_file()  # nada saiu da origem
    assert (antigo / "JARVIS-MIGRADO.txt").is_file()
    assert json.loads((novo / "data" / "migracao.json").read_text(encoding="utf-8"))["copiados"] == 4
    # rodar de novo não duplica nada
    assert migrar.migrar(antigo, novo, cofre=False, desligar=False)["copiados"] == 0


def test_migrar_leva_as_chaves_do_env_para_o_cofre(tmp_path, monkeypatch):
    migrar = _script("migrar")
    antigo = _jarvis_antigo(tmp_path)
    novo = tmp_path / "novo"
    novo.mkdir()
    monkeypatch.setattr(cofre, "_PATH", cofre._PATH)  # o migrar troca o caminho do cofre: volta no fim
    rel = migrar.migrar(antigo, novo, cofre=True, desligar=False)
    assert rel["cofre"] == ["GROQ_API_KEY"]
    assert GROQ not in (novo / ".env").read_text(encoding="utf-8")
    assert GROQ not in (novo / "data" / "cofre.json").read_text(encoding="utf-8")
    assert cofre.ler("GROQ_API_KEY") == GROQ
    assert GROQ in (antigo / ".env").read_text(encoding="utf-8")  # a pasta antiga fica intacta


def test_migrar_recusa_pasta_errada(tmp_path):
    migrar = _script("migrar")
    with pytest.raises(SystemExit):
        migrar.migrar(tmp_path / "nada", tmp_path / "novo", cofre=False, desligar=False)


# --------------------------------------------------------------------------- pós-instalação e o instalador
def test_pos_instalacao_marca_a_instalacao_e_o_manifesto(tmp_path, monkeypatch):
    pos = _script("pos_instalacao")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    app = tmp_path / "app"
    (app / "backend" / "modules").mkdir(parents=True)
    (app / "scripts" / "instalador").mkdir(parents=True)
    (app / "data").mkdir()
    (app / "backend" / "version.py").write_text('VERSION = "9.6.1"\n', encoding="utf-8")
    (app / "backend" / "main.py").write_text("x", encoding="utf-8")
    (app / "data" / "segredo.json").write_text("{}", encoding="utf-8")
    import shutil

    shutil.copy(ROOT / "backend" / "modules" / "pacote_update.py", app / "backend" / "modules" / "pacote_update.py")
    shutil.copy(INSTALADOR / "pacote.json", app / "scripts" / "instalador" / "pacote.json")
    pos.marcar_instalacao(app, Path("C:/py"))
    marker = json.loads((app / "instalacao.json").read_text(encoding="utf-8"))
    assert marker["tipo"] == "instalador" and marker["versao"] == "9.6.1"
    man = json.loads((app / ".atualizacao" / "manifesto.json").read_text(encoding="utf-8"))
    assert "backend/main.py" in man and not any(m.startswith("data/") for m in man)
    assert "instalacao.json" not in man
    assert (tmp_path / "local" / "JARVIS" / "instalacao.log").is_file()


def test_impressao_do_requirements_igual_a_do_bat(tmp_path):
    pos = _script("pos_instalacao")
    req = tmp_path / "requirements.txt"
    req.write_bytes(b"fastapi\r\n")
    import hashlib

    assert pos.req_sha(req) == hashlib.sha256(b"fastapi\r\n").hexdigest()  # hex minúsculo, como o certutil


def test_pos_instalacao_para_quando_o_ambiente_falha(tmp_path, monkeypatch):
    pos = _script("pos_instalacao")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(pos, "rodar", lambda *a, **k: False)
    assert pos.instalar(tmp_path / "app", Path("py"), None, False, None) == 1


def test_script_do_inno_setup():
    iss = (INSTALADOR / "jarvis.iss").read_text(encoding="utf-8")
    assert "PrivilegesRequired=lowest" in iss and r"DefaultDirName={localappdata}\JARVIS" in iss
    assert r'Subkey: "Software\Classes\jarvis\shell\open\command"' in iss and "uninsdeletekey" in iss
    assert "--desinstalar" in iss and "--migrar-de" in iss and "--inicializacao" in iss
    assert "BrazilianPortuguese.isl" in iss and "{uninstallexe}" in iss
    versoes = json.loads((INSTALADOR / "versoes.json").read_text(encoding="utf-8"))
    assert versoes["python"]["versao"].startswith("3.12.") and len(versoes["python"]["sha256"]) == 64


def test_iniciar_so_pede_node_quando_vai_montar_a_interface():
    bat = (ROOT / "Iniciar-JARVIS.bat").read_bytes()
    assert b"\r\n" in bat and b"\n" not in bat.replace(b"\r\n", b"")
    texto = bat.decode("ascii")
    assert 'if not exist "%FRONTEND%\\dist\\index.html" set "NEED_NODE=1"' in texto
    assert 'if defined NEED_NODE if not exist "%FRONTEND%\\node_modules\\vite" (' in texto


# --------------------------------------------------------------------------- ao entrar no Windows, abrir (V9.6.2)
def _ligar():
    spec = importlib.util.spec_from_file_location("jarvis_ligar_teste", ROOT / "scripts" / "ligar_jarvis.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_preferencia_abrir_salva_e_lida(tmp_path, monkeypatch):
    st = primeiro_uso.abrir_ao_entrar()
    # V9.6.2: o padrão virou o app na tela de bloqueio (pedido do usuário)
    assert st["valor"] == "bloqueio" and set(st["opcoes"]) == {"nada", "central", "app", "bloqueio"}
    assert primeiro_uso.salvar_abrir_ao_entrar("central")["valor"] == "central"
    assert prefs.get_all()["abrir_ao_entrar"] == "central"
    with pytest.raises(ValueError):
        primeiro_uso.salvar_abrir_ao_entrar("calc.exe")
    ligar = _ligar()
    arq = tmp_path / "jarvis_settings.json"
    arq.write_text(json.dumps({"abrir_ao_entrar": "nada"}), encoding="utf-8")
    assert ligar.preferencia_abrir(arq) == "nada"
    arq.write_text(json.dumps({"abrir_ao_entrar": "rm -rf"}), encoding="utf-8")
    assert ligar.preferencia_abrir(arq) == "bloqueio"
    assert ligar.preferencia_abrir(tmp_path / "nao-existe.json") == "bloqueio"


def test_rota_abrir_ao_entrar():
    import main

    access.reset_for_tests(access.UNLOCKED)
    c = TestClient(main.app)
    assert c.get("/api/setup/abrir-ao-entrar").json()["valor"] == "bloqueio"  # V9.6.2
    assert c.post("/api/setup/abrir-ao-entrar", json={"valor": "nada"}).json()["valor"] == "nada"
    assert c.post("/api/setup/abrir-ao-entrar", json={"valor": "x"}).status_code == 400
    access.reset_for_tests(access.LOCKED)


@pytest.mark.skipif(os.name != "nt", reason="V9.6.3: só no Windows (caminhos C:/ e o medidor de som do Windows)")
def test_comando_de_abrir_app_ou_central(tmp_path):
    ligar = _ligar()
    pyw = tmp_path / "pythonw.exe"
    edge = Path("C:/Edge/msedge.exe")
    assert ligar.comando_abrir("nada", pyw, edge) is None
    assert ligar.comando_abrir("app", pyw, edge) == [str(edge), f"--app={ligar.CENTRAL_URL}"]  # sem o app: central
    pyw.write_text("", encoding="utf-8")
    assert ligar.comando_abrir("app", pyw, edge) == [str(pyw), str(ligar.APP_SCRIPT)]
    assert ligar.comando_abrir("central", pyw, edge)[1].startswith("--app=https://")
    assert ligar.comando_abrir("central", pyw, None) is None
    base = tmp_path / "pf"
    (base / "Microsoft" / "Edge" / "Application").mkdir(parents=True)
    (base / "Microsoft" / "Edge" / "Application" / "msedge.exe").write_text("", encoding="utf-8")
    assert ligar.navegador_app({"ProgramFiles": str(base)}).name == "msedge.exe"


def test_abre_uma_vez_por_entrada_e_respeita_nada(tmp_path, monkeypatch):
    ligar = _ligar()
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(ligar, "shortcut_disabled", lambda: False)
    abertos = []
    popen = lambda cmd, **kw: abertos.append(cmd)  # noqa: E731
    edge = Path("C:/Edge/msedge.exe")
    kw = dict(up=lambda: True, popen=popen, sleep=lambda s: None, navegador=edge)
    assert ligar.abrir_ao_entrar("111", pref="nada", **kw) == "nada" and abertos == []
    assert ligar.abrir_ao_entrar("111", pref="central", **kw) == "central" and len(abertos) == 1
    assert ligar.abrir_ao_entrar("111", pref="central", **kw) == "ja-aberto" and len(abertos) == 1  # outro gatilho
    assert ligar.abrir_ao_entrar("222", pref="central", **kw) == "central" and len(abertos) == 2  # nova entrada
    assert not (tmp_path / "local" / "JARVIS" / "abriu-111").exists()  # a trava antiga sai


def test_nao_abre_com_a_inicializacao_desativada_nem_sem_o_jarvis(tmp_path, monkeypatch):
    ligar = _ligar()
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    abertos = []
    kw = dict(popen=lambda cmd, **k: abertos.append(cmd), sleep=lambda s: None, navegador=Path("C:/e.exe"))
    monkeypatch.setattr(ligar, "shortcut_disabled", lambda: True)
    assert ligar.abrir_ao_entrar("1", pref="app", up=lambda: True, **kw) == "desativado"
    monkeypatch.setattr(ligar, "shortcut_disabled", lambda: False)
    assert ligar.abrir_ao_entrar("2", pref="app", up=lambda: False, espera_s=6, **kw) == "sem-jarvis"
    assert abertos == []


def test_ligar_ao_entrar_chama_a_abertura_so_no_logon(monkeypatch, tmp_path):
    ligar = _ligar()
    monkeypatch.setattr(ligar, "ENTRADA_MARCA", tmp_path / "entrada_windows.json")  # V9.6.2: fora do logs/ real
    chamadas = []
    monkeypatch.setattr(ligar, "abrir_ao_entrar", lambda chave, **k: chamadas.append(chave) or "app")
    monkeypatch.setattr(ligar, "start_hidden", lambda **kw: True)
    monkeypatch.setattr(ligar, "backend_up", lambda timeout=2.0: False)
    monkeypatch.setattr(ligar, "logon_times", lambda: (100.0, 200.0))
    monkeypatch.setattr(ligar.time, "sleep", lambda s: None)
    monkeypatch.setattr(ligar, "setup_logging", lambda: None)
    assert ligar.main(["--logon"]) == 0 and chamadas == ["200"]
    assert ligar.main(["--url", "jarvis://ligar"]) == 0 and chamadas == ["200"]  # o botão do site não abre nada


def test_app_tem_trava_de_instancia_unica():
    texto = (ROOT / "desktop" / "jarvis_desktop.py").read_text(encoding="utf-8")
    assert "def single_instance" in texto and "while not single_instance():" in texto
    iss = (INSTALADOR / "jarvis.iss").read_text(encoding="utf-8")
    assert r'Name: "{autoprograms}\JARVIS\JARVIS"; Filename: "{app}\app\desktop\.venv\Scripts\pythonw.exe"' in iss
    assert 'AppUserModelID: "JARVIS.Assistente"' in iss
