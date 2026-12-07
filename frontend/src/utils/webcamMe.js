// V9.6.2: cartão holográfico "sobre você" ao lado do rosto quando a câmera vê o DONO. Parte pura (testada em
// frontend/tests/webcamMe.test.js): onde o cartão fica, quando aparece e some, e quais linhas mostrar.
//
// Privacidade: quem decide se é o dono é o PC (backend/modules/webcam_pessoal.py, comparação 1:1 com a foto do
// dono). Aqui só obedecemos: resposta "não é o dono" com rosto na imagem esconde o cartão NA HORA; sem rosto (a
// pessoa saiu do quadro por um instante) o cartão espera um pouco antes de sumir, para não piscar.

export const ME_POLL_MS = 3000; // um quadro a cada 3 s (o PC compara em ~0,1 s)
export const ME_FRAME_W = 480; // largura do quadro enviado (basta para achar o rosto)
export const ME_GRACE_MS = 6000; // sem rosto por até 6 s: o cartão continua
export const ME_STORAGE_KEY = "jarvis.webcamMe.v1";
export const ROW_LIMIT = 8;

/**
 * O vídeo da câmera da central usa object-fit: cover (corta as bordas quando a câmera é 16:9 e a moldura 4:3).
 * Converte a caixa do rosto (0-1 do quadro inteiro) para 0-1 da área visível. O quadro enviado já sai espelhado
 * (como a imagem na tela), então a caixa que volta já está do lado certo.
 */
export function coverBox(box, videoW, videoH, viewW, viewH) {
  if (!Array.isArray(box) || box.length !== 4) return null;
  const [x, y, w, h] = box.map((v) => Number(v) || 0);
  if (!(videoW > 0 && videoH > 0 && viewW > 0 && viewH > 0)) return { left: x, top: y, width: w, height: h };
  const scale = Math.max(viewW / videoW, viewH / videoH);
  const shownW = (viewW / scale) / videoW; // fração do quadro que aparece
  const shownH = (viewH / scale) / videoH;
  const offX = (1 - shownW) / 2;
  const offY = (1 - shownH) / 2;
  return { left: (x - offX) / shownW, top: (y - offY) / shownH, width: w / shownW, height: h / shownH };
}

/** Onde o cartão fica: do lado do rosto com mais espaço, no alto da imagem (em %). */
export function cardPlacement(face) {
  if (!face) return { side: "right", top: 6, edge: 54 };
  const center = face.left + face.width / 2;
  const side = center <= 0.5 ? "right" : "left";
  // perto do topo: com as 7 linhas o cartão ocupa quase toda a altura da imagem
  const top = Math.round(Math.min(10, Math.max(3, face.top * 100 - 4)));
  // o cartão ocupa até 44% da largura: a borda fica onde ele ainda cabe inteiro na imagem
  const edge = side === "right"
    ? Math.round(Math.min(54, Math.max(4, (face.left + face.width) * 100 + 3)))
    : Math.round(Math.max(46, Math.min(96, face.left * 100 - 3)));
  return { side, top, edge };
}

/** Linhas que valem mostrar (com valor), na ordem do PC, até o limite. */
export function visibleRows(card, limit = ROW_LIMIT) {
  const rows = Array.isArray(card?.rows) ? card.rows : [];
  return rows.filter((r) => r && r.id && String(r.value || "").trim()).slice(0, limit);
}

/**
 * Estado do cartão depois de uma resposta do PC.
 * state = { card, box, seenAt } ; response = { owner, face, card, box } ; devolve o novo state.
 */
export function nextMeState(state, response, now = Date.now()) {
  const cur = state || { card: null, box: null, seenAt: 0 };
  if (response?.owner && response.card) {
    return { card: response.card, box: response.box || cur.box, seenAt: now };
  }
  if (response?.owner) {
    return { ...cur, box: response.box || cur.box, seenAt: now };
  }
  // outra pessoa na frente da câmera: some já (nada do dono na tela para ela)
  if (response?.face) return { card: null, box: null, seenAt: 0 };
  // ninguém no quadro (ou o PC não respondeu): espera um pouco antes de sumir
  if (cur.card && now - cur.seenAt < ME_GRACE_MS) return cur;
  return { card: null, box: null, seenAt: 0 };
}

/** O cartão automático vale na câmera frontal e quando a pessoa não desligou (botão 👤 da câmera). */
export function meEnabled({ facing = "user", off = false } = {}) {
  return facing === "user" && !off;
}

export function loadMeOff(storage = globalThis.localStorage) {
  try {
    return storage?.getItem(ME_STORAGE_KEY) === "off";
  } catch {
    return false;
  }
}

export function saveMeOff(off, storage = globalThis.localStorage) {
  try {
    storage?.setItem(ME_STORAGE_KEY, off ? "off" : "on");
  } catch {
    /* navegador sem espaço: só não lembra */
  }
}

/** Reverificação: o painel fica mais tempo quando o cartão chegou (dá tempo de ler). */
export function recheckCloseMs(scan) {
  return scan?.me ? 9000 : 3000;
}
