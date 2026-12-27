// V9.6.3 (mobile, revisão dos PRs 255 a 257): o comando repetido leva a mesma identidade.
import assert from "node:assert/strict";
import test from "node:test";
import { chaveDoComando } from "../src/utils/chaveDoComando.js";

const agua = { op: "water_add", ml: 250 };
const leite = { op: "shopping_add", itens: ["leite"] };

test("sem resposta, o toque seguinte é o mesmo comando; com resposta, é outro", () => {
  const a = chaveDoComando("/change", agua, 0);
  assert.match(a.chave, /^[\w-]{8,64}$/);
  assert.notEqual(chaveDoComando("/change", agua).chave, a.chave); // deu certo: outro copo
  const b = chaveDoComando("/change", agua);
  b.ficouSemResposta();
  chaveDoComando("/change", { op: "task_add", texto: "x" }); // outra lista não interfere
  const c = chaveDoComando("/change", agua);
  assert.equal(c.chave, b.chave);
  assert.notEqual(chaveDoComando("/change", agua).chave, b.chave); // a repetição teve resposta: acabou
  b.ficouSemResposta();
  assert.notEqual(chaveDoComando("/change", agua, Date.now() + 11 * 60_000).chave, b.chave); // muito depois não é repetição
});

test("pôr, tirar e pôr de novo são três comandos, mesmo com a rede falhando", () => {
  const a = chaveDoComando("/change", leite);
  a.ficouSemResposta();
  chaveDoComando("/change", { op: "shopping_remove", texto: "leite" }).ficouSemResposta();
  assert.notEqual(chaveDoComando("/change", leite).chave, a.chave);
  const b = chaveDoComando("/change", leite);
  b.ficouSemResposta();
  chaveDoComando("/chat", { message: "tira o leite" }); // a conversa mexe em qualquer lista
  assert.notEqual(chaveDoComando("/change", leite).chave, b.chave);
});
