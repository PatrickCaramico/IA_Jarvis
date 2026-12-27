import assert from "node:assert/strict";
import test from "node:test";
import { commandRow, pcState, pillText, sessionLine } from "../src/utils/cloudStatus.js";

test("estado do PC pela nuvem: ligado, sem sinal (sem afirmar que está desligado) ou nunca visto", () => {
  assert.equal(pcState({ agora: "2026-11-13 15:11", sincronizado_em: "2026-11-13 15:09" }).texto, "PC ligado. Última sincronização: 15:09.");
  assert.equal(pcState({ agora: "2026-11-14 00:01", sincronizado_em: "2026-11-13 23:59" }).estado, "ligado");
  assert.equal(pcState({ agora: "2026-11-13 15:13", sincronizado_em: "2026-11-13 15:09" }).estado, "ligado"); // modo leve: a cada 3 min
  const fora = pcState({ agora: "2026-11-14 18:00", sincronizado_em: "2026-11-13 15:09" });
  assert.equal(fora.curto, "PC sem sinal desde 13/11 15:09");
  assert.match(fora.texto, /desligado, suspenso ou sem internet.*desatualizados/);
  assert.equal(pcState({ agora: "2026-11-13 15:11" }).estado, "nunca");
  assert.equal(pcState(null).estado, "nunca");
});

test("aviso do topo: falha primeiro, depois o que espera, depois o PC", () => {
  const pc = { agora: "2026-11-13 15:11", sincronizado_em: "2026-11-13 15:09" };
  assert.deepEqual(pillText({ ...pc, falhas: 1, pendentes: 3 }), { tom: "falha", texto: "NUVEM · 1 comando falhou" });
  assert.equal(pillText({ ...pc, falhas: 2 }).texto, "NUVEM · 2 comandos falharam");
  assert.equal(pillText({ ...pc, pendentes: 3 }).texto, "NUVEM · 3 esperando o PC");
  assert.equal(pillText(pc).tom, "ok");
});

test("linha do comando e validade da sessão", () => {
  const l = commandRow({ texto: "Água: 300 ml", estado: "falhou", at: "2026-11-13 09:38", motivo: "Era de outro dia." }, "2026-11-13 10:00");
  assert.deepEqual([l.rotulo, l.detalhe], ["Falhou", "pedido 09:38 · Era de outro dia."]);
  assert.equal(commandRow({ estado: "pendente" }).rotulo, "Esperando o PC");
  assert.match(sessionLine(1800000000), /vale até \d{2}\/\d{2}\/2027/);
  assert.equal(sessionLine(0), "");
});
