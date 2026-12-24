import { useEffect, useRef, useState } from "react";
import useNow from "../hooks/useNow.js";
import { PIN_AVISO_MS, PIN_FECHA_MS, teclaDoPin } from "../utils/bloqueio.js";

// Teclado numérico do PIN (seção 17.1). Aceita também o teclado físico.
// V9.6.3: só aparecem as bolinhas do que já foi digitado (antes, quatro vazias esperando diziam quantos números faltavam).
export default function PinPad({ onSubmit, onCancel, busy = false, message = "", erro = "", lockedUntil = null, onUnlock = null, onIdle = null, onForgot = null, title = "",
  initial = "", cancelLabel = "Voltar" }) {
  const [pin, setPin] = useState(initial);
  const [curto, setCurto] = useState(false);
  const [avisa, setAvisa] = useState(false); // vai fechar por falta de uso
  const ref = useRef(null);
  useEffect(() => { ref.current?.focus({ preventScroll: true }); }, []); // o leitor de tela diz "Digite o PIN" e as teclas já valem
  const now = useNow(Boolean(lockedUntil)).getTime();
  const locked = Boolean(lockedUntil && lockedUntil * 1000 > now);
  useEffect(() => { if (lockedUntil && !locked) onUnlock?.(); }, [lockedUntil, locked, onUnlock]);

  // V9.6.3: um minuto sem digitar, o teclado fecha e o pedido por voz volta a valer (o PIN também abre sozinho)
  const idleRef = useRef(onIdle);
  idleRef.current = onIdle;
  useEffect(() => {
    if (busy || locked) return undefined;
    let t = null;
    const contar = () => {
      clearTimeout(t);
      setAvisa(false);
      t = setTimeout(() => {
        setAvisa(true);
        t = setTimeout(() => idleRef.current?.(), PIN_FECHA_MS - PIN_AVISO_MS);
      }, PIN_AVISO_MS);
    };
    contar();
    const eventos = ["pointermove", "pointerdown", "keydown"]; // mexeu no mouse ou no teclado: recomeça a conta
    eventos.forEach((ev) => window.addEventListener(ev, contar, { capture: true, passive: true }));
    return () => {
      clearTimeout(t);
      eventos.forEach((ev) => window.removeEventListener(ev, contar, { capture: true }));
    };
  }, [message, busy, locked]);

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
      const acao = teclaDoPin(e, Boolean(document.querySelector('[aria-modal="true"]')));
      if (!acao) return;
      e.stopPropagation(); // o espaço não começa o rosto enquanto digita
      if (acao === "botao") return;
      e.preventDefault();
      if (acao === "digito") digitar(e.key);
      else if (acao === "apagar") apagar();
      else if (acao === "voltar") onCancel();
      else if (acao === "entrar") submit();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  });

  const falta = locked ? Math.max(0, Math.ceil(lockedUntil - now / 1000)) : 0;
  const texto = locked ? `Muitas tentativas. Tente em ${Math.floor(falta / 60)}:${String(falta % 60).padStart(2, "0")}.`
    : curto ? "O PIN tem de 4 a 8 números." : busy ? "Conferindo…"
      : avisa ? `Ainda está aí? ${pin ? "Os números somem" : "O teclado fecha"} em ${(PIN_FECHA_MS - PIN_AVISO_MS) / 1000} segundos.` : message;
  const errado = (erro || locked || curto) && !busy && !avisa;
  // clicou com o mouse: o foco volta ao grupo, para o Enter seguinte confirmar em vez de repetir o número
  const tocar = (fn) => (e) => { if (e.detail > 0) ref.current?.focus({ preventScroll: true }); fn(); };

  return (
    <div className="pp-root" role="group" ref={ref} tabIndex={-1} aria-label={title || "Digite o PIN"}>
      {title && <div className="pp-title">{title}</div>}
      <div className="pp-dots" aria-hidden="true">{Array.from(pin, (_, i) => <span key={i} />)}</div>
      <span className="pp-conta" aria-live="polite">{pin.length ? `${pin.length} ${pin.length === 1 ? "número digitado" : "números digitados"}` : "Nada digitado"}</span>
      <p key={errado ? "erro" : "aviso"} className={`pp-msg${errado ? " is-error" : ""}`} role={errado ? "alert" : "status"}>{texto}</p>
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
