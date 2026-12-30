// V9.6.8: o estado do briefing na central, só com os eventos do PC (backend/core/briefing_flow.py), em lógica pura.
//
// Antes, qualquer "em espera" encerrava o briefing na tela: um clique no 🎙 ou uma fala curta no meio, e os cartões sumiam sem
// explicação. Agora só sai com `briefing_fim`, no fim de verdade ou fechado pelo senhor; interrompido, fica `pausado`.

/** Quanto tempo parado, sem pausa anunciada, quer dizer que o PC se perdeu (reiniciou no meio, por exemplo). */
export const PERDIDO_MS = 10000;

const CAMPOS = ["title", "greeting", "opening", "opening_sub"];

/** O evento é de um briefing anterior ao que está na tela? O fim atrasado de um não fecha os cartões do seguinte. */
export const atrasado = (b, msg) => Boolean(b?.id && msg?.id && msg.id !== b.id && (msg.type !== "briefing_start" || (msg.id < b.id && !msg.volta)));

export function reduzBriefing(b, msg) {
  if (atrasado(b, msg)) return b;
  switch (msg?.type) {
    case "briefing_start": // vem duas vezes: já no pedido (`preparando`, sem a pauta) e quando tudo foi lido
      return {
        phase: "running",
        id: msg.id || 0,
        mode: msg.mode || "morning", // "evening" = fechamento do "boa noite"
        ...Object.fromEntries(CAMPOS.map((k) => [k, msg[k]])),
        tabs: msg.tabs || [],
        preparando: Boolean(msg.preparando),
        pausado: null,
        speech: msg.text || "",
        index: -1,
        total: msg.total || 0,
        plan: msg.plan || [],
        current: null,
        cards: [],
      };
    case "briefing_step": // continuando de uma pausa, o mesmo assunto vem de novo: não vira um cartão a mais
      return b ? { ...b, index: msg.index, total: msg.total, activeTab: msg.tab, progress: msg.progress, speech: msg.text || "",
        current: msg.card, cards: [...b.cards.slice(0, msg.index), msg.card], preparando: false, pausado: null } : b;
    case "briefing_pausado":
      return b?.phase === "running" ? { ...b, pausado: { em: msg.em, total: msg.total, sozinho: Boolean(msg.sozinho) } } : b;
    case "briefing_end": // sem briefing na tela, um fim que chega depois não cria um
      return b && { ...b, phase: "done", pausado: null, cards: msg.cards || [], readiness: msg.readiness, closing: msg.closing };
    case "briefing_fim":
      return null;
    default:
      return b;
  }
}

/** O que a pausa diz. Nunca um silêncio sem explicação. */
export function textoDaPausa({ em, total, sozinho }) {
  const onde = total > 1 ? ` em ${em} de ${total}` : "";
  return sozinho ? `Briefing pausado${onde}. Volto a ele assim que terminar.` : `Briefing pausado${onde}.`;
}

/** Parado sem ninguém dizer por quê: nem lendo, nem pausado. */
export const perdido = (b, jarvisState) => b?.phase === "running" && !b.pausado && jarvisState === "idle";
