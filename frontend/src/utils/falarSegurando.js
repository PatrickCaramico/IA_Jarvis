// V9.6.3 (mobile): segurar para falar. Segurou o botão, ele ouve; soltou, envia. Um toque rápido continua ligando e desligando
// como antes. Nada fica ouvindo sozinho: sem o dedo e sem o toque, o microfone do celular está fechado.
export const SEGUROU_MS = 400;

/** `aberto()` diz se o microfone está ouvindo ou abrindo agora; `alternar()` liga ou desliga. */
export function falarSegurando({ aberto, alternar, agora = Date.now }) {
  let desde = 0; // 0 = este toque não abriu o microfone
  const soltar = () => {
    const segurou = desde && agora() - desde >= SEGUROU_MS;
    desde = 0;
    // se ele já fechou sozinho (silêncio), soltar não pode abrir de novo
    if (segurou && aberto()) alternar();
  };
  return {
    onPointerDown: (e) => {
      if (e.button) return;
      e.currentTarget?.setPointerCapture?.(e.pointerId); // o dedo pode escorregar para fora do botão
      desde = aberto() ? 0 : agora();
      alternar();
    },
    onPointerUp: soltar,
    onPointerCancel: soltar,
    onClick: (e) => { if (e.detail === 0) alternar(); }, // teclado e leitor de tela; o toque já foi tratado acima
    onContextMenu: (e) => e.preventDefault(),
  };
}
