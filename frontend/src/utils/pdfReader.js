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

// ----------------------------------------------------------------- V9.6.2: biblioteca (pdf.js + destaque)

// Texto comparável: minúsculas, sem acento, sem pontuação, espaços únicos.
export function plainText(text) {
  return String(text || "")
    .normalize("NFD").replace(/[\u0300-\u036f]/g, "")
    .toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
}

// Quais pedaços de texto da página (items do pdf.js: [{str}]) formam o trecho. Devolve os índices (vazio = não achou).
// O pdf.js parte as linhas em pedaços e às vezes separa as palavras de outro jeito: compara sem espaços, acentos e
// pontuação, e se o trecho inteiro não aparece tenta o começo dele (as primeiras 8 palavras).
export function highlightItems(items, quote) {
  const target = plainText(quote).replace(/ /g, "");
  if (!target || !Array.isArray(items) || !items.length) return [];
  let joined = "";
  const owner = [];
  items.forEach((it, i) => {
    const piece = plainText(it?.str).replace(/ /g, "");
    joined += piece;
    for (let k = 0; k < piece.length; k += 1) owner.push(i);
  });
  const tries = [target, plainText(quote).split(" ").slice(0, 8).join("")];
  for (const t of tries) {
    if (t.length < 4) continue;
    const at = joined.indexOf(t);
    if (at >= 0) return [...new Set(owner.slice(at, at + t.length))];
  }
  return [];
}

// Caixa (em pixels da tela) de um pedaço de texto do pdf.js, dado o transform da página (viewport.transform).
export function itemBox(item, viewportTransform, scale) {
  const [a, b, c, d, e, f] = viewportTransform;
  const [ia, ib, ic, id, ie, iff] = item.transform;
  // multiplica as duas matrizes (o mesmo que pdfjs.Util.transform)
  const m = [a * ia + c * ib, b * ia + d * ib, a * ic + c * id, b * ic + d * id,
    a * ie + c * iff + e, b * ie + d * iff + f];
  const h = Math.hypot(m[2], m[3]) || 10;
  return { left: m[4], top: m[5] - h, width: Math.max(4, (item.width || 0) * scale), height: h * 1.15 };
}

// Texto da criação para copiar (título, resumo, seções e páginas do livro).
export function creationText(version, bookName = "") {
  if (!version) return "";
  const lines = [version.titulo || "", version.resumo || "", ""];
  for (const s of version.secoes || []) lines.push(`${(s.titulo || "").toUpperCase()}`, s.texto || "", "");
  if (version.paginas?.length) lines.push(`Com base em ${bookName || "o livro"}, páginas ${version.paginas.join(", ")}.`);
  return lines.join("\n").replace(/\n{3,}/g, "\n\n").trim();
}

// "há 5 min" etc. para a lista de versões
export function shortWhen(iso, now = Date.now()) {
  const t = Date.parse(iso || "");
  if (!t) return "";
  const min = Math.round((now - t) / 60000);
  if (min < 1) return "agora";
  if (min < 60) return `há ${min} min`;
  const h = Math.round(min / 60);
  if (h < 24) return `há ${h} h`;
  return new Date(t).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
}
