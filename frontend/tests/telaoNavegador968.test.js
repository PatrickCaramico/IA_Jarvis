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
const caso = (nome, fn, timeout = 60_000) => test(nome, { timeout, ...opcoes }, fn);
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

const LISO = { background_style: "blueprint", fan_mode_enabled: false, modo_fa: { ativo: false }, modo_gamer: { ativo: false }, festas: null, modo: "" };
const janela = async (resposta) => {
  pc.zerar({ aberta: true, extra: { "/api/telao": resposta, "/api/telao/fechar": { ok: true }, "/api/telao/trazer": { ok: true }, "/api/briefing/skip": { status: "ok" } } });
  p = await nav.pagina(`${pc.url}/?telao=7`, { largura: 1536, altura: 826 });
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
  await p.ver(`new Promise((r) => setTimeout(r, 600))`);
  assert.ok(pc.pedidos.includes("POST /api/telao/fechar"));
});

caso("janela: o briefing inteiro passa sozinho, na ordem, sem pedir escolha, e clicar num cartão não fecha nada", async () => {
  const B = BRIEFING.briefing;
  const st = (mais) => ({ ...BRIEFING, forma: "canto", tema: LISO, briefing: { ...B, ...mais } });
  await janela(st({ index: -1, current: null, cards: [], speech: "Bom dia, senhor." }));
  await p.tamanho(480, 500);
  await p.ate(`document.querySelector(".bf-ordem")`);
  assert.equal(await p.ver(`document.querySelector(".bf-ordem").textContent`), "Começo por Clima. Depois, Agenda.");
  await foto("abertura");
  // na abertura só há os três controles opcionais: nenhum assunto é botão nem tem cursor de clique
  assert.deepEqual(await p.ver(`[...document.querySelectorAll(".tl button, .tl [role=button], .tl [tabindex]")].map((b) => b.textContent.trim())`), ["PRÓXIMO ▸", "Trazer para a central", "Fechar"]);
  assert.equal(await p.ver(`[...document.querySelectorAll(".tl :not(button)")].some((e) => getComputedStyle(e).cursor === "pointer" && !e.closest("button, a"))`), false);
  const lidos = [];
  for (const [i, card] of [CLIMA, AGENDA].entries()) { // só o PC anda: nenhum clique
    pc.extra["/api/telao"] = st({ index: i, current: card, activeTab: TABS[i].id, cards: [CLIMA, AGENDA].slice(0, i + 1) });
    await p.ate(`document.querySelector(".bf-count").textContent === "${i + 1} / 2"`);
    lidos.push(await p.ver(`document.querySelector(".bf-focus-slot .bf-title")?.textContent || document.querySelector(".bf-focus-slot").textContent`));
  }
  assert.match(lidos[0], /São Paulo/);
  assert.match(lidos[1], /1 compromisso/);
  await p.ver(`document.querySelector(".bf-focus-slot .bf-card").click(); document.querySelector(".bf-caption").click()`);
  await espera(300);
  assert.deepEqual(pc.pedidos.filter((x) => x.startsWith("POST")), []); // nem fechar, nem trazer, nem próximo
});

