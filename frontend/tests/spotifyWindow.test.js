import test from "node:test";
import assert from "node:assert/strict";
import {
  DEFAULT_PREFS, SIZES, STORAGE_KEY, applySize, clampRect, currentIndex, errorView, filterTracks, isSheet, loadPrefs,
  moveTo, nextRepeat, resizeTo, sanitizePrefs, savePrefs, seekFromClick, togglePart, totalDuration,
} from "../src/utils/spotifyWindow.js";

const VP = { width: 1600, height: 900 };

function memoryStorage(initial = {}) {
  const data = { ...initial };
  return { getItem: (k) => (k in data ? data[k] : null), setItem: (k, v) => { data[k] = String(v); }, data };
}

test("preferência padrão é válida e cabe na tela", () => {
  const p = sanitizePrefs(null, VP);
  assert.equal(p.size, "normal");
  assert.equal(p.width, SIZES.normal.width);
  assert.deepEqual(p.show, { ...DEFAULT_PREFS.show });
  assert.equal(p.pinned, false);
});

test("preferência estragada ou de outra versão vira uma válida", () => {
  const p = sanitizePrefs({ size: "gigante", left: "abc", top: -50, width: 10, show: { cover: false, lixo: true } }, VP);
  assert.equal(p.size, "normal");
  assert.equal(p.top, 8);
  assert.equal(p.width, SIZES.normal.minW);
  assert.equal(p.show.cover, false);
  assert.equal(p.show.lixo, undefined);
});

test("lembra posição e tamanho no navegador", () => {
  const storage = memoryStorage();
  const prefs = { ...sanitizePrefs(null, VP), left: 300, top: 200, width: 450, height: 600, pinned: true };
  assert.equal(savePrefs(prefs, storage), true);
  assert.ok(storage.data[STORAGE_KEY]);
  const back = loadPrefs(storage, VP);
  assert.equal(back.left, 300);
  assert.equal(back.top, 200);
  assert.equal(back.width, 450);
  assert.equal(back.pinned, true);
});

test("JSON quebrado ou navegador sem espaço não derrubam a janela", () => {
  assert.equal(loadPrefs(memoryStorage({ [STORAGE_KEY]: "{oops" }), VP).size, "normal");
  const full = { getItem: () => null, setItem: () => { throw new Error("QuotaExceeded"); } };
  assert.equal(savePrefs(DEFAULT_PREFS, full), false);
});

test("tamanhos prontos mudam as medidas e continuam dentro da tela", () => {
  const start = sanitizePrefs({ left: 1200, top: 100 }, VP);
  const big = applySize(start, "expanded", VP);
  assert.equal(big.size, "expanded");
  assert.equal(big.width, SIZES.expanded.width);
  assert.ok(big.left + big.width <= VP.width - 8); // empurrada para dentro
  const mini = applySize(big, "mini", VP);
  assert.equal(mini.height, SIZES.mini.height);
  assert.equal(applySize(mini, "nada", VP), mini);
});

test("tela pequena: a janela expandida encolhe para caber", () => {
  const small = { width: 800, height: 500 };
  const r = clampRect({ left: 0, top: 0, width: 2000, height: 2000 }, small, "expanded");
  assert.equal(r.width, 784);
  assert.equal(r.height, 484);
});

test("arrastar não deixa a janela sair da tela", () => {
  const start = { left: 100, top: 100, width: 400, height: 560 };
  assert.deepEqual(moveTo(start, 50, 20, VP), { left: 150, top: 120, width: 400, height: 560 });
  const far = moveTo(start, 5000, 5000, VP);
  assert.equal(far.left, VP.width - 400 - 8);
  assert.equal(far.top, VP.height - 560 - 8);
  assert.equal(moveTo(start, -500, -500, VP).left, 8);
});

test("redimensionar respeita o mínimo do modo e a borda da tela", () => {
  const start = { left: 100, top: 100, width: 400, height: 560 };
  assert.equal(resizeTo(start, -300, 0, VP).width, SIZES.normal.minW);
  assert.equal(resizeTo(start, 5000, 0, VP).width, VP.width - 100 - 8);
  assert.equal(resizeTo(start, 40, 30, VP).height, 590);
  assert.equal(resizeTo(start, -500, -500, VP, "mini").height, SIZES.mini.minH);
});

test("celular (até 760 px) usa a folha que sobe de baixo", () => {
  assert.equal(isSheet({ width: 375 }), true);
  assert.equal(isSheet({ width: 1280 }), false);
});

test("liga e desliga o que aparece", () => {
  const p = togglePart(sanitizePrefs(null, VP), "volume");
  assert.equal(p.show.volume, false);
  assert.equal(togglePart(p, "volume").show.volume, true);
});

const TRACKS = [
  { uri: "spotify:track:1", title: "Romaria", artist: "Elis Regina", album: "Elis", duration_ms: 240000 },
  { uri: "spotify:track:2", title: "Evidências", artist: "Chitãozinho & Xororó", album: "Ao Vivo", duration_ms: 280000 },
  { uri: "spotify:track:3", title: "Tempo Perdido", artist: "Legião Urbana", album: "Dois", duration_ms: 3_600_000 },
];

test("busca dentro da lista sem acento e por artista ou álbum", () => {
  assert.deepEqual(filterTracks(TRACKS, "evidencias").map((t) => t.uri), ["spotify:track:2"]);
  assert.deepEqual(filterTracks(TRACKS, "LEGIÃO").map((t) => t.uri), ["spotify:track:3"]);
  assert.deepEqual(filterTracks(TRACKS, "ao vivo").map((t) => t.uri), ["spotify:track:2"]);
  assert.equal(filterTracks(TRACKS, "   ").length, 3);
  assert.deepEqual(filterTracks(null, "x"), []);
});

test("faixa atual destacada pela uri", () => {
  assert.equal(currentIndex(TRACKS, "spotify:track:2"), 1);
  assert.equal(currentIndex(TRACKS, "spotify:track:9"), -1);
  assert.equal(currentIndex(TRACKS, ""), -1);
});

test("repetir anda em ciclo como no app", () => {
  assert.equal(nextRepeat("off"), "context");
  assert.equal(nextRepeat("context"), "track");
  assert.equal(nextRepeat("track"), "off");
  assert.equal(nextRepeat(undefined), "context");
});

test("clique na barra de progresso vira o ponto da faixa", () => {
  const rect = { left: 100, width: 200 };
  assert.equal(seekFromClick(200, rect, 60000), 30000);
  assert.equal(seekFromClick(50, rect, 60000), 0);
  assert.equal(seekFromClick(999, rect, 60000), 60000);
  assert.equal(seekFromClick(200, rect, 0), 0);
});

test("duração total da lista", () => {
  assert.equal(totalDuration(TRACKS.slice(0, 2)), "9 min");
  assert.equal(totalDuration(TRACKS), "1 h 09 min");
});

test("erros viram frases calmas com o próximo passo", () => {
  assert.equal(errorView({ code: "scope" }).action, "reconnect");
  assert.match(errorView({ code: "premium" }).text, /Premium/);
  assert.equal(errorView({ code: "no_device" }).action, "open");
  assert.equal(errorView({ code: "not_connected" }).action, "connect");
  assert.equal(errorView({ message: "Falhou" }).text, "Falhou");
});
