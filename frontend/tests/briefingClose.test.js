// V9.6.2: chips da pauta (fora do rosto, um a um, barra no ritmo da voz) e o "Balanço do dia" da tela final.
import { test } from "node:test";
import assert from "node:assert/strict";
import { daySummary, pautaChips, speechMs, summaryRow } from "../src/utils/briefingClose.js";

// O "boa noite" do print do usuário: dia limpo, chuva amanhã e nada de água
const TASKS_OK = { kind: "tasks", label: "TAREFAS · PENDENTES", title: "Tudo concluído", items: [], more: 0 };
const AGENDA_FREE = { kind: "agenda", label: "AGENDA · AMANHÃ", title: "Agenda livre", items: [], more: 0 };
const RAIN = { kind: "weather", label: "PANORAMA · CLIMA AMANHÃ", title: "São Paulo", minimum: 16.8, maximum: 21.4, rain_probability: 70 };
const WATER_ZERO = { kind: "water", label: "HIDRATAÇÃO · HOJE", title: "0,0 L de 2,0 L", percentage: 0, goal_reached: false };
const EVENING = [TASKS_OK, AGENDA_FREE, RAIN, WATER_ZERO];

test("speechMs: ritmo da voz com mínimo de 1,5 s", () => {
  assert.equal(speechMs(""), 1500);
  assert.equal(speechMs(undefined), 1500);
  assert.equal(speechMs("x".repeat(100)), 6000);
});

test("pautaChips: rótulos, ícones e estados (feito, agora, próximo)", () => {
  const chips = pautaChips(EVENING, 1, "Sua agenda está livre amanhã.");
  assert.deepEqual(chips.map((c) => c.label), ["Pendentes", "Agenda", "Clima amanhã", "Hidratação"]);
  assert.deepEqual(chips.map((c) => c.state), ["is-done", "is-now", "is-next", "is-next"]);
  assert.deepEqual(chips.map((c) => c.icon), ["☑", "▦", "☀", "◍"]);
  // só o chip da vez tem barra, com a duração da fala; fora da abertura ninguém espera para entrar
  assert.deepEqual(chips.map((c) => c.dur), [0, speechMs("Sua agenda está livre amanhã."), 0, 0]);
  assert.ok(chips.every((c) => c.delay === 0));
  // chaves estáveis entre os passos (o React não recria o chip, e a entrada não repete)
  assert.deepEqual(pautaChips(EVENING, 2, "").map((c) => c.key), chips.map((c) => c.key));
});

test("pautaChips: na abertura os chips chegam um a um ao longo da fala", () => {
  const opening = "Boa noite, Patrick. Hora do balanço de quarta-feira, 2 de dezembro. O dia está limpo.";
  const chips = pautaChips(EVENING, -1, opening);
  assert.ok(chips.every((c) => c.state === "is-next" && c.dur === 0));
  const delays = chips.map((c) => c.delay);
  assert.equal(delays[0], 300);
  for (let i = 1; i < delays.length; i += 1) assert.ok(delays[i] > delays[i - 1], "cada chip chega depois do anterior");
  // todos chegam antes de a abertura terminar
  assert.ok(delays[delays.length - 1] < speechMs(opening));
  // fala curta: intervalo mínimo de 160 ms; pauta longa com fala longa: no máximo 900 ms entre um e outro
  assert.equal(pautaChips([...EVENING, ...EVENING], -1, "")[1].delay - 300, 160);
  assert.equal(pautaChips([TASKS_OK, RAIN], -1, "x".repeat(400))[1].delay - 300, 900);
});

test("pautaChips: badge do cartão vence o ícone do tipo; entrada ruim vira lista vazia", () => {
  const chips = pautaChips([{ kind: "metrics", badge: "◷", label: "DESPERTADOR · AMANHÃ" }, null], 0, "");
  assert.equal(chips.length, 1);
  assert.equal(chips[0].icon, "◷");
  assert.deepEqual(pautaChips(undefined, 0, ""), []);
});

