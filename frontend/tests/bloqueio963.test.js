// V9.6.3: a tela de bloqueio nova: rosto, PIN, erro, privacidade e modo leve.
import { before, test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import {
  DESCANSO_MS, ESTADOS, ateOProximoMinuto, climaGeral, depoisDoErro, depoisDoRosto, dicaDoEstado, digitoAbrePin, mexeuChamaRosto, estadoDoJarvis, estadoDoNucleo,
  erroDaEntrada, paradaEm, teclaDoPin, tempoDaLegenda,
} from "../src/utils/bloqueio.js";
import { ACCENTS } from "../src/utils/lockAppearance.js";

const ler = (p) => readFileSync(new URL(p, import.meta.url), "utf8").replace(/\r\n/g, "\n");
const app = ler("../src/App.jsx");
const css = ler("../src/bloqueio.css");

// A tela desenhada de verdade (HTML), para conferir o que aparece em cada estado.
let desenha;
let desenhaPin;
before(async () => {
  const { build } = await import("esbuild");
  const { createRequire } = await import("node:module");
  const saida = await build({
    stdin: { contents: `export { renderToStaticMarkup } from "react-dom/server"; export { createElement } from "react";
      export { default as LockScreen } from "./components/LockScreen.jsx"; export { default as PinPad } from "./components/PinPad.jsx";`,
    resolveDir: fileURLToPath(new URL("../src", import.meta.url)), loader: "js" },
    bundle: true, write: false, format: "cjs", platform: "node", jsx: "automatic", loader: { ".css": "empty" }, logLevel: "error",
    define: { "import.meta.env": "{\"BASE_URL\":\"/\"}" },
  });
  globalThis.window ??= { location: { hostname: "localhost", port: "8000", protocol: "http:", origin: "http://localhost:8000", search: "", href: "" }, addEventListener() {} };
  globalThis.sessionStorage ??= { getItem: () => null, setItem() {}, removeItem() {} };
  globalThis.localStorage ??= { getItem: () => null, setItem() {}, removeItem() {} };
  const m = { exports: {} };
  new Function("module", "exports", "require", saida.outputFiles[0].text)(m, m.exports, createRequire(import.meta.url));
  const { renderToStaticMarkup, createElement, LockScreen, PinPad } = m.exports;
  desenha = (props) => renderToStaticMarkup(createElement(LockScreen, { onFace() {}, onPin() {}, hasPin: true, pin: { onSubmit() {}, onCancel() {} }, ...props }));
  desenhaPin = (props) => renderToStaticMarkup(createElement(PinPad, { onSubmit() {}, onCancel() {}, ...props }));
});

test("cada estado tem palavra e cor próprias, e a tela mostra as duas", () => {
  const casos = [["ready", "BLOQUEADO"], ["scanning", "RECONHECENDO"], ["verified", "RECONHECIDO"], ["pin", "DIGITE O PIN"], ["failed", "NÃO RECONHECIDO"]];
  for (const [phase, palavra] of casos) {
    const e = estadoDoNucleo({ phase, motivo: phase === "failed" ? "rosto" : "" });
    assert.equal(e.palavra, palavra);
    const html = desenha({ phase, motivo: phase === "failed" ? "rosto" : "" });
    assert.match(html, new RegExp(`<h1>${palavra}</h1>`));
    if (phase !== "ready") assert.ok(html.includes(`--bl:${e.cor}`), phase); // bloqueado usa a cor de destaque escolhida
  }
  assert.equal(new Set(Object.values(ESTADOS).map((e) => e.cor)).size, 5);
  assert.equal(estadoDoNucleo({ phase: "failed", motivo: "camera" }).palavra, "SEM CÂMERA");
  assert.equal(estadoDoNucleo({ phase: "pin", pinErro: "incorreto" }).palavra, "PIN INCORRETO");
  assert.equal(estadoDoNucleo({ phase: "pin", pinErro: "bloqueado" }).id, "erro");
});

test("rosto: quem só passa não gera aviso, e depois de duas vezes sem ninguém ele descansa", () => {
  const vazio = { verified: false, saw_face: false, message: "Não consegui ver o seu rosto.", retry_in: 20 };
  const um = depoisDoRosto(vazio, { trigger: "auto", hasPin: true, semRosto: 0 });
  assert.deepEqual([um.phase, um.message, um.semRosto], ["ready", "", 1]);
  assert.ok(um.rearmar < DESCANSO_MS);
  const dois = depoisDoRosto(vazio, { trigger: "auto", hasPin: true, semRosto: um.semRosto });
  assert.deepEqual([dois.phase, dois.message], ["ready", ""]);
  assert.ok(dois.rearmar >= DESCANSO_MS);
});

test("rosto: pedi e a câmera não me viu, o PIN abre na hora; sem PIN, a tela explica", () => {
  const vazio = { verified: false, saw_face: false, message: "Não consegui ver o seu rosto.", retry_in: 20 };
  const r = depoisDoRosto(vazio, { trigger: "button", hasPin: true });
  assert.equal(r.phase, "pin");
  assert.match(r.message, /Digite o PIN/);
  assert.equal(r.rearmar, -1); // nada de tentar de novo por conta própria
  assert.equal(depoisDoRosto(vazio, { trigger: "button", hasPin: false }).phase, "failed");
});

test("rosto: reconhecido, não reconhecido e pulado", () => {
  assert.deepEqual(depoisDoRosto({ verified: true, saw_face: true, message: "Olá" }, { trigger: "auto", semRosto: 1 }),
    { phase: "verified", message: "Olá", motivo: "", rearmar: -1, semRosto: 0 });
  const nao = depoisDoRosto({ verified: false, saw_face: true, message: "Não reconheci você." }, { hasPin: true });
  assert.deepEqual([nao.phase, nao.motivo], ["failed", "rosto"]);
  assert.equal(depoisDoRosto({ skipped: true, message: "", retry_in: 30 }, { trigger: "auto" }).phase, "ready");
});

test("erro da câmera: PIN na hora, sem repetir sozinho e sem texto técnico", () => {
  const err = Object.assign(new Error("cv2.error -215 VideoCapture"), { status: 500 });
  const pedi = depoisDoErro(err, { trigger: "button", hasPin: true });
  assert.equal(pedi.phase, "pin");
  const sozinho = depoisDoErro(err, { trigger: "auto", hasPin: true });
  assert.equal(sozinho.phase, "ready");
  for (const r of [pedi, sozinho, depoisDoErro(err, { hasPin: false })]) {
    assert.doesNotMatch(r.message, /cv2|VideoCapture/);
    assert.equal(r.rearmar, undefined);
  }
  assert.match(depoisDoErro(new Error("Failed to fetch"), {}).message, /não respondeu/);
  assert.match(app, /const falhou = \(err\) => mostrar\(depoisDoErro/); // e o erro não arma outra tentativa
});

test("a tentativa que ninguém pediu falha em silêncio", () => {
  assert.match(app, /quieto: trigger === "auto"/);
  assert.match(ler("../src/components/LockScreen.jsx"), /phase === "failed" && !quieto\) soundManager\.playAlert/);
});

test("PIN: só as bolinhas do que foi digitado, sem dizer quantos números faltam", () => {
  const bolinhas = (html) => (html.match(/class="pp-dots"[^>]*>(.*?)<\/div>/)[1].match(/<span/g) || []).length;
  assert.equal(bolinhas(desenhaPin({})), 0);
  assert.equal(bolinhas(desenhaPin({ initial: "12" })), 2);
  assert.doesNotMatch(desenhaPin({ initial: "12" }), /falta/i);
  const erro = desenhaPin({ erro: "incorreto", message: "PIN incorreto. Tente de novo." });
  assert.match(erro, /role="alert">PIN incorreto/);
  for (const b of ["Apagar", "Entrar", "Voltar"]) assert.ok(erro.includes(`>${b}<`), b);
});

test("PIN: com muitas tentativas, o teclado trava e mostra a espera que o PC mandou", () => {
  const html = desenhaPin({ lockedUntil: Date.now() / 1000 + 300 });
  assert.match(html, /Muitas tentativas\. Tente em [45]:\d\d/);
  assert.equal((html.match(/disabled=""/g) || []).length, 12);
});

test("PIN: digitar um número já abre com ele; com a tecla de acesso, campo de texto ou atalho, não", () => {
  const e = (key, extra = {}) => ({ key, target: { tagName: "BODY" }, ...extra });
  const pronto = { phase: "ready", hasPin: true, keyGate: false };
  assert.equal(digitoAbrePin(e("7"), pronto), "7");
  assert.equal(digitoAbrePin(e("7"), { ...pronto, phase: "scanning" }), "7");
  assert.equal(digitoAbrePin(e("a"), pronto), "");
  assert.equal(digitoAbrePin(e("7"), { ...pronto, keyGate: true }), "");
  assert.equal(digitoAbrePin(e("7"), { ...pronto, hasPin: false }), "");
  assert.equal(digitoAbrePin(e("7"), { ...pronto, phase: "verified" }), "");
  assert.equal(digitoAbrePin(e("7", { ctrlKey: true }), pronto), "");
  assert.equal(digitoAbrePin(e("7", { target: { tagName: "INPUT" } }), pronto), "");
  // o primeiro número não pode ligar a câmera junto (perdia um dígito do PIN); mouse e outra tecla continuam chamando
  const t = (key, extra = {}) => ({ ...e(key, extra), type: "keydown" });
  assert.equal(mexeuChamaRosto(t("7"), pronto), false);
  assert.equal(mexeuChamaRosto(t(" ", { code: "Space" }), pronto), false);
  assert.equal(mexeuChamaRosto(t("a"), pronto), true);
  assert.equal(mexeuChamaRosto(t("7"), { ...pronto, hasPin: false }), true);
  assert.equal(mexeuChamaRosto({ type: "pointermove" }, pronto), true);
  assert.equal(mexeuChamaRosto({ type: "pointermove" }, { ...pronto, phase: "pin" }), false);
  assert.match(app, /r\.phase !== "verified" && \(jaEntrou \|\| lockPhaseRef\.current === "pin"\)/); // o rosto que falha não fecha o PIN aberto
});

test("privacidade: nada pessoal chega ao desenho, mesmo com tudo salvo nas preferências", () => {
  const prefs = { lock_phrase: "FRASE-MINHA", lock_background: "foto", lock_background_v: 9, lock_avatar_enabled: true,
    lock_cards: ["clock", "weather", "spotify", "water", "fan_match"], fan_mode_enabled: true, fan_team: "TIME-X" };
  for (const phase of ["ready", "scanning", "failed", "pin"]) {
    const html = desenha({ phase, prefs, name: "NOME-DO-DONO", liveScan: { frame: null, person: { photo: "FOTO" } } });
    assert.doesNotMatch(html, /FRASE-MINHA|NOME-DO-DONO|FOTO|TIME-X|api\/lock|spotify/i, phase);
    assert.doesNotMatch(html, /<img/, phase);
  }
  assert.equal(climaGeral({ temperature: 19.4, description: "Nublado", place: "Rua da minha casa" }), "19° · Nublado");
  assert.equal(climaGeral({ temperature: null }), "");
});

test("privacidade: do servidor, a tela só lê o clima, e lembrete, timer e jogo não são desenhados sobre ela", () => {
  const src = ler("../src/components/LockScreen.jsx");
  assert.deepEqual([...src.matchAll(/api\("([^"]+)"/g)].map((m) => m[1]), ["/api/weather"]);
  const ini = app.indexOf("        <LockScreen\n");
  const tela = app.slice(ini, app.indexOf('if (screen === "guest") {', ini));
  for (const peca of ["ReminderDue", "TimerPill", "FanGoalOverlay", "PcScanPanel", "OptimizerPanel", "notifItems", "remindersDue"]) assert.ok(!tela.includes(`<${peca}`) && !tela.includes(`{${peca}`), peca);
  assert.match(app, /setSentinelReply\("Um instante\."\)/); // o pedido falado não é escrito na tela
});

test("microfone: a tela mostra o estado, mas nada nela liga a escuta", () => {
  const src = ler("../src/components/LockScreen.jsx");
  assert.doesNotMatch(src, /toggleMic|voice\/mic|getUserMedia/);
  assert.match(app, /<MicStatus mic=\{mic\}[^>]* soVer \/>/);
  assert.match(ler("../src/components/MicStatus.jsx"), /\{!soVer && v\.id !== "sem_resposta" && \(/);
  assert.doesNotMatch(app, /P abre o microfone para UM pedido no bloqueio/);
});

test("entrar: confirmado, abre na hora (V9.6.8: sem o meio segundo parado); as janelas de antes não voltam por cima", () => {
  assert.match(app, /enterMain\(microphoneId, \{ skipSummary: Boolean\(pending\) \}\);\n    \}, 34\);/);
  assert.doesNotMatch(app, /clap_auto_enter/);
  assert.match(app, /\[setNotesOpen, setPhotoWin, setPdfWin, [^\]]*\]\.forEach\(\(fechar\) => fechar\(null\)\)/);
});

test("celular: sem câmera do PC, a tela oferece a digital e o PIN", () => {
  const html = desenha({ phoneApp: true, onBiometric() {} });
  assert.match(html, /Entrar com a digital/);
  assert.match(html, /Digitar o PIN/);
  assert.doesNotMatch(html, /Entrar com o rosto/);
  assert.match(dicaDoEstado({ phone: true, hasPin: false }), /crie um PIN no PC/);
});

test("parada: a animação para depois de uns segundos; leve nem começa; o relógio só anda por minuto", () => {
  assert.equal(paradaEm("normal"), 10_000);
  assert.equal(paradaEm("leve"), 0);
  assert.match(desenha({ prefs: { lock_motion: "leve" } }), /is-parada/);
  assert.match(desenha({ phase: "scanning", prefs: { lock_motion: "leve" } }), /is-parada/); // leve: nem reconhecendo
  assert.equal(ateOProximoMinuto(60_000 * 5 + 59_000), 1020);
  const src = ler("../src/components/LockScreen.jsx");
  assert.doesNotMatch(src, /setInterval|requestAnimationFrame|useNow/);
  assert.match(src, /30 \* 60_000\)/); // clima: de 30 em 30 min
  assert.match(css, /html\.is-leve :is\(\.bl-nucleo > \*, \.bl-tecla\)/); // modo leve do PC
  assert.doesNotMatch(css.replace(/\/\*[\s\S]*?\*\//g, ""), /backdrop-filter|filter:/);
  for (const [, quadros] of css.matchAll(/@keyframes [\w-]+ \{(.*)\}/g)) assert.doesNotMatch(quadros, /(?:width|height|left|top|box-shadow|background)\s*:/);
});

test("estado do Jarvis e tempo da legenda", () => {
  assert.equal(estadoDoJarvis({ connected: false }).texto, "Jarvis sem conexão");
  assert.equal(estadoDoJarvis({ jarvisState: "speaking" }).id, "falando");
  assert.equal(estadoDoJarvis({}).texto, "Jarvis ativo");
  assert.equal(tempoDaLegenda("Ligue agora para o 192."), 60_000);
  assert.equal(tempoDaLegenda("São 19 graus."), 8000);
});

test("cores: cada estado longe dos outros, e nenhum destaque parecido com um estado", () => {
  const cor = (t) => t.split(",").map(Number);
  const longe = (a, b) => Math.hypot(...cor(a).map((v, i) => v - cor(b)[i]));
  const estados = Object.entries(ESTADOS);
  for (const [i, [x, a]] of estados.entries()) for (const [y, b] of estados.slice(i + 1)) assert.ok(longe(a.cor, b.cor) > 60, `${x} e ${y}`);
  for (const [nome, a] of Object.entries(ACCENTS)) {
    for (const [e, { cor: c }] of estados) if (e !== "bloqueado") assert.ok(longe(a.nucleo || a.rgb, c) > 60, `destaque ${nome} e ${e}`);
  }
});

test("PIN: de quem é cada tecla", () => {
  const t = (key, target = "DIV", mais = {}) => teclaDoPin({ key, code: key === " " ? "Space" : key, target: { tagName: target }, ...mais });
  assert.deepEqual(["7", "Backspace", "Escape", "Enter", " ", "a"].map((k) => t(k)), ["digito", "apagar", "voltar", "entrar", "nada", ""]);
  assert.deepEqual([t("Enter", "BUTTON"), t(" ", "BUTTON"), t("7", "BUTTON")], ["botao", "botao", "digito"]);
  assert.deepEqual([t("7", "INPUT"), t("Enter", "SELECT"), t("7", "DIV", { ctrlKey: true })], ["", "", ""]);
  assert.deepEqual([t("7", "DIV", { repeat: true }), t("Enter", "DIV", { repeat: true })], ["nada", "nada"]);
  assert.equal(teclaDoPin({ key: "7", target: { tagName: "DIV" } }, true), "");
});

test("entrada: sem resposta do PC e recusa têm palavras diferentes", () => {
  assert.equal(erroDaEntrada(new TypeError("Failed to fetch")).erro, "rede");
  assert.deepEqual(erroDaEntrada({ status: 409, message: "O JARVIS está ocupado." }), { erro: "falhou", message: "O JARVIS está ocupado." });
  for (const status of [408, 500, 502, 503, 504, 522, 530]) assert.equal(erroDaEntrada({ status, message: "Bad Gateway" }).erro, "rede", String(status));
  for (const t of ["Erro 404", "<html>x</html>", "Internal error"]) assert.equal(erroDaEntrada({ status: 404, message: t }).message, "Tente de novo.");
  assert.equal(depoisDoErro({ status: 502, message: "Erro 502" }, { hasPin: true }).motivo, "rede"); // caminho fora do ar não é câmera
  assert.equal(depoisDoErro({ status: 500 }, { hasPin: true }).motivo, "camera");
});
