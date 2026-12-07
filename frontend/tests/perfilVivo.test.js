// V9.6.2: tela "O que eu sei de você" (perfil vivo) nas Configurações (node --test frontend/tests)
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  confidenceLabel, countFacts, filterGroups, fmtDate, originText, pendingStatus, saidWhen, validateFact,
} from "../src/utils/perfilVivo.js";

const groups = [
  { id: "gostos", rotulo: "Gostos", icone: "☕", fatos: [
    { id: "f1", texto: "Gosta de café sem açúcar", categoria: "gostos", confianca: 1, confirmado_em: "2026-12-07",
      origem: { como: "dito", data: "2026-12-07T10:00:00", frase: "anota que eu gosto de café sem açúcar" } },
    { id: "f2", texto: "Adora pizza de calabresa", categoria: "gostos", confianca: 0.7, confirmado_em: null,
      origem: { como: "conversa", data: "2026-12-05T20:00:00", frase: "hoje vai ter pizza de calabresa, adoro" } },
  ] },
  { id: "pessoas", rotulo: "Pessoas", icone: "👥", fatos: [
    { id: "f3", texto: "A mãe se chama Ana", categoria: "pessoas", confianca: 0.4, origem: { como: "memoria", data: "" } },
  ] },
];

test("busca sem acento, por categoria e pelo nome da categoria", () => {
  assert.deepEqual(filterGroups(groups, "cafe").map((g) => g.fatos.map((f) => f.id)), [["f1"]]);
  assert.deepEqual(filterGroups(groups, "MAE ana").map((g) => g.id), ["pessoas"]);
  assert.deepEqual(filterGroups(groups, "pessoas").map((g) => g.id), ["pessoas"]);
  assert.deepEqual(filterGroups(groups, "", "gostos").map((g) => g.id), ["gostos"]);
  assert.deepEqual(filterGroups(groups, "xadrez"), []);
  assert.equal(countFacts(groups), 3);
  assert.equal(countFacts(filterGroups(groups, "pizza")), 1);
  assert.equal(countFacts(null), 0);
});

test("origem e confiança de cada fato", () => {
  assert.equal(originText(groups[0].fatos[0]), "o senhor pediu para anotar em 07/12/2026: “anota que eu gosto de café sem açúcar”");
  assert.equal(originText(groups[0].fatos[1]), "aprendi numa conversa em 05/12/2026: “hoje vai ter pizza de calabresa, adoro”");
  assert.equal(originText(groups[1].fatos[0]), "aprendido antes da versão 9.6.2");
  assert.equal(originText({ origem: { como: "tela", data: "2026-12-01T08:00:00" } }), "escrito nesta tela em 01/12/2026");
  assert.deepEqual(confidenceLabel(groups[0].fatos[0]), { text: "confirmado em 07/12/2026", tone: "ok" });
  assert.deepEqual(confidenceLabel(groups[0].fatos[1]), { text: "provável", tone: "mid" });
  assert.deepEqual(confidenceLabel(groups[1].fatos[0]), { text: "incerto", tone: "low" });
  assert.deepEqual(confidenceLabel({ confianca: 0.9 }), { text: "quase certo", tone: "high" });
  assert.equal(fmtDate("lixo"), "");
});

test("nada de senha ou documento, nem texto vazio", () => {
  assert.equal(validateFact("Gosta de chá"), "");
  assert.match(validateFact("ok"), /pelo menos 4 letras/);
  assert.match(validateFact("Minha senha do banco é 1234"), /cofre/);
  assert.match(validateFact("O CPF é 123"), /cofre/);
  assert.match(validateFact("x".repeat(201)), /longo demais/);
});

test("pendências: quando foi dito e a situação", () => {
  const now = new Date(2026, 11, 7, 15, 0);
  assert.equal(saidWhen("2026-12-07T09:00:00", now), "hoje");
  assert.equal(saidWhen("2026-12-06T09:00:00", now), "ontem");
  assert.equal(saidWhen("2026-12-04T09:00:00", now), "há 3 dias");
  assert.equal(saidWhen("2026-11-29T09:00:00", now), "na semana passada");
  assert.equal(saidWhen("2026-11-16T09:00:00", now), "há 3 semanas");
  assert.equal(pendingStatus({ status: "oferecida" }), "ofereci na hora");
});

test("a aba existe nas Configurações e a tela tem editar, apagar, não guardar mais e busca", () => {
  const panel = readFileSync(new URL("../src/components/SettingsPanel.jsx", import.meta.url), "utf8");
  assert.match(panel, /\["perfil", "O que sei de você", "🧠"\]/);
  assert.match(panel, /tab === "perfil" && <PerfilSettings api=\{api\} \/>/);
  const screen = readFileSync(new URL("../src/components/settings/PerfilSettings.jsx", import.meta.url), "utf8");
  for (const needle of ["EDITAR", "APAGAR", "NÃO GUARDAR MAIS ISSO", "type=\"search\"", "/api/perfil", "/bloquear",
    "/confirmar", "/api/perfil/sugestoes", "LIBERAR"]) {
    assert.ok(screen.includes(needle), needle);
  }
});
