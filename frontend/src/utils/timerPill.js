// V9.6.2: timer sempre à vista. Antes, o cartão "CONTAGEM REGRESSIVA" só aparecia na resposta e sumia quando a
// conversa seguia; a ilha e o bloqueio nem mostravam. Agora uma pílula fica na central, no Modo Desk, na ilha e no
// bloqueio enquanto houver timer. Aqui as contas (sem React), testadas em tests/timerPill962.test.js.

export const URGENT_S = 10; // últimos segundos: a pílula pisca
export const MAX_SHOWN = 2; // mais que isso vira "+N"

/** 75 -> "1:15"; 3725 -> "1:02:05". */
export function fmtLeft(seconds) {
  const s = Math.max(0, Math.floor(Number(seconds) || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

/** O que falta AGORA, contando localmente desde a última leitura (pausado não anda). */
export function liveLeft(timer, fetchedAt, now) {
  const base = Math.max(0, Number(timer?.seconds_left) || 0);
  if (timer?.paused) return base;
  return Math.max(0, base - Math.floor((now - fetchedAt) / 1000));
}

/** Rodando primeiro (o que acaba antes na frente), pausados depois. */
export function orderTimers(timers = []) {
  return [...timers].sort((a, b) => (Boolean(a.paused) - Boolean(b.paused)) || (a.seconds_left - b.seconds_left));
}

export function isUrgent(left, paused) {
  return !paused && left > 0 && left <= URGENT_S;
}

/** Fração que já passou (0 a 1), para a barrinha. */
export function progress(left, total) {
  const t = Math.max(1, Number(total) || 0);
  return Math.min(1, Math.max(0, 1 - left / t));
}

/** Texto curto para a ilha: "⏱ 4:59 pizza" (o mais próximo de acabar). */
export function islandText(timers, fetchedAt, now) {
  const first = orderTimers(timers)[0];
  if (!first) return "";
  const left = liveLeft(first, fetchedAt, now);
  return `${first.paused ? "⏸" : "⏱"} ${fmtLeft(left)}${first.label ? ` ${first.label}` : ""}`;
}
