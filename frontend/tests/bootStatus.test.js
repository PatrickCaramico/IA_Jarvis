import assert from "node:assert/strict";
import test from "node:test";

const store = new Map();
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
};

const { NUDGE_AFTER_MS, formatElapsed, knownAlwaysOn, nextCheckProgress, nudgeLaunch, reconnectHint, rememberAlwaysOn } =
  await import("../src/utils/bootStatus.js");

test("V8.12.3: lembra se o PC está no sempre ligado", () => {
  store.clear();
  assert.equal(knownAlwaysOn(), null);
  rememberAlwaysOn(true);
  assert.equal(knownAlwaysOn(), true);
  rememberAlwaysOn(false);
  assert.equal(knownAlwaysOn(), false);
});

test("V8.12.3: tempo procurando em texto curto", () => {
  assert.equal(formatElapsed(0), "0 s");
  assert.equal(formatElapsed(8_400), "8 s");
  assert.equal(formatElapsed(60_000), "1 min");
  assert.equal(formatElapsed(80_000), "1 min 20 s");
  assert.equal(formatElapsed((2 * 60 + 5) * 60_000), "2 h 05 min");
  assert.equal(formatElapsed(-5), "0 s");
});

test("V8.12.3: frase conforme o que está acontecendo", () => {
  assert.match(reconnectHint({ launchState: "opening" }), /Ligando o JARVIS do PC/);
  assert.match(reconnectHint({ launchState: "asked" }), /Clique em Abrir/);
  assert.match(reconnectHint({ alwaysOn: true }), /liga o JARVIS sozinho/);
  assert.match(reconnectHint({ alwaysOn: true, elapsedMs: 6 * 60_000 }), /desligado ou sem internet/);
  assert.match(reconnectHint({}), /eu entro sozinho/);
});

test("V8.12.3: barrinha até a próxima conferência", () => {
  assert.equal(nextCheckProgress(1000, 0, 0), 0);
  assert.equal(nextCheckProgress(11_000, 10_000, 12_000), 0.5);
  assert.equal(nextCheckProgress(15_000, 10_000, 12_000), 1);
  assert.equal(nextCheckProgress(9_000, 10_000, 12_000), 0);
});

test("V9.6.2: passou de 45 s, a tela pede o LIGAR (antes dizia que o PC religava sozinho, mesmo sem ninguém ligar)", () => {
  assert.match(reconnectHint({ alwaysOn: true, elapsedMs: 100_000 }), /ainda não ligou o JARVIS sozinho.*LIGAR O JARVIS/);
  assert.doesNotMatch(reconnectHint({ alwaysOn: true, elapsedMs: 100_000 }), /confere o motivo/);
  assert.match(reconnectHint({ alwaysOn: true, elapsedMs: 30_000 }), /liga o JARVIS sozinho/);
  assert.match(reconnectHint({ alwaysOn: false, elapsedMs: 60_000 }), /^Toque em LIGAR O JARVIS/);
  assert.match(reconnectHint({ alwaysOn: true, elapsedMs: 6 * 60_000 }), /desligado ou sem internet/);
  // ligando agora: não pede para tocar de novo
  assert.match(reconnectHint({ alwaysOn: true, elapsedMs: 100_000, launchState: "opening" }), /Ligando o JARVIS do PC/);
});

test("V9.6.2: o LIGAR só pulsa depois do tempo normal e quando ninguém está ligando", () => {
  assert.equal(nudgeLaunch({ elapsedMs: 10_000 }), false);
  assert.equal(nudgeLaunch({ elapsedMs: NUDGE_AFTER_MS + 1 }), true);
  for (const launchState of ["opening", "trying", "asked"]) {
    assert.equal(nudgeLaunch({ elapsedMs: 120_000, launchState }), false);
  }
  assert.equal(nudgeLaunch({ elapsedMs: 120_000, launchState: "missing" }), true);
});

test("V9.5.3: tela Reconectando tem ⟳ ATUALIZAR E LIGAR (atalho jarvis://atualizar)", async () => {
  const { readFileSync } = await import("node:fs");
  const br = readFileSync(new URL("../src/components/BootReconnect.jsx", import.meta.url), "utf8");
  assert.match(br, /⟳ ATUALIZAR E LIGAR/);
  const app = readFileSync(new URL("../src/App.jsx", import.meta.url), "utf8");
  assert.match(app, /mode === "atualizar" \? "jarvis:\/\/atualizar" : "jarvis:\/\/iniciar"/);
  assert.match(app, /onUpdate=\{\(\) => launchJarvis\("atualizar"\)\}/);
});
