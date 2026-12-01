// V9.6.0: ARRASTAR SÓ COM O MOUSE. No PC, os painéis da central, os cartões (clima, timer) e as janelas flutuantes
// soltam e andam pela tela quando arrastados pelo cabeçalho. No celular isso era um problema: o dedo que só queria
// rolar a página pegava o cabeçalho, o painel se desprendia, virava janela fixa por cima de tudo e "dava pra
// arrastar tudo". Agora arrastar/redimensionar só vale com mouse e em tela larga; no toque (e na tela estreita)
// o gesto fica para a rolagem.

export const NARROW_QUERY = "(max-width: 760px)"; // o mesmo corte do mobile.css

/** Tela estreita (celular)? */
export function isNarrow(win = typeof window !== "undefined" ? window : null) {
  try {
    return Boolean(win?.matchMedia?.(NARROW_QUERY).matches);
  } catch {
    return false;
  }
}

/** Este toque/clique pode começar a arrastar (ou redimensionar) um painel? */
export function canDrag(event, win = typeof window !== "undefined" ? window : null) {
  if (!event) return false;
  if (event.pointerType && event.pointerType !== "mouse") return false; // dedo ou caneta: é rolagem
  if (event.button != null && event.button !== 0) return false;
  return !isNarrow(win);
}
