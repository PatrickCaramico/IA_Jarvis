// V9.6.2: duas partes do briefing, em lógica pura (testada em tests/briefingClose.test.js).
//
// 1) Pauta em chips. Antes, na abertura, a fileira "Pendentes · Agenda · Clima amanhã · Hidratação" ficava
//    no meio do orbe, por cima do rosto, com chips pequenos que entravam todos quase juntos. Agora a pauta
//    desce para baixo do orbe, os chips chegam um a um ao longo da fala de abertura e, quando chega a vez de
//    cada assunto, o chip acende com uma barra que enche no ritmo da voz (`pautaChips`).
// 2) Fechamento do dia. Antes a tela final do "boa noite" eram 4 cartões no meio, com as laterais vazias e
//    nada dizendo se o dia estava em ordem. Agora há um "Balanço do dia" ao lado dos cartões: cada assunto
//    numa linha (em dia / pede atenção), quantos estão em dia e atalhos de voz para o que falta (`daySummary`).
import { PAUTA_ICON, pautaLabel } from "./lockExtras.js";

/** Duração aproximada da fala (~ritmo da voz pt-BR), a mesma que enche a barra da aba ativa. */
export const speechMs = (text) => Math.max(1500, String(text || "").length * 60);

// V9.6.2: o briefing pronto volta sozinho para a tela normal 15 s depois de o JARVIS parar de falar (antes ficava
// até tocar no ✕). Não conta enquanto ele fala nem enquanto o senhor mexe (GERENCIAR HUD ou um card aberto).
export const BRIEFING_AUTO_CLOSE_MS = 15000;
export function autoCloseIn({ phase, jarvisState, holding }) {
  if (phase !== "done" || holding || (jarvisState && jarvisState !== "idle")) return null;
  return BRIEFING_AUTO_CLOSE_MS;
}

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

/**
 * Chips da pauta: [{ key, icon, label, state, delay, dur }].
 * - state: "is-done" (já falado), "is-now" (falando agora) ou "is-next".
 * - delay (ms): na abertura (index < 0) os chips chegam espalhados por ~70% da fala (um a um, entre 160 ms e
 *   900 ms de intervalo); depois disso a pauta já está toda na tela e o atraso é 0.
 * - dur (ms): só no chip da vez, quanto tempo a barra leva para encher (a duração da fala).
 */
export function pautaChips(plan, index = -1, speech = "") {
  const list = Array.isArray(plan) ? plan.filter(Boolean) : [];
  const opening = index < 0;
  const step = opening ? clamp((speechMs(speech) * 0.7) / Math.max(1, list.length), 160, 900) : 0;
  return list.map((card, i) => ({
    key: `${card.kind || "x"}-${i}`,
    icon: card.badge || PAUTA_ICON[card.kind] || "•",
    label: pautaLabel(card),
    state: i < index ? "is-done" : i === index ? "is-now" : "is-next",
    delay: opening ? Math.round(300 + i * step) : 0,
    dur: i === index ? speechMs(speech) : 0,
  }));
}

const num = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

// "AGENDA · AMANHÃ" -> "Agenda amanhã"; "AGENDA · HOJE" -> "Agenda"; "PANORAMA · CLIMA AMANHÃ" -> "Clima amanhã";
// "SAÚDE · LEITURA DE DADOS" -> "Saúde" (o começo do rótulo é o assunto; "panorama" é só a seção)
function rowLabel(card, fallback) {
  const parts = String(card?.label || "").split("·").map((x) => x.trim().toLowerCase()).filter(Boolean);
  if (!parts.length) return fallback;
  const [head, tail = ""] = parts;
  const t = head === "panorama" ? tail || head : /^amanh[ãa]$/.test(tail) ? `${head} amanhã` : head;
  return t.charAt(0).toUpperCase() + t.slice(1);
}

