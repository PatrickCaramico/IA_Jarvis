"""Reconhecimento facial 100% local (OpenCV: detector YuNet + reconhecedor SFace).

Nenhuma imagem do rosto é enviada para a internet: a foto de perfil e a comparação
com a webcam acontecem no seu computador. Só o download inicial dos modelos usa a rede.
"""
from __future__ import annotations

import json
import logging
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, Optional

import requests

from core.lazy import LazyModule

# V9.4.1: OpenCV e numpy só carregam no primeiro uso (ou em segundo plano, depois que o servidor já responde).
# Antes seguravam a subida do backend por vários segundos com o disco frio.
cv2 = LazyModule("cv2")
np = LazyModule("numpy")

from config import settings
from core.safe_io import replace_file
from modules import consumo
from modules.vision import open_camera, release_later

log = logging.getLogger("jarvis.face")

# O OpenCV no Windows não abre arquivos em caminhos com acento (ex.: "Área de Trabalho").
# Por isso os modelos vão para a primeira pasta cujo caminho seja só ASCII.
def _models_dir() -> Path:
    candidates = [
        settings.DATA_DIR / "models",
        Path.home() / ".jarvis" / "models",
        Path(tempfile.gettempdir()) / "jarvis_models",
    ]
    for c in candidates:
        if str(c).isascii():
            return c
    return candidates[0]


PHOTO_PATH = settings.DATA_DIR / "profile.jpg"
META_PATH = settings.DATA_DIR / "profile.json"

_MODELS = {
    "detector": (
        "face_detection_yunet_2023mar.onnx",
        [
            "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
            "https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx",
        ],
    ),
    "recognizer": (
        "face_recognition_sface_2021dec.onnx",
        [
            "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
            "https://huggingface.co/opencv/face_recognition_sface/resolve/main/face_recognition_sface_2021dec.onnx",
        ],
    ),
}

_detector = None
_recognizer = None
# V9.6.2: as redes do OpenCV não podem rodar em duas threads ao mesmo tempo. O preparo (carregar os modelos, os
# vetores das fotos e o aquecimento) fica sob esta trava, para o pré-carregamento da subida e um escaneamento
# que começa logo depois não se atropelarem.
_models_lock = threading.RLock()
_warmed = False


def models_ready() -> bool:
    """V9.6.2: True quando os modelos já estão na memória e aquecidos (o escaneamento vai direto para a câmera)."""
    return _detector is not None and _recognizer is not None and _warmed


def _download(filename: str, urls: list[str]) -> Path:
    folder = _models_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / filename
    if path.exists() and path.stat().st_size > 100_000:
        return path

    last_error: Optional[Exception] = None
    for url in urls:
        tmp = path.with_suffix(".part")
        try:
            log.info("Baixando modelo %s ...", filename)
            with requests.get(url, stream=True, timeout=60) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(1 << 16):
                        f.write(chunk)
            if tmp.stat().st_size < 100_000:
                raise RuntimeError("arquivo baixado é pequeno demais")
            replace_file(tmp, path)  # V8.3.2: resiste ao OneDrive
            return path
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            tmp.unlink(missing_ok=True)

    raise RuntimeError(
        f"Não consegui baixar o modelo {filename} ({last_error}). "
        f"Baixe manualmente de {urls[0]} e salve em {folder}."
    )


def _load_models() -> None:
    global _detector, _recognizer
    if _detector is not None and _recognizer is not None:
        return
    with _models_lock:
        if _detector is not None and _recognizer is not None:
            return
        det_path = _download(*_MODELS["detector"])
        rec_path = _download(*_MODELS["recognizer"])
        try:
            _detector = cv2.FaceDetectorYN.create(str(det_path), "", (320, 320), 0.85, 0.3, 5000)
            _recognizer = cv2.FaceRecognizerSF.create(str(rec_path), "")
        except AttributeError as exc:
            raise RuntimeError(
                "Sua versão do OpenCV é antiga demais. Rode: pip install --upgrade opencv-python"
            ) from exc


