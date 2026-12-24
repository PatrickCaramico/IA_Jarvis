import test from "node:test";
import assert from "node:assert/strict";
import { FPS, breath, ilhaAVista, nextAngle, passoDaIlha, paused } from "../src/utils/slowSpin.js";

test("ângulo anda uma volta por período, nos dois sentidos", () => {
  assert.equal(nextAngle(0, 15, 60), 90);
  assert.equal(nextAngle(10, 30, -60), 190);
  assert.equal(nextAngle(350, 6, 60), 26);
  assert.equal(nextAngle(42, 1, 0), 42);
});

test("respiração vai de 0 a 1 e volta", () => {
  assert.equal(breath(0, 5), 0);
  assert.ok(Math.abs(breath(2.5, 5) - 1) < 1e-9);
  assert.ok(Math.abs(breath(5, 5)) < 1e-9);
});

test("só gira no modo econômico; parado no modo leve, com movimento reduzido ou aba escondida", () => {
  assert.equal(FPS, 10);
  const mk = (cls = ["is-eco"], motion, hidden = false, reduce = false) => [
    { hidden, documentElement: { classList: { contains: (c) => cls.includes(c) }, dataset: { motion } } },
    { matchMedia: () => ({ matches: reduce }) },
  ];
  assert.equal(paused(...mk()), false);
  assert.equal(paused(...mk([])), true); // fora do modo econômico, quem anima é o CSS
  assert.equal(paused(...mk(["is-eco", "is-lite"])), true);
  assert.equal(paused(...mk(["is-eco"], "reduce")), true);
  assert.equal(paused(...mk(["is-eco"], undefined, true)), true);
  assert.equal(paused(...mk(["is-eco"], undefined, false, true)), true);
});

const anim = (duration, iterations, currentTime = 0) => ({
  playState: "running", currentTime, effect: { getTiming: () => ({ duration, iterations }) }, pause() { this.playState = "paused"; },
});

test("na ilha, só as animações lentas e sem fim passam para o relógio", () => {
  const [respira, boca, entrada, pendente] = [anim(3800, Infinity, 500), anim(450, Infinity), anim(2600, 1), anim(3000, Infinity, null)];
  passoDaIlha([respira, boca, entrada, pendente], 0.1);
  passoDaIlha([respira, boca, entrada, pendente], 0.1);
  assert.equal(respira.playState, "paused");
  assert.equal(Math.round(respira.currentTime), 700); // mesma velocidade, com menos quadros
  assert.ok([boca, entrada, pendente].every((a) => a.playState === "running"));
  const noPainel = anim(3800, Infinity);
  noPainel.effect.target = { closest: (s) => (s === ".dk-root" ? {} : null) };
  passoDaIlha([noPainel], 0.1);
  assert.equal(noPainel.playState, "running"); // painel aberto: liso
});

test("ilha escondida no topo, no modo leve ou fora da tela não anima", () => {
  const doc = (classes, hidden = false) => ({ hidden, documentElement: { classList: { contains: (c) => classes.includes(c) }, dataset: {} } });
  assert.equal(ilhaAVista(doc(["is-island"])), true);
  for (const extra of ["is-app-hidden", "is-lite"]) assert.equal(ilhaAVista(doc(["is-island", extra])), false);
  assert.equal(ilhaAVista(doc(["is-island"], true)), false);
  assert.equal(ilhaAVista(doc([])), false); // a central continua com o CSS dela
  assert.equal(paused(doc(["is-eco", "is-app-hidden"]), {}), true);
});

test("V9.6.3: animação parada de propósito não anda no relógio da ilha", () => {
  const deScript = anim(3000, Infinity, 400);
  deScript.playState = "paused"; // alguém pausou antes: não é nossa
  passoDaIlha([deScript], 0.1);
  assert.equal(deScript.currentTime, 400);

  let css = "running, running";
  const estilo = () => ({ animationName: "ra-breathe, ra-glow", animationPlayState: css });
  const nossa = Object.assign(anim(3000, Infinity, 0), { animationName: "ra-glow" });
  nossa.effect.target = { closest: () => null };
  passoDaIlha([nossa], 0.1, estilo);
  css = "running, paused"; // o CSS pediu pausa só nesta
  passoDaIlha([nossa], 0.1, estilo);
  assert.equal(Math.round(nossa.currentTime), 100);
  css = "paused, running";
  passoDaIlha([nossa], 0.1, estilo);
  assert.equal(Math.round(nossa.currentTime), 200);
});
