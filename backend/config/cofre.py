"""V9.6.2: cofre das chaves do JARVIS (IA, Spotify, Google, e-mail, nuvem).

Antes, toda chave ficava em texto puro no .env (inclusive a colada na central, em Cérebro). Para virar um produto
que outra pessoa instala, a chave precisa ficar guardada com segurança:

- no Windows, cada chave é cifrada com a DPAPI (CryptProtectData, escopo do usuário): só o mesmo usuário, no mesmo
  PC, consegue abrir. Copiar o arquivo para outro PC ou outro usuário não revela nada;
- fora do Windows (os testes do CI, em Linux), cifra com Fernet e uma chave local em ``cofre.key`` (permissão só do
  dono). É mais fraco que a DPAPI, mas nunca é texto puro.

O arquivo é ``data/cofre.json`` (``{"versao": 1, "metodo": "dpapi", "itens": {"NOME": "base64"}}``). Ao ligar, o
``config/settings.py`` chama ``carregar()``, que põe cada chave em ``os.environ`` antes de as configurações serem
lidas: o resto do JARVIS continua lendo ``settings.GROQ_API_KEY`` como sempre. A chave guardada no cofre vale mais
que a do .env (é a mais nova, colada pela central).

Regras: a chave nunca vai para o log nem volta para a central (só "guardada" ou não); só nomes da lista ``NOMES``
entram (nada de gravar variável qualquer vinda de um pedido).
"""
from __future__ import annotations

import base64
import logging
import os
import re
import threading
from pathlib import Path
from typing import Optional

from core import safe_io

log = logging.getLogger("jarvis.cofre")

# As únicas variáveis que o cofre aceita (segredos de verdade e os identificadores dos apps OAuth)
NOMES = (
    "GROQ_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
    "SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET",
    "EMAIL_IMAP_PASSWORD", "JARVIS_NUVEM_CHAVE",
)
_ENTROPIA = b"JARVIS-cofre-v1"
_PATH: Path = Path(__file__).resolve().parents[2] / "data" / "cofre.json"
_lock = threading.Lock()


class CofreErro(RuntimeError):
    """O cofre não conseguiu cifrar/decifrar (a mensagem é calma e não traz a chave)."""


# --------------------------------------------------------------------------- cifra
def _metodo() -> str:
    return "dpapi" if os.name == "nt" else "fernet"


