"""V9.6.3 (mobile, revisão dos PRs 255 a 257): aviso do sistema com dado sensível, visita na nuvem e o nome do dono."""
from pathlib import Path

import pytest

from modules import access, celular, cloud_sync, profiles, tts


@pytest.mark.parametrize("tipo,titulo,corpo,sai", [
    ("system", "Atualização do JARVIS", "A versão 9.9 chegou.", True),
    ("system", "Otimização sugerida", "O remédio das 20h está atrasado.", False),
    ("security", "Alerta de segurança", "Alguém mexeu na câmera.", True),
    ("security", "Alerta de segurança", "Tentaram a senha do banco.", False),
    ("announce", "Recado", "Tomar losartana", False),
    ("handoff", "Do seu PC", "a senha do wifi é azul", True),  # o senhor mandou este texto para o próprio celular
    ("news", "Manchete", "Nova vacina chega ao país", True),
])
def test_aviso_sem_categoria_passa_pelo_filtro(tipo, titulo, corpo, sai):
    t, c = celular.texto_para_fora(tipo, "", titulo, corpo)
    assert ((t, c) == (titulo, corpo)) is sai
    if not sai:
        assert "PC" in c and corpo not in c
        assert ("segurança" in c) is (tipo == "security")


def test_so_a_excecao_deliberada_escapa_do_filtro():
    assert celular.TIPO_ABERTO - celular.TIPO_SEM_FILTRO == {"announce", "system", "security"}


@pytest.mark.parametrize("estado,familia,dono,fecha", [
    (access.UNLOCKED, "", True, False),
    (access.LOCKED, "", True, False),  # o senhor saiu e a central travou: o celular é dele e continua recebendo
    (access.GUEST, "", True, True),
    (access.UNLOCKED, "ligada", True, True),
    (access.UNLOCKED, "pausada", True, True),
    (access.UNLOCKED, "", False, True),
])
def test_visita_fecha_os_avisos_da_nuvem_e_a_central_travada_nao(isolated_data, monkeypatch, estado, familia, dono, fecha):
    monkeypatch.setattr(access, "get_state", lambda: estado)
    monkeypatch.setattr(access, "familia", lambda: familia)
    monkeypatch.setattr(profiles, "is_owner_active", lambda: dono)
    assert cloud_sync.snapshot()["familia"] is fecha


def test_a_nuvem_recebe_o_nome_do_dono_e_nao_o_da_voz(isolated_data, monkeypatch):
    monkeypatch.setattr(profiles, "_name", lambda *a: "Fulano")
    monkeypatch.setattr(tts, "voice_params", lambda: ("pt-BR-VozNeural", "+0%", "+0Hz"))
    perfil = cloud_sync.snapshot()["perfil"]
    assert perfil["nome"] == "Fulano" and perfil["prefs"]["voice"]["name"] == "pt-BR-VozNeural"


def test_o_app_so_anda_a_fila_e_guarda_depois_de_mostrar():
    fonte = (Path(__file__).parents[2] / "mobile/android/src/com/patrick/jarvis/NotifyService.java").read_text(encoding="utf-8")
    assert fonte.index("nm.notify(chave, 100") < fonte.index("guardar(ctx, new JSONObject()")
    assert fonte.count("if (receber(ctx, prefs, json,") == 2  # PC e nuvem: o cursor só vai ao fim se passou por todos
    assert "return mostrou || !bloqueadas(ctx);" in fonte
