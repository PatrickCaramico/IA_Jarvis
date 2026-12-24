// V9.6.3 (mobile): o que mostrar ao abrir o app. Só o importante vira notificação; o resto espera aqui, num resumo.
/** Hora do aviso em ms: o PC manda `ts` (segundos), a nuvem manda `at` ("2026-12-24 15:00", horário de São Paulo). */
export function horaDoAviso(n) {
  if (Number.isFinite(n?.ts)) return n.ts * 1000;
  const t = n?.at ? Date.parse(`${n.at.replace(" ", "T")}:00-03:00`) : NaN;
  return Number.isNaN(t) ? 0 : t;
}

// Quando a central esteve à vista, "de-ate;de-" (o mesmo formato de Regras.java). Só horários: nenhum texto fica no navegador
const aberta = (j) => j.endsWith("-");
export const abrirJanela = (j, agora) => (aberta(j) ? j : `${j.split(";").filter(Boolean).slice(-19).map((x) => `${x};`).join("")}${agora}-`);
export const fecharJanela = (j, agora) => (aberta(j) ? `${j}${agora};` : j);
/** A página foi encerrada com a janela aberta: sem saber até quando, ela não vale. */
export const janelaAoIniciar = (j) => (aberta(j) ? j.slice(0, j.lastIndexOf(";") + 1) : j);
export const naJanela = (j, quando) => j.split(";").filter(Boolean).some((x) => {
  const [de, ate] = x.split("-");
  return quando >= Number(de) && (ate === "" || quando <= Number(ate));
});

/** Identidade de um aviso já lido: o número e a hora. Só o número colidia quando a fila do PC recomeçava do zero. */
export const chaveLido = (a) => `${a.id}|${a.quando}`;

/** O aviso `{ id, quando }` já foi lido, ou ficou para trás no ponto de leitura? Sem ponto (navegador), não dá para dizer que sim. */
export const jaVisto = (a, ponto, lidos = []) => Boolean(a) && (lidos.includes(chaveLido(a)) || (ponto !== null && Number(a.id) <= Number(ponto)));

/** O aviso tocado vem do app com a origem na frente ("pc-12", "nuvem-3") ou pelo lembrete ("lembrete-<ref>"). */
export function mesmoAviso(tocado, a, origem) {
  const id = String(tocado?.id || "");
  return id === `${origem}-${a.id}` || Boolean(a.ref && id === `lembrete-${a.ref}`);
}

/** O que chegou com o app fechado e ninguém leu nem dispensou: o importante primeiro, depois do mais novo para o mais antigo. */
export function resumoDosAvisos(itens, janelas = "", lidos = []) {
  return (itens || [])
    .filter((n) => !naJanela(janelas, horaDoAviso(n)) && !lidos.includes(chaveLido({ id: n.id, quando: horaDoAviso(n) })))
    .map((n) => ({ id: String(n.id), ref: n.ref || "", titulo: n.title || "JARVIS", corpo: n.body || "", quando: horaDoAviso(n), importante: n.nivel === "importante", pedir: n.pedir || null }))
    .sort((a, b) => Number(b.importante) - Number(a.importante) || b.quando - a.quando);
}

export const tituloDoResumo = (n) => (n === 1 ? "1 aviso enquanto o senhor estava fora" : `${n} avisos enquanto o senhor estava fora`);

export function horaCurta(ms, agora = new Date()) {
  if (!ms) return "";
  const d = new Date(ms);
  const hora = d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === agora.toDateString() ? hora : `${d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" })} ${hora}`;
}