caso("janela: a troca de cartão é suave: nunca fica vazia, anda pouco e um movimento por cartão", async () => {
  const st = (i) => ({ ...BRIEFING, forma: "canto", tema: LISO, briefing: { ...BRIEFING.briefing, index: i, current: [CLIMA, AGENDA][i], cards: [CLIMA, AGENDA].slice(0, i + 1) } });
  await janela(st(0));
  await p.tamanho(480, 500);
  await p.ate(`document.querySelector(".bf-focus-slot")?.textContent.includes("São Paulo")`);
  await espera(700);
  const onde = () => p.ver(`(() => { const r = document.querySelector(".bf-focus-slot > .bf-card").getBoundingClientRect(); return [r.left, r.top]; })()`);
  const estava = await onde();
  // a cada quadro: quanto de cartão há na tela (o que chega mais o que sai) e onde está o novo
  await p.ver(`(() => { window.__q = []; const olha = () => { const n = document.querySelector(".bf-focus-slot"), s = document.querySelector(".bf-focus-sai");
    const o = (e) => e ? Number(getComputedStyle(e).opacity) : 0; const m = new DOMMatrix(getComputedStyle(n).transform);
    window.__q.push([Math.max(o(n), o(s)), m.e, m.a, n.textContent.includes("Dentista"), getComputedStyle(n.firstElementChild).animationName]); if (window.__q.length < 600) requestAnimationFrame(olha); }; olha(); })()`);
  pc.extra["/api/telao"] = st(1);
  await p.ate(`document.querySelector(".bf-focus-slot")?.textContent.includes("Dentista")`);
  const saiu = await p.ver(`(() => { const r = document.querySelector(".bf-focus-sai > .bf-card").getBoundingClientRect(); return [r.left, r.top]; })()`);
  estava.forEach((v, i) => assert.ok(Math.abs(v - saiu[i]) <= 2, `o cartão que sai pulou de ${estava} para ${saiu}`));
  await espera(150);
  await foto("troca");
  await espera(700);
  const q = await p.ver(`window.__q`);
  const novo = q.filter((x) => x[3]);
  assert.ok(novo.length > 10, `poucos quadros (${novo.length})`);
  assert.ok(Math.min(...q.map((x) => x[0])) > 0.35, `ficou quase vazia (${Math.min(...q.map((x) => x[0]))})`);
  assert.ok(Math.max(...novo.map((x) => Math.abs(x[1]))) <= 28 && novo.every((x) => x[2] === 1)); // desliza pouco e não muda de tamanho
  assert.ok(novo.every((x) => x[4] === "none")); // o cartão não anda por conta própria dentro do lugar dele
  assert.equal(novo.at(-1)[1], 0);
});

/** Textos à vista que ficaram cortados ou fora da janela. */
const cortados = () => p.ver(`[...document.querySelectorAll(".tl *")].filter((e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())).flatMap((e) => {
  const f = document.createRange(); f.selectNodeContents(e); const r = f.getBoundingClientRect(); if (!r.width || getComputedStyle(e).display === "none") return [];
  let c = { left: 0, top: 0, right: innerWidth, bottom: innerHeight };
  for (let x = e; x && x !== document.body; x = x.parentElement) if (getComputedStyle(x).overflow !== "visible") { const q = x.getBoundingClientRect(); c = { left: Math.max(c.left, q.left), top: Math.max(c.top, q.top), right: Math.min(c.right, q.right), bottom: Math.min(c.bottom, q.bottom) }; }
  return r.left < c.left - 2 || r.top < c.top - 2 || r.right > c.right + 2 || r.bottom > c.bottom + 2 ? [e.textContent.trim().slice(0, 30)] : []; })`);

