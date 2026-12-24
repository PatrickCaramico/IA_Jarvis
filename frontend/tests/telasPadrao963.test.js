// V9.6.3: toda janela da central usa o mesmo cabeçalho (ui/ScreenHead.jsx) e a mesma moldura (telas.css), e fecha com Esc.
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import test from "node:test";

const dir = new URL("../src/components/", import.meta.url);
const src = (p) => readFileSync(new URL(p, dir), "utf8");
const JANELAS = ["AgentsHub", "BrandingBook", "CriacoesWindow", "DiagnosticPanel", "IdeasPad", "LogsWindow", "MicrophoneSelectModal", "MonitorPanel",
  "NetworkQrModal", "NewsWindow", "OptimizerPanel", "PcScanPanel", "ReleaseNotes", "ScreensOverlay", "SecurityReport", "SettingsPanel", "WidgetWorkspace"];

test("as janelas usam o cabeçalho comum e fecham com Esc", () => {
  for (const n of JANELAS) {
    const s = src(`${n}.jsx`);
    assert.match(s, /<ScreenHead /, n);
    assert.match(s, /useEscape\(|"Escape"/, n);
  }
});

test("nenhum cabeçalho antigo voltou", () => {
  for (const f of readdirSync(dir).filter((x) => x.endsWith(".jsx"))) {
    assert.doesNotMatch(src(f), /className="(?:opt|dg|rn|bb|agh|hs|sp|sec|lgw)-head"/, f);
  }
});

test("a moldura comum entra por último", () => {
  const css = [...readFileSync(new URL("../src/main.jsx", import.meta.url), "utf8").matchAll(/import "\.\/([\w-]+\.css)"/g)].map((m) => m[1]);
  assert.equal(css.at(-1), "telas.css");
});
