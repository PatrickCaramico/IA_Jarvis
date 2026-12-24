import test from "node:test";
import assert from "node:assert/strict";
import { LOW_FPS, STRIKES, nextStrikes, shouldEco, medidaVale } from "../src/utils/frameWatch.js";

test("duas medições ruins seguidas ligam o modo econômico; uma boa zera", () => {
  assert.equal(LOW_FPS, 40);
  let s = 0;
  s = nextStrikes(s, 25);
  assert.equal(shouldEco(s), false);
  s = nextStrikes(s, 58);
  assert.equal(s, 0);
  s = nextStrikes(nextStrikes(s, 30), 22);
  assert.equal(s, STRIKES);
  assert.equal(shouldEco(s), true);
});

test("V9.6.3: janela escondida, leve ou parada no meio da medida não conta como PC lento", () => {
  const doc = (classes = [], hidden = false) => ({ hidden, documentElement: { dataset: {}, classList: { contains: (c) => classes.includes(c) } } });
  assert.equal(medidaVale(doc()), true);
  for (const c of ["is-app-hidden", "is-leve", "is-lite", "is-eco"]) assert.equal(medidaVale(doc([c])), false);
  assert.equal(medidaVale(doc([], true)), false);
  assert.equal(medidaVale(doc(), 3010), true);
  assert.equal(medidaVale(doc(), 20000), false); // escondeu e voltou: o navegador parou de desenhar no meio
});
