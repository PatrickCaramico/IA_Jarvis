// V9.6.3: HUD do segundo monitor
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { clock, elapsed, eventWhen, heldText, left, matchLine, split } from "../src/utils/hudAmbiente.js";

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");

test("o tempo anda entre uma busca e outra e não fica negativo", () => {
  assert.equal(clock(185), "3:05");
  assert.equal(clock(3729), "1:02:09");
  assert.equal(left(10, 1000, 5000), 6);
  assert.equal(left(2, 1000, 9000), 0);
  assert.equal(elapsed(10, 1000, 5000), 14);
});

test("quando é o compromisso", () => {
  const now = new Date(2026, 11, 22, 14, 0).getTime();
  assert.equal(eventWhen(now / 1000 + 1500, now), "às 14:25 · em 25 min");
  assert.equal(eventWhen(now / 1000 - 60, now), "agora");
  assert.equal(eventWhen(new Date(2026, 11, 23, 9, 0).getTime() / 1000, now), "amanhã às 09:00");
});

test("placar sem dado recente não inventa número", () => {
  assert.equal(matchLine({ status: "live", gols: null }, 0), "em jogo · sem placar agora");
  assert.equal(matchLine({ status: "live", gols: [1, 0], minuto: "63'" }, 0), "63'");
});

test("um assunto grande por vez", () => {
  const blocos = [{ tipo: "foco" }, { tipo: "placar" }, { tipo: "avisos" }];
  assert.equal(split(blocos).main.tipo, "foco");
  assert.deepEqual(split(blocos).rest.map((b) => b.tipo), ["placar", "avisos"]);
  assert.equal(split([]).main, null);
  assert.equal(heldText(1), "1 aviso guardado");
});

test("nada pisca no HUD e ele substitui a espera", () => {
  const css = read("../src/hud-ambiente.css");
  assert.doesNotMatch(css, /@keyframes|animation:/);
  const pop = read("../src/components/ScreensPopout.jsx");
  assert.match(pop, /<HudAmbiente/);
  assert.doesNotMatch(pop, /AGUARDANDO ATIVAÇÃO/);
});

test("o título é o que o backend procura", () => {
  const py = read("../../backend/skills/hud.py");
  assert.match(read("../src/utils/hudAmbiente.js"), /HUD_TITLE = "JARVIS · HUD"/);
  assert.match(py, /TITULO = "JARVIS · HUD"/);
  assert.match(py, /"JARVIS · Segunda tela"/);
});
