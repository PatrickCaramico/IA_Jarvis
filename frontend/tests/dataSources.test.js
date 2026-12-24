// V9.6.3: páginas Fontes de dados e Memória (regras puras e o que as telas precisam ter)
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { CONSENT, byGroup, checkedText, sentence, stateOf } from "../src/utils/dataSources.js";
import { HIDDEN_TEXT, filterGroups, picked, showGroups, shownText } from "../src/utils/perfilVivo.js";

const src = (p) => readFileSync(new URL(`../src/${p}`, import.meta.url), "utf8");
const GRUPOS = [{ id: "g", rotulo: "Gostos", fatos: [
  { id: "1", texto: "Café sem açúcar", confirmado_em: "2026-12-01" }, { id: "2", texto: "Faz terapia", privada: true }, { id: "3", texto: "Treina 19h", vencida: true }] }];

test("estado desconhecido nunca vira respondendo", () => {
  assert.equal(stateOf({ estado: "ok" }).label, "RESPONDENDO");
  assert.equal(stateOf({ estado: "???" }).label, "SEM USO RECENTE");
  assert.equal(stateOf(undefined).label, "SEM USO RECENTE");
  assert.ok(stateOf({ estado: "fora" }).down);
});

test("última conferência em palavras", () => {
  const now = new Date(2026, 11, 23, 12, 0);
  assert.equal(checkedText("", now), "ainda não conferida");
  assert.equal(checkedText("2026-12-23T11:59:30", now), "conferida agora");
  assert.equal(checkedText("2026-12-23T11:20:00", now), "conferida há 40 min");
  assert.equal(checkedText("2026-12-23T11:00:00", now), "conferida há 1 hora");
  assert.equal(sentence("respondendo"), "Respondendo.");
});

test("agrupa na ordem em que chegam", () => {
  assert.deepEqual(byGroup([{ grupo: "Base", id: 1 }, { grupo: "Mundo", id: 2 }, { grupo: "Base", id: 3 }]).map((g) => [g.name, g.items.length]), [["Base", 2], ["Mundo", 1]]);
  assert.deepEqual(byGroup(null), []);
});

test("conectar explica o uso antes e oferece recusar", () => {
  for (const id of ["agenda", "spotify", "manual", "cerebro"]) assert.ok(CONSENT[id].length > 80, id);
  const tela = src("components/DataSourcesScreen.jsx");
  assert.match(tela, /Antes de conectar/);
  assert.match(tela, /AGORA NÃO/);
  assert.ok(tela.indexOf("Antes de conectar") < tela.indexOf("PERMITIR PELO GOOGLE"));
});

test("a privada fica coberta e a busca não a denuncia", () => {
  const f = GRUPOS[0].fatos[1];
  assert.equal(shownText(f, false), HIDDEN_TEXT);
  assert.equal(shownText(f, true), "Faz terapia");
  assert.deepEqual(filterGroups(GRUPOS, "terapia"), []);
  assert.equal(filterGroups(GRUPOS, "terapia", "", true)[0].fatos.length, 1);
});

test("filtros e prévia mostram o conjunto exato", () => {
  const ids = (s) => showGroups(GRUPOS, s).flatMap((g) => g.fatos).map((f) => f.id);
  assert.deepEqual([ids("todas"), ids("vencidas"), ids("privadas"), ids("confirmar")], [["1", "2", "3"], ["3"], ["2"], ["2", "3"]]);
  assert.deepEqual(picked(GRUPOS, ["3", "1", "sumiu"]).map((f) => f.id), ["1", "3"]);
  const tela = src("components/settings/PerfilSettings.jsx");
  assert.match(tela, /apagar-lote/);
  assert.doesNotMatch(tela, /onClick=\{\(\) => del\(/); // nenhum apagar direto, sem prévia
});

test("as duas páginas estão nas telas e no menu", () => {
  const telas = src("components/ScreensOverlay.jsx");
  assert.match(telas, /\["memory", "MEMÓRIA"\]/);
  assert.match(telas, /\["datasources", "FONTES DE DADOS"\]/);
  assert.match(src("App.jsx"), /section === "memoria"/);
});
