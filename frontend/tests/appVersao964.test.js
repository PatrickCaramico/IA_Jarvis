// V9.6.4: "como sei que há versão nova do app?"
import { test } from "node:test";
import assert from "node:assert/strict";
import { estadoDoApp, maisNova, versaoInstalada } from "../src/utils/appVersao.js";

test("lê a versão instalada do app", () => {
  assert.equal(versaoInstalada("Mozilla/5.0 (Linux; Android 14) Chrome/140 JarvisApp/9.6.3"), "9.6.3");
  assert.equal(versaoInstalada("Mozilla/5.0 Chrome/140"), "");
});

test("compara como o app", () => {
  assert.ok(maisNova("9.6.4", "9.6.3") && maisNova("9.10.0", "9.9.9") && maisNova("v10.0", "9.9.9"));
  assert.ok(!maisNova("9.6.3", "9.6.3") && !maisNova("9.6.3", "9.6.4") && !maisNova("", "9.6.3"));
});

test("diz a verdade em cada caso", () => {
  const nova = estadoDoApp("9.6.3", { available: true, version: "9.6.4" });
  assert.ok(nova.nova && /9\.6\.3.*9\.6\.4.*login e as preferências continuam/.test(nova.texto));
  assert.match(estadoDoApp("9.6.4", { available: true, version: "9.6.4" }).texto, /mais nova/);
  assert.match(estadoDoApp("9.6.4", null).texto, /abra em casa com o PC ligado/);
  assert.match(estadoDoApp("9.6.4", { available: false }).texto, /ainda não gerou/);
  assert.equal(estadoDoApp("9.6.4", null).nova, false);
});
