import test from "node:test";
import assert from "node:assert/strict";
import {
  ME_GRACE_MS, ME_STORAGE_KEY, cardPlacement, coverBox, loadMeOff, meEnabled, nextMeState, recheckCloseMs,
  saveMeOff, visibleRows,
} from "../src/utils/webcamMe.js";

// V9.6.2: cartão "sobre você" na câmera (só o dono; o PC decide quem é)

const CARD = { name: "Patrick", greeting: "Boa noite", rows: [{ id: "agenda", value: "Dentista" }] };

test("cartão aparece quando o PC diz que é o dono", () => {
  const s = nextMeState(null, { owner: true, face: true, card: CARD, box: [0.3, 0.2, 0.2, 0.3] }, 1000);
  assert.equal(s.card, CARD);
  assert.deepEqual(s.box, [0.3, 0.2, 0.2, 0.3]);
});

test("outra pessoa na frente da câmera: o cartão some na hora", () => {
  const shown = nextMeState(null, { owner: true, card: CARD, box: [0, 0, 0.1, 0.1] }, 1000);
  const other = nextMeState(shown, { owner: false, face: true, card: null }, 1500);
  assert.equal(other.card, null);
  assert.equal(other.box, null);
});

test("sem rosto por um instante: espera um pouco e depois some", () => {
  const shown = nextMeState(null, { owner: true, card: CARD }, 1000);
  assert.equal(nextMeState(shown, { owner: false, face: false }, 1000 + ME_GRACE_MS - 1).card, CARD);
  assert.equal(nextMeState(shown, null, 1000 + ME_GRACE_MS - 1).card, CARD); // PC não respondeu
  assert.equal(nextMeState(shown, { owner: false, face: false }, 1000 + ME_GRACE_MS + 1).card, null);
});

test("dono sem cartão novo (cache) mantém o cartão e atualiza a posição", () => {
  const shown = nextMeState(null, { owner: true, card: CARD, box: [0, 0, 0.1, 0.1] }, 1000);
  const again = nextMeState(shown, { owner: true, card: null, box: [0.5, 0.5, 0.1, 0.1] }, 4000);
  assert.equal(again.card, CARD);
  assert.deepEqual(again.box, [0.5, 0.5, 0.1, 0.1]);
  assert.equal(again.seenAt, 4000);
});

test("cartão fica do lado com mais espaço e dentro da imagem", () => {
  const left = cardPlacement({ left: 0.1, top: 0.3, width: 0.2, height: 0.3 });
  assert.equal(left.side, "right");
  assert.equal(left.edge, 33);
  assert.equal(left.top, 10);
  const right = cardPlacement({ left: 0.6, top: 0.02, width: 0.25, height: 0.3 });
  assert.equal(right.side, "left");
  assert.equal(right.edge, 57);
  assert.equal(right.top, 3);
  const big = cardPlacement({ left: 0.25, top: 0.1, width: 0.5, height: 0.6 }); // rosto ocupando o meio
  assert.ok(big.edge <= 54);
  assert.deepEqual(cardPlacement(null), { side: "right", top: 6, edge: 54 });
});

test("caixa cortada pelo object-fit: cover", () => {
  // câmera 16:9 numa moldura 4:3: as laterais são cortadas, a caixa do meio fica maior
  const b = coverBox([0.5, 0.25, 0.125, 0.5], 1280, 720, 400, 300);
  assert.ok(Math.abs(b.left - (0.5 - 0.125) / 0.75) < 1e-9);
  assert.ok(Math.abs(b.width - 0.125 / 0.75) < 1e-9);
  assert.equal(b.top, 0.25);
  assert.deepEqual(coverBox([0.1, 0.1, 0.2, 0.2], 0, 0, 0, 0), { left: 0.1, top: 0.1, width: 0.2, height: 0.2 });
});

test("só linhas com valor, até o limite", () => {
  const rows = [{ id: "a", value: "x" }, { id: "b", value: "" }, { id: "c", value: "y" }, null];
  assert.deepEqual(visibleRows({ rows }).map((r) => r.id), ["a", "c"]);
  assert.equal(visibleRows({ rows: Array.from({ length: 12 }, (_, i) => ({ id: `r${i}`, value: "v" })) }).length, 8);
  assert.deepEqual(visibleRows(null), []);
});

test("liga só na câmera frontal e quando não foi desligado; lembra a escolha", () => {
  assert.equal(meEnabled({ facing: "user", off: false }), true);
  assert.equal(meEnabled({ facing: "environment", off: false }), false);
  assert.equal(meEnabled({ facing: "user", off: true }), false);
  const data = {};
  const storage = { getItem: (k) => data[k] ?? null, setItem: (k, v) => { data[k] = v; } };
  assert.equal(loadMeOff(storage), false);
  saveMeOff(true, storage);
  assert.equal(data[ME_STORAGE_KEY], "off");
  assert.equal(loadMeOff(storage), true);
});

test("reverificação fica aberta mais tempo com o cartão", () => {
  assert.equal(recheckCloseMs({}), 3000);
  assert.equal(recheckCloseMs({ me: CARD }), 9000);
});
