// V9.6.2: leitor de PDF da conversa (central e Modo Desk).
import { test } from "node:test";
import assert from "node:assert/strict";
import { PDF_IDLE, applyPdfEvent, clampPage, isPdfFile, pdfFileProblem, pdfPageUrl, pdfStatusText } from "../src/utils/pdfReader.js";

test("reconhece PDF pelo tipo ou pela extensão", () => {
  assert.equal(isPdfFile({ type: "application/pdf", name: "a" }), true);
  assert.equal(isPdfFile({ type: "", name: "Contrato.PDF" }), true);
  assert.equal(isPdfFile({ type: "image/png", name: "foto.png" }), false);
  assert.equal(isPdfFile(null), false);
});

test("recusa antes de enviar o que não é PDF ou é grande demais", () => {
  assert.match(pdfFileProblem({ type: "image/png", name: "x.png", size: 10 }), /PDF/);
  assert.match(pdfFileProblem({ type: "application/pdf", name: "x.pdf", size: 41 * 1024 * 1024 }), /40 MB/);
  assert.equal(pdfFileProblem({ type: "application/pdf", name: "x.pdf", size: 1000 }), "");
});

test("abre o visualizador já na página certa", () => {
  assert.equal(pdfPageUrl("blob:abc", 3), "blob:abc#page=3&view=FitH");
  assert.equal(pdfPageUrl("blob:abc", 0), "blob:abc#page=1&view=FitH");
  assert.equal(pdfPageUrl("", 2), "");
});

test("segue a leitura pelos eventos do backend", () => {
  let st = { ...PDF_IDLE, status: "aberto", paginas: 4 };
  st = applyPdfEvent(st, { type: "pdf_leitura", status: "lendo", pagina: 2, paginas: 4, texto: "Trecho." });
  assert.equal(st.status, "lendo");
  assert.equal(st.pagina, 2);
  assert.equal(st.trecho, "Trecho.");
  assert.equal(pdfStatusText(st), "Lendo a página 2 de 4");
  st = applyPdfEvent(st, { type: "pdf_leitura", status: "parado", pagina: 2, paginas: 4, texto: "" });
  assert.equal(pdfStatusText(st), "Pausado na página 2");
  assert.equal(st.trecho, "Trecho.");
  st = applyPdfEvent(st, { type: "pdf_leitura", status: "fim", pagina: 4, paginas: 4 });
  assert.equal(st.trecho, "");
  assert.equal(pdfStatusText(st), "Leitura concluída");
  assert.equal(applyPdfEvent(st, { type: "state" }), st);
});

test("mostra o erro com frase pronta e conta as páginas", () => {
  assert.equal(pdfStatusText({ ...PDF_IDLE, status: "erro", erro: "Esse PDF tem senha." }), "Esse PDF tem senha.");
  assert.equal(pdfStatusText({ ...PDF_IDLE, status: "aberto", paginas: 1 }), "1 página");
  assert.equal(pdfStatusText({ ...PDF_IDLE }), "Abrindo o documento…");
});

test("mantém a página dentro do documento", () => {
  assert.equal(clampPage(0, 5), 1);
  assert.equal(clampPage(9, 5), 5);
  assert.equal(clampPage("3", 5), 3);
  assert.equal(clampPage("x", 0), 1);
});

test("guarda o resumo com os principais assuntos", () => {
  let st = applyPdfEvent({ ...PDF_IDLE }, { type: "pdf_resumo", resumo: "Fala do aluguel.", assuntos: ["Valor", "Multa"] });
  assert.deepEqual(st.resumo, { texto: "Fala do aluguel.", assuntos: ["Valor", "Multa"] });
  st = applyPdfEvent(st, { type: "pdf_resumo", resumo: "Só texto." });
  assert.deepEqual(st.resumo.assuntos, []);
  assert.equal(pdfStatusText({ ...PDF_IDLE, status: "resumindo" }), "Leitura concluída · preparando o resumo…");
});
