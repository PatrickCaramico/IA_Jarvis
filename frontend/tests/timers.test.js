// Busca periódica que pausa com a aba oculta e relógio central (otimização 4.2).
import { test } from "node:test";
import assert from "node:assert/strict";
import { comEspera, startPolling } from "../src/utils/polling.js";

function fakeDocument(hidden = false) {
  const listeners = new Set();
  return {
    hidden,
    addEventListener: (_, fn) => listeners.add(fn),
    removeEventListener: (_, fn) => listeners.delete(fn),
    setHidden(value) {
      this.hidden = value;
      listeners.forEach((fn) => fn());
    },
    get listenerCount() {
      return listeners.size;
    },
  };
}

test("roda na hora e repete no intervalo com a aba visível", (t) => {
  t.mock.timers.enable({ apis: ["setInterval", "Date"] });
  const doc = fakeDocument(false);
  let calls = 0;
  const stop = startPolling(() => { calls += 1; }, 1000, { doc });
  assert.equal(calls, 1);
  t.mock.timers.tick(3000);
  assert.equal(calls, 4);
  stop();
  t.mock.timers.tick(3000);
  assert.equal(calls, 4);
  assert.equal(doc.listenerCount, 0);
});

test("para com a aba oculta e atualiza ao voltar se o dado ficou velho", (t) => {
  t.mock.timers.enable({ apis: ["setInterval", "Date"] });
  const doc = fakeDocument(false);
  let calls = 0;
  const stop = startPolling(() => { calls += 1; }, 1000, { doc });
  doc.setHidden(true);
  t.mock.timers.tick(10_000);
  assert.equal(calls, 1, "nenhuma busca com a aba oculta");
  doc.setHidden(false);
  assert.equal(calls, 2, "uma busca imediata ao voltar");
  t.mock.timers.tick(1000);
  assert.equal(calls, 3);
  stop();
});

test("não repete a busca ao voltar rápido para a aba", (t) => {
  t.mock.timers.enable({ apis: ["setInterval", "Date"] });
  const doc = fakeDocument(false);
  let calls = 0;
  const stop = startPolling(() => { calls += 1; }, 60_000, { doc });
  doc.setHidden(true);
  t.mock.timers.tick(5000);
  doc.setHidden(false);
  assert.equal(calls, 1);
  stop();
});

test("aba já oculta ao montar: busca uma vez e espera a aba aparecer", (t) => {
  t.mock.timers.enable({ apis: ["setInterval", "Date"] });
  const doc = fakeDocument(true);
  let calls = 0;
  const stop = startPolling(() => { calls += 1; }, 1000, { doc });
  t.mock.timers.tick(5000);
  assert.equal(calls, 1);
  stop();
});

test("erro na busca não derruba o timer", (t) => {
  t.mock.timers.enable({ apis: ["setInterval", "Date"] });
  const doc = fakeDocument(false);
  let calls = 0;
  const stop = startPolling(() => { calls += 1; return Promise.reject(new Error("offline")); }, 1000, { doc });
  t.mock.timers.tick(2000);
  assert.equal(calls, 3);
  stop();
});

for (const classe of ["is-leve", "is-app-hidden"]) test(`V9.6.3: com ${classe} sai uma consulta de cada três, e volta ao normal depois`, (t) => {
  t.mock.timers.enable({ apis: ["setInterval", "Date"] });
  let leve = true;
  const doc = Object.assign(fakeDocument(false), { documentElement: { classList: { contains: (c) => c === classe && leve } } });
  let calls = 0;
  const stop = startPolling(() => { calls += 1; }, 1000, { doc });
  for (let i = 0; i < 9; i += 1) t.mock.timers.tick(1000);
  assert.equal(calls, 4); // a primeira e mais três
  leve = false;
  for (let i = 0; i < 3; i += 1) t.mock.timers.tick(1000);
  assert.equal(calls, 7);
  stop();
});

test("V9.6.3: ilha escondida pergunta metade das vezes, e na hora ao descer", (t) => {
  t.mock.timers.enable({ apis: ["setInterval", "Date"] });
  let escondida = false, vezes = 0;
  const passa = (n) => { for (let i = 0; i < n; i += 1) t.mock.timers.tick(1200); }; // de uma vez, a data pularia para o fim
  const tick = comEspera(() => { vezes += 1; }, 2400, () => escondida);
  tick();
  setInterval(tick, 1200);
  passa(10);
  assert.equal(vezes, 11);
  escondida = true;
  passa(10);
  assert.equal(vezes, 16);
  escondida = false;
  passa(1);
  assert.equal(vezes, 17);
});

test("V9.6.3: ilha que já nasce escondida faz a primeira pergunta", () => {
  let vezes = 0;
  const tick = comEspera(() => { vezes += 1; }, 2400, () => true);
  tick();
  tick();
  assert.equal(vezes, 1);
});
