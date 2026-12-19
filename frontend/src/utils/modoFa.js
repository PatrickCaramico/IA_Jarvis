// V9.6.2: Modo Fã — contas da contagem da missão (o estado vem das preferências, chave "modo_fa").
// As regras de texto e de avisos ficam no backend (modules/modo_fa.py); aqui só o que a tela desenha.

export const CHECKLIST = [
  ["ingresso", "Ingresso"],
  ["documento", "Documento"],
  ["transporte", "Transporte"],
  ["pipoca", "Pipoca"],
  ["antecedencia", "Chegar cedo"],
  ["silencioso", "Celular no silencioso"],
];

export const SAIR_OPCOES = [
  [0, "Não avisar"],
  [30, "30 min antes"],
  [45, "45 min antes"],
  [60, "1 hora antes"],
  [90, "1h30 antes"],
  [120, "2 horas antes"],
];

export const NIVEIS = ["baixo", "moderado", "elevado", "crítico", "máximo"];

const DAY = 86_400_000;

// "2026-12-19T10:15" (ou "2026-12-17" = o dia todo) -> Date local
export function parseLocal(value) {
  if (!value) return null;
  const m = String(value).match(/^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/);
  if (!m) return null;
  return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4] || 0), Number(m[5] || 0));
}

export function targetOf(st) {
  if (!st) return null;
  return parseLocal(st.alvo || st.sessao || st.estreia);
}

export function parts(target, now) {
  const ms = target ? target - now : 0;
  if (!target || ms <= 0) return { done: true, ms: 0, days: 0, hours: 0, minutes: 0, seconds: 0 };
  const s = Math.floor(ms / 1000);
  return { done: false, ms, days: Math.floor(s / 86400), hours: Math.floor((s % 86400) / 3600), minutes: Math.floor((s % 3600) / 60), seconds: s % 60 };
}

// 1 a 5, como no backend: >30 dias baixo, >7 dias moderado, >24h elevado, >1h crítico, depois máximo
export function threatLevel(ms) {
  if (ms > 30 * DAY) return 1;
  if (ms > 7 * DAY) return 2;
  if (ms > DAY) return 3;
  if (ms > 3_600_000) return 4;
  return 5;
}

// Fase visual: o relógio muda de cor conforme a sessão chega
export function phaseOf(p) {
  if (p.done) return "agora";
  if (p.ms <= 10_000) return "final";
  if (p.ms <= 3_600_000) return "hora";
  if (p.ms <= DAY) return "dia";
  if (p.ms <= 7 * DAY) return "semana";
  return "longe";
}

// Barra da missão: de quando o modo foi ligado até a sessão (0 a 100)
export function progress(st, now) {
  const end = targetOf(st);
  const start = parseLocal(st?.inicio);
  if (!end || !start || end <= start) return 0;
  return Math.max(0, Math.min(100, ((now - start) / (end - start)) * 100));
}

export function checklistDone(st) {
  const c = st?.checklist || {};
  return CHECKLIST.filter(([k]) => c[k]).length;
}

const pad = (n) => String(n).padStart(2, "0");
export { pad };

export function whenLabel(st) {
  const t = targetOf(st);
  if (!t) return "";
  const date = t.toLocaleDateString("pt-BR", { weekday: "short", day: "2-digit", month: "2-digit" });
  return st?.sessao ? `${date} · ${pad(t.getHours())}:${pad(t.getMinutes())}` : `${date} · estreia`;
}

// Mostra o relógio? Ligado, com data, não assistido e até 3 horas depois do começo
// V9.6.3: pós-sessão. O cartão MISSÃO CUMPRIDA fica 24 horas na central depois do "já assisti".
export const DONE_MS = 24 * 3_600_000;
export function showDone(st, now) {
  if (!st?.assistido) return false;
  const at = parseLocal(st.assistido_em);
  return Boolean(at) && now - at >= 0 && now - at < DONE_MS;
}

export function showClock(st, now) {
  if (!st?.ativo || st?.assistido) return false;
  const t = targetOf(st);
  return Boolean(t) && now - t < 3 * 3_600_000;
}

// "2026-12-19T10:15" <-> valor do <input type="datetime-local">
export function toInput(value) {
  return value ? String(value).slice(0, 16) : "";
}
