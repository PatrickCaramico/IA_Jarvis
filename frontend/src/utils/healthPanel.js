// V9.6.2: textos da aba 🩺 SAÚDE da Central de Agentes (dados de /api/health/report, montados pelo
// backend/modules/saude.py a partir dos registros que já existem). Só formatação: nada é inventado aqui —
// sem número, a linha diz "sem registro".

export const STATUS = {
  ok: { icon: "✅", label: "ligou sozinho" },
  reserva: { icon: "⚠️", label: "ligou pela reserva ou pela tarefa" },
  falhou: { icon: "❌", label: "não ligou" },
};

export const LEVELS = {
  ok: { cls: "is-ok", label: "TUDO EM ORDEM" },
  atencao: { cls: "is-warn", label: "ATENÇÃO" },
  problema: { cls: "is-bad", label: "PROBLEMA" },
};

const TRIGGERS = { atalho: "atalho", reserva: "reserva (Run)", tarefa: "tarefa agendada" };

const dec = (n, digits = 1) => Number(n).toFixed(digits).replace(".", ",");

export function seconds(s) {
  if (s == null || Number.isNaN(Number(s))) return "—";
  const v = Number(s);
  if (v < 90) return `${dec(v, v < 10 && v % 1 ? 1 : 0)} s`;
  const m = Math.round(v / 60);
  return `${m} min`;
}

// ✅ ✅ ⚠️ ❌ … (um por login, do mais antigo ao mais recente)
export function loginMarks(items = []) {
  return items.map((i) => ({ ...(STATUS[i.status] || STATUS.falhou), key: i.at, title: loginTitle(i) }));
}

export function loginTitle(i) {
  const base = `${i.dia} ${i.hora}: ${(STATUS[i.status] || STATUS.falhou).label}`;
  const who = i.gatilho ? ` (${TRIGGERS[i.gatilho] || i.gatilho})` : "";
  const ready = i.pronto_s != null ? ` · pronto em ${seconds(i.pronto_s)}` : "";
  return `${base}${who}${ready}${i.motivo ? ` · ${i.motivo}` : ""}`;
}

export function loginSummary(logins) {
  if (!logins?.total) return "sem registro de entradas no Windows";
  return `${logins.sozinho} de ${logins.total} sozinho`;
}

// A linha de baixo do bloco "Ligou com o Windows": a falha mais recente (ou o que foi pela reserva).
export function loginNote(logins) {
  const items = logins?.items || [];
  const bad = [...items].reverse().find((i) => i.status === "falhou") || [...items].reverse().find((i) => i.status === "reserva");
  return bad ? `${bad.dia}: ${bad.motivo}` : "";
}

export function startupLine(logins) {
  const last = logins?.ultima;
  if (!last || last.pronto_s == null) return "sem a hora em que fiquei pronto";
  const called = last.chamado_s != null ? ` (o Windows me chamou em ${seconds(last.chamado_s)})` : "";
  return `login → pronto em ${seconds(last.pronto_s)}${called}`;
}

export function startupStats(logins) {
  if (logins?.mediana_pronto_s == null) return "";
  return `mediana ${seconds(logins.mediana_pronto_s)} · pior ${seconds(logins.pior_pronto_s)}${logins.pior_dia ? ` (${logins.pior_dia})` : ""}`;
}

export function uptimeLine(noAr) {
  if (!noAr) return "";
  const pct = noAr.percentual != null ? `${dec(noAr.percentual)}% · ` : "";
  const falls = noAr.quedas === 1 ? "1 queda" : `${noAr.quedas} quedas`;
  const revives = noAr.religadas ? ` · ${noAr.religadas} religada${noAr.religadas === 1 ? "" : "s"}` : "";
  return `${pct}${dec(noAr.horas, 0)} h no ar · ${falls}${revives}`;
}

export function uptimeBar(noAr) {
  const pct = Number(noAr?.percentual);
  return Number.isFinite(pct) ? Math.max(0, Math.min(100, pct)) : 0;
}

export function lastFall(noAr) {
  const q = noAr?.ultima_queda;
  if (!q) return "";
  return `última queda ${q.dia} ${q.hora}: ${q.motivo}`;
}

export function speedLine(pedidos) {
  if (!pedidos?.semana) return "sem pedidos medidos na semana";
  const parts = [`mediana ${seconds(pedidos.mediana_semana_s)}`];
  const slow = pedidos.mais_lento;
  if (slow) parts.push(`mais lento hoje ${seconds(slow.s)} (${slow.motivo})`);
  return parts.join(" · ");
}

export function speedTrend(pedidos) {
  if (!pedidos?.ficando_lento) return "";
  return `mais lento que a semana anterior (${seconds(pedidos.mediana_anterior_s)})`;
}

const STAGES = [["entender", "entender"], ["ia", "IA"], ["falar", "falar"]];

// Etapas médias de um pedido, em proporção (barra empilhada). "ouvir" é medido no aparelho, não aqui.
export function stageBars(medias = {}) {
  const total = STAGES.reduce((acc, [k]) => acc + (Number(medias[k]) || 0), 0);
  if (!total) return [];
  return STAGES.filter(([k]) => medias[k] != null).map(([k, label]) => ({
    key: k, label, s: medias[k], pct: Math.round((100 * medias[k]) / total),
  }));
}

export function processLine(proc) {
  if (!proc || proc.mem_mb == null) return "";
  return `backend: ${proc.mem_mb} MB de memória · CPU ${dec(proc.cpu ?? 0)}%`;
}

// V9.6.3: as peças do JARVIS (internet, IA, voz, microfone...). O que está fora vem primeiro.
const PART_MARKS = { fora: ["❌", "fora"], atencao: ["⚠️", "atenção"], nao_sei: ["❔", "não verificado"], ok: ["✅", "ok"] };

export function partsSorted(items) {
  const order = Object.keys(PART_MARKS);
  return [...(items || [])]
    .sort((a, b) => order.indexOf(a.status) - order.indexOf(b.status))
    .map((p) => ({ ...p, marca: (PART_MARKS[p.status] || PART_MARKS.nao_sei)[0], rotulo: (PART_MARKS[p.status] || PART_MARKS.nao_sei)[1] }));
}

export function failureLine(f) {
  return `${f.inicio.slice(8, 10)}/${f.inicio.slice(5, 7)} ${f.inicio.slice(11, 16)} · ${f.nome}: ${f.detalhe} · ${f.duracao}`;
}
