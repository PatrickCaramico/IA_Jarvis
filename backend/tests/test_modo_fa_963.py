"""V9.6.3: Modo Fã — voz sombria (mais grave e lenta com o modo ligado) e frases de ameaça."""
from modules import modo_fa as fa
from modules import tts


def _prefs(**fa_extra):
    return {"voice_style": "natural", "modo_fa": {"ativo": True, "assistido": False, **fa_extra}}


def test_voice_shift_so_com_o_modo_ligado():
    assert fa.voice_shift(_prefs()) == (fa.VOZ_SOMBRIA_VELOCIDADE, fa.VOZ_SOMBRIA_TOM_HZ)
    assert fa.voice_shift(_prefs(ativo=False)) is None
    assert fa.voice_shift(_prefs(assistido=True)) is None
    assert fa.voice_shift(_prefs(voz_sombria=False)) is None
    assert fa.voice_shift({}) is None and fa.voice_shift(None) is None


def test_voz_desce_com_o_modo_ligado(monkeypatch):
    from modules import prefs

    monkeypatch.setattr(prefs, "_load", lambda: {"voice_style": "natural"})
    voz, rate, pitch = tts.voice_params()
    assert (rate, pitch) == ("-4%", "-3Hz")
    monkeypatch.setattr(prefs, "_load", lambda: _prefs())
    voz2, rate2, pitch2 = tts.voice_params()
    assert voz2 == voz and rate2 == "-9%" and pitch2 == "-5Hz"  # suave: a de -13 Hz soava robótica


def test_combine_pitch_limita():
    assert tts.combine_pitch("-3Hz", -10) == "-13Hz"
    assert tts.combine_pitch("+0Hz", -60) == "-40Hz"
    assert tts.combine_pitch("lixo", 5) == "+5Hz"


def test_voz_sombria_vem_ligada_e_valida():
    assert fa.normalize({})["voz_sombria"] is True
    err, st = fa.validate({"ativo": True, "voz_sombria": 0})
    assert err is None and st["voz_sombria"] is False


def test_frases_de_ameaca_curtas():
    assert len(fa.SOMBRIAS) >= 8
    for frase in fa.SOMBRIAS:
        assert frase.endswith(".") and len(frase) <= 80
