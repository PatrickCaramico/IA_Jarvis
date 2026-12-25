import test from "node:test";
import assert from "node:assert/strict";
import { aoAbrir, foraDeCasa, haQuanto, passos, versoes } from "../src/utils/conectarCelular.js";

const S = { pc: "9.6.5", rede: true, app_no_pc: "9.6.5", celulares: [], remoto: false, pedidos: 0, nuvem: { ligada: false, ha_s: null }, tailscale: false };
const cel = (id, extra = {}) => ({ id, nome: `Celular ${id}`, ha_s: 40, app: "", atualizar: null, pediu_s: null, ...extra });
const oks = (s, inicio, agora) => passos(s, inicio, agora).map((p) => p.ok);

test("sem medida, não afirma que está conectado", () => {
  assert.deepEqual(passos(null), []);
  assert.deepEqual(oks(S), [true, null, null, null]);
  const nada = { pc: "9.6.5", rede: null, app_no_pc: null, celulares: null, pedidos: null, nuvem: null, tailscale: null };
  assert.deepEqual(oks(nada), [null, null, null, null]);
  assert.match(passos(nada)[0].texto, /Não consegui conferir/);
  assert.match(passos(nada)[2].texto, /Não consegui conferir os aparelhos/);
  assert.match(versoes(nada).linhas[1][1], /não consegui/);
  assert.match(foraDeCasa(nada), /Não consegui conferir/);
});

test("cada falha diz o que fazer, e sem rede não mostra o código", () => {
  const p = passos({ ...S, rede: false });
  assert.equal(p[0].ok, false);
  assert.match(p[0].texto, /Iniciar-JARVIS-Rede/);
  assert.ok(!p[1].qr);
  assert.match(passos({ ...S, app_no_pc: "" })[1].texto, /Gerar-App-Android/);
  assert.match(passos({ ...S, pedidos: 1 })[2].titulo, /PERMITIR/);
});

test("aparelho antigo e uso recente não marcam nada; todos aparecem com o último uso", () => {
  const s = { ...S, celulares: [cel("A"), cel("B", { ha_s: 7200 }), cel("C", { ha_s: null })] };
  assert.deepEqual(oks(s), [true, null, null, null]);
  assert.match(passos(s)[2].texto, /Já liberados: Celular A \(usado agora\), Celular B \(usado há 2 h\) e Celular C\./);
});

test("fica verde para o aparelho liberado com a ajuda aberta e para o pedido dele", () => {
  const t0 = 1_000_000;
  const antes = { ...S, celulares: [cel("A")] };
  const inicio = aoAbrir(antes, t0);
  const novo = (a, b) => ({ ...S, celulares: [cel("A", a), cel("B", b)] });
  assert.deepEqual(oks(novo({}, {}), inicio, t0 + 60000), [true, null, true, null]);
  assert.match(passos(novo({}, {}), inicio, t0 + 60000)[2].texto, /Celular B acabou/);
  assert.equal(oks(novo({ pediu_s: 5 }, {}), inicio, t0 + 60000)[3], null); // o pedido foi do aparelho antigo
  assert.equal(oks(novo({}, { pediu_s: 5 }), inicio, t0 + 60000)[3], true);
  assert.equal(oks({ ...S, celulares: [cel("A", { pediu_s: 90 })] }, inicio, t0 + 60000)[3], null); // antes de abrir a ajuda
  assert.equal(oks({ ...S, celulares: [cel("A", { pediu_s: 5 })] }, inicio, t0 + 60000)[3], true); // sem aparelho novo, vale o teste do antigo
  // a primeira leitura não trouxe a lista: não dá para dizer quem é novo
  assert.equal(oks({ ...S, celulares: [cel("A")] }, aoAbrir({ ...S, celulares: null }, t0), t0 + 60000)[2], null);
});

test("de fora do PC, os nomes não aparecem e a tela diz por quê", () => {
  assert.match(passos({ ...S, celulares: null, remoto: true })[2].texto, /só aparece no PC/);
  assert.equal(versoes({ ...S, celulares: null, remoto: true }).linhas.length, 2);
});

test("a versão é de cada aparelho, e o aviso diz só o que se sabe", () => {
  const v = versoes({ ...S, celulares: [cel("A", { app: "9.6.4", atualizar: true }), cel("B", { app: "9.6.5", atualizar: false }), cel("C")] });
  assert.deepEqual(v.linhas.slice(2).map((l) => l[1]), ["9.6.4", "9.6.5", "abriu pelo navegador ou não informou"]);
  assert.match(v.aviso, /Celular A\..*por cima.*Não desinstale/);
  assert.equal(v.nova, true);
  assert.equal(versoes({ ...S, celulares: [cel("B", { app: "9.6.5", atualizar: false })] }).aviso, "Não há versão mais nova guardada neste PC para Celular B.");
  assert.equal(versoes({ ...S, celulares: [cel("C")] }).aviso, "");
});

test("fora de casa: nuvem ligada, desligada e idade", () => {
  assert.match(foraDeCasa(S), /não está ligado/);
  assert.match(foraDeCasa({ ...S, nuvem: { ligada: true, ha_s: null } }), /Ainda não troquei/);
  assert.match(foraDeCasa({ ...S, nuvem: { ligada: true, ha_s: 7200 } }), /sem aviso fixo na barra.*há 2 h/);
  assert.equal(haQuanto(null), "");
});
