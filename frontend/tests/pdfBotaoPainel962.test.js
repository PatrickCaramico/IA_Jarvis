// V9.6.2: o 📄 do PDF aparece no painel "Conversa" da central (a regra que esconde os botões da barra o escondia).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../src/painel-direito.css", import.meta.url), "utf8");
const bar = readFileSync(new URL("../src/components/CommandBar.jsx", import.meta.url), "utf8");

test("o botão do PDF tem a classe que o painel mostra", () => {
  assert.match(bar, /className="ph-clip cb-pdf"/);
  assert.match(css, /\.hl-command \.jarvis-command-bar \.cb-pdf \{[^}]*display: grid/);
});
