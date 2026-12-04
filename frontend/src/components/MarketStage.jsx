import { useEffect, useRef, useState } from "react";
import { CLOSE_MS, AUTO_DWELL_MS, chartPoints, stageView, trend } from "../utils/marketStage.js";
import "../market-stage.css";

// V9.6.2: "palco do mercado" em volta do orbe (skill panorama_mercado). À esquerda o item que o JARVIS está
// falando; atrás do orbe o gráfico do dia em linha fina sobre a grade; à direita a coluna de cotações com o item
// falado aceso. Tudo sai de um índice só (utils/marketStage.js), então troca junto com a fala.
// Vidro sem backdrop-filter (o palco é passageiro, mas cobre a tela toda) e animações só com transform/opacity;
// no modo econômico / leve / movimento reduzido as transições somem (market-stage.css).

const W = 600;
const H = 260;

/** O gráfico vai DENTRO do .hl-orb (atrás do reator), para ficar centrado nele no PC e no celular. */
export function MarketChart({ stage }) {
  const v = stageView(stage);
  if (!v) return null;
  return (
    <div className={`mk-chart-wrap${v.closing ? " is-closing" : ""}`} aria-hidden="true">
      <Chart series={v.series} itemKey={v.item ? v.item.key : "intro"} />
    </div>
  );
}

function Chart({ series, itemKey }) {
  const points = chartPoints(series, W, H);
  return (
    <svg className="mk-chart" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
      <g className="mk-grid">
        {[1, 2, 3, 4, 5].map((i) => <line key={`h${i}`} x1="0" x2={W} y1={(H / 6) * i} y2={(H / 6) * i} />)}
        {[1, 2, 3, 4, 5, 6, 7, 8, 9].map((i) => <line key={`v${i}`} y1="0" y2={H} x1={(W / 10) * i} x2={(W / 10) * i} />)}
      </g>
      {points && (
        // a chave troca o desenho a cada item: entra da esquerda (scaleX) e com opacidade
        <g className="mk-line" key={itemKey}>
          <polyline points={`0,${H} ${points} ${W},${H}`} className="mk-area" />
          <polyline points={points} className="mk-stroke" vectorEffect="non-scaling-stroke" />
        </g>
      )}
    </svg>
  );
}

function Pct({ pct, text }) {
  if (!text) return null;
  return <span className={`mk-pct is-${trend(pct)}`}>{text}</span>;
}

export default function MarketStage({ stage, onClear }) {
  // modo "auto": re-renderiza no ritmo da troca de item (sem animação contínua)
  const [, setTick] = useState(0);
  useEffect(() => {
    if (!stage || stage.mode !== "auto" || stage.phase !== "live") return undefined;
    const t = setInterval(() => setTick((n) => n + 1), Math.min(1000, AUTO_DWELL_MS / 4));
    return () => clearInterval(t);
  }, [stage]);

  // fim da narração: some em CLOSE_MS e devolve a tela ao orbe sozinho
  useEffect(() => {
    if (!stage || stage.phase !== "closing") return undefined;
    const t = setTimeout(() => onClear?.(stage.id), CLOSE_MS);
    return () => clearTimeout(t);
  }, [stage, onClear]);

  // rede de segurança: um palco esquecido (o "fim" não chegou) some sozinho
  useEffect(() => {
    if (!stage) return undefined;
    const t = setTimeout(() => onClear?.(stage.id), 120_000);
    return () => clearTimeout(t);
  }, [stage?.id, onClear]); // eslint-disable-line react-hooks/exhaustive-deps

  const v = stageView(stage);
  // no celular a coluna vira uma fileira que rola para o lado: traz o item falado para o meio (só a fileira rola)
  const colRef = useRef(null);
  const onKey = v ? [...v.keys].join(",") : "";
  useEffect(() => {
    const ol = colRef.current;
    const li = ol?.querySelector("li.is-on");
    if (!ol || !li || ol.scrollWidth <= ol.clientWidth) return;
    const left = li.offsetLeft - (ol.clientWidth - li.offsetWidth) / 2;
    const calm = document.documentElement.classList.contains("is-eco") || document.documentElement.classList.contains("is-lite");
    ol.scrollTo({ left: Math.max(0, left), behavior: calm ? "auto" : "smooth" });
  }, [onKey]);
  if (!v) return null;
  const { item } = v;
  return (
    <div className={`mk-stage${v.closing ? " is-closing" : ""}`} data-intro={v.intro ? "1" : "0"} aria-live="polite">
      <section className="mk-left" key={item ? item.key : "intro"}>
        {v.intro || !item ? (
          <>
            <span className="mk-tag">MERCADO</span>
            <h2 className="mk-name">{v.title}</h2>
            <p className="mk-sub">{v.count} {v.count === 1 ? "item" : "itens"} · cotações de fontes públicas</p>
          </>
        ) : (
          <>
            <span className="mk-tag">{item.tag}</span>
            <h2 className="mk-name">{item.name}</h2>
            <p className="mk-sub">{item.sub}</p>
            <div className="mk-value">
              <strong>{item.value}</strong>
              {item.unit && <small>{item.unit}</small>}
            </div>
            <Pct pct={item.pct} text={item.pct_text} />
          </>
        )}
      </section>

      {v.column.length > 0 && (
        <ol className="mk-col" aria-label="Cotações" ref={colRef}>
          {v.column.map((row) => (
            <li key={row.key} className={v.keys.has(row.key) ? "is-on" : ""}>
              <span className="mk-col-label">{row.label}</span>
              <span className="mk-col-value">{row.value}</span>
              <Pct pct={row.pct} text={row.pct_text} />
            </li>
          ))}
        </ol>
      )}

      <p className="mk-foot">AwesomeAPI · Yahoo Finance · só informação, não é recomendação de investimento</p>
    </div>
  );
}
