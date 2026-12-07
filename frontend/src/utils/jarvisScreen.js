// V9.6.2: tela do JARVIS nas Configurações (qual monitor é dele). Partes puras, testadas (node --test frontend/tests).
// Os dados vêm da skill tela_jarvis (acao listar) pela rota genérica /api/skills/tela_jarvis/run.

/** Monitores -> retângulos do desenho (em %), na posição real de cada um, cabendo numa caixa. */
export function monitorBoxes(monitores) {
  const list = (monitores || []).filter((m) => Number(m?.largura) > 0 && Number(m?.altura) > 0);
  if (!list.length) return [];
  const left = Math.min(...list.map((m) => Number(m.esquerda) || 0));
  const top = Math.min(...list.map((m) => Number(m.topo) || 0));
  const right = Math.max(...list.map((m) => (Number(m.esquerda) || 0) + Number(m.largura)));
  const bottom = Math.max(...list.map((m) => (Number(m.topo) || 0) + Number(m.altura)));
  const w = right - left || 1;
  const h = bottom - top || 1;
  return list.map((m) => ({
    numero: m.numero,
    escolhido: Boolean(m.escolhido),
    principal: Boolean(m.principal),
    x: (((Number(m.esquerda) || 0) - left) / w) * 100,
    y: (((Number(m.topo) || 0) - top) / h) * 100,
    w: (Number(m.largura) / w) * 100,
    h: (Number(m.altura) / h) * 100,
  }));
}

/** Texto de cada monitor: "Monitor 2 · direita · 1920×1080". */
export function monitorLabel(m) {
  const parts = [`Monitor ${m.numero}`];
  if (m.principal) parts.push("principal");
  else if (m.lado === "direita" || m.lado === "esquerda") parts.push(m.lado);
  if (m.largura && m.altura) parts.push(`${m.largura}×${m.altura}`);
  return parts.join(" · ");
}

/** O que a tela do JARVIS vai usar, em uma frase para a nota. */
export function screenSummary(data) {
  const mons = data?.monitores || [];
  if (!mons.length) return "Não consegui ler os monitores deste computador.";
  if (mons.length === 1) return "Um monitor só: a tela do JARVIS abre numa janela à parte, na metade direita.";
  const chosen = mons.find((m) => m.escolhido);
  const auto = !data?.escolhido;
  return chosen ? `A tela do JARVIS é o monitor ${chosen.numero}${auto ? " (automático: o que não é o principal)" : ""}.` : "";
}
