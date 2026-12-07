import test from "node:test";
import assert from "node:assert/strict";
import { STATUS_POLL_OK_MS, STATUS_POLL_RETRY_MS, cameBack, connectionView, statusPollMs } from "../src/utils/spotifyConexao.js";
import { errorView } from "../src/utils/spotifyWindow.js";

// V9.6.2: estado claro da conexão com o Spotify

test("conectado mostra o aparelho", () => {
  const v = connectionView({ configured: true, connected: true, state: "connected", state_text: "Conectado · pronto no PC-SALA." });
  assert.equal(v.pill, "conectado");
  assert.equal(v.tone, "ok");
  assert.match(v.text, /PC-SALA/);
  assert.equal(v.action, null);
});

test("sem aparelho ativo pede para abrir o Spotify", () => {
  const v = connectionView({ configured: true, connected: true, state: "no_device" });
  assert.equal(v.pill, "sem aparelho");
  assert.match(v.text, /abra o Spotify/);
  assert.equal(v.action, "open");
});

test("autorização perdida pede para conectar de novo", () => {
  const v = connectionView({ configured: true, connected: true, state: "reconnect", state_text: "A conexão foi desfeita." });
  assert.equal(v.pill, "conecte de novo");
  assert.equal(v.action, "reconnect");
  assert.equal(v.tone, "bad");
});

test("backend antigo (sem state) ainda funciona", () => {
  assert.equal(connectionView({ configured: true, connected: false }).state, "not_connected");
  assert.equal(connectionView({ configured: false }).state, "not_configured");
  assert.equal(connectionView({ configured: true, connected: true, needs_reconnect: true }).state, "scope");
  assert.equal(connectionView({ configured: true, connected: true }).state, "connected");
  assert.equal(connectionView(null).state, "loading");
});

test("estados que se resolvem sozinhos perguntam de novo logo", () => {
  assert.equal(statusPollMs({ state: "connected", connected: true, configured: true }), STATUS_POLL_OK_MS);
  assert.equal(statusPollMs({ state: "no_device", connected: true, configured: true }), STATUS_POLL_RETRY_MS);
  assert.equal(statusPollMs({ state: "offline", connected: true, configured: true }), STATUS_POLL_RETRY_MS);
  assert.equal(statusPollMs({ state: "reconnect", connected: true, configured: true }), 0);
  assert.equal(statusPollMs({ state: "not_connected", configured: true }), 0);
});

test("voltou sozinho: sem aparelho/sem resposta -> conectado", () => {
  const ok = { state: "connected", connected: true, configured: true };
  assert.equal(cameBack({ state: "no_device", connected: true, configured: true }, ok), true);
  assert.equal(cameBack({ state: "offline", connected: true, configured: true }, ok), true);
  assert.equal(cameBack(ok, ok), false);
  assert.equal(cameBack(null, ok), false);
});

test("erro 'reconnect' da janela vira o botão CONECTAR DE NOVO", () => {
  const v = errorView({ code: "reconnect", message: "A conexão com o Spotify foi desfeita." });
  assert.equal(v.action, "reconnect");
  assert.match(v.text, /desfeita/);
});