def _dpapi(dados: bytes, cifrar: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    entrada_buf = ctypes.create_string_buffer(dados, len(dados))
    entropia_buf = ctypes.create_string_buffer(_ENTROPIA, len(_ENTROPIA))
    entrada = _Blob(len(dados), ctypes.cast(entrada_buf, ctypes.POINTER(ctypes.c_char)))
    entropia = _Blob(len(_ENTROPIA), ctypes.cast(entropia_buf, ctypes.POINTER(ctypes.c_char)))
    saida = _Blob()
    sem_janela = 0x1  # CRYPTPROTECT_UI_FORBIDDEN: nunca abre janela pedindo nada
    if cifrar:
        ok = crypt32.CryptProtectData(ctypes.byref(entrada), "JARVIS", ctypes.byref(entropia), None, None,
                                      sem_janela, ctypes.byref(saida))
    else:
        ok = crypt32.CryptUnprotectData(ctypes.byref(entrada), None, ctypes.byref(entropia), None, None,
                                        sem_janela, ctypes.byref(saida))
    if not ok:
        raise CofreErro(f"A DPAPI do Windows recusou (erro {ctypes.GetLastError()}).")
    try:
        return ctypes.string_at(saida.pbData, saida.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(saida.pbData, ctypes.c_void_p))


def _fernet():
    from cryptography.fernet import Fernet

    chave_path = _PATH.with_name("cofre.key")
    if chave_path.is_file():
        chave = chave_path.read_bytes().strip()
    else:
        chave = Fernet.generate_key()
        chave_path.parent.mkdir(parents=True, exist_ok=True)
        safe_io.write_text(chave_path, chave.decode("ascii"))
        try:
            os.chmod(chave_path, 0o600)
        except OSError:
            log.warning("Não consegui restringir a permissão do cofre.key")
    return Fernet(chave)


def cifrar(texto: str, metodo: Optional[str] = None) -> str:
    dados = texto.encode("utf-8")
    metodo = metodo or _metodo()
    try:
        bruto = _dpapi(dados, True) if metodo == "dpapi" else _fernet().encrypt(dados)
    except CofreErro:
        raise
    except Exception as exc:  # noqa: BLE001 - qualquer falha da cifra vira um erro calmo (detalhe no log)
        log.exception("Falha ao cifrar uma chave no cofre")
        raise CofreErro("Não consegui guardar a chave com segurança.") from exc
    return base64.b64encode(bruto).decode("ascii")


def decifrar(valor: str, metodo: Optional[str] = None) -> str:
    metodo = metodo or _metodo()
    try:
        bruto = base64.b64decode(valor)
        dados = _dpapi(bruto, False) if metodo == "dpapi" else _fernet().decrypt(bruto)
    except CofreErro:
        raise
    except Exception as exc:  # noqa: BLE001
        raise CofreErro("Não consegui abrir uma chave do cofre (outro usuário ou outro PC?).") from exc
    return dados.decode("utf-8")


# --------------------------------------------------------------------------- arquivo
def _ler() -> dict:
    data = safe_io.read_json(_PATH) if _PATH.is_file() else None
    if not isinstance(data, dict) or not isinstance(data.get("itens"), dict):
        return {"versao": 1, "metodo": _metodo(), "itens": {}}
    return data


def _validar_nome(nome: str) -> str:
    nome = str(nome or "").strip().upper()
    if nome not in NOMES:
        raise KeyError(nome)
    return nome


def guardar(nome: str, valor: str, aplicar: bool = True) -> None:
    """Cifra e grava a chave (valor vazio = apaga). Com ``aplicar``, já vale neste processo (os.environ)."""
    nome = _validar_nome(nome)
    valor = (valor or "").strip()
    if re.search(r"[\r\n\x00]", valor):
        raise ValueError("A chave tem caracteres inválidos.")
    with _lock:
        data = _ler()
        if valor:
            data["itens"][nome] = cifrar(valor, data.get("metodo"))
        else:
            data["itens"].pop(nome, None)
        _PATH.parent.mkdir(parents=True, exist_ok=True)
        safe_io.write_json(_PATH, data)
    if aplicar:
        if valor:
            os.environ[nome] = valor
        else:
            os.environ.pop(nome, None)
    log.info("Cofre: %s %s.", nome, "guardada" if valor else "apagada")


def apagar(nome: str, aplicar: bool = True) -> None:
    guardar(nome, "", aplicar=aplicar)


def ler(nome: str) -> str:
    nome = _validar_nome(nome)
    data = _ler()
    valor = data["itens"].get(nome)
    return decifrar(valor, data.get("metodo")) if valor else ""


def guardadas() -> list[str]:
    """Os NOMES guardados (nunca os valores): é o que a central pode ver."""
    return sorted(n for n in _ler()["itens"] if n in NOMES)


def carregar() -> list[str]:
    """Põe as chaves do cofre em os.environ (chamado pelo settings.py ao ligar). Uma chave ilegível é pulada
    (fica no log, sem o valor) e as outras continuam valendo. Devolve os nomes carregados."""
    try:
        data = _ler()
    except Exception:  # noqa: BLE001 - cofre ilegível não pode impedir o JARVIS de ligar
        log.exception("Não consegui ler o cofre de chaves")
        return []
    feitos = []
    for nome, valor in data["itens"].items():
        if nome not in NOMES or not valor:
            continue
        try:
            os.environ[nome] = decifrar(valor, data.get("metodo"))
            feitos.append(nome)
        except CofreErro:
            log.warning("Cofre: não consegui abrir %s (foi guardada por outro usuário/PC?). Cole de novo.", nome)
    return feitos


def valor_env(bruto: str) -> str:
    """O valor de uma linha do .env como o python-dotenv lê: entre aspas, ou sem o comentário (" #...")."""
    bruto = (bruto or "").strip()
    if bruto[:1] in ("'", '"'):
        fim = bruto.find(bruto[0], 1)
        return bruto[1:fim] if fim > 0 else bruto[1:]
    if bruto.startswith("#"):
        return ""
    return bruto.split(" #", 1)[0].strip()


def migrar_env(env_path: Path) -> list[str]:
    """Move os segredos do .env para o cofre e deixa a linha vazia no .env (o resto do arquivo fica igual).
    Usado pela migração da pasta antiga e pelo botão da central. Devolve os nomes movidos."""
    env_path = Path(env_path)
    if not env_path.is_file():
        return []
    linhas = env_path.read_text(encoding="utf-8", errors="replace").splitlines()
    movidos, saida = [], []
    for linha in linhas:
        m = re.match(r"^\s*([A-Z0-9_]+)\s*=\s*(.*)$", linha)
        if m and m.group(1) in NOMES:
            valor = valor_env(m.group(2))
            if valor:
                guardar(m.group(1), valor, aplicar=False)
                movidos.append(m.group(1))
                saida.append(f"{m.group(1)}=  # V9.6.2: guardada no cofre (data/cofre.json)")
                continue
        saida.append(linha)
    if movidos:
        safe_io.write_text(env_path, "\n".join(saida) + "\n")
        log.info("Cofre: %d segredo(s) saíram do .env.", len(movidos))
    return movidos
