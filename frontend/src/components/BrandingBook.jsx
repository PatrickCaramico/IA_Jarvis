import { useState } from "react";
import { createPortal } from "react-dom";
import useEscape from "../hooks/useEscape.js";
import ScreenHead from "./ui/ScreenHead.jsx";

// V7.2: 📘 BRANDING BOOK dentro do JARVIS (botão na central, em CONTROLES e na tela de bloqueio).
// O livro ilustrado (docs/branding-book.html) vai junto com a central; sem ele, abre o do site.
const LOCAL = `${import.meta.env.BASE_URL || "/"}branding-book.html`;
const SITE = "https://projeto-jarvis-ia.netlify.app/branding";

export default function BrandingBook({ onClose }) {
  const [loaded, setLoaded] = useState(false);
  useEscape(onClose);

  return createPortal(
    <div className="bb-overlay" role="dialog" aria-modal="true" aria-label="Branding Book do JARVIS">
      <div className="bb">
        <ScreenHead icon="📘" title="Branding Book" sub="Identidade visual, cores, tipografia e componentes do J.A.R.V.I.S." onClose={onClose}>
          <a href={SITE} target="_blank" rel="noreferrer" className="bb-link">ABRIR NO SITE ↗</a>
        </ScreenHead>
        <div className="bb-frame">
          {!loaded && <div className="bb-loading" role="status">Carregando o Branding Book…</div>}
          <iframe src={LOCAL} title="Branding Book do JARVIS" onLoad={() => setLoaded(true)} />
        </div>
      </div>
    </div>,
    document.body,
  );
}
