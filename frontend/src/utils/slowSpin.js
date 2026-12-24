// V9.1.2: MODO ECONÔMICO das animações. Normalmente o orbe, os anéis, o logo e os equalizadores giram por CSS,
// lisos, a 60 quadros/s (a placa de vídeo faz). Se o PC não acompanhar (utils/frameWatch.js mede), a central põe
// html.is-eco: as animações CSS param e este relógio gira as mesmas peças a 10 quadros/s — igual no olho, porque
// os giros são lentos (um fio leva 28 a 70 s por volta), e o navegador só redesenha quando algo muda.
// Fica parado fora do modo econômico, com a aba escondida, no modo leve e com "reduzir movimento".
// V9.6.3 (Mega Otimização): na ilha ele vale sempre. O robô "respirando" e a luz da antena, a 60 quadros/s, custavam 60% de
// um núcleo o dia inteiro (medido no PC); a 10 quadros/s o movimento é o mesmo. Escondida no topo, não desenha nada.

export const FPS = 10;

/** Ângulo seguinte (graus) depois de dt segundos, para uma volta a cada `period` s (negativo = ao contrário). */
export function nextAngle(prev, dt, period) {
  if (!period || !Number.isFinite(period)) return prev;
  return (((prev + (360 * dt) / period) % 360) + 360) % 360;
}

/** Valor de 0 a 1 de uma "respiração" (seno), dado o tempo e o período. */
export function breath(t, period, offset = 0) {
  return 0.5 - 0.5 * Math.cos(((t + offset) / period) * 2 * Math.PI);
}

// Período (s) de cada peça, conforme o estado da central — o mesmo de antes no CSS.
function orbSpeed(el) {
  if (el.closest(".wo-processing")) return 0.22;
  if (el.closest(".wo-speaking")) return 0.5;
  return 1;
}
function ringPeriod(el) {
  const rev = el.classList.contains("is-rev");
  const busy = el.closest('[data-state="processing"]');
  return (busy ? (rev ? 9 : 6) : rev ? 90 : 60) * (rev ? -1 : 1);
}

export const SPINS = [
  [".wo-wire", (el) => Number(el.dataset.spin || 40) * (el.dataset.dir === "-1" ? -1 : 1) * orbSpeed(el)],
  [".wo-nodes", (el) => 70 * orbSpeed(el)],
  [".hc-ring-spin", ringPeriod],
  [".jarvis-logo-spin .jarvis-logo-ring1", () => 18],
  [".jarvis-logo-spin .jarvis-logo-ring2", () => -30],
];

export function paused(doc = document, win = window) {
  const root = doc.documentElement;
  return doc.hidden || root.classList.contains("is-app-hidden") || !root.classList.contains("is-eco") || root.classList.contains("is-lite") || root.dataset.motion === "reduce"
    || Boolean(win.matchMedia && win.matchMedia("(prefers-reduced-motion: reduce)").matches);
}

// Mais curtas que isto são de momento (a boca falando, mastigando) e ficam lisas.
export const LENTA_MS = 700;

// As que este relógio pausou para andar devagar. As outras pausadas (por script ou por animation-play-state) ficam paradas.
// Limite: um pause() de script numa que já é daqui não muda nada que se possa ler, e ela segue andando. Para parar uma peça da ilha
// depois de ela começar, use o animation-play-state no CSS (obedecido no passo seguinte) ou cancel(); hoje nenhum script pausa animação.
const minhas = new WeakSet();

/** O CSS pediu pausa nesta animação? Depois do pause() daqui, ela não obedece mais ao CSS sozinha: é preciso perguntar. */
function pausadaNoCss(a, estilo) {
  if (!estilo || !a.animationName || !a.effect.target) return false;
  const cs = estilo(a.effect.target, a.effect.pseudoElement || null);
  const estados = cs.animationPlayState.split(", ");
  // o mesmo nome duas vezes na lista: não dá para saber qual é esta, e na dúvida vale a pausa. Nome que saiu da lista: ninguém pediu pausa nele
  return cs.animationName.split(", ").some((n, i) => n === a.animationName && estados[i % estados.length] === "paused");
}

/** Passa as animações sem fim da ilha para este relógio: pausa cada uma e avança o tempo dela dt segundos.
 *  As de dentro do painel aberto (.dk-root) ficam lisas: ali o senhor está olhando, e ele fecha sozinho. */
export function passoDaIlha(anims, dt, estilo = globalThis.getComputedStyle) {
  for (const a of anims) {
    const t = a.effect?.getTiming?.();
    if (!t || t.iterations !== Infinity || t.duration < LENTA_MS || a.currentTime === null || a.effect.target?.closest?.(".dk-root")) continue;
    if (a.playState === "paused") {
      if (!minhas.has(a) || pausadaNoCss(a, estilo)) continue; // parada de propósito: não é este relógio que a move
    } else {
      minhas.add(a);
      a.pause();
    }
    a.currentTime = Number(a.currentTime) + dt * 1000;
  }
}

export function ilhaAVista(doc = document) {
  const c = doc.documentElement.classList;
  return !doc.hidden && c.contains("is-island") && !c.contains("is-app-hidden") && !c.contains("is-lite");
}

let timer = null;

/** Liga o relógio (uma vez só, para a página inteira). Devolve a função que desliga. */
export function startSlowSpin() {
  if (timer || typeof document === "undefined") return () => {};
  const angles = new WeakMap();
  let last = performance.now();
  const tick = () => {
    const now = performance.now();
    const dt = Math.min(1, (now - last) / 1000);
    last = now;
    if (ilhaAVista()) passoDaIlha(document.getAnimations(), dt);
    if (paused()) return;
    const t = now / 1000;
    for (const [sel, period] of SPINS) {
      for (const el of document.querySelectorAll(sel)) {
        const start = angles.has(el) ? angles.get(el) : Number(el.dataset.start || 0);
        const a = nextAngle(start, dt, period(el));
        angles.set(el, a);
        el.style.transform = `rotate(${a.toFixed(2)}deg)`;
      }
    }
    // halo do orbe "respirando" (5 s; mais rápido falando e pensando)
    for (const el of document.querySelectorAll(".wo-halo")) {
      const p = el.closest(".wo-speaking") ? 0.9 : el.closest(".wo-processing") ? 1.4 : 5;
      const b = breath(t, p);
      el.style.opacity = (0.55 + 0.45 * b).toFixed(3);
      el.style.transform = `scale(${(0.97 + 0.06 * b).toFixed(4)})`;
    }
    // equalizadores do Spotify (barras sobem e descem defasadas)
    for (const bars of document.querySelectorAll(".np-eq, .sg-eq")) {
      [...bars.children].forEach((bar, i) => {
        bar.style.transform = `scaleY(${(0.3 + 0.7 * breath(t, 0.9, i * 0.3)).toFixed(3)})`;
      });
    }
    // aurora da janela do Spotify (luzes que derivam devagar, só tocando)
    for (const el of document.querySelectorAll(".sg.is-playing .sg-bg i")) {
      const i = [...el.parentNode.children].indexOf(el);
      const p = [22, 28, 32][i] || 26;
      const x = Math.sin((t / p) * 2 * Math.PI) * 10;
      const y = Math.cos((t / (p * 1.3)) * 2 * Math.PI) * 9;
      el.style.transform = `translate(${x.toFixed(2)}%, ${y.toFixed(2)}%) scale(${(1 + 0.08 * breath(t, p)).toFixed(3)})`;
    }
  };
  timer = setInterval(tick, 1000 / FPS);
  return () => {
    clearInterval(timer);
    timer = null;
  };
}
