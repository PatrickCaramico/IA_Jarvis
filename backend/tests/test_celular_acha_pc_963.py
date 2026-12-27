"""V9.6.3: o app do celular acha o PC quando o endereço dele muda na Wi-Fi de casa.

Em dezembro o roteador deu ao PC os endereços .3, .4, .5, .6 e .7; o app guardava o do pareamento e passava a achar
que o JARVIS estava desligado. Aqui conferimos o código do app (o Android não roda nos testes).
"""
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "mobile" / "android" / "src" / "com" / "patrick" / "jarvis"


def _read(name: str) -> str:
    return (SRC / name).read_text(encoding="utf-8")


def test_pcfinder_pergunta_a_wifi_com_a_chave_do_celular():
    src = _read("PcFinder.java")
    assert "/api/health" in src and "X-Jarvis-Token" in src
    assert "code == 200 || code == 403" in src and 'contains("json")' in src  # só aceita o JARVIS deste celular
    assert "TRANSPORT_WIFI" in src  # nunca varre a rede de dados móveis
    assert "for (int i = 1; i < 255; i++)" in src and "host.equals(old)" in src
    assert 'getQueryParameter("api") != null) return null' in src  # pelo túnel o endereço não muda
    assert "LIMIT_S = 25" in src and "THREADS = 32" in src


def test_app_procura_o_pc_quando_o_endereco_salvo_falha():
    src = _read("MainActivity.java")
    assert '"nada".equals(casa.motivo) && findMovedPc()' in src  # V9.6.7: só procura quando ninguém respondeu
    assert "FIND_EVERY_MS = 90_000" in src  # não varre a rede o tempo todo
    assert "prefs.edit().putString(KEY_URL, fresh).apply();" in src
    assert 'String now = prefs.getString(KEY_URL, saved);' in src  # abre o endereço novo


def test_avisos_do_celular_tambem_procuram_o_pc():
    src = _read("NotifyService.java")
    assert "falhas % 4 == 0" in src and "PcFinder.find(ctx, u)" in src
