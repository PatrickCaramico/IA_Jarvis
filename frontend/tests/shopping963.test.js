// V9.6.3: lista de compras agrupada por setor.
import test from "node:test";
import assert from "node:assert/strict";
import { groupBySector } from "../src/utils/shopping.js";

test("agrupa na ordem do mercado e põe setor desconhecido em Outros", () => {
  const g = groupBySector([
    { id: 1, texto: "Detergente", setor: "Limpeza" },
    { id: 2, texto: "Banana", setor: "Hortifruti" },
    { id: 3, texto: "Pilha" },
    { id: 4, texto: "Maçã", setor: "Hortifruti" },
  ]);
  assert.deepEqual(g.map((x) => x.setor), ["Hortifruti", "Limpeza", "Outros"]);
  assert.deepEqual(g[0].items.map((i) => i.texto), ["Banana", "Maçã"]);
  assert.deepEqual(groupBySector([]), []);
});
