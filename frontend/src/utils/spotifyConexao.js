// V9.6.2: estado claro da conexão com o Spotify na janela. Parte pura (testada em
// frontend/tests/spotifyConexao.test.js). O backend (`/api/integrations/spotify/status`) diz o estado:
// connected | no_device | reconnect | scope | offline | not_connected | not_configured. Antes a janela só dizia
// "conectado/desconectado", e um token expirado, um aparelho fechado ou a rede caída pareciam a mesma coisa.

export const STATUS_POLL_OK_MS = 60000; // tudo certo: confere a cada minuto
export const STATUS_POLL_RETRY_MS = 15000; // sem aparelho ou sem resposta: confere de novo logo (reconecta sozinho)

const VIEWS = {
  connected: { pill: "conectado", tone: "ok", action: null },
  no_device: { pill: "sem aparelho", tone: "warn", action: "open", fallback: "Sem aparelho ativo: abra o Spotify no PC ou no celular." },
  reconnect: { pill: "conecte de novo", tone: "bad", action: "reconnect", fallback: "A conexão com o Spotify foi desfeita. Toque em CONECTAR DE NOVO." },
  scope: { pill: "conecte de novo", tone: "warn", action: "reconnect", fallback: "Conecte o Spotify de novo: ele vai pedir uma permissão nova." },
  offline: { pill: "sem resposta", tone: "warn", action: null, fallback: "O Spotify não respondeu agora. Eu tento de novo sozinho." },
  not_connected: { pill: "desconectado", tone: "off", action: "connect", fallback: "Conecte o Spotify para controlar a música por aqui." },
  not_configured: { pill: "não configurado", tone: "off", action: null, fallback: "O Spotify não está configurado neste PC." },
};

/** O que a janela mostra: { state, pill, tone, text, action } (action: connect | reconnect | open | null). */
export function connectionView(status) {
  if (!status) return { state: "loading", pill: "consultando", tone: "off", text: "Consultando o Spotify…", action: null };
  let state = status.state;
  if (!state || !VIEWS[state]) {
    // backend antigo (sem `state`): deduz do que ele já mandava
    state = !status.configured ? "not_configured" : !status.connected ? "not_connected" : status.needs_reconnect ? "scope" : "connected";
  }
  const v = VIEWS[state];
  const text = state === "connected" ? (status.state_text || "Conectado.") : (status.state_text || v.fallback);
  return { state, pill: v.pill, tone: v.tone, text, action: v.action };
}

/** De quanto em quanto tempo perguntar de novo (estados que se resolvem sozinhos voltam a perguntar logo). */
export function statusPollMs(status) {
  const state = connectionView(status).state;
  if (state === "connected") return STATUS_POLL_OK_MS;
  if (state === "no_device" || state === "offline") return STATUS_POLL_RETRY_MS;
  return 0; // conectar / conectar de novo / não configurado: só o usuário resolve (a janelinha avisa ao voltar)
}

/** true quando voltou sozinho (sem aparelho / sem resposta -> conectado): a janela recarrega o player. */
export function cameBack(prev, next) {
  const a = connectionView(prev).state;
  const b = connectionView(next).state;
  return (a === "no_device" || a === "offline") && b === "connected";
}
