// V9.6.8: os cartões na segunda tela, num navegador de verdade: a janela deles e a central que fica livre.
import { after, afterEach, before, test } from "node:test";
import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { abrirNavegador, espera, programa } from "./navegador/navegador.mjs";
import { PIN, abrirServidor } from "./navegador/servidor.mjs";

const RAIZ = fileURLToPath(new URL("..", import.meta.url));
const opcoes = programa() || process.env.CI ? {} : { skip: "sem Edge nem Chrome neste computador" };
const caso = (nome, fn) => test(nome, { timeout: 60_000, ...opcoes }, fn);
const foto = async (nome) => process.env.FOTOS && writeFileSync(path.join(process.env.FOTOS, `${nome}.png`), await p.foto());

let pasta, pc, nav, p;
before(async () => {
  if (opcoes.skip) return;
  pasta = mkdtempSync(path.join(tmpdir(), "jarvis-telao-"));
  pc = await abrirServidor(pasta);
  await promisify(execFile)(process.execPath, [path.join(RAIZ, "node_modules/vite/bin/vite.js"), "build", "--outDir", pasta, "--emptyOutDir", "--minify", "false"],
    { cwd: RAIZ, env: { ...process.env, NODE_ENV: "production", VITE_API_URL: pc.url }, maxBuffer: 1e8 });
  nav = await abrirNavegador();
}, { timeout: 180_000 });
after(async () => {
  await nav?.fechar();
  await pc?.fechar();
  if (pasta) rmSync(pasta, { recursive: true, force: true, maxRetries: 5 });
});
afterEach(async () => { await p?.fechar().catch(() => {}); p = null; });

const CLIMA = { kind: "weather", label: "PANORAMA · CLIMA", title: "São Paulo", temperature: 27, minimum: 19, maximum: 30 };
const AGENDA = { kind: "agenda", label: "AGENDA · HOJE", title: "1 compromisso", items: [{ time: "10:00", title: "Dentista" }], more: 0 };
const TABS = [{ id: "clima", label: "Clima" }, { id: "agenda", label: "Agenda" }];
const INICIO = { type: "briefing_start", mode: "morning", title: "Bom dia", tabs: TABS, greeting: "Bom dia", opening: "PANORAMA", opening_sub: "", text: "Bom dia, senhor.", total: 2, plan: [CLIMA, AGENDA] };
const PASSO = { type: "briefing_step", index: 0, total: 2, tab: "clima", progress: "Clima", card: CLIMA, text: "Vai fazer sol." };
const FORA = { type: "telao", na_tela: true, motivo: "", lado: "esquerda", animado: true };
const PALCO = `document.querySelector(".hl-root .bf-stage")`;
const FAIXA = `document.querySelector(".tl-faixa")`;

const central = async (semMovimento = false) => {
  pc.zerar({ extra: { "/api/telao/trazer": { ok: true }, "/api/briefing/skip": { status: "ok" } } });
  p = await nav.pagina(pc.url, { semMovimento });
  await p.ate(`[...document.querySelectorAll(".bl-btn")].some((b) => b.textContent.includes("Digitar o PIN"))`);
  for (let i = 0; i < 200 && !pc.pedidos.includes("POST /api/auth/verify"); i += 1) await espera(25);
  await espera(pc.demoraRosto + 100); // a primeira leitura do rosto termina sem ver ninguém
  await p.digita(PIN);
  await p.tecla("Enter");
  await p.ate(`document.querySelector(".hl-root") && !document.querySelector(".db-root")`);
};

caso("central: com os cartões na outra tela, ela fica livre e o botão os traz de volta", async () => {
  await central();
  pc.avisar(INICIO);
  await p.ate(PALCO);
  pc.avisar(FORA);
  await p.ate(`${FAIXA} && !${PALCO}`);
  assert.equal(await p.ver(`document.querySelectorAll(".tl-voo span").length`), 4);
  assert.equal(await p.ver(`document.querySelector(".hl-root").classList.contains("hl-briefing")`), false);
  assert.match(await p.ver(`${FAIXA}.textContent`), /tela da esquerda/);
  await foto("central_fora");
  pc.avisar(PASSO); // a fala segue: nada volta sozinho para a central
  await p.ver(`new Promise((r) => setTimeout(r, 300))`);
  assert.equal(await p.ver(`Boolean(${PALCO})`), false);
  await p.clica("Trazer para cá");
  for (let i = 0; i < 200 && !pc.pedidos.includes("POST /api/telao/trazer"); i += 1) await espera(25);
  assert.ok(pc.pedidos.includes("POST /api/telao/trazer"), "o clique não chegou ao botão");
  await p.ate(`${PALCO} && !${FAIXA}`);
  assert.match(await p.ver(`${PALCO}.textContent`), /São Paulo/);
});

