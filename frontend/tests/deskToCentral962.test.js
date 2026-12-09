import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DESK_IDLE_MS, DESK_TO_CENTRAL_MS, nextCheckIn, shouldLeaveDesk } from "../src/utils/deskToCentral.js";

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
const T0 = 1_000_000;

test("V9.6.2: o Desk da abertura vira central depois de alguns minutos", () => {
  const base = { startedInDesk: true, deskMode: true, openedAt: T0 };
  assert.equal(shouldLeaveDesk({ ...base, now: T0 + 60_000 }), false);
  assert.equal(shouldLeaveDesk({ ...base, now: T0 + DESK_TO_CENTRAL_MS }), true);
  assert.equal(DESK_TO_CENTRAL_MS, 180_000);
});

test("V9.6.2: não troca no meio do uso, nem o Desk escolhido depois, nem quem já está na central", () => {
  const now = T0 + DESK_TO_CENTRAL_MS + 5_000;
  assert.equal(shouldLeaveDesk({ startedInDesk: true, deskMode: true, openedAt: T0, lastInputAt: now - 2_000, now }), false);
  assert.equal(shouldLeaveDesk({ startedInDesk: true, deskMode: true, openedAt: T0, lastInputAt: now - DESK_IDLE_MS, now }), true);
  assert.equal(shouldLeaveDesk({ startedInDesk: false, deskMode: true, openedAt: T0, now }), false);
  assert.equal(shouldLeaveDesk({ startedInDesk: true, deskMode: false, openedAt: T0, now }), false);
});

test("V9.6.2: a próxima conferência espera o prazo certo", () => {
  assert.equal(nextCheckIn({ openedAt: T0, now: T0 }), DESK_TO_CENTRAL_MS);
  const now = T0 + DESK_TO_CENTRAL_MS + 1_000;
  assert.equal(nextCheckIn({ openedAt: T0, lastInputAt: now - 10_000, now }), DESK_IDLE_MS - 10_000);
  assert.equal(nextCheckIn({ openedAt: T0, now: T0 + 10 * DESK_TO_CENTRAL_MS }), 1_000);
});

test("V9.6.2: o App usa a troca automática sem gravar no aparelho", () => {
  const app = read("../src/App.jsx");
  assert.match(app, /shouldLeaveDesk\(/);
  assert.match(app, /setDeskMode\(false\); \/\/ não grava no aparelho/);
});
