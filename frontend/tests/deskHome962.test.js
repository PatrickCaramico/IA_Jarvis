import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  CHAT_SUGGESTIONS, MIC_CHIP, SHORTCUT_SECTIONS, daySummary, homeDate, initialSection, lastReply, micChip, pendingTasks, updateRow, weatherBrief,
} from "../src/utils/deskHome.js";

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");

test("V9.6.2: o painel não reabre nos atalhos de configuração (voltava para o cartão sozinho da Proteção com rosto)", () => {
  const known = ["inicio", "conversa", "tarefas", "personalizar", "voz", "celular", "rosto"];
  assert.equal(initialSection("rosto", known), "inicio");
  assert.equal(initialSection("voz", known), "inicio");
  assert.equal(initialSection("celular", known), "inicio");
  assert.equal(initialSection("tarefas", known), "tarefas");
  assert.equal(initialSection("personalizar", known), "personalizar");
  assert.equal(initialSection("", known), "inicio");
  assert.equal(initialSection(null, known), "inicio");
  assert.equal(initialSection("secao-que-sumiu", known), "inicio");
  assert.deepEqual(SHORTCUT_SECTIONS, ["voz", "celular", "rosto"]);
});

test("V9.6.2: data e frase do dia", () => {
  assert.equal(homeDate(new Date(2026, 11, 8, 11)), "terça-feira, 8 de dezembro");
  assert.equal(homeDate(new Date(2026, 0, 4)), "domingo, 4 de janeiro");
  const agenda = [{ label: "Hoje 19:00" }, { label: "Hoje 21:00" }, { label: "Amanhã 08:00" }];
  assert.equal(daySummary({ agenda, tasksPending: 2, habits: { feitos_hoje: 1, total: 3 } }), "2 compromissos hoje · 2 tarefas pendentes · hábitos 1/3");
  assert.equal(daySummary({ agenda: [{ label: "Hoje 10:00" }], tasksPending: 1 }), "1 compromisso hoje · 1 tarefa pendente");
  assert.equal(daySummary({ agenda: [{ label: "Amanhã 08:00" }] }), "Dia livre por enquanto. Peça o que precisar.");
  assert.equal(daySummary(), "Dia livre por enquanto. Peça o que precisar.");
});

test("V9.6.2: clima em uma linha (e nada quando o PC não respondeu)", () => {
  const noon = new Date(2026, 11, 8, 12);
  const w = weatherBrief({ place: "São Paulo", temperature: 24, description: "parcialmente nublado", maximum: 27, minimum: 18, rain_probability: 40, code: 2 }, noon);
  assert.deepEqual(w, { icon: "⛅", temp: "24°", text: "Parcialmente nublado", detail: "27° / 18° · chuva 40%", place: "São Paulo" });
  assert.equal(weatherBrief({ temperature: 30, code: 0, maximum: 31, minimum: 22, rain_probability: 10 }, noon).detail, "31° / 22°");
  assert.equal(weatherBrief({ temperature: 18, code: 61 }, noon).icon, "🌧");
  assert.equal(weatherBrief(null), null);
  assert.equal(weatherBrief({}), null);
});

test("V9.6.2: tarefas pendentes", () => {
  const tasks = { tasks: [{ titulo: "a", concluida: false }, { titulo: "b", concluida: true }, { titulo: "c" }, { titulo: "d" }, { titulo: "e" }] };
  const p = pendingTasks(tasks);
  assert.equal(p.total, 4);
  assert.deepEqual(p.items.map((t) => t.titulo), ["a", "c", "d"]);
  assert.equal(pendingTasks(null).total, 0);
});

test("V9.6.2: chip do microfone segue o modo salvo (mesma regra das Configurações → Voz)", () => {
  assert.equal(micChip({ mic_mode: "palavra" }).label, "Ouvindo só “Jarvis”");
  assert.equal(micChip({ mic_mode: "botao" }).mode, "botao");
  assert.equal(micChip({ mic_push_to_talk: false }).mode, "sempre");
  assert.equal(micChip(null).mode, "palavra");
  assert.deepEqual(Object.keys(MIC_CHIP), ["palavra", "botao", "sempre"]);
});

test("V9.6.2: pergunta rápida mostra a última resposta, e nada enquanto espera", () => {
  assert.deepEqual(lastReply([{ role: "user", text: "oi" }, { role: "jarvis", text: "Olá, senhor." }]), { text: "Olá, senhor.", error: false });
  assert.deepEqual(lastReply([{ role: "user", text: "x" }, { role: "error", text: "Sem rede." }]), { text: "Sem rede.", error: true });
  assert.equal(lastReply([{ role: "jarvis", text: "antiga" }, { role: "user", text: "nova pergunta" }]), null);
  assert.equal(lastReply([]), null);
  assert.equal(lastReply(undefined), null);
  assert.ok(CHAT_SUGGESTIONS.length >= 3 && CHAT_SUGGESTIONS.every(([ico, t]) => ico && t.length > 5));
});

test("V9.6.2: o Início e o painel usam o resumo do dia, sem backdrop-filter nas superfícies novas", () => {
  const app = read("../src/components/DeskApp.jsx");
  for (const s of ["initialSection(", "dk-today", "/api/agenda/next", "/api/weather", "micModePatch(", "<QuickAsk", "scrollIntoView", "CHAT_SUGGESTIONS"]) {
    assert.ok(app.includes(s), `DeskApp sem ${s}`);
  }
  const css = read("../src/desk.css");
  const block = css.slice(css.indexOf("/* V9.6.2: Início com o resumo do dia")).replace(/\/\*[\s\S]*?\*\//g, ""); // sem os comentários
  assert.ok(block.length > 100, "bloco V9.6.2 do desk.css");
  assert.ok(!/backdrop-filter/.test(block), "superfície fixa não leva backdrop-filter");
  assert.ok(/var\(--g-/.test(block), "superfícies novas usam o vidro --g-*");
  // animações só com transform/opacity
  for (const m of block.matchAll(/@keyframes [\w-]+ \{([^@]*?)\}\s*\n/g)) assert.ok(!/(width|height|top|left|margin)\s*:/.test(m[1]), m[0]);
});

test("V9.6.2: botão de atualizar no Início: confere, atualiza e reinicia", () => {
  assert.deepEqual(updateRow({ phase: "available", count: 3 }), { text: "Versão nova · 3 mudanças.", button: "⬆ Atualizar agora", busy: false, main: true });
  assert.equal(updateRow({ phase: "available", count: 1, latest: "9.7.0" }).text, "Versão nova 9.7.0 · 1 mudança.");
  assert.equal(updateRow({ phase: "latest" }).text, "✓ Você está na versão mais nova.");
  assert.equal(updateRow({ phase: "checking" }).busy, true);
  assert.equal(updateRow({ phase: "updating" }).busy, true);
  assert.equal(updateRow({ phase: "restarting" }).busy, true);
  assert.equal(updateRow({ phase: "error", message: "Sem git." }).text, "Sem git.");
  assert.equal(updateRow({ phase: "error" }).error, true);
  assert.equal(updateRow().button, "🔄 Verificar");
  const app = read("../src/components/DeskApp.jsx");
  assert.ok(app.includes("<UpdateRow") && app.includes('"/api/system/update"') && app.includes("boot_id"), "Início com o botão de atualizar");
});
