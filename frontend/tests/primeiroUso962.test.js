import assert from "node:assert/strict";
import test from "node:test";

import {
  ABRIR_OPCOES, ABRIR_PADRAO, PASSOS, abrirLabel, firstPending, keyHint, maskKey, progress, shouldShowWelcome, summary,
} from "../src/utils/primeiroUso.js";

test("V9.6.2: a tela de boas-vindas aparece só numa instalação nova (ou quando o usuário pede)", () => {
  assert.equal(shouldShowWelcome({ mostrar: true }), true);
  assert.equal(shouldShowWelcome({ mostrar: false }), false);
  assert.equal(shouldShowWelcome(null), false); // PC sem resposta ou central travada (403): não aparece
  assert.equal(shouldShowWelcome({ mostrar: false }, { manual: true }), true);
});

test("cinco passos, na ordem combinada, e abre no primeiro pendente", () => {
  assert.deepEqual(PASSOS.map((p) => p.id), ["nome", "rosto", "ia", "ligar", "celular"]);
  assert.equal(firstPending([]), 0);
  assert.equal(firstPending([{ id: "nome", estado: "feito" }, { id: "rosto", estado: "pulado" }, { id: "ia", estado: "pendente" }]), 2);
  assert.equal(firstPending(PASSOS.map((p) => ({ id: p.id, estado: "feito" }))), 4);
  assert.equal(progress(0), 20);
  assert.equal(progress(4), 100);
  assert.equal(progress(99), 100);
});

test("confere o começo da chave antes de mandar ao PC", () => {
  assert.equal(keyHint("groq", ""), "Cole a chave aqui.");
  assert.match(keyHint("groq", "AIzaxxxxxxxxxxxxxxxxxxxxx"), /gsk_/);
  assert.equal(keyHint("groq", ` "gsk_${"a".repeat(40)}" `), "");
  assert.equal(keyHint("gemini", `AIza${"b".repeat(35)}`), "");
  assert.match(keyHint("openai", `sk-ant-${"c".repeat(30)}`), /Anthropic/);
  assert.match(keyHint("anthropic", "sk-ant-abc"), /incompleta/);
  assert.equal(keyHint("zzz", "x"), "Escolha uma IA.");
});

test("a chave nunca aparece inteira", () => {
  const k = `gsk_${"a".repeat(40)}`;
  assert.ok(!maskKey(k).includes("a".repeat(10)));
  assert.equal(maskKey("123"), "•••");
});

test("ao entrar no Windows: o app no bloqueio, o app com a ilha, a central ou nada (V9.6.2: padrão = bloqueio)", () => {
  assert.deepEqual(ABRIR_OPCOES.map(([id]) => id), ["bloqueio", "app", "central", "nada"]);
  assert.equal(ABRIR_PADRAO, "bloqueio");
  assert.equal(abrirLabel("central"), "A central");
  assert.equal(abrirLabel("app"), "O app com a ilha");
  assert.equal(abrirLabel("qualquer"), "O app na tela de bloqueio");
});

test("resumo do fim: o que foi feito e o que ficou para depois", () => {
  const r = summary([{ id: "nome", estado: "feito" }, { id: "rosto", estado: "pulado" }, { id: "ia", estado: "feito" }]);
  assert.deepEqual(r, { feitos: ["Nome e voz", "Inteligência artificial"], pulados: ["Seu rosto"] });
});
