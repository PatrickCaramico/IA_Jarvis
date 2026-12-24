import { pcState, quando } from "./cloudStatus.js";

// V9.6.3 (mobile): a tela Hoje fora de casa, no mesmo formato de /api/hoje (modules/hoje.py). Só com o que a nuvem já tem:
// listas, agenda, contas e clima. O que veio do PC diz de quando é, porque com ele desligado a nuvem não sabe se mudou.
const ATALHOS = [["Lista de compras", "o que tem na lista de compras?"], ["Meus lembretes", "quais são meus lembretes?"], ["Minhas tarefas", "quais são minhas tarefas?"]];
const cap = (s) => String(s || "").replace(/^./, (c) => c.toUpperCase());
const dias = (a, b) => Math.round((Date.parse(`${a}T12:00:00Z`) - Date.parse(`${b}T12:00:00Z`)) / 86400000);
const dataBr = (d) => `${d.slice(8, 10)}/${d.slice(5, 7)}`;
const dia = (d, hoje) => { const n = dias(d, hoje); return n <= 0 ? "hoje" : n === 1 ? "amanhã" : dataBr(d); };
const vence = (d, hoje) => {
  const n = dias(d, hoje);
  return n < -1 ? `venceu há ${-n} dias` : n === -1 ? "venceu ontem" : n === 0 ? "vence hoje" : n === 1 ? "vence amanhã" : `vence em ${n} dias`;
};

const hora = (ms) => new Date(ms).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
const desde = (ms) => (ms ? `Não atualizou desde ${hora(ms)}` : "");

/** `velhos`: de quando é o clima e as contas, se a nuvem parou de responder por eles. */
export function montaHoje({ st, clima = null, fin = null, velhos = {} }) {
  const agora = st?.agora || "";
  const hoje = agora.slice(0, 10);
  const pc = pcState(st);
  const antigo = pc.estado === "ligado" ? "" : `Do PC, ${quando(st?.sincronizado_em, agora) || "sem data"}. Pode ter mudado.`;
  const cartao = (c) => ({ detalhe: "", linhas: [], pedir: "", urgente: false, velho: "", ...c });
  const cartoes = [];

  const c = (st?.agenda || []).map((e) => ({ at: String(e.inicio || "").replace("T", " ").slice(0, 16), titulo: e.titulo }))
    .filter((e) => e.at.length === 16 && e.at >= agora).sort((a, b) => a.at.localeCompare(b.at))[0];
  if (c) cartoes.push(cartao({ id: "compromisso", icone: "◷", titulo: "Próximo compromisso", valor: c.titulo, detalhe: `${dia(c.at.slice(0, 10), hoje)}, às ${c.at.slice(11)}`, pedir: "minha agenda", velho: antigo }));

  const contas = (fin?.proximos || []).filter((p) => /^\d{4}-\d{2}-\d{2}$/.test(p.data) && dias(p.data, hoje) <= 3).sort((a, b) => a.data.localeCompare(b.data));
  if (contas.length) {
    const p = contas[0];
    cartoes.push(cartao({
      id: "pendencia", icone: "!", titulo: "Pendência", valor: cap(p.nome), detalhe: vence(p.data, hoje) + (contas.length > 1 ? ` · e mais ${contas.length - 1}` : ""),
      linhas: contas.slice(0, 5).map((x) => `${cap(x.nome)}: ${vence(x.data, hoje)}`), urgente: dias(p.data, hoje) <= 0, velho: desde(velhos.contas) || antigo,
    }));
  }

  // a central de atenção mora no PC: só a quantidade e o tipo saem de lá
  const at = st?.atencao;
  if (at?.n > 0) cartoes.push(cartao({ id: "avisos", icone: "!", titulo: "Guardei para o senhor", valor: at.n === 1 ? "1 aviso" : `${at.n} avisos`, detalhe: cap(at.titulo), velho: antigo }));

  const vencidos = (st?.vencidos || []).map((r) => ({ at: r.data_hora, texto: r.texto })).sort((a, b) => b.at.localeCompare(a.at));
  const venceu = (r) => { const n = dias(r.at.slice(0, 10), hoje); return `${n === 0 ? "hoje" : n === -1 ? "ontem" : dataBr(r.at)}, às ${r.at.slice(11, 16)}`; };
  const linhasV = vencidos.map((r) => `Venceu ${venceu(r)} · ${r.texto}`);
  const lemb = [...(st?.lembretes || []).map((r) => ({ at: r.data_hora, texto: r.texto })), ...(st?.alarmes || []).map((a) => ({ at: a.proximo, texto: a.rotulo || "Alarme" }))]
    .filter((r) => r.at && r.at.slice(0, 10) === hoje).sort((a, b) => a.at.localeCompare(b.at));
  if (lemb.length) {
    cartoes.push(cartao({
      id: "lembretes", icone: "⏰", titulo: "Lembretes de hoje", valor: lemb[0].texto, detalhe: `às ${lemb[0].at.slice(11, 16)}${lemb.length > 1 ? ` · e mais ${lemb.length - 1}` : ""}${vencidos.length ? ` · ${vencidos.length} ${vencidos.length === 1 ? "vencido" : "vencidos"}` : ""}`,
      linhas: [...lemb.map((r) => `${r.at.slice(11, 16)} · ${r.texto}`), ...linhasV].slice(0, 6), pedir: "quais são meus lembretes?",
    }));
  } else if (vencidos.length) {
    cartoes.push(cartao({
      id: "lembretes", icone: "⏰", titulo: "Lembrete vencido", valor: vencidos[0].texto, detalhe: `venceu ${venceu(vencidos[0])}${vencidos.length > 1 ? ` · e mais ${vencidos.length - 1}` : ""}`,
      linhas: linhasV.slice(0, 6), pedir: "quais são meus lembretes?",
    }));
  }

  const s = clima?.week?.[0];
  if (s) cartoes.push(cartao({ id: "clima", icone: "☁", titulo: "Clima", valor: `${Math.round(clima.temperature ?? s.max)}°`, detalhe: `${s.desc || s.description || ""} · ${Math.round(s.min)}° a ${Math.round(s.max)}°`, pedir: "como está o clima?", velho: desde(velhos.clima) }));

  cartoes.sort((a, b) => Number(b.urgente) - Number(a.urgente));
  return { acesso: "aberto", modo: null, cartoes, atalhos: ATALHOS.map(([rotulo, pedir]) => ({ rotulo, pedir })), pc: { estado: pc.estado, texto: pc.curto } };
}
