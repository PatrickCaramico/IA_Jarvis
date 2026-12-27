// V9.6.5: textos do passo a passo "Conectar o celular". Só afirma o que o PC mediu (/api/mobile/ajuda); sem a medida, diz isso.
export const haQuanto = (s) => {
  if (s == null) return "";
  if (s < 90) return "agora";
  if (s < 5400) return `há ${Math.round(s / 60)} min`;
  return s < 129600 ? `há ${Math.round(s / 3600)} h` : `há ${Math.round(s / 86400)} dias`;
};

const lista = (nomes) => nomes.length < 2 ? nomes.join("") : `${nomes.slice(0, -1).join(", ")} e ${nomes.at(-1)}`;

// Como a janela encontrou as coisas ao abrir: "feito" é o que aconteceu com ela aberta, não um aparelho antigo da lista
export const aoAbrir = (s, agora = Date.now()) => ({ em: agora, ids: s?.celulares ? s.celulares.map((c) => c.id) : null });

export function passos(s, inicio = aoAbrir(s), agora = Date.now()) {
  if (!s) return [];
  const todos = s.celulares || []; // do usado há menos tempo para o mais antigo
  const novo = inicio.ids ? todos.find((c) => !inicio.ids.includes(c.id)) : null;
  const aberta = (agora - inicio.em) / 1000;
  // o teste vale para o aparelho que acabou de ser liberado; sem um novo, para qualquer celular que pedir algo com a ajuda aberta
  const testou = (novo ? [novo] : todos).find((c) => c.pediu_s != null && c.pediu_s < aberta);
  const usado = (c) => (c.ha_s == null ? c.nome : `${c.nome} (usado ${haQuanto(c.ha_s)})`);
  const permitir = novo ? `${novo.nome} acabou de ser liberado.`
    : s.celulares == null ? `Um cartão aparece na tela do PC. Toque em PERMITIR em até 2 minutos. ${s.remoto ? "A lista de aparelhos só aparece no PC." : "Não consegui conferir os aparelhos já liberados."}`
      : `Um cartão aparece na tela do PC. Toque em PERMITIR em até 2 minutos.${todos.length ? ` Já liberados: ${lista(todos.map(usado))}.` : ""}`;
  return [
    s.rede == null
      ? { id: "rede", ok: null, titulo: "O PC e o celular no mesmo Wi-Fi", texto: "Não consegui conferir a rede do PC. Se o celular não conectar, abra o JARVIS pelo Iniciar-JARVIS-Rede.bat." }
      : s.rede
        ? { id: "rede", ok: true, titulo: "O PC aceita o celular", texto: "Deixe o JARVIS aberto e o celular no mesmo Wi-Fi do PC." }
        : { id: "rede", ok: false, titulo: "O PC ainda não aceita o celular", texto: "Feche o JARVIS e abra pelo Iniciar-JARVIS-Rede.bat." },
    s.app_no_pc === ""
      ? { id: "app", ok: false, titulo: "Falta gerar o aplicativo", texto: "No PC, rode o Gerar-App-Android.bat uma vez." }
      : { id: "app", ok: null, qr: s.rede !== false, titulo: "Aponte a câmera para o código", texto: "Toque no link: o aplicativo abre sozinho. Se ainda não tiver o aplicativo, a página oferece baixar; instale e leia o código de novo." },
    s.pedidos
      ? { id: "permitir", ok: false, titulo: "Toque em PERMITIR", texto: "Há um aparelho esperando na tela do PC. O pedido vale 2 minutos." }
      : { id: "permitir", ok: novo ? true : null, titulo: "Permita no PC", texto: permitir },
    { id: "testar", ok: testou ? true : null, titulo: "Teste um pedido", texto: testou ? `O PC respondeu a um pedido de ${testou.nome} ${haQuanto(testou.pediu_s)}.` : "Escreva \"que horas são?\" no aplicativo. A resposta aparece nele, e este passo se marca sozinho." },
  ];
}

export function versoes(s) {
  if (!s) return { linhas: [], aviso: "", nova: false };
  const todos = s.celulares || [];
  const linhas = [["JARVIS no PC", s.pc], ["Aplicativo guardado no PC", s.app_no_pc == null ? "não consegui conferir" : s.app_no_pc || "ainda não gerado"],
    ...todos.map((c) => [`Em ${c.nome}`, c.app || "abriu pelo navegador ou não informou"])];
  const antigos = todos.filter((c) => c.atualizar);
  const medidos = todos.filter((c) => c.atualizar != null);
  const aviso = antigos.length
    ? `Há versão nova para ${lista(antigos.map((c) => c.nome))}. Abra o aplicativo em casa e aceite, ou leia o código de novo. Instale por cima: o login e as preferências continuam. Não desinstale.`
    : medidos.length ? `Não há versão mais nova guardada neste PC para ${lista(medidos.map((c) => c.nome))}.` : "";
  return { linhas, aviso, nova: antigos.length > 0 };
}

export function foraDeCasa(s) {
  if (!s) return "";
  const rede = s.tailscale ? "Com o Tailscale ligado no celular, ele alcança este PC de qualquer lugar. " : "";
  if (s.nuvem == null) return `${rede}Não consegui conferir o modo nuvem.`;
  if (!s.nuvem.ligada) return `${rede}O modo nuvem não está ligado neste PC (guia em docs/MODO-NUVEM.md).`;
  const em = haQuanto(s.nuvem.ha_s);
  return `${rede}Sem alcançar o PC, o aplicativo abre no modo nuvem com o PIN da nuvem: listas, lembretes e perguntas. O estado aparece só ao abrir o aplicativo, sem aviso fixo na barra. ${em ? `Última troca com a nuvem: ${em}.` : "Ainda não troquei dados com a nuvem desde que liguei."}`;
}

export const SE_FALHAR = [
  ["O link não abre", "Confira se o celular está no Wi-Fi, não nos dados móveis, e na mesma rede do PC."],
  ["\"Aguardando aprovação\"", "Olhe a tela do PC e toque em PERMITIR. Passou de 2 minutos, peça de novo no celular."],
  ["Abre na nuvem estando em casa", "Toque no aviso ☁ do topo e em Conferir agora: ele diz se o PC está sem responder, se pede o certificado ou se recusou a chave, e o que fazer."],
  ["\"Acesso vencido\"", "São 30 dias sem usar. Leia o código de novo e permita no PC."],
  ["O Android recusa instalar", "Permita instalar pelo navegador só desta vez. Não desinstale o antigo: apagaria o login."],
];
