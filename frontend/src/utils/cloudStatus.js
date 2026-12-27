// V6.6.6: texto do status do acesso pela nuvem (sem dependências: testado em tests/cloudStatus.test.js).

// "2026-11-13 15:09" -> minutos desde 2000 (só para comparar duas horas de São Paulo)
const minutes = (stamp) => {
  const m = /^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})/.exec(stamp || "");
  return m ? Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]) / 60000 : NaN;
};

// o PC manda a foto a cada 1 min, e a cada 3 min no modo leve: até 5 sem notícia ainda é normal
export const SEM_SINAL_MIN = 5;

/** "13/11 15:09", ou só "15:09" quando é de hoje. */
export function quando(stamp, agora) {
  if (!Number.isFinite(minutes(stamp))) return "";
  const hora = stamp.slice(11, 16);
  return stamp.slice(0, 10) === String(agora || "").slice(0, 10) ? hora : `${stamp.slice(8, 10)}/${stamp.slice(5, 7)} ${hora}`;
}

/** V9.6.3 (mobile): o que se sabe do PC, sem adivinhar. Sem sinal pode ser desligado, suspenso ou sem internet. */
export function pcState(st) {
  const visto = st?.sincronizado_em;
  const gap = minutes(st?.agora) - minutes(visto);
  if (!Number.isFinite(gap)) return { estado: "nunca", curto: "PC ainda não sincronizou", texto: "O PC ainda não mandou nada para a nuvem. O que aparece aqui é só o que foi feito pela nuvem." };
  const q = quando(visto, st.agora);
  if (gap >= -1 && gap <= SEM_SINAL_MIN) return { estado: "ligado", curto: `PC ligado · listas das ${q}`, texto: `PC ligado. Última sincronização: ${q}.` };
  return {
    estado: "sem_sinal", curto: `PC sem sinal desde ${q}`,
    texto: `Sem sinal do PC desde ${q}: ele pode estar desligado, suspenso ou sem internet. Agenda, finanças e o que mudou nele depois disso estão desatualizados aqui.`,
  };
}

const ESTADO = { pendente: "Esperando o PC", executado: "Executado", falhou: "Falhou", recebido: "O PC recebeu" };

/** Uma linha do histórico de comandos: { texto, estado, rotulo, detalhe }. */
export function commandRow(c, agora) {
  const feito = quando(c.at, agora);
  return {
    texto: c.texto, estado: c.estado, rotulo: ESTADO[c.estado] || "Sem resposta",
    detalhe: [feito && `pedido ${feito}`, c.motivo].filter(Boolean).join(" · "),
  };
}

/** O aviso do topo: a falha vem primeiro, depois o que espera, depois o estado do PC. */
export function pillText(info) {
  const pc = pcState(info);
  if (info?.falhas) return { tom: "falha", texto: `NUVEM · ${info.falhas} comando${info.falhas > 1 ? "s falharam" : " falhou"}` };
  if (info?.pendentes) return { tom: "espera", texto: `NUVEM · ${info.pendentes} esperando o PC` };
  return { tom: pc.estado === "ligado" ? "ok" : "espera", texto: `NUVEM · ${pc.curto}` };
}

/** "Seu acesso vale até 23/01. Abrir o JARVIS renova." */
export function sessionLine(vence) {
  if (!vence) return "";
  const d = new Date(vence * 1000);
  return `Seu acesso vale até ${d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric" })}. Usando, ele renova sozinho; 30 dias sem abrir, pede o PIN de novo.`;
}
