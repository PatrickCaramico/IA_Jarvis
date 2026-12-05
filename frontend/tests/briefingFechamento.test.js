// V9.6.2: fechamento do dia no modelo "foco e fileira" (opção B escolhida pelo usuário).
import { test } from "node:test";
import assert from "node:assert/strict";
import { closeFocus, closeTile, daySummary } from "../src/utils/briefingClose.js";

// O "boa noite" do print do usuário: tarefas ok, agenda livre, chuva amanhã e nada de água
const TASKS_OK = { kind: "tasks", label: "TAREFAS · PENDENTES", title: "Tudo concluído", items: [], more: 0 };
const AGENDA_FREE = { kind: "agenda", label: "AGENDA · AMANHÃ", title: "Agenda livre", items: [], more: 0 };
const RAIN = { kind: "weather", label: "PANORAMA · CLIMA AMANHÃ", title: "São Paulo", minimum: 15.9, maximum: 20.3, rain_probability: 92 };
const WATER_ZERO = { kind: "water", label: "HIDRATAÇÃO · HOJE", title: "0,0 L de 2,0 L", percentage: 0, goal_reached: false };
const EVENING = [TASKS_OK, AGENDA_FREE, RAIN, WATER_ZERO];
const CLOSING = "Deixe o guarda-chuva separado para amanhã e descanse bem.";

test("closeFocus: a sugestão vira o título e a frase não repete os números dos cartões", () => {
  const f = closeFocus(daySummary(EVENING, { mode: "evening" }), { closing: CLOSING, mode: "evening" });
  assert.equal(f.kicker, "BOA NOITE · 2 DE 4 EM DIA");
  assert.equal(f.title, CLOSING);
  assert.equal(f.text, "Em dia: tarefas e agenda amanhã. Pedem atenção: clima amanhã e hidratação.");
  assert.deepEqual(f.actions.map((a) => a.say), ["bebi um copo de água", "me acorda"]);
  assert.equal(f.allOk, false);
  assert.doesNotMatch(f.text, /\d/); // os números ficam nos cartões da fileira
});

test("closeFocus: sem sugestão, o placar; tudo em dia", () => {
  const water = { ...WATER_ZERO, percentage: 100, goal_reached: true };
  const f = closeFocus(daySummary([TASKS_OK, AGENDA_FREE, water], { mode: "evening" }), { mode: "evening" });
  assert.equal(f.title, "Tudo em dia");
  assert.equal(f.text, "Tudo em dia: tarefas, agenda amanhã e hidratação.");
  assert.equal(f.allOk, true);
  assert.equal(closeFocus(daySummary([TASKS_OK]), {}).kicker, "SEU DIA · 1 DE 1 EM DIA");
});

test("closeFocus: um ponto só usa o singular", () => {
  const f = closeFocus(daySummary([TASKS_OK, WATER_ZERO], { mode: "evening" }), { mode: "evening" });
  assert.equal(f.text, "Em dia: tarefas. Pede atenção: hidratação.");
  assert.equal(f.title, "1 ponto pede atenção");
});

test("closeTile: selo, título e detalhe de cada assunto", () => {
  assert.deepEqual(
    [TASKS_OK, AGENDA_FREE, RAIN, WATER_ZERO].map((c) => {
      const t = closeTile(c);
      return [t.stamp, t.title, t.detail];
    }),
    [
      ["EM DIA", "Tudo concluído", "lista limpa para amanhã"],
      ["EM DIA", "Agenda livre", "nenhum compromisso"],
      ["ATENÇÃO", "☂ 20° · chuva 92%", "São Paulo · mín. 16°"],
      ["ATENÇÃO", "0,0 L de 2,0 L", "0% da meta"],
    ],
  );
  assert.equal(closeTile(WATER_ZERO).meter, 0);
  assert.equal(closeTile(RAIN).meter, null);
});

test("closeTile: com itens, conta e mostra o primeiro; informativo sem selo; notícia fica de fora", () => {
  const agenda = { ...AGENDA_FREE, items: [{ time: "09:30", title: "Reunião com o time" }], more: 1 };
  assert.deepEqual([closeTile(agenda).title, closeTile(agenda).detail, closeTile(agenda).stamp], ["2 compromissos", "09:30 · Reunião com o time", ""]);
  const tasks = { ...TASKS_OK, items: [{ text: "Pagar a luz" }], more: 2 };
  assert.deepEqual([closeTile(tasks).title, closeTile(tasks).detail, closeTile(tasks).stamp], ["3 pendentes", "Pagar a luz", "ATENÇÃO"]);
  const sunny = { ...RAIN, rain_probability: 10, description: "céu limpo" };
  assert.equal(closeTile(sunny).title, "20° · céu limpo");
  assert.equal(closeTile({ kind: "news", title: "Marvel" }), null);
  assert.equal(closeTile({ kind: "insight", title: "x" }), null);
});
