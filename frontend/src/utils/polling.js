// Busca periódica que pausa com a aba oculta ou minimizada (otimização 4.2).
// - roda `fn` logo ao começar (immediate);
// - repete a cada `ms` enquanto a página está visível;
// - ao voltar para a aba, atualiza na hora se o último dado já passou do intervalo.
// - no modo leve do PC (html.is-leve) ou com a janela do app escondida ou minimizada (html.is-app-hidden), só uma de cada três consultas sai (V9.6.3);
// Uso dentro de um useEffect: `return startPolling(load, 60000);` (devolve a função que para).
// `doc` só existe para os testes (padrão: document do navegador).
export const MAIS_LENTO = 3;

export function startPolling(fn, ms, { immediate = true, doc = globalThis.document } = {}) {
  let timer = null;
  let lastRun = 0;
  const run = () => {
    lastRun = Date.now();
    try {
      const result = fn();
      if (result && typeof result.catch === "function") result.catch(() => {});
    } catch {
      /* a busca trata os próprios erros */
    }
  };
  const start = () => {
    clearInterval(timer);
    timer = setInterval(() => {
      const cl = doc.documentElement?.classList;
      const leve = cl?.contains("is-leve") || cl?.contains("is-app-hidden");
      if (leve && Date.now() - lastRun < ms * MAIS_LENTO - ms / 2) return;
      run();
    }, ms);
  };
  const onVisibility = () => {
    if (doc.hidden) {
      clearInterval(timer);
      timer = null;
      return;
    }
    if (Date.now() - lastRun >= ms) run();
    start();
  };
  if (immediate) run();
  else lastRun = Date.now();
  if (!doc.hidden) start();
  doc.addEventListener("visibilitychange", onVisibility);
  return () => {
    clearInterval(timer);
    doc.removeEventListener("visibilitychange", onVisibility);
  };
}

/** V9.6.3: o relógio da ilha. Escondida no topo, só pergunta depois de `ms` desde a última (é por aqui que ela sabe que tem uma resposta e desce). */
export function comEspera(fn, ms, escondida) {
  let ultima = -Infinity;
  return () => {
    const agora = Date.now();
    if (escondida() && agora - ultima < ms - 100) return null;
    ultima = agora;
    return fn();
  };
}

/** V9.6.3: não começa outra busca enquanto a anterior não voltou; quem pede no meio recebe a mesma. */
export function umaPorVez(fn) {
  let atual = null;
  return () => {
    atual ??= Promise.resolve(fn()).finally(() => { atual = null; });
    return atual;
  };
}

// V9.6.2: dado novo que um evento do WebSocket já traz (ex.: {"type": "water_updated", "data": {...}}), ou null.
// Quem busca de tempos em tempos usa isto para atualizar na hora, sem esperar a próxima busca.
export function wsData(msg, wsType) {
  return wsType && msg?.type === wsType && msg.data ? msg.data : null;
}
