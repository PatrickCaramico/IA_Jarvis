import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { abrirJanela, chaveLido, fecharJanela, horaDoAviso, janelaAoIniciar, mesmoAviso, naJanela, resumoDosAvisos, tituloDoResumo } from "../src/utils/avisosCelular.js";

// só as funções sem React (o arquivo importa o React e o endereço do backend)
const src = readFileSync(new URL("../src/utils/economia.js", import.meta.url), "utf8").replaceAll("\r\n", "\n");
const puro = src.slice(src.indexOf("export const BATERIA_FRACA"), src.indexOf("export function salvarEscolha")).replaceAll("export ", "");
const { devePoupar, economiaTexto, lerEconomia } = new Function(`${puro}; return { devePoupar, economiaTexto, lerEconomia };`)();

test("resumo: só o que chegou com o app fechado, importante primeiro", () => {
  const itens = [{ id: 1, ts: 100, title: "velho" }, { id: 2, ts: 300, title: "gol", nivel: "resumo" }, { id: 3, ts: 250, title: "conta", nivel: "importante" }];
  assert.deepEqual(resumoDosAvisos(itens, "50000-200000;").map((a) => a.titulo), ["conta", "gol"]);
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

test("resumo: o que não foi lido continua ao reabrir; o visto na central e o lido saem", () => {
  let j = fecharJanela(abrirJanela("", 100_000), 200_000);
  j = fecharJanela(abrirJanela(j, 400_000), 500_000); // abriu de novo sem ler
  const itens = [{ id: 1, ts: 150, title: "visto" }, { id: 2, ts: 300, title: "esperando" }, { id: 3, ts: 310, title: "lido" }];
  assert.deepEqual(resumoDosAvisos(itens, j, ["3|310000"]).map((a) => a.titulo), ["esperando"]);
  assert.equal(naJanela(janelaAoIniciar(abrirJanela(j, 600_000)), 700_000), false); // app encerrado aberto não esconde o que veio depois
});

test("a tela de avisos só anda o ponto de leitura quando se lê ou dispensa, e só para o dono", () => {
  const src = readFileSync(new URL("../src/components/AvisosDoCelular.jsx", import.meta.url), "utf8").replaceAll("\r\n", "\n");
  const buscar = src.slice(src.indexOf("const buscar"), src.indexOf("useEffect(() => {", src.indexOf("const buscar")));
  assert.match(buscar, /if \(id === null\) gravar\(chave\("id"\)/);
  // o outro caso é a fila que recomeçou do zero: volta para 0, nunca pula para o fim
  assert.equal([...buscar.matchAll(/gravar\(chave\("id"\)/g)].length, 2);
  assert.match(buscar, /Number\(r\.ultimo\) < Number\(id\)[^}]*gravar\(chave\("id"\), 0\)/);
  assert.match(src, /!pronto \|\| \(!dono && !\(semRede && tocado\)\) \|\|/); // sem rede, só o que já estava no celular
  assert.match(src, /já expirou/);
});

test("economia: diz a fonte, a falha e a permissão que falta", () => {
  const t = economiaTexto({ escolha: "auto", intervalo_min: 15, conferido_em: 1000, fonte: "nuvem", falhas: 2, permitido: false, na_hora: false, ligados: true }, 601_000);
  assert.match(t, /há 10 min, pela nuvem\./);
  assert.match(t, /bloqueando as notificações.*alarme exato.*Tento de novo/);
  assert.doesNotMatch(economiaTexto({ escolha: "auto", intervalo_min: 15, conferido_em: 1000, permitido: true, na_hora: true, falhas: 0 }, 601_000), /bloqueando|exato|tentativa/);
});

test("lido não reaparece nem colide quando a fila recomeça do zero", () => {
  const lidos = [chaveLido({ id: "3", quando: 310_000 })];
  assert.deepEqual(resumoDosAvisos([{ id: 3, ts: 310, title: "lido" }], "", lidos), []);
  assert.deepEqual(resumoDosAvisos([{ id: 3, ts: 900, title: "outro" }], "", lidos).map((a) => a.titulo), ["outro"]);
});

test("aviso tocado: a origem conta (o 12 do PC não é o 12 da nuvem), e o lembrete é achado pela identidade", () => {
  assert.equal(mesmoAviso({ id: "pc-12" }, { id: "12" }, "pc"), true);
  assert.equal(mesmoAviso({ id: "pc-12" }, { id: "12" }, "nuvem"), false);
  assert.equal(mesmoAviso({ id: "lembrete-abc" }, { id: "9", ref: "abc" }, "pc"), true);
  assert.equal(mesmoAviso(null, { id: "9", ref: "" }, "pc"), false);
});

test("nuvem: a lista de avisos não diz sozinha que é do dono, nem corta o que entrega", () => {
  const shim = readFileSync(new URL("../src/utils/cloudShim.js", import.meta.url), "utf8").replaceAll("\r\n", "\n");
  const caso = shim.slice(shim.indexOf('"GET /api/celular/avisos"'), shim.indexOf('"GET /api/devices"'));
  assert.match(caso, /dono: feed\.dono === true/);
  assert.doesNotMatch(caso, /slice/);
});
