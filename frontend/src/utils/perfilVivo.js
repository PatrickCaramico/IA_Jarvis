// V9.6.2: regras da tela "O que eu sei de você" (perfil vivo), separadas do componente para testar com node --test.
// O backend (/api/perfil) devolve { grupos: [{id, rotulo, icone, fatos: [...]}], bloqueios, pendencias, sugestoes }.

const strip = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

/** "2026-12-07T10:00:00" -> "07/12/2026" (vazio se não for data). */
export function fmtDate(iso) {
  const m = String(iso || "").match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : "";
}

/** Como o JARVIS ficou sabendo do fato, numa linha. */
export function originText(fact) {
  const o = fact?.origem || {};
  const day = fmtDate(o.data);
  const em = day ? ` em ${day}` : "";
  const frase = String(o.frase || "").trim();
  const quote = frase ? `: “${frase.length > 80 ? `${frase.slice(0, 79)}…` : frase}”` : "";
  if (o.como === "dito") return `o senhor pediu para anotar${em}${quote}`;
  if (o.como === "tela") return `escrito nesta tela${em}`;
  if (o.como === "memoria") return `aprendido antes da versão 9.6.2${em}`;
  return `aprendi numa conversa${em}${quote}`;
}

/** Selo de confiança: confirmado (com a data) ou o quanto o JARVIS tem certeza. */
export function confidenceLabel(fact) {
  const when = fmtDate(fact?.confirmado_em);
  if (when) return { text: `confirmado em ${when}`, tone: "ok" };
  const c = Number(fact?.confianca ?? 0);
  if (c >= 0.8) return { text: "quase certo", tone: "high" };
  if (c >= 0.5) return { text: "provável", tone: "mid" };
  return { text: "incerto", tone: "low" };
}

/** Quantos fatos há nos grupos. */
export function countFacts(groups) {
  return (groups || []).reduce((n, g) => n + (g.fatos?.length || 0), 0);
}

/** Filtra na tela (sem acento): categoria escolhida e palavras da busca (todas precisam aparecer). */
export function filterGroups(groups, query = "", category = "") {
  const words = strip(query).trim().split(/\s+/).filter(Boolean);
  return (groups || [])
    .filter((g) => !category || g.id === category)
    .map((g) => ({
      ...g,
      fatos: (g.fatos || []).filter((f) => {
        const hay = strip(`${f.texto} ${g.rotulo}`);
        return words.every((w) => hay.includes(w));
      }),
    }))
    .filter((g) => g.fatos.length > 0);
}

const CREDENTIAL = /\b(senha|cpf|rg|cartao|conta bancaria|agencia|pix|token|cvv)\b/;

/** "" se pode guardar; senão o motivo (o backend confere de novo). */
export function validateFact(text) {
  const t = String(text || "").trim();
  if (t.length < 4) return "Escreva um fato com pelo menos 4 letras.";
  if (t.length > 200) return "Fato longo demais: até 200 letras.";
  if (CREDENTIAL.test(strip(t))) return "Senha, documento ou dado de banco não ficam na memória (use o cofre).";
  return "";
}

/** "hoje", "ontem", "há 3 dias", "na semana passada", "há 2 semanas" (igual à fala do JARVIS). */
export function saidWhen(iso, now = new Date()) {
  const d = new Date(String(iso || ""));
  if (Number.isNaN(d.getTime())) return "outro dia";
  const day = (x) => Date.UTC(x.getFullYear(), x.getMonth(), x.getDate());
  const days = Math.round((day(now) - day(d)) / 86400000);
  if (days <= 0) return "hoje";
  if (days === 1) return "ontem";
  if (days < 7) return `há ${days} dias`;
  if (days < 14) return "na semana passada";
  return `há ${Math.floor(days / 7)} semanas`;
}

const PENDING_STATUS = { aberta: "esperando", oferecida: "ofereci na hora", sugerida: "já sugeri" };

export function pendingStatus(p) {
  return PENDING_STATUS[p?.status] || "";
}

/** Frases de voz que a tela ensina. */
export const VOICE_HINTS = [
  "o que você sabe de mim?",
  "anota que eu gosto de café sem açúcar",
  "esquece que eu gosto de café",
  "não guarda mais isso",
  "para de sugerir isso",
];