/** Uma linha do balanço para cada cartão (notícia fica de fora: tem o Radar). null = não entra. */
export function summaryRow(card) {
  // V9.6.2: a Leitura JARVIS (insight) também fica de fora: é uma análise dos outros assuntos, não um assunto
  if (!card || card.kind === "news" || card.kind === "insight") return null;
  const items = Array.isArray(card.items) ? card.items : [];
  const more = num(card.more) || 0;
  const base = { kind: card.kind, icon: card.badge || PAUTA_ICON[card.kind] || "•" };

  if (card.kind === "tasks") {
    const n = num(card.total) ?? items.length + more;
    return n
      ? { ...base, label: "Tarefas", value: plural(n, "pendente", "pendentes"), state: "warn", action: { say: "minhas tarefas", label: "ver tarefas" } }
      : { ...base, label: "Tarefas", value: "tudo concluído", state: "ok" };
  }
  if (card.kind === "agenda") {
    const n = items.length + more;
    const first = items[0]?.time ? ` · ${items[0].time}` : "";
    return { ...base, label: rowLabel(card, "Agenda"), value: n ? `${plural(n, "compromisso", "compromissos")}${first}` : "livre", state: n ? "info" : "ok" };
  }
  if (card.kind === "weather") {
    const lo = num(card.minimum);
    const hi = num(card.maximum) ?? num(card.temperature);
    const rain = num(card.rain_probability);
    const temp = lo !== null && hi !== null ? `${Math.round(lo)}° a ${Math.round(hi)}°` : hi !== null ? `${Math.round(hi)}°` : card.description || "";
    const wet = rain !== null && rain >= 50;
    return { ...base, label: rowLabel(card, "Clima"), value: wet ? `${temp} · chuva ${Math.round(rain)}%` : temp, state: wet ? "warn" : "ok", hint: wet ? "guarda-chuva" : "" };
  }
  if (card.kind === "water") {
    const pct = clamp(Math.round(num(card.percentage) ?? 0), 0, 999);
    return card.goal_reached || pct >= 100
      ? { ...base, label: "Hidratação", value: "meta batida", state: "ok" }
      : { ...base, label: "Hidratação", value: `${pct}% da meta`, state: "warn", action: { say: "bebi um copo de água", label: "registrar um copo" } };
  }
  if (card.kind === "email") {
    const n = num(card.to_act) || 0;
    return { ...base, label: "E-mails", value: n ? plural(n, "pede ação", "pedem ação") : "nada pede ação", state: n ? "warn" : "ok" };
  }
  // despertador, jogo, saúde, notificações, anotações...: só informam
  return { ...base, label: rowLabel(card, "Assunto"), value: String(card.title || "").trim(), state: "info" };
}

const isAlarm = (c) => /DESPERTADOR/i.test(String(c?.label || ""));

/**
 * Balanço da tela final: { rows, ok, total, headline, actions }.
 * - ok: assuntos em dia (ok ou só informativos); total: assuntos no balanço.
 * - actions: atalhos de voz (sem repetir), vindos das linhas que pedem atenção; no "boa noite" sem despertador
 *   marcado, oferece "me acorda" (o JARVIS pergunta o horário).
 */
export function daySummary(cards, { mode = "" } = {}) {
  const list = Array.isArray(cards) ? cards.filter(Boolean) : [];
  const rows = list.map(summaryRow).filter(Boolean);
  const warn = rows.filter((r) => r.state === "warn").length;
  const actions = [];
  const seen = new Set();
  for (const r of rows) {
    if (r.action && !seen.has(r.action.say)) {
      seen.add(r.action.say);
      actions.push(r.action);
    }
  }
  if (mode === "evening" && rows.length && !list.some(isAlarm)) actions.push({ say: "me acorda", label: "marcar despertador" });
  return {
    rows,
    ok: rows.length - warn,
    total: rows.length,
    headline: !rows.length ? "" : warn ? `${plural(warn, "ponto pede", "pontos pedem")} atenção` : "Tudo em dia",
    actions,
  };
}

// ---------------------------------------------------------------------------------------------------------
// V9.6.2 (fechamento no modelo do "bom dia" novo). O usuário não gostou do Balanço do dia ao lado dos 4
// cartões: o balanço e os cartões diziam a mesma coisa, o painel ficava achatado e largo e nada se destacava.
// Agora a tela final sem notícias é "foco e fileira": um recado no centro (o que importa + atalhos de voz) e
// os assuntos numa fileira embaixo, cada um com o selo EM DIA / ATENÇÃO (`closeFocus` e `closeTile`).

const lower = (s) => String(s || "").charAt(0).toLowerCase() + String(s || "").slice(1);
const joinPt = (list) => (list.length <= 1 ? list.join("") : `${list.slice(0, -1).join(", ")} e ${list[list.length - 1]}`);

