import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import useEscape from "../hooks/useEscape.js";
import { cloudShimActive } from "../utils/cloudShim.js";
import { ME_FRAME_W, ME_POLL_MS, coverBox, loadMeOff, meEnabled, nextMeState, saveMeOff } from "../utils/webcamMe.js";
import WebcamMeCard from "./WebcamMeCard.jsx";

// V6.8.2: câmera do APARELHO, como na Alexa ("Jarvis, abre a câmera").
// - Ao vivo, só aqui: nenhuma imagem sai do aparelho enquanto você só olha.
// - FOTO: salva no aparelho (download). TROCAR: frontal/traseira.
// - O QUE É ISSO?: manda UMA foto à IA (PC ou nuvem) e a resposta aparece e é falada.
// autoShot: "tira uma foto" -> contagem 3, 2, 1 e foto.
export default function CameraWindow({ api, onClose, onAnswer, autoShot = false, autoAsk = "" }) {
  const galleryRef = useRef(null); // V7.8: 🖼 GALERIA
  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const [facing, setFacing] = useState("user");
  const [error, setError] = useState("");
  const [count, setCount] = useState(autoShot ? 3 : 0);
  const [flash, setFlash] = useState(false);
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState("");
  const [diag, setDiag] = useState(null); // V6.9: diagnóstico do item (janela)
  const [question, setQuestion] = useState("");
  const [shots, setShots] = useState(0);

  useEffect(() => {
    let alive = true;
    (async () => {
      setError("");
      try {
        streamRef.current?.getTracks().forEach((t) => t.stop());
        const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: facing, width: { ideal: 1280 } }, audio: false });
        if (!alive) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        streamRef.current = stream;
        if (videoRef.current) videoRef.current.srcObject = stream;
      } catch (err) {
        setError(err?.name === "NotAllowedError"
          ? "O acesso à câmera foi negado. Permita a câmera para o JARVIS (no navegador: cadeado ao lado do endereço)."
          : "Não encontrei uma câmera neste aparelho.");
      }
    })();
    return () => {
      alive = false;
    };
  }, [facing]);

  useEffect(() => () => streamRef.current?.getTracks().forEach((t) => t.stop()), []);

  const grab = useCallback((maxWidth = 1280) => {
    const v = videoRef.current;
    if (!v || !v.videoWidth) return null;
    const scale = Math.min(1, maxWidth / v.videoWidth);
    const c = document.createElement("canvas");
    c.width = Math.round(v.videoWidth * scale);
    c.height = Math.round(v.videoHeight * scale);
    const ctx = c.getContext("2d");
    if (facing === "user") {
      ctx.translate(c.width, 0);
      ctx.scale(-1, 1); // a frontal aparece espelhada na tela; a foto sai como no espelho também
    }
    ctx.drawImage(v, 0, 0, c.width, c.height);
    return c;
  }, [facing]);

  const takePhoto = useCallback(() => {
    const c = grab(1920);
    if (!c) return;
    setFlash(true);
    setTimeout(() => setFlash(false), 180);
    c.toBlob((blob) => {
      if (!blob) return;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      const now = new Date();
      a.href = url;
      a.download = `jarvis-foto-${now.toISOString().slice(0, 19).replace(/[:T]/g, "-")}.jpg`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 2000);
      setShots((n) => n + 1);
    }, "image/jpeg", 0.92);
  }, [grab]);

  // "tira uma foto": 3, 2, 1
  useEffect(() => {
    if (count <= 0) return undefined;
    const t = setTimeout(() => {
      if (count === 1) takePhoto();
      setCount((n) => n - 1);
    }, 900);
    return () => clearTimeout(t);
  }, [count, takePhoto]);

  const ask = async (spoken) => {
    const c = grab(1024);
    if (!c || asking) return;
    setAsking(true);
    setAnswer("");
    setDiag(null);
    try {
      const image = c.toDataURL("image/jpeg", 0.8);
      const r = await api("/api/camera/ask", { method: "POST", body: JSON.stringify({ image, question: (typeof spoken === "string" ? spoken : question).trim() }), timeout: 45_000 });
      setAnswer(r.text || "");
      if (r.diagnostico?.item) setDiag({ ...r.diagnostico, photo: c.toDataURL("image/jpeg", 0.7) });
      onAnswer?.(r.text || "");
    } catch (err) {
      setAnswer(err.message || "Não consegui analisar a foto agora.");
    } finally {
      setAsking(false);
    }
  };

  // "o que é isso?" falado com a câmera aberta
  const askRef = useRef(null);
  askRef.current = ask;
  useEffect(() => {
    const onAsk = (e) => {
      setQuestion(e.detail || "");
      setTimeout(() => askRef.current?.(e.detail || ""), 0);
    };
    window.addEventListener("jarvis-camera-ask", onAsk);
    return () => window.removeEventListener("jarvis-camera-ask", onAsk);
  }, []);

  // V6.9: "abre a câmera e analisa": quando a imagem estabiliza (2,5 s), analisa sozinho uma vez
  const autoAskDone = useRef(false);
  useEffect(() => {
    if (!autoAsk || autoAskDone.current) return undefined;
    const t = setInterval(() => {
      if (videoRef.current?.videoWidth && !autoAskDone.current) {
        autoAskDone.current = true;
        clearInterval(t);
        setTimeout(() => askRef.current?.(autoAsk), 2500);
      }
    }, 300);
    return () => clearInterval(t);
  }, [autoAsk]);

  // V9.6.2: cartão "sobre você". A cada 3 s um quadro pequeno vai SÓ ao seu PC (nunca à nuvem), que compara com a
  // foto do dono; sendo você, o cartão aparece ao lado do rosto. Outra pessoa: nada aparece (e o PC nem diz quem é).
  // O quadro não é guardado; fechou a câmera, o cartão some junto. O botão 👤 desliga (lembrado neste aparelho).
  const [meOff, setMeOff] = useState(loadMeOff);
  const [me, setMe] = useState({ card: null, box: null, seenAt: 0 });
  const meOn = meEnabled({ facing, off: meOff }) && !error && !cloudShimActive();
  useEffect(() => {
    if (!meOn) {
      setMe({ card: null, box: null, seenAt: 0 });
      return undefined;
    }
    let alive = true;
    let busy = false;
    const tick = async () => {
      if (busy || document.hidden) return;
      const c = grab(ME_FRAME_W);
      if (!c) return;
      busy = true;
      try {
        const r = await api("/api/webcam/me", { method: "POST", body: JSON.stringify({ image: c.toDataURL("image/jpeg", 0.75) }), timeout: 12_000 });
        if (alive) setMe((cur) => nextMeState(cur, r));
      } catch {
        if (alive) setMe((cur) => nextMeState(cur, null)); // sem resposta: o cartão espera um pouco e some
      } finally {
        busy = false;
      }
    };
    const first = setTimeout(tick, 1200); // a câmera leva ~1 s para clarear a imagem
    const t = setInterval(tick, ME_POLL_MS);
    return () => {
      alive = false;
      clearTimeout(first);
      clearInterval(t);
    };
  }, [meOn, grab, api]);
  const meFace = me.card && me.box && videoRef.current
    ? coverBox(me.box, videoRef.current.videoWidth, videoRef.current.videoHeight, videoRef.current.clientWidth, videoRef.current.clientHeight)
    : null;

  useEscape(onClose);

  return createPortal(
    <div className="camw-overlay" role="dialog" aria-modal="true" aria-label="Câmera do JARVIS">
      <div className="camw">
        <header className="camw-head">
          <span>📷 CÂMERA</span>
          <small>{shots ? `${shots} ${shots === 1 ? "foto salva" : "fotos salvas"} neste aparelho` : meOn ? "Ao vivo; seu PC confere se é você (nada é gravado)" : "Ao vivo só aqui: nada sai do aparelho"}</small>
          <button type="button" className="camw-x" onClick={onClose} aria-label="Fechar a câmera">✕</button>
        </header>
        <div className="camw-view">
          {error ? <p className="camw-error" role="alert">{error}</p> : (
            <video ref={videoRef} autoPlay playsInline muted className={facing === "user" ? "is-mirror" : ""} />
          )}
          {meOn && me.card && <WebcamMeCard card={me.card} face={meFace} variant="camera" />}
          {count > 0 && <div className="camw-count" aria-live="assertive">{count}</div>}
          {flash && <div className="camw-flash" aria-hidden="true" />}
        </div>
        {answer && !diag && <p className="camw-answer" role="status">{answer}</p>}
        <div className="camw-ask">
          <input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Pergunta (opcional): que planta é essa?" aria-label="Pergunta sobre a foto" />
          <button type="button" onClick={() => ask()} disabled={asking || Boolean(error)}>{asking ? "OLHANDO…" : "🔍 O QUE É ISSO?"}</button>
        </div>
        <div className="camw-actions">
          <button type="button" onClick={() => setFacing((f) => (f === "user" ? "environment" : "user"))} disabled={Boolean(error) && facing === "environment"}>↺ TROCAR</button>
          <button type="button" className="camw-shot" onClick={takePhoto} disabled={Boolean(error)} aria-label="Tirar foto">📸 FOTO</button>
          <button type="button" onClick={() => setCount(3)} disabled={Boolean(error) || count > 0}>⏱ 3 s</button>
          <button type="button" className={meOff ? "" : "is-on"} aria-pressed={!meOff} onClick={() => setMeOff((v) => { saveMeOff(!v); return !v; })}
            title={meOff ? "Mostrar suas informações quando a câmera reconhecer você" : "Não mostrar suas informações na câmera"}>
            👤 {meOff ? "CARTÃO DESLIGADO" : "SEU CARTÃO"}
          </button>
          <button type="button" onClick={() => galleryRef.current?.click()} title="Escolher uma foto já salva">🖼 GALERIA</button>
          <input ref={galleryRef} type="file" accept="image/*" hidden onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (!file) return;
            window.dispatchEvent(new CustomEvent("jarvis-photo-file", { detail: file }));
            onClose(); // a foto abre na janela FOTO ENVIADA
          }} />
        </div>
        <p className="camw-note">"O que é isso?" manda só aquela foto à IA, e ela não é guardada.</p>
      </div>
      {diag && <Diagnosis diag={diag} onClose={() => setDiag(null)} />}
    </div>,
    document.body,
  );
}

