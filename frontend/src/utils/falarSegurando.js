// V9.6.3 (mobile): segurar para falar. Segurou o botão, ele ouve; soltou, envia. Um toque rápido continua ligando e desligando
// como antes. Nada fica ouvindo sozinho: sem o dedo e sem o toque, o microfone do celular está fechado.
export const SEGUROU_MS = 400;

/** A vibração do toque rápido só vem quando o microfone abriu de fato: com a permissão ainda na tela, o celular vibrava como se
 *  já estivesse ouvindo. `aberto`: ele ainda está abrindo? Se o erro chegou antes de o dedo soltar, não há o que esperar (antes a
 *  espera ficava armada, e a próxima fala, segurando, vibrava por aquele toque que não deu certo). */
export function vibrarAoAbrir(vibrar) {
  let espera = false;
  return {
    ficou(ouvindo, aberto = true) { if (ouvindo) vibrar(); else espera = aberto; },
    mudou({ ouvindo, abrindo }) {
      if (espera && ouvindo) vibrar();
      if (ouvindo || !abrindo) espera = false;
    },
  };
}

/** `aberto()` diz se o microfone está ouvindo ou abrindo agora; `alternar()` liga ou desliga; `cancelar()` fecha e joga fora o que
 *  ouviu, também se ele ainda não acabou de abrir; `ficouAberto()` avisa que o toque rápido deixou o microfone ligado. */
export function falarSegurando({ aberto, alternar, cancelar, ficouAberto, agora = Date.now }) {
  let dedo = null; // o segundo dedo na tela não solta nem cancela a fala do primeiro
  let desde = 0; // 0 = este toque não abriu o microfone
  const meu = (e) => dedo !== null && e.pointerId === dedo;
  return {
    onPointerDown: (e) => {
      if (e.button || dedo !== null) return;
      dedo = e.pointerId;
      e.currentTarget?.setPointerCapture?.(e.pointerId); // o dedo pode escorregar para fora do botão
      desde = aberto() ? 0 : agora();
      alternar();
    },
    onPointerUp: (e) => {
      if (!meu(e)) return;
      const abriu = desde;
      dedo = null;
      desde = 0;
      if (!abriu) return;
      if (agora() - abriu < SEGUROU_MS) { ficouAberto?.(); return; }
      // já fechou sozinho (silêncio): cancelar não faz nada. Ainda pedindo a permissão: sem isto ele abria depois de o dedo sair
      if (aberto()) alternar(); else cancelar();
    },
    // o sistema tomou o toque (ligação, gesto de voltar, outra janela): ninguém soltou para enviar, então nada é enviado
    onPointerCancel: (e) => {
      if (!meu(e)) return;
      const abriu = desde;
      dedo = null;
      desde = 0;
      if (abriu) cancelar();
    },
    onClick: (e) => { if (e.detail === 0) alternar(); }, // teclado e leitor de tela; o toque já foi tratado acima
    onContextMenu: (e) => e.preventDefault(),
  };
}
