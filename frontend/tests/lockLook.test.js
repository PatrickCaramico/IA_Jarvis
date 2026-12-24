// V9.5.0: economia de madrugada na tela de bloqueio e a entrada da central
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { SLEEP_IDLE_MS, lockSleeping } from "../src/utils/lockLook.js";

test("economia só de madrugada, parado e sem ninguém mexer", () => {
  assert.equal(lockSleeping({ hour: 3, idleMs: SLEEP_IDLE_MS }), true);
  assert.equal(lockSleeping({ hour: 3, idleMs: SLEEP_IDLE_MS - 1 }), false);
  assert.equal(lockSleeping({ hour: 14, idleMs: SLEEP_IDLE_MS * 10 }), false);
  assert.equal(lockSleeping({ hour: 6, idleMs: SLEEP_IDLE_MS * 10 }), false);
  assert.equal(lockSleeping({ hour: 0, idleMs: SLEEP_IDLE_MS, phase: "scanning" }), false);
  assert.equal(lockSleeping({ hour: 0, idleMs: SLEEP_IDLE_MS, listening: true }), false);
  assert.equal(lockSleeping({ hour: 2, idleMs: SLEEP_IDLE_MS, phase: "failed" }), true);
});

test("sono e entrada da central", () => {
  const css = readFileSync(new URL("../src/v94.css", import.meta.url), "utf8");
  assert.match(css, /html\.lock-sleep #root \* \{ animation-play-state: paused !important; \}/);
  assert.match(css, /\.hl-root \{ animation: hl-reveal/);
});
