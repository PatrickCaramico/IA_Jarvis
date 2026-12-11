// V9.6.2: a marca "janela escondida" do app do Windows não pode ficar presa com a janela à vista
// (o rosto da verificação ficava invisível no bloqueio, print de 11/12).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { HIDDEN_CLASS, staleHiddenMark, startAppHiddenGuard } from "../src/utils/appHidden.js";

test("só tira a marca quando a página está à vista ou foi usada", () => {
  assert.equal(staleHiddenMark({ hasMark: true, visibilityState: "visible" }), true);
  assert.equal(staleHiddenMark({ hasMark: true, visibilityState: "hidden" }), false);
  assert.equal(staleHiddenMark({ hasMark: true, visibilityState: "hidden", interacted: true }), true);
  assert.equal(staleHiddenMark({ hasMark: false, visibilityState: "visible" }), false);
});

function fakeWindow(visibilityState) {
  const classes = new Set([HIDDEN_CLASS]);
  const handlers = {};
  const on = (ev, fn) => { (handlers[ev] ||= []).push(fn); };
  const off = (ev, fn) => { handlers[ev] = (handlers[ev] || []).filter((h) => h !== fn); };
  const doc = {
    visibilityState,
    documentElement: { classList: { contains: (c) => classes.has(c), remove: (c) => classes.delete(c) } },
    addEventListener: on, removeEventListener: off,
  };
  return { win: { document: doc, addEventListener: on, removeEventListener: off },
    fire: (ev) => (handlers[ev] || []).forEach((h) => h()), classes, doc };
}

test("a janela volta por fora da ilha: o visibilitychange tira a marca", () => {
  const f = fakeWindow("hidden");
  const stop = startAppHiddenGuard(f.win);
  f.fire("visibilitychange");
  assert.ok(f.classes.has(HIDDEN_CLASS), "escondida de verdade: continua congelada");
  f.doc.visibilityState = "visible";
  f.fire("visibilitychange");
  assert.ok(!f.classes.has(HIDDEN_CLASS));
  stop();
});

test("mexer na janela também descongela", () => {
  const f = fakeWindow("hidden");
  startAppHiddenGuard(f.win);
  f.fire("pointermove");
  assert.ok(!f.classes.has(HIDDEN_CLASS));
});

test("o rosto do bloqueio não depende da animação de entrada para aparecer", () => {
  const css = readFileSync(new URL("../src/lock-orbe.css", import.meta.url), "utf8");
  assert.match(css, /html\.is-app-hidden \.lo-face, html\.lock-sleep \.lo-face \{ animation: none; \}/);
});

test("a central liga a proteção ao abrir", () => {
  const main = readFileSync(new URL("../src/main.jsx", import.meta.url), "utf8");
  assert.match(main, /startAppHiddenGuard\(\);/);
});