const CONF_LABEL = { alta: "Confiança alta", media: "Confiança média", baixa: "Confiança baixa" };

// V6.9: janela de diagnóstico do item analisado (a foto fica só na tela; fecha e some)
export function Diagnosis({ diag, onClose }) {
  return (
    <section className="camw-diag" role="dialog" aria-label={`Diagnóstico: ${diag.item}`}>
      <header className="camw-diag-head">
        <img src={diag.photo} alt="" />
        <div>
          <small>{diag.categoria || "ITEM"} · <span className={`camw-conf is-${diag.confianca}`}>{CONF_LABEL[diag.confianca] || ""}</span></small>
          <h3>{diag.item}</h3>
        </div>
        <button type="button" className="camw-x" onClick={onClose} aria-label="Fechar o diagnóstico">✕</button>
      </header>
      {diag.resumo && <p className="camw-diag-sum">{diag.resumo}</p>}
      {diag.detalhes?.length > 0 && (
        <dl className="camw-diag-grid">
          {diag.detalhes.map((d) => (
            <div key={d.rotulo}><dt>{d.rotulo}</dt><dd>{d.valor}</dd></div>
          ))}
        </dl>
      )}
      {diag.alertas?.length > 0 && (
        <div className="camw-diag-list is-alert"><b>⚠ ATENÇÃO</b><ul>{diag.alertas.map((a) => <li key={a}>{a}</li>)}</ul></div>
      )}
      {diag.dicas?.length > 0 && (
        <div className="camw-diag-list"><b>💡 DICAS</b><ul>{diag.dicas.map((a) => <li key={a}>{a}</li>)}</ul></div>
      )}
      <p className="camw-note">Análise feita por IA a partir de uma foto: confira antes de decidir algo importante.</p>
    </section>
  );
}
