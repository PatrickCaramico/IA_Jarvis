import { IS_JARVIS_APP } from "./device.js";

// Cliente do backend (refatoração 4.2): endereço, token de acesso e chamadas JSON em um só lugar.

// V6.3: acesso de longe por um túnel temporário (Cloudflare). O link traz ?api=https://….trycloudflare.com;
// o endereço fica guardado neste navegador até "?api=reset". Só aceita túneis da Cloudflare (https), para um
// link estranho não conseguir mandar a central falar com outro servidor.
const API_KEY_STORE = "jarvis.api_url";
function tunnelApi() {
  if (typeof window === "undefined") return null;
  try {
    const params = new URLSearchParams(window.location.search);
    const asked = params.get("api");
    if (asked !== null) {
      if (asked === "reset") localStorage.removeItem(API_KEY_STORE);
      else if (/^https:\/\/[a-z0-9-]+\.trycloudflare\.com\/?$/i.test(asked)) localStorage.setItem(API_KEY_STORE, asked.replace(/\/$/, ""));
      params.delete("api");
      const clean = params.toString() ? `?${params.toString()}` : "";
      window.history.replaceState({}, "", `${window.location.pathname}${clean}${window.location.hash}`);
    }
    return localStorage.getItem(API_KEY_STORE) || null;
  } catch {
    return null;
  }
}

// V7.7: central aberta em https na rede de casa (porta 5443) fala com o backend em https (8443)
const pageIsHttpsLan = typeof window !== "undefined" && window.location.protocol === "https:"
  && !["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);
export const API_URL = tunnelApi()
  ?? import.meta.env.VITE_API_URL
  ?? `${window.location.protocol}//${window.location.hostname}:${pageIsHttpsLan ? 8443 : 8000}`;
export const WS_URL = API_URL.replace(/^http/, "ws") + "/ws";

// O backend roda nesta mesma máquina? (central aberta em localhost ou pelo site, falando com 127.0.0.1)
export const BACKEND_ON_THIS_PC = ["localhost", "127.0.0.1", "[::1]", "::1"].includes(new URL(API_URL).hostname)
  && !(typeof window !== "undefined" && window.__JARVIS_DEMO_PHONE__); // só a demo (hud-demo.html?phone=1) finge ser celular
// V9.6.3 (mobile): esta tela não é a do PC. Saúde, memória, fontes, câmera e microfone da casa não aparecem nela (e o servidor recusa).
// Vale também para o navegador do celular e para o modo nuvem: ali o site aponta para "localhost" e parecia ser o PC.
// É `let`: quem importa lê o valor atual, e o modo nuvem pode ligar depois de a página abrir (telaRemota()).
export let TELA_REMOTA = IS_JARVIS_APP || !BACKEND_ON_THIS_PC
  || (typeof navigator !== "undefined" && /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || ""));
export function telaRemota() {
  TELA_REMOTA = true;
}

// Arquivos de public/ (escudos, sons): respeitam a pasta onde a central foi publicada (/ no PC, /app/ no site).
export const publicUrl = (path) =>
  typeof path === "string" && path.startsWith("/") && !path.startsWith("//")
    ? import.meta.env.BASE_URL.replace(/\/$/, "") + path
    : path;

function getStoredToken() {
  if (typeof window === "undefined") return "";
  const params = new URLSearchParams(window.location.search);
  const urlToken = params.get("token");
  if (urlToken) {
    sessionStorage.setItem("jarvis_token", urlToken);
    params.delete("token");
    const cleanSearch = params.toString() ? `?${params.toString()}` : "";
    window.history.replaceState({}, "", `${window.location.pathname}${cleanSearch}${window.location.hash}`);
    return urlToken;
  }
  return sessionStorage.getItem("jarvis_token") || "";
}

let currentJarvisToken = getStoredToken();