/**
 * Recado do centro: { kicker, title, text, actions, allOk }.
 * - title: a sugestão do JARVIS (o que fazer); sem ela, o placar ("2 pontos pedem atenção" / "Tudo em dia").
 * - text: uma frase só, sem repetir os números dos cartões: "Em dia: tarefas e agenda amanhã. Pede atenção:
 *   clima amanhã e hidratação."
 */
export function closeFocus(summary, { closing = "", mode = "" } = {}) {
  const rows = summary?.rows || [];
  const ok = rows.filter((r) => r.state === "ok").map((r) => lower(r.label));
  const warn = rows.filter((r) => r.state === "warn").map((r) => lower(r.label));
  const parts = [];
  if (ok.length) parts.push(`${warn.length ? "Em dia" : "Tudo em dia"}: ${joinPt(ok)}.`);
  if (warn.length) parts.push(`${warn.length === 1 ? "Pede" : "Pedem"} atenção: ${joinPt(warn)}.`);
  const greet = mode === "evening" ? "BOA NOITE" : mode === "afternoon" ? "BOA TARDE" : "SEU DIA";
  const tip = String(closing || "").trim();
  return {
    kicker: rows.length ? `${greet} · ${summary.ok} DE ${summary.total} EM DIA` : greet,
    title: tip || summary?.headline || "",
    text: parts.join(" "),
    actions: summary?.actions || [],
    allOk: Boolean(rows.length) && !warn.length,
  };
}

const firstItem = (card) => {
  const it = Array.isArray(card?.items) ? card.items[0] : null;
  if (!it) return "";
  if (typeof it === "string") return it;
  return [it.time, it.title || it.text || it.subject].filter(Boolean).join(" · ");
};

/**
 * Cartão da fileira: { kind, label, state, stamp, title, detail, meter }.
 * - stamp: "EM DIA" | "ATENÇÃO" | "" (assunto só informativo não leva selo).
 * - meter: 0 a 100 só na hidratação (a barra), senão null.
 */
export function closeTile(card) {
  const row = summaryRow(card);
  if (!row) return null;
  const stamp = row.state === "ok" ? "EM DIA" : row.state === "warn" ? "ATENÇÃO" : "";
  const base = { kind: row.kind, icon: row.icon, label: row.label, state: row.state, stamp, meter: null };
  const items = Array.isArray(card.items) ? card.items : [];
  const more = num(card.more) || 0;
  if (card.kind === "tasks") {
    const n = num(card.total) ?? items.length + more;
    return { ...base, title: n ? plural(n, "pendente", "pendentes") : "Tudo concluído", detail: n ? firstItem(card) : "lista limpa para amanhã" };
  }
  if (card.kind === "agenda") {
    const n = items.length + more;
    return { ...base, title: n ? plural(n, "compromisso", "compromissos") : "Agenda livre", detail: n ? firstItem(card) : "nenhum compromisso" };
  }
  if (card.kind === "weather") {
    const hi = num(card.maximum) ?? num(card.temperature);
    const lo = num(card.minimum);
    const rain = num(card.rain_probability);
    const wet = rain !== null && rain >= 50;
    const temp = hi !== null ? `${Math.round(hi)}°` : "";
    const title = [wet ? `☂ ${temp}` : temp, wet ? `chuva ${Math.round(rain)}%` : card.description].filter(Boolean).join(" · ");
    const detail = [card.title, lo !== null ? `mín. ${Math.round(lo)}°` : ""].filter(Boolean).join(" · ");
    return { ...base, title: title || String(card.title || ""), detail };
  }
  if (card.kind === "water") {
    const pct = clamp(Math.round(num(card.percentage) ?? 0), 0, 100);
    return { ...base, title: String(card.title || `${pct}% da meta`), detail: row.state === "ok" ? "meta batida" : `${pct}% da meta`, meter: pct };
  }
  if (card.kind === "email") {
    return { ...base, title: row.value.charAt(0).toUpperCase() + row.value.slice(1), detail: firstItem(card) };
  }
  return { ...base, title: String(card.title || "").trim(), detail: firstItem(card) || String(card.subtitle || card.empty_sub || "") };
}
