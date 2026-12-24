import { areas, corDoNivel, nomes, tocar } from "../utils/diarioSaude.js";

// V9.6.3 (Atualização Baymax): o corpo em holograma, de frente e de costas. Desenho próprio, em SVG: leve, e cada região é um
// botão de verdade (toque, mouse ou teclado). A animação é só opacidade e some com "menos movimento".
function Vista({ vista, titulo, marcadas, regioes, cor, onTocar }) {
  return (
    <figure className="ch-vista">
      <svg viewBox="28 0 144 384" role="group" aria-label={`Corpo de ${vista}`}>
        <defs>
          <linearGradient id={`ch-luz-${vista}`} gradientUnits="userSpaceOnUse" x1="100" y1="0" x2="100" y2="376">
            <stop offset="0" stopColor="#4fdcff" stopOpacity="0.3" /><stop offset="1" stopColor="#7c4dff" stopOpacity="0.34" />
          </linearGradient>
        </defs>
        <ellipse className="ch-base" cx="100" cy="377" rx="46" ry="5" />
        {areas(vista).map((a) => {
          const on = marcadas.includes(a.id) || marcadas.includes("corpo");
          const mexer = () => onTocar?.(a.id);
          return (
            <path key={a.id} d={a.d} transform={a.espelho ? "matrix(-1 0 0 1 200 0)" : undefined} className={`ch-area${on ? " is-on" : ""}`}
              style={on ? { fill: cor, stroke: cor } : { fill: `url(#ch-luz-${vista})` }} role={onTocar ? "button" : undefined} tabIndex={onTocar ? 0 : undefined}
              aria-pressed={onTocar ? on : undefined} aria-label={nomes([a.id], regioes)} onClick={mexer}
              onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); mexer(); } }}>
              <title>{nomes([a.id], regioes)}</title>
            </path>
          );
        })}
      </svg>
      <figcaption><span>{vista === "frente" ? "D" : "E"}</span>{titulo}<span>{vista === "frente" ? "E" : "D"}</span></figcaption>
    </figure>
  );
}

export default function CorpoHolo({ marcadas = [], nivel = null, regioes = [], varios = false, onMudar }) {
  const comum = { marcadas, regioes, cor: corDoNivel(nivel), onTocar: onMudar ? (id) => onMudar(tocar(marcadas.filter((r) => r !== "corpo"), id, varios)) : undefined };
  return (
    <div className="ch-corpo">
      <Vista vista="frente" titulo="FRENTE" {...comum} />
      <Vista vista="costas" titulo="COSTAS" {...comum} />
    </div>
  );
}

export function EscalaDor({ valor, onEscolher }) {
  return (
    <div className="ds-escala" role="group" aria-label="Nível da dor, de 0 a 10">
      {Array.from({ length: 11 }, (_, n) => (
        <button key={n} type="button" aria-pressed={valor === n} style={{ "--nivel": corDoNivel(n) }} onClick={() => onEscolher(n)}>{n}</button>
      ))}
      <small>0 sem dor</small><small>10 a pior</small>
    </div>
  );
}
