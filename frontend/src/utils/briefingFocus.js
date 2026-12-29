// V9.6.2: briefing no modelo do vídeo de referência, em lógica pura (testada em tests/briefingFocus.test.js).
//
// Antes, durante o briefing, o cartão falado ficava no centro, os já falados eram só os 4 últimos (os outros
// sumiam) e a pauta em chips continuava embaixo, disputando espaço com eles. Agora:
// - o assunto falado é o cartão em FOCO, grande, no centro do orbe;
// - quando entra o próximo, o anterior encolhe e desce para a FILEIRA embaixo do foco; a fileira guarda todos os
//   assuntos já falados e desliza para o lado quando não cabe (o mais novo fica sempre à vista, à direita);
// - na abertura, antes do primeiro assunto, só uma frase com a ordem (V9.6.8);
// - no fim, a "Leitura JARVIS" (cartão "insight") fica sozinha com o orbe: a fileira some.

export const ROW_GAP = 10;

/**
 * Do estado do briefing (eventos briefing_start/step) para a tela:
 * { opening, focus, row: [{ card, key, fresh }], final }.
 * - focus: o cartão falado agora (null na abertura).
 * - row: os já falados, do mais antigo ao mais novo; fresh = o que acabou de descer do foco.
 * - final: o foco é a Leitura JARVIS (a fileira sai de cena e o orbe fica só com ela).
 */
export function focusModel(briefing) {
  const { plan = [], cards = [], index = -1, current = null } = briefing || {};
  const opening = !(index >= 0);
  const list = Array.isArray(plan) && plan.length ? plan : Array.isArray(cards) ? cards : [];
  // com o plano (pauta enviada no início), os já falados são os de antes do índice; sem plano, todos menos o atual
  const spoken = (list === plan ? list.slice(0, Math.max(0, index)) : list.slice(0, -1)).filter(Boolean);
  const focus = opening ? null : current || list[index] || null;
  return {
    opening,
    focus,
    row: spoken.map((card, i) => ({ card, key: `${i}-${card.kind || "x"}`, fresh: i === spoken.length - 1 })),
    final: focus?.kind === "insight",
  };
}

/** Largura de cada cartão da fileira: menor no celular (até 520 px de área), 200 px no PC. */
export function rowItemWidth(viewW) {
  const w = Number(viewW) || 0;
  if (w && w < 520) return Math.max(128, Math.min(160, Math.round(w * 0.42)));
  return 200;
}

/**
 * Deslocamento (translateX, px) da trilha da fileira. Cabe tudo: centralizada (positivo). Não cabe: encosta o
 * mais novo na borda direita (negativo), escondendo os mais antigos à esquerda. Sem medida ainda: 0.
 */
export function rowOffset({ count = 0, itemW = 200, gap = ROW_GAP, viewW = 0 } = {}) {
  const n = Math.max(0, Math.floor(Number(count) || 0));
  const view = Number(viewW) || 0;
  if (!n || view <= 0) return 0;
  const width = n * itemW + (n - 1) * gap;
  return Math.round(width <= view ? (view - width) / 2 : view - width);
}

/** Quantos cartões da fileira ficam à vista (os outros deslizaram para a esquerda). */
export function rowVisible({ count = 0, itemW = 200, gap = ROW_GAP, viewW = 0 } = {}) {
  const n = Math.max(0, Math.floor(Number(count) || 0));
  if (!n || !(viewW > 0)) return n;
  return Math.min(n, Math.max(1, Math.floor((viewW + gap) / (itemW + gap))));
}

/** Imagem da página da notícia (vinda do backend): só http(s); qualquer outra coisa vira "" (cartão de antes). */
export function newsImage(card) {
  const url = String(card?.image || "").trim();
  return /^https?:\/\/[^\s"'<>]+$/i.test(url) ? url : "";
}

/** Link da matéria: o endereço direto (quando o backend achou) ou o link do Google Notícias. */
export function newsLink(card) {
  const direct = String(card?.article_url || "").trim();
  if (/^https?:\/\//i.test(direct)) return direct;
  const link = String(card?.link || "").trim();
  return /^https?:\/\//i.test(link) ? link : "";
}
