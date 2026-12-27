// V9.6.3 (mobile, revisão dos PRs 255 a 257): o comando repetido leva a mesma identidade.
import assert from "node:assert/strict";
import test from "node:test";
import { criarBuscaLenta } from "../src/utils/buscaLenta.js";
import { chaveDoComando } from "../src/utils/chaveDoComando.js";
import { falarSegurando, vibrarAoAbrir } from "../src/utils/falarSegurando.js";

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

test("toque rápido que deu erro antes de soltar não deixa vibração armada para a próxima fala", () => {
  let vibrou = 0; let t = 0; let estado = { ouvindo: false, abrindo: false };
  const v = vibrarAoAbrir(() => { vibrou += 1; });
  const muda = (e) => { estado = e; v.mudou(e); };
  const aberto = () => estado.ouvindo || estado.abrindo;
  const h = falarSegurando({ aberto, agora: () => t, cancelar: () => {}, ficouAberto: () => v.ficou(estado.ouvindo, aberto()),
    alternar: () => muda(aberto() ? { ouvindo: false, abrindo: false } : { ouvindo: false, abrindo: true }) });
  const dedo = { button: 0, pointerId: 1 };
  h.onPointerDown(dedo); muda({ ouvindo: false, abrindo: false }); t += 100; h.onPointerUp(dedo); // erro antes de soltar
  h.onPointerDown(dedo); muda({ ouvindo: true, abrindo: false }); t += 2000; h.onPointerUp(dedo); // agora segurando
  assert.equal(vibrou, 0);
  h.onPointerDown(dedo); t += 100; h.onPointerUp(dedo); muda({ ouvindo: true, abrindo: false }); // rápido, e abriu depois
  assert.equal(vibrou, 1);
});

test("busca lenta: vencido o prazo, o pedido é cancelado; no prazo, não", async () => {
  const lento = criarBuscaLenta(() => 0, 20);
  let sinal;
  await lento("clima", (s) => { sinal = s; return new Promise(() => {}); });
  assert.equal(sinal.aborted, true);
  await lento("contas", async (s) => { sinal = s; return 1; });
  assert.equal(sinal.aborted, false);
});
