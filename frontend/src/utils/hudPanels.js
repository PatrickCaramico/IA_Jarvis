// V9.6.2: blocos da coluna direita da central (clima, música, missões, conversa, compras) recolhíveis e
// reordenáveis. Antes a ordem era fixa e só dava para arrastar um bloco para fora (ele flutuava solto). Agora
// ▲ ▼ e "Recolher" no modo ORGANIZAR; a escolha fica salva neste aparelho. Puro, testado em tests/hudPanels.test.js.

export const KEY = "jarvis.hudPanels";
export const BLOCKS = [
  { id: "clima", label: "Clima", icon: "☁" },
  { id: "musica", label: "Música", icon: "♪" },
  { id: "missoes", label: "Missões", icon: "★" },
  { id: "conversa", label: "Conversa", icon: "✦" },
  { id: "compras", label: "Lista de compras", icon: "🛒" },
];
const IDS = BLOCKS.map((b) => b.id);

export function defaultLayout() {
  return { order: [...IDS], collapsed: [] };
}

/** Ordem salva, sem ids desconhecidos e com os blocos novos no fim (nada some numa atualização). */
export function normalize(raw) {
  const order = Array.isArray(raw?.order) ? raw.order.filter((id, i, a) => IDS.includes(id) && a.indexOf(id) === i) : [];
  for (const id of IDS) if (!order.includes(id)) order.push(id);
  const collapsed = Array.isArray(raw?.collapsed) ? raw.collapsed.filter((id, i, a) => IDS.includes(id) && a.indexOf(id) === i) : [];
  return { order, collapsed };
}

export function loadLayout(storage = globalThis.localStorage) {
  try {
    const raw = storage?.getItem(KEY);
    return normalize(raw ? JSON.parse(raw) : null);
  } catch {
    return defaultLayout();
  }
}

export function saveLayout(layout, storage = globalThis.localStorage) {
  const clean = normalize(layout);
  try {
    storage?.setItem(KEY, JSON.stringify(clean));
  } catch {
    /* aba anônima: vale só nesta sessão */
  }
  return clean;
}

/** Sobe (dir = -1) ou desce (dir = 1) um bloco uma posição. */
export function moveBlock(layout, id, dir) {
  const { order, collapsed } = normalize(layout);
  const i = order.indexOf(id);
  const j = i + (dir < 0 ? -1 : 1);
  if (i < 0 || j < 0 || j >= order.length) return { order, collapsed };
  [order[i], order[j]] = [order[j], order[i]];
  return { order, collapsed };
}

export function toggleBlock(layout, id) {
  const { order, collapsed } = normalize(layout);
  return { order, collapsed: collapsed.includes(id) ? collapsed.filter((x) => x !== id) : [...collapsed, id] };
}

/** Posição e estado de um bloco (para o CSS: --po = posição na coluna). */
export function blockState(layout, id) {
  const { order, collapsed } = normalize(layout);
  const pos = order.indexOf(id);
  return { pos, first: pos === 0, last: pos === order.length - 1, collapsed: collapsed.includes(id) };
}

export function isDefault(layout) {
  const { order, collapsed } = normalize(layout);
  return collapsed.length === 0 && order.every((id, i) => id === IDS[i]);
}
