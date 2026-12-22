// V9.6.3: aba 🧩 CÉREBRO da Central de Agentes (segundo cérebro). Funções puras, testadas em
// tests/brainPanel963.test.js; o componente é components/BrainPanel.jsx e os dados vêm de /api/notas.

export const NO_SUBJECT = "Sem assunto";

/** Notas do assunto escolhido (null = todas; "" = sem assunto). */
export function bySubject(notes, subject) {
  return subject === null ? notes || [] : (notes || []).filter((n) => (n.assunto || "") === subject);
}

export function countText(n) {
  return n === 1 ? "1 nota" : `${n} notas`;
}

/** Por que duas notas estão ligadas. */
export function linkReason(rel) {
  if (rel.manual) return "ligada pelo senhor";
  return rel.comum?.length ? `em comum: ${rel.comum.join(", ")}` : "";
}

/** Notas que ainda dá para ligar a esta (fora ela mesma e as já ligadas à mão). */
export function linkable(notes, note) {
  const linked = new Set(note.ligadas || []);
  return (notes || []).filter((n) => n.id !== note.id && !linked.has(n.id));
}
