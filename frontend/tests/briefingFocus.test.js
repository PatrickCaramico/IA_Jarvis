// V9.6.2: briefing no modelo do vídeo — cartão em foco, fileira dos já falados e a Leitura JARVIS no fim.
import { test } from "node:test";
import assert from "node:assert/strict";
import { focusModel, newsImage, newsLink, rowItemWidth, rowOffset, rowVisible, ROW_GAP } from "../src/utils/briefingFocus.js";
import { summaryRow } from "../src/utils/briefingClose.js";

const SLEEP = { kind: "metrics", label: "DESLIGADO", title: "5h01" };
const WEATHER = { kind: "weather", label: "PANORAMA · CLIMA", title: "Maragogi" };
const AGENDA = { kind: "agenda", label: "AGENDA · HOJE", title: "Agenda livre" };
const EMAIL = { kind: "email", label: "COMUNICAÇÕES · E-MAIL", title: "Pedem sua atenção" };
const INSIGHT = { kind: "insight", label: "LEITURA JARVIS", title: "Pagamento pendente", items: [] };
const PLAN = [SLEEP, WEATHER, AGENDA, EMAIL, INSIGHT];

test("focusModel: na abertura não há foco nem fileira", () => {
  const m = focusModel({ plan: PLAN, index: -1, current: null });
  assert.equal(m.opening, true);
  assert.equal(m.focus, null);
  assert.deepEqual(m.row, []);
  assert.equal(m.final, false);
});

test("focusModel: o assunto falado é o foco e os anteriores formam a fileira, na ordem", () => {
  const m = focusModel({ plan: PLAN, index: 3, current: EMAIL });
  assert.equal(m.focus, EMAIL);
  assert.deepEqual(m.row.map((r) => r.card), [SLEEP, WEATHER, AGENDA]);
  // só o último a descer do foco é o "fresco" (é ele que anima descendo)
  assert.deepEqual(m.row.map((r) => r.fresh), [false, false, true]);
  // a chave de cada cartão não muda quando a fileira cresce (o React não recria os que já estavam lá)
  const next = focusModel({ plan: PLAN, index: 4, current: INSIGHT });
  assert.deepEqual(next.row.slice(0, 3).map((r) => r.key), m.row.map((r) => r.key));
});

test("focusModel: a fileira guarda TODOS os já falados (antes eram só os 4 últimos)", () => {
  const plan = Array.from({ length: 12 }, (_, i) => ({ kind: "news", title: `T${i}` }));
  const m = focusModel({ plan, index: 10, current: plan[10] });
  assert.equal(m.row.length, 10);
});

test("focusModel: a Leitura JARVIS no fim marca o final (a fileira sai de cena)", () => {
  const m = focusModel({ plan: PLAN, index: 4, current: INSIGHT });
  assert.equal(m.final, true);
  assert.equal(m.focus.kind, "insight");
});

test("focusModel: sem plano, usa os cards já recebidos (o último é o atual)", () => {
  const m = focusModel({ cards: [WEATHER, AGENDA, EMAIL], index: 2, current: EMAIL });
  assert.deepEqual(m.row.map((r) => r.card), [WEATHER, AGENDA]);
  assert.equal(m.focus, EMAIL);
  assert.deepEqual(focusModel(null).row, []);
});

test("rowOffset: cabendo, a fileira fica centralizada", () => {
  // 3 cartões de 200 + 2 vãos de 10 = 620 numa área de 1000: sobram 380, metade de cada lado
  assert.equal(rowOffset({ count: 3, itemW: 200, gap: 10, viewW: 1000 }), 190);
  assert.equal(rowOffset({ count: 0, viewW: 1000 }), 0);
  assert.equal(rowOffset({ count: 3, viewW: 0 }), 0); // ainda sem medida
});

test("rowOffset: sem caber, desliza para a esquerda e o mais novo fica encostado à direita", () => {
  // 8 cartões = 8*200 + 7*10 = 1670 numa área de 1000: desliza 670
  assert.equal(rowOffset({ count: 8, itemW: 200, gap: 10, viewW: 1000 }), -670);
  // cada cartão novo desliza mais um cartão e um vão
  const a = rowOffset({ count: 8, itemW: 200, gap: ROW_GAP, viewW: 1000 });
  const b = rowOffset({ count: 9, itemW: 200, gap: ROW_GAP, viewW: 1000 });
  assert.equal(a - b, 200 + ROW_GAP);
});

test("rowVisible: quantos cabem à vista", () => {
  assert.equal(rowVisible({ count: 8, itemW: 200, gap: 10, viewW: 1000 }), 4);
  assert.equal(rowVisible({ count: 2, itemW: 200, gap: 10, viewW: 1000 }), 2);
  assert.equal(rowVisible({ count: 5, itemW: 150, gap: 10, viewW: 100 }), 1); // nunca zero
});

test("rowItemWidth: no celular (375 px) os cartões encolhem; no PC, 200 px", () => {
  const phone = rowItemWidth(351); // 375 menos as margens
  assert.ok(phone >= 128 && phone <= 160);
  assert.ok(rowVisible({ count: 6, itemW: phone, viewW: 351 }) >= 2); // ao menos 2 à vista no celular
  assert.equal(rowItemWidth(1200), 200);
  assert.equal(rowItemWidth(0), 200);
});

test("newsImage/newsLink: só http(s); o link direto da matéria vem primeiro", () => {
  assert.equal(newsImage({ image: "https://img.g1.com/a.jpg" }), "https://img.g1.com/a.jpg");
  assert.equal(newsImage({ image: "javascript:alert(1)" }), "");
  assert.equal(newsImage({ image: "https://a.com/x.jpg\" onerror=\"x" }), "");
  assert.equal(newsImage({}), "");
  assert.equal(newsLink({ article_url: "https://g1.globo.com/m", link: "https://news.google.com/x" }), "https://g1.globo.com/m");
  assert.equal(newsLink({ link: "https://news.google.com/x" }), "https://news.google.com/x");
  assert.equal(newsLink({ link: "data:text/html,x" }), "");
});

test("a Leitura JARVIS não entra no Balanço do dia (é uma análise, não um assunto)", () => {
  assert.equal(summaryRow(INSIGHT), null);
});
