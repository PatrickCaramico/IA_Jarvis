// V9.6.2: Modo Fã — contas do relógio da missão e o componente montado de verdade (React no servidor).
import test from "node:test";
import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL, fileURLToPath } from "node:url";
import { build } from "esbuild";
import { createElement } from "react";
import { renderToString } from "react-dom/server";
import {
  CHECKLIST, checklistDone, parseLocal, parts, phaseOf, progress, showClock, targetOf, threatLevel, toInput, whenLabel,
} from "../src/utils/modoFa.js";

const ROOT = fileURLToPath(new URL("..", import.meta.url));
const SESSAO = { ativo: true, titulo: "Vingadores: Doomsday", sessao: "2026-12-19T10:15", alvo: "2026-12-19T10:15",
  estreia: "2026-12-17", cinema: "Cinemark Tietê", sala: "7", assento: "F12", inicio: "2026-12-17T10:15",
  checklist: { ingresso: true }, assistido: false };

test("alvo: a sessão, ou a estreia quando não há sessão", () => {
  assert.equal(targetOf(SESSAO).getHours(), 10);
  assert.equal(targetOf(SESSAO).getMinutes(), 15);
  const estreia = targetOf({ estreia: "2026-12-17" });
  assert.equal(estreia.getDate(), 17);
  assert.equal(estreia.getHours(), 0);
  assert.equal(targetOf(null), null);
  assert.equal(parseLocal("lixo"), null);
});

test("contagem em dias, horas, minutos e segundos", () => {
  const now = new Date(2026, 11, 17, 9, 14, 30);
  const p = parts(targetOf(SESSAO), now);
  assert.deepEqual([p.days, p.hours, p.minutes, p.seconds, p.done], [2, 1, 0, 30, false]);
  assert.equal(parts(targetOf(SESSAO), new Date(2026, 11, 19, 10, 16)).done, true);
});

test("nível de ameaça e fase sobem conforme a sessão chega", () => {
  const H = 3_600_000;
  assert.equal(threatLevel(40 * 24 * H), 1);
  assert.equal(threatLevel(10 * 24 * H), 2);
  assert.equal(threatLevel(2 * 24 * H), 3);
  assert.equal(threatLevel(5 * H), 4);
  assert.equal(threatLevel(30 * 60_000), 5);
  assert.equal(phaseOf({ done: false, ms: 9_000 }), "final");
  assert.equal(phaseOf({ done: false, ms: 30 * 60_000 }), "hora");
  assert.equal(phaseOf({ done: false, ms: 5 * H }), "dia");
  assert.equal(phaseOf({ done: false, ms: 3 * 24 * H }), "semana");
  assert.equal(phaseOf({ done: true, ms: 0 }), "agora");
});

test("barra da missão, checklist e rótulos", () => {
  assert.equal(Math.round(progress(SESSAO, new Date(2026, 11, 18, 10, 15))), 50);
  assert.equal(progress({ ...SESSAO, inicio: "" }, new Date()), 0);
  assert.equal(checklistDone(SESSAO), 1);
  assert.equal(CHECKLIST.length, 6);
  assert.match(whenLabel(SESSAO), /19\/12 · 10:15/);
  assert.match(whenLabel({ estreia: "2026-12-17" }), /estreia/);
  assert.equal(toInput("2026-12-19T10:15:00"), "2026-12-19T10:15");
});

test("o relógio some desligado, depois de assistido e 3 horas após a sessão", () => {
  const now = new Date(2026, 11, 18, 12, 0);
  assert.equal(showClock(SESSAO, now), true);
  assert.equal(showClock({ ...SESSAO, ativo: false }, now), false);
  assert.equal(showClock({ ...SESSAO, assistido: true }, now), false);
  assert.equal(showClock(SESSAO, new Date(2026, 11, 19, 14, 0)), false);
  assert.equal(showClock(SESSAO, new Date(2026, 11, 19, 12, 0)), true);
});

let cached = null;
async function loadClock() {
  if (cached) return cached;
  const dir = join(ROOT, "node_modules", ".cache", "jarvis-tests");
  mkdirSync(dir, { recursive: true });
  const out = join(dir, `ModoFaClock-${process.pid}.mjs`);
  await build({
    entryPoints: [join(ROOT, "src/components/ModoFaClock.jsx")],
    bundle: true, format: "esm", platform: "node", outfile: out, jsx: "automatic",
    loader: { ".jsx": "jsx", ".js": "jsx" }, external: ["react", "react/jsx-runtime"], logLevel: "silent",
  });
  cached = await import(pathToFileURL(out).href);
  return cached;
}

test("o relógio da missão monta com a sessão, o lugar e o checklist", async () => {
  const mod = await loadClock();
  const futuro = { ...SESSAO, sessao: "2099-01-02T10:15", alvo: "2099-01-02T10:15", inicio: "2026-12-17T10:15" };
  const html = renderToString(createElement(mod.default, { st: futuro, onToggleCheck: () => {}, onOff: () => {} }));
  assert.match(html, /MODO FÃ · MISSÃO/);
  assert.match(html, /Vingadores: Doomsday/);
  assert.match(html, /Cinemark Tietê · sala 7 · assento F12/);
  assert.match(html, /AMEAÇA/);
  assert.match(html, /✓ <!-- -->Ingresso|✓ Ingresso/);
  assert.equal(renderToString(createElement(mod.default, { st: { ...futuro, ativo: false } })), "");
});

test("no bloqueio, a versão compacta não mostra cinema nem assento", async () => {
  const mod = await loadClock();
  const publico = { ativo: true, titulo: "Vingadores: Doomsday", alvo: "2099-01-02T10:15", dia_todo: false, assistido: false };
  const html = renderToString(createElement(mod.ModoFaMini, { st: publico }));
  assert.match(html, /MISSÃO · <!-- -->Vingadores: Doomsday|MISSÃO · Vingadores: Doomsday/);
  assert.doesNotMatch(html, /Cinemark|F12/);
  assert.equal(renderToString(createElement(mod.ModoFaMini, { st: null })), "");
});

test("tema Doomsday: o selo de runas monta com runas e some desligado", async () => {
  const dir = join(ROOT, "node_modules", ".cache", "jarvis-tests");
  mkdirSync(dir, { recursive: true });
  const out = join(dir, `RuneRing-${process.pid}.mjs`);
  await build({ entryPoints: [join(ROOT, "src/components/RuneRing.jsx")], bundle: true, format: "esm", platform: "node",
    outfile: out, jsx: "automatic", loader: { ".jsx": "jsx" }, external: ["react", "react/jsx-runtime"], logLevel: "silent" });
  const RuneRing = (await import(pathToFileURL(out).href)).default;
  const html = renderToString(createElement(RuneRing, { active: true }));
  assert.match(html, /class="fa-runes"/);
  assert.match(html, /ᚠ/);
  assert.match(html, /textPath/);
  assert.equal(renderToString(createElement(RuneRing, { active: false })), "");
});
