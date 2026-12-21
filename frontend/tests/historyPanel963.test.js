// V9.6.3: aba 🕘 HISTÓRICO da Central de Agentes (camada de confiança, recurso 1)
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { LEVEL, RESULT, query, summary, undoId, when } from "../src/utils/historyPanel.js";

const items = [
  { id: "c", titulo: "desfazer: anotar", resultado: "sucesso", reversivel: false },
  { id: "b", titulo: "recusar", resultado: "falha", reversivel: false },
  { id: "a", titulo: "anotar na lista", resultado: "sucesso", reversivel: true, desfeito: false },
  { id: "z", titulo: "antiga", resultado: "sucesso", reversivel: true },
];

test("monta a busca com filtros", () => {
  assert.equal(query(), "/api/acoes");
  assert.equal(query({ q: " lista ", errors: true }), "/api/acoes?q=lista&erros=true");
  assert.equal(query({ reads: true, days: 7 }), "/api/acoes?leitura=true&dias=7");
});

test("só a última desfazível ganha o botão", () => {
  assert.equal(undoId(items), "a");
  assert.equal(undoId([{ id: "x", reversivel: true, desfeito: true }]), null);
  assert.equal(undoId([{ id: "x", reversivel: true, resultado: "falha" }]), null);
  assert.equal(undoId(null), null);
});

test("falha nunca aparece como sucesso e o resumo conta as falhas", () => {
  assert.notEqual(RESULT.falha.label, RESULT.sucesso.label);
  assert.equal(summary(items), "4 ações · 1 falhou");
  assert.equal(summary([]), "nada registrado com esses filtros");
  assert.equal(LEVEL.externa, "ação externa");
});

test("hora curta", () => {
  const now = new Date(2026, 11, 20, 21, 0);
  assert.equal(when(new Date(2026, 11, 20, 9, 5).toISOString(), now), "hoje 09:05");
  assert.equal(when(new Date(2026, 11, 19, 23, 30).toISOString(), now), "ontem 23:30");
  assert.equal(when(new Date(2026, 11, 2, 8, 0).toISOString(), now), "02/12 08:00");
});

test("a aba existe na Central de Agentes", () => {
  const hub = readFileSync(new URL("../src/components/AgentsHub.jsx", import.meta.url), "utf8");
  assert.match(hub, /HISTORY_TAB/);
  assert.match(hub, /<HistoryPanel api=\{api\} \/>/);
});
