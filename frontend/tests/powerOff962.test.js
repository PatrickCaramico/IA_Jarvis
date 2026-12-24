// V9.6.2: o ⏻ da ilha e do Modo Desk desliga o JARVIS inteiro; app antigo só fecha o app.
import { test } from "node:test";
import assert from "node:assert/strict";
import { powerOff, powerOffEverything } from "../src/utils/powerOff.js";

function spy() {
  const fn = () => { fn.calls += 1; };
  fn.calls = 0;
  return fn;
}

test("desliga tudo quando o app sabe", () => {
  const api = { shutdown_all: spy(), quit: spy() };
  assert.equal(powerOff(api), "all");
  assert.equal(api.shutdown_all.calls, 1);
  assert.equal(api.quit.calls, 0);
});

test("app antigo: fecha só o app", () => {
  const api = { quit: spy() };
  assert.equal(powerOff(api), "app");
  assert.equal(api.quit.calls, 1);
});

test("sem app (navegador): não faz nada", () => {
  assert.equal(powerOff(undefined), "none");
  assert.equal(powerOff({}), "none");
});

test("botão DESLIGAR: no app, o app desliga tudo (sem chamar o backend)", async () => {
  const app = { shutdown_all: spy() };
  const calls = [];
  const r = await powerOffEverything(async (...a) => calls.push(a), app);
  assert.equal(r, "app");
  assert.equal(app.shutdown_all.calls, 1);
  assert.equal(calls.length, 0);
});

test("botão DESLIGAR: no navegador, pede ao backend", async () => {
  const calls = [];
  const r = await powerOffEverything(async (...a) => { calls.push(a); return { ok: true }; }, undefined);
  assert.equal(r, "backend");
  assert.equal(calls[0][0], "/api/system/power-off");
  assert.equal(calls[0][1].method, "POST");
  assert.deepEqual(JSON.parse(calls[0][1].body), { confirm: true }); // V9.6.3: a mesma trava do ATUALIZAR
});

test("botão DESLIGAR: erro do backend chega ao botão", async () => {
  await assert.rejects(powerOffEverything(async () => { throw new Error("403"); }, { quit: spy() }));
});
