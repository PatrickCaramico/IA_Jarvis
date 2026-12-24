import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = (f) => readFileSync(new URL(`../src/${f}`, import.meta.url), "utf8");
// só a parte sem React (o arquivo importa o React e o endereço do backend)
const corpo = src("utils/lite.js").match(/const donos = new Map\(\);[\s\S]*?\n\}/)[0].replace("export ", "");
const raizFalsa = () => {
  const tem = new Set();
  return { tem, classList: { toggle: (c, liga) => (liga ? tem.add(c) : tem.delete(c)) } };
};

test("V9.6.3: as classes do modo leve saem quando ninguém mais cuida delas", () => {
  const porClasses = new Function("document", `${corpo}; return porClasses;`)({});
  const raiz = raizFalsa();
  const [central, desk] = [{}, {}];
  porClasses(central, { lite: true, parado: true }, raiz);
  porClasses(desk, { lite: true, parado: true }, raiz);
  porClasses(desk, null, raiz); // fechou o Desk: a central continua leve
  assert.deepEqual([...raiz.tem].sort(), ["is-leve", "is-lite"]);
  porClasses(central, null, raiz); // perdeu o backend: ninguém sabe se o PC está leve
  assert.equal(raiz.tem.size, 0);
});

test("V9.6.3: perder o backend solta o modo leve, e o canvas obedece com a tela aberta", () => {
  assert.match(src("App.jsx"), /if \(!connected\) esquecerPc\(\);/);
  assert.match(src("components/IslandApp.jsx"), /st\?\.offline \? esquecerPc\(\)/);
  assert.match(src("components/HoloStage.jsx"), /if \(leve \|\| calmScreen\(\)\) return undefined;[\s\S]*?\}, \[leve\]\);/);
  const orbe = src("components/TangleOrb.jsx");
  assert.match(orbe, /const reduce = leve \|\|/);
  assert.match(orbe, /leve && tone, leve && cor\]/); // a cor escolhida em REATOR redesenha o orbe parado
  assert.match(orbe, /fit\(\); if \(reduce\) raf = requestAnimationFrame\(draw\)/); // mudar o tamanho apaga o canvas
});