for (const texto of [100, 130]) {
  caso(`canto: cada assunto cabe inteiro, com a letra em ${texto}%`, async () => {
    const tema = { ...LISO, a11y_text_scale: texto, a11y_reduce_motion: true };
    const st = (card, index) => ({ ...BRIEFING, forma: "canto", tema, briefing: { ...BRIEFING.briefing, index, current: card, speech: "O senhor tem dois compromissos hoje, e o primeiro começa às dez da manhã." } });
    await janela(st(AGENDA, 1));
    await p.tamanho(Math.round(480 * texto / 100), Math.round(500 * texto / 100));
    for (const [nome, card, tem] of [["agenda", { ...AGENDA, items: [...AGENDA.items, { time: "19:30", title: "Jantar com a família" }] }, "Jantar"], ["clima", { ...CLIMA, apparent: 28, rain_probability: 20, wind: 9, description: "Sol com nuvens", footer: "Open-Meteo", tip: "Leve um guarda-chuva: pode chover no fim da tarde." }, "São Paulo"],
      ["pessoal", { kind: "metrics", badge: "◈", label: "AVISO PESSOAL", title: "Aviso pessoal", items: [], footer: "O detalhe está na central" }, "Aviso pessoal"], ["noticia", { kind: "news", label: "NOTÍCIAS", title: "Games", headline: "Estúdio anuncia um jogo novo para o ano que vem", items: [], footer: "Fonte de teste" }, "Estúdio"]]) {
      pc.extra["/api/telao"] = st(card, nome === "clima" ? 0 : 1);
      await p.ate(`document.querySelector(".tl .bf-focus-slot")?.textContent.includes("${tem}")`);
      await p.ate(`document.documentElement.dataset.motion === "reduce"`);
      await espera(200);
      await foto(`canto_${nome}_${texto}`);
      assert.deepEqual(await cortados(), [], nome);
      const caixas = await p.ver(`[".bf-opening", ".bf-focus-slot > .bf-card", ".bf-caption", ".bf-controls-row", ".tl-acoes"].map((s) => { const r = document.querySelector(".tl " + s).getBoundingClientRect(); return [s, r.left, r.top, r.right, r.bottom]; })`);
      const [largura] = await p.ver(`[innerWidth]`);
      caixas.forEach(([s, l, t, r, b], i) => {
        assert.ok(l >= 0 && r <= largura - (s === ".tl-acoes" ? 0 : 8), `${nome}: ${s} passa da margem`);
        if (i) assert.ok(t >= caixas[i - 1][4] - 1, `${nome}: ${s} em cima de ${caixas[i - 1][0]}`);
      });
      for (const [t, valor] of await contraste()) assert.ok(valor >= (/[\p{L}\d]/u.test(t) ? 4.5 : 3), `"${t}" com contraste ${valor}`);
    }
    assert.equal(await p.ver(`document.getAnimations().filter((a) => a.playState === "running").length`), 0); // movimento reduzido
  });
}

caso("novidade: a urgência está escrita, cabe com a letra maior e entra como os cartões do briefing", async () => {
  const st = { aberto: true, id: 7, tipo: "novidade", forma: "canto", lado: "esquerda", animado: true, critica: true, titulo: "segurança", texto: "Movimento percebido na câmera da sala às 14:32.", tema: { ...LISO, a11y_text_scale: 130 } };
  await janela(st);
  await p.tamanho(598, 195);
  await p.ate(`document.querySelector(".tl-novidade")`);
  assert.equal(await p.ver(`getComputedStyle(document.querySelector(".tl-novidade")).animationName`), "tl-chega");
  assert.match(await p.ver(`document.querySelector(".tl-grau").textContent`), /URGENTE/);
  await espera(600);
  await foto("novidade_130");
  assert.deepEqual(await cortados(), []);
  pc.extra["/api/telao"] = { ...st, critica: false };
  await p.ate(`document.querySelector(".tl-grau").textContent.includes("IMPORTANTE")`);
});

caso("central: a novidade voa para a outra tela sem mexer no que está aberto", async () => {
  await central();
  pc.avisar({ ...FORA, tipo: "novidade" });
  await p.ate(`document.querySelectorAll(".tl-voo span").length === 1`);
  assert.equal(await p.ver(`Boolean(${FAIXA})`), false);
  await p.ate(`!document.querySelector(".tl-voo")`); // pousou: sai da página
  pc.avisar({ ...FORA, tipo: "novidade" });
  await p.ate(`document.querySelectorAll(".tl-voo span").length === 1`); // e a próxima voa de novo
});

caso("ilha: um engasgo do PC não fecha os cartões, e na volta ela pede a mesma janela de novo", async () => {
  const pedido = { id: 3, monitor: "S", tipo: "briefing", forma: "cheia", texto: 100 };
  pc.zerar({ extra: { "/api/desk/island": { estado: "idle", ilha: {}, telao: pedido } } });
  p = await nav.pagina(`${pc.url}/?ilha=1`);
  await p.ate(`document.querySelector("#root")?.children.length`);
  await p.ver(`window.__p = []; window.pywebview = { api: { telao: (x) => window.__p.push(x && x.id) } }`);
  await espera(1500); // a primeira resposta pode chegar só agora, e o pedido dela é normal
  await p.ver(`window.__p = []`);
  delete pc.extra["/api/desk/island"];
  await espera(3500); // mais de uma consulta sem resposta
  assert.deepEqual(await p.ver(`window.__p`), []); // antes, a primeira falha já mandava fechar
  pc.extra["/api/desk/island"] = { estado: "idle", ilha: {}, telao: pedido };
  await p.ate(`window.__p.at(-1) === 3`);
});

