import assert from "node:assert/strict";
import test from "node:test";

import { ABRIR_OPCOES, avisoLigado, usaApp } from "../src/utils/primeiroUso.js";

test("V9.6.2: o app na tela de bloqueio e o app com a ilha usam o app (sem ele, abre a central)", () => {
  assert.equal(usaApp("bloqueio"), true);
  assert.equal(usaApp("app"), true);
  assert.equal(usaApp("central"), false);
  assert.equal(usaApp("nada"), false);
  // toda opção da tela existe também no PC (backend/modules/primeiro_uso.py e scripts/ligar_jarvis.py)
  assert.deepEqual(ABRIR_OPCOES.map(([id]) => id).sort(), ["app", "bloqueio", "central", "nada"]);
});

test("V9.6.2: avisar por voz ao ligar e ao desligar começa ligado", () => {
  assert.equal(avisoLigado(null), true); // ainda carregando: mostra o padrão
  assert.equal(avisoLigado({ valor: "bloqueio" }), true); // PC antigo, sem o campo
  assert.equal(avisoLigado({ avisar: true }), true);
  assert.equal(avisoLigado({ avisar: false }), false);
});
