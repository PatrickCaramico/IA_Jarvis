// V9.6.1: Radar de notícias da tela final do briefing (agrupamento por tema, hora e colunas do "Seu dia").
import { test } from "node:test";
import assert from "node:assert/strict";
import { dayColumns, newsGroups, splitCards, timeAgo } from "../src/utils/newsRadar.js";

const NOW = new Date("2026-12-01T10:00:00Z").getTime();
const ago = (min) => new Date(NOW - min * 60000).toISOString();

test("timeAgo: agora, minutos, horas, dias e data ruim", () => {
  assert.equal(timeAgo(ago(2), NOW), "AGORA");
  assert.equal(timeAgo(ago(15), NOW), "HÁ 15 MIN");
  assert.equal(timeAgo(ago(120), NOW), "HÁ 2 H");
  assert.equal(timeAgo(ago(60 * 50), NOW), "HÁ 2 D");
  assert.equal(timeAgo("", NOW), "");
  assert.equal(timeAgo("não é data", NOW), "");
  assert.equal(timeAgo(new Date(NOW + 60000).toISOString(), NOW), "AGORA"); // relógio adiantado não dá negativo
});

test("splitCards separa notícias do resto, na ordem", () => {
  const cards = [{ kind: "weather" }, { kind: "news", title: "A" }, null, { kind: "agenda" }, { kind: "news", title: "B" }];
  const { day, news } = splitCards(cards);
  assert.deepEqual(day.map((c) => c.kind), ["weather", "agenda"]);
  assert.deepEqual(news.map((c) => c.title), ["A", "B"]);
  assert.deepEqual(splitCards(undefined), { day: [], news: [] });
});

test("newsGroups: manchete única e lista viram itens com fonte, hora e link", () => {
  const groups = newsGroups([
    { kind: "news", title: "Tecnologia", headline: "Chips novos", source: "Tecmundo", link: "https://t", published: ago(30) },
    { kind: "news", title: "Marvel", published: ago(240), items: [
      { title: "Primeira", source: "CinePOP", link: "https://a", published: ago(60) },
      { title: "Segunda", source: "Omelete" },
    ] },
  ], NOW);
  assert.equal(groups.length, 2);
  assert.deepEqual(groups[0], {
    key: "news:Tecnologia", topic: "Tecnologia", card: groups[0].card,
    items: [{ title: "Chips novos", source: "Tecmundo", when: "HÁ 30 MIN", link: "https://t" }],
  });
  assert.equal(groups[1].items[0].when, "HÁ 1 H");
  assert.equal(groups[1].items[1].when, ""); // sem data própria e não é a primeira: sem hora inventada
  assert.equal(groups[1].items[1].link, "");
});

test("newsGroups junta tema repetido, tira manchete repetida e ignora tema vazio", () => {
  const groups = newsGroups([
    { kind: "news", title: "IA", headline: "Modelo novo lançado", source: "g1" },
    { kind: "news", title: "IA", headline: "Modelo  NOVO lançado", source: "Folha" },
    { kind: "news", title: "IA", headline: "Outra notícia", source: "UOL" },
    { kind: "news", title: "Vazio", items: [] },
    { kind: "weather", title: "São Paulo" },
  ], NOW);
  assert.equal(groups.length, 1);
  assert.deepEqual(groups[0].items.map((i) => i.title), ["Modelo novo lançado", "Outra notícia"]);
  assert.equal(groups[0].key, "news:IA"); // mesma chave do GERENCIAR (esconder o tema)
});

test("primeira manchete sem data usa a do cartão", () => {
  const [g] = newsGroups([{ kind: "news", title: "DC", published: ago(180), items: [{ title: "Uma" }, { title: "Duas" }] }], NOW);
  assert.deepEqual(g.items.map((i) => i.when), ["HÁ 3 H", ""]);
});

test("dayColumns nunca deixa cartão sozinho na última fileira", () => {
  assert.equal(dayColumns(0), 1);
  assert.equal(dayColumns(1), 1);
  assert.equal(dayColumns(3), 3);
  assert.equal(dayColumns(4), 2);
  assert.equal(dayColumns(5), 3);
  assert.equal(dayColumns(6), 3);
  for (let n = 2; n <= 12; n += 1) {
    const cols = dayColumns(n);
    if (n % 2 === 1 && n % 3 === 1) continue; // 7, 13...: nem 2 nem 3 colunas evitam
    assert.ok(cols <= 3 && (cols === 1 || n % cols !== 1), `${n} cartões em ${cols} colunas deixa 1 sozinho`);
  }
});
