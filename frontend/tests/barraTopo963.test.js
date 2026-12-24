// V9.6.3: barra superior em três zonas (onde estou | o que ele faz | o que eu posso fazer). Nada do que saiu dela some.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { CONTROL_ITEMS } from "../src/utils/controls.js";
import { menuItems, searchMenu } from "../src/utils/menu.js";

const src = (p) => readFileSync(new URL(`../src/${p}`, import.meta.url), "utf8").replaceAll("\r\n", "\n");
const hud = src("components/HudLayout.jsx");
const topo = hud.slice(hud.indexOf('<header className="hl-top">'), hud.indexOf("</header>", hud.indexOf('<header className="hl-top">')));

test("três zonas, com o estado e a hora no meio", () => {
  const [marca, centro, direita] = ["hl-brand", "hl-top-center", "hl-top-right"].map((c) => topo.indexOf(`className="${c}"`));
  assert.ok(marca > 0 && marca < centro && centro < direita);
  assert.match(topo.slice(centro, direita), /estado\.label/);
  assert.match(topo.slice(centro, direita), /hl-clock/);
  assert.match(topo.slice(marca, centro), /view-btn/);
});

test("o que saiu da barra está no CONTROLES e no menu, e faz alguma coisa", () => {
  for (const id of ["audio", "voice", "spotify", "background", "update"]) {
    assert.ok(CONTROL_ITEMS.some((i) => i.id === id), id);
    assert.ok(menuItems().some((i) => i.key === `control:${id}`), id);
    assert.match(hud, new RegExp(`case "${id}":`), id);
  }
  assert.ok(!/ÁUDIO|FUNDO|SPOTIFY/.test(topo));
  assert.equal(searchMenu(menuItems(), "atualizar")[0]?.label, "Atualizar");
});

test("o painel da voz abre pelo CONTROLES", () => {
  assert.match(hud, /case "voice":\n\s+window\.dispatchEvent\(new CustomEvent\("jarvis-open-voice"\)\)/);
  assert.match(src("components/VoiceButton.jsx"), /addEventListener\("jarvis-open-voice"/);
});

test("o estado da barra é o mesmo da tela Hoje", () => {
  assert.match(hud, /stateView\(\{ state: jarvisState, listening, heardAwake, connected, gamer: gamerOn, silent \}\)/);
});

test("o painel do celular recebe os mesmos dados do painel do topo", () => {
  assert.equal(hud.split("<HudControlsMenu {...controles}").length - 1, 2);
});
