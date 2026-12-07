// V9.6.2: exemplos do cartão de consulta para a demo (hud-demo.html?consulta=fato|lista|tabela|pessoa|texto).
// Só dev. O campo "answer" é o que o backend manda desde a V9.6.2; os demais vêm de antes.
const now = "14:01";
const base = { category: "CONSULTA & CONHECIMENTO", reference: "Resposta estruturada pelo núcleo do JARVIS", badge: "INFORMAÇÃO", time: now };
const src = (name, url, headline = "") => ({ name, url, headline });

export const CONSULTA_DEMO = {
  texto: {
    text: "O Palmeiras vai de 3-4-3: Carlos Miguel; Murilo, Gustavo Gómez e Alexander Barboza; Giay, Marlon Freitas, Lucas Evangelista e Arthur; Ramón Sosa, Flaco López e Arias. A escalação completa está na tela, senhor.",
    data: { ...base, title: "Escalação do jogo de hoje",
      metrics: [{ rank: "01", name: "Escalação do jogo de hoje", tag: "SÍNTESE", value: "2 FONTES", count: "1 tópicos sintetizados", status: "VERIFICADO" }],
      summary: "O Palmeiras vai de 3-4-3: Carlos Miguel; Murilo, Gustavo Gómez e Alexander Barboza; Giay, Marlon Freitas, Lucas Evangelista e Arthur; Ramón Sosa, Flaco López e Arias",
      answer: "O Palmeiras vai de 3-4-3: Carlos Miguel; Murilo, Gustavo Gómez e Alexander Barboza; Giay, Marlon Freitas, Lucas Evangelista e Arthur; Ramón Sosa, Flaco López e Arias.",
      bullets: ["A escalação completa está na tela, senhor"],
      sources: [src("ge.globo.com", "https://ge.globo.com/futebol/times/palmeiras/", "Palmeiras escalado para enfrentar o Grêmio"), src("espn.com.br", "https://www.espn.com.br/futebol/time/_/id/2029/palmeiras")] },
  },
  fato: {
    text: "A Torre Eiffel tem 330 metros de altura, contando as antenas, senhor.",
    data: { ...base, title: "Qual a altura da Torre Eiffel", metrics: [], summary: "A Torre Eiffel tem 330 metros de altura, contando as antenas",
      answer: "A Torre Eiffel tem 330 metros de altura, contando as antenas. Sem elas, são 300 metros.",
      bullets: ["Sem elas, são 300 metros"], sources: [src("pt.wikipedia.org", "https://pt.wikipedia.org/wiki/Torre_Eiffel"), src("toureiffel.paris", "https://www.toureiffel.paris/pt")] },
  },
  lista: {
    text: "Para um brigadeiro: uma lata de leite condensado, uma colher de manteiga e quatro de chocolate em pó.",
    data: { ...base, category: "RECEITA & MODO DE PREPARO", kind: "steps", title: "Como fazer brigadeiro", metrics: [],
      summary: "Para um brigadeiro clássico, separe uma lata de leite condensado, uma colher de manteiga e quatro de chocolate em pó",
      answer: "Para um brigadeiro clássico, separe uma lata de leite condensado, uma colher de manteiga e quatro de chocolate em pó.",
      bullets: ["Misture tudo na panela, em fogo baixo", "Mexa sem parar até desgrudar do fundo", "Deixe esfriar num prato untado", "Enrole as bolinhas e passe no granulado"],
      sources: [src("tudogostoso.com.br", "https://www.tudogostoso.com.br/receita/114-brigadeiro.html")] },
  },
  tabela: {
    text: "O iPhone 16 tem tela de 6,1 polegadas e o Galaxy S25 de 6,2; a bateria do Galaxy é um pouco maior.",
    data: { ...base, title: "Diferença entre iPhone 16 e Galaxy S25", metrics: [],
      summary: "O iPhone 16 tem tela de 6,1 polegadas e o Galaxy S25 de 6,2",
      answer: "O iPhone 16 tem tela de 6,1 polegadas e o Galaxy S25 de 6,2; a bateria do Galaxy é um pouco maior.",
      bullets: ["Tela: iPhone 16 6,1\" | Galaxy S25 6,2\"", "Bateria: iPhone 16 3561 mAh | Galaxy S25 4000 mAh", "Preço de lançamento: iPhone 16 R$ 7.799 | Galaxy S25 R$ 6.999"],
      sources: [src("tecmundo.com.br", "https://www.tecmundo.com.br"), src("canaltech.com.br", "https://canaltech.com.br")] },
  },
  pessoa: {
    text: "Santos Dumont foi um inventor brasileiro, pioneiro da aviação, que voou com o 14-Bis em 1906, em Paris.",
    data: { ...base, title: "Quem foi Santos Dumont", metrics: [],
      summary: "Santos Dumont foi um inventor brasileiro, pioneiro da aviação",
      answer: "Santos Dumont foi um inventor brasileiro, pioneiro da aviação, que voou com o 14-Bis em 1906, em Paris.",
      image: "/brand/avatar-512.png",
      bullets: ["Nasceu em 1873, em Minas Gerais", "Voou com o 14-Bis em 23 de outubro de 1906"],
      sources: [src("pt.wikipedia.org", "https://pt.wikipedia.org/wiki/Alberto_Santos-Dumont")] },
  },
};