caso("janela: acabou ou o PC sumiu, ela pede para fechar a si mesma", async () => {
  await janela({ ...BRIEFING });
  await p.ate(`document.querySelector(".tl .bf-stage")`);
  await p.ver(`window.pywebview = { api: { telao_fim: (n) => { window.__fim = n; } } }`);
  pc.extra["/api/telao"] = { aberto: false };
  await p.ate(`window.__fim === 7 && !document.querySelector(".bf-stage")`);
});

caso("janela: um engasgo não derruba os cartões; ela só conta como vista depois que o app confirma", async () => {
  await janela({ ...BRIEFING });
  await p.ate(`document.querySelector(".tl .bf-stage")`);
  await p.ver(`window.__v = 0; window.pywebview = { api: { telao_fim: (n) => { window.__fim = n; }, telao_visivel: async () => { window.__v += 1; return true; } } }`);
  await p.ate(`window.__v === 1`);
  pc.cala = ["/api/telao"]; // o PC para de responder por um instante
  await espera(1500);
  assert.equal(await p.ver(`Boolean(document.querySelector(".tl .bf-stage")) && window.__fim === undefined`), true);
  pc.cala = [];
  pc.extra["/api/telao"] = { ...BRIEFING, briefing: { ...BRIEFING.briefing, speech: "Voltei." } };
  await p.ate(`document.querySelector(".bf-caption").textContent === "Voltei."`);
  assert.equal(await p.ver(`window.__v`), 1);
});

caso("janela: pausado, diz onde parou e oferece continuar; preparando, o lugar dos cartões já está lá", async () => {
  const tema = { ...LISO, a11y_reduce_motion: true };
  const st = (mais) => ({ ...BRIEFING, forma: "canto", tema, briefing: { ...BRIEFING.briefing, ...mais } });
  await janela(st({ index: -1, current: null, cards: [], plan: [], tabs: [], total: 0, preparando: true, opening: "BRIEFING", speech: "Bom dia, senhor." }));
  await p.tamanho(480, 500);
  await p.ate(`document.querySelectorAll(".bf-vazios i").length === 3`);
  assert.deepEqual(await cortados(), []);
  await foto("preparando");
  pc.extra["/api/telao"] = st({ pausado: { em: 2, total: 2, sozinho: false } });
  pc.extra["/api/briefing/continuar"] = { ok: true };
  await p.ate(`document.querySelector(".bf-caption")?.textContent === "Briefing pausado em 2 de 2."`);
  await foto("pausado");
  assert.deepEqual(await cortados(), []);
  assert.equal(await p.ver(`document.querySelectorAll(".bf-passos i").length`), 2);
  assert.equal(await p.ver(`Boolean(document.querySelector(".bf-skip"))`), false);
  await p.clica("Continuar");
  await espera(200);
  assert.ok(pc.pedidos.includes("POST /api/briefing/continuar") && !pc.pedidos.includes("POST /api/telao/fechar"));
});

