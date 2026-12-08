// V9.6.2: modo do microfone (botão / palavra "Jarvis" / sempre) e o teste "diga Jarvis".
import { test } from "node:test";
import assert from "node:assert/strict";
import { micMode, micModePatch, wakeTestText, MIC_MODES } from "../src/utils/micMode.js";

test("sem escolha salva: a palavra Jarvis é o padrão, quem tinha 'sempre' continua", () => {
  assert.equal(micMode({}), "palavra");
  assert.equal(micMode({ mic_push_to_talk: true }), "palavra");
  assert.equal(micMode({ mic_push_to_talk: false }), "sempre");
  assert.equal(micMode(null), "palavra");
});

test("a escolha salva vale", () => {
  assert.equal(micMode({ mic_mode: "botao", mic_push_to_talk: false }), "botao");
  assert.equal(micMode({ mic_mode: "sempre" }), "sempre");
  assert.equal(micMode({ mic_mode: "xyz", mic_push_to_talk: true }), "palavra");
  assert.deepEqual(MIC_MODES.map(([v]) => v), ["palavra", "botao", "sempre"]);
});

test("o patch mantém o mic_push_to_talk combinando", () => {
  assert.deepEqual(micModePatch("palavra"), { mic_mode: "palavra", mic_push_to_talk: true });
  assert.deepEqual(micModePatch("botao"), { mic_mode: "botao", mic_push_to_talk: true });
  assert.deepEqual(micModePatch("sempre"), { mic_mode: "sempre", mic_push_to_talk: false });
});

test("texto do teste diga Jarvis", () => {
  assert.match(wakeTestText({ heard: true, conf: 0.91 }, true), /Ouvi “Jarvis” \(certeza 91%\)/);
  assert.match(wakeTestText({ active: true, heard: false }, true), /Pode falar/);
  assert.match(wakeTestText({ active: false, heard: false }, false), /Não ouvi/);
});
