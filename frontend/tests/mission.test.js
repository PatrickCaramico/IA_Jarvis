// V9.6.2: lógica do cartão MISSÃO (node --test frontend/tests)
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  ACTION_LABELS, COMMANDS, HIDE_AFTER_MS, actionsFor, badgeOf, headline, isLive, mergeMission, progress, shouldHide,
  stepMark,
} from "../src/utils/mission.js";

const mission = (status, steps) => ({
  id: "m1", titulo: "Pronto para trabalhar", status,
  passos: steps.map(([st, perm], i) => ({ n: i + 1, titulo: `passo ${i + 1}`, status: st, permissao: perm })),
});

test("selo de cada passo pela permissão", () => {
  assert.deepEqual(badgeOf("read"), { icon: "🔵", label: "consulta" });
  assert.deepEqual(badgeOf("action"), { icon: "🟡", label: "ação" });
  assert.deepEqual(badgeOf("critical"), { icon: "🔴", label: "precisa de sim" });
  assert.equal(badgeOf("estranho").icon, "🟡");
});

test("marca do progresso de cada passo (✓ ⏳ ✕ e o número na fila)", () => {
  assert.equal(stepMark({ n: 1, status: "ok" }).mark, "✓");
  assert.equal(stepMark({ n: 2, status: "rodando" }).mark, "⏳");
  assert.equal(stepMark({ n: 2, status: "esperando_sim" }).tone, "ask");
  assert.equal(stepMark({ n: 3, status: "falhou" }).mark, "✕");
  assert.equal(stepMark({ n: 3, status: "interrompido" }).mark, "✕");
  assert.equal(stepMark({ n: 4, status: "pendente" }).mark, "4");
  assert.equal(stepMark({ n: 5 }).mark, "5");
});

test("progresso e título da situação", () => {
  const m = mission("rodando", [["ok", "read"], ["rodando", "action"], ["pendente", "critical"], ["pendente", "action"]]);
  assert.deepEqual(progress(m), { done: 1, total: 4, pct: 25, text: "1 de 4" });
  assert.equal(headline(m), "EM ANDAMENTO");
  assert.equal(headline({ status: "esperando_sim" }), "ESPERANDO SEU SIM");
  assert.equal(headline({ status: "falhou" }), "INTERROMPIDA");
  assert.deepEqual(progress(null), { done: 0, total: 0, pct: 0, text: "" });
});

test("botões: pausar/continuar e cancelar só enquanto a missão vive", () => {
  assert.deepEqual(actionsFor(mission("rodando", [])), ["pause", "cancel"]);
  assert.deepEqual(actionsFor(mission("esperando_sim", [])), ["pause", "cancel"]);
  assert.deepEqual(actionsFor(mission("pausada", [])), ["resume", "cancel"]);
  assert.deepEqual(actionsFor(mission("parada", [])), ["resume", "cancel"]);
  assert.deepEqual(actionsFor(mission("concluida", [])), []);
  assert.deepEqual(actionsFor(null), []);
  assert.equal(COMMANDS.cancel, "cancela a missão");
  assert.equal(COMMANDS.pause, "pausa a missão");
  assert.equal(ACTION_LABELS.pause, "PAUSAR");
});

test("missão terminada some depois de um tempo; viva nunca some", () => {
  const done = mission("concluida", [["ok", "read"]]);
  assert.equal(isLive(done), false);
  assert.equal(shouldHide(done, 1000, 1000 + HIDE_AFTER_MS - 1), false);
  assert.equal(shouldHide(done, 1000, 1000 + HIDE_AFTER_MS), true);
  assert.equal(shouldHide(mission("rodando", []), 1000, 10 ** 12), false);
  assert.equal(shouldHide(null, 0, 0), true);
});

test("eventos estranhos não quebram a tela e a missão nova substitui", () => {
  const cur = mission("rodando", [["ok", "read"]]);
  assert.equal(mergeMission(cur, null), cur);
  assert.equal(mergeMission(cur, { id: "x" }), cur);
  assert.equal(mergeMission(cur, { passos: [] }), cur);
  const many = { id: "m2", status: "rodando", passos: Array.from({ length: 20 }, (_, i) => ({ n: i + 1 })) };
  assert.equal(mergeMission(cur, many).passos.length, 12);
  assert.equal(mergeMission(cur, many).id, "m2");
});
