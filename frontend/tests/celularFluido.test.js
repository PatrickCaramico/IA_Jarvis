// V9.6.0: central no celular — nada se solta com o dedo, modo econômico desde o início e a página sem rolagem lateral.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { canDrag, isNarrow } from "../src/utils/touchDrag.js";
import { isPhoneLike } from "../src/utils/frameWatch.js";

const tela = (largura, { coarse = false, ua = "Mozilla/5.0 (Windows NT 10.0)" } = {}) => ({
  navigator: { userAgent: ua },
  matchMedia: (q) => ({
    matches: (q.includes("max-width: 760px") && largura <= 760)
      || (q.includes("pointer: coarse") && coarse && largura <= 900),
  }),
});

test("no PC, arrastar com o mouse (botão esquerdo) continua soltando o painel", () => {
  assert.equal(canDrag({ pointerType: "mouse", button: 0 }, tela(1440)), true);
  assert.equal(canDrag({ button: 0 }, tela(1440)), true); // navegador sem pointerType
  assert.equal(canDrag({ pointerType: "mouse", button: 2 }, tela(1440)), false);
});

test("dedo e caneta nunca soltam o painel: o gesto é rolagem", () => {
  assert.equal(canDrag({ pointerType: "touch", button: 0 }, tela(1440)), false);
  assert.equal(canDrag({ pointerType: "pen", button: 0 }, tela(412)), false);
  assert.equal(canDrag({ pointerType: "touch", button: 0 }, tela(360)), false);
});

test("tela de celular não arrasta nem com mouse (layout de uma coluna)", () => {
  assert.equal(isNarrow(tela(412)), true);
  assert.equal(canDrag({ pointerType: "mouse", button: 0 }, tela(412)), false);
  assert.equal(canDrag(null, tela(1440)), false);
});

test("celular começa no modo econômico; PC continua medindo", () => {
  assert.equal(isPhoneLike(tela(412, { coarse: true })), true);
  assert.equal(isPhoneLike(tela(1440, { ua: "Mozilla/5.0 (Linux; Android 14) JarvisApp/9.5.9" })), true);
  assert.equal(isPhoneLike(tela(1440)), false);
  assert.equal(isPhoneLike(tela(1440, { coarse: true })), false); // notebook com tela de toque grande
  assert.equal(isPhoneLike(tela(700)), false); // janela estreita no PC, com mouse
  assert.equal(isPhoneLike(null), false);
});

test("CSS do celular: sem rolagem lateral, sem fundo fixo e sem vinheta cara", () => {
  const css = readFileSync(new URL("../src/mobile.css", import.meta.url), "utf8");
  const bloco = css.slice(css.indexOf("V9.6.0"));
  assert.match(bloco, /html \{ overflow-x: hidden; overscroll-behavior-x: none; \}/);
  assert.match(bloco, /background-attachment: scroll/);
  assert.match(bloco, /\.hl-root \{ box-shadow: none; \}/);
});

test("app Android: sem elástico, sem zoom e se recupera quando a WebView cai", () => {
  const java = readFileSync(new URL("../../mobile/android/src/com/patrick/jarvis/MainActivity.java", import.meta.url), "utf8");
  assert.match(java, /setOverScrollMode\(View\.OVER_SCROLL_NEVER\)/);
  assert.match(java, /setSupportZoom\(false\)/);
  assert.match(java, /public boolean onRenderProcessGone\(/);
  assert.match(java, /if \(web != null\) web\.onPause\(\);/);
  assert.match(java, /if \(web != null\) web\.onResume\(\);/);
});
