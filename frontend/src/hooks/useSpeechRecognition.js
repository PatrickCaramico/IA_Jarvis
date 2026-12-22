import { useCallback, useEffect, useRef, useState } from "react";

// Reconhecimento de voz nativo do navegador (Chrome/Edge).
const SR = typeof window !== "undefined" ? window.SpeechRecognition || window.webkitSpeechRecognition : null;

// V4.5: dentro do app Android do JARVIS, o WebView não tem o reconhecimento do Chrome; o app expõe o
// reconhecedor de voz do Android (JarvisApp.listen) e devolve o texto pelo evento "jarvis-native-speech".
function nativeSpeech() {
  try {
    return typeof window !== "undefined" && Boolean(window.JarvisApp?.hasNativeSpeech?.());
  } catch {
    return false;
  }
}

const ERROR_TEXT = {
  "not-allowed": "O navegador bloqueou o microfone. Clique no cadeado ao lado do endereço e permita o microfone.",
  "service-not-allowed": "O navegador bloqueou o reconhecimento de voz nesta página.",
  "audio-capture": "Não encontrei um microfone. Verifique se ele está conectado.",
  network: "Falha no reconhecimento de voz. Ele precisa de internet.",
};

// V6.5.17: depois que o microfone foi liberado uma vez, não confere de novo a cada toque
// (a conferência atrasava o início e as primeiras palavras, como "abre o", se perdiam).
let micChecked = false;

// V6.6.1: o Chrome só aceita UMA escuta de voz por página. O ouvido contínuo ("Jarvis, ...") fica ligado
// na central; antes de o botão do microfone abrir a dele, pede que o ouvido solte o microfone e espera um
// instante. Sem isso, as duas escutas se derrubavam e o botão dava erro ou não ouvia nada.
export const MIC_CLAIM = "jarvis-mic-claim";
export const MIC_RELEASE = "jarvis-mic-release";
const CLAIM_WAIT_MS = 300;
function micEvent(name) {
  try {
    window.dispatchEvent(new CustomEvent(name));
  } catch {
    /* sem eventos: segue */
  }
}

const SILENCE_TIMEOUT_MS = 2200; // Tempo de silêncio após falar para enviar automaticamente
// V7.2: quando o reconhecimento já FECHOU a frase (sem pedaço em andamento), basta ~1 s de silêncio:
// antes eram sempre 2,2 s, o que deixava o JARVIS com cara de lento logo depois de você parar de falar
const FINAL_SILENCE_MS = 1000;
const MAX_WAIT_TIMEOUT_MS = 15000; // Tempo máximo de espera se você não disser nada

function microphoneError(error) {
  if (error?.name === "NotAllowedError" || error?.name === "SecurityError") {
    return ERROR_TEXT["not-allowed"];
  }
  if (error?.name === "NotFoundError" || error?.name === "DevicesNotFoundError") {
    return ERROR_TEXT["audio-capture"];
  }
  return "Não foi possível acessar o microfone. Verifique as permissões do navegador e tente novamente.";
}

