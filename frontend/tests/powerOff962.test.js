// V9.6.2: o ⏻ da ilha e do Modo Desk desliga o JARVIS inteiro; app antigo só fecha o app.
import { test } from "node:test";
import assert from "node:assert/strict";
import { powerOff } from "../src/utils/powerOff.js";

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