test("summaryRow: cada assunto em dia ou pedindo atenção", () => {
  assert.deepEqual(summaryRow(TASKS_OK), { kind: "tasks", icon: "☑", label: "Tarefas", value: "tudo concluído", state: "ok" });
  const pend = summaryRow({ kind: "tasks", items: [{ text: "a" }, { text: "b" }], more: 3 });
  assert.equal(pend.value, "5 pendentes");
  assert.equal(pend.state, "warn");
  assert.deepEqual(pend.action, { say: "minhas tarefas", label: "ver tarefas" });
  // o cartão da manhã traz o total pronto
  assert.equal(summaryRow({ kind: "tasks", items: [{ text: "a" }], total: 1 }).value, "1 pendente");

  assert.equal(summaryRow(AGENDA_FREE).value, "livre");
  assert.equal(summaryRow(AGENDA_FREE).label, "Agenda amanhã");
  const busy = summaryRow({ kind: "agenda", label: "AGENDA · HOJE", items: [{ time: "09:30" }, { time: "15:00" }], more: 0 });
  assert.equal(busy.label, "Agenda");
  assert.equal(busy.value, "2 compromissos · 09:30");
  assert.equal(busy.state, "info");

  const rain = summaryRow(RAIN);
  assert.equal(rain.label, "Clima amanhã");
  assert.equal(rain.value, "17° a 21° · chuva 70%");
  assert.equal(rain.state, "warn");
  const sun = summaryRow({ ...RAIN, rain_probability: 10 });
  assert.equal(sun.value, "17° a 21°");
  assert.equal(sun.state, "ok");
  assert.equal(summaryRow({ kind: "weather", label: "PANORAMA · CLIMA", temperature: 27 }).value, "27°");

  const water = summaryRow(WATER_ZERO);
  assert.equal(water.value, "0% da meta");
  assert.equal(water.action.say, "bebi um copo de água");
  assert.equal(summaryRow({ ...WATER_ZERO, percentage: 104, goal_reached: true }).value, "meta batida");

  assert.equal(summaryRow({ kind: "email", to_act: 5 }).value, "5 pedem ação");
  assert.equal(summaryRow({ kind: "email", to_act: 0 }).state, "ok");
  // saúde, despertador e afins só informam (rótulo pelo começo do label)
  assert.equal(summaryRow({ kind: "health", label: "SAÚDE · LEITURA DE DADOS", title: "Observações disponíveis" }).label, "Saúde");
  const alarm = summaryRow({ kind: "metrics", badge: "◷", label: "DESPERTADOR · AMANHÃ", title: "Alarme às 06:30" });
  assert.deepEqual([alarm.label, alarm.value, alarm.state, alarm.icon], ["Despertador amanhã", "Alarme às 06:30", "info", "◷"]);
  // notícia fica no Radar, não no balanço
  assert.equal(summaryRow({ kind: "news", title: "Tecnologia" }), null);
  assert.equal(summaryRow(null), null);
});

test("daySummary: o fechamento do print (2 pontos pedem atenção) e atalhos de voz", () => {
  const s = daySummary(EVENING, { mode: "evening" });
  assert.equal(s.total, 4);
  assert.equal(s.ok, 2);
  assert.equal(s.headline, "2 pontos pedem atenção");
  assert.deepEqual(s.actions.map((a) => a.say), ["bebi um copo de água", "me acorda"]);
});

test("daySummary: tudo em dia, despertador marcado e manhã sem 'me acorda'", () => {
  const water = { ...WATER_ZERO, percentage: 100, goal_reached: true };
  const alarm = { kind: "metrics", badge: "◷", label: "DESPERTADOR · AMANHÃ", title: "Alarme às 06:30" };
  const s = daySummary([TASKS_OK, AGENDA_FREE, alarm, water], { mode: "evening" });
  assert.equal(s.headline, "Tudo em dia");
  assert.equal(s.ok, s.total);
  assert.deepEqual(s.actions, []);
  // na manhã não oferece despertador; uma pendência só = singular
  const m = daySummary([{ kind: "tasks", items: [{ text: "a" }], total: 1 }], { mode: "morning" });
  assert.equal(m.headline, "1 ponto pede atenção");
  assert.deepEqual(m.actions.map((a) => a.say), ["minhas tarefas"]);
});

test("daySummary: sem assuntos (só notícias ou nada) não mostra balanço", () => {
  for (const cards of [[], undefined, [{ kind: "news", title: "DC" }]]) {
    const s = daySummary(cards, { mode: "evening" });
    assert.equal(s.total, 0);
    assert.equal(s.headline, "");
    assert.deepEqual(s.actions, []);
  }
});

// V9.6.2: o briefing pronto volta sozinho para a tela normal 15 s depois de o JARVIS parar de falar
test("autoCloseIn: 15 s só com o briefing pronto, o JARVIS calado e ninguém mexendo", async () => {
  const { autoCloseIn, BRIEFING_AUTO_CLOSE_MS } = await import("../src/utils/briefingClose.js");
  assert.equal(BRIEFING_AUTO_CLOSE_MS, 15000);
  assert.equal(autoCloseIn({ phase: "done", jarvisState: "idle", holding: false }), 15000);
  assert.equal(autoCloseIn({ phase: "done", jarvisState: "speaking", holding: false }), null);
  assert.equal(autoCloseIn({ phase: "done", jarvisState: "processing", holding: false }), null);
  assert.equal(autoCloseIn({ phase: "running", jarvisState: "idle", holding: false }), null);
  assert.equal(autoCloseIn({ phase: "done", jarvisState: "idle", holding: true }), null);
});
