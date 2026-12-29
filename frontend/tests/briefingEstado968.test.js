// V9.6.8: o briefing na central: começa vazio, enche, pausa, continua e só sai quando acabou.
import { test } from "node:test";
import assert from "node:assert/strict";
import { perdido, reduzBriefing as r, textoDaPausa } from "../src/utils/briefingEstado.js";

const ola = { type: "briefing_start", mode: "morning", title: "BRIEFING", opening: "BRIEFING", text: "Bom dia, senhor.", plan: [], total: 0, tabs: [], preparando: true };
const cheio = { ...ola, preparando: false, opening: "PANORAMA", total: 2, plan: [{ kind: "a" }, { kind: "b" }], tabs: [{ id: "a", label: "A" }] };
const passo = (index) => ({ type: "briefing_step", index, total: 2, tab: "a", card: { kind: "ab"[index] }, text: "x" });
const roda = (...evs) => evs.reduce(r, null);

test("aparece no pedido e se completa depois", () => {
  assert.equal(roda(ola).preparando, true);
  const b = roda(ola, cheio);
  assert.equal(b.preparando, false);
  assert.equal(b.plan.length, 2);
});

test("pausa e continua do mesmo assunto, sem repetir o cartão", () => {
  const p = roda(ola, cheio, passo(0), passo(1), { type: "briefing_pausado", em: 2, total: 2, sozinho: false });
  assert.deepEqual(p.pausado, { em: 2, total: 2, sozinho: false });
  assert.equal(p.phase, "running");
  const c = r(p, passo(1));
  assert.equal(c.pausado, null);
  assert.equal(c.cards.length, 2);
});

test("em espera não encerra; o fim encerra; pausa sem briefing não cria um", () => {
  const b = roda(ola, cheio, passo(0));
  assert.equal(r(b, { type: "state", state: "idle" }), b);
  assert.equal(r(b, { type: "briefing_fim" }), null);
  assert.equal(r(null, { type: "briefing_pausado", em: 1, total: 2 }), null);
});

test("só está perdido quem ficou parado sem pausa anunciada", () => {
  const b = roda(ola, cheio, passo(0));
  assert.equal(perdido(b, "idle"), true);
  assert.equal(perdido(b, "speaking"), false);
  assert.equal(perdido(r(b, { type: "briefing_pausado", em: 1, total: 2 }), "idle"), false);
  assert.equal(perdido(null, "idle"), false);
});

test("a pausa diz onde parou e se volta sozinha", () => {
  assert.equal(textoDaPausa({ em: 2, total: 5, sozinho: false }), "Briefing pausado em 2 de 5.");
  assert.match(textoDaPausa({ em: 2, total: 5, sozinho: true }), /Volto a ele/);
});
