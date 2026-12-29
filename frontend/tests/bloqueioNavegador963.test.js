// V9.6.3 (revisão da tela de bloqueio): o App de verdade num navegador de verdade, contra um PC de mentira.
// Teclado, foco, tamanho e tempo são reais; câmera, celular e PC, não.
import { after, before, beforeEach, afterEach, test } from "node:test";
import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { abrirNavegador, espera, programa } from "./navegador/navegador.mjs";
import { PIN, abrirServidor, arquivoDe } from "./navegador/servidor.mjs";

const RAIZ = fileURLToPath(new URL("..", import.meta.url));
// sem navegador a máquina de quem desenvolve pula; no CI, faltar navegador é falha
const opcoes = programa() || process.env.CI ? {} : { skip: "sem Edge nem Chrome neste computador" };
const caso = (nome, fn) => test(nome, { timeout: 60_000, ...opcoes }, fn);

let pasta, pc, nav, p;
before(async () => {
  if (opcoes.skip) return;
  pasta = mkdtempSync(path.join(tmpdir(), "jarvis-tela-"));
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
beforeEach(() => pc?.zerar());
afterEach(async () => { await p?.fechar().catch(() => {}); p = null; });

const H1 = `document.querySelector(".bl-estado h1")?.textContent`;
const PALAVRA = (t) => `${H1} === ${JSON.stringify(t)}`;
const FOCO = `(document.activeElement?.className || "") + "|" + (document.activeElement?.textContent || "").trim()`;
const BOLINHAS = `document.querySelectorAll(".pp-dots span").length`;
const abre = async (mais, tela) => {
  pc.zerar(mais);
  p = await nav.pagina(pc.url, tela);
  // a primeira leitura do rosto (sozinha) termina sem ver ninguém
  await p.ate(`document.querySelector(".bl-root")`);
  if (!tela?.app) for (let i = 0; i < 200 && !pc.pedidos.includes("POST /api/auth/verify"); i += 1) await espera(25);
  await espera(tela?.app ? 300 : pc.demoraRosto + 100);
  await p.ate(PALAVRA("BLOQUEADO"));
  // a tela só aceita números depois de saber que há PIN
  if (pc.temPin) await p.ate(`[...document.querySelectorAll(".bl-btn")].some((b) => b.textContent === "Digitar o PIN")`);
  pc.pedidos.length = 0;
};
const entra = async () => {
  await p.digita(PIN);
  await p.tecla("Enter");
  await p.ate(`document.querySelector(".hl-root, .dk-root")`);
};
const pediu = (r) => pc.pedidos.filter((x) => x === r).length;

// ------------------------------------------------------------------ PIN pelo teclado
caso("PIN: o primeiro número já conta, o foco vai para o teclado e Enter entra", async () => {
  await abre();
  await p.tecla(PIN[0]);
  await p.ate(PALAVRA("DIGITE O PIN"));
  assert.match(await p.ver(FOCO), /^pp-root/);
  assert.equal(await p.ver(BOLINHAS), 1);
  assert.equal(await p.ver(`document.querySelector(".pp-conta").getAttribute("aria-live") + ":" + document.querySelector(".pp-conta").textContent`), "polite:1 número digitado");
  await p.digita(PIN.slice(1));
  await p.tecla("Enter");
  await p.ate(`document.querySelector(".hl-root.hl-hoje")`);
  assert.equal(pediu("POST /api/auth/pin"), 1);
});

caso("PIN: curto não gasta tentativa, Apagar tira um, o teto é 8", async () => {
  await abre();
  await p.digita("482");
  await p.tecla("Enter");
  await p.ate(`document.querySelector('.pp-msg[role="alert"]')?.textContent === "O PIN tem de 4 a 8 números."`);
  assert.equal(pc.tentativas, 0);
  await p.tecla("Backspace");
  assert.equal(await p.ver(BOLINHAS), 2);
  await p.clica("Apagar");
  await p.ate(`${BOLINHAS} === 1`);
  assert.match(await p.ver(FOCO), /^pp-root/); // clique do mouse devolve o foco ao grupo
  await p.digita("1234567890");
  assert.equal(await p.ver(BOLINHAS), 8);
});

caso("PIN: Enter e Espaço no botão focado apertam o botão; Espaço fora dele não liga a câmera", async () => {
  await abre();
  await p.clica("Digitar o PIN");
  await p.ate(`document.activeElement?.className === "pp-root"`);
  await p.tecla(" ");
  assert.equal(await p.ver(BOLINHAS), 0);
  await p.tecla("Tab");
  assert.match(await p.ver(FOCO), /\|1$/);
  await p.tecla(" ");
  await p.ate(`${BOLINHAS} === 1`);
  await p.tecla("Enter");
  await p.ate(`${BOLINHAS} === 2`);
  assert.equal(pediu("POST /api/auth/verify"), 0);
  assert.equal(pc.tentativas, 0);
});

caso("PIN: Esc e Voltar devolvem o foco ao botão do rosto", async () => {
  await abre();
  await p.digita("48");
  await p.tecla("Escape");
  await p.ate(PALAVRA("BLOQUEADO"));
  await p.ate(`(${FOCO}).includes("Entrar com o rosto")`);
  await p.clica("Digitar o PIN");
  await p.ate(PALAVRA("DIGITE O PIN"));
  assert.equal(await p.ver(BOLINHAS), 0); // os números de antes não ficam
  await p.clica("Voltar");
  await p.ate(`(${FOCO}).includes("Entrar com o rosto")`);
});

caso("PIN: cinco erros travam o teclado, com o tempo na tela, e ele volta sozinho", async () => {
  await abre();
  for (let i = 1; i <= 5; i += 1) {
    await p.digita("1111");
    await p.tecla("Enter");
    while (pc.tentativas < i) await espera(20); // enquanto confere, o teclado não aceita números
    await p.ate(i < 5 ? `${PALAVRA("PIN INCORRETO")} && !document.querySelector(".pp-ok").disabled` : PALAVRA("PIN BLOQUEADO"));
  }
  assert.match(await p.ver(`document.querySelector('.pp-msg[role="alert"]').textContent`), /Tente em [45]:\d\d/);
  await p.digita("4826");
  assert.equal(await p.ver(BOLINHAS), 0);
  assert.ok(await p.ver(`[...document.querySelectorAll(".pp-grid button")].every((b) => b.disabled)`));
  await p.ver(`__acelerar(200)`);
  await p.ate(PALAVRA("DIGITE O PIN"));
});

caso("PIN: sem resposta do PC aparece a palavra de erro, em alerta e sem texto técnico", async () => {
  await abre({ semRede: true });
  await p.digita(PIN);
  await p.tecla("Enter");
  await p.ate(`document.querySelector('.bl-estado[role="alert"] h1')?.textContent === "SEM RESPOSTA"`);
  assert.equal(await p.ver(`document.querySelector('.pp-msg[role="alert"]').textContent`), "O PC não respondeu. Tente de novo.");
  assert.doesNotMatch(await p.ver("document.body.innerText"), /http|backend/i);
});

caso("PIN: parado, avisa antes de fechar; mexer cancela o aviso e guarda os números", async () => {
  await abre();
  await p.digita("48");
  await p.ver(`__acelerar(20)`);
  await p.ate(`document.querySelector(".pp-msg")?.textContent.startsWith("Ainda está aí? Os números somem em 15 segundos")`);
  await p.mouse(200, 200);
  await p.ate(`document.querySelector(".pp-msg")?.textContent === ""`);
  assert.equal(await p.ver(BOLINHAS), 2);
  await p.ate(PALAVRA("BLOQUEADO")); // sem mexer mais, fecha
  assert.equal(pc.tentativas, 0);
});

caso("PIN: com um campo focado ou uma janela por cima, as teclas não são dele", async () => {
  await abre();
  await p.tecla("4");
  await p.ate(PALAVRA("DIGITE O PIN"));
  await p.ver(`(() => { const i = document.createElement("input"); i.id = "campo"; document.body.append(i); i.focus(); })()`);
  await p.digita("12");
  assert.equal(await p.ver(BOLINHAS), 1);
  assert.equal(await p.ver(`document.getElementById("campo").value`), "12");
  await p.ver(`document.getElementById("campo").remove()`);
  pc.avisar({ type: "alarm", state: "ringing", id: 1, hora: "07:00", rotulo: "ROTULO PRIVADO", snooze_minutes: 9 });
  await p.ate(`document.querySelector(".alarm-stop")`);
  await p.digita("99");
  assert.equal(await p.ver(BOLINHAS), 1);
  await p.tecla("Enter"); // é do PARAR
  await p.ate(`!document.querySelector(".alarm-stop")`);
  assert.equal(pc.tentativas, 0);
});

// ------------------------------------------------------------------ rosto
caso("rosto: Espaço começa, Esc cancela na hora, e a resposta atrasada não abre a central", async () => {
  await abre({ temPin: false });
  Object.assign(pc, { face: "ok", demoraRosto: 1200 });
  await p.tecla(" ");
  await p.ate(PALAVRA("RECONHECENDO"));
  assert.ok(await p.ver(`[...document.querySelectorAll("button")].some((b) => b.textContent.startsWith("Cancelar"))`)); // sem PIN também dá para sair
  await p.tecla("Escape");
  await p.ate(PALAVRA("BLOQUEADO"));
  await p.ate(`(${FOCO}).includes("Entrar com o rosto")`);
  await espera(1500);
  assert.equal(await p.ver(H1), "BLOQUEADO");
  assert.equal(pc.aberta, false); // o rosto confirmou depois do cancelamento: a tela mandou bloquear de novo
});

caso("rosto: câmera com erro abre o PIN; sem PIN, explica em alerta", async () => {
  await abre();
  pc.face = "erro";
  await p.tecla(" ");
  await p.ate(PALAVRA("DIGITE O PIN"));
  assert.match(await p.ver(`document.querySelector(".pp-msg").textContent`), /câmera não abriu/);
  await p.fechar();
  await abre({ temPin: false });
  pc.face = "erro";
  await p.tecla(" ");
  await p.ate(`document.querySelector('.bl-estado[role="alert"] h1')?.textContent === "SEM CÂMERA"`);
});

caso("digital: recusa e falta de resposta aparecem como erro, em alerta, com o PIN fechado", async () => {
  await abre({}, { largura: 390, altura: 844, app: true });
  const digital = (detail) => p.ver(`window.dispatchEvent(new CustomEvent("jarvis-app-biometric", { detail: ${JSON.stringify(detail)} }))`);
  await digital({ action: "unlock", secret: "x" });
  await p.ate(`document.querySelector('.bl-estado[role="alert"] h1')?.textContent === "DIGITAL RECUSADA"`);
  assert.equal(await p.ver(`document.querySelector(".bl-estado p").textContent`), "Digital não aceita.");
  pc.semRede = true;
  await digital({ action: "unlock", secret: "x" });
  await p.ate(PALAVRA("SEM RESPOSTA"));
  assert.equal(pediu("POST /api/auth/verify"), 0); // do celular, a câmera da casa não liga
});

// ------------------------------------------------------------------ entrada e janelas
caso("entrar abre na tela Hoje mesmo vindo de outra tela, sem a janela de antes", async () => {
  await abre();
  await entra();
  await p.ver(`window.dispatchEvent(new CustomEvent("jarvis-view", { detail: "completo" }))`);
  await p.ate(`!document.querySelector(".hl-hoje")`);
  for (const ev of ["jarvis-desktop-download", "jarvis-open-audio", "jarvis-open-diagnostic", "jarvis-open-logs"]) await p.ver(`window.dispatchEvent(new CustomEvent("${ev}"))`);
  pc.avisar({ type: "update_soon", version: "99.0", in_s: 100, notes: ["NOTA"] });
  await p.ate(`document.querySelector(".dd-overlay") && document.querySelector(".dg-overlay") && document.querySelector(".au-opt") && document.querySelector(".upd-soon")`);
  pc.bloquear();
  await p.ate(PALAVRA("BLOQUEADO"));
  assert.equal(await p.ver(`document.querySelectorAll('.dd-overlay, .dg-overlay, .au-opt, .upd-soon, .jm-backdrop, [aria-modal="true"]').length`), 0);
  await entra();
  await p.ate(`document.querySelector(".hl-root.hl-hoje")`);
  await espera(300);
  assert.equal(await p.ver(`document.querySelectorAll(".dd-overlay, .dg-overlay, .au-opt, .upd-soon").length`), 0);
});

caso("aviso de versão nova que chega bloqueado não fica por cima da tela Hoje", async () => {
  await abre();
  pc.avisar({ type: "update_soon", version: "99.0", in_s: 100, notes: ["NOTA"] });
  await espera(200);
  await entra();
  await p.ate(`document.querySelector(".hl-root.hl-hoje")`);
  await espera(300);
  assert.equal(await p.ver(`document.querySelector(".upd-soon")`), null);
});

caso("CONTROLES › Saída de som abre a escolha da caixa, só pelos botões", async () => {
  await abre();
  await entra();
  await p.ver(`window.dispatchEvent(new CustomEvent("jarvis-view", { detail: "completo" }))`);
  await p.ate(`[...document.querySelectorAll("button")].some((b) => b.textContent.includes("CONTROLES"))`);
  await p.clica("CONTROLES");
  await p.ate(`document.querySelector(".hl-controls-panel")`);
  await p.clica("SAÍDA DE SOM");
  await p.ate(`document.querySelector(".au-opt")`);
  assert.ok(pediu("GET /api/audio") >= 1);
});

caso("entrar com o Modo Desk ligado abre o Modo Desk", async () => {
  await abre();
  await p.clica("Mais");
  await p.clica("Modo Desk: desligado");
  await p.tecla("Escape");
  await entra();
  await p.ate(`document.querySelector(".dk-root:not(.is-embedded)")`);
});

caso("alarme tocando ao bloquear: continua dando para parar, mas sem dizer para que é", async () => {
  await abre();
  await entra();
  pc.tocando = true;
  pc.avisar({ type: "alarm", state: "ringing", id: 1, hora: "07:00", rotulo: "ROTULO PRIVADO", snooze_minutes: 9 });
  await p.ate(`document.querySelector(".alarm-label")?.textContent === "ROTULO PRIVADO"`);
  pc.bloquear();
  await p.ate(PALAVRA("BLOQUEADO"));
  await p.ate(`document.querySelector(".alarm-stop")`);
  assert.doesNotMatch(await p.ver("document.documentElement.outerHTML"), /ROTULO PRIVADO/);
});

caso("alarme que começa enquanto a central ainda pergunta por ele: a resposta atrasada não tira o PARAR", async () => {
  await abre();
  const antes = pediu("GET /api/alarms/ringing");
  pc.demoraAlarme = 1200;
  await entra();
  while (pediu("GET /api/alarms/ringing") === antes) await espera(20);
  pc.tocando = true;
  pc.avisar({ type: "alarm", state: "ringing", id: 1, hora: "07:00", rotulo: "ROTULO", snooze_minutes: 9 });
  await p.ate(`document.querySelector(".alarm-stop")`);
  await espera(1500);
  assert.ok(await p.ver(`Boolean(document.querySelector(".alarm-stop"))`));
});

caso("alarme: se o PC não responder depois de bloquear, o PARAR continua na tela", async () => {
  await abre();
  await entra();
  pc.tocando = true;
  pc.avisar({ type: "alarm", state: "ringing", id: 1, hora: "07:00", rotulo: "ROTULO PRIVADO", snooze_minutes: 9 });
  await p.ate(`document.querySelector(".alarm-label")`);
  pc.semAlarme = true;
  pc.bloquear();
  await p.ate(PALAVRA("BLOQUEADO"));
  await espera(500);
  assert.ok(await p.ver(`Boolean(document.querySelector(".alarm-stop"))`));
  assert.doesNotMatch(await p.ver("document.documentElement.outerHTML"), /ROTULO PRIVADO/);
});

// ------------------------------------------------------------------ rosto cancelado que confirma depois
const cancela = async (demora) => {
  Object.assign(pc, { face: "ok", demoraRosto: demora });
  await p.tecla(" ");
  await p.ate(PALAVRA("RECONHECENDO"));
  while (!pediu("POST /api/auth/verify")) await espera(20);
  await p.tecla("Escape");
  await p.ate(PALAVRA("BLOQUEADO"));
};
const NA_CENTRAL = `Boolean(document.querySelector(".hl-root"))`;

caso("cancelado: a resposta antiga não tranca quem já entrou pelo PIN", async () => {
  await abre();
  await cancela(2500);
  await entra();
  await espera(2500);
  assert.ok(pc.aberta && await p.ver(NA_CENTRAL));
  assert.equal(pediu("POST /api/access/lock"), 0);
});

caso("cancelado: com o PIN ainda conferindo, espera a resposta dele antes de trancar", async () => {
  await abre();
  await cancela(900);
  pc.demoraPin = 1500;
  await entra();
  await espera(300);
  assert.ok(pc.aberta && await p.ver(NA_CENTRAL));
  assert.equal(pediu("POST /api/access/lock"), 0);
});

caso("cancelado: se o PIN digitado estava errado, o PC volta a bloquear", async () => {
  await abre();
  await cancela(900);
  pc.demoraPin = 1500;
  await p.digita("1111");
  await p.tecla("Enter");
  await p.ate(PALAVRA("PIN INCORRETO"));
  for (let i = 0; i < 100 && pc.aberta; i += 1) await espera(20);
  assert.equal(pc.aberta, false);
});

caso("cancelado: a leitura nova que confirma entra, e a antiga não a derruba", async () => {
  await abre();
  await cancela(1200);
  pc.demoraRosto = 1800;
  await p.tecla(" ");
  await p.ate(NA_CENTRAL);
  await espera(300);
  assert.ok(pc.aberta && await p.ver(NA_CENTRAL));
  assert.equal(pediu("POST /api/access/lock"), 0);
});

caso("cancelado: o bloqueio que falha é tentado de novo", async () => {
  await abre();
  pc.naoBloqueia = 1;
  await cancela(700);
  while (pediu("POST /api/access/lock") < 2) await espera(20);
  await espera(200);
  assert.equal(pc.aberta, false);
  assert.equal(await p.ver(H1), "BLOQUEADO");
});

caso("cancelado: se nem insistindo o PC bloquear, a tela avisa em alerta", async () => {
  await abre();
  pc.naoBloqueia = 99;
  await cancela(700);
  await p.ver(`__acelerar(4)`);
  await p.ate(`document.querySelector('.bl-estado[role="alert"] h1')?.textContent === "NÃO BLOQUEOU"`);
  assert.equal(await p.ver(`document.querySelector(".bl-estado p").textContent`), "O PC pode ter ficado aberto. Entre e bloqueie de novo.");
});

caso("PIN aberto durante a leitura: Voltar cancela as duas coisas", async () => {
  await abre();
  Object.assign(pc, { face: "ok", demoraRosto: 1200 });
  await p.tecla(" ");
  await p.ate(PALAVRA("RECONHECENDO"));
  await p.tecla("4");
  await p.ate(PALAVRA("DIGITE O PIN"));
  await p.clica("Voltar");
  await p.ate(PALAVRA("BLOQUEADO"));
  await espera(1500);
  assert.equal(await p.ver(H1), "BLOQUEADO");
  assert.equal(pc.aberta, false);
});

caso("digital: a recusa que chega depois de entrar pelo PIN não mexe na tela nem fica para o próximo bloqueio", async () => {
  await abre({}, { largura: 390, altura: 844, app: true });
  pc.demoraDigital = 3000;
  await p.ver(`window.dispatchEvent(new CustomEvent("jarvis-app-biometric", { detail: { action: "unlock", secret: "x" } }))`);
  await espera(100);
  await p.digita(PIN);
  await p.tecla("Enter");
  await p.ate(`!document.querySelector(".bl-root")`);
  await espera(3000);
  assert.equal(await p.ver(`document.querySelector(".bl-root")`), null);
  pc.bloquear();
  await p.ate(PALAVRA("BLOQUEADO"));
  await espera(200);
  assert.equal(await p.ver(H1), "BLOQUEADO");
});

caso("PIN: erro do caminho até o PC (502) vira SEM RESPOSTA, sem texto técnico", async () => {
  await abre({ portaoFora: true });
  await p.digita(PIN);
  await p.tecla("Enter");
  await p.ate(PALAVRA("SEM RESPOSTA"));
  assert.doesNotMatch(await p.ver("document.body.innerText"), /502|gateway|upstream|erro \d/i);
});

// ------------------------------------------------------------------ privacidade
caso("bloqueada ou reconhecida, nada privado aparece; a legenda some sozinha", async () => {
  await abre();
  await p.ate(`document.querySelector(".bl-relogio p")?.textContent.includes("21°")`);
  pc.avisar({ type: "sentinel_reply", text: "São 19 graus.", question: "PERGUNTA PRIVADA", card: { title: "CARTAO PRIVADO" } });
  await p.ate(`document.querySelector(".bl-fala").textContent === "São 19 graus."`);
  const limpo = async () => assert.doesNotMatch(await p.ver("document.documentElement.outerHTML"), /PRIVAD[AO]/);
  await limpo();
  await p.ver(`__acelerar(10)`);
  await p.ate(`document.querySelector(".bl-fala").textContent === ""`);
  await p.ver(`__acelerar(1)`);
  Object.assign(pc, { face: "ok" });
  pc.avisar({ type: "sentinel_reply", text: "Um instante." });
  await p.ver(`window.__visto = []; new MutationObserver(() => { const b = document.querySelector(".bl-root.is-reconhecido"); if (b) __visto.push(b.outerHTML); }).observe(document.body, { childList: true, subtree: true, attributes: true })`);
  await p.tecla(" ");
  await p.ate(`document.querySelector(".hl-root")`);
  const visto = await p.ver(`__visto.join("")`); // RECONHECIDO dura um instante: guarda o que passou pela tela
  assert.match(visto, /RECONHECIDO.*Abrindo a central\./);
  assert.doesNotMatch(visto, /PRIVAD[AO]|Teste/); // nem o nome de quem entrou
});

caso("nada na tela de bloqueio liga o microfone nem mexe no som do PC", async () => {
  await abre();
  await p.clica("Mais");
  const botoes = await p.ver(`[...document.querySelectorAll(".bl-root button")].map((b) => b.textContent.trim())`);
  for (const b of botoes) assert.doesNotMatch(b, /microfone|falar|Som do PC|Trocar a foto/i, b);
  await p.tecla("Escape");
  await p.clica("Digitar o PIN");
  await p.tecla("Escape");
  assert.deepEqual(pc.pedidos.filter((x) => /voice\/mic\/(espera|falar)|\/api\/audio|POST \/api\/profile/.test(x)), []);
});

// ------------------------------------------------------------------ menu Mais
caso("⚙ Mais: o foco entra, dá a volta sem sair e volta ao botão no Esc", async () => {
  await abre();
  await p.clica("Mais");
  await p.ate(`document.activeElement?.closest(".bl-menu")`);
  const n = await p.ver(`document.querySelectorAll(".bl-mais button").length`);
  for (let i = 0; i < n + 1; i += 1) {
    await p.tecla("Tab");
    assert.ok(await p.ver(`Boolean(document.activeElement?.closest(".bl-mais"))`), `Tab ${i}`);
  }
  for (let i = 0; i < n + 1; i += 1) {
    await p.tecla("Tab", { shift: true });
    assert.ok(await p.ver(`Boolean(document.activeElement?.closest(".bl-mais"))`), `Shift+Tab ${i}`);
  }
  await p.tecla("Escape");
  await p.ate(`!document.querySelector(".bl-menu")`);
  assert.match(await p.ver(FOCO), /Mais/);
});

const NA = (s) => `Boolean(document.activeElement?.closest(${JSON.stringify(s)}))`;
caso("⚙ Mais › Diagnóstico: o Tab fica na janela de cima, e Esc fecha só ela", async () => {
  await abre();
  await p.clica("Mais");
  await p.clica("Diagnóstico");
  await p.ate(NA(".dg-overlay")); // na página e já com o foco
  for (let i = 0; i < 6; i += 1) {
    await p.tecla("Tab");
    assert.ok(await p.ver(NA(".dg-overlay")), `Tab ${i}`);
  }
  await p.tecla("Escape");
  await p.ate(`!document.querySelector(".dg-overlay")`);
  assert.ok(await p.ver(NA(".bl-mais")));
  await p.tecla("Escape");
  await p.ate(`!document.querySelector(".bl-menu")`);
});

caso("⚙ Mais com o alarme tocando: o foco vai para o PARAR, e a SONECA obedece ao ENTER", async () => {
  await abre();
  await p.clica("Mais");
  await p.ate(NA(".bl-menu"));
  pc.avisar({ type: "alarm", state: "ringing", id: 1, hora: "07:00", rotulo: "", snooze_minutes: 9 });
  await p.ate(NA(".alarm-stop"));
  await p.tecla("Tab");
  assert.ok(await p.ver(NA(".alarm-snooze")));
  await p.tecla("Tab");
  assert.ok(await p.ver(NA(".alarm-stop")));
  await p.tecla("Tab");
  await p.tecla("Enter");
  await p.ate(`!document.querySelector(".alarm-back")`);
  await espera(100);
  assert.deepEqual([pediu("POST /api/alarms/snooze"), pediu("POST /api/alarms/stop")], [1, 0]);
});

caso("⚙ Mais aberto e um número: abre o PIN, e Esc volta ao botão do rosto", async () => {
  await abre();
  await p.clica("Mais");
  await p.ate(NA(".bl-menu"));
  await p.tecla("4");
  await p.ate(PALAVRA("DIGITE O PIN"));
  assert.equal(await p.ver(BOLINHAS), 1);
  await p.tecla("Escape");
  await p.ate(PALAVRA("BLOQUEADO"));
  await p.ate(`(${FOCO}).includes("Entrar com o rosto")`);
  assert.equal(await p.ver(`document.querySelector(".bl-menu")`), null);
});

caso("o PIN que fecha sozinho não tira o foco do alarme", async () => {
  await abre();
  await p.tecla("4");
  await p.ate(PALAVRA("DIGITE O PIN"));
  pc.avisar({ type: "alarm", state: "ringing", id: 1, hora: "07:00", rotulo: "", snooze_minutes: 9 });
  await p.ate(NA(".alarm-stop"));
  await p.ver(`__acelerar(40)`);
  await p.ate(PALAVRA("BLOQUEADO"));
  assert.ok(await p.ver(NA(".alarm-stop")));
});

// ------------------------------------------------------------------ movimento e relógio
const MOVENDO = `document.getAnimations().filter((a) => a.playState === "running" && a.effect?.target?.closest?.(".bl-nucleo")).length`;
caso("animação leve nunca se move, nem reconhecendo", async () => {
  await abre({ prefs: { lock_motion: "leve" } });
  assert.equal(await p.ver(MOVENDO), 0);
  pc.demoraRosto = 1500;
  await p.tecla(" ");
  await p.ate(PALAVRA("RECONHECENDO"));
  await p.mouse(300, 300);
  assert.equal(await p.ver(MOVENDO), 0);
});

const TREMOR = `(() => { const t = document.createElement("span"); t.className = "bl-tecla is-errada"; document.querySelector(".bl-root").append(t);
  const nome = getComputedStyle(t).animationName; t.remove(); return nome; })()`;
for (const [nome, prefs, tela, esperado] of [["normal", {}, {}, "ls-key-shake"], ["leve", { lock_motion: "leve" }, {}, "none"], ["reduzir movimento do Windows", {}, { semMovimento: true }, "none"]]) {
  caso(`tecla de acesso errada, ${nome}: ${esperado === "none" ? "não treme" : "treme"}`, async () => {
    await abre({ prefs }, tela);
    assert.equal(await p.ver(TREMOR), esperado);
    if (esperado === "none") assert.equal(await p.ver(MOVENDO), 0);
  });
}

caso("animação normal para sem ninguém mexer e volta quando mexem", async () => {
  await abre();
  await p.mouse(100, 100);
  await p.ate(`${MOVENDO} > 0`);
  await p.ver(`__acelerar(10)`);
  await p.ate(`document.querySelector(".bl-root.is-parada")`);
  assert.equal(await p.ver(MOVENDO), 0);
  await p.mouse(400, 300);
  await p.ate(`${MOVENDO} > 0`);
});

caso("o relógio vira no minuto", async () => {
  await abre();
  await p.ver(`__hora(10, 41, 57)`);
  await p.ver(`document.dispatchEvent(new Event("visibilitychange"))`);
  assert.equal(await p.ver(`document.querySelector(".bl-relogio time").textContent`), "10:41");
  await p.ate(`document.querySelector(".bl-relogio time").textContent === "10:42"`);
});

// ------------------------------------------------------------------ tamanhos
const CABE = `(() => { const r = document.querySelector(".bl-root"); const fora = [...r.querySelectorAll("button, h1, time, p")].filter((e) => {
  const b = e.getBoundingClientRect(); return b.width && (b.left < -0.5 || b.right > innerWidth + 0.5); }).map((e) => e.textContent);
  return { fora, larga: r.scrollWidth - r.clientWidth }; })()`;
for (const [nome, tela] of [["320 px", { largura: 320, altura: 568 }], ["celular deitado", { largura: 667, altura: 375 }], ["zoom de 200%", { largura: 1280, altura: 800, zoom: 2 }],
  ["zoom de 400%", { largura: 1280, altura: 1024, zoom: 4 }]]) {
  caso(`cabe na largura em ${nome}, com o PIN aberto e fechado, e tudo se alcança`, async () => {
    await abre({}, tela);
    assert.deepEqual(await p.ver(CABE), { fora: [], larga: 0 });
    await p.clica("Digitar o PIN");
    await p.ate(PALAVRA("DIGITE O PIN"));
    assert.deepEqual(await p.ver(CABE), { fora: [], larga: 0 });
    assert.ok(await p.ver(`[...document.querySelectorAll(".pp-grid button")].every((b) => { const r = b.getBoundingClientRect(); return r.width >= 44 && r.height >= 44; })`));
    await p.clica("Entrar"); // rolando, se precisar, o último botão é alcançado
    await p.ate(`document.querySelector('.pp-msg[role="alert"]')`);
  });
}

// V9.6.8: os dois monitores do PC e uma janela menor. Tudo à vista sem rolar, num bloco no centro, e aceso à noite.
for (const [largura, altura] of [[1536, 864], [1920, 1080], [1000, 620]]) {
  caso(`de noite em ${largura}x${altura}: relógio, núcleo e botões à vista, sem rolar, no centro e sem véu por cima`, async () => {
    await abre({ prefs: { sentinel_enabled: true, sentinel_night_dim: true } }, { largura, altura, agora: "2026-12-27T23:17:00" });
    const r = await p.ver(`(() => { const raiz = document.querySelector(".bl-root"), c = (s) => document.querySelector(s).getBoundingClientRect();
      return { noite: raiz.classList.contains("is-noite"), veu: getComputedStyle(raiz, "::after").content, rola: raiz.scrollHeight - raiz.clientHeight,
        topo: c(".bl-topo").bottom, relogio: c(".bl-relogio").top, junto: c(".bl-nucleo").top - c(".bl-relogio").bottom, acoes: c(".bl-acoes").bottom, pe: c(".bl-pe").top, hora: c(".bl-relogio time").height, botoes: [...document.querySelectorAll(".bl-acoes .bl-btn")].map((b) => b.getBoundingClientRect()).map((b) => [Math.round(b.top), Math.round(b.width)]) }; })()`);
    assert.deepEqual([r.noite, r.veu, r.rola], [true, "none", 0]);
    assert.ok(r.relogio >= r.topo && r.acoes <= r.pe, JSON.stringify(r));
    assert.ok(Math.abs((r.relogio - r.topo) - (r.pe - r.acoes)) < 4, JSON.stringify(r)); // mesma sobra em cima e embaixo
    assert.ok(r.junto >= 0 && r.junto < 40 && r.hora >= altura * 0.12, JSON.stringify(r));
    assert.equal(r.botoes.length, 2);
    assert.deepEqual(r.botoes[0], r.botoes[1]); // lado a lado e do mesmo tamanho
    await p.clica("Digitar o PIN");
    await p.ate(PALAVRA("DIGITE O PIN"));
    if (altura > 640) assert.equal(await p.ver(`(() => { const r = document.querySelector(".bl-root"); return r.scrollHeight - r.clientHeight; })()`), 0);
  });
}

caso("sem relógio e sem clima, o núcleo continua no meio e o rodapé embaixo", async () => {
  await abre({ prefs: { lock_clock_style: "escondido", lock_cards: [] } });
  const [meio, pe, alto] = await p.ver(`[".bl-meio", ".bl-pe"].map((s) => { const r = document.querySelector(s).getBoundingClientRect(); return s === ".bl-pe" ? r.bottom : r.top + r.height / 2; }).concat(innerHeight)`);
  assert.equal(await p.ver(`document.querySelector(".bl-relogio")`), null);
  assert.ok(Math.abs(meio - alto / 2) < alto * 0.12, `${meio} de ${alto}`);
  assert.ok(alto - pe < 40, `${pe} de ${alto}`);
});

// ------------------------------------------------------------------ V9.6.4: tema de Natal e Ano Novo
const md = (dias) => { const d = new Date(Date.now() + dias * 86_400_000); return `${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const NATAL_HOJE = { ativo: true, natal: [md(-1), md(1)], ano_novo: [md(20), md(21)], desligado: "" }; // vale em qualquer dia do ano
const FESTA = "document.documentElement.dataset.festa || ''";
const NEVE = `[...document.querySelectorAll(".fs-neve i")].filter((i) => getComputedStyle(i).animationPlayState === "running" && i.offsetParent !== undefined && getComputedStyle(i.parentElement).display !== "none").length`;

caso("festa: neve e dourado no bloqueio, sem nenhum texto a mais; parada, a neve para", async () => {
  await abre({ prefs: { festas: NATAL_HOJE } }, { semMovimento: false });
  await p.ate(`(${FESTA}) === "natal"`);
  assert.ok(await p.ver(NEVE) > 0);
  assert.equal(await p.ver(`getComputedStyle(document.querySelector(".bl-nucleo")).color`), "rgb(244, 200, 98)");
  assert.doesNotMatch(await p.ver("document.body.innerText"), /natal|feliz|ano novo/i);
  await p.ver("__acelerar(40)");
  await p.ate(`document.querySelector(".fs-neve.is-parada")`);
  assert.equal(await p.ver(NEVE), 0);
});

caso("festa: o cenário fica atrás, não recebe clique e só existe com o tema", async () => {
  await abre({ prefs: { festas: NATAL_HOJE } });
  await p.ate(`document.querySelector(".bl-root .fs-chao") && document.querySelectorAll(".bl-nucleo .fs-luzes circle").length === 24`);
  assert.equal(await p.ver(`getComputedStyle(document.querySelector(".fs-cenario")).pointerEvents`), "none");
  const fundo = `getComputedStyle(document.querySelector(".hl-root")).backgroundColor`;
  await entra();
  await p.ate(`document.querySelector(".hj-root .fs-cenario") && document.querySelector(".fs-linha button")`);
  assert.equal(await p.ver(fundo), "rgb(5, 10, 24)");
  assert.ok(await p.ver(`document.querySelector(".hl-root").scrollWidth <= innerWidth`));
  await p.ver(`document.querySelector(".fs-linha button").click()`);
  await p.ate(`(${FESTA}) === ""`);
  assert.notEqual(await p.ver(fundo), "rgb(5, 10, 24)"); // o fundo de sempre volta na hora
});

caso("festa: quem escolheu outro fundo ou alto contraste fica com ele, e os enfeites continuam", async () => {
  for (const prefs of [{ background_style: "space" }, { background_style: "classic" }, { a11y_high_contrast: true }]) {
    await abre({ prefs: { ...prefs, festas: NATAL_HOJE } });
    await entra();
    await p.ate(`document.querySelector(".hj-root .fs-cenario") && document.querySelector(".hl-orb .fs-luzes")`);
    assert.notEqual(await p.ver(`getComputedStyle(document.querySelector(".hl-root")).backgroundColor`), "rgb(5, 10, 24)", JSON.stringify(prefs));
    await p.fechar();
  }
});

caso("festa: na volta do Foco o tema espera uns 3 s e aparece sozinho", async () => {
  await abre({ prefs: { festas: NATAL_HOJE }, hoje: { modo: { id: "foco", rotulo: "Modo Foco" } } });
  await entra();
  await p.ate(`document.querySelector(".hj-modo") && (${FESTA}) === ""`);
  pc.hoje = {};
  await p.ver(`document.dispatchEvent(new Event("visibilitychange")), window.dispatchEvent(new Event("jarvis-familia")), 1`);
  await p.ate(`!document.querySelector(".hj-modo")`, 40000);
  await espera(1200);
  assert.equal(await p.ver(FESTA), "");
  await p.ate(`(${FESTA}) === "natal"`, 6000);
});

caso("festa: modo leve tira a neve e deixa a cor", async () => {
  await abre({ prefs: { festas: NATAL_HOJE } }, { semMovimento: false });
  await p.ate(`(${FESTA}) === "natal"`);
  await p.ver(`document.documentElement.classList.add("is-leve")`);
  assert.equal(await p.ver(NEVE), 0);
});

caso("festa: na tela Hoje aparece e o botão tira tudo na hora", async () => {
  await abre({ prefs: { festas: NATAL_HOJE } }, { semMovimento: false });
  await entra();
  await p.ate(`document.querySelector(".hj-root .fs-linha button")`);
  assert.ok(await p.ver(`Boolean(document.querySelector(".hj-root .fs-neve") && document.querySelector(".hl-orb .fs-estrela"))`));
  // a tela ainda se arruma logo depois de entrar: o clique por posição caía ao lado do botão
  await p.ver(`document.querySelector(".fs-linha button").click()`);
  await p.ate(`(${FESTA}) === ""`);
  assert.equal(await p.ver(`document.querySelectorAll("[class*='fs-']").length`), 0);
  assert.equal(pediu("PATCH /api/prefs"), 1);
});

caso("festa: com visita o tema aparece, sem o botão", async () => {
  await abre({ prefs: { festas: NATAL_HOJE }, hoje: { acesso: "familia" } });
  await entra();
  await p.ate(`document.querySelector(".hj-root .fs-linha")`);
  assert.equal(await p.ver(`document.querySelector(".fs-linha button")`), null);
});

caso("festa: no Foco o tema espera, e fora de época não sobra nada", async () => {
  await abre({ prefs: { festas: NATAL_HOJE }, hoje: { modo: { id: "foco", rotulo: "Modo Foco" } } });
  await entra();
  await p.ate(`document.querySelector(".hj-modo") && (${FESTA}) === ""`);
  await p.fechar();
  await abre({ prefs: { festas: { ...NATAL_HOJE, natal: [md(5), md(6)] } } });
  assert.equal(await p.ver(`(${FESTA}) + document.querySelectorAll("[class*='fs-']").length`), "0");
});

caso("virada: conta na tela Hoje, festeja à meia-noite uma vez e o bloqueio não diz nada", async () => {
  await abre({ prefs: { festas: { ativo: true, natal: ["12-24", "12-26"], ano_novo: ["12-31", "01-01"], desligado: "" } } }, { agora: "2026-12-31T23:50:00" });
  await p.ate(`(${FESTA}) === "ano_novo"`);
  assert.doesNotMatch(await p.ver("document.body.innerText"), /faltam|2027|feliz/i);
  assert.equal(await p.ver(`document.querySelectorAll(".fs-neve, .fs-fogo").length`), 0);
  await entra();
  assert.equal(await p.ver(`getComputedStyle(document.querySelector(".hl-root")).backgroundColor`), "rgb(5, 10, 24)"); // céu e luzes também no Ano Novo
  assert.equal(await p.ver(`document.querySelectorAll(".hl-orb .fs-luzes circle").length`), 24);
  const TEXTO = `document.querySelector(".fs-virada")?.textContent || ""`;
  await p.ate(`/^Faltam para 202700:0\\d:\\d\\d$/.test(${TEXTO})`);
  assert.equal(await p.ver(`getComputedStyle(document.querySelector(".fs-fogo")).display`), "none");
  await p.ver(`__data("2026-12-31T23:59:57")`);
  await p.ate(`(${TEXTO}) === "Feliz Ano Novo"`);
  assert.ok(await p.ver("Date.now()") >= new Date("2027-01-01T00:00:00").getTime());
  assert.equal(await p.ver(`getComputedStyle(document.querySelector(".fs-fogo")).display`), "block");
  await p.ver(`__data("2027-01-01T00:01:05"); __acelerar(30)`);
  await p.ate(`(${TEXTO}) === "" && !document.documentElement.dataset.virada`);
  await p.ver(`__acelerar(1); __data("2027-01-01T00:00:20"); document.dispatchEvent(new Event("visibilitychange"))`);
  await espera(300);
  assert.equal(await p.ver(TEXTO), ""); // já festejou
  assert.equal(pediu("POST /api/speak"), 0);
});

// ------------------------------------------------------------------ os próprios testes
test("sem navegador, o erro diz o que falta", async () => {
  await assert.rejects(abrirNavegador(null), /Não achei o Edge nem o Chrome/);
});

test("o PC de mentira não sai da pasta dele nem finge conhecer uma rota", async () => {
  const raiz = path.join(RAIZ, "src");
  for (const fora of ["/../package.json", "/..%2f..%2fpackage.json", "/..\\package.json", "/%2e%2e/package.json"]) {
    const a = arquivoDe(raiz, fora);
    assert.ok(a === null || a.startsWith(raiz + path.sep), `${fora}: ${a}`);
  }
  assert.equal(arquivoDe(raiz, "/%"), null);
  assert.equal(arquivoDe(raiz, "/main.jsx"), path.join(raiz, "main.jsx"));
  const s = await abrirServidor(raiz);
  try {
    assert.equal((await fetch(`${s.url}/api/rota/que/nao/existe`)).status, 404);
  } finally {
    await s.fechar();
  }
});

// ------------------------------------------------------------------ V9.6.5: conectar o celular
const APARELHO = { id: "a1", nome: "Celular de teste", ha_s: 40, app: "9.6.4", atualizar: true, pediu_s: null };
const AJUDA = { pc: "9.6.5", rede: true, app_no_pc: "9.6.5", celulares: [APARELHO], remoto: false, pedidos: 0, nuvem: { ligada: true, ha_s: 60 }, tailscale: false };
const REDE = { url: "http://192.168.0.10:5173/?token=t", app_pair_url: "http://192.168.0.10:8000/api/mobile/pair?token=t", network_mode: true };
caso("celular: a pergunta abre o passo a passo com o código, cabe em 320 px e fecha com Esc", async () => {
  await abre({ extra: { "/api/mobile/ajuda": AJUDA, "/api/network-access": REDE } }, { largura: 320, altura: 640 });
  await entra();
  pc.avisar({ type: "open_panel", panel: "celular", client_id: null });
  await p.ate(`document.querySelector(".cc-qr canvas")`);
  assert.equal(await p.ver(`document.querySelectorAll(".cc-passos li.is-ok").length`), 1); // aparelho antigo e uso recente não contam
  assert.match(await p.ver(`document.querySelector(".cc-nova").textContent`), /por cima/);
  assert.ok(await p.ver(`document.querySelector(".jm").scrollWidth <= document.querySelector(".jm").clientWidth`));
  await p.tecla("Escape");
  await p.ate(`!document.querySelector(".cc")`);
});

caso("celular: o código que atrasa avisa, tenta de novo sozinho e aparece", async () => {
  await abre({ extra: { "/api/mobile/ajuda": AJUDA, "/api/network-access": { url: "", app_pair_url: "", network_mode: true } } });
  await entra();
  pc.avisar({ type: "open_panel", panel: "celular", client_id: null });
  await p.ate(`document.querySelector(".cc-sem")?.textContent.includes("não está pronto")`);
  assert.equal(await p.ver(`Boolean(document.querySelector(".cc-qr"))`), false);
  assert.match(await p.ver(`document.querySelector(".cc-sem button").textContent`), /Tentar de novo/);
  pc.extra["/api/network-access"] = REDE;
  await p.ate(`document.querySelector(".cc-qr canvas")`, 9000);
  assert.equal(await p.ver(`Boolean(document.querySelector(".cc-sem"))`), false);
});

caso("celular: bloquear ou chegar visita com a janela aberta tira o código da tela", async () => {
  await abre({ extra: { "/api/mobile/ajuda": AJUDA, "/api/network-access": REDE } });
  await entra();
  for (const code of ["locked", "guest"]) {
    pc.avisar({ type: "open_panel", panel: "celular", client_id: null });
    await p.ate(`document.querySelector(".cc-qr canvas")`);
    await p.ver(`window.dispatchEvent(new CustomEvent("jarvis_access_denied", { detail: { code: "${code}" } })), 1`);
    await p.ate(`!document.querySelector(".cc-qr, .jm")`);
    if (code === "locked") { await p.ate(`document.querySelector(".bl-root")`); await espera(2500); await entra(); }
  }
});

caso("celular: bloqueado, o aviso não abre a janela nem pede o código", async () => {
  await abre({ extra: { "/api/mobile/ajuda": AJUDA, "/api/network-access": REDE } });
  pc.avisar({ type: "open_panel", panel: "celular", client_id: null });
  await espera(400);
  assert.equal(await p.ver(`Boolean(document.querySelector(".cc, .jm"))`), false);
  assert.equal(pediu("GET /api/network-access"), 0);
});

// ------------------------------------------------------------------ V9.6.5: a pergunta da manhã
const DIARIO = (manha) => ({ fechado: false, checkin: "perguntado", manha, registros: [], a_vencer: [], consulta_junto: [], semana: "", sugestao: null, nao_sugerir: [], dor: null,
  tipos: [], regioes: [], estados: [{ id: "bem", nome: "bem" }], sonos: ["muito bem", "bem", "mais ou menos", "mal", "muito mal"], comparacao: null, fecho: null, rever: "", emergencia: "", resumo_semanal: false });
const PASSO = (passo, mais = {}) => ({ passo, sono: "", energia: null, ontem: "", data: "Natal", ...mais });

caso("manhã: sono, ontem com a data e confirmação; só o GUARDAR grava, e cabe em 320 px", async () => {
  await abre({ extra: { "/api/diario-saude": DIARIO(PASSO("sono")), "/api/diario-saude/checkin": { fala: "x", socorro: false, ...DIARIO(PASSO("ontem")) },
    "/api/diario-saude/manha/guardar": { fala: "x", ...DIARIO(null), checkin: "respondido" } } }, { largura: 320, altura: 640 });
  await entra();
  pc.avisar({ type: "diario_saude", aba: "checkin", client_id: null });
  const TITULO = `document.querySelector(".ds-checkin h3")?.textContent`;
  await p.ate(`(${TITULO}) === "Como foi a noite de sono?"`);
  assert.equal(await p.ver(`document.querySelectorAll(".ds-estados button").length`), 5);
  pc.extra["/api/diario-saude"] = DIARIO(PASSO("ontem"));
  await p.ver(`document.querySelectorAll(".ds-estados button")[1].click()`);
  await p.ate(`(${TITULO}) === "E ontem, Natal, como foi?"`);
  pc.extra["/api/diario-saude"] = DIARIO(PASSO("confirmar", { sono: "bem", ontem: "ceia em casa" }));
  pc.avisar({ type: "diario_saude", aba: "", client_id: null });
  await p.ate(`(${TITULO}) === "É isso, senhor?"`);
  assert.match(await p.ver(`document.querySelector(".ds-resumo").textContent`), /dormiu bem.*ceia em casa/);
  assert.equal(pediu("POST /api/diario-saude/manha/guardar"), 0);
  assert.ok(await p.ver(`document.querySelector(".ds").scrollWidth <= document.querySelector(".ds").clientWidth`));
  await p.ver(`[...document.querySelectorAll(".ds-checkin button")].find((b) => b.textContent === "GUARDAR").click()`);
  await p.ate(`(${TITULO})?.startsWith("Por hoje é isso")`);
  assert.equal(pediu("POST /api/diario-saude/manha/guardar"), 1);
});

caso("manhã: corrigir ontem na confirmação manda só o campo mudado, e a energia guardada se corrige", async () => {
  const conf = DIARIO(PASSO("confirmar", { sono: "bem", ontem: "ceia em casa" }));
  await abre({ extra: { "/api/diario-saude": conf, "/api/diario-saude/checkin": { fala: "x", socorro: false, ...DIARIO(PASSO("confirmar", { sono: "bem", ontem: "ceia na rua" })) } } }, { largura: 320, altura: 640 });
  await entra();
  pc.avisar({ type: "diario_saude", aba: "checkin", client_id: null });
  const BOTAO = (t) => `[...document.querySelectorAll(".ds button")].find((b) => b.textContent === "${t}")`;
  await p.ate(`Boolean(${BOTAO("CORRIGIR")})`);
  await p.ver(`${BOTAO("CORRIGIR")}.click()`);
  await p.ate(`document.querySelector(".ds-checkin form input")?.value === "ceia em casa"`);
  assert.ok(await p.ver(`document.querySelector(".ds").scrollWidth <= document.querySelector(".ds").clientWidth`));
  await p.ver(`(() => { const c = document.querySelector(".ds-checkin form input"); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(c, "ceia na rua"); c.dispatchEvent(new Event("input", { bubbles: true })); })()`);
  await p.ver(`document.querySelector(".ds-checkin form [type=submit]").click()`);
  await p.ate(`/dormiu bem.*ceia na rua/.test(document.querySelector(".ds-resumo")?.textContent || "")`);
  assert.equal(pediu("POST /api/diario-saude/checkin"), 1);
  pc.extra["/api/diario-saude"] = { ...DIARIO(null), registros: [{ id: "dia-2026-12-25", tipo: "dia", em: "2026-12-25T10:00", texto: "Você disse que dormiu bem", detalhe: "", estado: "", dia: "", sono: "bem", energia: 4, fonte: "x", festa: "", vale_ate: "", versao: "a" }] };
  pc.avisar({ type: "diario_saude", aba: "registros", client_id: null });
  await p.ate(`Boolean(document.querySelector(".ds-lista li"))`);
  await p.ver(`${BOTAO("CORRIGIR")}.click()`);
  await p.ate(`document.querySelector('select[aria-label="Energia de 1 a 5"]')?.value === "4"`);
});

// ------------------------------------------------------------------ V9.6.5: o calendário
const AGORA_CAL = "2026-12-15T10:00:00";
const EV = (mais) => ({ id: mais.titulo, dia_todo: false, ate: mais.de, inicio: "15:00", fim: "16:00", local: "", lembrete: null, link: "", ...mais });
const CAL = (mais = {}) => ({ de: "2026-11-29", ate: "2027-01-02", hoje: "2026-12-15", conectado: true, reservado: false, fonte: "Agenda (iCal)", em: "2026-12-15T09:58", erro: "", aviso: "",
  datas: [{ dia: "2026-12-25", tipo: "festa", nome: "Natal" }], eventos: [EV({ titulo: "Dentista", de: "2026-12-17", local: "Rua das Flores, 10", lembrete: 30, link: "https://www.google.com/calendar/event?eid=1" }), EV({ titulo: "Viagem", dia_todo: true, inicio: "", fim: "", de: "2026-12-22", ate: "2026-12-24" })], ...mais });
const CASA = (d) => `document.querySelector('.cal-grade [data-dia="${d}"]')`;

for (const [largura, altura] of [[1280, 800], [320, 640]]) {
  caso(`calendário: mês, dia com hora, local e lembrete, e novo só depois de conferir (${largura}px)`, async () => {
    await abre({ extra: { "/api/calendario": CAL(), "/api/calendario/preparar": { titulo: "Almoço", quando: "quinta, 17/12, às 15:30", local: "", choque: ["Dentista às 15:00"], sem_conferir: "Não consegui conferir choque com o que vale o dia todo: Viagem.", url: "https://calendar.google.com/calendar/render?x=1" } } }, { largura, altura, agora: AGORA_CAL });
    await entra();
    pc.avisar({ type: "open_panel", panel: "calendario", vista: "mes", dia: "", client_id: null });
    await p.ate(`${CASA("2026-12-17")}?.getAttribute("aria-label").includes("1 compromisso")`);
    assert.equal(await p.ver(`document.querySelectorAll(".cal-casa").length`), 35);
    assert.match(await p.ver(`${CASA("2026-12-25")}.className`), /is-festa/);
    assert.match(await p.ver(`document.querySelector(".cal-estado").textContent`), /atualizado hoje às 09:58/);
    assert.match(await p.ver(`document.querySelector(".cal-dia").textContent`), /Nenhum compromisso neste dia/);
    await p.ver(`${CASA("2026-12-17")}.click()`);
    await p.ate(`document.querySelector(".cal-dia h4").textContent === "quinta, 17 de dezembro"`);
    assert.match(await p.ver(`document.querySelector(".cal-lista").textContent`), /15:00 às 16:00.*Dentista.*Rua das Flores, 10.*lembrete 30 min antes/);
    assert.ok(await p.ver(`document.querySelector(".cal").scrollWidth <= document.querySelector(".cal").clientWidth && document.documentElement.scrollWidth <= innerWidth`));
    await p.ver(`window.__abriu = []; window.open = (u) => { window.__abriu.push(u); return {}; }; document.querySelector(".cal-editar").click()`);
    assert.deepEqual(await p.ver(`window.__abriu.splice(0)`), ["https://www.google.com/calendar/event?eid=1"]);
    await p.ver(`[...document.querySelectorAll(".cal-acoes button")][0].click()`);
    await p.ate(`document.activeElement?.closest(".cal-novo")`);
    await p.ver(`(() => { const c = document.querySelector(".cal-novo input"); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(c, "Almoço"); c.dispatchEvent(new Event("input", { bubbles: true })); })()`);
    await p.ver(`document.querySelector(".cal-novo [type=submit]").click()`);
    await p.ate(`document.querySelector(".cal-novo .is-choque")`);
    assert.match(await p.ver(`document.querySelector(".cal-novo").textContent`), /Não consegui conferir choque com o que vale o dia todo/);
    assert.equal(await p.ver(`window.__abriu.length`), 0);
    await p.ver(`document.querySelector(".cal-novo .is-sim").click()`);
    await p.ate(`window.__abriu.length === 1 && !document.querySelector(".cal-novo")`);
    await p.tecla("Escape");
    await p.ate(`!document.querySelector(".cal")`);
  });
}

caso("calendário: sem conexão diz o erro e não afirma que o dia está livre", async () => {
  await abre({ extra: { "/api/calendario": CAL({ eventos: [], em: "", erro: "Sem conexão com a agenda agora." }) } }, { agora: AGORA_CAL });
  await entra();
  pc.avisar({ type: "open_panel", panel: "calendario", vista: "dia", dia: "2026-12-17", client_id: null });
  await p.ate(`document.querySelector(".cal-estado.is-erro")`);
  assert.match(await p.ver(`document.querySelector(".cal-estado").textContent`), /Não mostro compromissos até conseguir ler/);
  assert.equal(await p.ver(`document.querySelector(".cal").textContent.includes("Nenhum compromisso")`), false);
});

caso("calendário: bloqueado, o aviso não abre a janela nem pede a agenda", async () => {
  await abre({ extra: { "/api/calendario": CAL() } });
  pc.avisar({ type: "open_panel", panel: "calendario", vista: "mes", dia: "", client_id: null });
  await espera(400);
  assert.equal(await p.ver(`Boolean(document.querySelector(".cal"))`), false);
  assert.equal(pediu("GET /api/calendario"), 0);
});

// ------------------------------------------------------------------ desbloqueio animado (V9.6.8)
const FASE = `document.querySelector(".db-root")?.className || ""`;
const GUARDA = `window.__fases = []; new MutationObserver(() => { const f = ${FASE}; if (f && __fases.at(-1) !== f) __fases.push(f); }).observe(document.body, { childList: true, subtree: true, attributes: true })`;
const COMPLETO = { lock_motion: "forte" };
// ------------------------------------------------------------------ por que abriu (V9.6.8)
const AVISO = `document.querySelector(".notice-toast")?.textContent || ""`;
caso("motivo: entrar pelo PIN diz que foi pelo PIN; F5 com a sessão valendo abre sem câmera e diz isso", async () => {
  await abre();
  await entra();
  await p.ate(`(${AVISO}).startsWith("Aberta pelo PIN às ")`);
  pc.pedidos.length = 0;
  await p.ver(`location.reload()`);
  await espera(300);
  await p.ate(`(${AVISO}).startsWith("Aberta sem nova leitura: a entrada pelo PIN, às ")`);
  assert.equal(pediu("POST /api/access/retomar"), 1);
  assert.equal(pediu("POST /api/auth/verify"), 0);
});

caso("motivo: sessão vencida ou central fechada tempo demais: F5 para no bloqueio, e só o PIN ou o rosto abrem", async () => {
  await abre();
  await entra();
  pc.venceu = true; // o PC diz que não dá para reabrir, mesmo com o navegador achando que dá
  await p.ver(`window.__viu = 0; location.reload()`);
  await espera(300);
  await p.ate(PALAVRA("BLOQUEADO"));
  await espera(400);
  assert.equal(await p.ver(`Boolean(document.querySelector(".hl-root, .dk-root"))`), false);
  assert.equal(pc.aberta, false); // o próprio PC trancou, ao negar: a tela não precisa mandar
  assert.equal(pediu("POST /api/access/lock"), 0);
  pc.venceu = false;
  await p.ate(`[...document.querySelectorAll(".bl-btn")].some((b) => b.textContent === "Digitar o PIN")`);
  await entra();
});

caso("motivo: a hora guardada no navegador não manda: sem ela, o PC liberado reabre do mesmo jeito", async () => {
  await abre();
  await entra();
  await p.ver(`localStorage.removeItem("jarvis.lastLogin"); location.reload()`);
  await espera(300);
  await p.ate(`(${AVISO}).startsWith("Aberta sem nova leitura: ")`);
  assert.equal(pediu("POST /api/access/lock"), 0);
});

caso("motivo: o rosto lido sozinho ao abrir diz que foi sozinho, e a visita não vê motivo nenhum", async () => {
  await abre({ prefs: { lock_guest_enabled: true }, extra: { "/api/guest/enter": { state: "guest", effective: "guest", enforced: true } } });
  pc.face = "ok";
  await p.ver(`location.reload()`);
  await espera(200);
  await p.ate(`(${AVISO}).startsWith("Aberta pelo rosto, lido sozinho, às ")`);
  pc.face = "vazio";
  pc.bloquear();
  await p.ate(PALAVRA("BLOQUEADO"));
  await p.ate(`(${AVISO}) === ""`, 9000);
  await p.clica("Mais");
  await p.ate(`document.querySelector(".bl-menu")`);
  await p.clica("Modo visitante");
  await p.ate(`!document.querySelector(".bl-root")`);
  await espera(300);
  assert.equal(await p.ver(AVISO), "");
});

caso("desbloqueio: rosto converge, abre na hora com os bytes ainda andando, e a central já recebe clique", async () => {
  await abre({ prefs: COMPLETO });
  await p.ate(`!document.querySelector(".db-root")`); // a leitura de antes já recuou: parada, não há nada na página
  await p.ver(GUARDA);
  Object.assign(pc, { face: "ok", demoraRosto: 600 });
  await p.tecla(" ");
  await p.ate(`document.querySelector(".db-root.is-vem.is-completo")`);
  assert.equal(await p.ver(`document.querySelectorAll(".db-root b").length`), 48);
  await p.ate(`document.querySelector(".hl-root")`);
  const [fase, clique, texto] = await p.ver(`[${FASE}, Boolean(document.elementFromPoint(innerWidth / 2, innerHeight / 2)?.closest(".db-root")), document.querySelector(".db-root")?.textContent]`);
  assert.match(fase, /is-entra/); // a central abriu durante a animação, não depois
  assert.equal(clique, false);
  const longe = await p.ver(`(() => { const c = document.querySelector(".db-centro"); c.style.transition = "none"; const a = c.getBoundingClientRect(), b = document.querySelector(".hl-orb .wo").getBoundingClientRect(); return Math.hypot(a.x - b.x - b.width / 2, a.y - b.y - b.height / 2); })()`);
  assert.ok(longe < 3, `a luz termina no reator da central (${longe} px)`);
  assert.match(texto, /^[01]*$/); // só bytes: nem nome, nem resultado, nem porcentagem
  await p.ate(`!document.querySelector(".db-root")`, 3000);
  assert.deepEqual(await p.ver(`__fases`), ["db-root is-vem is-completo", "db-root is-entra is-completo"]);
});

caso("desbloqueio: PIN curto não anima; errado, com 4 ou 8 números, recua igual; certo entra", async () => {
  await abre({ prefs: COMPLETO });
  await p.ate(`!document.querySelector(".db-root")`);
  await p.ver(GUARDA);
  await p.digita("12");
  await p.tecla("Enter");
  await p.ate(`document.querySelector('.pp-msg[role="alert"]')`);
  assert.deepEqual(await p.ver(`__fases`), []); // digitar não mexe em nada: não conta quantos números são
  const recuo = [];
  for (const errado of ["1212", "12121212"]) {
    while (await p.ver(BOLINHAS)) await p.tecla("Backspace");
    await p.digita(errado);
    await p.tecla("Enter");
    await p.ate(`document.querySelector(".db-root.is-volta")`);
    recuo.push(await p.ver(`document.querySelector(".db-root").outerHTML`));
    assert.notEqual(await p.ver(`getComputedStyle(document.querySelector(".bl-nucleo")).color`), "rgb(251, 113, 133)"); // sem vermelho no núcleo
    await p.ate(`!document.querySelector(".db-root") && !document.querySelector(".pp-ok").disabled`);
  }
  assert.equal(recuo[0], recuo[1]);
  assert.equal(await p.ver(H1), "PIN INCORRETO");
  await entra();
  assert.match(await p.ver(`__fases.at(-1)`), /is-entra/);
});

for (const [nome, prefs, tela, antes] of [["Desligado", { lock_motion: "leve" }, {}, ""], ["Modo Gamer", { ...COMPLETO, modo_gamer: { ativo: true } }, {}, ""],
  ["modo leve do PC", COMPLETO, {}, `document.documentElement.classList.add("is-leve")`], ["janela escondida", COMPLETO, {}, `document.documentElement.classList.add("is-app-hidden")`],
  ["reduzir movimento do Windows", COMPLETO, { semMovimento: true }, ""]]) {
  caso(`desbloqueio: ${nome}: abre igual, sem nenhum byte`, async () => {
    await abre({ prefs }, tela);
    if (antes) await p.ver(antes);
    await p.ver(GUARDA);
    pc.face = "ok";
    await p.tecla(" ");
    await p.ate(`document.querySelector(".hl-root")`);
    await espera(200);
    assert.deepEqual(await p.ver(`__fases`), []);
  });
}

caso("desbloqueio: cancelar e visita recuam; bloquear no meio da animação a apaga", async () => {
  await abre({ prefs: { lock_guest_enabled: true }, extra: { "/api/guest/enter": { state: "guest", effective: "guest", enforced: true } } });
  pc.demoraRosto = 1500;
  await p.tecla(" ");
  await p.ate(`document.querySelector(".db-root.is-vem.is-discreto")`);
  await p.tecla("Escape");
  await p.ate(`document.querySelector(".db-root.is-volta")`);
  await p.ate(`!document.querySelector(".db-root")`);
  await espera(1200); // a leitura cancelada termina
  await p.clica("Mais");
  await p.ate(`document.querySelector(".bl-menu")`);
  await p.clica("Modo visitante");
  await p.ate(`!document.querySelector(".bl-root") && document.querySelector(".db-root.is-volta")`);
  await p.fechar();
  await abre({ prefs: COMPLETO });
  await entra();
  await p.ate(`document.querySelector(".db-root.is-entra")`);
  pc.bloquear();
  await p.ate(PALAVRA("BLOQUEADO"));
  assert.equal(await p.ver(FASE), ""); // núcleo aceso sobre a tela trancada seria mentira
});

// ------------------------------------------------------------------ microfone do rodapé
caso("microfone: o botão não sai do lugar parado, abrindo, ouvindo ou falando, no tablet e no celular", async () => {
  const mede = (estado, legenda) => p.ver(`(() => { const w = document.querySelector(".hc-mic-wrap"); w.className = "hc-mic-wrap is-${estado}";
    w.querySelector(".hc-mic-cap").textContent = ${JSON.stringify(legenda)}; const r = w.querySelector(".hl-mic").getBoundingClientRect(); return [r.left, r.top, r.width]; })()`);
  await abre({}, { largura: 820, altura: 1180 });
  await entra();
  for (const [w, h] of [[820, 1180], [641, 900], [900, 700], [390, 844]]) {
    await p.tamanho(w, h);
    await espera(150);
    const parado = await mede("idle", "FALAR");
    assert.ok(parado[2] >= 44, `sem botão em ${w}px`);
    for (const [e, l] of [["idle", "ABRINDO…"], ["listening", "OUVINDO · TOQUE P/ ENVIAR"], ["processing", "AGUARDE"], ["speaking", "FALANDO"]]) {
      assert.deepEqual(await mede(e, l), parado, `${w}px, ${l}`);
    }
  }
});