caso("central: fechado na outra tela, o briefing seguinte aparece aqui; em espera não o apaga; pausado, a faixa continua", async () => {
  await central();
  pc.avisar(INICIO);
  pc.avisar(FORA);
  await p.ate(FAIXA);
  pc.avisar({ ...FORA, na_tela: false, motivo: "fechado" });
  await p.ate(`${FAIXA}?.textContent.includes("Cartões fechados")`);
  pc.avisar({ ...INICIO, preparando: true, plan: [], tabs: [], total: 0 }); // e nenhum aviso telao: está impedido de ir para lá
  await p.ate(`${PALCO} && !${FAIXA}`);
  pc.avisar(INICIO);
  pc.avisar(PASSO);
  pc.avisar({ type: "state", state: "idle" });
  await espera(300);
  assert.equal(await p.ver(`Boolean(${PALCO})`), true);
  pc.avisar(FORA);
  pc.avisar({ type: "briefing_pausado", em: 1, total: 2, sozinho: false });
  await p.ate(`${FAIXA}?.textContent.includes("Briefing pausado em 1 de 2.")`);
  pc.extra["/api/briefing/continuar"] = { ok: true };
  await p.clica("Continuar");
  await espera(200);
  assert.ok(pc.pedidos.includes("POST /api/briefing/continuar"));
  pc.avisar({ type: "briefing_fim" });
  await p.ate(`!${FAIXA} && !${PALCO}`);
});

caso("janela: a novidade cabe na janelinha", async () => {
  await janela({ aberto: true, id: 7, tipo: "novidade", lado: "esquerda", animado: true, critica: true, titulo: "segurança", texto: "Movimento percebido na câmera da sala. ".repeat(6) });
  await p.tamanho(460, 150);
  await p.ate(`document.querySelector(".tl-novidade")`);
  await foto("novidade");
  assert.equal(await p.ver(`(() => { const r = document.querySelector(".tl-novidade p").getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()`), true);
});

// ---- o papel de parede ----
const TEMAS = [
  ["planta de manhã", {}, "manha"], ["planta à tarde", {}, "tarde"], ["planta à noite", {}, "noite"], ["planta de madrugada", {}, "madrugada"],
  ["universo", { background_style: "space" }, "noite"], ["clássico", { background_style: "classic" }, "tarde"],
  ["torcedor", { fan_mode_enabled: true, fan_team: "palmeiras" }, "tarde"], ["torcedor no clássico", { background_style: "classic", fan_mode_enabled: true, fan_team: "palmeiras" }, "tarde"],
  ["Modo Fã", { modo_fa: { ativo: true } }, "tarde"], ["alto contraste", { a11y_high_contrast: true }, "tarde"],
  ["Natal", { festas: { ativo: true, natal: ["01-01", "12-30"], ano_novo: ["12-31", "12-31"], desligado: "" } }, "noite"],
];
/** O pior contraste de cada texto à vista contra o que está de fato pintado atrás dele (foto sem as letras). */
const contraste = async () => {
  await p.ver(`(() => { const lum = (r, g, b) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
    window.__lum = lum; window.__txt = [];
    for (const e of document.querySelectorAll(".tl *")) {
      const nos = [...e.childNodes].filter((n) => n.nodeType === 3 && n.textContent.trim());
      if (!nos.length) continue;
      let op = 1; for (let x = e; x; x = x.parentElement) op *= Number(getComputedStyle(x).opacity);
      const faixa = document.createRange(); faixa.selectNodeContents(nos[0]); const r = faixa.getBoundingClientRect();
      const cor = getComputedStyle(e).color.match(/[\\d.]+/g).map(Number);
      if (op > 0.95 && r.width > 2 && r.height > 2) window.__txt.push({ t: nos[0].textContent.trim().slice(0, 24), x: r.x, y: r.y, w: r.width, h: r.height, l: lum(...cor), a: cor[3] ?? 1 });
    }
    const s = document.createElement("style"); s.id = "semletra"; s.textContent = "* { color: transparent !important; -webkit-text-fill-color: transparent !important; text-shadow: none !important; }"; document.head.append(s); })()`);
  await espera(120);
  const png = (await p.foto()).toString("base64");
  return p.ver(`(async () => { document.getElementById("semletra").remove();
    const img = new Image(); img.src = "data:image/png;base64,${png}"; await img.decode();
    const c = document.createElement("canvas"); c.width = img.width; c.height = img.height; const g = c.getContext("2d"); g.drawImage(img, 0, 0);
    return window.__txt.filter((r) => r.x >= 0 && r.y >= 0 && r.x + r.w <= c.width && r.y + r.h <= c.height).map((r) => { const d = g.getImageData(r.x, r.y, r.w, r.h).data; const ls = [];
      for (let i = 0; i < d.length; i += 4) ls.push(window.__lum(d[i], d[i + 1], d[i + 2])); ls.sort((a, b) => a - b);
      const f = ls[Math.floor(ls.length * 0.95)]; const [m, n] = r.l > f ? [r.l, f] : [f, r.l]; return [r.t, Number(((m + 0.05) / (n + 0.05)).toFixed(2))]; }); })()`);
};

