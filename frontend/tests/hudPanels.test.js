// V9.6.2: coluna direita da central — blocos recolhíveis e reordenáveis, salvos no aparelho
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  BLOCKS, KEY, blockState, defaultLayout, isDefault, loadLayout, moveBlock, normalize, saveLayout, toggleBlock,
} from "../src/utils/hudPanels.js";

function memory() {
  const data = {};
  return { getItem: (k) => data[k] ?? null, setItem: (k, v) => { data[k] = String(v); }, removeItem: (k) => { delete data[k]; } };
}

test("ordem padrão: clima, música, missões, conversa, compras, tudo aberto", () => {
  assert.deepEqual(defaultLayout().order, ["clima", "musica", "missoes", "conversa", "compras"]);
  assert.equal(BLOCKS.length, 5);
  assert.ok(isDefault(defaultLayout()));
});

test("sobe e desce um bloco; nas pontas não sai do lugar", () => {
  let l = moveBlock(defaultLayout(), "compras", -1);
  assert.deepEqual(l.order.slice(-2), ["compras", "conversa"]);
  l = moveBlock(l, "clima", -1); // já é o primeiro
  assert.equal(l.order[0], "clima");
  l = moveBlock(l, "conversa", 1); // já é o último
  assert.equal(l.order.at(-1), "conversa");
  assert.deepEqual(blockState(l, "compras"), { pos: 3, first: false, last: false, collapsed: false });
  assert.equal(isDefault(l), false);
});

test("recolher e mostrar", () => {
  const l = toggleBlock(defaultLayout(), "missoes");
  assert.equal(blockState(l, "missoes").collapsed, true);
  assert.equal(blockState(toggleBlock(l, "missoes"), "missoes").collapsed, false);
});

test("salva neste aparelho e volta igual; lixo ou bloco novo não quebram", () => {
  const st = memory();
  assert.deepEqual(loadLayout(st), defaultLayout());
  saveLayout(toggleBlock(moveBlock(defaultLayout(), "conversa", -1), "clima"), st);
  const back = loadLayout(st);
  assert.deepEqual(back.order, ["clima", "musica", "conversa", "missoes", "compras"]);
  assert.deepEqual(back.collapsed, ["clima"]);
  st.setItem(KEY, "{quebrado");
  assert.deepEqual(loadLayout(st), defaultLayout());
  // versão antiga sem "compras" e com um id que não existe mais: o novo entra no fim, o velho sai
  assert.deepEqual(normalize({ order: ["conversa", "sumiu", "clima"], collapsed: ["sumiu"] }).order,
    ["conversa", "clima", "musica", "missoes", "compras"]);
  assert.deepEqual(saveLayout(null, st), defaultLayout()); // "Restaurar"
});

test("a coluna usa os slots e o CSS ordena por --po (PC e celular)", () => {
  const hud = readFileSync(new URL("../src/components/HudLayout.jsx", import.meta.url), "utf8");
  for (const id of ["clima", "musica", "missoes", "conversa", "compras"]) assert.match(hud, new RegExp(`<Slot id="${id}"`));
  assert.match(hud, /Organizar/);
  const css = readFileSync(new URL("../src/painel-direito.css", import.meta.url), "utf8");
  assert.match(css, /order: var\(--po/);
  assert.match(css, /@media \(max-width: 760px\)[\s\S]*hl-slot-conversa \{ order: 3; \}/); // no celular a conversa vem logo após o orbe
  assert.doesNotMatch(css, /backdrop-filter\s*:/); // tela fixa: sem desfoque novo
});

test("o campo de pedido tem frase curta e botão de enviar", () => {
  const bar = readFileSync(new URL("../src/components/CommandBar.jsx", import.meta.url), "utf8");
  assert.match(bar, /Escreva para o JARVIS…/);
  assert.match(bar, /className="cb-send"/);
});
