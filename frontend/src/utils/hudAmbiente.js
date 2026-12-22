// V9.6.3: HUD do segundo monitor (partes puras, testadas). O que pode aparecer é decidido no backend (modules/hud.py).
export const HUD_TITLE = "JARVIS · HUD"; // o backend acha a janela por este título (skills/hud.py)
export const TABS_TITLE = "JARVIS · Segunda tela";
export const POLL_MS = 3000;
export const OFFLINE_MS = 15000; // sem resposta por isso: some tudo menos o relógio (dado velho não fica como atual)

/** 3:05 ou 1:02:09 */
export function clock(seconds) {
  const s = Math.max(0, Math.floor(seconds || 0));
  const p = (n) => String(n).padStart(2, "0");
  const h = Math.floor(s / 3600);
  return h ? `${h}:${p(Math.floor((s % 3600) / 60))}:${p(s % 60)}` : `${Math.floor(s / 60)}:${p(s % 60)}`;
}

/** Conta na tela entre uma busca e outra: regressiva (foco, timer) ou progressiva (gravação). */
export const left = (seconds, receivedAt, now) => Math.max(0, seconds - (now - receivedAt) / 1000);
export const elapsed = (seconds, receivedAt, now) => seconds + Math.max(0, now - receivedAt) / 1000;

export const hhmm = (ts) => new Date(ts * 1000).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });

/** "às 14:30 · em 25 min", "agora", "amanhã às 09:00" */
export function eventWhen(ts, now) {
  const min = Math.round((ts * 1000 - now) / 60000);
  if (min <= 0) return "agora";
  if (new Date(ts * 1000).toDateString() !== new Date(now).toDateString()) return `amanhã às ${hhmm(ts)}`;
  return min <= 90 ? `às ${hhmm(ts)} · em ${min} min` : `às ${hhmm(ts)}`;
}

export function matchLine(b, now) {
  if (b.status === "live") return b.gols ? (b.minuto || "ao vivo") : "em jogo · sem placar agora";
  if (b.status === "finished") return "fim de jogo";
  const d = new Date(b.em * 1000);
  const hoje = d.toDateString() === new Date(now).toDateString();
  const dia = hoje ? "hoje" : d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
  return b.hora_certa ? `${dia} às ${hhmm(b.em)}` : dia;
}

export const heldText = (n) => (n === 1 ? "1 aviso guardado" : `${n} avisos guardados`);

/** O bloco grande (o assunto do momento) e os pequenos embaixo. Só um grande por vez. */
export function split(blocos = []) {
  const main = blocos.find((b) => ["estudio", "foco", "timer"].includes(b.tipo)) || blocos.find((b) => b.tipo === "placar") || null;
  return { main, rest: blocos.filter((b) => b !== main) };
}