caso("fundo: igual ao da central em todos os temas, trocando com a janela aberta, e o texto se lê", async () => {
  await janela({ ...BRIEFING, animado: false, tema: LISO });
  await p.ate(`document.querySelector(".tl .bf-focus-slot")?.textContent.includes("Dentista")`);
  const vistos = new Set();
  for (const [nome, mais, hora] of TEMAS) {
    pc.extra["/api/telao"] = { ...BRIEFING, animado: false, tema: { ...LISO, ...mais } };
    await p.ver(`document.documentElement.dataset.mood = "${hora}"`);
    await espera(nome === "Natal" ? 4400 : 800); // saindo de outro modo, a festa espera 3 s
    const [papel, central, tapado] = await p.ver(`(() => { const c = document.createElement("div"); c.className = "hl-root"; c.style.transition = "none"; c.innerHTML = '<i class="hj-root"></i>'; document.body.append(c);
      const de = (e) => { const s = getComputedStyle(e); return s.backgroundImage + s.backgroundColor + s.backgroundSize + s.boxShadow; };
      const r = [de(document.querySelector(".tl-papel")), de(c)]; c.remove();
      const f = getComputedStyle(document.querySelector(".tl .bf-focus-slot > .bf-card")).backgroundImage.match(/rgba?\\([^)]+\\)/g).map((x) => Number(x.match(/[\\d.]+/g)[3] ?? 1));
      return [...r, Math.min(...f.filter((a) => a > 0.3))]; })()`);
    assert.equal(papel, central, nome);
    vistos.add(papel);
    assert.ok(tapado < 0.85, `${nome}: o cartão tapa o fundo (${tapado})`);
    await foto(`papel_${nome.replaceAll(" ", "_")}`);
    const c = await contraste();
    if (process.env.FOTOS) console.log("CONTRASTE", nome, JSON.stringify(c));
    assert.ok(c.length >= 5, nome);
    for (const [texto, valor] of c) assert.ok(valor >= (/[\p{L}\d]/u.test(texto) ? 4.5 : 3), // ícone pede 3
      `${nome}: "${texto}" com contraste ${valor}`);
  }
  assert.equal(vistos.size, TEMAS.length - 1); // o torcedor mantém a planta azul, só com o escudo por cima
}, 150_000);

caso("fundo: a novidade se lê sobre o papel de parede mais claro", async () => {
  await janela({ aberto: true, id: 7, tipo: "novidade", lado: "esquerda", animado: false, critica: true, titulo: "segurança", texto: "Movimento percebido na câmera da sala.", tema: LISO });
  await p.tamanho(460, 150);
  await p.ate(`document.querySelector(".tl-novidade")`);
  await p.ver(`document.documentElement.dataset.mood = "manha"`);
  await espera(300);
  await foto("novidade_papel");
  for (const [texto, valor] of await contraste()) assert.ok(valor >= 4.5, `"${texto}" com contraste ${valor}`);
});

