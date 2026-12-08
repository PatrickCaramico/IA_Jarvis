// V9.6.2: a central recarrega sozinha quando sai interface nova, só quando não atrapalha.
import { test } from "node:test";
import assert from "node:assert/strict";
import { CENTRAL_IDLE_MS, canReloadCentral } from "../src/utils/newBuild.js";

const calm = { state: "idle", idleMs: CENTRAL_IDLE_MS };

test("aba escondida recarrega sempre", () => {
  assert.equal(canReloadCentral({ hidden: true, state: "speaking", listening: true, windowOpen: true }), true);
});

test("em espera e parado há um tempo: recarrega", () => {
  assert.equal(canReloadCentral(calm), true);
});

test("não recarrega no meio de algo", () => {
  assert.equal(canReloadCentral({ ...calm, state: "speaking" }), false);
  assert.equal(canReloadCentral({ ...calm, state: "processing" }), false);
  assert.equal(canReloadCentral({ ...calm, listening: true }), false);
  assert.equal(canReloadCentral({ ...calm, windowOpen: true }), false); // ex.: o leitor de PDF aberto
  assert.equal(canReloadCentral({ ...calm, typing: true }), false);
  assert.equal(canReloadCentral({ ...calm, idleMs: 5000 }), false); // mexeu agora há pouco
});
