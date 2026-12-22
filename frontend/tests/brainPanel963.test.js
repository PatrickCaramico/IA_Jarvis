// V9.6.3: segundo cérebro (aba 🧩 CÉREBRO)
import { test } from "node:test";
import assert from "node:assert/strict";
import { bySubject, countText, linkReason, linkable } from "../src/utils/brainPanel.js";

const notes = [{ id: 1, assunto: "Casa", ligadas: [2] }, { id: 2, assunto: "" }, { id: 3 }];

test("filtra por assunto; as notas antigas sem o campo contam como sem assunto", () => {
  assert.equal(bySubject(notes, null).length, 3);
  assert.deepEqual(bySubject(notes, "Casa").map((n) => n.id), [1]);
  assert.deepEqual(bySubject(notes, "").map((n) => n.id), [2, 3]);
  assert.deepEqual(bySubject(undefined, null), []);
});

test("contagem, motivo da ligação e o que ainda dá para ligar", () => {
  assert.equal(countText(1), "1 nota");
  assert.equal(countText(0), "0 notas");
  assert.equal(linkReason({ manual: true, comum: ["piso"] }), "ligada pelo senhor");
  assert.equal(linkReason({ comum: ["cozinha", "piso"] }), "em comum: cozinha, piso");
  assert.deepEqual(linkable(notes, notes[0]).map((n) => n.id), [3]);
});