caso("prévia nas Configurações: a mesma cena e o mesmo fundo da central, mudando junto com o tema", async () => {
  await central();
  pc.extra["/api/telao/situacao"] = { pode: true, monitor: 2, lado: "esquerda", motivo: "" };
  await p.clica("☰");
  await p.ate(`[...document.querySelectorAll("button")].some((b) => b.textContent.includes("Configurações"))`);
  await espera(400); // o menu termina de deslizar
  await p.clica("Configurações");
  await p.ate(`[...document.querySelectorAll("button")].some((b) => b.textContent.includes("Voz, IA"))`);
  await espera(400);
  await p.clica("Voz, IA");
  await p.ate(`[...document.querySelectorAll("button")].some((b) => b.textContent.includes("Mídia & Foco"))`);
  await p.clica("Mídia & Foco");
  await p.ate(`document.querySelector(".tl-previa .bf-focus-slot")?.textContent.includes("Aviso pessoal")`);
  const fundos = () => p.ver(`[".tl-previa .tl-papel", ".hl-root"].map((s) => { const c = getComputedStyle(document.querySelector(s)); return c.backgroundImage + c.backgroundColor; })`);
  const iguais = async () => { // a central troca de cor em 3 s, conforme a hora
    let f = await fundos();
    for (let i = 0; i < 60 && f[0] !== f[1]; i += 1) { await espera(100); f = await fundos(); }
    assert.equal(f[0], f[1]);
    return f[0];
  };
  const antes = await iguais();
  assert.equal(await p.ver(`(() => { const f = document.querySelector(".tl-previa"), t = f.querySelector(".tl").getBoundingClientRect(), r = f.getBoundingClientRect(); return Math.abs(t.width - r.width) < 4 && Math.abs(t.height - r.height) < 4; })()`), true);
  await p.ver(`document.querySelector(".tl-previa").scrollIntoView({ block: "center" })`);
  await espera(300);
  await foto("previa");
  const nota = `document.querySelector(".tl-previa").closest("section, fieldset, div").parentElement.textContent`;
  await p.ate(`${nota}.includes("Agora iriam para o monitor 2")`);
  pc.extra["/api/telao/situacao"] = { pode: false, monitor: 2, lado: "esquerda", motivo: "o Modo Gamer está ligado" }; // ligaram com a página aberta
  for (let i = 0; i < 130 && !(await p.ver(`${nota}.includes("o Modo Gamer está ligado")`)); i += 1) await espera(100);
  assert.equal(await p.ver(`${nota}.includes("o Modo Gamer está ligado")`), true);
  await p.ver(`document.documentElement.dataset.sky = "space"`);
  assert.notEqual(await iguais(), antes);
  // é só uma figura: clicar nela não fecha nem traz nada
  await p.ver(`document.querySelector(".tl-previa .tl").click()`);
  await espera(200);
  assert.ok(!pc.pedidos.some((x) => x.startsWith("POST /api/telao")));
});

caso("Configurações da Ilha: com um monitor só, avisa da tela desligada e deixa ficar na principal; ligou outro, os chips aparecem", async () => {
  const mon = (numero, atual) => ({ id: `M${numero}`, numero, largura: 1920, altura: 1080, principal: numero === 1, lado: numero === 1 ? "direita" : "esquerda", atual });
  await central();
  pc.extra["/api/desk"] = { avatar: {}, cor: "#22d3ee", ilha: { tela: "M2" }, desempenho: { leve: "auto" } };
  pc.extra["/api/desk/telas"] = { escolhida: "M2", atual: "M1", tamanho: "media", posicao: 0.5, desligada: true, telas: [mon(1, true)] };
  await p.ver(`localStorage.setItem("jarvis.desk.section", "ilha"); window.dispatchEvent(new CustomEvent("jarvis-desk-toggle", { detail: true }))`);
  const tem = (t) => `[...document.querySelectorAll("button")].some((b) => b.textContent.includes(${JSON.stringify(t)}))`;
  await p.ate(tem("Ficar na principal"));
  await foto("ilha_desligada");
  assert.equal(await p.ver(tem("1 · principal")), false);
  pc.extra["/api/desk/telas"] = { ...pc.extra["/api/desk/telas"], escolhida: "", desligada: false };
  await p.clica("Ficar na principal");
  await p.ate(`!${tem("Ficar na principal")}`);
  assert.ok(pc.pedidos.includes("PATCH /api/desk"));
  pc.extra["/api/desk/telas"] = { ...pc.extra["/api/desk/telas"], telas: [mon(1, true), mon(2, false)] }; // ligaram o outro com a página aberta
  await p.ate(tem("2 · à esquerda"));
});