def _warm_networks() -> None:
    """V9.6.2: a primeira passada de cada rede é lenta (o OpenCV monta o grafo nela). Medido no PC: o primeiro
    escaneamento levava ~2 s entre o vídeo aparecer e o rosto ser visto. Uma passada num quadro vazio do tamanho
    da webcam reduzida tira esse custo do escaneamento. Não decide nada: só aquece."""
    global _warmed
    if _warmed:
        return
    blank = np.zeros((240, DETECT_WIDTH, 3), dtype=np.uint8)
    _faces(blank)
    _recognizer.feature(np.zeros((112, 112, 3), dtype=np.uint8))
    _warmed = True


def preload(refs: Optional[list[tuple[str, Path]]] = None) -> dict:
    """V9.6.2: prepara o escaneamento antes de ele ser pedido (chamado em segundo plano quando o backend sobe e
    quando a foto muda). Carrega os modelos, aquece as redes e guarda os vetores das fotos cadastradas.

    Antes, tudo isso acontecia dentro do primeiro escaneamento: ~1,7 s de modelo + ~0,4 s da foto + ~2 s de
    aquecimento, com a pessoa olhando para a tela. Devolve o tempo de cada etapa (vai para o log)."""
    took: dict[str, float] = {}
    with _models_lock:
        t = time.monotonic()
        _load_models()
        took["modelos"] = time.monotonic() - t
        t = time.monotonic()
        _warm_networks()
        took["aquecer"] = time.monotonic() - t
        t = time.monotonic()
        refs_ok = len(_reference_embeddings(refs)) if (refs or has_profile()) else 0
        took["fotos"] = time.monotonic() - t
    log.info(
        "Rosto pronto em segundo plano: modelos %.2f s, aquecimento %.2f s, %d foto(s) %.2f s.",
        took["modelos"], took["aquecer"], refs_ok, took["fotos"],
    )
    return took


def _faces(img: np.ndarray) -> list:
    h, w = img.shape[:2]
    _detector.setInputSize((w, h))
    _, faces = _detector.detect(img)
    return [] if faces is None else list(faces)


# Detecção numa cópia reduzida: na webcam de 640 px, 155 ms por quadro caem para ~50 ms.
# As coordenadas voltam para a imagem original, onde o alinhamento e a comparação acontecem.
DETECT_WIDTH = 320


def _detect(img: np.ndarray) -> list:
    h, w = img.shape[:2]
    if w <= DETECT_WIDTH:
        return _faces(img)
    scale = DETECT_WIDTH / w
    small = cv2.resize(img, (DETECT_WIDTH, max(1, int(round(h * scale)))), interpolation=cv2.INTER_AREA)
    out = []
    for f in _faces(small):
        f = np.array(f, dtype=np.float32)
        f[:14] /= scale  # caixa (4) + 5 pontos do rosto (10); o último valor é a confiança
        out.append(f)
    return out


def _embedding(img: np.ndarray) -> tuple[Optional[np.ndarray], int]:
    """Retorna (vetor do maior rosto, nº de rostos). O .copy() é obrigatório:
    o OpenCV reaproveita o mesmo buffer e sobrescreveria o vetor anterior."""
    faces = _faces(img)
    if not faces:
        return None, 0
    face = max(faces, key=lambda f: f[2] * f[3])
    aligned = _recognizer.alignCrop(img, face)
    return _recognizer.feature(aligned).copy(), len(faces)


# ---------- Perfil ----------
def has_profile() -> bool:
    return PHOTO_PATH.exists()


def get_name() -> str:
    try:
        name = json.loads(META_PATH.read_text(encoding="utf-8")).get("name", "")
    except (OSError, ValueError):
        name = ""
    return name.strip() or settings.USER_NAME


def set_name(name: str) -> None:
    """V9.6.2: grava só o nome (primeiro uso: o nome vem antes da foto do rosto)."""
    from core import safe_io

    try:
        meta = json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}
    except (OSError, ValueError):
        meta = {}
    meta = meta if isinstance(meta, dict) else {}
    meta["name"] = name.strip()
    safe_io.write_text(META_PATH, json.dumps(meta, ensure_ascii=False))


