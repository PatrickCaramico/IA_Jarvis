// V9.6.3: lista de compras agrupada por setor, na ordem de um mercado (a mesma de backend/modules/shopping.py).
export const SECTOR_ORDER = [
  "Hortifruti", "Padaria", "Frios e laticínios", "Carnes e ovos", "Mercearia",
  "Bebidas", "Congelados", "Limpeza", "Higiene", "Pet", "Outros",
];

export function groupBySector(items) {
  const map = new Map();
  for (const it of items || []) {
    const setor = it.setor || "Outros";
    if (!map.has(setor)) map.set(setor, []);
    map.get(setor).push(it);
  }
  const rank = (s) => {
    const i = SECTOR_ORDER.indexOf(s);
    return i === -1 ? SECTOR_ORDER.length - 1 : i;
  };
  return [...map.entries()]
    .sort((a, b) => rank(a[0]) - rank(b[0]))
    .map(([setor, list]) => ({ setor, items: list }));
}
