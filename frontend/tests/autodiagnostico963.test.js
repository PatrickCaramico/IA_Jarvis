import test from "node:test";
import assert from "node:assert/strict";
import { failureLine, partsSorted } from "../src/utils/healthPanel.js";

test("o que está fora vem primeiro, e o não verificado não passa por ok", () => {
  const r = partsSorted([{ id: "a", status: "ok" }, { id: "b", status: "nao_sei" }, { id: "c", status: "fora" }, { id: "d", status: "atencao" }]);
  assert.deepEqual(r.map((p) => p.id), ["c", "d", "b", "a"]);
  assert.equal(r[2].rotulo, "não verificado");
});

test("linha da falha", () => {
  assert.equal(failureLine({ inicio: "2026-12-20T14:05:00", nome: "Internet", detalhe: "sem conexão", duracao: "voltou em 12 min" }),
    "20/12 14:05 · Internet: sem conexão · voltou em 12 min");
});
