// V9.6.2: lógica do cartão MISSÃO (components/MissionCard.jsx). O PC manda {type: "mission", mission} a cada
// mudança (backend/core/missions/runner.py: view). Tudo aqui é puro para dar para testar (tests/mission.test.js).

// Selo de cada passo pela permissão da Skill
export const BADGES = {
  read: { icon: "🔵", label: "consulta" },
  action: { icon: "🟡", label: "ação" },
  critical: { icon: "🔴", label: "precisa de sim" },
};

export function badgeOf(permission) {
  return BADGES[permission] || BADGES.action;
}

// Situação de cada passo (mesmos nomes do backend: core/missions/state.py)
const STEP_MARKS = {
  ok: { mark: "✓", tone: "ok", label: "feito" },
  rodando: { mark: "⏳", tone: "run", label: "rodando" },
  esperando_sim: { mark: "⏳", tone: "ask", label: "esperando o seu sim" },
  falhou: { mark: "✕", tone: "fail", label: "não deu certo" },
  interrompido: { mark: "✕", tone: "fail", label: "interrompido" },
  pulado: { mark: "–", tone: "skip", label: "pulado" },
  pendente: { mark: "", tone: "wait", label: "na fila" },
};

export function stepMark(step) {
  const found = STEP_MARKS[step?.status] || STEP_MARKS.pendente;
  return { ...found, mark: found.mark || String(step?.n ?? "") };
}

const HEADLINES = {
  planejada: "PLANEJADA",
  rodando: "EM ANDAMENTO",
  esperando_sim: "ESPERANDO SEU SIM",
  pausada: "PAUSADA",
  parada: "PARADA",
  concluida: "CONCLUÍDA",
  falhou: "INTERROMPIDA",
  cancelada: "CANCELADA",
};

export function headline(mission) {
  return HEADLINES[mission?.status] || "MISSÃO";
}

const LIVE = new Set(["planejada", "rodando", "esperando_sim", "pausada", "parada"]);

export function isLive(mission) {
  return Boolean(mission && LIVE.has(mission.status));
}

export function progress(mission) {
  const steps = Array.isArray(mission?.passos) ? mission.passos : [];
  const total = steps.length;
  const done = steps.filter((s) => s.status === "ok").length;
  const pct = total ? Math.round((done / total) * 100) : 0;
  return { done, total, pct, text: total ? `${done} de ${total}` : "" };
}

// Botões: PAUSAR (rodando ou esperando o sim), CONTINUAR (pausada ou parada), CANCELAR (enquanto viva).
// Cada um manda a mesma frase que o usuário diria (o backend trata pelas Skills de missão).
export const COMMANDS = {
  pause: "pausa a missão",
  resume: "continua a missão",
  cancel: "cancela a missão",
};

export function actionsFor(mission) {
  if (!isLive(mission)) return [];
  const paused = mission.status === "pausada" || mission.status === "parada";
  return [paused ? "resume" : "pause", "cancel"];
}

export const ACTION_LABELS = { pause: "PAUSAR", resume: "CONTINUAR", cancel: "CANCELAR" };

// Missão terminada some sozinha depois de um tempo (o relatório já foi falado)
export const HIDE_AFTER_MS = 45_000;

export function shouldHide(mission, finishedAt, now = Date.now()) {
  if (!mission) return true;
  if (isLive(mission)) return false;
  return Boolean(finishedAt) && now - finishedAt >= HIDE_AFTER_MS;
}

// Junta o evento novo com o que está na tela: outra missão substitui; a mesma atualiza.
// Evento sem id ou com passos inválidos é ignorado (a tela nunca quebra por um evento estranho).
export function mergeMission(current, incoming) {
  if (!incoming || typeof incoming !== "object" || !incoming.id || !Array.isArray(incoming.passos)) return current;
  return { ...incoming, passos: incoming.passos.slice(0, 12) };
}