export default function useSpeechRecognition({ onFinal, onError, deviceId, langRef }) {
  const recRef = useRef(null);
  const canceledRef = useRef(false);
  const onFinalRef = useRef(onFinal);
  const onErrorRef = useRef(onError);
  const [listening, setListening] = useState(false);
  const [interim, setInterim] = useState("");

  const silenceTimerRef = useRef(null);
  const maxWaitTimerRef = useRef(null);
  const textBufferRef = useRef("");
  const startingRef = useRef(false);
  const retryRef = useRef(0); // V6.6.1: falha de rede passageira do Chrome: tenta de novo uma vez
  const startRef = useRef(null);

  useEffect(() => {
    onFinalRef.current = onFinal;
    onErrorRef.current = onError;
  }, [onFinal, onError]);

  const clearTimers = () => {
    if (silenceTimerRef.current) clearTimeout(silenceTimerRef.current);
    if (maxWaitTimerRef.current) clearTimeout(maxWaitTimerRef.current);
    silenceTimerRef.current = null;
    maxWaitTimerRef.current = null;
  };

  const nativeRef = useRef(null); // { off() } enquanto o microfone do app Android está ouvindo

  const startNative = useCallback(() => {
    if (nativeRef.current) return;
    canceledRef.current = false;
    textBufferRef.current = "";
    const onEvent = (e) => {
      const { type, text } = e.detail || {};
      if (type === "partial") setInterim(text || "");
      else if (type === "final") { textBufferRef.current = (text || "").trim(); setInterim(textBufferRef.current); }
      else if (type === "error") onErrorRef.current?.(text);
      else if (type === "end") {
        window.removeEventListener("jarvis-native-speech", onEvent);
        nativeRef.current = null;
        setListening(false);
        setInterim("");
        const finalText = textBufferRef.current.trim();
        if (finalText && !canceledRef.current) onFinalRef.current?.(finalText);
      }
    };
    window.addEventListener("jarvis-native-speech", onEvent);
    nativeRef.current = { off: () => window.removeEventListener("jarvis-native-speech", onEvent) };
    setListening(true);
    window.JarvisApp.listen();
  }, []);

  const start = useCallback(async () => {
    if (nativeSpeech()) { startNative(); return; }
    if (!SR || recRef.current || startingRef.current) return;
    if (!window.isSecureContext) {
      onErrorRef.current?.("O microfone exige uma conexão segura. Use localhost ou HTTPS.");
      return;
    }
    startingRef.current = true;
    if (!micChecked) {
      try {
        if (!navigator.mediaDevices?.getUserMedia) {
          throw new Error("media-devices-unavailable");
        }
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: deviceId ? { deviceId: { exact: deviceId } } : true,
        });
        stream?.getTracks().forEach((track) => track.stop());
        micChecked = true;
      } catch (error) {
        startingRef.current = false;
        onErrorRef.current?.(microphoneError(error));
        return;
      }
    }
    canceledRef.current = false;
    textBufferRef.current = "";
    clearTimers();

    micEvent(MIC_CLAIM);
    await new Promise((resolve) => setTimeout(resolve, CLAIM_WAIT_MS));
    if (canceledRef.current) {
      startingRef.current = false;
      micEvent(MIC_RELEASE);
      return;
    }

    const rec = new SR();
    rec.lang = langRef?.current || "pt-BR"; // V9.6.3: "en-US" só na resposta do desafio de inglês
    rec.interimResults = true;
    rec.continuous = true; // Permite ficar ouvindo por mais tempo sem desligar no primeiro silêncio
    rec.maxAlternatives = 1;

    // Timeout máximo se o usuário não falar nada
    maxWaitTimerRef.current = setTimeout(() => {
      if (recRef.current) {
        rec.stop();
      }
    }, MAX_WAIT_TIMEOUT_MS);

    rec.onresult = (event) => {
      let finalChunk = "";
      let partial = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        if (result.isFinal) finalChunk += result[0].transcript;
        else partial += result[0].transcript;
      }
      if (finalChunk) {
        textBufferRef.current = (textBufferRef.current + " " + finalChunk).trim();
      }
      const currentFull = (textBufferRef.current + " " + partial).trim();
      setInterim(currentFull);

      // Reinicia o timer de silêncio após fala
      if (silenceTimerRef.current) clearTimeout(silenceTimerRef.current);
      if (currentFull) {
        // Se começou a falar, cancela o timer de espera inicial
        if (maxWaitTimerRef.current) clearTimeout(maxWaitTimerRef.current);
        silenceTimerRef.current = setTimeout(() => {
          if (recRef.current) rec.stop();
        }, partial.trim() ? SILENCE_TIMEOUT_MS : FINAL_SILENCE_MS);
      }
    };

    // V6.5.17: avisa quando o microfone de fato começou a ouvir (aí já pode falar)
    rec.onaudiostart = () => {
      try {
        window.dispatchEvent(new CustomEvent("jarvis-mic-ready"));
      } catch {
        /* sem eventos: segue */
      }
    };

    rec.onerror = (event) => {
      if (event.error === "not-allowed") micChecked = false;
      if (event.error === "no-speech" || event.error === "aborted") return;
      if (event.error === "network" && retryRef.current === 0 && !textBufferRef.current.trim()) {
        retryRef.current = 1; // reabre sozinho no onend, sem mostrar erro
        return;
      }
      onErrorRef.current?.(ERROR_TEXT[event.error] ?? `Erro no microfone: ${event.error}`);
    };

    rec.onend = () => {
      clearTimers();
      recRef.current = null;
      startingRef.current = false;
      if (retryRef.current === 1 && !canceledRef.current) {
        retryRef.current = 2;
        startRef.current?.();
        return;
      }
      retryRef.current = 0;
      setListening(false);
      setInterim("");
      micEvent(MIC_RELEASE);
      const text = textBufferRef.current.trim();
      if (text && !canceledRef.current) {
        onFinalRef.current?.(text);
      }
    };

    try {
      rec.start();
      recRef.current = rec;
      setListening(true);
    } catch (error) {
      recRef.current = null;
      retryRef.current = 0;
      setListening(false);
      micEvent(MIC_RELEASE);
      onErrorRef.current?.(microphoneError(error));
    } finally {
      startingRef.current = false;
    }
  }, [deviceId, startNative, langRef]);
  startRef.current = start;

  const stop = useCallback(() => {
    clearTimers();
    if (nativeRef.current) { window.JarvisApp?.stopListen?.(false); return; }
    recRef.current?.stop();
  }, []);

  const cancel = useCallback(() => {
    canceledRef.current = true;
    clearTimers();
    if (nativeRef.current) { window.JarvisApp?.stopListen?.(true); return; }
    recRef.current?.abort?.();
  }, []);

  useEffect(() => () => {
    clearTimers();
    recRef.current?.abort?.();
    nativeRef.current?.off();
  }, []);

  return { listening, interim, start, stop, cancel, supported: Boolean(SR) || nativeSpeech() };
}
