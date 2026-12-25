import test from "node:test";
import assert from "node:assert/strict";
import { foraDeCasa, haQuanto, passos, versoes } from "../src/utils/conectarCelular.js";

const S = { pc: "9.6.4", rede: true, app_no_pc: "9.6.4", app_no_celular: "", atualizar: null, celulares: [], pedidos: 0, nuvem: { ligada: false, ha_s: null }, tailscale: false };

test("sem medida, não afirma que está conectado", () => {
  assert.deepEqual(passos(null), []);
  assert.deepEqual(passos(S).map((p) => p.ok), [true, null, null, null]);
  assert.match(versoes(S).linhas[2][1], /não apareceu/);
  assert.equal(versoes(S).aviso, "");
});

test("cada falha diz o que fazer, e sem rede não mostra o código", () => {
  const p = passos({ ...S, rede: false });
  assert.equal(p[0].ok, false);
  assert.match(p[0].texto, /Iniciar-JARVIS-Rede/);
  assert.ok(!p[1].qr);
  assert.match(passos({ ...S, app_no_pc: "" })[1].texto, /Gerar-App-Android/);
  assert.match(passos({ ...S, pedidos: 1 })[2].titulo, /PERMITIR/);
});

test("o teste só fica verde com uso recente", () => {
  assert.equal(passos({ ...S, celulares: [{ nome: "Celular", ha_s: 40 }] })[3].ok, true);
  assert.equal(passos({ ...S, celulares: [{ nome: "Celular", ha_s: 90000 }] })[3].ok, null);
  assert.equal(passos({ ...S, celulares: [{ nome: "Celular", ha_s: null }] })[3].ok, null);
});

test("versão nova manda instalar por cima", () => {
  assert.match(versoes({ ...S, atualizar: true }).aviso, /por cima.*Não desinstale/);
  assert.match(versoes({ ...S, atualizar: false }).aviso, /mais nova/);
});

test("fora de casa: nuvem ligada, desligada e idade", () => {
  assert.match(foraDeCasa(S), /não está ligado/);
  assert.match(foraDeCasa({ ...S, nuvem: { ligada: true, ha_s: null } }), /Ainda não troquei/);
  assert.match(foraDeCasa({ ...S, nuvem: { ligada: true, ha_s: 7200 } }), /sem aviso fixo na barra.*há 2 h/);
  assert.equal(haQuanto(null), "");
});
