// V9.6.2: o que a central faz com a decisão do PC ao entrar (/api/briefing/entry).
// Antes, "briefing" rodava o briefing inteiro logo depois do desbloqueio (em 04/12, o "boa noite" começou sozinho
// 28 s depois do rosto) e "ask" perguntava se repetia. Agora entrar só pode render uma saudação curta: o briefing
// vem quando o senhor pede ("bom dia", "boa noite"...) ou numa rotina que ele marcou.

/** Texto para falar ao entrar, ou null (silêncio). Nunca devolve um comando de briefing. */
export function entryGreetingText(decision, { silent = false } = {}) {
  if (silent || !decision || decision.action !== "greet") return null;
  const text = typeof decision.text === "string" ? decision.text.trim() : "";
  return text || null;
}
