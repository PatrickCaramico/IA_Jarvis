// V9.5.0: economia de madrugada na tela de bloqueio. Puro, testado em tests/lockLook.test.js.
export const SLEEP_IDLE_MS = 2 * 60 * 1000;

/**
 * Economia de madrugada: entre 0h e 6h, sem ninguém mexer há 2 min e com o bloqueio parado (pronto ou recusado),
 * a tela escurece e as animações param. Qualquer tecla, toque ou movimento acorda.
 */
export function lockSleeping({ hour, idleMs, phase = "ready", listening = false } = {}) {
  if (listening || (phase !== "ready" && phase !== "failed")) return false;
  const h = Number(hour);
  return Number.isFinite(h) && h >= 0 && h < 6 && Number(idleMs) >= SLEEP_IDLE_MS;
}
