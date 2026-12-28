import { useEffect, useRef } from "react";
import { autoCloseIn } from "../utils/briefingClose.js";
import "../telao.css";

const ICONES = ["▦", "☁", "◔", "◉"];

/** V9.6.8: o briefing está na segunda tela. A central fica livre: só o voo dos cartões (uma vez) e uma faixa para trazê-los de volta. */
export default function BriefingFora({ telao, briefing, jarvisState, onTrazer, onSkip, onClose }) {
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  // os cartões foram fechados lá: a faixa some junto com o briefing, no mesmo prazo da fileira
  const closeIn = autoCloseIn({ phase: briefing.phase, jarvisState, holding: false });
  useEffect(() => {
    if (closeIn == null) return undefined;
    const t = setTimeout(() => closeRef.current?.(), closeIn);
    return () => clearTimeout(t);
  }, [closeIn]);
  const onde = telao.lado === "esquerda" ? "da esquerda" : "da direita";
  return (
    <>
      {telao.na_tela && telao.animado && (
        <div className={`tl-voo is-${telao.lado}`} aria-hidden="true">
          {ICONES.map((i, n) => <span key={i} style={{ "--i": n }}>{i}</span>)}
        </div>
      )}
      <aside className="tl-faixa" role="status">
        <span>{telao.na_tela ? `Briefing na tela ${onde}` : "Cartões fechados"}</span>
        {briefing.phase === "running" && <button type="button" className="bf-pill" onClick={onSkip}>Próximo</button>}
        <button type="button" className="bf-pill" onClick={onTrazer}>{telao.na_tela ? "Trazer para cá" : "Ver aqui"}</button>
      </aside>
    </>
  );
}
