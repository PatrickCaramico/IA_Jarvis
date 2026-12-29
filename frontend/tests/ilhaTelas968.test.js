// V9.6.8: as telas em Configurações › Ilha.
import assert from "node:assert/strict";
import test from "node:test";
import { islandScreenLabel, semIdentidade } from "../src/utils/ilhaTelas.js";

const T = (numero, id_serve, mais = {}) => ({ numero, id_serve, largura: 1920, altura: 1080, lado: "esquerda", ...mais });

test("nome da tela", () => {
  assert.equal(islandScreenLabel(T(2, true)), "2 · à esquerda · 1920 × 1080");
  assert.equal(islandScreenLabel(T(1, true, { principal: true })), "1 · principal · 1920 × 1080");
});

test("tela que o Windows não distingue é dita por escrito; com todas boas, nada aparece", () => {
  assert.equal(semIdentidade([T(1, true), T(2, true)]), "");
  assert.equal(semIdentidade(undefined), "");
  assert.match(semIdentidade([T(1, true), T(2, false)]), /^O Windows não deixa distinguir a tela 2:/);
  assert.match(semIdentidade([T(1, false), T(2, false), T(3, false)]), /as telas 1, 2 e 3:/);
});
