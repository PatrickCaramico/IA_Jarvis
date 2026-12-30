// V9.6.8: a animação do desbloqueio, partes puras (testadas em tests/desbloqueio968.test.js). Os bytes saem das bordas e vão para o
// núcleo. Ela só acompanha: quem abre a central é a resposta do PC, na hora, e nada aqui espera, decide ou mede o rosto ou o PIN.

export const EVENTO = "jarvis-desbloqueio";
/** fase: "vem" (reconhecendo), "entra" (abriu), "aberto" (a central apareceu), "volta" (recusado, cancelado ou visita) ou "fim". */
export const animar = (fase, intensidade = "completo") => window.dispatchEvent(new CustomEvent(EVENTO, { detail: { fase, intensidade } }));

export const DURA_MS = { completo: { entra: 1300, volta: 650 }, discreto: { entra: 900, volta: 500 } };
export const QUANTOS = { completo: 48, discreto: 18 };
export const GRUPOS = 3; // cada grupo é uma camada só na placa de vídeo
export const VEM_NO_MAXIMO_MS = 20_000; // leitura que nunca acaba não anima para sempre

/** completo, discreto ou desligado. Quem manda é a escolha em Configurações › Bloqueio › Animação; modo leve e jogo desligam. */
export function intensidadeDe({ motion = "normal", leve = false, gamer = false, reduzir = false, eco = false, escondida = false } = {}) {
  if (motion === "leve" || leve || gamer || reduzir || escondida) return "desligado";
  return motion === "forte" && !eco ? "completo" : "discreto"; // eco: o PC não está acompanhando as animações
}

/** V9.6.8: o que vale agora e por quê, para as Configurações. Antes a escolha dizia "Completo" e nada se mexia, sem explicação. */
export function explicaAnimacao({ motion = "normal", leve = false, gamer = false, reduzir = false, eco = false, escondida = false } = {}) {
  const vale = intensidadeDe({ motion, leve, gamer, reduzir, eco, escondida });
  if (vale !== "desligado") return vale === "completo" ? "Agora: Completo." : motion === "forte" ? "Agora: Discreto, porque o PC não está acompanhando as animações." : "Agora: Discreto.";
  if (motion === "leve") return "Agora: desligada, pela sua escolha.";
  return `Agora: desligada, porque ${gamer ? "o Modo Gamer está ligado" : leve ? "o JARVIS está no modo leve (jogo, gravação, bateria ou PC ocupado)" : escondida ? "a janela está escondida" : "o movimento reduzido está ligado"}.`;
}

/** O estado desta tela, igual para a animação e para o que as Configurações dizem dela. */
function daTela() {
  const raiz = document.documentElement;
  const tem = (c) => raiz.classList.contains(c);
  return { eco: tem("is-eco"), leve: tem("is-leve"), escondida: tem("is-app-hidden") || Boolean(document.hidden),
    reduzir: raiz.dataset.motion === "reduce" || Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) };
}

export function animacaoAgora(motion, gamer) {
  return explicaAnimacao({ motion, gamer, ...daTela() });
}

/** O que está ligado agora nesta tela. */
export function intensidadeAgora(motion, gamer) {
  return intensidadeDe({ motion, gamer, ...daTela() });
}

/**
 * De um estado do núcleo para outro, o que a animação faz. Só o estado entra na conta: nem quantos números, nem a nota do
 * rosto, nem o motivo da recusa. Por isso ela não conta nada a quem está tentando adivinhar.
 */
export function faseDaMudanca(antes, agora, abrindo = true) {
  if (agora === "reconhecendo") return "vem";
  if (agora === "reconhecido") return abrindo ? "entra" : "fim"; // "Esqueci o PIN": o rosto valeu, mas a central ainda não abre
  if (agora === "erro" || antes === "reconhecendo") return "volta";
  return "fim";
}

/** De onde cada byte sai (na borda da tela ou um pouco para dentro, para o grupo não desenhar um retângulo) e onde para (na beira do núcleo), em px a partir do centro dele. Sempre iguais para o
 *  mesmo tamanho de tela. As faixas logo acima e abaixo do núcleo ficam livres: ali estão o relógio, a palavra e os botões. */
export function bytes(n, { largura, altura, x, y, raio }) {
  const LIVRE = 0.42; // rad para cada lado da vertical
  const meia = Math.ceil(n / 2);
  return Array.from({ length: n }, (_, i) => {
    const lado = i % 2 ? 1 : -1;
    const passo = (Math.floor(i / 2) + (i % 2 ? 0.75 : 0.25)) / meia; // 0 a 1, de baixo para cima
    const g = Math.PI / 2 - LIVRE - passo * (Math.PI - 2 * LIVRE); // ângulo a partir da horizontal; positivo = para baixo
    const dx = Math.cos(g) * lado;
    const dy = Math.sin(g);
    const ate = Math.min(dx > 0 ? (largura - x) / dx : x / -dx, dy > 0 ? (altura - y) / dy : dy < 0 ? y / -dy : Infinity);
    const longe = Math.max(ate * (1 - ((i * 5) % 12) / 24), raio * 1.6);
    return { x: Math.round(dx * longe), y: Math.round(dy * longe), fx: Math.round(dx * raio), fy: Math.round(dy * raio), v: (i * 7 + (i >> 2)) % 2 };
  });
}
