// V9.6.4: tema de Natal e Ano Novo: as mesmas datas do PC, e o que o CSS promete.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { diasDe, esperaOutroModo, temaDe } from "../src/utils/festas.js";

const ler = (f) => readFileSync(new URL(f, import.meta.url), "utf8");
const css = ler("../src/festas.css");

test("as datas dão o mesmo resultado que no PC", () => {
  const casos = JSON.parse(ler("../../backend/tests/dados/festas_datas.json"));
  for (const c of casos.filter((x) => !/x|"01-01","12-31"/.test(JSON.stringify(x.cfg)))) { // data torta o PC corrige antes de mandar
    const t = temaDe(c.cfg, new Date(`${c.dia}T12:00:00`));
    assert.deepEqual([t.festa, t.chave], [c.festa, c.chave], c.dia);
  }
});

test("sem a preferência não há tema, e vira no minuto certo", () => {
  assert.equal(temaDe(undefined, new Date("2026-12-25T12:00:00")).festa, "");
  assert.equal(temaDe({}, new Date("2026-12-23T23:59:59")).festa, "");
  assert.equal(temaDe({}, new Date("2026-12-24T00:00:00")).festa, "natal");
  assert.equal(temaDe({}, new Date("2026-12-27T00:00:00")).festa, "");
});

test("outro modo no comando: o tema espera", () => {
  assert.equal(esperaOutroModo({}), false);
  assert.equal(esperaOutroModo({ modo_fa: { ativo: true, assistido: true } }), false);
  for (const p of [{ modo_gamer: { ativo: true } }, { fan_mode_enabled: true }, { modo_fa: { ativo: true } }]) assert.equal(esperaOutroModo(p), true);
  for (const m of ["foco", "estudio", "partida", "jogo", "gamer"]) assert.equal(esperaOutroModo({}, m), true);
  assert.equal(esperaOutroModo({}, "noite"), false);
});

test("período que passa pela virada do ano", () => {
  assert.equal(diasDe(["12-31", "01-01"]), 2);
  assert.equal(diasDe(["12-24", "12-26"]), 3);
  assert.equal(diasDe(["12-20", "01-06"]), 18);
});

test("a animação só mexe transform e para no modo leve, parada, escondida e com movimento reduzido", () => {
  const quadros = css.match(/@keyframes [^{]+\{[^}]*\}/g);
  assert.equal(quadros.length, 1);
  assert.match(quadros[0], /\{ to \{ transform:/);
  assert.match(css, /html\.is-leve \.fs-neve, html\[data-motion="reduce"\] \.fs-neve[^{]*\{ display: none; \}/);
  assert.match(css, /\.fs-neve\.is-parada i, html\.is-app-hidden \.fs-neve i[^{]*\{ animation-play-state: paused; \}/);
  assert.match(css, /prefers-reduced-motion: reduce\) \{ \.fs-neve \{ display: none; \} \}/);
  assert.doesNotMatch(css, /backdrop-filter|filter:/);
});

test("a festa não toca som nem abre microfone ou câmera", () => {
  for (const f of ["../src/components/Festa.jsx", "../src/hooks/useFesta.js"]) assert.doesNotMatch(ler(f), /Audio|soundManager|speak|getUserMedia|api\(/);
});
