import { useEffect, useRef, useState } from "react";
import useNow from "../hooks/useNow.js";

// Teclado numérico do PIN (seção 17.1). Aceita também o teclado físico.
// V9.6.3: só aparecem as bolinhas do que já foi digitado (antes, quatro vazias esperando diziam quantos números faltavam).
export default function PinPad({ onSubmit, onCancel, busy = false, message = "", erro = "", lockedUntil = null, onUnlock = null, onIdle = null, onForgot = null, title = "",
  initial = "", cancelLabel = "Voltar" }) {
  const [pin, setPin] = useState(initial);
  const [curto, setCurto] = useState(false);
  const now = useNow(Boolean(lockedUntil)).getTime();
  const locked = Boolean(lockedUntil && lockedUntil * 1000 > now);
  useEffect(() => { if (lockedUntil && !locked) onUnlock?.(); }, [lockedUntil, locked, onUnlock]);

  // V9.6.3: um minuto sem digitar, o teclado fecha e o pedido por voz volta a valer (o PIN também abre sozinho)
  const idleRef = useRef(onIdle);
  idleRef.current = onIdle;
  useEffect(() => {
    if (busy || locked) return undefined;
    const t = setTimeout(() => idleRef.current?.(), 60_000);
    return () => clearTimeout(t);
  }, [pin, message, busy, locked]);

  const digitar = (d) => {
    if (busy || locked) return;
    setCurto(false);
    setPin((p) => (p.length < 8 ? p + d : p));
  };
  const apagar = () => { setCurto(false); setPin((p) => p.slice(0, -1)); };
  const submit = () => {
    if (busy || locked) return;
    if (pin.length < 4) { setCurto(true); return; } // a regra geral, igual para todo PIN; não gasta tentativa
    setPin("");
    onSubmit(pin);
  };

  useEffect(() => {
    const onKey = (e) => {
      const noBotao = e.target?.tagName === "BUTTON"; // chegou nele com o Tab: Enter e espaço são do botão
      if (/^\d$/.test(e.key)) { if (!e.repeat) digitar(e.key); }
      else if (e.key === "Backspace") apagar();
      else if (e.key === "Escape") onCancel();
      else if (e.key === "Enter") { if (noBotao) { e.stopPropagation(); return; } if (!e.repeat) submit(); }
      else if (e.code === "Space") { if (noBotao) { e.stopPropagation(); return; } } // não começa o rosto enquanto digita
      else return;
      e.preventDefault();
      e.stopPropagation();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  });

  const falta = locked ? Math.max(0, Math.ceil(lockedUntil - now / 1000)) : 0;
  const texto = locked ? `Muitas tentativas. Tente em ${Math.floor(falta / 60)}:${String(falta % 60).padStart(2, "0")}.`
    : curto ? "O PIN tem de 4 a 8 números." : busy ? "Conferindo…" : message;
  // clicou com o mouse: solta o foco, para o Enter seguinte confirmar em vez de repetir o número
  const tocar = (fn) => (e) => { if (e.detail > 0) e.currentTarget.blur(); fn(); };

  return (
    <div className="pp-root" role="group" aria-label={title || "Digite o PIN"}>
      {title && <div className="pp-title">{title}</div>}
      <div className="pp-dots" role="img" aria-label={pin.length ? `${pin.length} ${pin.length === 1 ? "número digitado" : "números digitados"}` : "Nada digitado"}>
        {Array.from(pin, (_, i) => <span key={i} />)}
      </div>
      <p className={`pp-msg${(erro || locked || curto) && !busy ? " is-error" : ""}`} role={erro || locked || curto ? "alert" : "status"}>{texto}</p>
      <div className="pp-grid">
        {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((k) => (
          <button key={k} type="button" disabled={busy || locked} onClick={tocar(() => digitar(k))}>{k}</button>
        ))}
        <button type="button" className="pp-apagar" disabled={busy || locked} onClick={tocar(apagar)}>Apagar</button>
        <button type="button" disabled={busy || locked} onClick={tocar(() => digitar("0"))}>0</button>
        <button type="button" className="pp-ok" disabled={busy || locked} onClick={tocar(submit)}>Entrar</button>
      </div>
      <div className="pp-pe">
        {cancelLabel && <button type="button" onClick={onCancel}>{cancelLabel}</button>}
        {onForgot && <button type="button" onClick={onForgot}>Esqueci o PIN</button>}
      </div>
    </div>
  );
}
