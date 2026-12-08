// V9.6.2: Início do Modo Desk / painel da ilha com o resumo do dia (puro, testado em tests/deskHome962.test.js).
// Antes, no painel da ilha (~1000x600), o Início mostrava a conversa vazia no meio, uma coluna vazia ao lado e nada
// do dia (agenda, clima, tarefas) sem rolar. E o painel reabria na última seção visitada, inclusive nos atalhos de
// configuração ("Proteção com rosto", "Voz", "Celular e agendas"): o usuário via um cartão sozinho numa tela vazia
// e achava que era o Início, porque o item marcado ficava escondido na rolagem do menu.
import { weatherScene } from "./lockExtras.js";
import { micMode } from "./micMode.js";

// Seções que são só um atalho para as configurações da janela grande: não reabrem sozinhas.
export const SHORTCUT_SECTIONS = ["voz", "celular", "rosto"];

/** A seção em que o painel abre: a última visitada, menos os atalhos (e o que não existe mais) → Início. */
export function initialSection(saved, known = []) {
  const s = String(saved || "");
  if (!s || SHORTCUT_SECTIONS.includes(s)) return "inicio";
  if (known.length && !known.includes(s)) return "inicio";
  return s;
}

const DIAS = ["domingo", "segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado"];
const MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];

/** "terça-feira, 8 de dezembro" */
export function homeDate(d = new Date()) {
  return `${DIAS[d.getDay()]}, ${d.getDate()} de ${MESES[d.getMonth()]}`;
}

const SCENE_ICON = { sun: "☀", night: "🌙", partly: "⛅", "partly-night": "☁", cloud: "☁", fog: "🌫", rain: "🌧", storm: "⛈", snow: "❄" };

/** Clima em uma linha para o cartão do dia. null quando o PC não respondeu. */
export function weatherBrief(w, now = new Date()) {
  if (!w || typeof w.temperature !== "number") return null;
  const parts = [];
  if (typeof w.maximum === "number" && typeof w.minimum === "number") parts.push(`${w.maximum}° / ${w.minimum}°`);
  if (typeof w.rain_probability === "number" && w.rain_probability >= 30) parts.push(`chuva ${w.rain_probability}%`);
  return {
    icon: SCENE_ICON[weatherScene(w, now)] || "☁",
    temp: `${w.temperature}°`,
    text: w.description ? w.description.charAt(0).toUpperCase() + w.description.slice(1) : "Tempo variável",
    detail: parts.join(" · "),
    place: w.place || "",
  };
}

/** Tarefas ainda não concluídas (as primeiras `n`). */
export function pendingTasks(tasks, n = 3) {
  const list = Array.isArray(tasks) ? tasks : tasks?.tasks || [];
  const pend = list.filter((t) => t && !t.concluida);
  return { total: pend.length, items: pend.slice(0, n) };
}

/** Frase curta do dia, embaixo da saudação: "2 compromissos hoje · 2 tarefas pendentes". */
export function daySummary({ agenda = [], tasksPending = 0, habits = null } = {}) {
  const today = (agenda || []).filter((i) => String(i?.label || "").startsWith("Hoje"));
  const bits = [];
  if (today.length) bits.push(`${today.length} ${today.length === 1 ? "compromisso" : "compromissos"} hoje`);
  if (tasksPending) bits.push(`${tasksPending} ${tasksPending === 1 ? "tarefa pendente" : "tarefas pendentes"}`);
  if (habits && habits.total) bits.push(`hábitos ${habits.feitos_hoje}/${habits.total}`);
  return bits.length ? bits.join(" · ") : "Dia livre por enquanto. Peça o que precisar.";
}

// Microfone: o chip rápido do Início (o mesmo modo das Configurações → Voz).
export const MIC_CHIP = {
  palavra: { icon: "👂", label: "Ouvindo só “Jarvis”", short: "“Jarvis”" },
  botao: { icon: "🎙", label: "Microfone só no botão", short: "Botão" },
  sempre: { icon: "🔴", label: "Microfone sempre ligado", short: "Sempre" },
};

export function micChip(prefs) {
  const mode = micMode(prefs);
  return { mode, ...MIC_CHIP[mode] };
}

// Sugestões da conversa vazia (um toque manda a frase).
export const CHAT_SUGGESTIONS = [
  ["☁", "Como está o tempo?"],
  ["📅", "O que eu tenho hoje?"],
  ["♫", "Toca minha playlist"],
  ["🖥", "Como está o PC?"],
];

/** A última resposta do JARVIS no histórico (para a barra de pergunta rápida das outras seções do painel). */
export function lastReply(log) {
  const list = Array.isArray(log) ? log : [];
  for (let i = list.length - 1; i >= 0; i -= 1) {
    const m = list[i];
    if (m?.role === "jarvis" || m?.role === "error") return m.text ? { text: m.text, error: m.role === "error" } : null;
    if (m?.role === "user") return null; // perguntou depois da última resposta: ainda esperando
  }
  return null;
}

// V9.6.2: botão de atualizar no próprio Início (também no painel da ilha, que antes não tinha como atualizar).
// phase: "idle" (não conferiu) | "checking" | "latest" | "available" | "updating" | "restarting" | "slow" | "error"
export function updateRow({ phase = "idle", count = 0, latest = "", message = "" } = {}) {
  const changes = count ? ` · ${count} ${count === 1 ? "mudança" : "mudanças"}` : "";
  switch (phase) {
    case "checking": return { text: "Conferindo se tem versão nova…", button: "Conferindo…", busy: true };
    case "latest": return { text: "✓ Você está na versão mais nova.", button: "🔄 Verificar", busy: false };
    case "available": return { text: `Versão nova${latest ? ` ${latest}` : ""}${changes}.`, button: "⬆ Atualizar agora", busy: false, main: true };
    case "updating": return { text: "Baixando a versão nova…", button: "Atualizando…", busy: true };
    case "restarting": return { text: "Reiniciando o JARVIS. A tela recarrega sozinha.", button: "Reiniciando…", busy: true };
    case "slow": return { text: "Está demorando mais que o normal. Se não voltar, abra o Iniciar-JARVIS.bat no PC.", button: "🔄 Verificar", busy: false };
    case "error": return { text: message || "Não consegui conferir agora. Tente de novo.", button: "🔄 Tentar de novo", busy: false, error: true };
    default: return { text: "Confira se tem versão nova do JARVIS.", button: "🔄 Verificar", busy: false };
  }
}
