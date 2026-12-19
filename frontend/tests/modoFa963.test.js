// V9.6.3: Modo Fã — o caso do print das 21:19 de 18/12, abertura sempre na central, botão no menu e a placa do
// relógio no bloqueio (antes as runas passavam por cima das legendas).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { parts, targetOf } from "../src/utils/modoFa.js";
import { opensInDesk } from "../src/utils/deskToCentral.js";

const src = (p) => readFileSync(new URL(`../src/${p}`, import.meta.url), "utf8");

test("relógio: 18/12 às 21:19:45 faltam 12h55min15s para sábado 10:15", () => {
  const p = parts(targetOf({ sessao: "2026-12-19T10:15" }), new Date(2026, 11, 18, 21, 19, 45));
  assert.deepEqual([p.days, p.hours, p.minutes, p.seconds], [0, 12, 55, 15]);
});

test("o JARVIS abre sempre na central, mesmo com ?desk=1 ou o Desk lembrado", () => {
  assert.equal(opensInDesk(), false);
  assert.match(src("App.jsx"), /useState\(opensInDesk\)/);
});

test("menu da central tem o botão MODO FÃ que liga e desliga por voz", () => {
  const hud = src("components/HudLayout.jsx");
  assert.match(hud, /id: "modofa"/);
  assert.match(hud, /modoFaOn \? "desliga o modo fã" : "liga o modo fã"/);
  assert.match(hud, /modoFaOn=\{Boolean\(modoFa\?\.ativo\) && !modoFa\?\.assistido\}/);
});

test("no bloqueio, o relógio da missão fica numa placa acima das runas", () => {
  const css = src("modo-fa.css");
  assert.match(css, /\.fa-mini \{ position: relative; z-index: 3; \}/);
  assert.match(css, /html\[data-missao="doomsday"\]:not\(#_\) \.fa-mini \{[^}]*margin: 10px auto 46px/);
});

test("Configurações › Modo Fã tem a voz sombria", () => {
  assert.match(src("components/settings/ModoFaSettings.jsx"), /voz_sombria/);
});
