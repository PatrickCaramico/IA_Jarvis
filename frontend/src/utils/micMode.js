// V9.6.3: o microfone do PC nas telas. São dois modos: "botao" (fechado; abre no 🎙, no espaço ou na tecla do app) e
// "palavra" (espera só o nome "Jarvis", reconhecido no próprio PC). O antigo "sempre" saiu: transcrevia a conversa antes
// do chamado. Mesma regra de backend/modules/palavra_jarvis.py (mode).

export const MIC_MODES = [
  ["botao", "Desligado: só no 🎙 ou na tecla"],
  ["palavra", "Esperar eu dizer “Jarvis”"],
];

export const MIC_MODE_HINTS = {
  botao: "O microfone fica fechado, e o ícone do Windows, apagado. Toque no 🎙 ou aperte espaço (P no bloqueio) para falar um pedido: ele abre, ouve e fecha.",
  palavra: "O microfone fica aberto só para reconhecer “Jarvis”, aqui no PC. O que se fala antes do nome não é gravado, transcrito nem enviado. Depois do nome ele ouve o pedido e volta a esperar. A cada vez que o senhor liga o PC, a espera começa desligada.",
};

// O que sai do PC, e quando (Configurações › Voz e microfone).
export const MIC_PRIVACY = "O áudio nunca sai do PC: o reconhecimento é local, na espera e no botão. Depois do pedido, só o texto vai para a inteligência artificial, e apenas quando o PC não resolve sozinho. No celular e em outro aparelho, quem transcreve é o próprio aparelho ou o navegador dele.";

export const WAKE_SENSITIVITY = [
  ["baixa", "Baixa (aciona menos sem querer)"],
  ["media", "Média"],
  ["alta", "Alta (ouve de mais longe)"],
];

export function micMode(prefs) {
  const chosen = prefs?.mic_mode;
  return chosen === "palavra" || chosen === "sempre" ? "palavra" : "botao";
}

/** O PATCH que troca o modo. */
export function micModePatch(mode) {
  return { mic_mode: mode, mic_push_to_talk: true };
}

const VIEWS = {
  desligado: ["Microfone desligado", "Mic desligado"],
  espera: ["Esperando “Jarvis”", "Diga “Jarvis”"],
  ouvindo: ["Ouvindo", "Ouvindo…"],
  pausado: ["Espera pausada", "Mic em pausa"],
  erro: ["Erro no microfone", "Erro no mic"],
  sem_resposta: ["Microfone: sem resposta", "Mic sem resposta"],
};

/**
 * O indicador do microfone: { id, label, short, detail, espera }. `mic` é a resposta de /api/voice/mic (ou o aviso
 * "microfone"): o que o ouvido do PC está fazendo, nunca o que a preferência diz.
 */
export function micView(mic, { connected = true, listening = false } = {}) {
  const id = !connected || !VIEWS[mic?.estado] ? "sem_resposta" : listening ? "ouvindo" : mic.estado;
  const [label, short] = VIEWS[id];
  const why = [mic?.motivo, mic?.acao].filter(Boolean).join(". ");
  const detail = id === "erro" || id === "pausado" ? why
    : id === "sem_resposta" ? "O PC não respondeu sobre o microfone."
      : id === "desligado" ? "Nada está sendo ouvido." : "";
  return { id, label, short, detail, espera: Boolean(mic?.espera_ligada) };
}

/** Texto do teste guiado (GET /api/voice/wake/test). */
export function testText(st) {
  if (!st) return "";
  if (st.erro) return st.erro;
  if (st.ativo) return st.passo === null || st.passo === undefined ? "Abrindo o microfone…" : `Diga: “${st.resultados[st.passo].frase}”`;
  return st.texto || "";
}

/** Uma linha por frase do teste: { frase, texto, ok } (ok null = ainda não foi a vez). */
export function testRows(st) {
  return (st?.resultados || []).map((r, i) => {
    const passou = !st.ativo ? !st.erro : st.passo !== null && st.passo !== undefined && i < st.passo;
    if (!passou && !r.ouvi) return { frase: r.frase, texto: "", ok: null };
    const certeza = r.ouvi && typeof r.conf === "number" ? ` (certeza ${Math.round(r.conf * 100)}%)` : "";
    const texto = r.nome ? (r.ouvi ? `reconheci${certeza}` : "não reconheci") : r.ouvi ? `confundi com o nome${certeza}` : "ignorei, certo";
    return { frase: r.frase, texto, ok: r.ouvi === r.nome };
  });
}

// V9.6.2: o aviso "wake_word" (o ouvido do PC ouviu "Jarvis"). Devolve até quando (ms) mostrar "Ouvindo" (0 = parar de
// mostrar) ou null quando o aviso não é desse tipo.
export function wakeListeningUntil(msg, now = Date.now()) {
  if (!msg || msg.type !== "wake_word") return null;
  if (msg.phase !== "listening") return 0;
  const silence = typeof msg.silence_s === "number" && msg.silence_s > 0 ? msg.silence_s : 8;
  return now + (silence + 4) * 1000; // "Jarvis, tá aí?" tem resposta falada antes do prazo de silêncio
}
