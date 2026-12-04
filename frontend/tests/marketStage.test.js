// V9.6.2: palco do mercado: a esquerda, o destaque da coluna e o gráfico trocam juntos com a fala.
import { test } from "node:test";
import assert from "node:assert/strict";
import { AUTO_DWELL_MS, autoIndex, chartPoints, reduceMarket, stageView, trend } from "../src/utils/marketStage.js";

const ITEMS = [
  { key: "ibov", ok: true, tag: "BOLSA", name: "Ibovespa", value: "176.573", series: [1, 2, 3], keys: ["ibov"] },
  { key: "dolar", ok: false, tag: "CÂMBIO", name: "Dólar", value: "", series: [], keys: ["dolar"] },
  { key: "exterior", ok: true, tag: "EXTERIOR", name: "S&P 500 · Nasdaq", value: "7.297,49", series: [], keys: ["sp500", "nasdaq"] },
  { key: "btc", ok: true, tag: "CRIPTO", name: "Bitcoin", value: "R$ 300.592", series: [], keys: ["btc"] },
];
const COLUMN = [{ key: "ibov" }, { key: "sp500" }, { key: "nasdaq" }, { key: "btc" }];
const start = (extra = {}) => ({ type: "market_stage", phase: "start", id: "a1", mode: "narrate", title: "Panorama",
  has_intro: true, items: ITEMS, column: COLUMN, series: [5, 4, 6], ...extra });
const step = (index, id = "a1") => ({ type: "market_stage", phase: "step", id, index });

test("abre no painel Panorama e só mostra os itens com dado", () => {
  const s = reduceMarket(null, start());
  const v = stageView(s);
  assert.equal(v.intro, true);
  assert.equal(v.item, null);
  assert.equal(v.keys.size, 0);
  assert.deepEqual(v.series, [5, 4, 6]); // o gráfico do Ibovespa atrás do orbe desde o começo
  assert.deepEqual(s.items.map((it) => it.key), ["ibov", "exterior", "btc"]);
});

test("cada passo troca a esquerda e o destaque da direita juntos", () => {
  let s = reduceMarket(null, start());
  s = reduceMarket(s, step(-1));
  assert.equal(stageView(s).intro, true);
  s = reduceMarket(s, step(0));
  let v = stageView(s);
  assert.equal(v.item.name, "Ibovespa");
  assert.deepEqual([...v.keys], ["ibov"]);
  assert.deepEqual(v.series, [1, 2, 3]);
  // o dólar ficou sem dado: a fala diz "não consegui", a tela fica no último item com dado
  s = reduceMarket(s, step(1));
  assert.equal(stageView(s).item.name, "Ibovespa");
  s = reduceMarket(s, step(2));
  v = stageView(s);
  assert.equal(v.item.name, "S&P 500 · Nasdaq");
  assert.deepEqual([...v.keys], ["sp500", "nasdaq"]); // os dois acesos na coluna
  assert.deepEqual(v.series, [5, 4, 6]); // item sem série: volta ao gráfico do Ibovespa
  s = reduceMarket(s, step(3));
  assert.deepEqual([...stageView(s).keys], ["btc"]);
});

test("fim fecha o palco; evento de palco antigo é ignorado", () => {
  let s = reduceMarket(null, start());
  s = reduceMarket(s, step(0));
  const other = reduceMarket(s, { type: "market_stage", phase: "end", id: "velho" });
  assert.equal(other, s);
  assert.equal(reduceMarket(s, step(3, "velho")), s);
  s = reduceMarket(s, { type: "market_stage", phase: "end", id: "a1" });
  assert.equal(stageView(s).closing, true);
  assert.equal(reduceMarket(s, { type: "market_stage", phase: "clear", id: "a1" }), null);
});

test("sem abertura começa direto no item; sem item com dado não abre", () => {
  const s = reduceMarket(null, start({ has_intro: false, items: [ITEMS[3]] }));
  assert.equal(stageView(s).item.name, "Bitcoin");
  assert.equal(reduceMarket(null, start({ items: [ITEMS[1]] })), null);
});

test("modo auto (a IA fala): passa sozinho e fecha quando a fala acaba", () => {
  let s = reduceMarket(null, start({ mode: "auto", has_intro: false }));
  s = reduceMarket(s, { type: "state", state: "idle" });
  assert.equal(s.phase, "live"); // ainda não falou: o "em espera" de antes não fecha
  s = reduceMarket(s, { type: "state", state: "speaking" });
  assert.equal(stageView(s, s.startedAt + 10).item.name, "Ibovespa");
  assert.equal(stageView(s, s.startedAt + AUTO_DWELL_MS + 10).item.name, "S&P 500 · Nasdaq");
  s = reduceMarket(s, { type: "state", state: "idle" });
  assert.equal(s.phase, "closing");
  assert.equal(autoIndex(10 * AUTO_DWELL_MS, 3), 2);
  assert.equal(autoIndex(0, 0), -1);
});

test("modo narrado não fecha no 'em espera' (só no fim da narração)", () => {
  let s = reduceMarket(null, start());
  s = reduceMarket(s, { type: "state", state: "speaking" });
  s = reduceMarket(s, { type: "state", state: "idle" });
  assert.equal(s.phase, "live");
});

test("linha do gráfico e cor da variação", () => {
  assert.equal(chartPoints([1]), "");
  const pts = chartPoints([10, 20, 10], 100, 100, 0).split(" ");
  assert.deepEqual(pts, ["0.0,100.0", "50.0,0.0", "100.0,100.0"]);
  assert.equal(chartPoints([3, 3, 3], 10, 10, 0), "0.0,10.0 5.0,10.0 10.0,10.0");
  assert.equal(trend(1.6), "up");
  assert.equal(trend(-0.13), "down");
  assert.equal(trend(0.001), "flat");
  assert.equal(trend(null), "flat");
});
