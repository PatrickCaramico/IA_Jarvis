"""V9.6.3 (autodiagnóstico): olha o microfone e a saída de som do Windows NUM PROCESSO SEPARADO e curto.

Ler o mudo e o volume passa pelo COM (pycaw), que já derrubou o backend com violação de acesso (08/12); gravar passa pelo
PortAudio. Aqui, se algo assim acontecer, cai só este processo, e o JARVIS responde "não consegui verificar".

O áudio do teste fica na memória deste processo: só saem os números do volume. Nada é gravado nem enviado.

    python audio_sonda.py estado [microfone]      {"microfone": {nome, mudo, volume}, "saida": {...}}
    python audio_sonda.py ouvir [microfone]       {"pico": 0.21, "medio": 0.03}
    python audio_sonda.py desmutar [microfone]    {"mudo": false}
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

SEGUNDOS = 3
TAXA = 16000


# ------------------------------------------------------------------ quem chama (dentro do backend)
def rodar(acao: str, microfone: str = "", prazo: float = 12) -> dict[str, Any]:
    """Roda a sonda e devolve o JSON dela. RuntimeError se ela não respondeu."""
    if os.name != "nt":
        raise RuntimeError("só no Windows")
    r = subprocess.run([sys.executable, str(Path(__file__).resolve()), acao, microfone], capture_output=True, timeout=prazo,  # noqa: S603
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), stdin=subprocess.DEVNULL)
    linhas = r.stdout.decode("utf-8", "replace").strip().splitlines()
    if not linhas:
        raise RuntimeError(f"a sonda de áudio saiu sem resposta (código {r.returncode})")
    return json.loads(linhas[-1])


# ------------------------------------------------------------------ dentro do processo da sonda
def achar_microfone(quer: str, aparelhos: list[dict]) -> Optional[int]:
    """Índice do microfone escolhido nas Configurações (o MME corta o nome em 31 letras). None = o padrão do Windows."""
    alvo = quer.strip().lower()
    achados = [(int(d.get("hostapi", 0)), i) for i, d in enumerate(aparelhos)
               if int(d.get("max_input_channels", 0)) > 0 and (n := str(d.get("name", "")).strip().lower())
               and (n == alvo or alvo.startswith(n) or n.startswith(alvo[:31]))] if alvo else []
    return min(achados)[1] if achados else None


def _volume(dev):
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import IAudioEndpointVolume

    # QueryInterface (e não cast): o cast solta o mesmo objeto duas vezes
    return dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None).QueryInterface(IAudioEndpointVolume)


def _aparelho(quer: str):
    from pycaw.pycaw import AudioUtilities

    if quer:
        for d in AudioUtilities.GetAllDevices():
            if d and str(d.FriendlyName or "").lower() == quer.lower() and str(d.id or "").startswith("{0.0.1."):
                return d
    padrao = AudioUtilities.GetMicrophone()
    return AudioUtilities.CreateDevice(padrao) if padrao is not None else None


def _ler(d) -> Optional[dict]:
    if d is None:
        return None
    v = _volume(getattr(d, "_dev", d))
    return {"nome": str(getattr(d, "FriendlyName", "") or ""), "mudo": bool(v.GetMute()),
            "volume": round(float(v.GetMasterVolumeLevelScalar()) * 100)}


def _estado(quer: str) -> dict:
    from pycaw.pycaw import AudioUtilities

    out = {}
    for chave, pega in (("microfone", lambda: _aparelho(quer)), ("saida", AudioUtilities.GetSpeakers)):
        try:
            out[chave] = _ler(pega())
        except Exception as exc:  # noqa: BLE001 - "elemento não encontrado" = não há aparelho
            out[chave] = None if getattr(exc, "hresult", 0) == -2147023728 else {"erro": type(exc).__name__}
    return out


def _ouvir(quer: str) -> dict:
    import numpy as np
    import sounddevice as sd

    som = sd.rec(SEGUNDOS * TAXA, samplerate=TAXA, channels=1, dtype="int16", device=achar_microfone(quer, list(sd.query_devices())))
    sd.wait()
    x = np.abs(som.astype("float32")) / 32768
    return {"pico": round(float(x.max()), 5), "medio": round(float(np.sqrt((x ** 2).mean())), 5)}


def main(argv: list[str]) -> dict:
    import warnings

    warnings.simplefilter("ignore")
    acao, quer = (argv + ["", ""])[:2]
    if acao == "ouvir":
        return _ouvir(quer)
    import comtypes

    comtypes.CoInitialize()
    if acao == "desmutar":
        d = _aparelho(quer)
        v = _volume(getattr(d, "_dev", d))
        v.SetMute(0, None)
        return {"mudo": bool(v.GetMute())}
    return _estado(quer)


if __name__ == "__main__":
    try:
        resposta = main(sys.argv[1:])
    except Exception as exc:  # noqa: BLE001 - quem chamou recebe o tipo do erro e diz que não conseguiu
        resposta = {"erro": type(exc).__name__}
    sys.stdout.buffer.write((json.dumps(resposta) + "\n").encode("utf-8"))
    sys.stdout.flush()
    os._exit(0)  # sem passar pela limpeza do COM no fim do Python
