// V9.6.2: entrar na central não começa o briefing (em 04/12 o "boa noite" começou sozinho depois do rosto).
import { test } from "node:test";
import assert from "node:assert/strict";
import { entryGreetingText } from "../src/utils/entryGreeting.js";

test("entryGreetingText: decisão de briefing ou pergunta do PC é ignorada", () => {
  assert.equal(entryGreetingText({ action: "briefing", command: "boa noite" }), null);
  assert.equal(entryGreetingText({ action: "ask", command: "bom dia", text: "Quer que eu repita?" }), null);
  assert.equal(entryGreetingText({ action: "none" }), null);
  assert.equal(entryGreetingText(null), null);
});

test("entryGreetingText: só a saudação curta, e nada no modo silencioso", () => {
  assert.equal(entryGreetingText({ action: "greet", text: " Bem-vindo de volta, senhor. " }), "Bem-vindo de volta, senhor.");
  assert.equal(entryGreetingText({ action: "greet", text: "Oi." }, { silent: true }), null);
  assert.equal(entryGreetingText({ action: "greet", text: "" }), null);
});
