import test from "node:test";
import assert from "node:assert/strict";
import { lista, normalize, texto, trocar } from "../src/utils/modoGamer.js";

test("sem nada salvo, vem o preset combinado: duas guias e o Spotify só aberto", () => {
  const e = normalize(undefined);
  assert.equal(e.ativo, false);
  assert.equal(e.guias.length, 2);
  assert.equal(e.spotify, "aberto");
});

test("a lista digitada perde linhas vazias e volta igual", () => {
  assert.deepEqual(lista(" youtube.com \n\n twitch.tv\n"), ["youtube.com", "twitch.tv"]);
  assert.equal(texto(["a", "b"]), "a\nb");
});

test("ligar e desligar um tipo de aviso", () => {
  assert.deepEqual(trocar(["timer"], "vigia"), ["timer", "vigia"]);
  assert.deepEqual(trocar(["timer", "vigia"], "timer"), ["vigia"]);
});
