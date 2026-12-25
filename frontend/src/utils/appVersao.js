// V9.6.4: versão do app instalado neste celular e a que o PC tem para instalar. Antes só dava para saber pelo Android.
/** "… JarvisApp/9.6.3" -> "9.6.3" */
export const versaoInstalada = (ua = "") => /JarvisApp\/(\d+(?:\.\d+)*)/.exec(ua)?.[1] || "";

/** Igual ao compareVersions do app: só os três primeiros números. */
export function maisNova(a, b) {
  const [x, y] = [a, b].map((v) => String(v || "").replace(/^v/i, "").split(/[.+-]/).map((n) => Number.parseInt(n, 10) || 0));
  for (let i = 0; i < 3; i += 1) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0);
  return false;
}

/** info: /api/mobile/info do PC; null = o PC não respondeu (fora de casa, pela nuvem, ou desligado). */
export function estadoDoApp(instalada, info) {
  const aqui = instalada ? `Instalada: ${instalada}.` : "Não consegui ler a versão instalada.";
  if (!info) return { nova: false, texto: `${aqui} Para procurar versão nova, abra em casa com o PC ligado.` };
  if (!info.available) return { nova: false, texto: `${aqui} O PC ainda não gerou o aplicativo.` };
  if (instalada && !maisNova(info.version, instalada)) return { nova: false, texto: `${aqui} É a mais nova que o PC tem.` };
  return { nova: true, texto: `${aqui} No PC: ${info.version}. Instala por cima: o login e as preferências continuam.` };
}
