// V9.3: relatório de segurança — partes puras, testadas.
export const KIND_ICON = { intruso: "🚨", estranho: "🔒", tentativa: "🙅", usb: "🔌", otimizacao: "🧹", ausente: "🚶", semrosto: "⌨️" };

/** "hoje 14:32" / "ontem 09:10" / "21/11 18:05" a partir do ISO local salvo pelo PC. */
export function whenText(iso, now = new Date()) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(now) - day(d)) / 86400000);
  if (diff === 0) return `hoje ${hm}`;
  if (diff === 1) return `ontem ${hm}`;
  return `${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")} ${hm}`;
}

/** Ao entrar na central: abre o relatório sozinho só quando há novidade. */
export function shouldAutoOpen(report) {
  // V9.6.3: o PC diz se a novidade já abriu o relatório uma vez (antes, reabria a cada entrada até ser fechado)
  return Boolean(report && Number(report.unseen) > 0 && report.auto_open !== false);
}

/** V9.6.3: em quanto tempo (ms) mexer no PC volta a ligar a câmera sozinho; -1 = não rearma. O PC manda `retry_in`
 *  (segundos que faltam da espera). Só rearma quem não foi um pedido claro: abriu a página, palmas ou voz. */
export function rearmDelay(data, trigger) {
  if (!data || data.verified || !["auto", "clap", "wake"].includes(trigger)) return -1;
  const wait = Number(data.retry_in);
  if (Number.isFinite(wait) && wait > 0) return Math.ceil(wait * 1000) + 500;
  return data.skipped && !data.message ? 0 : -1;
}

// V9.6.2: o relatório que abre SOZINHO (ao entrar na central) fecha sozinho depois disso; antes ficava na tela até
// o "OK, VISTO" e aparecia quase toda hora por causa da otimização do dia. Pelo pedido ("relatório de segurança")
// ou pela paleta, fica aberto. Com o mouse em cima, a contagem para.
export const AUTO_CLOSE_S = 15;

const PEOPLE = new Set(["intruso", "estranho", "tentativa"]);

/** V9.6.2: a foto de quem tentou entrar (a mais recente ainda não vista), para mostrar grande no topo. */
export function intruderHero(events) {
  return (events || []).find((e) => e && e.new && PEOPLE.has(e.kind) && e.photo_b64) || null;
}
