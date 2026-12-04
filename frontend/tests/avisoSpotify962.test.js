import assert from "node:assert/strict";
import test from "node:test";

import { LOCK_ALERT_MS, lockAlertToClear } from "../src/utils/lockExtras.js";
import { CONNECTED_TEXT, isConnectedMessage, justConnected } from "../src/utils/spotifyWindow.js";

test("V9.6.2: o aviso da tela de bloqueio some depois de 10 s", () => {
  assert.equal(LOCK_ALERT_MS, 10_000);
  assert.equal(lockAlertToClear("failed", "Rosto não reconhecido."), true);
  assert.equal(lockAlertToClear("failed", ""), true);
  assert.equal(lockAlertToClear("ready", "Muitas teclas erradas."), true);
  assert.equal(lockAlertToClear("ready", ""), false); // nada para limpar
  assert.equal(lockAlertToClear("scanning", "Lendo o rosto…"), false); // no meio da leitura, não mexe
  assert.equal(lockAlertToClear("verified", ""), false);
});

test("V9.6.2: a janela do Spotify confirma quando acabou de conectar", () => {
  const off = { configured: true, connected: false };
  const missing = { configured: true, connected: true, needs_reconnect: true };
  const ok = { configured: true, connected: true, needs_reconnect: false };
  assert.equal(justConnected(off, ok), true);
  assert.equal(justConnected(missing, ok), true);
  assert.equal(justConnected(ok, ok), false); // já estava conectado: não repete o aviso
  assert.equal(justConnected(null, ok), false); // primeira consulta ao abrir: não é "acabou de conectar"
  assert.equal(justConnected(off, missing), false); // ainda falta permissão
  assert.match(CONNECTED_TEXT, /conectado/);
});

test("V9.6.2: só o aviso da janelinha do Spotify recarrega o status", () => {
  assert.equal(isConnectedMessage({ type: "jarvis-spotify", connected: true }), true);
  assert.equal(isConnectedMessage({ type: "jarvis-spotify", connected: false }), false);
  assert.equal(isConnectedMessage({ type: "outra-coisa", connected: true }), false);
  assert.equal(isConnectedMessage("texto"), false);
  assert.equal(isConnectedMessage(null), false);
});
