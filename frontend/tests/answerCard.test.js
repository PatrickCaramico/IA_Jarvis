// V9.6.2: cartão de consulta — a resposta vem primeiro e o formato acompanha o que ela é
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  answerText, compareTable, hostOf, keyFigure, kicker, pickLayout, profileSubject, sourceChips, usefulBullets,
} from "../src/utils/answerCard.js";

test("número ou data com resposta curta vira destaque grande", () => {
  const v = pickLayout({ title: "Qual a altura da Torre Eiffel", answer: "A Torre Eiffel tem 330 metros de altura, contando as antenas." });
  assert.equal(v.kind, "fact");
  assert.equal(v.figure, "330 metros");
  assert.equal(keyFigure("O dólar fechou a R$ 5,70 hoje."), "R$ 5,70");
  assert.equal(keyFigure("Ele lidera com 47% dos votos."), "47%");
  assert.equal(keyFigure("A massa é de 6,5 bilhões de sóis."), "6,5 bilhões de sóis");
  assert.equal(keyFigure("Santos Dumont voou em 1906, em Paris."), "1906");
  assert.equal(keyFigure("O Palmeiras vai de 3-4-3."), ""); // número solto não é destaque
});

test("resposta longa sem pergunta de número fica em texto, mesmo com números", () => {
  const answer = "O Palmeiras vai de 3-4-3: Carlos Miguel; Murilo, Gustavo Gómez e Alexander Barboza; Giay, Marlon Freitas, Lucas Evangelista e Arthur; Ramón Sosa, Flaco López e Arias.";
  const v = pickLayout({ title: "Escalação do jogo de hoje", answer, bullets: ["A escalação completa está na tela, senhor"] });
  assert.equal(v.kind, "text");
  assert.deepEqual(v.bullets, []); // a frase que fala da tela não vira tópico
});

test("passo a passo vira lista numerada; três ou mais tópicos viram lista", () => {
  const bullets = ["Misture tudo na panela", "Mexa até desgrudar", "Enrole as bolinhas"];
  assert.equal(pickLayout({ title: "Como fazer brigadeiro", answer: "Separe leite condensado e chocolate.", bullets, kind: "steps" }).kind, "steps");
  assert.equal(pickLayout({ title: "Novidades da Marvel", answer: "Três estreias confirmadas para o ano que vem.", bullets }).kind, "list");
});

test("comparação vira tabela, com o cabeçalho tirado do começo repetido", () => {
  const t = compareTable([
    "Tela: iPhone 16 6,1\" | Galaxy S25 6,2\"",
    "Bateria: iPhone 16 3561 mAh | Galaxy S25 4000 mAh",
  ]);
  assert.deepEqual(t.head, ["iPhone 16", "Galaxy S25"]);
  assert.deepEqual(t.rows[1], { label: "Bateria", cells: ["3561 mAh", "4000 mAh"] });
  assert.equal(compareTable(["só uma: a | b"]), null);
  assert.equal(compareTable(["sem dois-pontos a | b", "Tela: a | b"]), null);
  const v = pickLayout({ title: "Diferença entre iPhone e Galaxy", answer: "O Galaxy tem bateria maior.",
    bullets: ["Tela: iPhone 16 6,1\" | Galaxy S25 6,2\"", "Bateria: iPhone 16 3561 mAh | Galaxy S25 4000 mAh"] });
  assert.equal(v.kind, "table");
});

test("pessoa ou lugar: tira o assunto da pergunta para buscar a foto", () => {
  assert.equal(profileSubject("Quem foi Santos Dumont?"), "Santos Dumont");
  assert.equal(profileSubject("Onde fica a Chapada Diamantina"), "Chapada Diamantina");
  assert.equal(profileSubject("Qual a altura da Torre Eiffel"), "");
  const v = pickLayout({ title: "Quem foi Santos Dumont", answer: "Santos Dumont foi um inventor brasileiro, pioneiro da aviação, que fez história em Paris com seus balões e o 14-Bis." });
  assert.equal(v.kind, "profile");
  assert.equal(v.subject, "Santos Dumont");
  assert.equal(pickLayout({ title: "Me conta algo", answer: "Uma resposta qualquer de texto longo o bastante para não virar fato.", image: "https://x/y.jpg" }).kind, "profile");
});

test("placar de verdade (eleição) continua com barras; o bloco '2 FONTES' antigo não", () => {
  const metrics = [{ name: "A", value: "47%" }, { name: "B", value: "45%" }];
  assert.equal(pickLayout({ title: "Apuração", answer: "A lidera.", metrics }).kind, "metrics");
  const old = [{ rank: "01", name: "X", value: "2 FONTES", status: "VERIFICADO" }];
  assert.notEqual(pickLayout({ title: "X", answer: "Uma resposta de texto, longa o bastante para não ser fato curto.", metrics: old }).kind, "metrics");
});

test("cartões antigos (sem answer) usam o resumo; cortesia sozinha não é resposta", () => {
  assert.equal(answerText({ summary: "Resumo antigo" }), "Resumo antigo");
  assert.equal(answerText({ summary: "Certo, senhor." }), "");
  assert.deepEqual(usefulBullets({ bullets: ["Síntese estruturada pelo JARVIS.", "Ponto bom", "Resposta inteira"] }, "Resposta inteira aqui"), ["Ponto bom"]);
});

test("fontes viram chips: nome do site, ícone, sem repetir e sem as de mentira", () => {
  const chips = sourceChips([
    { name: "ge.globo.com", url: "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc" },
    { name: "ge.globo.com", url: "https://vertexaisearch.cloud.google.com/grounding-api-redirect/def" },
    { name: "Google Pesquisa", url: "https://www.google.com" },
    { name: "Fontes Verificadas", url: "https://pt.wikipedia.org" },
    { name: "TudoGostoso", headline: "Receita", url: "https://www.tudogostoso.com.br/receita/1" },
  ]);
  assert.deepEqual(chips.map((c) => c.label), ["ge.globo.com", "tudogostoso.com.br"]);
  assert.equal(chips[0].icon, "https://ge.globo.com/favicon.ico");
  assert.match(chips[0].url, /^https:\/\/vertexaisearch/); // o link continua indo para a matéria
  assert.equal(chips[1].initial, "T");
  assert.equal(hostOf("Google Search"), "");
  assert.equal(hostOf("https://www.espn.com.br/x"), "espn.com.br");
});

test("linha discreta do alto: tipo e hora, sem 'CONSULTA & CONHECIMENTO'", () => {
  assert.equal(kicker({ category: "CONSULTA & CONHECIMENTO", time: "14:01" }), "Resposta · 14:01");
  assert.equal(kicker({ category: "PESQUISA · GOOGLE SEARCH", time: "14:01" }, 2), "Pesquisa na web · 14:01");
  assert.equal(kicker({ category: "RECEITA & MODO DE PREPARO" }), "Receita");
});

test("o cartão não tem mais os textos de cerimônia e anima só com transform/opacity", () => {
  const jsx = readFileSync(new URL("../src/components/DeepSearchModal.jsx", import.meta.url), "utf8")
    .replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, ""); // sem os comentários (que contam como era antes)
  assert.doesNotMatch(jsx, /RESUMO|CONSULTADO EM|tópicos sintetizados/);
  assert.match(jsx, /pickLayout/);
  const css = readFileSync(new URL("../src/consulta.css", import.meta.url), "utf8");
  assert.match(css, /\.acd-timer \{[^}]*transform-origin/); // a barra do tempo encolhe com transform
  assert.doesNotMatch(css, /transition:[^;]*\bwidth\b/);
  assert.match(css, /var\(--g-/);
});