def save_profile(image_bytes: bytes, name: str) -> None:
    """Valida (exatamente 1 rosto) e salva a foto de perfil + nome. Lança ValueError se inválida."""
    _load_models()
    img = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Não consegui ler essa imagem. Use uma foto JPG ou PNG.")

    h, w = img.shape[:2]
    if max(h, w) > 1280:
        scale = 1280 / max(h, w)
        img = cv2.resize(img, (int(w * scale), int(h * scale)))

    faces = _faces(img)
    if not faces:
        raise ValueError("Não encontrei nenhum rosto na foto. Use uma foto nítida, de frente e bem iluminada.")
    if len(faces) > 1:
        raise ValueError("Encontrei mais de um rosto na foto. Use uma foto só sua.")

    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 92])
    if not ok:
        raise ValueError("Falha ao salvar a foto.")
    PHOTO_PATH.write_bytes(buf.tobytes())
    META_PATH.write_text(json.dumps({"name": name.strip()}, ensure_ascii=False), encoding="utf-8")
    # V9.6.2: foto nova = as fotos extras da foto antiga saem (podiam ser de outra pessoa ou de outra época)
    folder = extras_dir(PHOTO_PATH)
    if folder.is_dir():
        for old in folder.glob("*.jpg"):
            old.unlink(missing_ok=True)


# ---------- Verificação ----------
FrameCallback = Callable[[dict], None]
CAMERA_OPEN_TIMEOUT = 20.0  # V9.6.2: segundos esperando o driver abrir a webcam (medido: 1 a 3 s; 5 s no MSMF)


def _largest_face(faces: list):
    return max(faces, key=lambda f: f[2] * f[3]) if faces else None


# V9.6.5: rosto menor que isto na imagem é de quem passa ao fundo (numa webcam comum, a mais de um metro): conta como ninguém na
# frente. Antes a câmera comparava e fotografava quem só atravessava a sala. O limiar de reconhecimento não muda.
# Vale onde se compara ou se guarda foto: desbloqueio (verify_against_profile), vigia e PIN errado (look_once) e a câmera pessoal
# (webcam_pessoal.match_owner). Ficam de fora de propósito: a foto que o dono escolheu (_embedding, avatar) e detect_presence, que só
# responde "há alguém?", sem comparar nem guardar; ali, exigir perto trancaria o PC de quem se afastou da mesa sem sair.
PERTO_MIN = 0.08


def _de_perto(faces: list, largura: int) -> list:
    return [f for f in faces if float(f[2]) >= PERTO_MIN * largura]


def _norm_box(face, w: int, h: int) -> Optional[list[float]]:
    if face is None or w <= 0 or h <= 0:
        return None
    x, y, fw, fh = (float(v) for v in face[:4])
    x0, y0 = max(0.0, x / w), max(0.0, y / h)
    x1, y1 = min(1.0, (x + fw) / w), min(1.0, (y + fh) / h)
    return [round(x0, 4), round(y0, 4), round(max(0.0, x1 - x0), 4), round(max(0.0, y1 - y0), 4)]


def _encode_preview(frame: np.ndarray) -> Optional[bytes]:
    """JPEG reduzido só para a transmissão ao vivo (nunca é salvo em disco aqui)."""
    h, w = frame.shape[:2]
    width = max(160, int(settings.FACE_STREAM_WIDTH))
    if w > width:
        frame = cv2.resize(frame, (width, int(h * width / w)))
    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, int(settings.FACE_STREAM_QUALITY)])
    return buf.tobytes() if ok else None


