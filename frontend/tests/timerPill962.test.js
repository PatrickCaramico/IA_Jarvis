import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { MAX_SHOWN, URGENT_S, fmtLeft, isUrgent, islandText, liveLeft, orderTimers, progress } from "../src/utils/timerPill.js";

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");

test("V9.6.2: formato do tempo da pílula", () => {
  assert.equal(fmtLeft(0), "0:00");
  assert.equal(fmtLeft(75), "1:15");
  assert.equal(fmtLeft(599), "9:59");
  assert.equal(fmtLeft(3725), "1:02:05");
  assert.equal(fmtLeft(-3), "0:00");
});

test("V9.6.2: conta sozinho entre as leituras; pausado não anda", () => {
  const t = { id: 1, seconds_left: 60, total_seconds: 120 };
  assert.equal(liveLeft(t, 1000, 1000), 60);
  assert.equal(liveLeft(t, 1000, 11_500), 50);
  assert.equal(liveLeft(t, 1000, 999_999), 0);
  assert.equal(liveLeft({ ...t, paused: true }, 1000, 50_000), 60);
});

test("V9.6.2: ordem, pressa e barrinha", () => {
  const list = [{ id: 1, seconds_left: 30, paused: true }, { id: 2, seconds_left: 300 }, { id: 3, seconds_left: 5 }];
  assert.deepEqual(orderTimers(list).map((t) => t.id), [3, 2, 1]);
  assert.equal(isUrgent(URGENT_S, false), true);
  assert.equal(isUrgent(URGENT_S + 1, false), false);
  assert.equal(isUrgent(5, true), false);
  assert.equal(isUrgent(0, false), false);
  assert.equal(progress(30, 120), 0.75);
  assert.equal(progress(0, 0), 1);
  assert.equal(MAX_SHOWN, 2);
});

test("V9.6.2: texto da ilha", () => {
  assert.equal(islandText([], 0, 0), "");
  assert.equal(islandText([{ id: 1, seconds_left: 299, label: "pizza" }], 0, 0), "⏱ 4:59 pizza");
  assert.equal(islandText([{ id: 1, seconds_left: 30, paused: true }], 0, 0), "⏸ 0:30");
});

test("V9.6.2: a pílula está na central, no Desk e na ilha (não no bloqueio)", () => {
  const app = read("../src/App.jsx");
  assert.doesNotMatch(app, /<TimerPill api=\{api\} variant="lock"/); // V9.6.3: o rótulo do timer é pessoal
  assert.match(app, /<TimerPill api=\{api\} variant=\{deskMode \? "desk" : "hud"\} controls \/>/);
  const island = read("../src/components/IslandApp.jsx");
  assert.match(island, /useTimers\(api, 3000\)/);
  assert.match(island, /className="il-time">\{clock\}/);
  const css = read("../src/timer-pill.css");
  assert.doesNotMatch(css, /backdrop-filter/); // fica sempre na tela: vidro pintado
  assert.match(css, /prefers-reduced-motion/);
  const pill = read("../src/components/TimerPill.jsx");
  for (const acao of ["pausar", "continuar", "somar", "cancelar"]) assert.match(pill, new RegExp(`"${acao}"`));
});
