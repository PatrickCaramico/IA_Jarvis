// V9.6.3: dirige o Edge (ou o Chrome) sem janela, pelo protocolo de depuração: teclado, tamanho de tela e foco de verdade,
// sem biblioteca nova. Só abre as páginas do servidor de mentira dos testes.
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

const { ProgramFiles: P = "", "ProgramFiles(x86)": X = "", LOCALAPPDATA: L = "" } = process.env;
export const programa = () => [
  `${X}\\Microsoft\\Edge\\Application\\msedge.exe`, `${P}\\Microsoft\\Edge\\Application\\msedge.exe`,
  `${P}\\Google\\Chrome\\Application\\chrome.exe`, `${X}\\Google\\Chrome\\Application\\chrome.exe`, `${L}\\Google\\Chrome\\Application\\chrome.exe`,
  "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
].find((p) => existsSync(p)) || null;

export const espera = (ms) => new Promise((r) => setTimeout(r, ms));

// window.__acelerar(n): daqui em diante o relógio e as esperas da página andam n vezes mais rápido (60 s viram 3 s)
const RELOGIO = `(() => {
  const D = Date, st = setTimeout, ct = clearTimeout, si = setInterval; let k = 1, real = D.now(), falso = real, n = 1e6;
  const vivos = new Map(); // o que já estava marcado também acelera
  const marcar = (id) => { const v = vivos.get(id); ct(v.t); v.t = st(() => { vivos.delete(id); v.f(...v.a); }, Math.max(0, v.em - agora()) / k); };
  const agora = () => falso + (D.now() - real) * k;
  window.Date = class extends D { constructor(...a) { if (a.length) super(...a); else super(agora()); } static now() { return agora(); } };
  window.setTimeout = (f, ms = 0, ...a) => { const id = ++n; vivos.set(id, { f, a, em: agora() + (Number(ms) || 0) }); marcar(id); return id; };
  window.clearTimeout = (id) => { if (vivos.has(id)) { ct(vivos.get(id).t); vivos.delete(id); } else ct(id); };
  window.setInterval = (f, ms = 0, ...a) => si(f, Math.max(20, ms / k), ...a);
  window.__acelerar = (vezes) => { falso = agora(); real = D.now(); k = vezes; vivos.forEach((_v, id) => marcar(id)); };
  window.__teclas = []; // as últimas teclas, para a mensagem de erro do teste
  addEventListener("keydown", (e) => { __teclas.push(e.key + " em " + (e.target.className || e.target.tagName) + (e.repeat ? " (repetida)" : "")); __teclas.splice(0, __teclas.length - 8); }, true);
  window.__hora = (h, m, s = 0) => { const d = new D(falso); d.setHours(h, m, s, 0); falso = d.getTime(); real = D.now(); };
  window.__data = (iso) => { falso = new D(iso).getTime(); real = D.now(); };
})()`;

const TECLA = { Enter: ["Enter", 13, "\r"], Escape: ["Escape", 27], Tab: ["Tab", 9], Backspace: ["Backspace", 8], " ": ["Space", 32, " "] };

