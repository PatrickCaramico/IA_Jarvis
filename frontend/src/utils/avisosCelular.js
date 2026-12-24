// V9.6.3 (mobile): o que mostrar ao abrir o app. Só o importante vira notificação; o resto espera aqui, num resumo.
/** Hora do aviso em ms: o PC manda `ts` (segundos), a nuvem manda `at` ("2026-12-24 15:00", horário de São Paulo). */
export function horaDoAviso(n) {
  if (Number.isFinite(n?.ts)) return n.ts * 1000;
  const t = n?.at ? Date.parse(`${n.at.replace(" ", "T")}:00-03:00`) : NaN;
  return Number.isNaN(t) ? 0 : t;
}

/** Os avisos que chegaram com o app fechado: o importante primeiro, depois do mais novo para o mais antigo. */
export function resumoDosAvisos(itens, vistoAte = 0) {
  return (itens || [])
    .filter((n) => horaDoAviso(n) > vistoAte)
    .map((n) => ({ id: String(n.id), titulo: n.title || "JARVIS", corpo: n.body || "", quando: horaDoAviso(n), importante: n.nivel === "importante", pedir: n.pedir || null }))
    .sort((a, b) => Number(b.importante) - Number(a.importante) || b.quando - a.quando);
}

export const tituloDoResumo = (n) => (n === 1 ? "1 aviso enquanto o senhor estava fora" : `${n} avisos enquanto o senhor estava fora`);

export function horaCurta(ms, agora = new Date()) {
  if (!ms) return "";
  const d = new Date(ms);
  const hora = d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === agora.toDateString() ? hora : `${d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" })} ${hora}`;
}
