// V9.6.5: textos do passo a passo "Conectar o celular". Só afirma o que o PC mediu (/api/mobile/ajuda); sem a medida, diz isso.
export const haQuanto = (s) => {
  if (s == null) return "";
  if (s < 90) return "agora";
  if (s < 5400) return `há ${Math.round(s / 60)} min`;
  return s < 129600 ? `há ${Math.round(s / 3600)} h` : `há ${Math.round(s / 86400)} dias`;
};

const ATIVO_S = 300; // o aparelho registra o uso de tempos em tempos: até 5 min conta como conectado

export function passos(s) {
  if (!s) return [];
  const [cel] = s.celulares || [];
  const ativo = cel?.ha_s != null && cel.ha_s < ATIVO_S;
  return [
    s.rede
      ? { id: "rede", ok: true, titulo: "O PC aceita o celular", texto: "Deixe o JARVIS aberto e o celular no mesmo Wi-Fi do PC." }
      : { id: "rede", ok: false, titulo: "O PC ainda não aceita o celular", texto: "Feche o JARVIS e abra pelo Iniciar-JARVIS-Rede.bat." },
    s.app_no_pc
      ? { id: "app", ok: null, qr: s.rede, titulo: "Aponte a câmera para o código", texto: "Toque no link: o aplicativo abre sozinho. Se ainda não tiver o aplicativo, a página oferece baixar; instale e leia o código de novo." }
      : { id: "app", ok: false, titulo: "Falta gerar o aplicativo", texto: "No PC, rode o Gerar-App-Android.bat uma vez." },
    s.pedidos
      ? { id: "permitir", ok: false, titulo: "Toque em PERMITIR", texto: "Há um aparelho esperando na tela do PC. O pedido vale 2 minutos." }
      : { id: "permitir", ok: Boolean(cel) || null, titulo: "Permita no PC", texto: cel ? `Já liberado: ${cel.nome}. Aparelho novo pede de novo.` : "Um cartão aparece na tela do PC. Toque em PERMITIR em até 2 minutos." },
    { id: "testar", ok: ativo || null, titulo: "Teste um pedido", texto: cel ? `Escreva "que horas são?" no aplicativo. ${cel.nome} usou o JARVIS ${haQuanto(cel.ha_s) || "em data que não sei"}.` : "Escreva \"que horas são?\" no aplicativo. A resposta aparece nele." },
  ];
}

export function versoes(s) {
  if (!s) return { linhas: [], aviso: "" };
  const linhas = [["JARVIS no PC", s.pc], ["Aplicativo guardado no PC", s.app_no_pc || "ainda não gerado"], ["Aplicativo no celular", s.app_no_celular || "não apareceu desde que liguei"]];
  const aviso = s.atualizar
    ? "Tem versão nova. Abra o aplicativo em casa e aceite, ou leia o código de novo. Instale por cima: o login e as preferências continuam. Não desinstale."
    : s.atualizar === false ? "O celular está com a mais nova." : "";
  return { linhas, aviso };
}

export function foraDeCasa(s) {
  if (!s) return "";
  const rede = s.tailscale ? "Com o Tailscale ligado no celular, ele alcança este PC de qualquer lugar. " : "";
  if (!s.nuvem?.ligada) return `${rede}O modo nuvem não está ligado neste PC (guia em docs/MODO-NUVEM.md).`;
  const em = haQuanto(s.nuvem.ha_s);
  return `${rede}Sem alcançar o PC, o aplicativo abre no modo nuvem com o PIN da nuvem: listas, lembretes e perguntas. O estado aparece só ao abrir o aplicativo, sem aviso fixo na barra. ${em ? `Última troca com a nuvem: ${em}.` : "Ainda não troquei dados com a nuvem desde que liguei."}`;
}

export const SE_FALHAR = [
  ["O link não abre", "Confira se o celular está no Wi-Fi, não nos dados móveis, e na mesma rede do PC."],
  ["\"Aguardando aprovação\"", "Olhe a tela do PC e toque em PERMITIR. Passou de 2 minutos, peça de novo no celular."],
  ["Abre na nuvem estando em casa", "O PC não respondeu. Veja se o JARVIS está aberto e feche e abra o aplicativo."],
  ["\"Acesso vencido\"", "São 30 dias sem usar. Leia o código de novo e permita no PC."],
  ["O Android recusa instalar", "Permita instalar pelo navegador só desta vez. Não desinstale o antigo: apagaria o login."],
];
