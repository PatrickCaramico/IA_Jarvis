// V5.2: lembra, NESTE navegador, que o usuário já entrou na central.
// Serve para duas coisas:
// 1) reabrir a central (F5, nova aba, site) direto, sem a tela de bloqueio, quando o JARVIS do PC
//    ainda está liberado de uma entrada recente — o backend continua sendo quem decide (estado "unlocked");
// 2) trocar a tela longa de "PC desligado" por uma tela curta de "reconectando" para quem já usa o JARVIS.
// Nada disso é segredo: guarda só a hora da última entrada e se o botão LIGAR já funcionou aqui.

const KEY_LOGIN = "jarvis.lastLogin";
const KEY_LAUNCHER = "jarvis.launcher.ok";

// Por quanto tempo uma entrada recente reabre a central sem passar pelo bloqueio
export const RESUME_WINDOW_MS = 12 * 60 * 60 * 1000;

function read(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* navegador sem armazenamento (aba anônima): segue sem lembrar */
  }
}

export function rememberLogin(now = Date.now()) {
  write(KEY_LOGIN, String(now));
}

export function lastLoginAt() {
  const value = Number(read(KEY_LOGIN));
  return Number.isFinite(value) && value > 0 ? value : 0;
}

// Já entrou alguma vez neste navegador?
export function hasLoggedBefore() {
  return lastLoginAt() > 0;
}

// Entrou há pouco (dentro da janela) — pode reabrir direto se o backend ainda estiver liberado
export function isRecentLogin(now = Date.now(), windowMs = RESUME_WINDOW_MS) {
  const at = lastLoginAt();
  return at > 0 && now - at >= 0 && now - at < windowMs;
}

// Vale perguntar ao PC se dá para reabrir direto? No próprio PC, basta ele estar liberado: o prazo é contado lá (V9.6.8; antes a hora
// guardada neste navegador também valia, e discordava da dele). Em outro aparelho, só se alguém já entrou nele há pouco: o PC
// liberado em casa não abre a central num celular em que ninguém pôs o PIN (e quem confere de verdade é ele, em /api/access/retomar).
export function canResumeSession(access, { nestePc = false, now = Date.now() } = {}) {
  return Boolean(access && access.state === "unlocked" && (nestePc || isRecentLogin(now)));
}

// V9.6.8: por que a central abriu, numa frase. `abertura` vem do PC (access.snapshot): só o jeito e as horas. Antes, um F5 com a sessão
// ainda válida entrava em silêncio e parecia que a segurança tinha sido pulada.
const JEITO = {
  face: "pelo rosto", clap: "pelo rosto, depois das palmas", wake: "pelo rosto, depois do pedido por voz", pin: "pelo PIN", device: "pela digital",
  new_profile: "com o perfil novo",
};

function hora(ts, agora) {
  const d = new Date(ts * 1000);
  const h = d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === new Date(agora).toDateString() ? h : `${h} de ${d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" })}`;
}

export function porQueAbriu(abertura, { semLeitura = false, agora = Date.now() } = {}) {
  if (!abertura?.em) return "";
  const jeito = JEITO[abertura.como] || "neste PC";
  if (semLeitura || abertura.atualizou) {
    return `Aberta sem nova leitura${abertura.atualizou && !semLeitura ? " depois da atualização" : ""}: a entrada ${jeito}, às ${hora(abertura.em, agora)}, vale até ${hora(abertura.ate, agora)}.`;
  }
  return `Aberta ${jeito}${abertura.sozinho && abertura.como === "face" ? ", lido sozinho," : ""} às ${hora(abertura.em, agora)}.`;
}

export function markLauncherWorks() {
  write(KEY_LAUNCHER, "1");
}

export function launcherWorks() {
  return read(KEY_LAUNCHER) === "1";
}

// V9.4.5: depois de uma ATUALIZAÇÃO a página recarrega e o PC volta bloqueado; a "verificação rápida" do boot
// ligava a câmera sozinha e o escaneamento facial aparecia a cada atualização (a automática roda a cada 40 min,
// muitas vezes com ninguém na frente do PC). Agora quem recarrega por atualização deixa esta marca e o boot
// mostra o bloqueio pronto, sem ligar a câmera. Vale 10 min e só uma vez.
const KEY_UPDATE_RELOAD = "jarvis.updateReload";
export const UPDATE_RELOAD_WINDOW_MS = 10 * 60 * 1000;

export function markUpdateReload(now = Date.now(), storage = globalThis.sessionStorage) {
  try {
    storage?.setItem(KEY_UPDATE_RELOAD, String(now));
  } catch {
    /* sem armazenamento: no pior caso, a verificação rápida roda como antes */
  }
}

/** Esta abertura veio de um recarregamento por atualização? (consome a marca) */
export function consumeUpdateReload(now = Date.now(), storage = globalThis.sessionStorage) {
  try {
    const at = Number(storage?.getItem(KEY_UPDATE_RELOAD));
    storage?.removeItem(KEY_UPDATE_RELOAD);
    return Number.isFinite(at) && at > 0 && now - at >= 0 && now - at < UPDATE_RELOAD_WINDOW_MS;
  } catch {
    return false;
  }
}

/** Recarrega a página por causa de uma atualização (sem o escaneamento facial automático depois). */
export function reloadAfterUpdate() {
  markUpdateReload();
  window.location.reload();
}
