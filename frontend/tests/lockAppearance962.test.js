// V9.6.2: aparência da tela de bloqueio e o relatório de segurança que fecha sozinho.
import test from "node:test";
import assert from "node:assert/strict";
import { ACCENTS, PRESETS, lockLook, lockLookProps, matchingPreset } from "../src/utils/lockAppearance.js";
import { AUTO_CLOSE_S, intruderHero } from "../src/utils/security.js";

test("sem escolha nenhuma: o visual de sempre", () => {
  assert.deepEqual(lockLook({}), { accent: "ciano", background: "padrao", clock: "grande", motion: "normal" });
  assert.deepEqual(lockLook(null).accent, "ciano");
  assert.equal(matchingPreset({}), "classico");
});

test("valor inválido volta ao padrão", () => {
  const look = lockLook({ lock_accent: "rosa", lock_background: "x", lock_clock_style: 3, lock_motion: "turbo",
    lock_phrase: "  Olá,   senhor  " });
  assert.equal(look.accent, "ciano");
  assert.equal(look.background, "padrao");
  assert.equal(look.clock, "grande");
  assert.equal(look.motion, "normal");
  assert.equal(look.phrase, undefined); // V9.6.3: a frase não aparece mais bloqueada
  assert.equal(lockLook({ lock_accent: "constructor" }).accent, "ciano");
});

test("atributos e variáveis do invólucro", () => {
  const p = lockLookProps({ lock_accent: "vermelho", lock_background: "estrelas", lock_clock_style: "escondido", lock_motion: "leve" });
  assert.equal(p.className, "lock-look");
  assert.equal(p["data-lk-accent"], "vermelho");
  assert.equal(p["data-lk-bg"], "estrelas");
  assert.equal(p["data-lk-clock"], "escondido");
  assert.equal(p["data-lk-motion"], "leve");
  assert.equal(p.style["--lk-rgb"], ACCENTS.vermelho.rgb);
});

test("V9.6.3: quem tinha uma foto de fundo cai no fundo padrão, sem endereço de imagem nenhum", () => {
  const p = lockLookProps({ lock_background: "foto", lock_background_v: 3 });
  assert.equal(p["data-lk-bg"], "padrao");
  assert.deepEqual(Object.keys(p.style), ["--lk-rgb", "--lk-nucleo"]);
});

test("temas prontos: válidos e reconhecidos", () => {
  const ids = new Set();
  for (const p of PRESETS) {
    ids.add(p.id);
    const look = lockLook(p.look);
    assert.equal(look.accent, p.look.lock_accent, p.id);
    assert.equal(look.background, p.look.lock_background, p.id);
    assert.equal(matchingPreset(p.look), p.id);
  }
  assert.equal(ids.size, PRESETS.length);
  assert.equal(matchingPreset({ lock_accent: "roxo" }), null);
});

test("relatório: fecha sozinho em 15 s e destaca a foto de quem tentou entrar", () => {
  assert.equal(AUTO_CLOSE_S, 15);
  const events = [
    { id: 1, kind: "otimizacao", new: true },
    { id: 2, kind: "tentativa", new: true, photo_b64: "" },
    { id: 3, kind: "tentativa", new: true, photo_b64: "AAA" },
    { id: 4, kind: "intruso", new: false, photo_b64: "BBB" },
  ];
  assert.equal(intruderHero(events).id, 3);
  assert.equal(intruderHero([events[0], events[3]]), null);
  assert.equal(intruderHero(undefined), null);
});
