// V9.6.3 (Atualização Baymax): corpo em holograma, escala de dor e onde a janela abre.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { abreAqui, abreSintoma, areas, avisoTroca, botaoPrazo, consultasJunto, corDoNivel, doisLados, escolhaViva, fonteDo, lados, nomes, perguntaDaManha, podeDoisLados, resumoDor, resumoManha, temHolograma, tocar, versoesDe } from "../src/utils/diarioSaude.js";

const ler = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
const REGIOES = [{ id: "cabeca", nome: "cabeça" }, { id: "joelho_d", nome: "joelho direito" }, { id: "joelho_e", nome: "joelho esquerdo" }];

test("toda região que o backend conhece aparece no corpo, e nenhuma inventada", () => {
  const py = ler("../../backend/modules/diario_saude.py");
  const bloco = py.slice(py.indexOf("CORPO: dict"), py.indexOf("FEMININO ="));
  const esperado = new Set([...bloco.matchAll(/^ {4}"(\w+)": \("[^"]+", (True|False)/gm)]
    .flatMap(([, id, lado]) => (lado === "True" ? [`${id}_d`, `${id}_e`] : [id])).filter((id) => id !== "corpo"));
  assert.ok(esperado.size > 25);
  assert.deepEqual(new Set([...areas("frente"), ...areas("costas")].map((a) => a.id)), esperado);
});

test("direita e esquerda são as da pessoa: de frente a direita fica à esquerda de quem olha, de costas não", () => {
  const lado = (vista) => areas(vista).find((a) => a.id === "mao_d").espelho;
  assert.equal(lado("frente"), false);
  assert.equal(lado("costas"), true);
});

test("tocar move o ponto, soma quando dói em mais de um lugar e desmarca", () => {
  assert.deepEqual(tocar(["cabeca"], "nuca", false), ["nuca"]);
  assert.deepEqual(tocar(["cabeca"], "nuca", true), ["cabeca", "nuca"]);
  assert.deepEqual(tocar(["cabeca"], "cabeca", false), []);
});

test("dos dois lados", () => {
  assert.deepEqual(doisLados(["joelho_e", "cabeca"]), ["joelho_d", "joelho_e", "cabeca"]);
  assert.equal(podeDoisLados(["cabeca"]), false);
  assert.equal(podeDoisLados(["joelho_e"]), true);
});

test("a cor acompanha o nível, e o resumo mostra só o que foi contado", () => {
  assert.equal(new Set([0, 2, 5, 8, 10, null].map(corDoNivel)).size, 6);
  assert.equal(nomes(["joelho_d", "joelho_e"], REGIOES), "joelho direito e joelho esquerdo");
  assert.deepEqual(resumoDor({ regioes: ["cabeca"], nivel: 0, desde: "", tomou: null }, REGIOES), [["Onde", "cabeça"], ["Nível", "0 de 10"]]);
});

test("holograma só quando o sintoma tem lugar no corpo", () => {
  assert.equal(temHolograma({ tipo: "dor", regioes: [] }), true);
  assert.equal(temHolograma({ tipo: "febre", regioes: [] }), false);
  assert.equal(temHolograma({ tipo: "outro", regioes: ["mao_d"] }), true);
  assert.equal(temHolograma({ tipo: "", regioes: [] }), false);
  assert.equal(temHolograma(null), false);
  assert.equal(temHolograma({ tipo: "outro", regioes: [], sem_lado: "braco" }), true);
});

test("no fechamento, um rever já marcado avisa a troca com o horário que veio da rota", () => {
  assert.equal(avisoTroca(""), "");
  assert.equal(avisoTroca("01:30 de amanhã (25/12)"), " Já combinamos às 01:30 de amanhã (25/12): escolher outro horário troca esse por este.");
  const tela = ler("../src/components/Sintoma.jsx");
  assert.match(tela, /\{avisoTroca\(dados\.rever\)\}/);
  assert.doesNotMatch(tela, /rever\.slice/); // a rota já manda formatado
});

test("o lado se escolhe por toque, guarda o que já estava marcado e pode ser pulado", () => {
  assert.deepEqual(lados({ sem_lado: "joelho", regioes: ["cabeca"] }).map(([, r]) => r), [["cabeca", "joelho_d"], ["cabeca", "joelho_e"], ["cabeca", "joelho_d", "joelho_e"]]);
  assert.match(ler("../src/components/Sintoma.jsx"), /pular\(\{ pulou: "lado" \}\)/);
});

test("o resumo usa o rótulo de cada sintoma, e só com dor ou mal o check-in abre o Modo Sintoma", () => {
  const febre = { nome: "febre", rotulo: "medida" };
  assert.deepEqual(resumoDor({ tipo: "febre", regioes: [], nivel: null, desde: "Hoje", tomou: "38" }, REGIOES, febre), [["O que", "febre"], ["Desde", "Hoje"], ["Medida", "38"]]);
  assert.deepEqual(["bem", "cansado", "com_dor", "mal"].filter(abreSintoma), ["com_dor", "mal"]);
});

test("a janela abre só no aparelho que pediu", () => {
  assert.equal(abreAqui({ aba: "dor", client_id: "a" }, "a", false), true);
  assert.equal(abreAqui({ aba: "dor", client_id: "a" }, "b", true), false);
  assert.equal(abreAqui({ aba: "dor", client_id: null }, "b", true), true);
  assert.equal(abreAqui({ aba: "dor", client_id: null }, "b", false), false);
  assert.equal(abreAqui({ aba: "" }, "a", true), false);
});

test("bloqueio e visita fecham o diário, e nada dele é guardado no navegador", () => {
  assert.match(ler("../src/App.jsx"), /if \(screen !== "main"\) \{ setSaudeAba\(""\); setCalendario\(null\); \}/); // V9.6.5: o calendário também
  for (const f of ["components/DiarioSaude.jsx", "components/Sintoma.jsx", "components/RegistrosSaude.jsx", "components/AvisoPrazo.jsx", "hooks/useDiarioSaude.js", "utils/diarioSaude.js"]) {
    assert.doesNotMatch(ler(`../src/${f}`), /localStorage|sessionStorage|console\./, f);
  }
});

test("apagar manda a versão que a prévia mostrou, e a sugestão vai com o número dela", () => {
  assert.deepEqual(versoesDe([{ id: "dor-1", versao: "a", nivel: 3 }, { id: "dia-2", versao: "b" }]), { "dor-1": "a", "dia-2": "b" });
  assert.match(ler("../src/components/RegistrosSaude.jsx"), /versoesDe\(previa\)/);
  assert.equal(ler("../src/components/Sintoma.jsx").match(/id: dados\.sugestao\.id/g).length, 2);
});

test("o aviso de prazo aparece na janela e na página Memória, e deixa guardar", () => {
  for (const f of ["DiarioSaude.jsx", "settings/SaudeSettings.jsx"]) assert.match(ler(`../src/components/${f}`), /<AvisoPrazo dados/);
  assert.match(ler("../src/components/AvisoPrazo.jsx"), /GUARDAR SEM PRAZO/);
});

test("apagar a última dor avisa que a anotação da consulta vai junto", () => {
  const regs = [{ id: "d1", tipo: "dor" }, { id: "d2", tipo: "dor" }, { id: "c1", tipo: "consulta", dores: ["d1", "d2"] }];
  assert.deepEqual(consultasJunto(regs, ["d1"]), []);
  assert.deepEqual(consultasJunto(regs, ["d1", "d2"]).map((c) => c.id), ["c1"]);
  assert.deepEqual(consultasJunto(regs, ["d1", "d2", "c1"]), []);
  assert.match(ler("../src/components/AvisoPrazo.jsx"), /consulta_junto/);
});

test("cada registro tem a escolha de prazo dele, e ela se desfaz", () => {
  assert.equal(botaoPrazo({ tipo: "consulta" }), null);
  assert.equal(botaoPrazo({ tipo: "dor" })[0], "guardar");
  assert.equal(botaoPrazo({ tipo: "dor", guardado: true })[0], "desfazer");
  assert.equal(botaoPrazo({ tipo: "dia", pode_sair: true })[0], "desfazer");
  assert.match(ler("../src/components/AvisoPrazo.jsx"), /acao: "desfazer"/);
});

test("a escolha do aviso é esquecida quando os registros mudam, e não volta com o texto antigo", () => {
  const feito = { ids: ["a", "b"], acao: "guardar" };
  assert.equal(escolhaViva(feito, [{ id: "a", guardado: true }, { id: "b", guardado: true }]), feito);
  assert.deepEqual(escolhaViva(feito, [{ id: "a", guardado: true }, { id: "b" }]), { ids: ["a"], acao: "guardar" });
  assert.equal(escolhaViva(feito, [{ id: "a", pode_sair: true }]), null); // agora é outra escolha
  assert.equal(escolhaViva(null, []), null);
  assert.match(ler("../src/components/AvisoPrazo.jsx"), /if \(viva !== feito\) setFeito\(viva\)/);
});

test("V9.6.5: a pergunta da manhã lembra a data, mostra só o que foi dito e diz de onde veio", () => {
  assert.equal(perguntaDaManha({ passo: "sono", data: "Natal" }), "Como foi a noite de sono?");
  assert.equal(perguntaDaManha({ passo: "ontem", data: "" }), "E ontem, como foi?");
  assert.deepEqual(resumoManha({ sono: "mal", energia: null, ontem: "" }), [["Sono", "dormiu mal"]]);
  assert.equal(fonteDo({ tipo: "dia", em: "2026-12-25T10:00", fonte: "pergunta da manhã de 25/12" }), "pergunta da manhã de 25/12");
  assert.equal(fonteDo({ tipo: "dia", em: "2026-12-24T20:00", fonte: "" }), "o senhor contou em 24/12/2026");
});
