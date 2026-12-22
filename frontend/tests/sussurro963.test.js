import test from "node:test";
import assert from "node:assert/strict";
import { VOLUME_BAIXO, volumeDaVoz } from "../src/utils/sussurro.js";

const NOITE = new Date("2026-12-23T02:00:00Z"); // 23h em São Paulo
const DIA = new Date("2026-12-22T17:00:00Z"); // 14h

test("o celular sem o PC segue a escolha de falar baixo", () => {
  assert.equal(volumeDaVoz({ voz_baixa: "sempre" }, DIA), VOLUME_BAIXO);
  assert.equal(volumeDaVoz({ voz_baixa: "nunca" }, NOITE), 1);
  assert.equal(volumeDaVoz({}, DIA), 1);
  assert.equal(volumeDaVoz({}, NOITE), VOLUME_BAIXO);
});

test("\"volta ao normal\" de noite vale até de manhã", () => {
  assert.equal(volumeDaVoz({ voz_normal_ate: "2026-12-23T07:00:00" }, NOITE), 1);
  assert.equal(volumeDaVoz({ voz_normal_ate: "2026-12-22T07:00:00" }, NOITE), VOLUME_BAIXO);
});
