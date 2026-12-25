// V9.6.4: Modo Festas. A mesma regra de backend/modules/festas.py (casos em backend/tests/dados/festas_datas.json).
// O PC manda as preferências já conferidas; sem "festas" nelas (PC antigo ou nuvem sem a cópia), não há tema.
export const PADRAO = { ativo: true, natal: ["12-24", "12-26"], ano_novo: ["12-31", "01-01"], desligado: "" };
export const NOMES = { natal: "Natal", ano_novo: "Ano Novo" };
export const MAX_DIAS = 45;
/** Quantos dias o período tem (o começo e o fim contam). */
export function diasDe([de, ate]) {
  const dia = (md, ano) => Date.UTC(ano, Number(md.slice(0, 2)) - 1, Number(md.slice(3)));
  return Math.round((dia(ate, ate >= de ? 2024 : 2025) - dia(de, 2024)) / 86_400_000) + 1;
}
const dois = (n) => String(n).padStart(2, "0");

function chaveDe(festa, [de, ate], agora) {
  const ano = agora.getFullYear();
  const md = `${dois(agora.getMonth() + 1)}-${dois(agora.getDate())}`;
  if (de <= ate) return md >= de && md <= ate ? `${festa}-${ano}` : "";
  if (md >= de) return `${festa}-${ano}`;
  return md <= ate ? `${festa}-${ano - 1}` : ""; // 31/12 e 1/1 são a mesma festa
}

/** { festa: "natal" | "ano_novo" | "", chave }. Nos dias em comum, vale o Ano Novo. */
export function temaDe(cfg, agora = new Date()) {
  if (!cfg) return { festa: "", chave: "" };
  const c = { ...PADRAO, ...cfg };
  for (const festa of ["ano_novo", "natal"]) {
    const chave = chaveDe(festa, c[festa], agora);
    if (chave) return { festa: c.ativo && c.desligado !== chave ? festa : "", chave };
  }
  return { festa: "", chave: "" };
}

/** Outro modo no comando: o tema espera (as datas não mudam). `contexto` é o "modo" da tela Hoje. */
export function esperaOutroModo(prefs = {}, contexto = "") {
  const fa = prefs.modo_fa || {};
  return Boolean(prefs.fan_mode_enabled || prefs.modo_gamer?.ativo || (fa.ativo && !fa.assistido)
    || ["gamer", "estudio", "foco", "partida", "jogo"].includes(contexto));
}

/** V9.6.5: na volta de outro modo, quanto o tema ainda espera (ms). Fica fora do componente: remontar a tela no meio não zera nem
 *  pula a espera. Infinity = o outro modo ainda está ligado. */
export const VOLTA_MS = 3000;
export function criarEspera(ms = VOLTA_MS) {
  let estava = false;
  let saiuEm = -Infinity;
  return (ocupado, agora = Date.now()) => {
    if (ocupado) { estava = true; return Infinity; }
    if (estava) { estava = false; saiuEm = agora; }
    return Math.max(0, saiuEm + ms - agora);
  };
}

export const FOGOS_MS = 60_000;
/** A virada: no dia 31, { falta: "05:12:33", ano }; no primeiro minuto do ano, { fogos: true, ano }; fora disso, null. */
export function virada(agora = new Date()) {
  const ano = agora.getFullYear();
  if (agora.getMonth() === 11 && agora.getDate() === 31) {
    const s = Math.ceil((new Date(ano + 1, 0, 1) - agora) / 1000);
    return { falta: [s / 3600, (s % 3600) / 60, s % 60].map((n) => dois(Math.floor(n))).join(":"), ano: ano + 1 };
  }
  return agora - new Date(ano, 0, 1) < FOGOS_MS ? { fogos: true, ano } : null;
}

const VISTA = "jarvis.virada";
/** Uma vez por ano neste aparelho: recarregar a tela no primeiro minuto não repete. */
export function primeiraVez(ano, guarda = globalThis.localStorage) {
  try {
    if (guarda.getItem(VISTA) === String(ano)) return false;
    guarda.setItem(VISTA, String(ano));
  } catch { /* sem onde guardar, vale a memória da tela */ }
  return true;
}

/** Os flocos: posição, tamanho e tempo fixos (sem sorteio, a neve não salta quando a tela redesenha). */
export const FLOCOS = Array.from({ length: 14 }, (_, i) => ({
  x: (i * 37 + 11) % 100, tam: 3 + ((i * 5) % 4), dura: 16 + ((i * 7) % 11), atraso: -((i * 13) % 26), desvio: ((i * 17) % 60) - 30,
}));
