// V9.6.2: o aviso "wake_word" (o ouvido do PC ouviu "Jarvis") vira "Ouvindo… pode falar" no Modo Desk e na central.
import { test } from "node:test";
import assert from "node:assert/strict";
import { wakeListeningUntil } from "../src/utils/micMode.js";

test("ouviu Jarvis: mostra ouvindo pelo prazo de silêncio mais a saudação", () => {
  assert.equal(wakeListeningUntil({ type: "wake_word", phase: "listening", silence_s: 8 }, 1000), 1000 + 12000);
  assert.equal(wakeListeningUntil({ type: "wake_word", phase: "listening" }, 0), 12000); // sem prazo: 8 s
});

test("fim do microfone do pedido: para de mostrar", () => {
  assert.equal(wakeListeningUntil({ type: "wake_word", phase: "end", reason: "silencio" }, 5), 0);
});

test("outros avisos não mexem", () => {
  assert.equal(wakeListeningUntil({ type: "state", state: "idle" }), null);
  assert.equal(wakeListeningUntil(null), null);
});
