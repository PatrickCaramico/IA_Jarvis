// V9.6.3: regras da tela Fontes de dados, separadas do componente para testar com node --test.
// O backend (/api/datasources, modules/fontes.py) já manda tudo em português simples; aqui é só estado, hora e permissão.

const STATES = {
  ok: { icon: "●", label: "RESPONDENDO", tone: "ok" },
  atencao: { icon: "▲", label: "ATENÇÃO", tone: "warn", down: true },
  fora: { icon: "✕", label: "FORA DO AR", tone: "down", down: true },
  nao_sei: { icon: "?", label: "SEM USO RECENTE", tone: "idle" },
  desligada: { icon: "＋", label: "NÃO CONECTADA", tone: "idle" },
};

/** Estado desconhecido nunca vira "respondendo". */
export const stateOf = (f) => STATES[f?.estado] || STATES.nao_sei;

export function byGroup(sources) {
  const out = [];
  for (const f of sources || []) {
    let g = out.find((x) => x.name === f.grupo);
    if (!g) out.push(g = { name: f.grupo, items: [] });
    g.items.push(f);
  }
  return out;
}

/** "respondendo" -> "Respondendo." */
export function sentence(text) {
  const t = String(text || "").trim();
  return t ? `${t[0].toUpperCase()}${t.slice(1)}${/[.!?]$/.test(t) ? "" : "."}` : "";
}

export function checkedText(iso, now = new Date()) {
  const d = new Date(iso || "");
  if (Number.isNaN(d.getTime())) return "ainda não conferida";
  const min = Math.round((now - d) / 60000);
  if (min < 2) return "conferida agora";
  if (min < 60) return `conferida há ${min} min`;
  const h = Math.round(min / 60);
  return `conferida há ${h} ${h === 1 ? "hora" : "horas"}`;
}

/** O que o senhor permite ao conectar: o que eu leio, o que eu não faço e como desfazer. */
export const CONSENT = {
  agenda: "Vou ler o título, o dia e a hora dos seus compromissos, para avisar e montar o bom dia. Os dados ficam neste PC; quando o senhor pergunta da agenda, eles entram no pedido à IA. Pelo Google, também uso a lista do Google Tarefas do Bloco de ideias e posso criar um compromisso, sempre com o seu sim. Para desfazer, retire o acesso na sua conta Google.",
  spotify: "Vou ver o que está tocando e as suas playlists, e controlar a música. Não vejo a sua senha. Para desfazer, retire o acesso na sua conta do Spotify.",
  manual: "Vou ler só remetente, assunto e data dos e-mails, sem abrir o texto e sem marcar como lidos. Mover um e-mail, só com o seu sim. Aqui eu não peço senha: a conta entra pelo arquivo de configuração (.env) deste PC, com uma senha de aplicativo criada pelo senhor.",
  cerebro: "O texto dos seus pedidos vai para a IA escolhida, para montar a resposta. O que é pessoal só vai para o Claude. A chave se coloca no Modo Desk, em Cérebro (IA).",
};
