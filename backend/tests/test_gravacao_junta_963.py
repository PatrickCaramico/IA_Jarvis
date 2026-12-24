"""V9.6.3: gravações ao mesmo tempo não se atropelam nem apagam as escolhas do usuário."""
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from core import safe_io
from modules import prefs


def test_muitas_gravacoes_juntas_no_mesmo_arquivo(tmp_path):
    alvo = tmp_path / "a.json"
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda i: safe_io.write_json(alvo, {"n": i, "x": "y" * 500}), range(80)))
    assert json.loads(alvo.read_text(encoding="utf-8"))["n"] in range(80)
    assert [p.name for p in tmp_path.iterdir()] == ["a.json"]  # nenhum temporário sobrando


def test_mudancas_juntas_ficam_todas():
    prefs.update(ai_name="Jarbas")
    mudancas = [{"lock_phrase": "oi"}, {"lock_accent": "verde"}, {"lock_background": "liso"}, {"sentinel_show_clock": False},
                {"lock_clock_style": "discreto"}, {"lock_motion": "calma"}, {"clap_scope": "lock"}, {"lock_guest_enabled": True}]
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(prefs.update, mudancas))
    agora = prefs.get_all()
    assert agora["ai_name"] == "Jarbas"
    for m in mudancas:
        for k, v in m.items():
            assert agora[k] == v


def test_gravacao_que_falha_nao_deixa_lixo_nem_estraga_o_arquivo(tmp_path, monkeypatch):
    alvo = tmp_path / "a.json"
    safe_io.write_json(alvo, {"bom": 1})
    monkeypatch.setattr(safe_io, "replace_file", lambda *a, **k: (_ for _ in ()).throw(OSError("disco")))
    with pytest.raises(OSError):
        safe_io.write_json(alvo, {"bom": 2})
    assert json.loads(alvo.read_text(encoding="utf-8")) == {"bom": 1} and len(list(tmp_path.iterdir())) == 1


def test_quem_le_nunca_recebe_o_conteudo_de_outra_gravacao(tmp_path, monkeypatch):
    """O cache guardava o meu conteúdo com a data do arquivo de outro: o read_json ficava preso no dado velho."""
    import threading

    alvo, real, trocou, outra = tmp_path / "a.json", safe_io._stat_key, threading.Event(), threading.Event()

    def confere(path):
        if threading.current_thread().name == "primeira" and not trocou.is_set():
            trocou.set()
            outra.wait(0.5)  # a brecha entre a troca e a conferência: a segunda gravação tenta passar inteira por aqui
        return real(path)

    monkeypatch.setattr(safe_io, "_stat_key", confere)
    t = threading.Thread(target=safe_io.write_json, args=(alvo, {"n": 1}), name="primeira")
    t.start()
    trocou.wait(5)
    lidos = [safe_io.read_json(alvo)["n"]]  # ler no meio não trava
    safe_io.write_json(alvo, {"n": 2})
    outra.set()
    t.join()
    assert lidos == [1] and safe_io.read_json(alvo) == json.loads(alvo.read_text(encoding="utf-8")) == {"n": 2}


def test_ler_enquanto_muitos_gravam(tmp_path):
    import threading

    alvo, acabou, lidos = tmp_path / "a.json", threading.Event(), []
    safe_io.write_json(alvo, {"n": -1})

    def le():
        while not acabou.is_set():
            lidos.append(safe_io.read_json(alvo)["n"])

    leitores = [threading.Thread(target=le) for _ in range(3)]
    for t in leitores:
        t.start()
    try:
        for _ in range(6):
            with ThreadPoolExecutor(6) as ex:
                list(ex.map(lambda i: safe_io.write_json(alvo, {"n": i}), range(10, 40)))
            assert safe_io.read_json(alvo) == json.loads(alvo.read_text(encoding="utf-8"))
    finally:
        acabou.set()
        for t in leitores:
            t.join()
    assert set(lidos) <= {-1, *range(10, 40)}
