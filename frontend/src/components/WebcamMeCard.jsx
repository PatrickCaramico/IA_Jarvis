import { cardPlacement, visibleRows } from "../utils/webcamMe.js";
import "../webcam-me.css";

// V9.6.2: cartão holográfico "sobre você" ao lado do rosto, quando a câmera vê o DONO (o PC confere; veja
// backend/modules/webcam_pessoal.py). Nome, saudação pela hora e as linhas que o PC mandou (compromisso, tarefas,
// água, missões e XP, clima, jogo, Spotify). Fica preso à imagem da câmera: fechou a câmera, o cartão vai junto.
// Animação só com transform/opacity; a superfície usa o vidro --g-* (sem backdrop-filter: está sempre por cima
// de um vídeo que muda, e o filtro custaria caro a cada quadro).
export default function WebcamMeCard({ card, face = null, variant = "camera" }) {
  if (!card) return null;
  const rows = visibleRows(card);
  const place = variant === "camera" ? cardPlacement(face) : null;
  const style = place
    ? { top: `${place.top}%`, ...(place.side === "right" ? { left: `${place.edge}%` } : { right: `${100 - place.edge}%` }) }
    : undefined;
  return (
    <aside className={`wm-card wm-${variant}${place ? ` wm-side-${place.side}` : ""}`} style={style} aria-label="Suas informações">
      <span className="wm-link" aria-hidden="true" />
      <header className="wm-head">
        <span className="wm-tag">◉ IDENTIFICADO · DONO</span>
        <strong className="wm-name">{card.name || "Senhor"}</strong>
        <span className="wm-hello">{card.greeting}{card.time ? ` · ${card.time}` : ""}</span>
      </header>
      <ul className="wm-rows">
        {rows.map((r, i) => (
          <li key={r.id} className={`wm-row wm-row-${r.id}`} style={{ "--wm-i": i }}>
            <span className="wm-icon" aria-hidden="true">{r.icon || "•"}</span>
            <span className="wm-text">
              <small>{r.label}</small>
              <b title={r.value}>{r.value}</b>
              {r.sub ? <i title={r.sub}>{r.sub}</i> : null}
              {Number.isFinite(r.pct) ? <span className="wm-bar"><span style={{ transform: `scaleX(${Math.max(0, Math.min(100, r.pct)) / 100})` }} /></span> : null}
            </span>
          </li>
        ))}
      </ul>
      <footer className="wm-foot">SÓ PARA VOCÊ · NADA É GRAVADO</footer>
    </aside>
  );
}