def verify_against_profile(
    timeout: Optional[float] = None,
    on_frame: Optional[FrameCallback] = None,
    refs: Optional[list[tuple[str, Path]]] = None,
    on_stage: Optional[Callable[[str], None]] = None,
) -> dict:
    """Olha para a webcam por até `timeout` segundos e compara com a foto de perfil.

    Retorna {"verified": bool, "saw_face": bool, "score": float, "profile_id": str|None}.
    refs (V4.5): [(id_do_perfil, foto)] para reconhecer entre várias pessoas; sem refs, compara só
    com a foto do perfil ativo, como antes.

    on_frame (opcional): chamado com {"jpeg", "box", "saw_face", "score", "phase"} a no máximo
    FACE_STREAM_FPS quadros por segundo, para mostrar a câmera ao vivo. Fases: searching,
    comparing, verified, failed. Sem on_frame, o comportamento é o de antes. Os quadros só
    existem em memória; a câmera é sempre liberada no finally. O limite FACE_THRESHOLD não muda.

    on_stage (V9.6.2, opcional): avisa a etapa real antes do primeiro quadro: "preparing" (modelos ainda
    carregando; a câmera já está abrindo junto) e "camera" (só falta o driver da webcam abrir).
    """
    timeout = settings.FACE_TIMEOUT if timeout is None else timeout
    t_start = time.monotonic()

    def stage(name: str) -> None:
        if on_stage is None:
            return
        try:
            on_stage(name)
        except Exception:  # noqa: BLE001 - o aviso na tela nunca derruba a verificação
            log.debug("Falha ao avisar a etapa %s", name, exc_info=True)

    # V9.6.2: a câmera começa a abrir JÁ, em paralelo com o preparo. Medido no PC: o driver leva de 1 a 3 s para
    # abrir e o preparo frio ~2 s; antes um esperava o outro terminar. Se a câmera demorar demais, a thread que a
    # abriu a libera sozinha quando conseguir (ninguém fica com a webcam presa).
    first_stage = "camera" if models_ready() else "preparing"
    stage(first_stage)
    opened: dict = {"cap": None, "error": None, "abandoned": False}
    cam_ready = threading.Event()
    cam_guard = threading.Lock()

    def open_cam() -> None:
        try:
            cap_ = open_camera()
        except Exception as exc:  # noqa: BLE001 - devolvido abaixo
            opened["error"] = exc
            cam_ready.set()
            return
        with cam_guard:
            if opened["abandoned"]:
                cap_.release()
                return
            opened["cap"] = cap_
        cam_ready.set()

    def drop_camera() -> None:
        with cam_guard:
            opened["abandoned"] = True
            if opened["cap"] is not None:
                opened["cap"].release()
                opened["cap"] = None

    threading.Thread(target=open_cam, name="jarvis-face-camera", daemon=True).start()

    try:
        with _models_lock:
            _load_models()
            _warm_networks()
            references = _reference_embeddings(refs)
    except Exception:
        drop_camera()
        raise
    if not references:
        drop_camera()
        raise RuntimeError("Não encontrei rosto na foto de perfil salva. Cadastre outra foto.")
    t_prep = time.monotonic() - t_start
    if first_stage != "camera" and not cam_ready.is_set():
        stage("camera")
    if not cam_ready.wait(CAMERA_OPEN_TIMEOUT):
        drop_camera()
        raise RuntimeError("A câmera não abriu a tempo. Verifique se outro app está usando a webcam.")
    if opened["error"] is not None:
        raise opened["error"]
    t_cam = time.monotonic() - t_start

    min_interval = 1.0 / max(1.0, float(settings.FACE_STREAM_FPS))
    last_emit = 0.0

    def emit(frame, box, saw, score, phase, force=False):
        nonlocal last_emit
        if on_frame is None or frame is None:
            return
        now = time.monotonic()
        if not force and now - last_emit < min_interval:
            return
        last_emit = now
        jpeg = _encode_preview(frame)
        if not jpeg:
            return
        try:
            on_frame({"jpeg": jpeg, "box": box, "saw_face": saw, "score": round(max(score, 0.0), 4), "phase": phase})
        except Exception:  # noqa: BLE001 - a transmissão nunca derruba a verificação
            log.debug("Falha ao entregar quadro ao vivo", exc_info=True)

    # Vídeo e análise separados (antes, o vídeo só andava depois de cada detecção e travava):
    # - esta thread lê a câmera e manda o vídeo no ritmo de FACE_STREAM_FPS;
    # - a thread de análise pega sempre o quadro mais novo, detecta e compara.
    lock = threading.Lock()
    fresh = threading.Event()
    stop = threading.Event()
    state: dict = {"frame": None, "seq": 0, "box": None, "saw": False, "best": -1.0, "phase": "searching",
                   "hit": None, "error": None}

    def analyze() -> None:
        done_seq = 0
        try:
            while not stop.is_set():
                if not fresh.wait(0.1):
                    continue
                fresh.clear()
                with lock:
                    frame, seq = state["frame"], state["seq"]
                if frame is None or seq <= 5 or seq == done_seq:  # 5 primeiros: aquecimento da câmera
                    continue
                done_seq = seq
                h, w = frame.shape[:2]
                with _models_lock:  # V9.6.2: nunca junto com o pré-carregamento (as redes não são thread-safe)
                    face = _largest_face(_de_perto(_detect(frame), w))
                if face is None:
                    with lock:
                        state["box"] = None
                        state["phase"] = "searching"
                    continue
                box = _norm_box(face, w, h)
                with lock:
                    state["saw"] = True
                    state["box"] = box
                    state["phase"] = "comparing"
                with _models_lock:
                    emb = _recognizer.feature(_recognizer.alignCrop(frame, face)).copy()
                score, who = max(
                    (float(_recognizer.match(r, emb, cv2.FaceRecognizerSF_FR_COSINE)), pid) for pid, r in references
                )
                with lock:
                    state["best"] = max(state["best"], score)
                if score >= settings.FACE_THRESHOLD:
                    with lock:
                        state["hit"] = (score, who, frame, box)
                    stop.set()
                    return
        except Exception as exc:  # noqa: BLE001 - devolvido para quem chamou, abaixo
            state["error"] = exc
            stop.set()

    # Com todos os núcleos, as redes do OpenCV sufocavam a leitura da webcam (de 23 para 3 a 10 fps
    # medidos). Com 1 núcleo durante a verificação, a câmera segue a ~29 fps e a análise continua.
    threads_before = cv2.getNumThreads()
    cv2.setNumThreads(1)
    cap = opened["cap"]
    worker = threading.Thread(target=analyze, name="jarvis-face-analise", daemon=True)
    worker.start()
    last_frame = None
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline and not stop.is_set():
            ok, frame = cap.read()
            if not ok:
                continue
            last_frame = frame
            with lock:
                state["frame"] = frame
                state["seq"] += 1
                box, saw, best, phase = state["box"], state["saw"], state["best"], state["phase"]
            fresh.set()
            emit(frame, box, saw, best, phase)
    finally:
        stop.set()
        worker.join(timeout=2.0)
        release_later(cap)  # V9.6.2: o resultado sai sem esperar os ~0,3 s do driver fechar a webcam
        cv2.setNumThreads(threads_before)

    if state["error"] is not None:
        raise state["error"]
    if state["hit"] is not None:
        score, who, frame, box = state["hit"]
        log.info(
            "Rosto reconhecido (similaridade %.3f, perfil %s) em %.2f s: preparo %.2f s, câmera aberta em %.2f s.",
            score, who or "ativo", time.monotonic() - t_start, t_prep, t_cam,
        )
        emit(frame, box, True, score, "verified", force=True)
        return {"verified": True, "saw_face": True, "score": score, "profile_id": who}

    best, saw_face = state["best"], state["saw"]
    emit(last_frame, state["box"], saw_face, best, "failed", force=True)
    log.info(
        "Rosto não reconhecido (melhor similaridade %.3f) em %.2f s: preparo %.2f s, câmera aberta em %.2f s.",
        best, time.monotonic() - t_start, t_prep, t_cam,
    )
    return {"verified": False, "saw_face": saw_face, "score": best, "profile_id": None}


