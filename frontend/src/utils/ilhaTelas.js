// V9.6.8: as telas em Configurações › Ilha.
const LADO = { esquerda: "à esquerda", direita: "à direita", meio: "no meio" };
/** V9.6.8: "2 · à esquerda · 1920 × 1080" */
export function islandScreenLabel(t) {
  return [`${t.numero}`, t.principal ? "principal" : LADO[t.lado], `${t.largura} × ${t.altura}`].filter(Boolean).join(" · ");
}

/** Por que há tela que não dá para escolher ("" = todas dão). Antes o clique nela virava "ficar na principal", sem aviso. */
export function semIdentidade(telas) {
  const quais = (telas || []).filter((t) => !t.id_serve).map((t) => t.numero);
  if (!quais.length) return "";
  const nomes = quais.length === 1 ? `a tela ${quais[0]}` : `as telas ${quais.slice(0, -1).join(", ")} e ${quais.at(-1)}`;
  return `O Windows não deixa distinguir ${nomes}: não dá para guardar a escolha.`;
}
