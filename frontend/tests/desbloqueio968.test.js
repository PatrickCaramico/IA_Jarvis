import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DURA_MS, QUANTOS, bytes, explicaAnimacao, faseDaMudanca, intensidadeDe } from "../src/utils/desbloqueio.js";

const css = readFileSync(new URL("../src/desbloqueio.css", import.meta.url), "utf8").replace(/\/\*[\s\S]*?\*\//g, "");

test("intensidade: a escolha vale, e modo leve, jogo e movimento reduzido desligam", () => {
  assert.deepEqual(["forte", "normal", "leve"].map((motion) => intensidadeDe({ motion })), ["completo", "discreto", "desligado"]);
  for (const k of ["leve", "gamer", "reduzir"]) assert.equal(intensidadeDe({ motion: "forte", [k]: true }), "desligado", k);
  assert.equal(intensidadeDe({ motion: "forte", eco: true }), "discreto"); // o PC não está acompanhando
});

test("explicação nas Configurações: diz o que vale agora e por que está desligada", () => {
  assert.equal(explicaAnimacao({ motion: "forte" }), "Agora: Completo.");
  assert.equal(explicaAnimacao({ motion: "normal" }), "Agora: Discreto.");
  assert.match(explicaAnimacao({ motion: "forte", eco: true }), /Discreto, porque o PC/);
  assert.match(explicaAnimacao({ motion: "leve", gamer: true }), /pela sua escolha/);
  assert.match(explicaAnimacao({ motion: "forte", gamer: true, leve: true }), /desligada, porque o Modo Gamer/);
  assert.match(explicaAnimacao({ motion: "forte", leve: true }), /modo leve/);
  assert.match(explicaAnimacao({ motion: "forte", reduzir: true }), /movimento reduzido/);
});

test("fases: só o estado do núcleo decide; 'Esqueci o PIN' não acende o núcleo", () => {
  assert.equal(faseDaMudanca("bloqueado", "reconhecendo"), "vem");
  assert.equal(faseDaMudanca("reconhecendo", "reconhecido"), "entra");
  assert.equal(faseDaMudanca("pin", "reconhecido"), "entra");
  assert.equal(faseDaMudanca("reconhecendo", "reconhecido", false), "fim");
  for (const [a, b] of [["reconhecendo", "erro"], ["pin", "erro"], ["reconhecendo", "bloqueado"], ["reconhecendo", "pin"]]) assert.equal(faseDaMudanca(a, b), "volta", `${a} ${b}`);
  for (const [a, b] of [["", "bloqueado"], ["bloqueado", "pin"], ["erro", "pin"], ["pin", "bloqueado"]]) assert.equal(faseDaMudanca(a, b), "fim", `${a} ${b}`);
});

test("bytes: saem da borda ou de perto dela, param na beira do núcleo e são sempre os mesmos", () => {
  for (const t of [{ largura: 1536, altura: 864, x: 768, y: 424, raio: 117 }, { largura: 1920, altura: 1080, x: 960, y: 520, raio: 120 }, { largura: 390, altura: 844, x: 195, y: 400, raio: 100 }]) {
    const b = bytes(QUANTOS.completo, t);
    assert.deepEqual(b, bytes(QUANTOS.completo, t));
    const folga = (p) => Math.min(t.x + p.x, t.largura - t.x - p.x, t.y + p.y, t.altura - t.y - p.y);
    assert.ok(b.some((p) => Math.abs(folga(p)) <= 1));
    for (const p of b) {
      assert.ok(folga(p) >= -1, JSON.stringify([t.largura, p])); // nenhum nasce fora da tela
      assert.ok(Math.abs(Math.hypot(p.fx, p.fy) - t.raio) < 1.5);
    }
    assert.ok(new Set(b.map((p) => p.v)).size === 2);
    assert.equal(b.filter((p) => p.x > 0).length, b.length / 2); // metade de cada lado
  }
});

test("curta e leve: até 2 segundos, só transform e opacity, sem relógio de tela nem espera pelo fim", () => {
  for (const d of Object.values(DURA_MS)) for (const ms of Object.values(d)) assert.ok(ms >= 400 && ms <= 2000);
  const quadros = [...css.matchAll(/@keyframes [\w-]+ \{((?:[^{}]*\{[^}]*\})+)\s*\}/g)];
  assert.ok(quadros.length >= 7);
  for (const [, q] of quadros) assert.doesNotMatch(q.replace(/transform:[^;]*;|opacity:[^;]*;/g, ""), /[a-z-]+\s*:/);
  assert.doesNotMatch(css, /backdrop-filter|filter:/);
  assert.match(css, /\.db-root \{[^}]*pointer-events: none/);
  const src = ["../src/components/Desbloqueio.jsx", "../src/utils/desbloqueio.js"].map((f) => readFileSync(new URL(f, import.meta.url), "utf8")).join("");
  assert.doesNotMatch(src, /requestAnimationFrame|setInterval|canvas\.|toDataURL|captureStream|liveScan|score|\bapi\(/); // não lê o rosto, não grava, não fala com o PC
});

test("janela escondida: a animação e o que as Configurações dizem dela concordam", () => {
  assert.equal(intensidadeDe({ motion: "forte", escondida: true }), "desligado");
  assert.match(explicaAnimacao({ motion: "forte", escondida: true }), /desligada, porque a janela está escondida/);
});
