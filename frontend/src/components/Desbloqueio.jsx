import { useEffect, useMemo, useState } from "react";
import { DURA_MS, EVENTO, GRUPOS, QUANTOS, VEM_NO_MAXIMO_MS, bytes } from "../utils/desbloqueio.js";
import { useLeve } from "../utils/lite.js";
import "../desbloqueio.css";

// V9.6.8: os bytes do desbloqueio. Fica fora do App (main.jsx) porque atravessa a troca de tela: começa no bloqueio e termina já
// com a central aberta e recebendo cliques. Só transform e opacity: montar a tela Hoje trava a página por alguns décimos, e um
// canvas congelaria bem ali. Parada, não existe nada na página.

function lugar() {
  const r = document.querySelector(".bl-nucleo")?.getBoundingClientRect();
  const largura = window.innerWidth;
  const altura = window.innerHeight;
  // com o PIN em janela baixa o núcleo fica escondido (sem tamanho): vale o meio da tela
  return r?.width ? { largura, altura, x: r.x + r.width / 2, y: r.y + r.height / 2, raio: r.width / 2 } : { largura, altura, x: largura / 2, y: altura / 2, raio: 60 };
}

/** Quanto falta do núcleo do bloqueio até o reator da central que acabou de aparecer. Sem reator (Modo Desk), fica onde está. */
function ateOReator(l) {
  const r = document.querySelector(".hl-orb .wo")?.getBoundingClientRect();
  return r?.width ? `translate(${Math.round(r.x + r.width / 2 - l.x)}px, ${Math.round(r.y + r.height / 2 - l.y)}px)` : undefined;
}

export default function Desbloqueio() {
  const [cena, setCena] = useState(null); // { vez, fase, intensidade, lugar, aberto }
  const leve = useLeve();
  useEffect(() => {
    let t = null;
    const mudou = ({ detail: { fase, intensidade } }) => {
      if (fase === "aberto") { setCena((c) => (c?.fase === "entra" ? { ...c, aberto: true, ate: ateOReator(c.lugar) } : c)); return; }
      clearTimeout(t);
      if (fase === "fim" || !QUANTOS[intensidade]) { setCena(null); return; }
      setCena((c) => ({ vez: (c?.vez || 0) + 1, fase, intensidade, lugar: lugar(), aberto: false }));
      t = setTimeout(() => setCena(null), DURA_MS[intensidade][fase] || VEM_NO_MAXIMO_MS);
    };
    window.addEventListener(EVENTO, mudou);
    return () => { clearTimeout(t); window.removeEventListener(EVENTO, mudou); };
  }, []);
  const pontos = useMemo(() => (cena ? bytes(QUANTOS[cena.intensidade], cena.lugar) : []), [cena?.vez]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!cena || leve) return null; // o modo leve ligou no meio, ou a janela sumiu
  const { fase, intensidade, lugar: l } = cena;
  return (
    <div key={cena.vez} className={`db-root is-${fase} is-${intensidade}`} aria-hidden="true" style={{ "--dura": `${DURA_MS[intensidade][fase] || 1700}ms` }}>
      {cena.aberto && <i className="db-veu" />}
      <div className="db-centro" style={{ left: l.x, top: l.y, transform: cena.ate, "--r": `${l.raio}px` }}>
        {/* andam em grupos: um movimento por byte custava mais de um núcleo inteiro do processador enquanto reconhecia */}
        {Array.from({ length: GRUPOS }, (_, g) => (
          <div key={g} className="db-grupo" style={{ "--a": g / GRUPOS, "--perto": l.raio / Math.min(l.x, l.y) }}>
            {pontos.filter((_b, i) => (i >> 1) % GRUPOS === g).map((b, i) => (
              <b key={i} style={fase === "volta" ? { left: b.fx * 3.4, top: b.fy * 3.4 } : { left: b.x, top: b.y }}>{b.v}</b>
            ))}
          </div>
        ))}
        {fase === "entra" && <><i className="db-luz" /><i className="db-anel" /><i className="db-anel is-dois" /><i className="db-onda" /></>}
      </div>
    </div>
  );
}
