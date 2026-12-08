// V9.6.2: biblioteca de PDFs (destaque do trecho com o pdf.js e a janela CRIAÇÕES).
import { test } from "node:test";
import assert from "node:assert/strict";
import { creationText, highlightItems, itemBox, plainText, shortWhen } from "../src/utils/pdfReader.js";

test("texto comparável sem acento e pontuação", () => {
  assert.equal(plainText("  Combáte: o GUERREIRO, rola!  "), "combate o guerreiro rola");
});

test("acha os pedaços da página que formam o trecho, mesmo partidos de outro jeito", () => {
  const items = [{ str: "Capítulo 2" }, { str: "Combate: cada ro" }, { str: "dada o guerreiro rola um" }, { str: " dado de vinte faces." }, { str: "Magia" }];
  assert.deepEqual(highlightItems(items, "cada rodada o guerreiro rola um dado"), [1, 2, 3]);
  assert.deepEqual(highlightItems(items, "Combate"), [1]);
});

test("se o trecho inteiro não bate, usa o começo; se nada bate, não destaca", () => {
  const items = [{ str: "o mago conjura feiticos gastando pontos de mana" }];
  assert.deepEqual(highlightItems(items, "o mago conjura feitiços gastando pontos de mana e mais coisas que não estão aqui"), [0]);
  assert.deepEqual(highlightItems(items, "dragão"), []);
  assert.deepEqual(highlightItems(items, ""), []);
  assert.deepEqual(highlightItems([], "mago"), []);
});

test("caixa do texto na tela a partir do transform do pdf.js", () => {
  // página com escala 2 e eixo y invertido (como o viewport do pdf.js): altura 792
  const box = itemBox({ transform: [12, 0, 0, 12, 40, 700], width: 100 }, [2, 0, 0, -2, 0, 1584], 2);
  assert.equal(box.left, 80);
  assert.equal(Math.round(box.top), 184 - 24);
  assert.equal(box.width, 200);
});

test("texto da criação para copiar", () => {
  const v = { titulo: "Thorin", resumo: "Um anão.", secoes: [{ titulo: "Classe", texto: "Guerreiro" }], paginas: [1, 2] };
  assert.equal(creationText(v, "Manual do RPG"), "Thorin\nUm anão.\n\nCLASSE\nGuerreiro\n\nCom base em Manual do RPG, páginas 1, 2.");
  assert.equal(creationText(null), "");
});

test("quando foi feita a versão", () => {
  const now = Date.parse("2026-12-08T12:00:00");
  assert.equal(shortWhen("2026-12-08T11:55:00", now), "há 5 min");
  assert.equal(shortWhen("2026-12-08T09:00:00", now), "há 3 h");
  assert.equal(shortWhen("", now), "");
});
