// V9.6.2: a marca "janela escondida" (html.is-app-hidden) congela todas as animações da central no app do Windows.
// Quem põe e tira é o app (desktop/jarvis_desktop.py), mas ele só tirava quando a janela voltava pela ilha. Se ela
// voltava por outro caminho (o atalho aberto de novo, o "abrir ao entrar no Windows" com o app já aberto), a marca
// ficava e tudo continuava congelado: na tela de bloqueio, o rosto da verificação (que entra com uma animação que
// começa transparente) ficava invisível e o círculo vazio, como no print de 11/12 às 10:14. Agora a própria página
// tira a marca quando está visível de fato ou quando o senhor mexe nela.

export const HIDDEN_CLASS = "is-app-hidden";

// Pura (testável): a página está à vista e a marca diz o contrário?
export function staleHiddenMark({ hasMark, visibilityState, interacted = false } = {}) {
  if (!hasMark) return false;
  return interacted || visibilityState === "visible";
}

export function startAppHiddenGuard(win = typeof window !== "undefined" ? window : null) {
  if (!win?.document) return () => {};
  const doc = win.document;
  const root = doc.documentElement;
  const fix = (interacted) => {
    if (staleHiddenMark({ hasMark: root.classList.contains(HIDDEN_CLASS), visibilityState: doc.visibilityState, interacted })) {
      root.classList.remove(HIDDEN_CLASS);
    }
  };
  const onVisible = () => fix(false);
  const onUse = () => fix(true);
  // O app marca a janela escondida ANTES de escondê-la; o "visible" que chega depois de voltar é o sinal certo.
  doc.addEventListener("visibilitychange", onVisible);
  win.addEventListener("focus", onUse);
  const uses = ["pointerdown", "pointermove", "keydown", "touchstart"];
  uses.forEach((ev) => win.addEventListener(ev, onUse, { passive: true }));
  return () => {
    doc.removeEventListener("visibilitychange", onVisible);
    win.removeEventListener("focus", onUse);
    uses.forEach((ev) => win.removeEventListener(ev, onUse));
  };
}
