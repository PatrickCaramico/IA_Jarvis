// V9.6.3: o sussurro na voz do celular com o PC desligado (modo nuvem). Com o PC ligado, o áudio já vem baixo de lá.
// A mesma regra de core/speech.py (sussurro_ativo): "sempre", "nunca", ou sozinho das 22h às 7h de São Paulo.
export const VOLUME_BAIXO = 0.5;

function emSaoPaulo(agora) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/Sao_Paulo", hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit",
    minute: "2-digit", second: "2-digit",
  }).formatToParts(agora).map((x) => [x.type, x.value]));
  return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}:${p.second}`;
}

export function volumeDaVoz(prefs = {}, agora = new Date()) {
  const modo = prefs?.voz_baixa || "auto";
  if (modo !== "auto") return modo === "sempre" ? VOLUME_BAIXO : 1;
  const iso = emSaoPaulo(agora);
  const hora = Number(iso.slice(11, 13));
  if (hora >= 7 && hora < 22) return 1;
  return prefs?.voz_normal_ate && iso < prefs.voz_normal_ate ? 1 : VOLUME_BAIXO;
}