def detect_presence(timeout: float = 1.2) -> bool:
    """Checagem rápida de presença (seção 17.5): só detecta se há um rosto, sem comparar
    com a foto e sem salvar imagem. A câmera é liberada no final."""
    _load_models()
    cap = open_camera()
    frames = 0
    deadline = time.monotonic() + max(0.3, timeout)
    try:
        while time.monotonic() < deadline:
            ok, frame = cap.read()
            if not ok:
                continue
            frames += 1
            if frames <= 3:
                continue
            if _detect(frame):
                return True
    finally:
        cap.release()
    return False


# ---------- V9.3: olhada rápida do vigia da câmera ----------
# V9.6.2: um vetor por foto (antes era uma vaga só: o vigia, com uma lista de fotos, e o escaneamento, com outra,
# se revezavam e recalculavam tudo). A chave inclui data e tamanho do arquivo: foto nova = vetor novo.
_ref_cache: dict = {}


def _file_key(path: Path) -> Optional[tuple[int, int]]:
    try:
        st = Path(path).stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


# V9.6.2: fotos extras do rosto ("ERA EU" no relatório de segurança). Uma foto só, de frente, não reconhecia o dono de
# lado, de óculos ou com outra luz: o vigia o registrou como "pessoa não reconhecida" (16/12, 16:19). Cada perfil
# guarda até MAX_EXTRA fotos em <pasta da foto>/rosto_extra/, que valem como referência junto com a principal.
EXTRA_DIRNAME = "rosto_extra"
MAX_EXTRA = 8


