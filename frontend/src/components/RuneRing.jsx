// V9.6.2: selo de runas em volta do reator no tema Doomsday (Modo Fã). Desenho próprio, em SVG, a partir de modelos
// comuns de "círculo mágico" de HUD: anéis concêntricos, um anel de runas (alfabeto rúnico antigo, de domínio
// público) girando devagar, um anel tracejado no sentido contrário e um selo de dois quadrados que se desenha ao
// aparecer. Só transform/opacity nas animações (o desenho inicial é uma vez só) e nada clicável (pointer-events: none).
const RUNES = "ᚠᚢᚦᚨᚱᚲᚷᚹᚺᚾᛁᛃᛇᛈᛉᛊᛏᛒᛖᛗᛚᛜᛞᛟ";

// Duas voltas do alfabeto, separadas por pontos; textLength estica para fechar o anel inteiro (2·π·91 ≈ 572)
const RING_TEXT = `${RUNES.split("").join(" · ")} · ${RUNES.split("").join(" · ")} ·`;
const RING_LEN = 568;

export default function RuneRing({ active = true }) {
  if (!active) return null;
  return (
    <svg className="fa-runes" viewBox="0 0 200 200" aria-hidden="true" focusable="false">
      <defs>
        <path id="fa-rune-path" d="M100,100 m-91,0 a91,91 0 1,1 182,0 a91,91 0 1,1 -182,0" />
      </defs>
      <circle className="fa-runes-edge" cx="100" cy="100" r="98" />
      <circle className="fa-runes-edge is-inner" cx="100" cy="100" r="85" />
      <g className="fa-runes-spin">
        <text className="fa-runes-text" textLength={RING_LEN} lengthAdjust="spacing">
          <textPath href="#fa-rune-path" startOffset="0">{RING_TEXT}</textPath>
        </text>
      </g>
      <g className="fa-runes-spin is-rev">
        <circle className="fa-runes-dash" cx="100" cy="100" r="80" pathLength="100" strokeDasharray="1 3.2" />
      </g>
      <g className="fa-runes-seal">
        <rect x="44" y="44" width="112" height="112" pathLength="100" />
        <rect x="44" y="44" width="112" height="112" pathLength="100" transform="rotate(45 100 100)" />
      </g>
      <g className="fa-runes-marks">
        {[0, 90, 180, 270].map((a) => (
          <path key={a} d="M100,3 l4,8 l-4,-2 l-4,2 z" transform={`rotate(${a} 100 100)`} />
        ))}
      </g>
    </svg>
  );
}
