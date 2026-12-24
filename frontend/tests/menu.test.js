// V9.6.3: menu por intenção, busca e estado da central.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { CONTROL_ITEMS, controlKey } from "../src/utils/controls.js";
import { stateView } from "../src/utils/hudCenter.js";
import { umaPorVez } from "../src/utils/polling.js";
import { GROUPS, MESMO, SO_NO_PC, byGroup, menuItems, profileMenu, searchMenu, title } from "../src/utils/menu.js";

const items = menuItems();
const keys = new Set(items.map((i) => i.key));
const first = (q) => searchMenu(items, q)[0]?.label;

test("toda tela do menu antigo continua no menu", () => {
  for (const id of ["chat", "hud", "water", "briefing", "fontes", "monitoramento", "financeiro", "logs", "configuracoes", "onboarding"]) {
    assert.ok(keys.has(`nav:${id}`), id);
  }
});

test("todo botão do CONTROLES continua no menu", () => {
  for (const item of CONTROL_ITEMS) {
    const k = controlKey(item);
    assert.ok(keys.has(`control:${k}`) || keys.has(MESMO[k]), item.label);
  }
});

test("toda ação do Ctrl+K continua no menu", () => {
  const app = readFileSync(new URL("../src/App.jsx", import.meta.url), "utf8");
  const bloco = app.slice(app.indexOf("const paletteActions"), app.indexOf("const runPaletteAction"));
  const ids = [...bloco.matchAll(/\{ id: "([a-z]+)"/g)].map((m) => m[1]);
  const outro = { settings: "nav:configuracoes", briefing: "nav:briefing", finance: "nav:financeiro", system: "nav:monitoramento", datasources: "nav:fontes", memory: "nav:memoria",
    water: "nav:water", logs: "nav:logs", agents: "control:agents", desk: "control:desk", zen: "control:zen", lock: "control:lock" };
  assert.ok(ids.length > 10);
  for (const id of ids) assert.ok(keys.has(`palette:${id}`) || keys.has(outro[id]), id);
});

test("nenhum item sem grupo nem repetido", () => {
  assert.equal(keys.size, items.length);
  assert.equal(byGroup(items).reduce((n, g) => n + g.items.length, 0), items.length);
  assert.deepEqual(byGroup(items).map((g) => g.id), GROUPS.map((g) => g.id));
});

test("a busca acha sem acento e pelo assunto", () => {
  assert.equal(first("financas"), "Finanças");
  assert.equal(first("painel"), "Painel completo");
  assert.equal(first("modo gamer"), "Modo Gamer");
  for (const q of ["controles", "centro de controle"]) assert.equal(first(q), "Controles", q);
  assert.ok(searchMenu(items, "jarvis").length && searchMenu(items, "hud").some((i) => i.label === "Painel completo"));
  assert.ok(searchMenu(items, "beber").some((i) => i.label === "Hidratação"));
  assert.deepEqual(searchMenu(items, "xyzxyz"), []);
});

test("siglas e nomes não viram minúsculas", () => {
  assert.equal(title("APP PARA WINDOWS"), "App para Windows");
  assert.equal(title("RESTAURAR HUD"), "Restaurar HUD");
  assert.equal(title("FALAR COM O JARVIS"), "Falar com o JARVIS");
  assert.equal(title("MODO FÃ"), "Modo Fã");
  assert.equal(title("Tela Hoje"), "Tela Hoje");
});

test("escolher no menu fecha a tela aberta, qualquer que seja o item", () => {
  const app = readFileSync(new URL("../src/App.jsx", import.meta.url), "utf8");
  const bloco = app.slice(app.indexOf('if (type !== "nav") {'), app.indexOf("const section = id;"));
  assert.ok(bloco.indexOf("setScreensTab(null)") < bloco.indexOf('type === "send"'));
});

test("uma leitura por vez", async () => {
  let n = 0;
  let solta;
  const ler = umaPorVez(() => { n += 1; return new Promise((r) => { solta = r; }); });
  const a = ler();
  ler();
  assert.equal(n, 1);
  solta();
  await a;
  ler();
  assert.equal(n, 2);
});

test("o que não vale neste aparelho some", () => {
  const poucos = menuItems({ hide: ["cast", "power"] });
  assert.ok(!poucos.some((i) => ["control:cast", "control:power"].includes(i.key)));
});

test("o estado é uma palavra só, e sem conexão vence", () => {
  assert.equal(stateView({ state: "processing" }).label, "Pensando");
  assert.equal(stateView({ state: "speaking" }).label, "Falando");
  assert.equal(stateView({ state: "idle", listening: true }).label, "Ouvindo");
  assert.equal(stateView({ heardAwake: true, gamer: true }).label, "Ouvindo");
  assert.equal(stateView({ gamer: true, silent: true }).label, "Modo Gamer, em silêncio");
  assert.equal(stateView({ silent: true }).label, "Silencioso");
  assert.equal(stateView({ state: "speaking", gamer: true }).label, "Falando");
  assert.equal(stateView({}).label, "Pronto");
  assert.equal(stateView({ state: "speaking", connected: false }).label, "Sem conexão");
});

test("no celular, o que fica só no PC não aparece no menu nem no perfil", () => { // V9.6.3 (mobile)
  const remoto = menuItems({ remoto: true });
  const k = new Set(remoto.map((i) => i.key));
  for (const id of SO_NO_PC) {
    assert.ok(keys.has(id), `${id} não existe mais no menu do PC`);
    assert.ok(!k.has(id), id);
  }
  assert.ok(!remoto.some((i) => /diário|check-in|\bdor\b|^memória/i.test(i.label)), "sobrou item de saúde ou memória");
  assert.ok(k.has("nav:configuracoes") && k.has("view:hoje"));
  const perfil = profileMenu({ remoto: true }).flatMap((s) => s.items.map((i) => i.key));
  assert.ok(!perfil.includes("nav:memoria") && !perfil.includes("nav:fontes") && perfil.length > 5);
});
