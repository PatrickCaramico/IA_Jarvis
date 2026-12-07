// V9.6.2: aba 🩺 SAÚDE da Central de Agentes (textos montados de /api/health/report)
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  LEVELS, lastFall, loginMarks, loginNote, loginSummary, loginTitle, processLine, seconds, speedLine, speedTrend,
  stageBars, startupLine, startupStats, uptimeBar, uptimeLine,
} from "../src/utils/healthPanel.js";
import { groupSkills } from "../src/utils/skillsCatalog.js";

const logins = {
  total: 5, sozinho: 2, reserva: 1, falhou: 2, mediana_pronto_s: 54, pior_pronto_s: 60, pior_dia: "03/12",
  items: [
    { at: "a", dia: "01/12", hora: "06:25", status: "falhou", gatilho: null, motivo: "o Windows não abriu nenhum gatilho" },
    { at: "b", dia: "02/12", hora: "20:19", status: "falhou", gatilho: null, motivo: "o atalho estava desativado na inicialização do Windows" },
    { at: "c", dia: "03/12", hora: "21:03", status: "ok", gatilho: "atalho", pronto_s: 60, motivo: "" },
    { at: "d", dia: "05/12", hora: "08:28", status: "ok", gatilho: "atalho", pronto_s: 25, motivo: "" },
    { at: "e", dia: "07/12", hora: "19:59", status: "reserva", gatilho: "tarefa", chamado_s: 16, pronto_s: 54, motivo: "o atalho não ligou; quem ligou foi a tarefa agendada" },
  ],
};
logins.ultima = logins.items[4];

test("ligou com o Windows: marcas, resumo e a nota da falha mais recente", () => {
  assert.deepEqual(loginMarks(logins.items).map((m) => m.icon), ["❌", "❌", "✅", "✅", "⚠️"]);
  assert.equal(loginSummary(logins), "2 de 5 sozinho");
  assert.equal(loginSummary({ total: 0 }), "sem registro de entradas no Windows");
  assert.equal(loginNote(logins), "02/12: o atalho estava desativado na inicialização do Windows");
  assert.equal(loginNote({ items: [logins.items[4]] }), "07/12: o atalho não ligou; quem ligou foi a tarefa agendada");
  assert.equal(loginNote({ items: [logins.items[2]] }), "");
  assert.equal(loginTitle(logins.items[4]), "07/12 19:59: ligou pela reserva ou pela tarefa (tarefa agendada) · pronto em 54 s · o atalho não ligou; quem ligou foi a tarefa agendada");
});

test("última subida e tempos", () => {
  assert.equal(startupLine(logins), "login → pronto em 54 s (o Windows me chamou em 16 s)");
  assert.equal(startupLine({}), "sem a hora em que fiquei pronto");
  assert.equal(startupStats(logins), "mediana 54 s · pior 60 s (03/12)");
  assert.equal(seconds(1.8), "1,8 s");
  assert.equal(seconds(41), "41 s");
  assert.equal(seconds(130), "2 min");
  assert.equal(seconds(null), "—");
});

test("no ar: barra, quedas e motivo", () => {
  const noAr = { horas: 62.4, percentual: 99.5, quedas: 2, religadas: 3, ultima_queda: { dia: "06/12", hora: "22:00", motivo: "faltou memória no PC" } };
  assert.equal(uptimeLine(noAr), "99,5% · 62 h no ar · 2 quedas · 3 religadas");
  assert.equal(uptimeLine({ horas: 10, percentual: 100, quedas: 1, religadas: 0 }), "100,0% · 10 h no ar · 1 queda");
  assert.equal(uptimeBar(noAr), 99.5);
  assert.equal(uptimeBar({ percentual: null }), 0);
  assert.equal(lastFall(noAr), "última queda 06/12 22:00: faltou memória no PC");
  assert.equal(lastFall({}), "");
});

test("pedidos: mediana, o mais lento, tendência e etapas", () => {
  const pd = { semana: 9, mediana_semana_s: 1.6, mediana_anterior_s: 1, ficando_lento: true,
    mais_lento: { s: 9.4, motivo: "a IA" }, etapas_medias: { entender: 0.1, ia: 2.9, falar: 1 } };
  assert.equal(speedLine(pd), "mediana 1,6 s · mais lento hoje 9,4 s (a IA)");
  assert.equal(speedLine({ semana: 0 }), "sem pedidos medidos na semana");
  assert.equal(speedTrend(pd), "mais lento que a semana anterior (1 s)");
  assert.equal(speedTrend({ ficando_lento: false }), "");
  assert.deepEqual(stageBars(pd.etapas_medias).map((b) => [b.label, b.pct]), [["entender", 3], ["IA", 73], ["falar", 25]]);
  assert.deepEqual(stageBars({}), []);
  assert.equal(processLine({ mem_mb: 180, cpu: 2.5 }), "backend: 180 MB de memória · CPU 2,5%");
  assert.equal(processLine({}), "");
});

test("níveis e grupo da skill no catálogo", () => {
  assert.deepEqual(Object.keys(LEVELS), ["ok", "atencao", "problema"]);
  const g = groupSkills([{ name: "saude_do_jarvis", title: "ver a saúde do JARVIS", module: "skills.saude_do_jarvis", enabled: true }]);
  assert.equal(g[0].label, "Saúde do JARVIS");
  assert.equal(g[0].icon, "🩺");
});

test("a aba 🩺 SAÚDE está na Central de Agentes, no vidro e sem backdrop-filter próprio", () => {
  const hub = readFileSync(new URL("../src/components/AgentsHub.jsx", import.meta.url), "utf8");
  assert.match(hub, /HEALTH_TAB = "saude"/);
  assert.match(hub, /<HealthPanel api=\{api\}/);
  const panel = readFileSync(new URL("../src/components/HealthPanel.jsx", import.meta.url), "utf8");
  assert.match(panel, /VER REGISTROS/);
  assert.match(panel, /\/api\/health\/report\?registros=true/);
  const css = readFileSync(new URL("../src/saude.css", import.meta.url), "utf8");
  assert.match(css, /var\(--g-tint-strong/);
  assert.doesNotMatch(css, /backdrop-filters*:/);
  assert.match(css, /@media \(max-width: 640px\)/);
  const main = readFileSync(new URL("../src/main.jsx", import.meta.url), "utf8");
  assert.match(main, /import "\.\/saude\.css"/);
});
