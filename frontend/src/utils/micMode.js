// V9.6.2: modo do microfone — "botao" (só no 🎙), "palavra" (só quando chamar "Jarvis") e "sempre".
// Mesma regra de backend/modules/palavra_jarvis.py (mode): sem escolha salva, quem tinha o microfone sempre ligado
// (mic_push_to_talk = false) continua assim; o resto ganha a palavra "Jarvis", o novo padrão.

export const MIC_MODES = [
  ["palavra", "Só quando eu chamar “Jarvis” (recomendado)"],
  ["botao", "Só quando eu apertar o 🎙"],
  ["sempre", "Sempre ligado (o navegador também ouve)"],
];

export const MIC_MODE_HINTS = {
  palavra: "O ouvido do PC escuta só a palavra “Jarvis”, aqui mesmo (nada vai para a internet e nada é gravado). Ao ouvir, ele responde “Às ordens, senhor.” e abre o microfone para o pedido, que fecha sozinho após 8 s de silêncio. “Jarvis, que horas são?” já executa direto, inclusive com a central bloqueada (só o que é público). Com fone Bluetooth como microfone, a música pode ficar abafada: nesse caso escolha outro microfone no botão de áudio ou use “só no 🎙”.",
  botao: "Nada fica ouvindo sozinho: o microfone abre no 🎙 e fecha ao terminar a frase. A música no fone Bluetooth nunca é atrapalhada.",
  sempre: "O navegador e o ouvido ficam ouvindo o tempo todo (conversa contínua, “Jarvis” com a central aberta). Gasta mais e o Windows pode tratar o PC como “em chamada”.",
};

export const WAKE_SENSITIVITY = [
  ["baixa", "Baixa (aciona menos sem querer)"],
  ["media", "Média"],
  ["alta", "Alta (ouve de mais longe)"],
];

export function micMode(prefs) {
  const chosen = prefs?.mic_mode;
  if (chosen === "botao" || chosen === "palavra" || chosen === "sempre") return chosen;
  return prefs?.mic_push_to_talk === false ? "sempre" : "palavra";
}

// O PATCH que troca o modo (mantém o antigo mic_push_to_talk combinando, como o backend faz).
export function micModePatch(mode) {
  return { mic_mode: mode, mic_push_to_talk: mode !== "sempre" };
}

// Texto do resultado do teste "diga Jarvis" (status de GET /api/voice/wake/test).
export function wakeTestText(status, waiting) {
  if (status?.heard) {
    const conf = typeof status.conf === "number" ? ` (certeza ${Math.round(status.conf * 100)}%)` : "";
    return `Ouvi “Jarvis”${conf}.`;
  }
  if (waiting && status?.active !== false) return "Pode falar: diga “Jarvis”…";
  return "Não ouvi. Confira se o ouvido do PC está ligado (modelo de voz instalado) e tente a sensibilidade alta.";
}

// V9.6.2: o aviso "wake_word" do backend (o ouvido do PC ouviu "Jarvis"). Antes nenhuma tela tratava esse aviso: no
// Modo Desk e no painel da ilha nada mudava até o pedido chegar, e parecia que o JARVIS não tinha ouvido. Devolve
// até quando (ms) mostrar "Ouvindo… pode falar" (0 = parar de mostrar) ou null quando o aviso não é desse tipo.
export function wakeListeningUntil(msg, now = Date.now()) {
  if (!msg || msg.type !== "wake_word") return null;
  if (msg.phase !== "listening") return 0;
  const silence = typeof msg.silence_s === "number" && msg.silence_s > 0 ? msg.silence_s : 8;
  return now + (silence + 4) * 1000; // a saudação ("Às ordens, senhor.") vem antes do prazo de silêncio
}