def extras_dir(photo: Optional[Path] = None) -> Path:
    return Path(photo or PHOTO_PATH).parent / EXTRA_DIRNAME


def _with_extras(items: list[tuple[Optional[str], Path]]) -> list[tuple[Optional[str], Path]]:
    out = []
    for pid, path in items:
        out.append((pid, path))
        folder = extras_dir(path)
        if folder.is_dir():
            out += [(pid, f) for f in sorted(folder.glob("*.jpg"))]
    return out


# V9.6.2: confiança mínima do detector para achar o rosto numa foto que o dono JÁ confirmou ter rosto (ERA EU).
# A miniatura do vigia tem 360 px e o rosto de lado ficava no limite dos 0,85 padrão: "Não encontrei um rosto nessa
# foto" (16/12, 17:07). Com 0,5 e também em dobro do tamanho, as 4 fotos daquele dia acharam o rosto.
LENIENT_SCORE = 0.5


def _embedding_lenient(img):
    """Como _embedding, mas tenta também com o detector mais tolerante e a imagem ampliada (2x)."""
    emb, _ = _embedding(img)
    if emb is not None:
        return emb
    h, w = img.shape[:2]
    big = cv2.resize(img, (w * 2, h * 2), interpolation=cv2.INTER_CUBIC)
    try:
        _detector.setScoreThreshold(LENIENT_SCORE)
        for candidate in (img, big):
            emb, _ = _embedding(candidate)
            if emb is not None:
                return emb
    finally:
        _detector.setScoreThreshold(0.85)  # o mesmo valor do create() em _load_models
    return None


def _embedding_of_bytes(jpeg: bytes):
    img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None
    with _models_lock:
        _load_models()
        return _embedding_lenient(img)


def photo_matches(jpeg: bytes, refs: Optional[list[tuple[str, Path]]] = None) -> bool:
    """A pessoa desta foto é reconhecida pelas referências atuais (principal + extras)?"""
    emb = _embedding_of_bytes(jpeg)
    if emb is None:
        return False
    references = _reference_embeddings(refs)
    with _models_lock:
        best = max((float(_recognizer.match(r, emb, cv2.FaceRecognizerSF_FR_COSINE)) for _, r in references), default=-1.0)
    return best >= settings.FACE_THRESHOLD


def learn_from_photo(jpeg: bytes, photo: Optional[Path] = None) -> Path:
    """Guarda a foto como referência extra do rosto (o dono confirmou que era ele). ValueError se não houver rosto.
    Mantém as MAX_EXTRA mais novas."""
    if not has_profile():
        raise ValueError("Ainda não há foto do rosto cadastrada.")
    if _embedding_of_bytes(jpeg) is None:
        raise ValueError("Não encontrei um rosto nessa foto.")
    folder = extras_dir(photo)
    folder.mkdir(parents=True, exist_ok=True)
    # nome = o instante em ns (ordena da mais velha para a mais nova); se o relógio repetir, soma 1 até achar um livre.
    # Antes usava só os 3 últimos dígitos dos ns, e no Windows (relógio de ~0,1 ms) duas fotos seguidas se sobrescreviam.
    stamp = time.time_ns()
    path = folder / f"extra_{stamp:020d}.jpg"
    while path.exists():
        stamp += 1
        path = folder / f"extra_{stamp:020d}.jpg"
    path.write_bytes(jpeg)
    for old in sorted(folder.glob("*.jpg"))[:-MAX_EXTRA]:
        old.unlink(missing_ok=True)
    log.info("Rosto: foto extra guardada (%d no total).", len(list(folder.glob("*.jpg"))))
    return path


def extras_count(photo: Optional[Path] = None) -> int:
    folder = extras_dir(photo)
    return len(list(folder.glob("*.jpg"))) if folder.is_dir() else 0


