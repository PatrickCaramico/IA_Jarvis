import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../utils/api.js";
import { criarFalaWeb } from "../utils/falaWeb.js";
import { ouvirNoPc, pararNoPc } from "../utils/pcMic.js";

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

// V9.6.3: `noPc` = esta tela está no próprio PC: quem ouve é o ouvido dele (o áudio não sai do PC, e não há reserva pelo
// navegador). O reconhecimento do Chrome ou do Android fica só para outro aparelho (celular, tablet).
export default function useSpeechRecognition({ onFinal, onError, deviceId, langRef, noPc = false }) {
  const onFinalRef = useRef(onFinal);
  const onErrorRef = useRef(onError);
  const [listening, setListening] = useState(false);
  const [interim, setInterim] = useState("");
  const [opening, setOpening] = useState(false); // pediu e o microfone ainda não abriu (permissão, ouvido do PC): não diz "Ouvindo"

  useEffect(() => {
    onFinalRef.current = onFinal;
    onErrorRef.current = onError;
  }, [onFinal, onError]);

  const fechou = useCallback(() => {
    setOpening(false);
    setListening(false);
    setInterim("");
  }, []);
  const abriu = useCallback(() => {
    setOpening(false);
    setListening(true);
  }, []);

  const nativeRef = useRef(null); // { off() } enquanto o microfone do app Android está ouvindo

  const startNative = useCallback(() => {
    if (nativeRef.current) return;
    let texto = "";
    const onEvent = (e) => {
      const { type, text } = e.detail || {};
      if (type === "start") abriu();
      else if (type === "partial") { abriu(); setInterim(text || ""); }
      else if (type === "final") { texto = (text || "").trim(); setInterim(texto); }
      else if (type === "error") onErrorRef.current?.(text);
      else if (type === "end") {
        nativeRef.current?.off();
        fechou();
        if (texto) onFinalRef.current?.(texto);
      }
    };
    window.addEventListener("jarvis-native-speech", onEvent);
    nativeRef.current = { off: () => { window.removeEventListener("jarvis-native-speech", onEvent); nativeRef.current = null; } };
    setOpening(true);
    window.JarvisApp.listen();
  }, [abriu, fechou]);

  const pcRef = useRef(null); // o pedido em andamento no ouvido do PC
  const startPc = useCallback(async () => {
    if (pcRef.current) return;
    if (langRef?.current?.startsWith("en")) {
      onErrorRef.current?.("Aqui no PC eu só entendo português pelo microfone. Responda em inglês escrevendo.");
      return;
    }
    const controle = { id: "", cancelado: false };
    pcRef.current = controle;
    setOpening(true);
    const { texto, conf } = await ouvirNoPc({
      api,
      controle,
      avisar: (tipo, t) => {
        if (pcRef.current !== controle) return;
        if (tipo === "ouvindo") {
          setOpening(false);
          setListening(true);
          window.dispatchEvent(new CustomEvent("jarvis-mic-ready"));
        } else if (tipo === "parcial") setInterim(t);
        else if (tipo === "erro") onErrorRef.current?.(t);
      },
    });
    if (pcRef.current !== controle) return; // cancelado: outra fala pode já ter começado
    pcRef.current = null;
    setOpening(false);
    setListening(false);
    setInterim("");
    if (texto) onFinalRef.current?.(texto, { nome: false, conf, som: false });
  }, [langRef]);

  const micRef = useRef(deviceId);
  micRef.current = deviceId;
  const webRef = useRef(null); // o microfone do navegador (utils/falaWeb.js)
  const web = useCallback(() => {
    webRef.current ||= criarFalaWeb({
      SR,
      pedirMic: async () => {
        if (!navigator.mediaDevices?.getUserMedia) throw new Error("media-devices-unavailable");
        const stream = await navigator.mediaDevices.getUserMedia({ audio: micRef.current ? { deviceId: { exact: micRef.current } } : true });
        stream?.getTracks().forEach((track) => track.stop());
      },
      avisar: (tipo, texto) => {
        if (tipo === "abrindo") setOpening(true);
        else if (tipo === "ouvindo") {
          abriu();
          window.dispatchEvent(new CustomEvent("jarvis-mic-ready"));
        } else if (tipo === "parcial") setInterim(texto);
        else if (tipo === "erro") onErrorRef.current?.(texto);
        else {
          fechou();
          if (texto) onFinalRef.current?.(texto);
        }
      },
    });
    return webRef.current;
  }, [abriu, fechou]);

  const start = useCallback(() => {
    if (noPc) { startPc(); return; }
    if (nativeSpeech()) { startNative(); return; }
    if (!SR) return;
    if (!window.isSecureContext) {
      onErrorRef.current?.("O microfone exige uma conexão segura. Use localhost ou HTTPS.");
      return;
    }
    web().start(langRef?.current || "pt-BR");
  }, [startNative, startPc, noPc, langRef, web]);

  const stop = useCallback(() => {
    if (pcRef.current) { pararNoPc(api, pcRef.current); return; }
    if (nativeRef.current) { window.JarvisApp?.stopListen?.(false); return; }
    webRef.current?.stop();
  }, []);

  const cancel = useCallback(() => {
    if (pcRef.current) {
      pararNoPc(api, pcRef.current, true);
      pcRef.current = null;
      fechou();
      return;
    }
    if (nativeRef.current) { // o Android não avisa que cancelou: quem fecha é a tela, e o próximo toque já pode abrir
      nativeRef.current.off();
      window.JarvisApp?.stopListen?.(true);
      fechou();
      return;
    }
    webRef.current?.cancel();
  }, [fechou]);

  useEffect(() => () => {
    if (pcRef.current) pararNoPc(api, pcRef.current, true);
    pcRef.current = null;
    webRef.current?.cancel();
    nativeRef.current?.off();
  }, []);

  return { listening, opening, interim, start, stop, cancel, supported: noPc || Boolean(SR) || nativeSpeech() };
}
