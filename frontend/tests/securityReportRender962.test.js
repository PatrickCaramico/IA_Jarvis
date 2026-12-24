// V9.6.2: o relatório de segurança MONTA de verdade (React no servidor), com e sem a pergunta "Era o senhor?".
// O PR #159 deixou a contagem dos 15 s acima da variável que ela lê; o componente quebrava ao abrir e a central
// mostrava "Esta parte não carregou". Os testes de funções puras não pegavam isso: este monta o componente.
import test from "node:test";
import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL, fileURLToPath } from "node:url";
import { build } from "esbuild";
import { createElement } from "react";
import { renderToString } from "react-dom/server";

const ROOT = fileURLToPath(new URL("..", import.meta.url));

let cached = null;

async function loadReport() {
  if (cached) return cached;
  // dentro do projeto, para o "react" de fora do pacote ser achado no node_modules
  const dir = join(ROOT, "node_modules", ".cache", "jarvis-tests");
  mkdirSync(dir, { recursive: true });
  const out = join(dir, `SecurityReport-${process.pid}.mjs`);
  await build({
    entryPoints: [join(ROOT, "src/components/SecurityReport.jsx")],
    bundle: true,
    format: "esm",
    platform: "node",
    outfile: out,
    jsx: "automatic",
    loader: { ".jsx": "jsx", ".js": "jsx" },
    external: ["react", "react/jsx-runtime"],
    logLevel: "silent",
    plugins: [{
      // createPortal precisa do document; no servidor, desenha no lugar
      name: "portal-no-lugar",
      setup(b) {
        b.onResolve({ filter: /^react-dom$/ }, () => ({ path: "react-dom-shim", namespace: "shim" }));
        b.onLoad({ filter: /.*/, namespace: "shim" }, () => ({ contents: "export const createPortal = (el) => el;", loader: "js" }));
      },
    }],
  });
  cached = (await import(pathToFileURL(out).href)).default;
  return cached;
}

const api = () => Promise.resolve({});
globalThis.document = globalThis.document || { body: {} };

test("monta sem novidade e sem fechar sozinho", async () => {
  const SecurityReport = await loadReport();
  const html = renderToString(createElement(SecurityReport, { api, onClose() {}, initial: { events: [], unseen: 0, guard: {} } }));
  assert.match(html, /<h2>Segurança<\/h2>/);
  assert.doesNotMatch(html, /Fecha sozinho/);
});

test("aberto sozinho: conta os 15 s", async () => {
  const SecurityReport = await loadReport();
  const initial = { events: [{ id: "a1", kind: "otimizacao", new: true, label: "Otimização", text: "x", at: "2026-12-16T10:00:00" }], unseen: 1, guard: {} };
  const html = renderToString(createElement(SecurityReport, { api, onClose() {}, initial, autoClose: true }));
  assert.match(html, /Fecha sozinho em 15 s/);
});

test("com foto de quem tentou entrar: pergunta e espera a resposta", async () => {
  const SecurityReport = await loadReport();
  const initial = { events: [
    { id: "b2", kind: "intruso", new: true, label: "Pessoa não reconhecida", text: "Alguém às 16:19.", at: "2026-12-16T16:19:00", photo_b64: "AAAA" },
  ], unseen: 1, guard: {} };
  const html = renderToString(createElement(SecurityReport, { api, onClose() {}, initial, autoClose: true }));
  assert.match(html, /Era o senhor\?/);
  assert.match(html, /ERA EU/);
  assert.match(html, /NÃO ERA EU/);
  assert.match(html, /Esperando a sua resposta/);
  assert.equal((html.match(/Alguém às 16:19\./g) || []).length, 1); // a foto em destaque não se repete na lista
});
