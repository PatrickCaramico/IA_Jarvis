// V9.6.2: a água da Área Limpa (ZenGlance) atualiza na hora pelo evento "water_updated" (antes esperava até 2 min).
import { test } from "node:test";
import assert from "node:assert/strict";
import { wsData } from "../src/utils/polling.js";

test("pega o dado novo só do evento certo", () => {
  const data = { total_ml: 750, goal_ml: 2000, percentage: 37 };
  assert.deepEqual(wsData({ type: "water_updated", data }, "water_updated"), data);
  assert.equal(wsData({ type: "water_updated" }, "water_updated"), null);
  assert.equal(wsData({ type: "state", data }, "water_updated"), null);
  assert.equal(wsData({ type: "water_updated", data }, ""), null);
  assert.equal(wsData(null, "water_updated"), null);
});
