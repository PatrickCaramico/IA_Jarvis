"""V9.6.2: escudo do Palmeiras nítido no placar do Modo Torcedor.

Antes, o placar mostrava o `palmeiras_shield.png`, um papel de parede de 682x1024 com fundo verde:
encolhido a 44 px virava um retângulo verde com o escudo pequeno e borrado. Agora o backend serve
primeiro o `palmeiras_crest.png` (só o escudo, quadrado e com fundo transparente, como os da ESPN).
O teste lê o PNG só com `zlib` porque o venv do JARVIS não tem o Pillow.
"""

import struct
import zlib
from pathlib import Path

from fastapi.testclient import TestClient

from config import settings
from modules import sports_provider

FAN_DIR = settings.BASE_DIR / "frontend" / "public" / "fan" / "palmeiras"
CREST = FAN_DIR / "palmeiras_crest.png"
SHIELD = FAN_DIR / "palmeiras_shield.png"


def _read_png_rgba(path: Path) -> tuple[int, int, list[bytes]]:
    """Decodifica um PNG RGBA de 8 bits, sem entrelaçamento: (largura, altura, linhas de pixels)."""
    blob = path.read_bytes()
    assert blob[:8] == b"\x89PNG\r\n\x1a\n", "não é PNG"
    pos, idat, header = 8, b"", None
    while pos < len(blob):
        size, kind = struct.unpack(">I4s", blob[pos:pos + 8])
        data = blob[pos + 8:pos + 8 + size]
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", data)
        elif kind == b"IDAT":
            idat += data
        pos += 12 + size
    width, height, depth, color, _, _, interlace = header
    assert (depth, color, interlace) == (8, 6, 0), "o escudo precisa ser RGBA de 8 bits (com transparência)"
    raw = zlib.decompress(idat)
    bpp, stride = 4, width * 4
    rows, prev, i = [], bytearray(stride), 0
    for _ in range(height):
        kind, line = raw[i], bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b = prev[x]
            c = prev[x - bpp] if x >= bpp else 0
            if kind == 1:
                line[x] = (line[x] + a) & 0xFF
            elif kind == 2:
                line[x] = (line[x] + b) & 0xFF
            elif kind == 3:
                line[x] = (line[x] + (a + b) // 2) & 0xFF
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[x] = (line[x] + pred) & 0xFF
        rows.append(bytes(line))
        prev = line
    return width, height, rows


def _alpha(rows: list[bytes], x: int, y: int) -> int:
    return rows[y][x * 4 + 3]


def test_escudo_recortado_e_quadrado_transparente_e_nitido():
    assert CREST.exists(), "falta o escudo recortado do Palmeiras"
    width, height, rows = _read_png_rgba(CREST)
    assert width == height, "o escudo precisa ser quadrado, como o do adversário"
    assert width >= 128, "resolução baixa demais para ficar nítido em tela de alta densidade"
    # cantos transparentes (o escudo é redondo) e o miolo opaco: nada de retângulo verde
    last = width - 1
    for x, y in ((0, 0), (last, 0), (0, last), (last, last), (3, 3), (last - 3, last - 3)):
        assert _alpha(rows, x, y) == 0, f"canto ({x}, {y}) não é transparente"
    mid = width // 2
    for x, y in ((mid, mid), (mid, 4), (4, mid), (mid, last - 4), (last - 4, mid)):
        assert _alpha(rows, x, y) == 255, f"ponto ({x}, {y}) do escudo não é opaco"
    # o escudo ocupa o quadro inteiro (mesmo enquadramento dos escudos da ESPN)
    opaque_cols = [x for x in range(width) if _alpha(rows, x, mid) > 128]
    assert opaque_cols[0] <= 3 and opaque_cols[-1] >= last - 3


def test_caminho_local_prefere_o_recorte():
    assert sports_provider.resolve_logo_path("palmeiras", "ours") == str(CREST)


def test_sem_recorte_usa_o_escudo_antigo_de_reserva(tmp_path, monkeypatch):
    folder = tmp_path / "frontend" / "public" / "fan" / "palmeiras"
    folder.mkdir(parents=True)
    monkeypatch.setattr(settings, "BASE_DIR", tmp_path)
    assert sports_provider.resolve_logo_path("palmeiras", "ours") is None
    (folder / "palmeiras_shield.png").write_bytes(b"x")
    assert sports_provider.resolve_logo_path("palmeiras", "ours") == str(folder / "palmeiras_shield.png")
    (folder / "palmeiras_crest.png").write_bytes(b"y")
    assert sports_provider.resolve_logo_path("palmeiras", "ours") == str(folder / "palmeiras_crest.png")


def test_rota_do_placar_entrega_o_recorte():
    from main import app

    response = TestClient(app).get("/api/fan/logo/ours")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/png")
    assert response.content == CREST.read_bytes()


def test_rota_sem_escudo_local_responde_vazio(tmp_path, monkeypatch):
    from main import app

    monkeypatch.setattr(settings, "BASE_DIR", tmp_path)
    response = TestClient(app).get("/api/fan/logo/ours")
    assert response.status_code == 204


def test_papel_de_parede_continua_para_o_fundo_do_modo_torcedor():
    # o `_shield.png` segue como fundo (FanModeBackground, ArcReactorHUD e `badge_url`)
    assert SHIELD.exists()
