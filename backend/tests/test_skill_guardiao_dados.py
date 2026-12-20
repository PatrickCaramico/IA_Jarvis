"""V9.6.3: guardião do PC e dos dados — backup automático sem segredos, aviso de disco e arquivos grandes esquecidos."""
import asyncio
import os
import sqlite3
import time
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

from core import safe_io
from core.skills import router
from skills import guardiao_dados as gd


def say(phrase):
    return asyncio.run(router.try_fast_path(phrase))


@pytest.fixture
def origem(tmp_path):
    o = tmp_path / "data"
    (o / "models").mkdir(parents=True)
    (o / "models" / "voz.bin").write_bytes(b"x" * 10)
    (o / "rosto_extra").mkdir()
    (o / "rosto_extra" / "a.jpg").write_bytes(b"x")
    (o / "intruders").mkdir()
    (o / "intruders" / "b.jpg").write_bytes(b"x")
    for nome in ("compras.json", "lembretes.json", "spotify_token.json", "cofre.json", "lock_pin.json",
                 "access_token.txt", "fan_cache.json", "profile.json"):
        (o / nome).write_text("{}", encoding="utf-8")
    con = sqlite3.connect(o / "memoria_busca.db")
    con.execute("create table t (x)")
    con.execute("insert into t values (1)")
    con.commit()
    con.close()
    return o


def test_backup_sem_segredos(tmp_path, origem):
    res = gd.fazer_backup(tmp_path / "dest", origem, datetime(2026, 12, 20, 10, 5))
    nomes = set(zipfile.ZipFile(res["arquivo"]).namelist())
    assert nomes == {"compras.json", "lembretes.json", "profile.json", "memoria_busca.db"}
    assert Path(res["arquivo"]).name == "jarvis-dados-2026-12-20_1005.zip" and res["itens"] == 4


def test_guarda_so_os_7_mais_recentes(tmp_path, origem):
    for d in range(1, 10):
        gd.fazer_backup(tmp_path / "dest", origem, datetime(2026, 12, d, 10, 0))
    zips = sorted(p.name for p in (tmp_path / "dest").glob("*.zip"))
    assert len(zips) == 7 and zips[0] == "jarvis-dados-2026-12-03_1000.zip"


def test_backup_por_voz(real_skills, tmp_path, monkeypatch):
    monkeypatch.setattr(gd, "DEST_PADRAO", tmp_path / "backups")
    r = say("faz um backup agora")
    assert r.speech.startswith("Backup feito, senhor:")
    assert r.speech.endswith(f"em {tmp_path / 'backups'}. Senhas, chaves e fotos de rosto ficam de fora.")
    assert say("quando foi o último backup?").speech.startswith("O último backup foi hoje às")


def test_sem_backup_ainda(real_skills, tmp_path, monkeypatch):
    monkeypatch.setattr(gd, "DEST_PADRAO", tmp_path / "backups")
    assert say("meus backups").speech.startswith("Ainda não fiz nenhum backup")
    assert say("abre a pasta de backups").speech.startswith("Ainda não há pasta de backups")


def test_pendrive_ausente(real_skills, monkeypatch):
    monkeypatch.setattr(gd, "pendrive", lambda: None)
    r = say("faz backup no pendrive")
    assert r.ok is False and r.speech.startswith("Não encontrei um pendrive")


def test_falha_do_backup(real_skills, tmp_path, monkeypatch):
    monkeypatch.setattr(gd, "DEST_PADRAO", tmp_path / "backups")

    def boom(*a, **k):
        raise OSError("disco cheio")

    monkeypatch.setattr(gd, "fazer_backup", boom)
    r = say("faz um backup")
    assert r.ok is False and "confira se há espaço" in r.speech


def test_backup_devido():
    agora = datetime(2026, 12, 20, 12, 0)
    assert gd.backup_devido({}, agora)
    assert not gd.backup_devido({"ultimo_auto": "2026-12-20T08:00"}, agora)
    assert gd.backup_devido({"ultimo_auto": "2026-12-19T11:00"}, agora)
    assert not gd.backup_devido({"falhou_em": "2026-12-20"}, agora)


def test_aviso_de_disco():
    agora = datetime(2026, 12, 20, 12, 0)
    assert gd.disco_aviso(200, 40, {}, agora) is None
    assert gd.disco_aviso(12, 30, {}, agora).startswith("Senhor, o disco do sistema está com 12 GB livres.")
    assert gd.disco_aviso(40, 8, {}, agora) is not None
    assert gd.disco_aviso(12, 30, {"disco_avisado": "2026-12-20"}, agora) is None


def test_grandes_esquecidos(tmp_path, monkeypatch):
    monkeypatch.setattr(gd, "GRANDE_MB", 1)
    base = tmp_path / "Downloads"
    (base / "sub").mkdir(parents=True)
    velho = base / "sub" / "jogo.iso"
    velho.write_bytes(b"x" * 3 * 1024 * 1024)
    novo = base / "video.mp4"
    novo.write_bytes(b"x" * 2 * 1024 * 1024)
    pequeno = base / "nota.txt"
    pequeno.write_bytes(b"x")
    antigo = time.time() - 40 * 86400
    os.utime(velho, (antigo, antigo))
    os.utime(pequeno, (antigo, antigo))
    achados = gd.grandes_esquecidos([base])
    assert [p.name for p, _t in achados] == ["jogo.iso"]


def test_disco_por_voz(real_skills, monkeypatch):
    monkeypatch.setattr(gd, "disco_sistema", lambda: (120.0, 25.0))
    monkeypatch.setattr(gd, "grandes_esquecidos", lambda pastas: [(Path("C:/u/Downloads/jogo.iso"), 8 * 1024 ** 3)])
    r = say("o que está ocupando o disco?")
    assert r.speech == ("O disco do sistema tem 120 GB livres, 25%. Achei 1 arquivo grande sem uso há mais de um "
                        "mês: jogo.iso, em Downloads, com 8,0 GB. Não apaguei nada; a lista está na tela.")


def test_servico_faz_backup_e_avisa_disco(tmp_path, monkeypatch, origem):
    from core import watchers

    monkeypatch.setattr(gd, "DEST_PADRAO", tmp_path / "backups")
    monkeypatch.setattr(gd.settings, "DATA_DIR", origem)
    monkeypatch.setattr(gd, "disco_sistema", lambda: (10.0, 5.0))
    monkeypatch.setattr(gd, "AVISO_HORAS", (0, 24))
    falas = []

    async def deliver(kind, text):
        falas.append(text)

    async def sleep(_s):
        raise asyncio.CancelledError

    monkeypatch.setattr(watchers, "deliver_alert", deliver)
    monkeypatch.setattr(gd.asyncio, "sleep", sleep)
    for _ in range(2):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(gd.guardiao_dados())
    assert len(list((tmp_path / "backups").glob("*.zip"))) == 1
    assert len(falas) == 1 and falas[0].startswith("Senhor, o disco do sistema está com 10 GB livres.")
    assert safe_io.read_json(gd._PATH)["ultimo_auto"]