export async function abrirNavegador(exe = programa()) {
  if (!exe) throw new Error("Não achei o Edge nem o Chrome neste computador: os testes da tela de bloqueio precisam de um dos dois.");
  const perfil = mkdtempSync(path.join(tmpdir(), "jarvis-teste-"));
  const proc = spawn(exe, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${perfil}`, "--no-first-run", "--no-default-browser-check",
    "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1", // sem internet: a página espera as fontes do Google antes de desenhar
    "--disable-extensions", "--disable-sync", "--mute-audio", "--no-sandbox", "--disable-background-timer-throttling", "--disable-renderer-backgrounding",
    "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
  const endereco = await new Promise((ok, erro) => {
    let saida = "";
    const t = setTimeout(() => erro(new Error(`O navegador não abriu: ${saida.slice(-300)}`)), 30_000);
    proc.on("error", erro);
    proc.stderr.on("data", (d) => {
      saida += d;
      const m = /DevTools listening on (ws:\S+)/.exec(saida);
      if (m) { clearTimeout(t); ok(m[1]); }
    });
  });
  const ws = new WebSocket(endereco);
  await new Promise((ok, erro) => { ws.onopen = ok; ws.onerror = erro; });
  let n = 0;
  const esperando = new Map();
  ws.onmessage = (e) => {
    const m = JSON.parse(e.data);
    const p = esperando.get(m.id);
    if (!p) return;
    esperando.delete(m.id);
    if (m.error) p.erro(new Error(m.error.message)); else p.ok(m.result);
  };
  const manda = (method, params = {}, sessionId) => new Promise((ok, erro) => {
    n += 1;
    esperando.set(n, { ok, erro });
    ws.send(JSON.stringify({ id: n, method, params, sessionId }));
  });

  async function pagina(url, { largura = 1280, altura = 800, zoom = 1, app = false, semMovimento = false, agora = "" } = {}) {
    const { browserContextId } = await manda("Target.createBrowserContext");
    const { targetId } = await manda("Target.createTarget", { url: "about:blank", browserContextId });
    const { sessionId } = await manda("Target.attachToTarget", { targetId, flatten: true });
    const cdp = (m, p) => manda(m, p, sessionId);
    await cdp("Page.enable");
    await cdp("Emulation.setFocusEmulationEnabled", { enabled: true });
    const p = {
      // zoom de 200% no navegador = metade dos pixels de CSS
      tamanho: (w, h, z = 1) => cdp("Emulation.setDeviceMetricsOverride", { width: Math.round(w / z), height: Math.round(h / z), deviceScaleFactor: z, mobile: false }),
      async ver(expr) {
        const r = await cdp("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true });
        if (r.exceptionDetails) throw new Error(`${expr}: ${r.exceptionDetails.exception?.description || r.exceptionDetails.text}`);
        return r.result.value;
      },
      async ate(expr, prazo = 8000) {
        const fim = Date.now() + prazo;
        for (;;) {
          const v = await p.ver(`Boolean(${expr})`);
          if (v) return v;
          if (Date.now() > fim) throw new Error(`Não aconteceu em ${prazo} ms: ${expr}\nNa tela: ${await p.ver("location.href + document.readyState + (document.body?.innerText || '').slice(0, 400) + '\\nTeclas: ' + (window.__teclas || []).join(', ')")}`);
          await espera(25);
        }
      },
      async tecla(k, { shift = false } = {}) {
        const [code, vk, text] = TECLA[k] || [`Digit${k}`, 48 + Number(k), k];
        const base = { key: k, code, windowsVirtualKeyCode: vk, modifiers: shift ? 8 : 0 };
        await cdp("Input.dispatchKeyEvent", { type: text ? "keyDown" : "rawKeyDown", text, ...base });
        await cdp("Input.dispatchKeyEvent", { type: "keyUp", ...base });
      },
      async digita(texto) { for (const c of texto) await p.tecla(c); },
      mouse: (x, y) => cdp("Input.dispatchMouseEvent", { type: "mouseMoved", x, y }),
      async clica(texto) {
        const c = await p.ver(`(() => { const b = [...document.querySelectorAll("button")].find((b) => b.textContent.includes(${JSON.stringify(texto)}));
          if (!b) return null; b.scrollIntoView({ block: "center" }); const r = b.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()`);
        if (!c) throw new Error(`Botão não encontrado: ${texto}`);
        for (const type of ["mousePressed", "mouseReleased"]) await cdp("Input.dispatchMouseEvent", { type, x: c[0], y: c[1], button: "left", clickCount: 1 });
      },
      foto: async () => Buffer.from((await cdp("Page.captureScreenshot", { format: "png" })).data, "base64"), // para olhar a tela à mão
      fechar: () => manda("Target.disposeBrowserContext", { browserContextId }),
    };
    await p.tamanho(largura, altura, zoom);
    // o Windows do CI vem com "reduzir movimento" ligado: sem fixar, a animação normal nunca começava lá
    await cdp("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: semMovimento ? "reduce" : "no-preference" }] });
    if (app) await cdp("Emulation.setUserAgentOverride", { userAgent: "Mozilla/5.0 (Linux; Android 14) Chrome/130 JarvisApp/9.6" }); // o app do celular
    await cdp("Page.addScriptToEvaluateOnNewDocument", { source: RELOGIO + (agora ? `;__data(${JSON.stringify(agora)})` : "") });
    await cdp("Page.navigate", { url });
    return p;
  }

  return {
    pagina,
    async fechar() {
      const saiu = new Promise((r) => proc.once("exit", r));
      manda("Browser.close").catch(() => {});
      await Promise.race([saiu, espera(5000)]);
      if (proc.exitCode === null) proc.kill();
      ws.close();
      try { rmSync(perfil, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 }); } catch { /* o Windows ainda segura um arquivo: fica na pasta temporária */ }
    },
  };
}
