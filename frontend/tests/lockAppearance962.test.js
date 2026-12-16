// V9.6.2: aparência da tela de bloqueio e o relatório de segurança que fecha sozinho.
import test from "node:test";
import assert from "node:assert/strict";
import { ACCENTS, PRESETS, PHRASE_MAX, lockLook, lockLookProps, matchingPreset } from "../src/utils/lockAppearance.js";
import { AUTO_CLOSE_S, intruderHero } from "../src/utils/security.js";

test("sem escolha nenhuma: o visual de sempre", () => {
  assert.deepEqual(lockLook({}), { accent: "ciano", background: "padrao", clock: "grande", motion: "normal", phrase: "" });
  assert.deepEqual(lockLook(null).accent, "ciano");
  assert.equal(matchingPreset({}), "classico");
});

test("valor inválido volta ao padrão e a frase é limpa e cortada", () => {
  const look = lockLook({ lock_accent: "rosa", lock_background: "x", lock_clock_style: 3, lock_motion: "turbo",
    lock_phrase: "  Olá,   senhor  " });
  assert.equal(look.accent, "ciano");
  assert.equal(look.background, "padrao");
  assert.equal(look.clock, "grande");
  assert.equal(look.motion, "normal");
  assert.equal(look.phrase, "Olá, senhor");
  assert.equal(lockLook({ lock_phrase: "a".repeat(200) }).phrase.length, PHRASE_MAX);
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
  assert.equal(p.style["--lk-hue"], `${ACCENTS.vermelho.hue}deg`);
  assert.equal(p.style["--lk-photo"], undefined);
});

test("fundo foto: usa a URL; sem URL, volta ao fundo da central", () => {
  const withUrl = lockLookProps({ lock_background: "foto" }, "http://x/api/lock/background?v=3");
  assert.equal(withUrl["data-lk-bg"], "foto");
  assert.equal(withUrl.style["--lk-photo"], 'url("http://x/api/lock/background?v=3")');
  assert.equal(lockLookProps({ lock_background: "foto" })["data-lk-bg"], "padrao");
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
