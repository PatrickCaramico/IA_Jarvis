import { useEffect, useRef, useState } from "react";
import { autoCloseIn } from "../utils/briefingClose.js";
import { textoDaPausa } from "../utils/briefingEstado.js";
import "../telao.css";

const ICONES = ["▦", "☁", "◔", "◉"];

const VOO_MS = 1300; // tl-voa em telao.css: o último cartão sai aos 330 ms e voa 760

/** O voo dos cartões da central para a outra tela: quatro no briefing, um na novidade importante. Pousou, sai da página. */
export function Voo({ lado, n = ICONES.length }) {
  const [voando, setVoando] = useState(true);
  useEffect(() => {
    const t = setTimeout(() => setVoando(false), VOO_MS);
    return () => clearTimeout(t);
  }, []);
  if (!voando) return null;
  return (
    <div className={`tl-voo is-${lado}`} aria-hidden="true">
      {ICONES.slice(-n).map((i, k) => <span key={i} style={{ "--i": k }}>{i}</span>)}
    </div>
  );
}

/** V9.6.8: o briefing está na segunda tela. A central fica livre: só o voo dos cartões (uma vez) e uma faixa para trazê-los de volta. */
export default function BriefingFora({ telao, briefing, jarvisState, onTrazer, onSkip, onContinuar, onEncerrar, onClose }) {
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
      {telao.na_tela && telao.animado && <Voo lado={telao.lado} />}
      <aside className="tl-faixa" role="status">
        <span>{briefing.pausado ? textoDaPausa(briefing.pausado) : telao.na_tela ? `Briefing na tela ${onde}` : "Cartões fechados"}</span>
        {briefing.pausado ? (
          <>
            <button type="button" className="bf-pill is-on" onClick={onContinuar}>Continuar</button>
            <button type="button" className="bf-pill" onClick={onEncerrar}>Encerrar</button>
          </>
        ) : briefing.phase === "running" && briefing.total > 1 && <button type="button" className="bf-pill" onClick={onSkip}>Próximo</button>}
        <button type="button" className="bf-pill" onClick={onTrazer}>{telao.na_tela ? "Trazer para cá" : "Ver aqui"}</button>
      </aside>
    </>
  );
}
