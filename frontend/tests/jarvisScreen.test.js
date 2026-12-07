// V9.6.2: tela do JARVIS nas Configurações (node --test frontend/tests)
import { test } from "node:test";
import assert from "node:assert/strict";
import { monitorBoxes, monitorLabel, screenSummary } from "../src/utils/jarvisScreen.js";

const two = [
  { numero: 1, largura: 1920, altura: 1080, principal: true, lado: "esquerda", esquerda: 0, topo: 0, escolhido: false },
  { numero: 2, largura: 1920, altura: 1080, principal: false, lado: "direita", esquerda: 1920, topo: 0, escolhido: true },
];

test("desenho dos monitores na posição real", () => {
  const boxes = monitorBoxes(two);
  assert.deepEqual(boxes.map((b) => [b.numero, b.x, b.w, b.escolhido]), [[1, 0, 50, false], [2, 50, 50, true]]);
  const left = monitorBoxes([{ ...two[0], esquerda: 0 }, { ...two[1], esquerda: -1920 }]);
  assert.equal(left.find((b) => b.numero === 2).x, 0);
  assert.deepEqual(monitorBoxes(null), []);
  assert.deepEqual(monitorBoxes([{ numero: 1, largura: 0, altura: 0 }]), []);
});

test("rótulos e resumo", () => {
  assert.equal(monitorLabel(two[0]), "Monitor 1 · principal · 1920×1080");
  assert.equal(monitorLabel(two[1]), "Monitor 2 · direita · 1920×1080");
  assert.match(screenSummary({ monitores: two, escolhido: 0 }), /monitor 2 \(automático/);
  assert.equal(screenSummary({ monitores: two, escolhido: 2 }), "A tela do JARVIS é o monitor 2.");
  assert.match(screenSummary({ monitores: [two[0]] }), /janela à parte/);
  assert.match(screenSummary({}), /Não consegui/);
});
