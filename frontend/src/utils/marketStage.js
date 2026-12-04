// V9.6.2: "palco do mercado" (skill panorama_mercado). O backend manda eventos "market_stage":
//   start {id, mode, title, has_intro, items, column, series} → abre o palco (no painel "Panorama")
//   step  {id, index}  → logo ANTES de falar o item (index -1 = a abertura "Panorama do mercado")
//   end   {id}         → a narração acabou (ou foi cortada): o palco some e fica só o orbe
// Tudo aqui é puro (sem React) para o teste de sincronia: o item da esquerda, o destaque da coluna da direita e
// o gráfico atrás do orbe saem de um único índice, então trocam sempre juntos.

export const AUTO_DWELL_MS = 5500; // modo "auto" (a IA é quem fala): tempo de cada item na tela
export const CLOSE_MS = 650; // duração do sumiço do palco

/** Novo estado do palco a partir de um evento do socket ("market_stage" ou "state"). */
export function reduceMarket(state, msg) {
  if (!msg) return state;
  if (msg.type === "state") {
    if (!state) return state;
    // no modo "auto" a fala é da IA: quando ela termina (volta a "em espera"), o palco fecha
    if (msg.state === "speaking") return state.heard ? state : { ...state, heard: true };
    if (msg.state === "idle" && state.mode === "auto" && state.heard && state.phase === "live") {
      return { ...state, phase: "closing" };
    }
    return state;
  }
  if (msg.type !== "market_stage") return state;
  if (msg.phase === "start") {
    const all = Array.isArray(msg.items) ? msg.items.filter(Boolean) : [];
    const items = all.filter((it) => it.ok !== false); // item sem dado é só falado ("não consegui..."), não vai para a tela
    if (!items.length) return null;
    return {
      id: msg.id || "",
      spokenKeys: all.map((it) => (it.ok === false ? null : it.key)),
      mode: msg.mode === "auto" ? "auto" : "narrate",
      title: msg.title || "Panorama",
      items,
      column: Array.isArray(msg.column) ? msg.column : [],
      series: Array.isArray(msg.series) ? msg.series : [],
      // com abertura, começa no painel "Panorama"; sem ela, já no primeiro item
      index: msg.has_intro ? -1 : 0,
      phase: "live",
      heard: false,
      startedAt: Date.now(),
    };
  }
  if (!state || (msg.id && state.id && msg.id !== state.id)) return state; // evento de um palco antigo
  if (msg.phase === "step") {
    const idx = Number(msg.index);
    if (!Number.isFinite(idx)) return state;
    if (idx < 0) return { ...state, index: -1 };
    // o índice é o da fala; itens sem dado não vêm para a tela: a esquerda fica no último item com dado
    const key = state.spokenKeys[idx];
    const at = key == null ? -1 : state.items.findIndex((it) => it.key === key);
    return at < 0 ? state : { ...state, index: at };
  }
  if (msg.phase === "end") return state.phase === "live" ? { ...state, phase: "closing" } : state;
  if (msg.phase === "clear") return null;
  return state;
}

/** No modo "auto", o item da vez pelo tempo de fala. */
export function autoIndex(elapsedMs, count, dwellMs = AUTO_DWELL_MS) {
  if (!count) return -1;
  return Math.min(count - 1, Math.max(0, Math.floor(Math.max(0, elapsedMs) / dwellMs)));
}

/** O que a tela mostra agora: item da esquerda, chaves acesas na coluna e a série do gráfico. */
export function stageView(state, now = Date.now()) {
  if (!state) return null;
  let index = state.index;
  if (state.mode === "auto" && state.heard) index = autoIndex(now - state.startedAt, state.items.length);
  const item = index >= 0 ? state.items[index] || null : null;
  const keys = new Set(item ? (item.keys && item.keys.length ? item.keys : [item.key]) : []);
  const series = item && Array.isArray(item.series) && item.series.length > 1 ? item.series : state.series;
  return {
    index,
    intro: index < 0,
    item,
    keys,
    series: Array.isArray(series) ? series : [],
    column: state.column,
    title: state.title,
    count: state.items.length,
    closing: state.phase === "closing",
  };
}

/** Linha do gráfico (SVG "points") numa caixa w×h, com folga em cima e embaixo. */
export function chartPoints(series, w = 600, h = 260, pad = 18) {
  const values = (series || []).filter((v) => typeof v === "number" && Number.isFinite(v));
  if (values.length < 2) return "";
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const step = w / (values.length - 1);
  return values
    .map((v, i) => `${(i * step).toFixed(1)},${(pad + (1 - (v - min) / span) * (h - pad * 2)).toFixed(1)}`)
    .join(" ");
}

/** "up" | "down" | "flat", para a cor da variação. */
export function trend(pct) {
  if (typeof pct !== "number" || Math.abs(pct) < 0.005) return "flat";
  return pct > 0 ? "up" : "down";
}