def _reference_embeddings(refs: Optional[list[tuple[str, Path]]] = None) -> list[tuple[Optional[str], np.ndarray]]:
    """Vetores das fotos cadastradas, guardados enquanto as fotos não mudam (a olhada do vigia fica em ~0,3 s e o
    escaneamento não recalcula a foto a cada vez, V9.6.2). V9.6.2: inclui as fotos extras de cada perfil."""
    items = _with_extras(refs or [(None, PHOTO_PATH)])
    out = []
    with _models_lock:
        _load_models()
        for pid, path in items:
            key = _file_key(path)
            if key is None:
                continue
            cached = _ref_cache.get(str(path))
            if cached is not None and cached[0] == key:
                if cached[1] is not None:
                    out.append((pid, cached[1]))
                continue
            try:
                img = cv2.imdecode(np.frombuffer(Path(path).read_bytes(), np.uint8), cv2.IMREAD_COLOR)
            except OSError:
                continue
            emb, _ = _embedding(img) if img is not None else (None, 0)
            _ref_cache[str(path)] = (key, emb)
            if emb is not None:
                out.append((pid, emb))
    return out


# V9.6.2: zona de dúvida do vigia. Entre DOUBT_MIN e o limite (0,363), o rosto não é "conhecido" (não libera nada) mas
# também não é "desconhecido" (não vira "pessoa não reconhecida"). Em 16/12 o dono virou intruso 4 vezes; as fotos
# dele mediam de 0,26 a 0,48 contra a foto de perfil; estranhos costumam ficar abaixo de 0,2 no SFace. O "ERA EU"
# cobre o que ainda ficar abaixo daqui (a foto vira referência extra).
DOUBT_MIN = 0.28


@consumo.conta("camera")  # V9.6.3: o OpenCV abre threads próprias
def look_once(refs: Optional[list[tuple[str, Path]]] = None, warmup: int = 4) -> dict:
    """V9.3: uma olhada pela webcam (local, sem salvar nada): quantos rostos, se algum é de quem está cadastrado e
    quantos são desconhecidos. Devolve {"faces", "longe", "known", "unknown", "doubtful", "best", "jpeg"} — o jpeg (miniatura) só vem
    quando há alguém desconhecido, para o relatório de segurança. A câmera é liberada no final."""
    _load_models()
    references = _reference_embeddings(refs)
    cap = open_camera()
    frame = None
    try:
        for i in range(warmup + 6):  # os primeiros quadros saem escuros (a câmera ajusta a luz)
            ok, img = cap.read()
            if ok:
                frame = img
                if i >= warmup:
                    break
    finally:
        cap.release()
    if frame is None:
        raise RuntimeError("A câmera não entregou imagem.")
    with _models_lock:  # V9.6.2: as redes não rodam em duas threads ao mesmo tempo
        todos = _detect(frame)
    faces = _de_perto(todos, frame.shape[1])  # V9.6.5: quem está ao fundo não é comparado nem vira motivo de foto
    known = unknown = doubtful = 0
    best = -1.0
    for f in faces:
        try:
            with _models_lock:
                emb = _recognizer.feature(_recognizer.alignCrop(frame, f)).copy()
        except cv2.error:
            continue
        score = max((float(_recognizer.match(r, emb, cv2.FaceRecognizerSF_FR_COSINE)) for _, r in references), default=-1.0)
        best = max(best, score)
        if score >= settings.FACE_THRESHOLD:
            known += 1
        elif score >= DOUBT_MIN:
            doubtful += 1  # V9.6.2: perto do limite = provavelmente o dono de lado ou com outra luz; não vira alarme
        else:
            unknown += 1
    jpeg = None
    if unknown or doubtful:  # V9.6.2: o PIN errado com rosto "em dúvida" também guarda a foto
        h, w = frame.shape[:2]
        scale = min(1.0, 360 / max(w, 1))
        small = cv2.resize(frame, (int(w * scale), int(h * scale))) if scale < 1 else frame
        ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 70])
        jpeg = buf.tobytes() if ok else None
    return {"faces": len(faces), "longe": len(todos) - len(faces), "known": known, "unknown": unknown, "doubtful": doubtful, "best": round(best, 3), "jpeg": jpeg}
