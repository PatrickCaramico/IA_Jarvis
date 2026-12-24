// V9.1.2: VIGIA DE QUADROS. As animações do JARVIS rodam lisas (60 quadros/s) quando o PC acompanha. Este vigia
// mede, de vez em quando, quantos quadros o navegador consegue mostrar; se ficar abaixo de LOW_FPS em STRIKES
// medições seguidas, liga o modo econômico (html.is-eco: utils/slowSpin.js gira tudo a 10 quadros/s) para não
// travar a máquina. Mede por pouco tempo (o laço de medição também custa) e só com a aba visível.

export const LOW_FPS = 40;
export const STRIKES = 2;
export const SAMPLE_MS = 3000;
export const RECHECK_MS = 2 * 60 * 1000;
const KEY = "jarvis_eco";

// V9.6.0: no celular o modo econômico já começa ligado. Antes o vigia esperava 4 s, media 3 s ruins duas vezes e
// só então aliviava: nos primeiros ~10 s (justamente quando a central está montando) o orbe girava 19 peças de SVG
// com brilho a 60 quadros/s e o celular engasgava, às vezes a ponto de a WebView do app desistir de desenhar.
// A 10 quadros/s o giro lento do orbe é igual no olho. `?eco=0` na URL desliga (diagnóstico).
export const PHONE_QUERY = "(pointer: coarse) and (max-width: 900px)";

/** Celular (app Android ou tela de toque estreita)? */
export function isPhoneLike(win = typeof window !== "undefined" ? window : null) {
  if (!win) return false;
  if (/JarvisApp\//.test(win.navigator?.userAgent || "")) return true;
  try {
    return Boolean(win.matchMedia?.(PHONE_QUERY).matches);
  } catch {
    return false;
  }
}

/** Nova contagem de medições ruins seguidas, dado o fps medido. */
export function nextStrikes(strikes, fps) {
  return fps < LOW_FPS ? strikes + 1 : 0;
}

export function shouldEco(strikes) {
  return strikes >= STRIKES;
}

function setEco(on) {
  document.documentElement.classList.toggle("is-eco", on);
  try {
    if (on) sessionStorage.setItem(KEY, "1"); else sessionStorage.removeItem(KEY);
  } catch {
    /* sem armazenamento: só não lembra na próxima página */
  }
}

/** Mede quantos quadros por segundo o navegador mostra durante `ms`. */
function sample(ms) {
  return new Promise((resolve) => {
    let frames = 0;
    const start = performance.now();
    const step = (now) => {
      frames += 1;
      if (now - start < ms) requestAnimationFrame(step);
      else resolve((frames * 1000) / (now - start));
    };
    requestAnimationFrame(step);
  });
}

/** Dá para medir agora (ou valeu a medida que levou `levou` ms)? Só com a tela à vista e animando por conta própria. */
export function medidaVale(doc, levou = 0) {
  const root = doc.documentElement;
  const parada = ["is-lite", "is-leve", "is-app-hidden", "is-eco"].some((c) => root.classList.contains(c));
  return !doc.hidden && root.dataset.motion !== "reduce" && !parada && levou < SAMPLE_MS * 1.5; // demorou demais: o navegador parou no meio
}

/** Liga o vigia (uma vez). `?eco=1` / `?eco=0` na URL forçam (diagnóstico). Devolve a função que desliga. */
export function startFrameWatch() {
  if (typeof window === "undefined") return () => {};
  const forced = new URLSearchParams(window.location.search).get("eco");
  if (forced === "1" || forced === "0") {
    setEco(forced === "1");
    return () => {};
  }
  if (new URLSearchParams(window.location.search).get("ilha")) return () => {}; // V9.6.3: a ilha já anda a 10 quadros/s (slowSpin.js)
  let remembered = false;
  try {
    remembered = sessionStorage.getItem(KEY) === "1";
  } catch {
    remembered = false;
  }
  if (isPhoneLike(window)) {
    document.documentElement.classList.add("is-eco"); // sem gravar: a lembrança é só de quem foi medido lento
    return () => {};
  }
  if (remembered) {
    setEco(true);
    return () => {};
  }
  let strikes = 0;
  let stopped = false;
  let timer = null;
  const check = async () => {
    if (stopped) return;
    if (medidaVale(document)) {
      const ini = performance.now();
      const fps = await sample(SAMPLE_MS);
      window.__jarvisFps = [...(window.__jarvisFps || []), Math.round(fps)].slice(-10); // diagnóstico (DevTools)
      // V9.6.3: a janela que foi escondida ou ficou leve no meio não é um PC lento (antes, isso deixava a central econômica até recarregar)
      if (medidaVale(document, performance.now() - ini)) strikes = nextStrikes(strikes, fps);
      if (shouldEco(strikes)) {
        setEco(true);
        return; // econômico até recarregar a página
      }
    }
    timer = setTimeout(check, strikes ? 1000 : RECHECK_MS); // medição ruim: confere de novo logo
  };
  timer = setTimeout(check, 4000); // deixa a central terminar de abrir
  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}
