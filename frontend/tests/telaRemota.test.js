import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { ABAS_SO_NO_PC } from "../src/utils/menu.js";

const le = (p) => readFileSync(new URL(`../src/${p}`, import.meta.url), "utf8").replace(/\r\n/g, "\n");

test("ligar a nuvem torna a tela remota para quem já importou", async () => {
  globalThis.window = { location: { protocol: "http:", hostname: "localhost", search: "", pathname: "/", hash: "" } };
  globalThis.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
  globalThis.sessionStorage = globalThis.localStorage;
  const codigo = le("utils/api.js").replace(/^import .*$/gm, "").replaceAll("import.meta.env.VITE_API_URL", "undefined").replaceAll("import.meta.env.BASE_URL", '"/"');
  const m = await import(`data:text/javascript,${encodeURIComponent(`const IS_JARVIS_APP = false;\n${codigo}`)}`);
  assert.equal(m.TELA_REMOTA, false);
  m.telaRemota();
  assert.equal(m.TELA_REMOTA, true);
});

test("o adaptador da nuvem avisa que a tela é remota, e as Configurações não abrem numa aba do PC", () => {
  assert.match(le("utils/cloudShim.js"), /__JARVIS_CLOUD__ = true;\n\s*telaRemota\(\)/);
  for (const aba of ["camera", "microfone", "bloqueio", "perfil", "checkin"]) assert.ok(ABAS_SO_NO_PC.includes(aba));
  const painel = le("components/SettingsPanel.jsx");
  assert.match(painel, /useState\(visivel\(initialTab\) \? initialTab : "geral"\)/);
  assert.match(painel, /TELA_REMOTA \? \{\} : \{ camera_index/);
});

test("o recado do PIN distingue usar de criar", async () => {
  const { recadoPin } = await import("../src/utils/lockExtras.js");
  assert.match(recadoPin(true), /Toque em ENTRAR COM PIN/);
  assert.doesNotMatch(recadoPin(true), /Crie/);
  assert.match(recadoPin(false), /Crie no PC/);
  assert.doesNotMatch(recadoPin(null), /Crie|Toque/);
});

test("abas que o servidor recusa não aparecem no celular", () => {
  for (const aba of ["automacao", "gamer", "atalhos"]) assert.ok(ABAS_SO_NO_PC.includes(aba));
});
