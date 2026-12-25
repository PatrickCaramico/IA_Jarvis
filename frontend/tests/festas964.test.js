// V9.6.4: tema de Natal e Ano Novo: as mesmas datas do PC, e o que o CSS promete.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { VOLTA_MS, criarEspera, diasDe, esperaOutroModo, primeiraVez, temaDe, virada } from "../src/utils/festas.js";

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

test("na volta de outro modo o tema espera 3 s, e consultar de novo (tela remontada) não recomeça nem pula a espera", () => {
  const falta = criarEspera();
  assert.equal(falta(false, 0), 0); // abriu sem outro modo: aparece na hora
  assert.equal(falta(true, 1000), Infinity);
  assert.equal(falta(false, 5000), VOLTA_MS);
  assert.equal(falta(false, 6000), 2000); // remontou 1 s depois
  assert.equal(falta(false, 7999), 1);
  assert.equal(falta(false, 8000), 0);
  assert.equal(falta(true, 9000), Infinity); // o jogo voltou: sai na hora, e a volta conta de novo
  assert.equal(falta(false, 9500), VOLTA_MS);
});

test("período que passa pela virada do ano", () => {
  assert.equal(diasDe(["12-31", "01-01"]), 2);
  assert.equal(diasDe(["12-24", "12-26"]), 3);
  assert.equal(diasDe(["12-20", "01-06"]), 18);
});

test("a animação só mexe transform e para no modo leve, parada, escondida e com movimento reduzido", () => {
  const quadros = css.match(/@keyframes [^{]+\{[^}]*\}/g);
  assert.equal(quadros.length, 2);
  for (const q of quadros) for (const [, prop] of q.replace(/^[^{]+\{/, "").matchAll(/[{;]\s*([a-z-]+):/g)) assert.match(prop, /^(transform|opacity)$/);
  assert.match(css, /html\.is-leve :is\(\.fs-neve, \.fs-fogo\), html\[data-motion="reduce"\] :is\(\.fs-neve, \.fs-fogo\)[^{]*\{ display: none !important; \}/);
  assert.match(css, /\.fs-neve\.is-parada i, html\.is-app-hidden :is\(\.fs-neve i, \.fs-fogo\)[^{]*\{ animation-play-state: paused; \}/);
  assert.match(css, /prefers-reduced-motion: reduce\) \{ :is\(\.fs-neve, \.fs-fogo\) \{ display: none !important; \} \}/);
  assert.doesNotMatch(css.match(/html\[data-virada\] \.fs-fogo \{[^}]*\}/)[0], /infinite/);
  assert.doesNotMatch(css, /backdrop-filter|filter:/);
});

test("virada: conta só no dia 31, fogos só no primeiro minuto", () => {
  assert.equal(virada(new Date(2026, 11, 30, 23, 59, 59)), null);
  assert.deepEqual(virada(new Date(2026, 11, 31, 0, 0, 0)), { falta: "24:00:00", ano: 2027 });
  assert.deepEqual(virada(new Date(2026, 11, 31, 18, 47, 27)), { falta: "05:12:33", ano: 2027 });
  assert.deepEqual(virada(new Date(2026, 11, 31, 23, 59, 59, 400)), { falta: "00:00:01", ano: 2027 });
  assert.deepEqual(virada(new Date(2027, 0, 1, 0, 0, 0)), { fogos: true, ano: 2027 });
  assert.equal(virada(new Date(2027, 0, 1, 0, 1, 0)), null);
  assert.equal(virada(new Date(2027, 0, 1, 12, 0, 0)), null);
});

test("fogos uma vez por ano neste aparelho", () => {
  const m = new Map();
  const g = { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, v) };
  assert.equal(primeiraVez(2027, g), true);
  assert.equal(primeiraVez(2027, g), false);
  assert.equal(primeiraVez(2028, g), true);
});

test("a festa não toca som nem abre microfone ou câmera", () => {
  for (const f of ["../src/components/Festa.jsx", "../src/hooks/useFesta.js"]) assert.doesNotMatch(ler(f), /Audio|soundManager|speak|getUserMedia|api\(/);
});