caso("central: a seta do teclado não pula o assunto com os cartões na outra tela", async () => {
  await central();
  pc.avisar(INICIO);
  pc.avisar(FORA);
  await p.ate(FAIXA);
  await p.ver(`window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }))`);
  await p.ver(`new Promise((r) => setTimeout(r, 200))`);
  assert.ok(!pc.pedidos.includes("POST /api/briefing/skip"));
  await p.clica("Próximo");
  await p.ver(`new Promise((r) => setTimeout(r, 200))`);
  assert.ok(pc.pedidos.includes("POST /api/briefing/skip"));
});

caso("central: fim apaga tudo, impedimento devolve o palco, fechado oferece ver aqui", async () => {
  await central();
  pc.avisar(INICIO);
  pc.avisar(PASSO);
  pc.avisar(FORA);
  await p.ate(FAIXA);
  pc.avisar({ ...FORA, na_tela: false, motivo: "fechado" });
  await p.ate(`${FAIXA}?.textContent.includes("Cartões fechados")`);
  assert.equal(await p.ver(`Boolean(${PALCO})`), false);
  await p.clica("Ver aqui");
  await p.ate(PALCO);
  pc.avisar(FORA);
  await p.ate(FAIXA);
  pc.avisar({ ...FORA, na_tela: false, motivo: "impedido" });
  await p.ate(`${PALCO} && !${FAIXA}`);
  pc.avisar(FORA);
  await p.ate(FAIXA);
  pc.avisar({ ...FORA, na_tela: false, motivo: "fim" });
  await p.ate(`!${PALCO} && !${FAIXA}`);
});

caso("central: animação desligada ou movimento reduzido não voa nada", async () => {
  await central();
  pc.avisar(INICIO);
  pc.avisar({ ...FORA, animado: false });
  await p.ate(FAIXA);
  assert.equal(await p.ver(`Boolean(document.querySelector(".tl-voo"))`), false);
});

const janela = async (resposta) => {
  pc.zerar({ aberta: true, extra: { "/api/telao": resposta, "/api/telao/fechar": { ok: true }, "/api/telao/trazer": { ok: true }, "/api/briefing/skip": { status: "ok" } } });
  p = await nav.pagina(`${pc.url}/?telao=7`, { largura: 1100, altura: 677 });
};
const BRIEFING = { aberto: true, id: 7, tipo: "briefing", lado: "esquerda", animado: true,
  briefing: { phase: "running", mode: "morning", tabs: TABS, activeTab: "agenda", index: 1, total: 2, opening: "PANORAMA", progress: "Agenda", speech: "Um compromisso.", plan: [CLIMA, AGENDA], cards: [CLIMA, AGENDA], current: AGENDA } };

caso("janela: mostra o assunto da vez, os botões cabem e clicar no vazio fecha", async () => {
  await janela(BRIEFING);
  await p.ate(`document.querySelector(".tl .bf-focus-slot")?.textContent.includes("Dentista")`);
  await foto("janela");
  assert.equal(await p.ver(`document.body.textContent.includes("ou aperte")`), false); // ela não recebe o teclado
  assert.equal(await p.ver(`[...document.querySelectorAll(".tl button")].every((b) => { const r = b.getBoundingClientRect(); return r.width && r.top >= 0 && r.bottom <= innerHeight; })`), true);
  assert.equal(await p.ver(`(() => { const a = document.querySelector(".bf-skip").getBoundingClientRect(), b = document.querySelector(".tl-acoes").getBoundingClientRect(); return a.bottom <= b.top; })()`), true);
  await p.clica("PRÓXIMO");
  await p.ver(`new Promise((r) => setTimeout(r, 200))`);
  assert.ok(pc.pedidos.includes("POST /api/briefing/skip") && !pc.pedidos.includes("POST /api/telao/fechar"));
  await p.ver(`document.querySelector(".tl").click()`);
  await p.ver(`new Promise((r) => setTimeout(r, 200))`);
  assert.ok(pc.pedidos.includes("POST /api/telao/fechar"));
});

caso("janela: acabou ou o PC sumiu, ela pede para fechar a si mesma", async () => {
  await janela({ ...BRIEFING });
  await p.ate(`document.querySelector(".tl .bf-stage")`);
  await p.ver(`window.pywebview = { api: { telao_fim: (n) => { window.__fim = n; } } }`);
  pc.extra["/api/telao"] = { aberto: false };
  await p.ate(`window.__fim === 7 && !document.querySelector(".bf-stage")`);
});

caso("janela: a novidade cabe na janelinha", async () => {
  await janela({ aberto: true, id: 7, tipo: "novidade", lado: "esquerda", animado: true, critica: true, titulo: "segurança", texto: "Movimento percebido na câmera da sala. ".repeat(6) });
  await p.tamanho(460, 150);
  await p.ate(`document.querySelector(".tl-novidade")`);
  await foto("novidade");
  assert.equal(await p.ver(`(() => { const r = document.querySelector(".tl-novidade p").getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()`), true);
});