// V5.7: identidade desta aba/aparelho. O PC manda a voz da resposta para quem pediu (celular) em vez
// de tocar na caixa de som dele. Fora do PC, a preferência "voz neste aparelho" decide (padrão: sim).
const CLIENT_KEY = "jarvis.client_id";
export function clientId() {
  try {
    let id = sessionStorage.getItem(CLIENT_KEY);
    if (!id) {
      id = `c${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36)}`;
      sessionStorage.setItem(CLIENT_KEY, id);
    }
    return id;
  } catch {
    return "csemarmazenamento";
  }
}
const VOICE_KEY = "jarvis.voice.here";
export function voiceHere() {
  if (BACKEND_ON_THIS_PC) return false; // no próprio PC a voz já sai na caixa dele
  try {
    return localStorage.getItem(VOICE_KEY) !== "0";
  } catch {
    return true;
  }
}
export function setVoiceHere(on) {
  try {
    localStorage.setItem(VOICE_KEY, on ? "1" : "0");
  } catch {
    /* sem armazenamento: vale só agora */
  }
}
function voiceHeaders() {
  return { "X-Jarvis-Client": clientId(), "X-Jarvis-Device": BACKEND_ON_THIS_PC ? "web" : voiceHere() ? "app" : "pc" };
}

// V7.6: cada aparelho tem a PRÓPRIA chave (guardada aqui, vale entre aberturas). A do QR code virou só a
// "chave de pareamento": serve para pedir a chave própria.
const DEVICE_KEY = "jarvis.deviceToken";
export function getDeviceToken() {
  try {
    return localStorage.getItem(DEVICE_KEY) || "";
  } catch {
    return "";
  }
}
export function setDeviceToken(token) {
  try {
    if (token) localStorage.setItem(DEVICE_KEY, token);
    else localStorage.removeItem(DEVICE_KEY);
  } catch {
    /* sem armazenamento: o aparelho pede de novo na próxima abertura */
  }
}
export function getPairingKey() {
  return currentJarvisToken || sessionStorage.getItem("jarvis_token") || "";
}

export function getJarvisToken() {
  return getDeviceToken() || getPairingKey();
}

export function hasMemoryToken() {
  return Boolean(currentJarvisToken);
}

export function setJarvisToken(token) {
  currentJarvisToken = token;
  sessionStorage.setItem("jarvis_token", token);
}

// Chamada JSON ao backend, com mensagens de erro em português.
// options.timeout (ms, V5.2): desiste se o backend não responder a tempo (conta como desligado, sem status).
export async function api(path, { timeout, ...options } = {}) {
  let res;
  const token = getJarvisToken();
  const headers = {
    ...voiceHeaders(),
    ...(options.headers || {}),
  };
  if (options.body && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  if (token) {
    headers["X-Jarvis-Token"] = token;
  }

  const ctrl = timeout ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), timeout) : null;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...options,
      headers,
      ...(ctrl ? { signal: ctrl.signal } : {}),
    });
  } catch {
    throw new Error(`Não consegui falar com o backend em ${API_URL}. Ele está rodando?`);
  } finally {
    if (timer) clearTimeout(timer);
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    // Bloqueio real (seção 17 / Sentinela): o backend recusou por estar bloqueado ou em modo visitante
    if (res.status === 403 && (data.code === "locked" || data.code === "guest")) {
      window.dispatchEvent(new CustomEvent("jarvis_access_denied", { detail: data }));
    }
    // V7.6: chave do aparelho removida, ou a do QR não basta mais: o JARVIS pede a chave própria de novo
    if (res.status === 401 && ["device_revoked", "device_expired", "device_required"].includes(data.code)) {
      if (data.code !== "device_required") setDeviceToken(""); // V9.6.3 (mobile): removida ou vencida (30 dias sem usar)
      window.dispatchEvent(new CustomEvent("jarvis-device-access", { detail: data }));
    }
    const error = new Error(typeof data.detail === "string" ? data.detail : `Erro ${res.status}`);
    error.status = res.status;
    error.code = data.code;
    throw error;
  }
  return data;
}
