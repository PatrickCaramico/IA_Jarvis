import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { horaDoAviso, resumoDosAvisos, tituloDoResumo } from "../src/utils/avisosCelular.js";

// só as funções sem React (o arquivo importa o React e o endereço do backend)
const src = readFileSync(new URL("../src/utils/economia.js", import.meta.url), "utf8").replaceAll("\r\n", "\n");
const puro = src.slice(src.indexOf("export const BATERIA_FRACA"), src.indexOf("export function salvarEscolha")).replaceAll("export ", "");
const { devePoupar, economiaTexto, lerEconomia } = new Function(`${puro}; return { devePoupar, economiaTexto, lerEconomia };`)();

test("resumo: só o que chegou com o app fechado, importante primeiro", () => {
  const itens = [{ id: 1, ts: 100, title: "velho" }, { id: 2, ts: 300, title: "gol", nivel: "resumo" }, { id: 3, ts: 250, title: "conta", nivel: "importante" }];
  assert.deepEqual(resumoDosAvisos(itens, 200_000).map((a) => a.titulo), ["conta", "gol"]);
  assert.equal(horaDoAviso({ at: "2026-12-24 15:00" }), Date.UTC(2026, 11, 24, 18, 0));
  assert.equal(tituloDoResumo(1), "1 aviso enquanto o senhor estava fora");
});

test("modo leve do celular: bateria fraca, economia do Android e dados móveis; a escolha manda", () => {
  assert.equal(devePoupar({ escolha: "auto", pct: 15 }), true);
  assert.equal(devePoupar({ escolha: "auto", pct: 15, carregando: true }), false);
  assert.equal(devePoupar({ escolha: "auto", pct: -1 }), false);
  assert.equal(devePoupar({ escolha: "auto", pct: 90, dados: true }), true);
  assert.equal(devePoupar({ escolha: "nao", pct: 5, dados: true }), false);
  assert.equal(devePoupar({ escolha: "sim", pct: 100 }), true);
});

test("modo leve do celular: o texto diz o motivo e a última conferência", () => {
  const t = economiaTexto({ escolha: "auto", pct: 10, dados: true, intervalo_min: 60, conferido_em: 0 }, 1);
  assert.match(t, /bateria fraca e dados móveis.*a cada hora.*Ainda não consegui conferir/);
  assert.match(economiaTexto({ escolha: "auto", intervalo_min: 15, conferido_em: 1000 }, 601_000), /15 minutos.*há 10 min/);
});

test("leitura: o app manda; num navegador comum vale a rede que ele contar", () => {
  assert.equal(lerEconomia({ JarvisApp: { economia: () => '{"pct":12,"escolha":"nao"}' } }).escolha, "nao");
  assert.equal(lerEconomia({ navigator: { connection: { type: "cellular" } } }).dados, true);
});
