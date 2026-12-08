// V9.6.2: leitor de PDF da conversa (central e Modo Desk). Regras puras, testadas em tests/pdfReader962.test.js.

export const PDF_MAX_MB = 40;

export function isPdfFile(file) {
  if (!file) return false;
  return file.type === "application/pdf" || /\.pdf$/i.test(file.name || "");
}

// Problema do arquivo antes de enviar (frase pronta) ou "" se está tudo certo.
export function pdfFileProblem(file) {
  if (!isPdfFile(file)) return "Escolha um arquivo PDF, senhor.";
  if (file.size > PDF_MAX_MB * 1024 * 1024) return `Esse PDF é grande demais. O limite é de ${PDF_MAX_MB} MB.`;
  return "";
}

// Endereço do visualizador do próprio navegador já na página certa (o leitor do Chrome/Edge entende #page=N).
export function pdfPageUrl(blobUrl, page) {
  if (!blobUrl) return "";
  return `${blobUrl}#page=${Math.max(1, Number(page) || 1)}&view=FitH`;
}

export const PDF_IDLE = { status: "abrindo", nome: "", paginas: 0, pagina: 1, trecho: "", erro: "", resumo: null };

// Junta um evento do backend ({"type": "pdf_leitura", status, pagina, paginas, texto}) ao estado da janela.
// "pdf_resumo" ({resumo, assuntos}) guarda o resumo com os principais assuntos (feito no fim da leitura ou no ✦ RESUMO).
export function applyPdfEvent(state, msg) {
  if (msg?.type === "pdf_resumo") {
    return { ...state, resumo: { texto: msg.resumo || "", assuntos: Array.isArray(msg.assuntos) ? msg.assuntos : [] } };
  }
  if (!msg || msg.type !== "pdf_leitura") return state;
  const next = { ...state, status: msg.status || state.status };
  if (msg.pagina) next.pagina = msg.pagina;
  if (msg.paginas) next.paginas = msg.paginas;
  if (msg.status === "lendo") next.trecho = msg.texto || "";
  if (msg.status === "fim") next.trecho = "";
  return next;
}

// Linha de situação embaixo do título.
export function pdfStatusText(state) {
  switch (state.status) {
    case "abrindo": return "Abrindo o documento…";
    case "lendo": return `Lendo a página ${state.pagina} de ${state.paginas}`;
    case "parado": return `Pausado na página ${state.pagina}`;
    case "resumindo": return "Leitura concluída · preparando o resumo…";
    case "fim": return "Leitura concluída";
    case "erro": return state.erro || "A leitura parou por um erro.";
    default: return `${state.paginas} ${state.paginas === 1 ? "página" : "páginas"}`;
  }
}

export function clampPage(page, total) {
  const n = Math.round(Number(page) || 1);
  return Math.min(Math.max(1, n), Math.max(1, total || 1));
}
