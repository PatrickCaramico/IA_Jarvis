// V9.6.3: um painel rápido só, com o resto recolhido, e o menu do perfil no lugar da janela antiga. Função nenhuma some.
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import test from "node:test";
import { CONTROL_ITEMS, controlKey, quickPanel } from "../src/utils/controls.js";
import { PERFIL, menuItems, profileMenu } from "../src/utils/menu.js";

const src = (p) => readFileSync(new URL(`../src/${p}`, import.meta.url), "utf8").replaceAll("\r\n", "\n");

test("cada botão do CONTROLES aparece uma vez no painel rápido", () => {
  const p = quickPanel();
  const chaves = [...p.quick, ...p.sound.items, ...p.more.flatMap((s) => s.items)].map(controlKey);
  assert.equal(new Set(chaves).size, chaves.length);
  assert.deepEqual([...chaves].sort(), CONTROL_ITEMS.map(controlKey).sort());
  assert.equal(p.quick.length, 8);
});

test("o painel tem o volume do PC e leva ao menu com busca", () => {
  const hud = src("components/HudLayout.jsx");
  assert.match(hud, /<PcVolume api=\{api\} \/>/);
  assert.match(hud, /"\/api\/system\/volume", \{ method: "PATCH", body: JSON\.stringify\(\{ level: v \}\)/);
  assert.match(hud, /onOpenMenu: onOpenSideNav/);
});

test("o menu do perfil só usa itens do menu principal", () => {
  const itens = new Set(menuItems().map((i) => i.key));
  for (const k of PERFIL.flatMap((s) => s.keys)) assert.ok(itens.has(k), k);
  assert.ok(!profileMenu({ hide: ["power"] }).flatMap((s) => s.items).some((i) => i.key === "control:power"));
});

test("o que havia na janela do perfil continua no menu", () => {
  const itens = new Set(menuItems().map((i) => i.key));
  for (const k of ["nav:configuracoes", "palette:monitors", "nav:hud", "palette:microphone", "palette:qr", "control:optimize", "control:branding",
    "control:notes", "control:diagnostic", "control:update", "send:me indica um filme para hoje", "send:me indica uma série boa", "control:modo trabalho",
    "control:tocar spotify"]) assert.ok(itens.has(k), k);
  assert.ok(!existsSync(new URL("../src/components/ProfileModal.jsx", import.meta.url)));
});

test("microfone e monitores abrem de verdade, e abrir o perfil não fala", () => {
  const app = src("App.jsx");
  assert.match(app, /microphone: \(\) => \(BACKEND_ON_THIS_PC && !IS_JARVIS_APP \? setShowSettings\("microfone"\)/);
  assert.match(app, /monitors: \(\) => setShowMonitorPanel\(true\)/);
  assert.equal(app.split("onRun={runMenu}").length - 1, 2);
  assert.ok(!/api\/speak/.test(src("components/ProfileMenu.jsx")));
});
