import assert from "node:assert/strict";
import test from "node:test";

// localStorage de mentira (o node não tem)
const store = new Map();
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
};

const { RESUME_WINDOW_MS, canResumeSession, hasLoggedBefore, isRecentLogin, launcherWorks, markLauncherWorks, porQueAbriu, rememberLogin } =
  await import("../src/utils/session.js");
const { reconnectDelay, MAX_WAIT_MS } = await import("../src/utils/reconnect.js");

test("sem entrada anterior: não é usuário de volta e não reabre direto", () => {
  store.clear();
  assert.equal(hasLoggedBefore(), false);
  assert.equal(canResumeSession({ state: "unlocked" }), false);
});

test("entrada recente + JARVIS do PC liberado: reabre direto", () => {
  store.clear();
  const now = 1_700_000_000_000;
  rememberLogin(now - 60_000);
  assert.equal(hasLoggedBefore(), true);
  assert.equal(isRecentLogin(now), true);
  assert.equal(canResumeSession({ state: "unlocked" }, { now }), true);
});

test("JARVIS do PC bloqueado ou visitante: nunca pula o bloqueio", () => {
  store.clear();
  const now = 1_700_000_000_000;
  rememberLogin(now - 60_000);
  assert.equal(canResumeSession({ state: "locked", effective: "unlocked" }, { now, nestePc: true }), false);
  assert.equal(canResumeSession({ state: "guest" }, { now, nestePc: true }), false);
  assert.equal(canResumeSession(null, { now, nestePc: true }), false);
});

test("entrada antiga (fora da janela): passa pela verificação, mas continua sendo usuário de volta", () => {
  store.clear();
  const now = 1_700_000_000_000;
  rememberLogin(now - RESUME_WINDOW_MS - 1);
  assert.equal(canResumeSession({ state: "unlocked" }, { now }), false);
  assert.equal(canResumeSession({ state: "unlocked" }, { now, nestePc: true }), true); // no PC, o prazo é o dele
  assert.equal(hasLoggedBefore(), true);
});

test("V9.6.8: o motivo da abertura é curto, honesto e só tem o jeito e as horas", () => {
  const agora = new Date(2026, 11, 28, 22, 40).getTime();
  const as = (h, m, dia = 28) => new Date(2026, 11, dia, h, m).getTime() / 1000;
  const ab = { como: "face", sozinho: true, em: as(22, 25), ate: as(10, 25, 29), atualizou: false };
  assert.equal(porQueAbriu(ab, { agora }), "Aberta pelo rosto, lido sozinho, às 22:25.");
  assert.equal(porQueAbriu({ ...ab, sozinho: false, como: "pin" }, { agora }), "Aberta pelo PIN às 22:25.");
  assert.equal(porQueAbriu({ ...ab, sozinho: false, como: "device" }, { agora }), "Aberta pela digital às 22:25.");
  assert.equal(porQueAbriu(ab, { agora, semLeitura: true }), "Aberta sem nova leitura: a entrada pelo rosto, às 22:25, vale até 10:25 de 29/12.");
  assert.equal(porQueAbriu({ ...ab, atualizou: true }, { agora }), "Aberta sem nova leitura depois da atualização: a entrada pelo rosto, às 22:25, vale até 10:25 de 29/12.");
  assert.equal(porQueAbriu(null), "");
});

test("lembra que o botão LIGAR já funcionou neste navegador", () => {
  store.clear();
  assert.equal(launcherWorks(), false);
  markLauncherWorks();
  assert.equal(launcherWorks(), true);
});

test("reconexão espera cada vez mais, até 10 s", () => {
  const mid = () => 0.5; // sem sorteio
  assert.equal(reconnectDelay(0, mid), 1000);
  assert.equal(reconnectDelay(1, mid), 2000);
  assert.equal(reconnectDelay(3, mid), 8000);
  assert.equal(reconnectDelay(10, mid), MAX_WAIT_MS);
  assert.ok(reconnectDelay(2, () => 0) >= 3200 && reconnectDelay(2, () => 1) <= 4800);
});
