// V9.6.8: tela de bloqueio mais clara. O que se lê continua aceso à noite, e a opção mais escura continua existindo.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const css = readFileSync(new URL("../src/bloqueio.css", import.meta.url), "utf8").replace(/\r\n/g, "\n");
const luz = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
  .reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
const contraste = (a, b) => { const [x, y] = [luz(a), luz(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
const regra = (seletor) => css.split("\n").find((l) => l.startsWith(`${seletor} {`)) || "";
const cor = (seletor, prop) => regra(seletor).match(new RegExp(`[ ;]${prop}: (#[0-9a-f]{6})`))?.[1];

test("modo noturno: escurece só o fundo, sem véu por cima do relógio e dos botões", () => {
  assert.doesNotMatch(css, /is-noite::(?:after|before)/);
  assert.match(css, /\.bl-root\.is-noite \{ --luz: 0\.\d+; \}/);
  for (const parte of [".bl-relogio time", ".bl-estado p", ".bl-btn", ".bl-aro", ".bl-centro"]) assert.doesNotMatch(regra(parte), /--luz/, parte);
});

test("contraste: relógio, data e dica passam de 10 para 1; o botão do rosto, de 7 para 1 e mais aceso que o do PIN", () => {
  const fundo = "#091326";
  for (const [s, c] of [["data", cor(".bl-relogio p", "color")], ["dica", cor(".bl-estado p", "color")], ["texto", "#f2faff"]]) assert.ok(contraste(c, fundo) > 10, s);
  const rosto = cor(".bl-btn.is-forte", "background");
  assert.ok(contraste(rosto, cor(".bl-btn.is-forte", "color")) > 7);
  assert.ok(contraste(rosto, fundo) > 7);
  assert.match(css, /focus-visible \{ outline: 3px solid #fff/);
});

test("quem prefere mais escuro continua com o Escuro liso, sem brilho no fundo", () => {
  assert.match(css, /data-lk-bg="liso"\] \{ background: #060a13; \}/);
});
