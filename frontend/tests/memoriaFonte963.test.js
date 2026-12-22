// V9.6.3: memória com fonte, validade e privacidade na tela "O que eu sei de você" (camada de confiança, recurso 2)
import { test } from "node:test";
import assert from "node:assert/strict";
import { originText, validityPatch, validityText } from "../src/utils/perfilVivo.js";

test("a fonte desconhecida é dita como desconhecida", () => {
  assert.equal(originText({ origem: { como: "desconhecida" } }), "não sei de onde veio");
  assert.equal(originText({}), "não sei de onde veio");
  assert.equal(originText({ origem: { como: "antiga", data: "2026-05-01T10:00:00" } }), "na memória antiga desde 01/05/2026; não sei como aprendi");
  assert.equal(originText({ origem: { como: "conversa", data: "2026-12-01", frase: "oi" } }), "aprendi numa conversa em 01/12/2026: “oi”");
});

test("validade", () => {
  assert.equal(validityText({ validade: { tipo: "permanente" } }), "");
  assert.equal(validityText({ validade: { tipo: "ate", data: "2026-12-30" } }), "vale até 30/12/2026");
  assert.equal(validityText({ validade: { tipo: "ate", data: "2026-12-30" }, vencida: true }), "venceu: confirme se ainda vale");
  assert.equal(validityText({ validade: { tipo: "reconfirmar", dias: 30 } }), "reconfirmar a cada 30 dias");
});

test("pedido de validade", () => {
  assert.deepEqual(validityPatch("permanente"), { validade: { tipo: "permanente" } });
  assert.deepEqual(validityPatch("90"), { validade: { tipo: "reconfirmar", dias: 90 } });
  assert.deepEqual(validityPatch("ate", "2026-12-30"), { validade: { tipo: "ate", data: "2026-12-30" } });
  assert.equal(validityPatch("ate", ""), null);
});
