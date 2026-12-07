// V9.6.2: relógio do jogo do Modo Torcedor, calculado NA CENTRAL a partir do horário do jogo.
// Em 06/12 a tela de bloqueio mostrou às 20:38 "HOJE · 16:00 · Em 1h 19min": o texto pronto do backend (`countdown`)
// tinha sido feito às 14:41 e a central parou de buscar (uma chamada sem prazo travou o laço). Agora a contagem, o
// "AO VIVO" e o "ENCERRADO" saem daqui a cada segundo, e um dado velho aparece como velho ("atualizado há 2 h").

const MIN = 60_000;
const HOUR = 60 * MIN;

// Depois do início sem placar novo: até ~2h15 conta como em andamento; depois, como encerrado (placar a confirmar).
export const MATCH_LENGTH_MS = 2 * HOUR + 15 * MIN;
// A partir de quanto tempo sem atualizar a central avisa "atualizado há X" (depende da fase do jogo).
export const STALE_AFTER_MS = { live: 3 * MIN, soon: 15 * MIN, today: 30 * MIN, other: 12 * HOUR, done: 3 * HOUR };

function ms(iso) {
  const t = Date.parse(iso || "");
  return Number.isNaN(t) ? null : t;
}

const nowMs = (now) => (now instanceof Date ? now.getTime() : Number(now));

// "Em 1h 19min", "Em 12 min", "Em 2d 3h", "Começando".
export function countdownText(msLeft) {
  if (msLeft <= 0) return "Começando";
  const totalMin = Math.max(1, Math.ceil(msLeft / MIN));
  const days = Math.floor(totalMin / (24 * 60));
  const hours = Math.floor((totalMin % (24 * 60)) / 60);
  const mins = totalMin % 60;
  if (days > 0) return `Em ${days}d ${hours}h`;
  if (hours > 0) return `Em ${hours}h ${String(mins).padStart(2, "0")}min`;
  return `Em ${mins} min`;
}

// "agora", "há 5 min", "há 2 h", "há 3 dias".
export function agoText(diffMs) {
  const min = Math.max(0, Math.round(diffMs / MIN));
  if (min < 1) return "agora";
  if (min < 60) return `há ${min} min`;
  const h = Math.round(min / 60);
  if (h < 24) return `há ${h} h`;
  const d = Math.round(h / 24);
  return d === 1 ? "há 1 dia" : `há ${d} dias`;
}

/**
 * Fase do jogo agora. `phase`: "pre" | "live" | "done" | "postponed" | "unknown".
 * `estimated` = o placar/minuto não foi confirmado pela fonte (a tela não mostra placar como se fosse real).
 * `countdown` = texto para a fase "pre" com horário conhecido ("Em 1h 19min"); `minsLeft` para o painel.
 */
export function fanPhase(match, now = Date.now()) {
  if (!match || match.status === "unknown") return { phase: "unknown", estimated: false, countdown: "" };
  if (match.status === "postponed") return { phase: "postponed", estimated: false, countdown: "Adiado" };
  const t = nowMs(now);
  const kickoff = ms(match.date);
  const estimated = Boolean(match.estimated);
  if (match.status === "live") return { phase: "live", estimated, countdown: "" };
  if (match.status === "finished") return { phase: "done", estimated, countdown: "" };
  if (match.time_known === false || kickoff == null) {
    return { phase: "pre", estimated: false, countdown: "Horário a confirmar", minsLeft: null };
  }
  const left = kickoff - t;
  if (left > 0) return { phase: "pre", estimated: false, countdown: countdownText(left), minsLeft: Math.ceil(left / MIN) };
  // Passou do horário e a central ainda tem "agendado": o dado é de antes do jogo. Nada de placar inventado.
  if (-left <= MATCH_LENGTH_MS) return { phase: "live", estimated: true, countdown: "" };
  return { phase: "done", estimated: true, countdown: "" };
}

/**
 * Dado velho? Usa `updated_at` (quando o backend consultou a fonte) e, sem ele, quando a central recebeu o dado.
 * Devolve { stale, ageMs, text: "atualizado há 2 h" }.
 */
export function freshness(match, now = Date.now(), receivedAt = null) {
  const t = nowMs(now);
  const stamp = ms(match?.updated_at) ?? (receivedAt == null ? null : nowMs(receivedAt));
  if (stamp == null) return { stale: false, ageMs: 0, text: "" };
  const ageMs = Math.max(0, t - stamp);
  const { phase } = fanPhase(match, t);
  const kickoff = ms(match?.date);
  let limit = STALE_AFTER_MS.other;
  if (phase === "live") limit = STALE_AFTER_MS.live;
  else if (phase === "done") limit = STALE_AFTER_MS.done;
  else if (kickoff != null && kickoff - t <= 2 * HOUR) limit = STALE_AFTER_MS.soon;
  else if (match?.is_match_day) limit = STALE_AFTER_MS.today;
  return { stale: ageMs > limit, ageMs, text: `atualizado ${agoText(ageMs)}` };
}

// Busca mais rápida perto e durante o jogo (calculado na hora, não pelo `seconds_until_match` que pode estar velho).
export function pollDelay(match, now = Date.now()) {
  const { phase } = fanPhase(match, now);
  if (phase === "live") return 30_000;
  const kickoff = ms(match?.date);
  if (phase === "pre" && kickoff != null && kickoff - nowMs(now) < 30 * MIN) return 30_000;
  return 120_000;
}

// Rótulo do topo do painel: "HOJE · 16:00", "AO VIVO · 67'", "INTERVALO", "ENCERRADO", "PRÓXIMO JOGO".
export function phaseTag(match, now, timeLabel) {
  const { phase, estimated } = fanPhase(match, now);
  if (phase === "live") {
    if (estimated) return "AO VIVO · PLACAR A CONFIRMAR";
    if (match.minute === "Intervalo") return "INTERVALO";
    return `AO VIVO${match.minute ? ` · ${match.minute}` : ""}`;
  }
  if (phase === "done") return estimated ? "ENCERRADO · PLACAR A CONFIRMAR" : "ENCERRADO";
  if (phase === "postponed") return "ADIADO";
  if (match?.is_match_day) return `HOJE · ${timeLabel}`;
  return "PRÓXIMO JOGO";
}
