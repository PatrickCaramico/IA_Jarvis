// V9.6.3: aba 🕘 HISTÓRICO da Central de Agentes (camada de confiança, recurso 1). Funções puras, testadas em
// tests/historyPanel963.test.js; o componente é components/HistoryPanel.jsx e os dados vêm de /api/acoes.

export const RESULT = {
  sucesso: { icon: "✓", label: "deu certo", cls: "is-ok" },
  falha: { icon: "✕", label: "falhou", cls: "is-bad" },
  parcial: { icon: "◐", label: "em parte", cls: "is-warn" },
};

export const LEVEL = {
  leitura: "consulta",
  acao: "ação",
  externa: "ação externa",
  irreversivel: "sem volta",
};

export const RETENTION = [7, 30, 90, 365];

export function query({ q = "", errors = false, reads = false, days = null } = {}) {
  const p = new URLSearchParams();
  if (q.trim()) p.set("q", q.trim().slice(0, 80));
  if (errors) p.set("erros", "true");
  if (reads) p.set("leitura", "true");
  if (days) p.set("dias", String(days));
  const s = p.toString();
  return `/api/acoes${s ? `?${s}` : ""}`;
}

export function when(iso, now = new Date()) {
  const d = new Date(iso);
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  const day = (x) => `${x.getFullYear()}-${x.getMonth()}-${x.getDate()}`;
  if (day(d) === day(now)) return `hoje ${hm}`;
  const y = new Date(now);
  y.setDate(now.getDate() - 1);
  if (day(d) === day(y)) return `ontem ${hm}`;
  return `${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")} ${hm}`;
}

// Só a última ação desfazível (a mais recente) ganha o botão: desfazer as antigas fora de ordem apagaria o que veio
// depois (o backend também recusa). Ação desfeita, que falhou ou externa nunca tem botão.
export function undoId(items) {
  const e = (items || []).find((x) => x.reversivel && !x.desfeito && x.resultado !== "falha");
  return e ? e.id : null;
}

export function summary(items) {
  const list = items || [];
  const fails = list.filter((e) => e.resultado === "falha").length;
  if (!list.length) return "nada registrado com esses filtros";
  const n = `${list.length} ${list.length === 1 ? "ação" : "ações"}`;
  return fails ? `${n} · ${fails} ${fails === 1 ? "falhou" : "falharam"}` : n;
}
